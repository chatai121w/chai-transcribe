/**
 * מרכז הבדיקות (08.12.2026): דפי המדידה, ההשוואות ומעבדת ההנחיות רצים בשרת שבמחשב של המשתמש,
 * בכתובת /lab/. הנתונים (הקלטות, טקסטים נכונים, הכרעות) לא עולים לענן — האתר רק מקשר אליהם.
 *
 * השרת מגיש את /lab/ רק לבקשות מהמחשב עצמו. לכן:
 *  - כתובת שרת מקומית (127.0.0.1 / localhost) → קישור ישיר אליה;
 *  - כתובת יחסית (/whisper, שמועברת לשרת) → קישור רק כשהדף עצמו נפתח במחשב (localhost),
 *    ואז ישירות לשרת בפתחה הקבועה; כשהדף נפתח מהטלפון ברשת הפרטית — אין קישור;
 *  - כל כתובת אחרת (רשת, ענן) → אין קישור.
 */
const LOCAL_HOSTS = new Set(["127.0.0.1", "localhost", "[::1]", "::1"]);
export const LOCAL_SERVER_ORIGIN = "http://127.0.0.1:3000";

export function testingCenterUrl(
  serverUrl: string | null | undefined,
  pageHost: string = typeof window !== "undefined" ? window.location.hostname : "",
  discoveredUrl: string | null = null,
): string | null {
  if (!serverUrl) return null;
  if (serverUrl.startsWith("/")) {
    if (!LOCAL_HOSTS.has(pageHost)) return null;
    return `${(discoveredUrl || LOCAL_SERVER_ORIGIN).replace(/\/$/, "")}/lab/`;
  }
  try {
    const url = new URL(serverUrl);
    if (!LOCAL_HOSTS.has(url.hostname)) return null;
    return `${url.origin}/lab/`;
  } catch {
    return null;
  }
}

/**
 * הבדיקה בטלפון (09.12.2026): כשהאתר נפתח מהרשת הפרטית (שם המחשב ב-.ts.net, למשל מהטלפון) והשרת מועבר דרך
 * /whisper — הקישור הוא באותה כתובת: /whisper/lab/quiz/. השרת מגיש רק את דף הבדיקה ונקודות הנתונים שלו לרשת
 * הפרטית; כל שאר מרכז הבדיקות נשאר רק למחשב עצמו. בכל מקרה אחר — אין קישור.
 */
export function phoneQuizUrl(
  serverUrl: string | null | undefined,
  pageHost: string = typeof window !== "undefined" ? window.location.hostname : "",
): string | null {
  if (!serverUrl || !serverUrl.startsWith("/") || serverUrl.startsWith("//")) return null;
  if (!pageHost.toLowerCase().endsWith(".ts.net")) return null;
  return `${serverUrl.replace(/\/+$/, "")}/lab/quiz/`;
}
