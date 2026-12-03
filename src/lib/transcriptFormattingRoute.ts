/**
 * הבחירה לאן לשלוח פעולת תיקון / פיסוק / חלוקה לפסקאות, והבדיקה של התשובה שחזרה.
 *
 * למה זה כאן (01.12.2026): אותו קוד היה כתוב פעמיים — בכפתורים המהירים של העורך
 * ובפונקציה המשותפת run (useTranscriptFormatting), שמשמשת גם את ייצוא הוורד עם
 * הפיסוק ואת תיקון שיעור תורה. עכשיו שתיהן עוברות דרך run, ו-run נשענת על החישוב
 * הזה. כך כל הכפתורים בוחרים מנוע באותה דרך ופוסלים תשובה פגומה באותה דרך.
 */
import {
  chooseTranscriptFormattingModel,
  keepsTranscriptLength,
  preservesTranscriptWords,
  requiresExactWordPreservation,
} from '@/lib/transcriptFormatting';

/** סוגי התקלות, כדי שכל מסך יוכל להציג להן ניסוח משלו בלי לנחש לפי הטקסט של ההודעה. */
export type TranscriptFormattingErrorCode =
  | 'no_local_model'      // ביקשו מנוע מקומי אוטומטי, ואין מנוע מקומי מתאים
  | 'model_not_installed' // המנוע המקומי שנבחר אינו מותקן
  | 'empty_result'        // פעולה שאסור לה לשנות מילים החזירה טקסט ריק
  | 'words_changed'       // פעולה שאסור לה לשנות מילים שינתה או השמיטה מילים
  | 'length_changed';     // תיקון שיעור תורה קיצר או האריך את הטקסט בהרבה

export class TranscriptFormattingError extends Error {
  constructor(public readonly code: TranscriptFormattingErrorCode, message: string) {
    super(message);
    this.name = 'TranscriptFormattingError';
  }
}

export type TranscriptFormattingRoute =
  | { kind: 'local'; model: string }
  | { kind: 'cloud'; model?: string; secondText?: string; thirdText?: string };

/**
 * מחליט אם לשלוח למנוע המקומי או לענן, ובאיזה מנוע.
 * - תמלול שני (רק בתיקון שיעור תורה) עובר תמיד בענן, כי רק שם הוא מנותב למודלי קלוד.
 * - בחירה שמתחילה ב-"cloud:" הולכת לענן; "auto" הולך לענן רק כשאין מנוע מקומי מחובר.
 * - אחרת: המנוע המקומי שנבחר, או המתאים ביותר מבין המותקנים. מנוע שאינו מותקן נפסל
 *   כאן, לפני השליחה, כדי שהמשתמש יקבל הודעה ברורה ולא תשובה ממנוע אחר.
 */
/**
 * המודל של "מומלץ אוטומטית" בתיקון שיעור תורה (03.12.2026): המודל החזק ביותר של קלוד, דרך
 * השרת המקומי. נמדד: 93.62% עם תמלול נוסף אחד ו-94.01% עם שניים, מול 92.30% לאופוס.
 * קודם "אוטומטי" שלח למנוע שפה מקומי או למודל הזול של גוגל, והתמלולים הנוספים נזרקו בדרך.
 */
export const BEST_TORAH_FIX_MODEL = 'claude-fable-5-2';

/** האם השגיאה אומרת שקלוד עצמו אינו זמין כאן (ולא שהתשובה פגומה): השרת המקומי כבוי, ישן,
 *  בלי מפתח, או שהאתר נפתח מכתובת ציבורית ולא מהמחשב הזה. */
export function claudeUnavailable(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error ?? '');
  return /שרת התמלול המקומי|אין מפתח גישה לקלוד|זמינים רק כשהאתר פתוח מהמחשב הזה/.test(message);
}

