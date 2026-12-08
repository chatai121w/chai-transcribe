/**
 * תמלול בגמיני 3 המהיר — רק במסלול החינמי (08.12.2026).
 *
 * שלושה דברים מבדילים אותו משאר הגרסאות של גמיני:
 *  1. רק מפתח חינמי. מפתח בתשלום לא נבחר לעולם, גם כשהמשתמש כיבה את "חינם בלבד" לשאר השימושים.
 *  2. בלי מסלול גיבוי. הפונקציה בענן מתבקשת לא לעבור לשירות בתשלום כשהמפתח נכשל.
 *  3. כשהמכסה היומית נגמרת התמלול נעצר, עם הודעה ברורה. מה שכבר תומלל נשמר (שמירה לפי מקטעים),
 *     ואפשר להמשיך מחר או עם מפתח חינמי אחר.
 *
 * קובץ ארוך נחתך למקטעים של 8 דקות כמו בשאר מסלולי גמיני; כל מקטע הוא בקשה אחת מתוך 20 ביום.
 */
import {
  getGeminiKeys,
  hasFreeGeminiKey,
  markGeminiKeyExhausted,
  noteGeminiTranscriptionResult,
  pickFreeGeminiKey,
} from "./personalGemini";
import { GEMINI_3_FLASH_ENGINE, isFreeOnlyCloudModel } from "./transcriptionModels";

export { isFreeOnlyCloudModel };

/** שדה בטופס שאומר לפונקציה בענן לא לעבור לשירות בתשלום. */
export const NO_FALLBACK_FIELD = "noFallback";

export class GeminiFreeNoKeyError extends Error {
  constructor() {
    super(`ל${GEMINI_3_FLASH_ENGINE.label} צריך מפתח חינמי של גמיני. מוסיפים אותו בהגדרות, בחלק של מפתחות גמיני.`);
    this.name = "GeminiFreeNoKeyError";
  }
}

export class GeminiFreeQuotaError extends Error {
  constructor(public readonly doneSegments = 0) {
    super(`המכסה החינמית של ${GEMINI_3_FLASH_ENGINE.label} נגמרה להיום (20 בקשות ביום), והתמלול נעצר. `
      + "מה שתומלל עד עכשיו נשמר. אפשר להמשיך מחר, או להוסיף מפתח חינמי נוסף בהגדרות.");
    this.name = "GeminiFreeQuotaError";
  }
}

export class GeminiFreePaidRouteError extends Error {
  constructor() {
    super("התמלול לא עבר דרך המפתח החינמי, ולכן נעצר כדי שלא תהיה עלות. "
      + "ייתכן שהפונקציה בענן עוד לא עודכנה — צריך לפרסם את האתר מחדש.");
    this.name = "GeminiFreePaidRouteError";
  }
}

/** מצב הזמינות לבורר: אפשר לבחור, אין מפתח חינמי, או שהמכסה נגמרה להיום. */
export type GeminiFreeAvailability = "ready" | "no-key" | "exhausted";

export function geminiFreeAvailability(): GeminiFreeAvailability {
  if (!hasFreeGeminiKey()) return "no-key";
  return pickFreeGeminiKey() ? "ready" : "exhausted";
}

/** תשובה של מקטע אחד, בצורה שמסלולי השליחה באתר מחזירים. */
export interface GeminiSegmentReply {
  data?: { text?: string; provider?: string; fallbackReason?: string | null; model?: string; usage?: Record<string, unknown> | null } | null;
  error?: unknown;
}

/** רק סימון מפורש מהפונקציה בענן נחשב "המכסה נגמרה" — עומס רגעי (גם 429 אחר) אינו פוסל את המפתח ליום שלם. */
function isQuotaReply(reply: GeminiSegmentReply): boolean {
  const error = reply.error as { quotaExhausted?: boolean; body?: { quotaExhausted?: boolean } } | undefined;
  return !!error && !!(error.quotaExhausted || error.body?.quotaExhausted);
}

/**
 * שולח מקטע אחד במפתח חינמי בלבד. send מקבל את המפתח ומחזיר את התשובה (בלי לזרוק).
 * מכסה שנגמרה — המפתח מסומן כגמור עד מחר, ומנסים את המפתח החינמי הבא. אין עוד — עוצרים.
 */
export async function sendSegmentWithFreeKey(
  send: (apiKey: string) => Promise<GeminiSegmentReply>,
  doneSegments = 0,
): Promise<NonNullable<GeminiSegmentReply["data"]> & { text: string }> {
  const attempts = getGeminiKeys().filter((entry) => entry.kind === "free").length + 1;
  for (let attempt = 0; attempt < attempts; attempt++) {
    const entry = pickFreeGeminiKey();
    if (!entry) {
      if (!hasFreeGeminiKey()) throw new GeminiFreeNoKeyError();
      throw new GeminiFreeQuotaError(doneSegments);
    }
    const reply = await send(entry.key);
    if (isQuotaReply(reply)) {
      markGeminiKeyExhausted(entry.id, 60, true);     // מכסה יומית: עד האיפוס של גוגל
      continue;
    }
    if (reply.error) throw reply.error;
    const data = reply.data;
    if (data && data.provider && data.provider !== "personal") {
      // פונקציה בענן מגרסה ישנה, שלא מכירה את "בלי גיבוי": עוצרים מיד, ולא שולחים עוד מקטעים
      if (/personal_exhausted/.test(String(data.fallbackReason || ""))) markGeminiKeyExhausted(entry.id, 60, true);
      throw new GeminiFreePaidRouteError();
    }
    noteGeminiTranscriptionResult(entry.key, data);
    if (!data?.text?.trim()) throw new Error(`לא התקבל תמלול מ${GEMINI_3_FLASH_ENGINE.label} למקטע ${doneSegments + 1}`);
    return { ...data, text: data.text };
  }
  throw new GeminiFreeQuotaError(doneSegments);
}

/** מוסיף לטופס את מה שהמסלול החינמי צריך: הגרסה, ובקשה לא לעבור לשירות בתשלום. */
export function prepareFreeGeminiForm(form: FormData): void {
  form.set("model", GEMINI_3_FLASH_ENGINE.model);
  form.set(NO_FALLBACK_FIELD, "1");
}
