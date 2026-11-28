/**
 * מנועי זיהוי הדוברים שרצים במחשב — מקור אחד לדף זיהוי הדוברים ולתור הרקע.
 *
 * "המנוע החדש" נבחר אחרי השוואה מדודה על שיעור אמיתי: הוא שייך 84% מהדיבור של
 * הדובר הראשי לדובר אחד, עם 3% טעויות — לעומת 68% ו-5% במודל הרגיל. הוא רץ
 * כתוכנית נפרדת בשרת, ואם אינו מותקן השרת ממשיך לבד במודל הרגיל ואומר זאת.
 */

export type SpeakerModel = "diarizen" | "community-1" | "3.1";

export interface SpeakerModelInfo {
  id: SpeakerModel;
  label: string;
  hint: string;
}

export const SPEAKER_MODELS: SpeakerModelInfo[] = [
  { id: "diarizen", label: "המנוע החדש", hint: "המדויק ביותר בהקלטות ממכשיר אחד עם כמה דוברים. מוצא לבד כמה דוברים יש." },
  { id: "community-1", label: "המודל הרגיל", hint: "המודל שהיה עד עכשיו. מהיר, ומאחד לפעמים כמה משתתפים לדובר אחד." },
  { id: "3.1", label: "המודל הישן", hint: "גרסה קודמת. דורש מפתח גישה כדי להוריד אותו." },
];

export const DEFAULT_SPEAKER_MODEL: SpeakerModel = "diarizen";
export const SPEAKER_MODEL_KEY = "preferred_speaker_model";

const PYANNOTE_IDS: Record<Exclude<SpeakerModel, "diarizen">, string> = {
  "community-1": "pyannote/speaker-diarization-community-1",
  "3.1": "pyannote/speaker-diarization-3.1",
};

export function isSpeakerModel(value: unknown): value is SpeakerModel {
  return value === "diarizen" || value === "community-1" || value === "3.1";
}

/** השם המלא של מודל הדוברים הרגיל שנשלח לשרת. המנוע החדש נופל אליו אם נכשל. */
export function pyannoteModelId(model: SpeakerModel | undefined | null): string {
  return model === "3.1" ? PYANNOTE_IDS["3.1"] : PYANNOTE_IDS["community-1"];
}

/**
 * מה לשלוח לשרת במצב "מקומי".
 * forceSilenceGap — מי שבחר במפורש בשיטה המהירה (ניחוש לפי הפסקות שקט).
 */
export function localEngineParams(
  model: SpeakerModel | undefined | null,
  forceSilenceGap = false,
): { diarization_engine: string; pyannote_model: string } {
  const pyannote_model = pyannoteModelId(model);
  if (forceSilenceGap) return { diarization_engine: "silence-gap", pyannote_model };
  if (model === "diarizen") return { diarization_engine: "diarizen", pyannote_model };
  return { diarization_engine: "auto", pyannote_model };
}

export function speakerModelInfo(model: SpeakerModel | undefined | null): SpeakerModelInfo {
  return SPEAKER_MODELS.find((item) => item.id === model) ?? SPEAKER_MODELS[0];
}

type StorageLike = Pick<Storage, "getItem" | "setItem">;

function safeStorage(storage?: StorageLike): StorageLike | null {
  if (storage) return storage;
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

export function readPreferredSpeakerModel(storage?: StorageLike): SpeakerModel {
  try {
    const value = safeStorage(storage)?.getItem(SPEAKER_MODEL_KEY);
    return isSpeakerModel(value) ? value : DEFAULT_SPEAKER_MODEL;
  } catch {
    return DEFAULT_SPEAKER_MODEL;
  }
}

export function writePreferredSpeakerModel(model: SpeakerModel, storage?: StorageLike): void {
  try {
    safeStorage(storage)?.setItem(SPEAKER_MODEL_KEY, model);
  } catch {
    /* בלי אחסון ההעדפה פשוט לא נשמרת */
  }
}

/** הערה למשתמש כשהמנוע שנבחר אינו מותקן בשרת. null = אין מה להעיר. */
export function unavailableNote(model: SpeakerModel, diarizenAvailable: boolean | null): string | null {
  if (model !== "diarizen" || diarizenAvailable !== false) return null;
  return "המנוע החדש אינו מותקן במחשב הזה, ולכן השרת ישתמש במודל הרגיל.";
}

/**
 * האם לבקש מהשרת לטעון את המנוע החדש מראש.
 * רק כשהוא באמת עומד לשמש: עבודה במחשב, המנוע החדש נבחר, והשרת אישר שהוא מותקן.
 */
export function shouldWarmSpeakerEngine(
  mode: string,
  model: SpeakerModel,
  diarizenAvailable: boolean | null,
): boolean {
  return mode === "local" && model === "diarizen" && diarizenAvailable === true;
}

/*
  "זיהוי מהיר" למנוע החדש: חצי מזמן זיהוי הדוברים.

  נמדד על שיעור של 14 וחצי דקות שהוקלט בטלפון: הדובר הראשי מזוהה באותו דיוק
  (83% מול 84%), אבל משתתף שדיבר רק 27 שניות אוחד עם דובר אחר.
  נמדד גם על ישיבת ועדה של 50 דקות עם 10 דוברים, מול הפרוטוקול הרשמי: 5,136
  מתוך 5,252 מילים אצל הדובר הנכון בשתי המהירויות — זהה, בחצי מהזמן.
  לכן זה כבוי כברירת מחדל, והמשתמש מדליק אותו כשהמהירות חשובה לו יותר.
*/
export const FAST_SPEAKERS_KEY = "diarization_fast_speakers";

export function readFastSpeakers(storage?: Pick<Storage, "getItem">): boolean {
  try {
    return (storage ?? localStorage).getItem(FAST_SPEAKERS_KEY) === "1";
  } catch {
    return false;
  }
}

export function writeFastSpeakers(on: boolean, storage?: Pick<Storage, "setItem">): void {
  try {
    (storage ?? localStorage).setItem(FAST_SPEAKERS_KEY, on ? "1" : "0");
  } catch {
    /* בלי אחסון ההעדפה פשוט לא נשמרת */
  }
}

/** השדות שנשלחים לשרת בגלל בחירות במנוע הדוברים עצמו. */
export function speakerEngineFields(model: SpeakerModel, fast: boolean): Record<string, string> {
  return model === "diarizen" && fast ? { diarizen_fast: "1" } : {};
}

export function fastSpeakersHint(fast: boolean): string {
  return fast
    ? "חצי מזמן הזיהוי. בהקלטה נקייה אין הבדל בדיוק; בהקלטה רועשת, מי שמדבר רק מעט עלול להתאחד עם דובר אחר."
    : "המדויק ביותר: מפריד גם משתתפים שמדברים מעט בהקלטה רועשת. איטי פי שניים.";
}
