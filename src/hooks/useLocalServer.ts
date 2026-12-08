import { shareInFlight } from '@/lib/shareInFlight';
import { readRunReport, type RunReport } from '@/lib/runReport';
import { useState, useEffect, useCallback, useRef } from 'react';
import { appendCudaOptions } from '@/lib/systemTranscribeOptions';
import { debugLog } from '@/lib/debugLogger';
import type { RepairReport } from '@/lib/diarizationNotes';
import { getApiKey } from '@/lib/keyCrypto';
import { fetchLocalServer, isLoopbackUrl, normalizeServerUrl } from '@/lib/serverConfig';
import { getLauncherHealth } from '@/lib/localServerLauncher';
import { dafHintForUpload } from '@/lib/dafHint';
import {
  describeJob, forgetJob, isWorthResuming, jobStreamUrl, readRememberedJob,
  rememberJob, updateJobProgress, type JobSnapshot,
} from '@/lib/transcribeJob';

export interface WordTiming {
  word: string;
  start: number;
  end: number;
  probability?: number;
}

export interface ServerTranscriptionResult {
  text: string;
  wordTimings: WordTiming[];
  duration?: number;
  language?: string;
  model?: string;
  processing_time?: number;
  stats?: TranscriptionStats;
  /** דיבור שהתמלול הראשון דילג עליו והשרת השלים */
  repair?: RepairReport | null;
  /** באילו תנאים רץ: כרגיל, תחת עומס, או מוחלש */
  runReport?: RunReport | null;
}

export interface ModelUpdateInfo {
  model: string;
  installed: boolean;
  local_revision?: string | null;
  remote_revision?: string | null;
  update_available: boolean;
  error?: string;
}

export interface TranscriptionStats {
  rtf: number;              // Real-Time Factor (processing_time / audio_duration)
  file_size: number;        // bytes
  compute_type: string;
  beam_size: number;
  fast_mode: boolean;
  processing_time: number;
  duration: number;
  runReport?: RunReport | null;
}

export interface CudaOptions {
  preset?: string;              // 'fast' | 'balanced' | 'accurate' — server-side preset
  fastMode?: boolean;
  computeType?: string;         // 'float16' | 'int8_float16' | 'int8'
  beamSize?: number;            // 1-5
  noConditionOnPrevious?: boolean;
  vadAggressive?: boolean;
  hotwords?: string;            // comma-separated hotwords for improved recognition
  paragraphThreshold?: number;  // seconds of silence to trigger paragraph break (0=off)
  initialPrompt?: string;       // free-form context prompt fed to Whisper decoder
  loshonKodesh?: boolean;       // when true, server merges torani prompt + hotwords automatically
}

export interface PartialTranscript {
  engine?: 'local-server' | 'gemini';
  text: string;
  wordTimings: WordTiming[];
  progress: number;         // 0-100 real percentage
  audioDuration?: number;
  lastSegEnd?: number;       // last segment end time in seconds (for resume)
  sourceFile?: {
    name: string;
    size: number;
    lastModified: number;
    type: string;
    cloudAudioPath?: string;
    cloudBackedUpAt?: number;
  };
}

export interface LocalServerStreamStatus {
  type: 'uploading' | 'session' | 'queued' | 'loading' | 'preprocessing' | 'info';
  message?: string;
  duration?: number;
  model?: string;
  progress?: number;
  audioSessionId?: string | null;
  reused?: boolean;
  estimatedRtf?: number | null;
}

export interface LocalAudioSession {
  id: string;
  duration: number;
  reused: boolean;
  expiresIn: number;
}

interface ServerStatus {
  status: string;
  device: string;
  gpu: string | null;
  current_model: string | null;
  cached_models: string[];
  downloaded_models: string[];
  available_models: string[];
  model_loading: boolean;
  model_loading_id: string | null;
  model_ready: boolean;
}

/** Key used to persist partial transcription in localStorage */
const PARTIAL_STORAGE_KEY = 'transcription_partial';

/** Debounced localStorage write — max once per 2 seconds */
let _partialSaveTimer: ReturnType<typeof setTimeout> | null = null;
let _lastPartialSaved = 0;
function savePartialDebounced(partial: any) {
  const now = Date.now();
  if (now - _lastPartialSaved >= 2000) {
    localStorage.setItem(PARTIAL_STORAGE_KEY, JSON.stringify(partial));
    _lastPartialSaved = now;
    if (_partialSaveTimer) { clearTimeout(_partialSaveTimer); _partialSaveTimer = null; }
  } else if (!_partialSaveTimer) {
    _partialSaveTimer = setTimeout(() => {
      localStorage.setItem(PARTIAL_STORAGE_KEY, JSON.stringify(partial));
      _lastPartialSaved = Date.now();
      _partialSaveTimer = null;
    }, 2000 - (now - _lastPartialSaved));
  }
}

export type TranscriptionPhase = 'idle' | 'loading-model' | 'transcribing';

/**
 * קורא שורות מתוך חיבור חי, ומחזיר אותן כבר מפורקות.
 *
 * הפירוק עצמו היה כתוב שלוש פעמים, וזה לא היה חוסר אלגנטיות בלבד:
 * הוא כולל חיתוך של שורה שהגיעה חצויה בין שתי מסירות, ובכל מקום שבו
 * הוא מופיע שוב אפשר לשכוח את החיתוך הזה — ואז שורה אחת נבלעת בלי
 * שאיש ישים לב.
 *
 * מוחזרות חבילות ולא שורות בודדות, כדי שהחיבור למשימה והחיבור הישיר
 * יריצו את אותו קוד קריאה בלי לשנות את מבנה הלוח שקורא אותן.
 *
 * שורה שאינה ניתנת לפירוק נזרקת ולא מפילה: שורת סימון ששומרת על
 * החיבור פתוח אינה תוכן, וגם חצי שורה בסוף אינה סיבה לעצור.
 */
