/**
 * שמירה על הקישור בין העורך לרשומה השמורה, כשהדף נטען מחדש.
 *
 * התקלה שזה פותר (נמצאה ב-01.12.2026, בשיעור שתומלל מיוטיוב): טקסט שהגיע לעורך ממסך
 * אחר מגיע בלי מזהה של רשומה, כי הרשומה נוצרת רק בשמירה הראשונה. הדפדפן זוכר את מה
 * שהועבר מהמסך הקודם גם אחרי ריענון, ולכן בריענון העורך ראה שוב "טקסט חדש בלי רשומה":
 * הוא מחק את הקישור לרשומה שכבר נוצרה, החזיר את הטקסט המקורי במקום העריכה, והשאיר
 * את הגרסאות השמורות בענן מנותקות. שמירה נוספת יצרה רשומה כפולה.
 *
 * הכלל: אם הטקסט שהגיע מהמסך הקודם הוא אותו טקסט שממנו התחילה העבודה השמורה במחשב,
 * זה ריענון של אותה עבודה ולא ייבוא חדש — והקישור לרשומה נשמר.
 */

function sameText(first: string, second: string): boolean {
  return first.trim() === second.trim();
}

/**
 * מחזיר את מזהה הרשומה שאליה העורך צריך להישאר מקושר, או null אם זה ייבוא חדש.
 *
 * @param stateText        הטקסט שהגיע מהמסך הקודם
 * @param savedTranscriptId מזהה הרשומה שנשמר במחשב בזמן העבודה
 * @param savedVersionsJson רשימת הגרסאות שנשמרה במחשב, כפי שהיא שמורה
 */
export function resumedTranscriptId(
  stateText: string | null | undefined,
  savedTranscriptId: string | null | undefined,
  savedVersionsJson: string | null | undefined,
): string | null {
  if (!stateText || !stateText.trim() || !savedTranscriptId || !savedVersionsJson) return null;
  let versions: unknown;
  try {
    versions = JSON.parse(savedVersionsJson);
  } catch {
    return null;
  }
  if (!Array.isArray(versions)) return null;
  const startedFromThisText = versions.some((version) => {
    const text = (version as { text?: unknown } | null)?.text;
    return typeof text === 'string' && sameText(text, stateText);
  });
  return startedFromThisText ? savedTranscriptId : null;
}
