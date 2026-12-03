/**
 * השוואה לשירותי תמלול חיצוניים (מילאי, אלף בוט ועוד) — הפנייה לשרת המקומי והחישובים לטבלה.
 *
 * המדידה עצמה רצה בשרת (server/external_services.py), עם אותו סרגל של כל המדידות בפרויקט,
 * כדי שהמספר של שירות חיצוני יהיה בר־השוואה ישירה למספר של המנועים שלנו.
 */
import { getApiKey } from '@/lib/keyCrypto';
import { fetchLocalServer, getServerUrl } from '@/lib/serverConfig';

export interface ExternalService {
  id: string;
  name: string;
  url: string;
  free: string;
  price: string;
  notes: string;
}

export interface ExternalLesson {
  id: string;
  fixed: boolean;
  label: string;
  has_audio: boolean;
  gold: boolean;
}

export interface LessonScore {
  words: number;
  correct: number;
  percent: number;
  lenient_percent: number;
  substitutions: number;
  deletions: number;
  insertions: number;
}

/** לכל שיעור: ציון מול כל טקסט נכון שיש (dataset תמיד, gold כשאדם בדק). */
export type ScoresByReference = Partial<Record<'dataset' | 'gold', LessonScore>>;

export interface ComparisonRow {
  kind: 'service' | 'ours';
  id: string;
  name: string;
  lessons: Record<string, ScoresByReference>;
}

export interface ExternalOverview {
  services: ExternalService[];
  lessons: ExternalLesson[];
  /** השיעורים הקבועים להשוואה: מזהה ← תיאור */
  fixed_lessons: Record<string, string>;
  rows: ComparisonRow[];
  best: Record<string, { percent: number; time: string }>;
}

export interface ImportResult {
  scores: ScoresByReference;
  previous_record: number | null;
  below_record: boolean;
}

function headers(json = false): Record<string, string> {
  const result: Record<string, string> = json ? { 'Content-Type': 'application/json' } : {};
  const key = getApiKey('whisper_api_key');
  if (key) result['X-API-Key'] = key;
  return result;
}

async function readJson<T>(response: Response): Promise<T> {
  let data: unknown = null;
  try { data = await response.json(); } catch { /* תשובה שאינה בפורמט הצפוי */ }
  if (response.status === 404) throw new Error('שרת התמלול המקומי פועל בגרסה ישנה. הפעל אותו מחדש ונסה שוב.');
  const error = (data as { error?: string } | null)?.error;
  if (!response.ok || error) throw new Error(error || `השרת החזיר שגיאה (קוד ${response.status})`);
  return data as T;
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetchLocalServer(`${getServerUrl()}${path}`, init);
  } catch {
    throw new Error('ההשוואה פועלת דרך שרת התמלול המקומי, והוא אינו זמין. הפעל אותו ונסה שוב.');
  }
  return readJson<T>(response);
}

export async function fetchExternalOverview(): Promise<ExternalOverview> {
  return call<ExternalOverview>('/external/overview', { headers: headers() });
}

export async function saveExternalService(service: Partial<ExternalService> & { name: string }): Promise<ExternalService[]> {
  const data = await call<{ services: ExternalService[] }>('/external/services', {
    method: 'POST', headers: headers(true), body: JSON.stringify(service),
  });
  return data.services;
}

/** ייבוא התמלול שהשירות החזיר: טקסט מודבק או קובץ (טקסט, כתוביות או וורד). */
export async function importExternalTranscript(service: string, lesson: string, source: { text?: string; file?: File }): Promise<ImportResult> {
  const form = new FormData();
  form.append('service', service);
  form.append('lesson', lesson);
  if (source.file) form.append('file', source.file);
  else form.append('text', source.text || '');
  return call<ImportResult>('/external/import', { method: 'POST', headers: headers(), body: form });
}

export function lessonAudioUrl(lesson: string): string {
  return `${getServerUrl()}/external/audio/${encodeURIComponent(lesson)}`;
}

/** ציון משולב לכמה שיעורים: סך המילים הנכונות חלקי סך המילים (לא ממוצע של אחוזים). */
export function combinedScore(row: ComparisonRow, lessons: string[], reference: 'dataset' | 'gold'): { percent: number; lenient: number; complete: boolean } | null {
  let correct = 0;
  let words = 0;
  let lenientCorrect = 0;
  let found = 0;
  for (const lesson of lessons) {
    const score = row.lessons[lesson]?.[reference];
    if (!score) continue;
    found += 1;
    correct += score.correct;
    words += score.words;
    lenientCorrect += (score.lenient_percent / 100) * score.words;
  }
  if (!words) return null;
  return {
    percent: Math.round((10000 * correct) / words) / 100,
    lenient: Math.round((10000 * lenientCorrect) / words) / 100,
    complete: found === lessons.length,
  };
}