async function* readSseBatches(res: Response): AsyncGenerator<any[]> {
  const reader = res.body?.getReader();
  if (!reader) throw new Error('Streaming not supported');

  const decoder = new TextDecoder();
  let buffer = '';
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split('\n');
    buffer = lines.pop() || ''; // שורה חצויה ממתינה למסירה הבאה

    const batch: any[] = [];
    for (const line of lines) {
      if (!line.startsWith('data: ')) continue;
      const raw = line.slice(6).trim();
      if (!raw) continue;
      try { batch.push(JSON.parse(raw)); } catch { /* שורה פגומה — מדלגים */ }
    }
    if (batch.length) yield batch;
  }
}

// ── Client-side serialization queue ──
// The Whisper server has GPU concurrency = 1; sending parallel requests just
// causes 503s. We chain transcription requests on the client so the UI can
// queue up multiple files without hitting OOM or busy errors.
let _transcribeQueueTail: Promise<unknown> = Promise.resolve();
let _transcribeQueueDepth = 0;
type QueueListener = (depth: number) => void;
const _queueListeners = new Set<QueueListener>();
export function getTranscribeQueueDepth(): number {
  return _transcribeQueueDepth;
}
export function subscribeTranscribeQueue(fn: QueueListener): () => void {
  _queueListeners.add(fn);
  fn(_transcribeQueueDepth);
  return () => { _queueListeners.delete(fn); };
}
function _notifyQueue() {
  for (const fn of _queueListeners) {
    try { fn(_transcribeQueueDepth); } catch { /* ignore */ }
  }
}
function enqueueTranscription<T>(task: () => Promise<T>): Promise<T> {
  _transcribeQueueDepth++;
  _notifyQueue();
  const next = _transcribeQueueTail.then(task, task);
  _transcribeQueueTail = next.catch(() => undefined).finally(() => {
    _transcribeQueueDepth = Math.max(0, _transcribeQueueDepth - 1);
    _notifyQueue();
  });
  return next as Promise<T>;
}

