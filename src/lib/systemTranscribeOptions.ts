/**
 * הגדרות התמלול של המערכת — מקור אחד לכל מסך שמתמלל בשרת המקומי.
 *
 * עד עכשיו ההגדרות נבנו בתוך דף התמלול הראשי בלבד. דף זיהוי הדוברים לא הכיר
 * אותן, ולכן תמלל בלי המנוע שהמשתמש בחר, בלי המילים המיוחדות שלו ובלי רמז
 * הפתיחה — ואותו שיעור יצא שונה בשני המסכים. עכשיו שניהם בונים מכאן.
 */
import type { CudaOptions } from "@/hooks/useLocalServer";
import { isLoshonKodeshEnabled, getLoshonKodeshPrompt } from "@/lib/loshonKodesh";
import { getProfileInitialPrompt, isProfileLoshonKodesh } from "@/lib/pronunciationProfiles";
import { buildTranscriptionHotwords } from "@/lib/transcriptionHotwords";

/** השדות מתוך העדפות המשתמש שמשפיעים על התמלול. */
export interface TranscribePreferences {
  cuda_preset?: string | null;
  cuda_fast_mode?: boolean | null;
  cuda_compute_type?: string | null;
  cuda_beam_size?: number | null;
  cuda_no_condition_prev?: boolean | null;
  cuda_vad_aggressive?: boolean | null;
  cuda_hotwords?: string | null;
  cuda_paragraph_threshold?: number | null;
}

/** מה שמגיע ממקורות שאינם ההעדפות: פרופיל ההגייה ומצב לשון הקודש. */
export interface TranscribeContext {
  profilePrompt?: string | null;
  profileLoshonKodesh?: boolean;
  loshonKodeshEnabled?: boolean;
  loshonKodeshPrompt?: string | null;
  buildHotwords?: (input: { manual: string; context: string; loshonKodesh: boolean }) => string | undefined;
}

function liveContext(): Required<Omit<TranscribeContext, "profilePrompt" | "loshonKodeshPrompt">> & {
  profilePrompt: string | null; loshonKodeshPrompt: string | null;
} {
  return {
    profilePrompt: getProfileInitialPrompt() || null,
    profileLoshonKodesh: isProfileLoshonKodesh(),
    loshonKodeshEnabled: isLoshonKodeshEnabled(),
    loshonKodeshPrompt: getLoshonKodeshPrompt() || null,
    buildHotwords: buildTranscriptionHotwords,
  };
}

/**
 * בונה את הגדרות התמלול מההעדפות של המשתמש.
 * context ניתן להזרקה כדי שאפשר יהיה לבדוק בלי אחסון הדפדפן.
 */
export function buildSystemCudaOptions(
  preferences: TranscribePreferences,
  lang: string,
  fileName: string,
  context?: TranscribeContext,
): CudaOptions {
  const ctx = { ...liveContext(), ...(context ?? {}) };
  const hebrew = lang === "he";
  const lkOn = hebrew && Boolean(ctx.loshonKodeshEnabled || ctx.profileLoshonKodesh);
  const profilePrompt = ctx.profilePrompt || undefined;
  // כשלשון הקודש דולקת: המילים המיוחדות שלה מצטרפות, והרמז שלה קודם
  const hotwords = ctx.buildHotwords({
    manual: hebrew ? (preferences.cuda_hotwords || "") : "",
    context: fileName,
    loshonKodesh: lkOn,
  });
  return {
    preset: preferences.cuda_preset || "balanced",
    fastMode: preferences.cuda_fast_mode ?? undefined,
    computeType: preferences.cuda_compute_type || undefined,
    beamSize: preferences.cuda_beam_size || undefined,
    noConditionOnPrevious: preferences.cuda_no_condition_prev ?? undefined,
    vadAggressive: preferences.cuda_vad_aggressive ?? undefined,
    hotwords: hebrew ? hotwords : undefined,
    paragraphThreshold: preferences.cuda_paragraph_threshold || undefined,
    loshonKodesh: lkOn,
    initialPrompt: hebrew
      ? (lkOn ? (ctx.loshonKodeshPrompt || profilePrompt) : profilePrompt)
      : undefined,
  };
}

