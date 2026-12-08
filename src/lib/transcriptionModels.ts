/**
 * רשימת מנועי התמלול המקומיים — מקום אחד לכולם.
 *
 * הרשימה הזאת הייתה כתובה פעמיים, בשני רכיבים שונים, וכבר הספיקה
 * להתפצל: באחת היו שישה מנועים ובשנייה חמישה, והיידיש המלא היה חסר.
 * מי שבחר אותו במקום אחד לא מצא אותו באחר.
 *
 * מפתח ההעדפה משותף גם הוא, כדי שהבחירה תחול בכל המערכת ולא רק במסך
 * שבו נעשתה.
 */

export interface TranscriptionModel {
  value: string;
  /** שם קצר לתצוגה. */
  label: string;
  /** במה הוא טוב, במילים פשוטות. */
  hint: string;
  /** שפת היעד שלו. */
  language: "he" | "yi" | "multi";
  /** המחשב הזה סימן אותו כמומלץ, על סמך מדידה (scripts/recommend_model.py). */
  recommended?: boolean;
}

export const TRANSCRIPTION_MODELS: TranscriptionModel[] = [
  {
    value: "ivrit-ai/whisper-large-v3-turbo-ct2",
    label: "Ivrit.ai Turbo V3",
    hint: "מהיר ומומלץ — עברית",
    language: "he",
  },
  {
    value: "ivrit-ai/whisper-large-v3-ct2",
    label: "Ivrit.ai Large V3",
    hint: "דיוק מרבי, איטי יותר — עברית",
    language: "he",
  },
  {
    // נוסף 08.12.2026: אומן על שיעורי פורטל הדף היומי. חזק במבחני הגמרא שלנו (91.8%), שבאים מהמאגר שלו;
    // במבחנים הנקיים — כמו המנועים הרגילים. לכן אפשרות לשיעורי גמרא, ולא ברירת מחדל.
    value: "portal-daf-yomi/whisper-large-v3-ct2",
    label: "פורטל הדף היומי — גדול",
    hint: "לשיעורי גמרא, איטי יותר — עברית",
    language: "he",
  },
  {
    value: "ivrit-ai/yi-whisper-large-v3-turbo-ct2",
    label: "Ivrit.ai יידיש Turbo",
    hint: "מהיר — יידיש",
    language: "yi",
  },
  {
    value: "ivrit-ai/yi-whisper-large-v3-ct2",
    label: "Ivrit.ai יידיש מלא",
    hint: "דיוק מרבי — יידיש",
    language: "yi",
  },
  {
    value: "large-v3-turbo",
    label: "Whisper Large V3 Turbo",
    hint: "מהיר — כל השפות",
    language: "multi",
  },
  {
    value: "large-v3",
    label: "Whisper Large V3",
    hint: "דיוק מרבי — כל השפות",
    language: "multi",
  },
];

/**
 * מנוע תמלול בענן: גמיני 3 המהיר, במסלול החינמי בלבד (08.12.2026).
 *
 * אינו ברשימת המנועים המקומיים (השרת המקומי אינו מריץ אותו); הוא אפשרות בכרטיס של גמיני
 * בבורר המנועים. נמדד ב-08.12.2026 על שיעור ההלכה (זילברמן, המבחן הנקי): 90.7% כשהוא לבד —
 * המנוע לבד הטוב ביותר שנמדד על השיעור הזה. במסלול החינמי גוגל מגבילה ל-20 בקשות ביום,
 * וכל קטע של עד 8 דקות הוא בקשה אחת; כשהמכסה נגמרת התמלול נעצר (לא עובר לתשלום).
 */
export interface CloudTranscriptionEngine {
  /** המזהה שנשלח לגוגל. */
  model: string;
  /** הערך בבורר הגרסאות של גמיני (עם הקידומת). */
  value: string;
  label: string;
  /** הערה קצרה על המחיר והמגבלה. */
  note: string;
  /** הדיוק שנמדד, במילים פשוטות. */
  accuracyHint: string;
  /** רק מפתח חינמי; בלי מעבר לתשלום ובלי מסלול גיבוי. */
  freeOnly: true;
}

export const GEMINI_3_FLASH_ENGINE: CloudTranscriptionEngine = {
  model: "gemini-3-flash-preview",
  value: "google/gemini-3-flash-preview",
  label: "גמיני 3 המהיר",
  note: "חינם עד 20 בקשות ביום; כשהמכסה נגמרת התמלול נעצר",
  accuracyHint: "90.7% בשיעור ההלכה (מנוע לבד)",
  freeOnly: true,
};

/** כל מנועי הענן שרצים רק במסלול החינמי. */
export const FREE_ONLY_CLOUD_ENGINES: CloudTranscriptionEngine[] = [GEMINI_3_FLASH_ENGINE];

