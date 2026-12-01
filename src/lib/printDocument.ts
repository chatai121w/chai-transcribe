/**
 * מסמך להדפסה (ולשמירה כקובץ להדפסה) שהדפדפן עצמו מצייר.
 *
 * התקלה שזה פותר (נמצאה במיפוי העורך, נבדקה ב-01.12.2026): הכפתור הכללי "ייצוא לקובץ
 * להדפסה" בנה את הקובץ בספרייה שהגופן המובנה שלה אינו מכיל אותיות עבריות, ולא הוטמע
 * שום גופן אחר. הקובץ ירד "בהצלחה", והעברית בו הייתה רצף של סימנים חסרי פשר.
 * כשהדפדפן מצייר את הדף, העברית והכיוון מימין לשמאל יוצאים נכון, ומחלון ההדפסה
 * בוחרים "שמירה כקובץ".
 */

export function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

const PAGE_STYLE = [
  "body{font-family:Arial,'Segoe UI',sans-serif;direction:rtl;text-align:right;padding:40px;line-height:1.8;color:#111}",
  "h1{font-size:20px;margin:0 0 4px}",
  ".date{color:#777;font-size:12px;margin:0 0 20px}",
  "p{margin:0 0 12px;white-space:pre-wrap}",
  "@media print{body{padding:20px}}",
].join("");

/** עוטף תוכן מוכן (כבר בסימון של דף) בדף שלם מימין לשמאל. */
export function printableHtmlDocument(bodyHtml: string, title = "ייצוא להדפסה"): string {
  return `<!DOCTYPE html><html dir="rtl" lang="he"><head><meta charset="UTF-8"><title>${escapeHtml(title)}</title>`
    + `<style>${PAGE_STYLE}</style></head><body>${bodyHtml}</body></html>`;
}

/**
 * דף להדפסה מטקסט רגיל: כותרת, תאריך, והטקסט מחולק לפסקאות לפי שורה ריקה.
 * מעברי שורה בתוך פסקה נשמרים. כל תו מיוחד מנוטרל, כך שטקסט של תמלול אינו יכול
 * להפוך לסימון של דף.
 */
export function printableTextDocument({ title, text, dateLabel }: {
  title: string;
  text: string;
  dateLabel?: string;
}): string {
  const paragraphs = text
    .replace(/\r\n/g, "\n")
    .split(/\n{2,}/)
    .map((paragraph) => paragraph.trim())
    .filter(Boolean)
    .map((paragraph) => `<p>${escapeHtml(paragraph)}</p>`)
    .join("");
  const heading = title.trim() ? `<h1>${escapeHtml(title.trim())}</h1>` : "";
  const date = dateLabel?.trim() ? `<div class="date">${escapeHtml(dateLabel.trim())}</div>` : "";
  return printableHtmlDocument(heading + date + paragraphs, title.trim() || undefined);
}

/**
 * פותח את הדף בחלון חדש ומפעיל הדפסה. מחזיר false אם הדפדפן חסם את החלון,
 * כדי שהקורא יסביר למשתמש מה לעשות במקום להיכשל בשקט.
 */
export function openPrintWindow(html: string, open: typeof window.open = window.open.bind(window)): boolean {
  const printWindow = open("", "_blank");
  if (!printWindow) return false;
  printWindow.document.write(html);
  printWindow.document.close();
  printWindow.print();
  return true;
}