export function chooseFormattingRoute(input: {
  action: string;
  selectedModel: string;
  secondText?: string;
  thirdText?: string;
  isConnected: boolean;
  models: Array<{ name: string }>;
  /** הדרך הישנה של "אוטומטי", בלי קלוד — כשקלוד אינו זמין (שרת כבוי או בלי מפתח). */
  plainAuto?: boolean;
}): TranscriptFormattingRoute {
  const { action, isConnected, models } = input;
  const secondText = action === 'fix_torah_lesson' ? (input.secondText || '').trim() : '';
  const selectedModel = action === 'fix_torah_lesson' && input.selectedModel === 'auto' && !input.plainAuto
    ? `cloud:${BEST_TORAH_FIX_MODEL}`
    : action === 'chapters_headings' && input.selectedModel === 'auto'
      ? 'cloud:claude-opus-5-5'          // עריכה לספר: מודל חזק וזול יותר מהמתקן; הטקסט עצמו נבדק מילה במילה
      : input.selectedModel;
  const useCloud = !!secondText || selectedModel.startsWith('cloud:') || (!isConnected && selectedModel === 'auto');
  if (!useCloud && isConnected && models.length) {
    const model = selectedModel.startsWith('ollama:')
      ? selectedModel.slice('ollama:'.length)
      : chooseTranscriptFormattingModel(models);
    if (!model || !models.some((item) => item.name === model)) {
      throw new TranscriptFormattingError(
        model ? 'model_not_installed' : 'no_local_model',
        `המנוע שנבחר אינו מותקן: ${model || selectedModel}`,
      );
    }
    return { kind: 'local', model };
  }
  const model = selectedModel === 'auto' || selectedModel === 'cloud:auto'
    ? undefined
    : selectedModel.replace(/^cloud:/, '');
  const thirdText = secondText ? (input.thirdText || '').trim() : '';
  if (thirdText) return { kind: 'cloud', model, secondText, thirdText };
  return secondText ? { kind: 'cloud', model, secondText } : { kind: 'cloud', model };
}

/**
 * פוסל תשובה פגומה (זורק שגיאה), ולא מחזיר כלום כשהתשובה תקינה.
 * פיסוק וחלוקה לפסקאות חייבים להשאיר את אותן מילים בדיוק. תיקון שיעור תורה משנה
 * מילים בכוונה, ולכן נבדק רק שהאורך לא השתנה בהרבה — במדידה, טקסט שהתקצר או
 * התארך בהרבה העיד על תשובה שנקטעה או על ניסוח מחדש.
 */
/** הטקסט בלי שורות הכותרת (###) שפעולת "פרקים וכותרות" הוסיפה. */
export function withoutHeadings(text: string): string {
  return text.split('\n').filter((line) => !line.trim().startsWith('###')).join('\n');
}

export function checkFormattingResult(action: string, source: string, result: string): void {
  if (action === 'chapters_headings') {
    // מותר רק להוסיף כותרות ומעברי שורה: בלי הכותרות, המילים חייבות להיות בדיוק אותן מילים
    if (!result.includes('###') || !preservesTranscriptWords(source, withoutHeadings(result))) {
      throw new TranscriptFormattingError(
        result ? 'words_changed' : 'empty_result',
        'התוצאה נפסלה כי המנוע שינה מילים בטקסט (מותר לו רק להוסיף כותרות)',
      );
    }
    return;
  }
  if (requiresExactWordPreservation(action) && !preservesTranscriptWords(source, result)) {
    // תשובה ריקה מקבלת סוג נפרד רק כדי שהעורך יוכל להמשיך להציג "לא התקבלה תשובה".
    // הניסוח של ההודעה זהה, כדי שבשאר המסכים לא ישתנה דבר.
    throw new TranscriptFormattingError(
      result ? 'words_changed' : 'empty_result',
      'התוצאה נפסלה כי המנוע שינה או השמיט מילים',
    );
  }
  // תיקון שגיאות משנה מילים בכוונה, אבל עד 03.12.2026 כל תשובה התקבלה — גם ריקה וגם טקסט אחר
  // לגמרי, ובניסיון החוזר בענן היא נשמרה כגרסה. עכשיו הוא נבדק כמו תיקון שיעור תורה: לא ריק,
  // ואורך קרוב למקור.
  if (action === 'fix_errors' && source.trim() && !result.trim()) {
    throw new TranscriptFormattingError('empty_result', 'לא התקבלה תשובה מהמנוע');
  }
  if ((action === 'fix_torah_lesson' || action === 'fix_errors') && !keepsTranscriptLength(source, result)) {
    throw new TranscriptFormattingError(
      'length_changed',
      'התוצאה נפסלה כי אורך הטקסט השתנה בהרבה — ייתכן שהתשובה נקטעה',
    );
  }
}

/**
 * הניסוח שהכפתורים המהירים בעורך הציגו עוד לפני האיחוד. נשמר כמו שהוא כדי שהמשתמש
 * יראה בדיוק את אותן הודעות; שאר המסכים ממשיכים להציג את הניסוח של run.
 */
const EDITOR_WORDING: Partial<Record<TranscriptFormattingErrorCode, string>> = {
  no_local_model: 'לא נמצא מודל מקומי מתאים לעריכת תמלול',
  empty_result: 'לא התקבלה תשובה מ-AI',
  words_changed: 'התוצאה נפסלה: המנוע שינה או השמיט מילים',
};

export function editorFormattingErrorMessage(error: unknown): string {
  if (error instanceof TranscriptFormattingError) return EDITOR_WORDING[error.code] ?? error.message;
  return error instanceof Error ? error.message : 'שגיאה';
}