/** האם הגרסה שנבחרה לתמלול בגמיני היא מנוע "חינם בלבד" (עם הקידומת או בלעדיה). */
export function isFreeOnlyCloudModel(model: string | null | undefined): boolean {
  const bare = (model || "").trim().replace(/^google\//, "").toLowerCase();
  return FREE_ONLY_CLOUD_ENGINES.some((engine) => engine.model === bare);
}

/** שורה מרשימת המנועים שאומנו, כפי שהשרת מחזיר אותה. */
export interface TrainedModelRow {
  model_id?: string;
  label?: string;
  quality_gate?: boolean;
  recommended?: boolean;
}

/**
 * מנועים שאומנו במחשב הזה ועברו את שער האיכות של השרת.
 *
 * מנוע שלא עבר את השער אינו מוצג: השרת יסרב להריץ אותו, ומי שיבחר בו יקבל
 * שגיאה במקום תמלול.
 */
export function trainedModels(rows?: TrainedModelRow[] | null): TranscriptionModel[] {
  return (rows ?? [])
    .filter((row) => row.quality_gate === true && !!row.model_id?.startsWith("lora:"))
    .map((row) => ({
      value: row.model_id as string,
      label: row.label?.trim() || "מנוע שאומן",
      hint: row.recommended ? "מומלץ — אומן על שיעורי תורה, הכי מדויק שנמדד" : "אומן על שיעורי תורה — עברית",
      language: "he" as const,
      recommended: row.recommended === true,
    }));
}

// המנועים שאומנו מגיעים מהשרת, ולכן אינם ידועים בזמן טעינת הדף. נשמרים כאן
// כדי שגם מי שמציג רק שם של מנוע (ולא רשימה) יכיר אותם.
let knownTrained: TranscriptionModel[] = [];

export function rememberTrainedModels(models: TranscriptionModel[]): void {
  knownTrained = models;
}

/** כל המנועים לבחירה: הקבועים, ואחריהם אלה שאומנו ואושרו. */
export function allTranscriptionModels(trained: TranscriptionModel[] = knownTrained): TranscriptionModel[] {
  return [...TRANSCRIPTION_MODELS, ...trained];
}

/** המנוע שנבחר, כשאין העדפה שמורה והמחשב לא המליץ על מנוע משלו. */
export const DEFAULT_TRANSCRIPTION_MODEL = TRANSCRIPTION_MODELS[0].value;

/**
 * המנוע שהמחשב הזה ממליץ עליו, או null.
 *
 * מנוע שאומן קיים רק במחשב שבו אומן, ולכן ההמלצה באה מהשרת המקומי ולא נכתבת
 * כאן: במחשב אחר, או כשהשרת כבוי, נשארת ברירת המחדל הרגילה.
 */
export function recommendedModel(trained: TranscriptionModel[] = knownTrained): string | null {
  return trained.find((model) => model.recommended)?.value ?? null;
}

/** המנועים הרגילים שמוחלפים לבד במנוע המומלץ (03.12.2026, בהחלטת המשתמש). */
export const REPLACED_BY_RECOMMENDED = [DEFAULT_TRANSCRIPTION_MODEL, "ivrit-ai/whisper-large-v3-ct2"];

/**
 * האם להחליף את הבחירה הנוכחית במנוע המומלץ.
 *
 * applied הוא הסימון שנשמר בפעם הקודמת ("מנוע|גרסה"). מוחלפים רק מנוע רגיל, או המנוע
 * שהומלץ בפעם הקודמת (06.12.2026: אומן מנוע טוב ממנו). מנוע אחר שהמשתמש בחר ביד נשאר.
 */
export function shouldSwitchToRecommended(current: string, applied: string | undefined): boolean {
  if (REPLACED_BY_RECOMMENDED.includes(current)) return true;
  const previous = applied?.split("|")[0];
  return !!previous && previous.startsWith("lora:") && current === previous;
}

/** המפתח שבו נשמרת הבחירה, משותף לכל המסכים. */
export const PREFERRED_MODEL_KEY = "preferred_local_model";

/** השם להצגה של מנוע, גם כשהוא אינו ברשימה. */
export function modelLabel(value: string | null | undefined): string {
  if (!value) return "לא נבחר";
  const known = allTranscriptionModels().find((model) => model.value === value);
  if (known) return known.label;
  if (value.startsWith("lora:")) return "מנוע שאומן";
  // מנוע שהגיע מהשרת ואינו ברשימה — מציגים את החלק האחרון בשמו
  return value.split("/").pop() || value;
}

/** המנוע השמור, או ברירת המחדל. */
export function readPreferredModel(storage?: Pick<Storage, "getItem">): string {
  try {
    const store = storage ?? window.localStorage;
    return store.getItem(PREFERRED_MODEL_KEY) || recommendedModel() || DEFAULT_TRANSCRIPTION_MODEL;
  } catch {
    return recommendedModel() || DEFAULT_TRANSCRIPTION_MODEL;
  }
}

export function writePreferredModel(value: string, storage?: Pick<Storage, "setItem">): void {
  try {
    const store = storage ?? window.localStorage;
    store.setItem(PREFERRED_MODEL_KEY, value);
  } catch {
    // אין אחסון. הבחירה תחול על הפעם הזאת בלבד.
  }
}

/**
 * אילו מנועים להציג.
 *
 * כשהשרת מדווח אילו מנועים הורדו, מציגים את אלה בלבד — אין טעם להציע
 * מנוע שיגרור הורדה של גיגה-בייטים בלי שהמשתמש ציפה לכך. כשאין דיווח,
 * מציגים הכול.
 */
export function availableModels(
  downloaded?: string[] | null,
  trained: TranscriptionModel[] = knownTrained,
): TranscriptionModel[] {
  // מנוע שאומן נמצא במחשב מעצם הגדרתו, ולכן מוצג תמיד
  if (!downloaded || !downloaded.length) return allTranscriptionModels(trained);
  const have = new Set(downloaded);
  const ready = TRANSCRIPTION_MODELS.filter((model) => have.has(model.value));
  return [...(ready.length ? ready : TRANSCRIPTION_MODELS), ...trained];
}
