const running = new Map<string, Promise<unknown>>();

/**
 * כשכמה רכיבים מבקשים אותו דבר באותו רגע יוצאת פנייה אחת, וכולם מקבלים את התשובה שלה.
 * אין כאן שמירה לאחר מכן: פנייה שהסתיימה אינה משמשת שוב. לא להשתמש אחרי שינוי נתונים,
 * כי פנייה שכבר יצאה עלולה להחזיר את המצב שלפני השינוי.
 */
export function shareInFlight<T>(key: string, load: () => Promise<T>): Promise<T> {
  const existing = running.get(key) as Promise<T> | undefined;
  if (existing) return existing;
  const promise = load().finally(() => {
    if (running.get(key) === promise) running.delete(key);
  });
  running.set(key, promise);
  return promise;
}
