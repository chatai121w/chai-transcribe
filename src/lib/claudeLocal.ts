/**
 * עריכת טקסט במודלי קלוד — דרך שרת התמלול המקומי.
 *
 * למה לא דרך הענן של האתר: נתיב הענן יודע לדבר רק עם גוגל. כשמבקשים ממנו
 * מודל אחר, מסד הנתונים מחליף אותו בשקט במודל של גוגל — מי שבחר "קלוד" קיבל
 * מודל אחר בלי לדעת. לכן כל בקשה למודל של קלוד מנותבת לכאן, ואם השרת המקומי
 * כבוי המשתמש מקבל הודעה ברורה במקום תוצאה ממודל אחר.
 *
 * המפתח של קלוד נשאר במחשב (בקובץ מקומי שהשרת קורא) ואינו עובר דרך הדפדפן.
 */
import { buildHebrewGuardPrefix } from '@/lib/hebrewGuard';
import { getApiKey } from '@/lib/keyCrypto';
import { ACTION_PROMPTS, TONE_PROMPTS } from '@/lib/prompts';
import { fetchLocalServer, getServerUrl } from '@/lib/serverConfig';

export interface ClaudeEditParams {
  text: string;
  action: string;
  model: string;
  customPrompt?: string;
  toneStyle?: string;
  targetLanguage?: string;
  /** תמלול שני של אותה הקלטה, ממנוע אחר. רק בתיקון שיעור תורה ("דיוק מרבי"). */
  secondText?: string;
  /** תמלול שלישי של אותה הקלטה, ממנוע נוסף. רק יחד עם secondText. */
  thirdText?: string;
  /** חצי מחיר: עיבוד לא דחוף ברקע (דקות עד שעה). רק בתיקון שנחתך לקטעים. */
  batch?: boolean;
  signal?: AbortSignal;
}

export interface ClaudeEditResult {
  text: string;
  /** כמה קטעים נקטעו בגלל תקרת האורך ונשארו ללא תיקון */
  truncated: number;
  dollars: number;
}

export function isClaudeModel(model?: string | null): boolean {
  return !!model && /(^|[/:])claude-/i.test(model);
}

