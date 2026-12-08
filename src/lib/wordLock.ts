/**
 * נעילת מילים לפעולות של מבנה בלבד: פיסוק וחלוקה לפסקאות.
 *
 * הבעיה: הכפתורים "פיסוק" ו"חלק לפסקאות" שולחים את התמלול למודל שפה, והתשובה שלו
 * החליפה את התמלול כמו שהיא. מודל שפה שמתבקש לפסק עברית משנה לפעמים גם מילים:
 * במחקר על 25 טקסטים בעברית (ALP 2025), GPT-4o שינה מילים ב-3 טקסטים, Claude 3.5 ב-5 עד 13,
 * ו-DictaLM ב-8. בתמלול שיעור, מילה שהשתנתה בשקט היא שגיאה שאף אחד לא יחפש.
 *
 * הפתרון: אחרי התשובה מיישרים אותה מול המקור, באותו יישור שמשמש את מצב ההשוואה בעורך
 * (buildVersionCompare). כל מקום שבו רק הפיסוק או הרווחים השתנו נלקח מהתשובה. כל מקום
 * שבו מילה השתנתה, נוספה או נמחקה חוזר למילים המקוריות. בסוף בודקים שרצף המילים זהה
 * למקור בדיוק; אם לא (תקלה ביישור), מחזירים את המקור כולו. כך הפיסוק נשמר והמילים לא זזות.
 */
import { buildVersionCompare } from "./editorVersionCompare";
import { comparableWordKey } from "./textAdjudication";

/** פעולות שאסור להן לשנות מילים. "fix_and_split" משנה מילים בכוונה, ולכן אינה כאן. */
export const WORD_LOCKED_ACTIONS: readonly string[] = ["punctuation", "paragraphs", "split_paragraphs"];

export function isWordLockedAction(action: string | undefined): boolean {
  return !!action && WORD_LOCKED_ACTIONS.includes(action);
}

export type WordLockResult = {
  /** הטקסט אחרי הנעילה: הפיסוק והפסקאות מהתשובה, המילים מהמקור. */
  text: string;
  /** בכמה מקומות המודל שינה מילים, והמקור הוחזר. */
  revertedPlaces: number;
  /** כמה מילים מקוריות הוחזרו (מילים שהמודל שינה או מחק). */
  restoredWords: number;
  /** "all": היישור לא הצליח או לא עבר את הבדיקה, והוחזר המקור כולו. */
  fallback: "none" | "all";
};

/** רצף המילים בלבד, לפי אותו כלל שמסווג הבדל כ"פיסוק" בעורך: בלי ניקוד, גרשיים ופיסוק חיצוני. */
export function wordKeys(text: string): string[] {
  return (text.match(/\S+/g) || []).map(comparableWordKey).filter((key) => key.startsWith("word:"));
}

export function sameWords(a: string, b: string): boolean {
  const left = wordKeys(a);
  const right = wordKeys(b);
  return left.length === right.length && left.every((key, index) => key === right[index]);
}

function trailingSpace(text: string): string {
  return text.match(/\s*$/)?.[0] ?? "";
}

/**
 * מחזיר את התשובה של המודל, אבל עם המילים של המקור בדיוק.
 * original: הטקסט לפני הפעולה. edited: התשובה של המודל.
 */
export function lockWords(original: string, edited: string): WordLockResult {
  if (sameWords(original, edited)) {
    return { text: edited, revertedPlaces: 0, restoredWords: 0, fallback: "none" };
  }
  const compare = buildVersionCompare(edited, original);
  if (compare.tooLarge) {
    return { text: original, revertedPlaces: 0, restoredWords: wordKeys(original).length, fallback: "all" };
  }
  let revertedPlaces = 0;
  let restoredWords = 0;
  const parts = compare.units.map((unit) => {
    if (unit.type !== "words") return unit.leftText;          // זהה, רווח או פיסוק: מהתשובה
    revertedPlaces += 1;
    restoredWords += wordKeys(unit.rightText).length;
    if (!unit.rightText.trim()) return "";                     // המודל הוסיף מילים: מוחקים אותן
    // המילים מהמקור, והרווח שאחריהן מהתשובה — כדי לשמור ירידת שורה שהמודל הוסיף
    const ending = unit.leftText ? trailingSpace(unit.leftText) : trailingSpace(unit.rightText);
    // סימן הפיסוק שהמודל שם בסוף הקטע שהוחזר (נקודה, פסיק, שאלה) נשמר, אם במקור לא היה סימן
    const mark = unit.leftText.trimEnd().match(/[.,?!:;]+$/u)?.[0] ?? "";
    const words = unit.rightText.trimEnd();
    const keepMark = mark && !/[.,?!:;]$/u.test(words) ? mark : "";
    return words + keepMark + (ending || " ");
  });
  const text = parts.join("").replace(/[ \t]+$/u, "");
  if (!sameWords(original, text)) {
    return { text: original, revertedPlaces, restoredWords: wordKeys(original).length, fallback: "all" };
  }
  return { text, revertedPlaces, restoredWords, fallback: "none" };
}