/** מוסיף את הגדרות התמלול לבקשה לשרת — אותם שמות שדות בכל המסכים. */
export function appendCudaOptions(form: FormData, options?: CudaOptions | null): void {
  if (!options) return;
  if (options.preset) form.append("preset", options.preset);
  if (options.fastMode) form.append("fast_mode", "1");
  if (options.computeType) form.append("compute_type", options.computeType);
  if (options.beamSize) form.append("beam_size", String(options.beamSize));
  if (options.noConditionOnPrevious) form.append("no_condition_on_previous", "1");
  if (options.vadAggressive) form.append("vad_aggressive", "1");
  if (options.hotwords) form.append("hotwords", options.hotwords);
  if (options.paragraphThreshold && options.paragraphThreshold > 0) {
    form.append("paragraph_threshold", String(options.paragraphThreshold));
  }
  if (options.initialPrompt) form.append("initial_prompt", options.initialPrompt);
  if (options.loshonKodesh) form.append("loshon_kodesh", "1");
}

/**
 * "תמלול שלם" לזיהוי דוברים: רציף ובלי הקשר מהקטע הקודם.
 *
 * כל שאר ההגדרות נשארות של המערכת. רק שתי אלה נדרסות, כי בשיעור עם כמה
 * דוברים התמלול המהיר (בגושים) מפספס מילים בקטעים צפופים — נמדדו כ-150
 * מילים חסרות ב-14 וחצי דקות — והקשר מהקטע הקודם גורם לפעמים להיתקעות.
 */
export function forceCompleteTranscription(form: FormData): void {
  form.set("fast_mode", "0");
  form.set("no_condition_on_previous", "1");
}

export const COMPLETE_TRANSCRIPTION_KEY = "diarization_complete_transcription";

export function readCompleteTranscription(storage?: Pick<Storage, "getItem">): boolean {
  try {
    const value = (storage ?? localStorage).getItem(COMPLETE_TRANSCRIPTION_KEY);
    return value === null ? true : value === "1";   // ברירת המחדל: דולק
  } catch {
    return true;
  }
}

export function writeCompleteTranscription(on: boolean, storage?: Pick<Storage, "setItem">): void {
  try {
    (storage ?? localStorage).setItem(COMPLETE_TRANSCRIPTION_KEY, on ? "1" : "0");
  } catch {
    /* בלי אחסון ההעדפה פשוט לא נשמרת */
  }
}

const PRESET_LABELS: Record<string, string> = { fast: "מהיר", balanced: "מאוזן", accurate: "מדויק" };

/** שם רמת הדיוק בעברית, להצגה. */
export function presetLabel(preset?: string | null): string {
  return PRESET_LABELS[preset || "balanced"] ?? PRESET_LABELS.balanced;
}

/**
 * כל שדות התמלול שנשלחים לשרת מדף זיהוי הדוברים: המנוע, השפה, הגדרות המערכת,
 * ואם נבחר — "תמלול שלם". מוחזר כרשימת שדות פשוטה, כדי שגם תור הרקע יוכל
 * לשמור אותה ולשלוח אותה מאוחר יותר בדיוק כמו שהיא.
 */
export function systemTranscribeFields(
  preferences: TranscribePreferences,
  lang: string,
  fileName: string,
  complete: boolean,
  model?: string | null,
  context?: TranscribeContext,
): Record<string, string> {
  const form = new FormData();
  if (model) form.append("model", model);
  form.append("language", lang);
  appendCudaOptions(form, buildSystemCudaOptions(preferences, lang, fileName, context));
  if (complete) forceCompleteTranscription(form);
  const fields: Record<string, string> = {};
  form.forEach((value, key) => { fields[key] = String(value); });
  return fields;
}

export function appendFields(form: FormData, fields?: Record<string, string> | null): void {
  if (!fields) return;
  Object.entries(fields).forEach(([key, value]) => form.set(key, value));
}
