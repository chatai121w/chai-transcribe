/**
 * שמירת התמלול המקורי לפני שמחליפים אותו.
 *
 * התקלה שזה פותר (נמצאה ב-01.12.2026): "שמור והחלף מקור" — וגם הכפתור שכתוב עליו רק
 * "שמור" — כתבו את הטקסט הערוך על התמלול המקורי שבענן. מה שהמנוע כתב במקור נמחק.
 * זה חשוב במיוחד כאן: כדי למדוד מנוע וכדי לאמן אותו צריך את שני הצדדים — מה שהמנוע
 * כתב, ומה שתוקן ביד. בלי המקור, שיעור שתוקן ביד אינו יכול לשמש לא למדידה ולא לאימון.
 *
 * הפתרון אינו לשנות את פעולת הכפתור (יש מי שרגיל אליה), אלא לוודא שלפני ההחלפה
 * המקור נשמר כגרסה. כך ההחלפה לעולם אינה מוחקת מידע.
 */

/** טקסט להשוואה: הבדלים ברווחים ובמעברי שורה אינם הופכים שני טקסטים לשונים. */
export function comparableText(text: string | null | undefined): string {
  return (text || "").normalize("NFKC").replace(/\s+/g, " ").trim();
}

/**
 * האם צריך לשמור את המקור כגרסה לפני שמחליפים אותו.
 *
 * לא צריך כשאין מקור, כשהטקסט החדש זהה לו (אין מה לאבד), או כשהוא כבר שמור באחת
 * הגרסאות (אחרת כל שמירה הייתה מוסיפה עוד עותק של אותו טקסט).
 */
export function originalNeedsBackup(
  original: string | null | undefined,
  edited: string | null | undefined,
  savedVersionTexts: Array<string | null | undefined>,
): boolean {
  const source = comparableText(original);
  if (!source) return false;
  if (source === comparableText(edited)) return false;
  return !savedVersionTexts.some((saved) => comparableText(saved) === source);
}