/** השם כפי שהשרת מכיר אותו: בלי "cloud:" ובלי "anthropic/". */
export function claudeModelId(model: string): string {
  return model.replace(/^cloud:/, '').replace(/^anthropic\//, '');
}

/**
 * ההנחיה שתישלח. לתיקון שיעור תורה נשלח הנוסח שנמדד, בדיוק כפי שהוא — בלי
 * תוספות לפניו או אחריו, כי כל תוספת היא שינוי שלא נמדד.
 */
export function claudeSystemPrompt(params: Pick<ClaudeEditParams, 'action' | 'customPrompt' | 'toneStyle' | 'targetLanguage' | 'secondText' | 'thirdText'>): string {
  const { action, customPrompt, toneStyle, targetLanguage } = params;
  if (action === 'fix_torah_lesson') {
    // עם תמלול שני נשלח הנוסח שמסביר למתקן מה לעשות בשני התמלולים. בלעדיו — הנוסח הרגיל.
    if (claudeThirdText(params)) return ACTION_PROMPTS.fix_torah_lesson_witness3;
    return claudeSecondText(params) ? ACTION_PROMPTS.fix_torah_lesson_witness : ACTION_PROMPTS.fix_torah_lesson;
  }

  let base: string;
  if ((action === 'custom' || action === 'translate') && customPrompt) base = customPrompt;
  else if (action === 'tone') base = TONE_PROMPTS[toneStyle || 'formal'] || TONE_PROMPTS.formal;
  else base = ACTION_PROMPTS[action] || ACTION_PROMPTS.improve;

  const guard = buildHebrewGuardPrefix(action);
  let prompt = guard ? `${guard}\n${base}` : base;
  if (targetLanguage) prompt += `\nהחזר את הטקסט בשפה: ${targetLanguage}`;
  return `${prompt}\nהחזר את הטקסט הסופי בלבד, ללא הסברים.`;
}

/**
 * רק תיקון שיעור תורה נחתך לקטעים — כך הוא נמדד. שאר הפעולות נשלחות שלמות,
 * כי חיתוך היה מוחק את חלוקת הפסקאות הקיימת או שובר סיכום.
 */
export function claudeUsesChunks(action: string): boolean {
  // פרקים וכותרות: שיעור ארוך נחתך לקטעים, כמו בתיקון, כדי שהתשובה לא תיקטע באמצע
  return action === 'fix_torah_lesson' || action === 'chapters_headings';
}

/** התמלול השני שיישלח, או מחרוזת ריקה. הוא נתמך רק בתיקון שיעור תורה, כי רק שם הוא נמדד. */
export function claudeSecondText(params: Pick<ClaudeEditParams, 'action' | 'secondText'>): string {
  return params.action === 'fix_torah_lesson' ? (params.secondText || '').trim() : '';
}

/** התמלול השלישי שיישלח: רק בתיקון שיעור תורה, ורק כשיש גם תמלול שני. */
export function claudeThirdText(params: Pick<ClaudeEditParams, 'action' | 'secondText' | 'thirdText'>): string {
  return claudeSecondText(params) ? (params.thirdText || '').trim() : '';
}

/** מפתח קבוע לטקסט, כדי לזכור עבודה בחצי מחיר שעוד רצה גם אחרי סגירת העורך. */
export function pendingJobKey(text: string): string {
  let hash = 0;
  for (let i = 0; i < text.length; i += 1) hash = (hash * 31 + text.charCodeAt(i)) | 0;
  return `claude-batch-job:${text.length}:${hash}`;
}

export function readPendingJob(text: string): string | null {
  try { return localStorage.getItem(pendingJobKey(text)); } catch { return null; }
}

function rememberJob(text: string, job: string | null): void {
  try {
    if (job) localStorage.setItem(pendingJobKey(text), job);
    else localStorage.removeItem(pendingJobKey(text));
  } catch { /* דפדפן בלי אחסון: רק בלי המשך אחרי סגירה */ }
}

const JOB_POLL_MS = 15_000;
const JOB_MAX_WAIT_MS = 3 * 60 * 60 * 1000;

/** מחכה לעבודה בחצי מחיר שכבר נשלחה, עד שתסתיים. */
export async function waitForClaudeJob(job: string, text: string, signal?: AbortSignal,
  sleep: (ms: number) => Promise<void> = (ms) => new Promise((resolve) => setTimeout(resolve, ms))): Promise<ClaudeEditResult> {
  const serverKey = getApiKey('whisper_api_key');
  const headers: Record<string, string> = serverKey ? { 'X-API-Key': serverKey } : {};
  const began = Date.now();
  for (;;) {
    if (signal?.aborted) throw new Error('בוטל');
    let state: { status?: string; text?: string; error?: string; truncated?: number; dollars?: number } = {};
    try {
      const response = await fetchLocalServer(`${getServerUrl()}/claude-edit/job/${job}`, { headers, signal });
      state = await response.json();
    } catch (error) {
      if (signal?.aborted) throw error;
      state = { status: 'running' };       // השרת לא ענה רגע — ננסה שוב
    }
    if (state.status === 'done' && state.text) {
      rememberJob(text, null);
      return { text: state.text, truncated: state.truncated ?? 0, dollars: state.dollars ?? 0 };
    }
    if (state.status === 'failed' || state.status === 'missing') {
      rememberJob(text, null);
      throw new Error(state.error || 'העבודה בחצי מחיר נכשלה');
    }
    if (Date.now() - began > JOB_MAX_WAIT_MS) throw new Error('העבודה בחצי מחיר לא הסתיימה תוך שלוש שעות');
    await sleep(JOB_POLL_MS);
  }
}

export async function editWithLocalClaude(params: ClaudeEditParams): Promise<ClaudeEditResult> {
  const serverKey = getApiKey('whisper_api_key');
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (serverKey) headers['X-API-Key'] = serverKey;

  let response: Response;
  try {
    response = await fetchLocalServer(`${getServerUrl()}/claude-edit`, {
      method: 'POST',
      headers,
      signal: params.signal,
      body: JSON.stringify({
        text: params.text,
        system: claudeSystemPrompt(params),
        model: claudeModelId(params.model),
        chunked: claudeUsesChunks(params.action),
        ...(claudeSecondText(params) ? { second_text: claudeSecondText(params) } : {}),
        ...(claudeThirdText(params) ? { third_text: claudeThirdText(params) } : {}),
        ...(params.batch && claudeUsesChunks(params.action) ? { batch: true } : {}),
      }),
    });
  } catch (error) {
    if (params.signal?.aborted) throw error;
    throw new Error('מודלי קלוד פועלים דרך שרת התמלול המקומי, והוא אינו זמין. הפעל את השרת ונסה שוב, או בחר מנוע אחר.');
  }

  let data: { text?: string; error?: string; truncated?: number; dollars?: number; job?: string } = {};
  try { data = await response.json(); } catch { /* תשובה שאינה בפורמט הצפוי */ }

  if (response.status === 202 && data.job) {
    rememberJob(params.text, data.job);
    return waitForClaudeJob(data.job, params.text, params.signal);
  }

  if (response.status === 404) {
    throw new Error('שרת התמלול המקומי פועל בגרסה ישנה שאינה מכירה את קלוד. הפעל אותו מחדש ונסה שוב.');
  }
  if (!response.ok || !data.text) {
    throw new Error(data.error || `הפנייה לקלוד נכשלה (קוד ${response.status})`);
  }
  return { text: data.text, truncated: data.truncated ?? 0, dollars: data.dollars ?? 0 };
}
