/**
 * החלפה או מחיקה של מילה אחת בתוך טקסט, בלי לגעת בשום דבר אחר.
 *
 * התקלה שזה פותר (נמצאה ב-01.12.2026): תיקון מילה בלחיצה ימנית בנה את כל הטקסט מחדש
 * כרצף מילים עם רווח אחד ביניהן. התוצאה: כל מעברי השורה נמחקו. מי שהריץ "פיסוק +
 * פסקאות" ואחר כך תיקן מילה אחת, איבד את כל חלוקת הפסקאות.
 *
 * כאן מוחלפת רק המילה עצמה, וכל הרווחים ומעברי השורה שסביבה נשארים כמו שהיו.
 */

/**
 * מחליף את המילה במקום index (לפי סדר המילים בטקסט) במילים החדשות. רשימה ריקה מוחקת
 * את המילה. מחזיר null כשהמקום אינו קיים — ואז מי שקרא מחליט מה לעשות, במקום שהטקסט
 * ישתנה במקום הלא נכון.
 *
 * המילים נספרות כמו בשאר העורך: רצפים שאינם רווח, בטקסט בלי רווחים בקצוות.
 */
export function replaceWordKeepingLayout(text: string, index: number, replacement: string[]): string | null {
  const body = text.trim();
  if (!body) return null;
  // חלוקה ששומרת את המפרידים: במקומות הזוגיים מילים, ובאי-זוגיים הרווחים ומעברי השורה שביניהן
  const parts = body.split(/(\s+)/);
  const wordCount = (parts.length + 1) / 2;
  if (!Number.isInteger(index) || index < 0 || index >= wordCount) return null;

  const at = index * 2;
  const words = replacement.map((word) => word.trim()).filter(Boolean);
  if (words.length > 0) {
    parts[at] = words.join(" ");
    return parts.join("");
  }

  // מחיקה: המילה יורדת יחד עם מפריד אחד, כדי שלא יישארו שני רווחים או שורה ריקה מיותרת
  if (wordCount === 1) return "";
  if (index === 0) {
    parts.splice(at, 2);                     // המילה והמפריד שאחריה
  } else if (index === wordCount - 1) {
    parts.splice(at - 1, 2);                 // המפריד שלפניה והמילה
  } else {
    const before = parts[at - 1];
    const after = parts[at + 1];
    parts.splice(at - 1, 3, strongerSeparator(before, after));
  }
  return parts.join("");
}

/** מבין שני מפרידים, זה ששומר יותר על המבנה: מעבר שורה גובר על רווח, ושורה ריקה על מעבר שורה. */
function strongerSeparator(before: string, after: string): string {
  const breaks = (value: string) => (value.match(/\n/g) || []).length;
  if (breaks(before) === 0 && breaks(after) === 0) return " ";
  return breaks(after) > breaks(before) ? after : before;
}

/** מספר המילים בטקסט, באותה ספירה שבה משתמשת ההחלפה. */
export function countWords(text: string): number {
  const body = text.trim();
  return body ? body.split(/\s+/).length : 0;
}
