/**
 * זיהוי מקורות בשיעור תורה ואימותם — הפנייה לשרת המקומי והכנסת ההפניות לטקסט.
 *
 * הזיהוי (קלוד) והאימות מול ספריא רצים בשרת (server/source_finder.py). כאן רק שולחים,
 * מציגים, ומכניסים לטקסט "(חולין יט ע״ב)" אחרי ציטוט שהמשתמש אישר.
 */
import { getApiKey } from '@/lib/keyCrypto';
import { fetchLocalServer, getServerUrl } from '@/lib/serverConfig';

export type SourceStatus = 'מדויק' | 'מאומת' | 'על פי' | 'לא אומת' | 'לא נבדק';

export interface FoundSource {
  quote: string;
  ref: string;
  label: string;
  kind: string;
  status: SourceStatus;
  score: number;
  found_ref: string;
  snippet: string;
  corrected_ref?: string;
  proposed_label?: string;
}

export interface SourcesResult {
  sources: FoundSource[];
  dollars: number;
  model: string;
}

/** מקור שמותר לסמן מראש: נמצא בטקסט האמיתי. */
export function isTrusted(source: FoundSource): boolean {
  return source.status === 'מדויק' || source.status === 'מאומת';
}

export async function findSources(text: string, model = 'claude-fable-5-2'): Promise<SourcesResult> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  const key = getApiKey('whisper_api_key');
  if (key) headers['X-API-Key'] = key;
  let response: Response;
  try {
    response = await fetchLocalServer(`${getServerUrl()}/sources/find`, {
      method: 'POST', headers, body: JSON.stringify({ text, model }),
    });
  } catch {
    throw new Error('זיהוי המקורות פועל דרך שרת התמלול המקומי, והוא אינו זמין. הפעל אותו ונסה שוב.');
  }
  let data: Partial<SourcesResult> & { error?: string } = {};
  try { data = await response.json(); } catch { /* תשובה שאינה בפורמט הצפוי */ }
  if (response.status === 404) throw new Error('שרת התמלול המקומי פועל בגרסה ישנה. הפעל אותו מחדש ונסה שוב.');
  if (!response.ok || data.error) throw new Error(data.error || `זיהוי המקורות נכשל (קוד ${response.status})`);
  return { sources: data.sources || [], dollars: data.dollars ?? 0, model: data.model || model };
}

const SEPARATOR = '[\\s,.:;"\'״׳?!־\\-]+';

function escape(word: string): string {
  return word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/** איפה הציטוט מסתיים בטקסט: קודם התאמה מדויקת, ואם אין — אותן מילים עם פיסוק שונה ביניהן. */
export function quoteEnd(text: string, quote: string): number {
  const at = text.indexOf(quote);
  if (at >= 0) return at + quote.length;
  const words = quote.split(/\s+/).map((word) => word.replace(/^[^\p{L}]+|[^\p{L}]+$/gu, '')).filter(Boolean);
  if (!words.length) return -1;
  const match = new RegExp(words.map(escape).join(SEPARATOR), 'u').exec(text);
  return match ? match.index + match[0].length : -1;
}

/** מכניס "(הפניה)" אחרי כל ציטוט שנבחר. מחזיר את הטקסט ואת מספר ההפניות שנכנסו. */
export function insertReferences(text: string, sources: FoundSource[]): { text: string; count: number } {
  const places = sources
    .map((source) => ({ end: quoteEnd(text, source.quote), label: source.label }))
    .filter((place) => place.end >= 0)
    .sort((a, b) => b.end - a.end);            // מהסוף להתחלה, כדי שהמיקומים לא יזוזו
  let out = text;
  let count = 0;
  const used = new Set<number>();
  for (const place of places) {
    if (used.has(place.end)) continue;
    used.add(place.end);
    out = `${out.slice(0, place.end)} (${place.label})${out.slice(place.end)}`;
    count += 1;
  }
  return { text: out, count };
}
