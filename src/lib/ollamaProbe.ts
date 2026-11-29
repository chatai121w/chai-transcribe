/*
  בדיקה אחת משותפת: האם תוכנת המודלים המקומיים (Ollama) פועלת.

  כמה רכיבים באותו מסך שואלים את השאלה הזאת, כל אחד בנפרד — בעורך הטקסט ארבעה.
  כל אחד פנה לשתי כתובות, כך שכל פתיחה של העורך שלחה שמונה בקשות, וכשהתוכנה כבויה
  כולן נכשלות ומציפות את יומן הדפדפן. כאן בקשות שיוצאות באותו רגע חולקות בדיקה
  אחת, וכישלון טרי אינו נבדק שוב מיד.

  הצלחה אינה נשמרת: מי ששואל אחרי הורדה או מחיקה של מודל מקבל רשימה עדכנית.
*/

export type OllamaProbe<Model = unknown> =
  | { ok: true; url: string; models: Model[] }
  | { ok: false; timedOut: boolean };

/** כמה זמן כישלון נחשב טרי, כך ששואל נוסף מקבל אותו בלי בקשה חדשה. */
export const FAILURE_REUSE_MS = 1500;
const PROBE_TIMEOUT_MS = 5000;

let inFlight: { baseUrl: string; promise: Promise<OllamaProbe> } | null = null;
let lastFailure: { baseUrl: string; at: number; result: OllamaProbe } | null = null;

/** הכתובות שמנסים: הכתובת שהוגדרה, ואם היא localhost — גם הכתובת המספרית שלה. */
export function ollamaCandidateUrls(baseUrl: string): string[] {
  return baseUrl.includes('localhost')
    ? [baseUrl, baseUrl.replace('localhost', '127.0.0.1')]
    : [baseUrl];
}

async function runProbe(baseUrl: string, fetchImpl: typeof fetch): Promise<OllamaProbe> {
  let timedOut = false;
  for (const url of ollamaCandidateUrls(baseUrl)) {
    try {
      const res = await fetchImpl(`${url}/api/tags`, { signal: AbortSignal.timeout(PROBE_TIMEOUT_MS) });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      return { ok: true, url, models: data.models || [] };
    } catch (err) {
      if (err instanceof Error && err.name === 'TimeoutError') timedOut = true;
      // ממשיכים לכתובת הבאה
    }
  }
  return { ok: false, timedOut };
}

export function probeOllama<Model = unknown>(
  baseUrl: string,
  fetchImpl: typeof fetch = fetch,
  now: () => number = Date.now,
): Promise<OllamaProbe<Model>> {
  if (inFlight && inFlight.baseUrl === baseUrl) return inFlight.promise as Promise<OllamaProbe<Model>>;
  if (lastFailure && lastFailure.baseUrl === baseUrl && now() - lastFailure.at < FAILURE_REUSE_MS) {
    return Promise.resolve(lastFailure.result as OllamaProbe<Model>);
  }

  const promise = runProbe(baseUrl, fetchImpl).then((result) => {
    lastFailure = result.ok ? null : { baseUrl, at: now(), result };
    return result;
  }).finally(() => {
    if (inFlight?.promise === promise) inFlight = null;
  });
  inFlight = { baseUrl, promise };
  return promise as Promise<OllamaProbe<Model>>;
}

/** לבדיקות בלבד: מנקה את המצב המשותף. */
export function resetOllamaProbe(): void {
  inFlight = null;
  lastFailure = null;
}