export const useLocalServer = () => {
  const [isConnected, setIsConnected] = useState(false);
  const [serverStatus, setServerStatus] = useState<ServerStatus | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [phase, setPhase] = useState<TranscriptionPhase>('idle');
  const [partialTranscript, setPartialTranscript] = useState<PartialTranscript | null>(null);
  const [audioDurationSec, setAudioDurationSec] = useState<number>(0);   // total audio duration (from server 'info' event)
  const [audioProcessedSec, setAudioProcessedSec] = useState<number>(0); // audio seconds already transcribed (from segment 'segEnd')
  const [modelReady, setModelReady] = useState(false);
  const [modelLoading, setModelLoading] = useState(false);
  const pollRef = useRef<ReturnType<typeof setInterval>>();
  const abortRef = useRef<AbortController | null>(null);
  const preloadAbortRef = useRef<AbortController | null>(null);
  // מספר המשימה שרצה כרגע — צריך אותו כדי לעצור אותה בשרת, כי
  // סגירת החיבור לבדה כבר אינה עוצרת אותה.
  const activeJobIdRef = useRef<string | null>(null);

  const getBaseUrl = () => {
    // Prefer decrypted in-memory value (handles encrypted CloudKeySync values)
    const decrypted = getApiKey('whisper_server_url');
    const configured = normalizeServerUrl(decrypted || localStorage.getItem('whisper_server_url'));

    return configured;
  };

  const getApiHeaders = (): Record<string, string> => {
    const key = getApiKey('whisper_api_key');
    const headers: Record<string, string> = key ? { 'X-API-Key': key } : {};
    // Tell server whether to free Ollama VRAM before transcribing
    try {
      const mode = localStorage.getItem('gpu_share_mode') === 'parallel' ? 'parallel' : 'serial';
      headers['X-GPU-Share-Mode'] = mode;
    } catch { /* ignore */ }
    return headers;
  };

  const setDisconnected = useCallback(() => {
    setIsConnected(false);
    setServerStatus(null);
    setModelReady(false);
    setModelLoading(false);
    window.dispatchEvent(new CustomEvent('server-connection-change', { detail: false }));
  }, []);

  const applyConnectedStatus = useCallback((data: ServerStatus) => {
    setServerStatus(data);
    setIsConnected(true);
    setModelReady(data.model_ready ?? false);
    setModelLoading(data.model_loading ?? false);
    window.dispatchEvent(new CustomEvent('server-connection-change', { detail: true }));
  }, []);

  const checkConnection = useCallback(async () => {
    const baseUrl = getBaseUrl();
    const url = `${baseUrl}/health`;
    try {
      // כמה רכיבים בודקים באותו רגע; פנייה אחת מספיקה לכולם
      const data = await shareInFlight(`health:${url}`, async () => {
        const res = await fetchLocalServer(url, { signal: AbortSignal.timeout(3000) });
        return res.ok ? (await res.json()) as ServerStatus : null;
      });
      if (data) {
        applyConnectedStatus(data);
        return true;
      }
    } catch (err) {
      // Only log real failures (not the per-poll noise) so issues stay visible.
      debugLog.error('ServerCheck', `health check failed for ${url}`, err instanceof Error ? err.message : String(err));
    }

    // Hosted app fallback: ask the local launcher (8764) about whisper status.
    // This keeps status/live-mode working even when direct localhost checks are flaky.
    const shouldTryLauncherHealth = (() => {
      if (typeof window === 'undefined') return false;
      const host = window.location.hostname;
      const isLocalPage = host === 'localhost' || host === '127.0.0.1';
      if (isLocalPage) return false;
      return isLoopbackUrl(baseUrl);
    })();

    if (shouldTryLauncherHealth) {
      try {
        const launcher = await getLauncherHealth() as { whisper?: { running?: boolean } } | null;
        if (launcher) {
          if (launcher.whisper?.running) {
            const fallbackStatus: ServerStatus = {
              status: 'ok',
              device: 'cuda',
              gpu: null,
              current_model: null,
              cached_models: [],
              downloaded_models: [],
              available_models: [],
              model_loading: false,
              model_loading_id: null,
              model_ready: true,
            };
            applyConnectedStatus(fallbackStatus);
            return true;
          }
        }
      } catch {
        // Launcher not available — keep disconnected
      }
    }

    setDisconnected();
    return false;
  }, [applyConnectedStatus, setDisconnected]);

  /** Start polling — call this when the CUDA engine is selected.
   *  @param intervalMs  base polling interval (default 10 000 ms)
   *  @param maxDurationMs  if > 0, auto-stop polling after this many ms (0 = unlimited) */
  const startPolling = useCallback((intervalMs = 10000, maxDurationMs = 0) => {
    if (pollRef.current) clearTimeout(pollRef.current as unknown as number);
    // הפעלה חוזרת בלי לנקות השאירה את המאזין הקודם, וכל חזרה ללשונית הפעילה את כולם
    if ((pollRef as any)._visCleanup) (pollRef as any)._visCleanup();
    checkConnection();
    let stopped = false;
    let currentInterval = intervalMs;
    const maxInterval = 60000;
    let consecutiveFails = 0;
    const startedAt = Date.now();

    const poll = async () => {
      // Auto-stop if maxDuration exceeded
      if (maxDurationMs > 0 && Date.now() - startedAt >= maxDurationMs) {
        debugLog.warn('Polling', `Max polling duration reached (${maxDurationMs / 1000}s) — stopping`);
        if (pollRef.current) { clearTimeout(pollRef.current as unknown as number); pollRef.current = undefined; }
        if ((pollRef as any)._visCleanup) { (pollRef as any)._visCleanup(); (pollRef as any)._visCleanup = undefined; }
        return;
      }
      const ok = await checkConnection();
      // בזמן ההמתנה הלשונית הוסתרה או שהבדיקה הופסקה: לא מתזמנים את הבאה
      if (stopped || document.visibilityState === 'hidden') return;
      if (ok) {
        consecutiveFails = 0;
        currentInterval = intervalMs;
      } else {
        consecutiveFails++;
        currentInterval = Math.min(intervalMs * Math.pow(2, consecutiveFails), maxInterval);
      }
      if (pollRef.current) clearTimeout(pollRef.current as unknown as number);
      pollRef.current = setTimeout(poll, currentInterval) as unknown as ReturnType<typeof setInterval>;
    };

    // Pause polling when tab is hidden, resume when visible
    const handleVisibility = () => {
      if (document.visibilityState === 'hidden') {
        if (pollRef.current) { clearTimeout(pollRef.current as unknown as number); pollRef.current = undefined; }
      } else {
        if (pollRef.current) { clearTimeout(pollRef.current as unknown as number); pollRef.current = undefined; }
        void poll();
      }
    };
    document.addEventListener('visibilitychange', handleVisibility);
    pollRef.current = setTimeout(poll, currentInterval) as unknown as ReturnType<typeof setInterval>;

    // Store cleanup for visibility listener
    (pollRef as any)._visCleanup = () => {
      stopped = true;
      document.removeEventListener('visibilitychange', handleVisibility);
    };
  }, [checkConnection]);

  /** Stop polling — call this when the CUDA engine is deselected */
  const stopPolling = useCallback(() => {
    if (pollRef.current) {
      clearTimeout(pollRef.current as unknown as number);
      pollRef.current = undefined;
    }
    if ((pollRef as any)._visCleanup) {
      (pollRef as any)._visCleanup();
      (pollRef as any)._visCleanup = undefined;
    }
  }, []);

  // Cleanup on unmount only
  useEffect(() => {
    return () => {
      if (pollRef.current) clearTimeout(pollRef.current as unknown as number);
      if ((pollRef as any)._visCleanup) (pollRef as any)._visCleanup();
    };
  }, []);

  // ─── Legacy single-shot transcribe (still available for fallback) ───
  const transcribe = async (
    file: File,
    model?: string,
    language: string = 'he'
  ): Promise<ServerTranscriptionResult> => {
    setIsLoading(true);
    setProgress(10);

    try {
      const form = new FormData();
      form.append('file', file, file.name);
      // מסכת ודף לרמז על שמות החכמים (גם כשהשם בלועזית, כמו arachin20)
      form.append('daf_hint', dafHintForUpload(file.name));
      if (model) form.append('model', model);
      form.append('language', language);

      setProgress(30);

      const res = await fetchLocalServer(`${getBaseUrl()}/transcribe`, {
        method: 'POST',
        headers: getApiHeaders(),
        body: form,
      });

      setProgress(90);

      if (!res.ok) {
        const err = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
        throw new Error(err.error || `Server error ${res.status}`);
      }

      const data = await res.json();
      setProgress(100);

      return {
        text: data.text,
        wordTimings: data.wordTimings || [],
        duration: data.duration,
        language: data.language,
        model: data.model,
        processing_time: data.processing_time,
        runReport: readRunReport(data),
      };
    } finally {
      setIsLoading(false);
      setProgress(0);
    }
  };

  // ─── Stage audio: pre-upload to server while model loads in parallel ───
  const stageAudio = async (file: File): Promise<string | null> => {
    try {
      const form = new FormData();
      form.append('file', file, file.name);
      const res = await fetchLocalServer(`${getBaseUrl()}/stage-audio`, {
        method: 'POST',
        headers: getApiHeaders(),
        body: form,
      });
      if (!res.ok) return null;
      const data = await res.json();
      return data.stage_id || null;
    } catch {
      return null;
    }
  };

  /**
   * פותח תמלול כמשימה עם מספר, ומתחבר אליה.
   *
   * למה דרך משימה ולא ישר: בחיבור ישיר התוצאה קיימת רק בחיבור עצמו.
   * סגירת הדף באמצע, מחשב שנרדם או רשת שמהבהבת לשנייה — והעבודה
   * הולכת לאיבוד, גם אם השרת כבר סיים אותה. בקובץ של שעתיים זה
   * אומר לחזור להתחלה.
   *
   * כאן העבודה נפתחת בשרת ומקבלת מספר, המספר נשמר במחשב, והחיבור
   * אליו הוא דבר נפרד שאפשר לפתוח שוב. הזרם שחוזר מכיל בדיוק את
   * אותן שורות, ולכן אין כאן מסלול שני שצריך לתחזק.
   *
   * אם השרת לא מכיר את האפשרות הזאת — למשל גרסה ישנה יותר — חוזרים
   * לחיבור הישיר. עדיף תמלול שלא שורד סגירה מתמלול שלא עובד.
   */
  const openTranscribeStream = async (
    form: FormData,
    signal: AbortSignal,
    fileName = '',
  ): Promise<Response> => {
    const streamUrl = `${getBaseUrl()}/transcribe-stream`;
    const jobForm = form;
    jobForm.set('background', '1');

    const opened = await fetchLocalServer(streamUrl, {
      method: 'POST',
      headers: getApiHeaders(),
      body: jobForm,
      signal,
    });

    // שגיאה חוזרת כמו שהיא, כדי שהטיפול הקיים בה — למשל קובץ שמע
    // שפג זמנו — ימשיך לעבוד בלי שינוי.
    if (!opened.ok) return opened;

    let jobId = '';
    try {
      jobId = (await opened.clone().json())?.job_id || '';
    } catch {
      jobId = '';
    }

    if (!jobId) {
      debugLog.warn('CUDA', 'השרת לא החזיר מספר משימה — עובר לחיבור ישיר');
      jobForm.delete('background');
      activeJobIdRef.current = null;
      return fetchLocalServer(streamUrl, {
        method: 'POST',
        headers: getApiHeaders(),
        body: jobForm,
        signal,
      });
    }

    activeJobIdRef.current = jobId;
    rememberJob({ jobId, fileName, startedAt: Date.now(), received: 0 });
    debugLog.info('CUDA', `משימת תמלול ${jobId} נפתחה`);

    return fetchLocalServer(jobStreamUrl(getBaseUrl(), jobId, 0), {
      method: 'GET',
      headers: getApiHeaders(),
      signal,
    });
  };

  // ─── Parallel: stage audio + preload model simultaneously, then transcribe ───
  const transcribeStreamParallel = async (
    file: File,
    model?: string,
    language: string = 'he',
    onPartial?: (partial: PartialTranscript) => void,
    resumeFrom?: { startFrom: number; existingText: string; existingWords: WordTiming[] },
    cudaOptions?: CudaOptions,
  ): Promise<ServerTranscriptionResult> => {
    return enqueueTranscription(async () => {
    setIsLoading(true);
    setPhase('loading-model');
    setProgress(0);
    setPartialTranscript(null);

    if (!resumeFrom) {
      localStorage.removeItem(PARTIAL_STORAGE_KEY);
    }

    const ct = cudaOptions?.computeType || localStorage.getItem('cuda_compute_type') || undefined;

    // 1. PARALLEL: stage audio + ensure model is loaded
    debugLog.info('CUDA', 'Starting parallel stage + preload...');
    const [stageId] = await Promise.all([
      stageAudio(file),
      // Only preload if model not ready (preloadModelStream is a no-op if already cached)
      !modelReady ? preloadModelStream(model, ct).catch(() => ({ ready: false })) : Promise.resolve({ ready: true }),
    ]);
    debugLog.info('CUDA', `Stage: ${stageId ? 'OK' : 'FAILED'}, model ready: ${modelReady}`);

    // 2. Build form — use stage_id if available, otherwise fall back to normal upload
    const form = new FormData();
    if (stageId) {
      form.append('stage_id', stageId);
    } else {
      form.append('file', file, file.name);
    }
    // כשהקובץ הועלה מראש (stage_id) השרת לא רואה את שם הקובץ, ולכן הרמז נשלח במפורש
    form.append('daf_hint', dafHintForUpload(file.name));
    if (model) form.append('model', model);
    form.append('language', language);
    if (resumeFrom) {
      form.append('start_from', String(resumeFrom.startFrom));
    }
    appendCudaOptions(form, cudaOptions);

    const prefixText = resumeFrom?.existingText ? [resumeFrom.existingText] : [];
    const prefixWords = resumeFrom?.existingWords ? [...resumeFrom.existingWords] : [];

    // 3. Stream transcription (model should already be loaded)
    try {
      abortRef.current = new AbortController();
      setPhase('transcribing');

      const res = await openTranscribeStream(form, abortRef.current.signal, file.name);

      if (!res.ok) {
        const err = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
        if (res.status === 503) {
          throw new Error('המודל עדיין לא מוכן — נסה שוב בעוד כמה שניות');
        }
        throw new Error(err.error || `Server error ${res.status}`);
      }

      const accText: string[] = [...prefixText];
      const accWords: WordTiming[] = [...prefixWords];
      let audioDuration = 0;
      let resolvedModel = model;
      let lastSegEnd = resumeFrom?.startFrom || 0;
      let finalResult: ServerTranscriptionResult | null = null;
      let received = 0;

      for await (const batch of readSseBatches(res)) {
        for (const evt of batch) {
          received++;
          updateJobProgress(received);

          if (evt.type === 'loading') {
            setPhase('loading-model');
          } else if (evt.type === 'info') {
            audioDuration = evt.duration || 0;
            setAudioDurationSec(audioDuration);
            setAudioProcessedSec(0);
            if (evt.model) resolvedModel = evt.model;
            setPhase('transcribing');
          } else if (evt.type === 'segment') {
            setPhase('transcribing');
            if (evt.paragraphBreak) accText.push('\n\n');
            accText.push(evt.text);
            if (evt.words) accWords.push(...evt.words);
            if (evt.segEnd) {
              lastSegEnd = evt.segEnd;
              setAudioProcessedSec(evt.segEnd);
            }
            const realProgress = evt.progress ?? 0;
            setProgress(realProgress);
            const partial: PartialTranscript = {
              engine: 'local-server',
              text: accText.join(' '),
              wordTimings: [...accWords],
              progress: realProgress,
              audioDuration,
              lastSegEnd,
              sourceFile: {
                name: file.name,
                size: file.size,
                lastModified: file.lastModified,
                type: file.type,
              },
            };
            setPartialTranscript(partial);
            onPartial?.(partial);
            savePartialDebounced(partial);
          } else if (evt.type === 'done') {
            setProgress(100);
            const fullText = resumeFrom?.existingText
              ? resumeFrom.existingText + ' ' + evt.text
              : evt.text;
            const fullTimings = resumeFrom?.existingWords
              ? [...resumeFrom.existingWords, ...(evt.wordTimings || [])]
              : (evt.wordTimings || []);
            finalResult = {
              text: fullText,
              wordTimings: fullTimings,
              duration: evt.duration,
              language: evt.language,
              model: evt.model,
              processing_time: evt.processing_time,
              repair: evt.repair ?? null,
              runReport: readRunReport(evt),
              stats: evt.rtf != null ? {
                rtf: evt.rtf,
                file_size: evt.file_size,
                compute_type: evt.compute_type,
                beam_size: evt.beam_size,
                fast_mode: evt.fast_mode,
                processing_time: evt.processing_time,
                duration: evt.duration,
                runReport: readRunReport(evt),
              } : undefined,
            };
            localStorage.removeItem(PARTIAL_STORAGE_KEY);
            // התמלול כאן על המסך, ולכן אין יותר משימה לחזור אליה.
            // בלי זה, פתיחה הבאה של הדף הייתה מציעה לחזור לתמלול
            // שכבר מוצג — וזה נראה כמו תקלה.
            forgetJob();
            activeJobIdRef.current = null;
          } else if (evt.type === 'error') {
            throw new Error(evt.error || 'Server transcription error');
          }
        }
      }

      if (finalResult) return finalResult;
      if (accText.length > 0) {
        return {
          text: accText.join(' '),
          wordTimings: accWords,
          duration: audioDuration,
          model: resolvedModel,
        };
      }
      throw new Error('Stream ended without results');
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        throw new Error('CANCELLED');
      }
      throw err;
    } finally {
      setIsLoading(false);
      setPhase('idle');
      abortRef.current = null;
    }
    });
  };

  // ─── Streaming transcribe with real progress + incremental saves ───
  const transcribeStream = async (
    file: File,
    model?: string,
    language: string = 'he',
    onPartial?: (partial: PartialTranscript) => void,
    resumeFrom?: { startFrom: number; existingText: string; existingWords: WordTiming[] },
    cudaOptions?: CudaOptions,
    onStatus?: (status: LocalServerStreamStatus) => void,
    audioSessionId?: string | null,
  ): Promise<ServerTranscriptionResult> => {
    return enqueueTranscription(async () => {
    setIsLoading(true);
    setPhase('loading-model');
    setProgress(resumeFrom ? Math.round((resumeFrom.startFrom / 1) * 0) : 0);
    setPartialTranscript(null);

    // Only clear partial if not resuming
    if (!resumeFrom) {
      localStorage.removeItem(PARTIAL_STORAGE_KEY);
    }

    const form = new FormData();
    if (audioSessionId) form.append('audio_session_id', audioSessionId);
    else form.append('file', file, file.name);
    // שם הקובץ גם כשהקובץ עצמו כבר בשרת: ממנו השרת מזהה מסכת ודף לרמז על שמות החכמים
    form.append('daf_hint', dafHintForUpload(file.name));
    if (model) form.append('model', model);
    form.append('language', language);
    if (resumeFrom) {
      form.append('start_from', String(resumeFrom.startFrom));
    }
    appendCudaOptions(form, cudaOptions);

    // Prepend existing text/words when resuming
    const prefixText = resumeFrom?.existingText ? [resumeFrom.existingText] : [];
    const prefixWords = resumeFrom?.existingWords ? [...resumeFrom.existingWords] : [];

    try {
      abortRef.current = new AbortController();
      const streamUrl = `${getBaseUrl()}/transcribe-stream`;
      onStatus?.(audioSessionId
        ? { type: 'session', audioSessionId, reused: true, message: 'Reusing audio already stored on the CUDA server' }
        : { type: 'uploading', message: 'Uploading audio to CUDA server' });

      let res = await openTranscribeStream(form, abortRef.current.signal, file.name);

      if (res.status === 410 && audioSessionId) {
        onStatus?.({ type: 'session', audioSessionId: null, message: 'Audio session expired; uploading again' });
        const replacement = await createAudioSession(file, (uploadProgress) => {
          onStatus?.({ type: 'uploading', progress: uploadProgress, message: 'Uploading audio to CUDA server' });
        });
        form.delete('audio_session_id');
        if (replacement) {
          form.append('audio_session_id', replacement.id);
          onStatus?.({
            type: 'session',
            audioSessionId: replacement.id,
            duration: replacement.duration,
            reused: replacement.reused,
            message: 'Audio is ready on the CUDA server',
          });
        } else {
          form.append('file', file, file.name);
        }
        res = await openTranscribeStream(form, abortRef.current.signal, file.name);
      }

      if (!res.ok) {
        const err = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
        throw new Error(err.error || `Server error ${res.status}`);
      }

      const accText: string[] = [...prefixText];
      const accWords: WordTiming[] = [...prefixWords];
      let audioDuration = 0;
      let resolvedModel = model; // track model from SSE info event
      let lastSegEnd = resumeFrom?.startFrom || 0;
      let finalResult: ServerTranscriptionResult | null = null;
      let received = 0;

      for await (const batch of readSseBatches(res)) {
        for (const evt of batch) {
          received++;
          updateJobProgress(received);

          debugLog.info('CUDA-SSE', `event: ${evt.type}`, evt.type === 'segment' ? `progress=${evt.progress}% words=${evt.words?.length}` : evt);

          if (evt.type === 'source') {
            audioDuration = evt.duration || 0;
            setAudioDurationSec(audioDuration);
            onStatus?.({
              type: 'session',
              audioSessionId: evt.audio_session_id || audioSessionId || null,
              duration: audioDuration,
              reused: Boolean(evt.session_reused),
              estimatedRtf: evt.estimated_rtf ?? null,
              message: evt.session_reused ? 'Reusing audio already stored on the CUDA server' : 'Audio source is ready',
            });
          } else if (evt.type === 'queued') {
            onStatus?.({ type: 'queued', message: evt.message });
          } else if (evt.type === 'loading') {
            setPhase('loading-model');
            onStatus?.({ type: 'loading', message: evt.message, model: evt.model });
          } else if (evt.type === 'preprocessing') {
            onStatus?.({
              type: 'preprocessing',
              message: evt.message,
              duration: evt.duration || audioDuration,
              estimatedRtf: evt.estimated_rtf ?? null,
            });
          } else if (evt.type === 'info') {
            audioDuration = evt.duration || 0;
            setAudioDurationSec(audioDuration);
            setAudioProcessedSec(0);
            if (evt.model) resolvedModel = evt.model;
            setPhase('transcribing');
            onStatus?.({ type: 'info', duration: audioDuration, model: evt.model });
          } else if (evt.type === 'segment') {
            setPhase('transcribing'); // ensure phase transitions even if info event was missed
            if (evt.paragraphBreak) accText.push('\n\n');
            accText.push(evt.text);
            if (evt.words) accWords.push(...evt.words);
            if (evt.segEnd) {
              lastSegEnd = evt.segEnd;
              setAudioProcessedSec(evt.segEnd);
            }

            const realProgress = evt.progress ?? 0;
            setProgress(realProgress);

            const partial: PartialTranscript = {
              engine: 'local-server',
              text: accText.join(' '),
              wordTimings: [...accWords],
              progress: realProgress,
              audioDuration,
              lastSegEnd,
              sourceFile: {
                name: file.name,
                size: file.size,
                lastModified: file.lastModified,
                type: file.type,
              },
            };
            setPartialTranscript(partial);
            onPartial?.(partial);

            // Persist partial to localStorage for crash recovery (debounced)
            savePartialDebounced(partial);
          } else if (evt.type === 'done') {

            setProgress(100);
            // When resuming, merge with prefix text
            const fullText = resumeFrom?.existingText
              ? resumeFrom.existingText + ' ' + evt.text
              : evt.text;
            const fullTimings = resumeFrom?.existingWords
              ? [...resumeFrom.existingWords, ...(evt.wordTimings || [])]
              : (evt.wordTimings || []);
            finalResult = {
              text: fullText,
              wordTimings: fullTimings,
              duration: evt.duration,
              language: evt.language,
              model: evt.model,
              processing_time: evt.processing_time,
              repair: evt.repair ?? null,
              runReport: readRunReport(evt),
              stats: evt.rtf != null ? {
                rtf: evt.rtf,
                file_size: evt.file_size,
                compute_type: evt.compute_type,
                beam_size: evt.beam_size,
                fast_mode: evt.fast_mode,
                processing_time: evt.processing_time,
                duration: evt.duration,
                runReport: readRunReport(evt),
              } : undefined,
            };
            // Clear partial — we have the full result
            localStorage.removeItem(PARTIAL_STORAGE_KEY);
            // התמלול כאן על המסך, ולכן אין יותר משימה לחזור אליה.
            // בלי זה, פתיחה הבאה של הדף הייתה מציעה לחזור לתמלול
            // שכבר מוצג — וזה נראה כמו תקלה.
            forgetJob();
            activeJobIdRef.current = null;
          } else if (evt.type === 'error') {
            throw new Error(evt.error || 'Server transcription error');
          }
        }
      }

      if (finalResult) return finalResult;

      // If stream ended without 'done' event, use accumulated data
      if (accText.length > 0) {
        return {
          text: accText.join(' '),
          wordTimings: accWords,
          duration: audioDuration,
          model: resolvedModel,
        };
      }

      debugLog.warn('CUDA', 'Stream ended without results (no accText)');
      throw new Error('Stream ended without results');
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {

        throw new Error('CANCELLED');
      }
      debugLog.error('CUDA', 'transcribeStream error', err instanceof Error ? err.message : String(err));
      throw err;
    } finally {

      setIsLoading(false);
      setPhase('idle');
      abortRef.current = null;
    }
    });
  };

  /**
   * Recover a partial transcript from a previous interrupted session.
   * Returns null if nothing was saved.
   */
  const recoverPartial = useCallback((): PartialTranscript | null => {
    try {
      const raw = localStorage.getItem(PARTIAL_STORAGE_KEY);
      if (!raw) return null;
      return JSON.parse(raw) as PartialTranscript;
    } catch {
      return null;
    }
  }, []);

  const clearPartial = () => {
    localStorage.removeItem(PARTIAL_STORAGE_KEY);
    setPartialTranscript(null);
  };

  /**
   * עוצר את התמלול.
   *
   * שים לב: ניתוק החיבור לבדו כבר אינו עוצר כלום. העבודה רצה בשרת
   * ואינה תלויה בחיבור — זה בדיוק מה שמאפשר לסגור את הדף ולא לאבד
   * אותה. לכן צריך לומר לשרת במפורש לעצור, אחרת לחיצה על "עצור"
   * רק מכבה את התצוגה והעבודה ממשיכה לתפוס את כרטיס המסך עד הסוף.
   */
  const cancelStream = () => {
    const jobId = activeJobIdRef.current;
    if (jobId) {
      fetchLocalServer(`${getBaseUrl()}/transcribe-job/${encodeURIComponent(jobId)}/cancel`, {
        method: 'POST',
        headers: getApiHeaders(),
      }).catch(() => { /* השרת אינו זמין — הניתוק לפחות מכבה את התצוגה */ });
      activeJobIdRef.current = null;
    }
    forgetJob();
    if (abortRef.current) {
      abortRef.current.abort();
    }
    setIsLoading(false);
    setProgress(0);
    setAudioDurationSec(0);
    setAudioProcessedSec(0);
  };

  /**
   * עוצר משימה לפי מספרה.
   *
   * נחוץ בנפרד מהעצירה הרגילה: דף שנפתח מחדש אינו מחזיק את מספר
   * המשימה בזיכרון שלו, ולכן בלי זה לא הייתה שום דרך לעצור תמלול
   * שרץ מפתיחה קודמת — הוא היה תופס את כרטיס המסך עד שיגמור.
   */
  const cancelJob = useCallback(async (jobId: string): Promise<boolean> => {
    try {
      const res = await fetchLocalServer(
        `${getBaseUrl()}/transcribe-job/${encodeURIComponent(jobId)}/cancel`,
        { method: 'POST', headers: getApiHeaders() },
      );
      return res.ok;
    } catch {
      return false;
    } finally {
      forgetJob();
      if (activeJobIdRef.current === jobId) activeJobIdRef.current = null;
    }
  }, []);

  /**
   * האם יש תמלול שממתין מפתיחה קודמת של הדף.
   *
   * זה החלק שהופך את כל העבודה למשהו שימושי: בלעדיו העבודה אמנם
   * שורדת בשרת, אבל המשתמש אינו יודע עליה והיא עדיין אבודה מבחינתו.
   *
   * מחזיר כלום כשאין מה להציע — אין משימה שמורה, השרת אינו עונה,
   * המשימה כבר נמחקה משם, או שהיא נפלה בשגיאה.
   */
  const findResumableJob = useCallback(async (): Promise<
    { jobId: string; fileName: string; received: number; snapshot: JobSnapshot; description: string } | null
  > => {
    const remembered = readRememberedJob();
    if (!remembered) return null;

    let snapshot: JobSnapshot | null = null;
    try {
      const res = await fetchLocalServer(
        `${getBaseUrl()}/transcribe-job/${encodeURIComponent(remembered.jobId)}`,
        { headers: getApiHeaders(), signal: AbortSignal.timeout(5000) },
      );
      if (res.status === 404) {
        // השרת כבר לא מכיר אותה. רשומה שנשארת תחזור ותפריע בכל פתיחה.
        forgetJob();
        return null;
      }
      if (!res.ok) return null;
      snapshot = await res.json();
    } catch {
      // השרת אינו זמין כרגע. לא מוחקים — ייתכן שהוא יעלה עוד מעט.
      return null;
    }

    if (!isWorthResuming(snapshot)) {
      forgetJob();
      return null;
    }

    return {
      jobId: remembered.jobId,
      fileName: remembered.fileName,
      received: remembered.received,
      snapshot: snapshot!,
      description: describeJob(snapshot!, remembered.fileName),
    };
  }, []);

  /**
   * מתחבר לתמלול שממתין, ומחזיר את התוצאה כשהוא נגמר.
   *
   * ההתחברות היא מההתחלה ולא מהמקום שנשמר, בכוונה: דף שנפתח מחדש
   * אין לו את הטקסט שהצטבר, ולכן הוא צריך את הכל. המקום השמור מיועד
   * לחיבור שנפל לרגע וחוזר באותו דף.
   */
  const attachToJob = useCallback(async (
    jobId: string,
    onPartial?: (partial: PartialTranscript) => void,
    fromIndex = 0,
  ): Promise<ServerTranscriptionResult> => {
    setIsLoading(true);
    setPhase('transcribing');
    activeJobIdRef.current = jobId;
    abortRef.current = new AbortController();

    const accText: string[] = [];
    const accWords: WordTiming[] = [];
    let audioDuration = 0;
    let resolvedModel = '';
    let lastSegEnd = 0;
    let received = Math.max(0, fromIndex);
    let finalResult: ServerTranscriptionResult | null = null;

    try {
      const res = await fetchLocalServer(jobStreamUrl(getBaseUrl(), jobId, received), {
        headers: getApiHeaders(),
        signal: abortRef.current.signal,
      });
      if (!res.ok) throw new Error(`לא ניתן להתחבר למשימה (${res.status})`);

      for await (const batch of readSseBatches(res)) {
        for (const evt of batch) {
          received++;
          updateJobProgress(received);

          if (evt.type === 'info' || evt.type === 'source') {
            if (evt.duration) {
              audioDuration = evt.duration;
              setAudioDurationSec(audioDuration);
            }
            if (evt.model) resolvedModel = evt.model;
          } else if (evt.type === 'segment') {
            if (evt.paragraphBreak) accText.push('\n\n');
            accText.push(evt.text);
            if (evt.words) accWords.push(...evt.words);
            if (evt.segEnd) {
              lastSegEnd = evt.segEnd;
              setAudioProcessedSec(evt.segEnd);
            }
            setProgress(evt.progress ?? 0);
            const partial: PartialTranscript = {
              engine: 'local-server',
              text: accText.join(' '),
              wordTimings: [...accWords],
              progress: evt.progress ?? 0,
              audioDuration,
              lastSegEnd,
            };
            setPartialTranscript(partial);
            onPartial?.(partial);
          } else if (evt.type === 'done') {
            setProgress(100);
            finalResult = {
              text: evt.text,
              wordTimings: evt.wordTimings || [],
              duration: evt.duration,
              language: evt.language,
              model: evt.model,
              processing_time: evt.processing_time,
              repair: evt.repair ?? null,
              runReport: readRunReport(evt),
            };
          } else if (evt.type === 'error') {
            throw new Error(evt.error || 'שגיאה בתמלול');
          }
        }
      }

      if (finalResult) {
        forgetJob();
        return finalResult;
      }
      if (accText.length > 0) {
        return {
          text: accText.join(' '),
          wordTimings: accWords,
          duration: audioDuration,
          model: resolvedModel,
        };
      }
      throw new Error('ההתחברות נגמרה בלי תוצאה');
    } finally {
      setIsLoading(false);
      setPhase('idle');
      abortRef.current = null;
      activeJobIdRef.current = null;
    }
  }, []);

  const loadModel = async (modelId: string) => {
    const res = await fetchLocalServer(`${getBaseUrl()}/load-model`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getApiHeaders() },
      body: JSON.stringify({ model: modelId }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ error: 'Failed' }));
      throw new Error(err.error);
    }
    await checkConnection(); // Refresh status
  };

  const downloadModel = async (modelId: string) => {
    const res = await fetchLocalServer(`${getBaseUrl()}/download-model`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getApiHeaders() },
      body: JSON.stringify({ model: modelId }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ error: 'Failed' }));
      throw new Error(err.error);
    }
    await checkConnection(); // Refresh status
  };

  const createAudioSession = useCallback((
    file: File,
    onUploadProgress?: (progress: number) => void,
  ): Promise<LocalAudioSession | null> => new Promise((resolve) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${getBaseUrl()}/audio-sessions`);
    const headers = getApiHeaders();
    for (const [key, value] of Object.entries(headers)) xhr.setRequestHeader(key, value);
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) {
        onUploadProgress?.(Math.min(100, Math.round((event.loaded / event.total) * 100)));
      }
    };
    xhr.onerror = () => resolve(null);
    xhr.ontimeout = () => resolve(null);
    xhr.onload = () => {
      if (xhr.status < 200 || xhr.status >= 300) {
        resolve(null);
        return;
      }
      try {
        const data = JSON.parse(xhr.responseText);
        resolve({
          id: data.audio_session_id,
          duration: Number(data.duration || 0),
          reused: Boolean(data.reused),
          expiresIn: Number(data.expires_in || 0),
        });
      } catch {
        resolve(null);
      }
    };
    const form = new FormData();
    form.append('file', file, file.name);
    xhr.send(form);
  }), []);

  const releaseAudioSession = useCallback(async (audioSessionId: string): Promise<void> => {
    try {
      await fetchLocalServer(`${getBaseUrl()}/audio-sessions/${encodeURIComponent(audioSessionId)}`, {
        method: 'DELETE',
        headers: getApiHeaders(),
      });
    } catch {
      // The server TTL remains the final cleanup guarantee.
    }
  }, []);

  const checkModelUpdates = async (modelIds: string[]): Promise<ModelUpdateInfo[]> => {
    const res = await fetchLocalServer(`${getBaseUrl()}/model-updates`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getApiHeaders() },
      body: JSON.stringify({ models: modelIds }),
      signal: AbortSignal.timeout(60000),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
      throw new Error(err.error || `Update check failed (${res.status})`);
    }
    const data = await res.json();
    return data.updates || [];
  };

  const shutdownServer = useCallback(async () => {
    try {
      await fetchLocalServer(`${getBaseUrl()}/shutdown`, { method: 'POST', headers: getApiHeaders(), signal: AbortSignal.timeout(3000) });
    } catch {
      // Expected — server dies before responding
    }
    setIsConnected(false);
    setServerStatus(null);
  }, []);

  const warmupServer = useCallback(async () => {
    try {
      const res = await fetchLocalServer(`${getBaseUrl()}/warmup`, { method: 'POST', headers: getApiHeaders(), signal: AbortSignal.timeout(30000) });
      if (res.ok) {
        const data = await res.json();
        return data.warmup_time as number;
      }
    } catch {
      // Server not available
    }
    return null;
  }, []);

  /** Preload model via SSE — returns a promise that resolves when the model is ready */
  const preloadModelStream = useCallback(async (
    modelId?: string,
    computeType?: string,
    onProgress?: (message: string) => void,
  ): Promise<{ ready: boolean; elapsed?: number }> => {
    const model = modelId || localStorage.getItem('preferred_local_model') || undefined;
    const ct = computeType || localStorage.getItem('cuda_compute_type') || undefined;

    setModelLoading(true);
    preloadAbortRef.current = new AbortController();

    try {
      const res = await fetchLocalServer(`${getBaseUrl()}/preload-stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...getApiHeaders() },
        body: JSON.stringify({ model, compute_type: ct }),
        signal: preloadAbortRef.current.signal,
      });

      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }

      let result: { ready: boolean; elapsed?: number } = { ready: false };
      for await (const batch of readSseBatches(res)) {
        for (const evt of batch) {

          if (evt.type === 'progress') {
            onProgress?.(evt.message || 'Loading...');
          } else if (evt.type === 'status') {
            if (evt.status === 'ready') {
              setModelReady(true);
              setModelLoading(false);
              result = { ready: true, elapsed: evt.elapsed };
              onProgress?.(evt.message || 'Model ready');
            } else if (evt.status === 'loading') {
              onProgress?.(evt.message || 'Loading...');
            } else if (evt.status === 'error') {
              setModelLoading(false);
              result = { ready: false };
              onProgress?.(evt.message || 'Error');
            } else if (evt.status === 'cancelled') {
              setModelReady(false);
              setModelLoading(false);
              result = { ready: false };
              onProgress?.(evt.message || 'Model loading cancelled');
            }
          }
        }
      }

      return result;
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        return { ready: false };
      }
      throw err;
    } finally {
      setModelLoading(false);
      preloadAbortRef.current = null;
      await checkConnection(); // Refresh status
    }
  }, [checkConnection]);

  const cancelPreload = useCallback(async () => {
    try {
      await fetchLocalServer(`${getBaseUrl()}/cancel-model-load`, {
        method: 'POST',
        headers: getApiHeaders(),
        signal: AbortSignal.timeout(5000),
      });
    } catch {
      // Still abort the local stream if the server disconnected.
    }
    if (preloadAbortRef.current) {
      preloadAbortRef.current.abort();
    }
    setModelReady(false);
    setModelLoading(false);
  }, []);

  const saveRecoveryPartial = useCallback((partial: PartialTranscript) => {
    localStorage.setItem(PARTIAL_STORAGE_KEY, JSON.stringify(partial));
    setPartialTranscript(partial);
  }, []);

  const updatePartialCloudBackup = useCallback((cloudAudioPath: string): PartialTranscript | null => {
    const partial = recoverPartial();
    if (!partial?.sourceFile) return partial;
    const updated: PartialTranscript = {
      ...partial,
      sourceFile: {
        ...partial.sourceFile,
        cloudAudioPath,
        cloudBackedUpAt: Date.now(),
      },
    };
    localStorage.setItem(PARTIAL_STORAGE_KEY, JSON.stringify(updated));
    setPartialTranscript(updated);
    return updated;
  }, [recoverPartial]);

  return {
    isConnected,
    serverStatus,
    isLoading,
    progress,
    phase,
    partialTranscript,
    audioDurationSec,
    audioProcessedSec,
    modelReady,
    modelLoading,
    transcribe,
    transcribeStream,
    transcribeStreamParallel,
    stageAudio,
    createAudioSession,
    releaseAudioSession,
    cancelStream,
    findResumableJob,
    attachToJob,
    cancelJob,
    forgetActiveJob: forgetJob,
    recoverPartial,
    saveRecoveryPartial,
    updatePartialCloudBackup,
    clearPartial,
    loadModel,
    downloadModel,
    checkModelUpdates,
    preloadModelStream,
    cancelPreload,
    checkConnection,
    startPolling,
    stopPolling,
    shutdownServer,
    warmupServer,
    getBaseUrl,
  };
};
