// מעבר מסודר מ-whisper-1 ל-gpt-transcribe.
//
// OpenAI מכבה את whisper-1 (וגם את gpt-4o-transcribe ו-gpt-4o-mini-transcribe) ב-26.02.2027:
// https://developers.openai.com/api/docs/deprecations
//
// עד הכיבוי שום דבר לא משתנה: כל בקשה הולכת קודם ל-whisper-1, בדיוק כמו היום.
// רק כש-OpenAI עונה שהמנוע כבר לא קיים, הבקשה נשלחת שוב ל-gpt-transcribe.
// ל-gpt-transcribe אין חותמות זמן למילים ולמקטעים (לפי התיעוד, רק whisper-1 מחזיר אותן),
// ולכן מסלולים שחייבים חותמות זמן (זיהוי דוברים) לא עוברים אליו, אלא מציגים הודעה ברורה.
//
// הקובץ משותף לאתר (דרך src/lib/openaiTranscription.ts) ולפונקציות בענן, ולכן אין בו
// תלות באף אחד מהם.

export const OPENAI_TRANSCRIPTIONS_URL = 'https://api.openai.com/v1/audio/transcriptions';
export const OPENAI_LEGACY_MODEL = 'whisper-1';
export const OPENAI_SUCCESSOR_MODEL = 'gpt-transcribe';
export const OPENAI_LEGACY_SHUTDOWN_DATE = '2027-02-26';

export const OPENAI_RETIRED_FOR_TIMESTAMPS_MESSAGE =
  'OpenAI הפסיקה את whisper-1, המנוע היחיד שלה שמחזיר חותמות זמן למילים. ' +
  'לזיהוי דוברים בחר מנוע אחר (למשל השרת המקומי).';

export interface OpenAiTranscriptionOptions {
  /** קוד שפה (למשל 'he'). 'auto' או ריק: בלי רמז שפה. */
  language?: string;
  /** הפורמט שמבקשים מ-whisper-1. ל-gpt-transcribe תמיד מבקשים json. */
  legacyResponseFormat: 'text' | 'json' | 'verbose_json';
  /** חותמות זמן שמבקשים מ-whisper-1 (רק עם verbose_json). */
  timestampGranularities?: Array<'word' | 'segment'>;
}

type FetchLike = (
  input: string,
  init: { method: string; headers: Record<string, string>; body: FormData; signal?: AbortSignal },
) => Promise<Response>;

function normalizedLanguage(language?: string): string | undefined {
  if (!language || language === 'auto') return undefined;
  return language;
}

/**
 * האם התשובה של OpenAI אומרת שהמנוע כבר לא קיים או לא זמין.
 * שגיאות אחרות (קובץ פגום, מפתח שגוי, מכסה) לא נחשבות, ולכן לא גורמות למעבר.
 */
export function isRetiredModelError(status: number, bodyText: string): boolean {
  if (status !== 400 && status !== 404 && status !== 410) return false;
  let code = '';
  let message = bodyText || '';
  try {
    const parsed = JSON.parse(bodyText);
    code = String(parsed?.error?.code ?? '');
    message = String(parsed?.error?.message ?? message);
  } catch {
    // התשובה אינה JSON: בודקים את הטקסט עצמו.
  }
  if (code === 'model_not_found' || code === 'model_deprecated' || code === 'model_retired') return true;
  return /\bmodel\b[^.]*\b(does not exist|not found|has been deprecated|is deprecated|no longer (?:available|supported)|has been (?:shut ?down|retired|removed))/i.test(message);
}

/** בונה את גוף הבקשה לכל אחד משני המנועים. */
export function buildOpenAiTranscriptionForm(
  model: string,
  file: Blob,
  fileName: string,
  options: OpenAiTranscriptionOptions,
): FormData {
  const form = new FormData();
  form.append('file', file, fileName);
  form.append('model', model);
  const language = normalizedLanguage(options.language);
  if (model === OPENAI_LEGACY_MODEL) {
    if (language) form.append('language', language);
    form.append('response_format', options.legacyResponseFormat);
    if (options.legacyResponseFormat === 'verbose_json') {
      for (const granularity of options.timestampGranularities ?? []) {
        form.append('timestamp_granularities[]', granularity);
      }
    }
  } else {
    // gpt-transcribe מקבל רשימת שפות (languages) במקום language, ומחזיר json עם text.
    if (language) form.append('languages[]', language);
    form.append('response_format', 'json');
  }
  return form;
}

export interface OpenAiTranscriptionAttempt {
  /** התשובה של הניסיון האחרון. כשהיא לא תקינה, הגוף שלה עדיין ניתן לקריאה. */
  response: Response;
  /** המנוע שענה בניסיון האחרון. */
  model: string;
  /** whisper-1 ענה שהוא כבר לא קיים. */
  legacyRetired: boolean;
}

/**
 * שולח ל-whisper-1. אם OpenAI עונה שהמנוע כבר לא קיים ו-allowSuccessor פעיל, שולח שוב
 * ל-gpt-transcribe. בכל מקרה אחר מחזיר את התשובה של whisper-1 כמו שהיא.
 */
export async function postOpenAiTranscription(
  fetchFn: FetchLike,
  apiKey: string,
  file: Blob,
  fileName: string,
  options: OpenAiTranscriptionOptions,
  allowSuccessor: boolean,
  signal?: AbortSignal,
): Promise<OpenAiTranscriptionAttempt> {
  const send = (model: string) => fetchFn(OPENAI_TRANSCRIPTIONS_URL, {
    method: 'POST',
    headers: { Authorization: `Bearer ${apiKey}` },
    body: buildOpenAiTranscriptionForm(model, file, fileName, options),
    ...(signal ? { signal } : {}),
  });

  const legacy = await send(OPENAI_LEGACY_MODEL);
  if (legacy.ok) return { response: legacy, model: OPENAI_LEGACY_MODEL, legacyRetired: false };

  const bodyText = await legacy.text();
  // הגוף כבר נקרא: מחזירים עותק שאפשר לקרוא שוב, עם אותו קוד ואותן כותרות.
  const replay = new Response(bodyText, { status: legacy.status, statusText: legacy.statusText, headers: legacy.headers });
  const legacyRetired = isRetiredModelError(legacy.status, bodyText);
  if (!legacyRetired || !allowSuccessor) {
    return { response: replay, model: OPENAI_LEGACY_MODEL, legacyRetired };
  }
  const successor = await send(OPENAI_SUCCESSOR_MODEL);
  return { response: successor, model: OPENAI_SUCCESSOR_MODEL, legacyRetired: true };
}

/** קורא את הטקסט מתשובה תקינה, לפי המנוע שענה והפורמט שהתבקש. */
export async function readOpenAiTranscriptionText(
  attempt: OpenAiTranscriptionAttempt,
  options: OpenAiTranscriptionOptions,
): Promise<string> {
  if (attempt.model === OPENAI_LEGACY_MODEL && options.legacyResponseFormat === 'text') {
    return await attempt.response.text();
  }
  const data = await attempt.response.json();
  return typeof data?.text === 'string' ? data.text : '';
}
