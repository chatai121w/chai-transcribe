/**
 * הכתובת של קובץ שהשרת המקומי מגיש, בלי להוסיף את קידומת השרת פעמיים.
 *
 * התקלה שזה פותר (01.12.2026): אחרי תמלול מקישור, כתובות קובצי התוצאה נשמרו כבר
 * עם קידומת השרת ("/whisper/yt/file/..."). שלב השמירה בענן הוסיף את הקידומת שוב
 * ("/whisper/whisper/yt/file/..."), קיבל "לא נמצא" על כל קובץ, דילג בשקט — והציג
 * "שמירה בענן 100%" למרות שדבר לא נשמר.
 */
export function localFileUrl(server: string | null | undefined, url: string): string {
  if (/^https?:\/\//i.test(url)) return url;
  const path = url.startsWith("/") ? url : `/${url}`;
  const base = (server || "").replace(/\/+$/, "");
  if (!base) return path;
  if (path === base || path.startsWith(`${base}/`)) return path;       // הקידומת כבר שם
  return `${base}${path}`;
}
