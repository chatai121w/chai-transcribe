import "https://deno.land/x/xhr@0.1.0/mod.ts";
import { serve } from "https://deno.land/std@0.168.0/http/server.ts";
import {
  OPENAI_LEGACY_MODEL,
  postOpenAiTranscription,
  type OpenAiTranscriptionOptions,
} from "../_shared/openaiTranscription.ts";

const corsHeaders = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Headers': 'authorization, x-client-info, apikey, content-type',
};

serve(async (req) => {
  if (req.method === 'OPTIONS') {
    return new Response(null, { headers: corsHeaders });
  }

  try {
    const contentType = req.headers.get('content-type') || '';

    let OPENAI_API_KEY: string | undefined;
    let fileBlob: Blob | undefined;
    let fileName = 'audio.mp3';
    let language: string | undefined;

    if (contentType.includes('multipart/form-data')) {
      // Multipart from browser (preferred - supports real upload progress client-side)
      const form = await req.formData();
      const apiKey = form.get('apiKey');
      if (typeof apiKey === 'string') OPENAI_API_KEY = apiKey;
      const lang = form.get('language');
      if (typeof lang === 'string' && lang !== 'auto') language = lang;
      const file = form.get('file');
      if (file instanceof Blob) {
        fileBlob = file;
        if ('name' in file) {
          // @ts-ignore - Deno's Blob may not have name
          fileName = (file as any).name || fileName;
        }
      }
      if (!fileBlob) throw new Error('file is required in multipart form');
    } else {
      // Backward compatible JSON with base64
      const { audio, fileName: jsonName, apiKey, language: jsonLanguage } = await req.json();
      if (!audio) throw new Error('No audio data provided');
      OPENAI_API_KEY = apiKey || Deno.env.get('OPENAI_API_KEY');
      if (jsonLanguage && jsonLanguage !== 'auto') language = jsonLanguage;
      const binaryAudio = Uint8Array.from(atob(audio), c => c.charCodeAt(0));
      fileBlob = new Blob([binaryAudio], { type: 'application/octet-stream' });
      fileName = jsonName || fileName;
    }

    OPENAI_API_KEY = OPENAI_API_KEY || Deno.env.get('OPENAI_API_KEY');
    if (!OPENAI_API_KEY) throw new Error('OPENAI_API_KEY is not configured');

    console.log('Sending to OpenAI transcription API...', fileName);

    // whisper-1 כמו היום. אחרי הכיבוי (26.02.2027) עוברים לבד ל-gpt-transcribe, בלי חותמות זמן.
    const options: OpenAiTranscriptionOptions = {
      language,
      legacyResponseFormat: 'verbose_json',
      timestampGranularities: ['word'],
    };
    const attempt = await postOpenAiTranscription(fetch, OPENAI_API_KEY, fileBlob!, fileName, options, true);
    const response = attempt.response;

    if (!response.ok) {
      const errorText = await response.text();
      console.error('OpenAI API error:', response.status, errorText);
      if (response.status === 429) {
        return new Response(JSON.stringify({ error: 'חרגת ממגבלת הבקשות של OpenAI. נסה שוב מאוחר יותר.' }), {
          status: 429,
          headers: { ...corsHeaders, 'Content-Type': 'application/json' },
        });
      }
      if (response.status === 401 || response.status === 403) {
        return new Response(JSON.stringify({ error: 'מפתח OpenAI שגוי או חסר.' }), {
          status: 401,
          headers: { ...corsHeaders, 'Content-Type': 'application/json' },
        });
      }
      return new Response(JSON.stringify({ error: `OpenAI API error: ${response.status}` }), {
        status: 500,
        headers: { ...corsHeaders, 'Content-Type': 'application/json' },
      });
    }

    const result = await response.json();
    console.log('Transcription completed successfully');

    const wordTimings = (result.words || []).map((w: any) => ({
      word: w.word,
      start: w.start,
      end: w.end,
    }));
    const notice = attempt.model === OPENAI_LEGACY_MODEL
      ? undefined
      : 'OpenAI הפסיקה את whisper-1: התמלול נעשה ב-gpt-transcribe, בלי חותמות זמן למילים.';

    return new Response(JSON.stringify({ text: result.text, wordTimings, language: result.language || language, model: attempt.model, notice }), {
      headers: { ...corsHeaders, 'Content-Type': 'application/json' },
    });
  } catch (error) {
    console.error('Error in transcribe-openai:', error);
    // WORKER_LIMIT or memory errors
    const msg = error instanceof Error ? error.message : 'Unknown error';
    const isWorker = msg.includes('Memory') || msg.includes('compute');
    return new Response(JSON.stringify({ error: msg }), {
      status: isWorker ? 546 : 500,
      headers: { ...corsHeaders, 'Content-Type': 'application/json' },
    });
  }
});
