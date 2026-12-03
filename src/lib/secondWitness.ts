/**
 * בחירת "עד שני" לתיקון שיעור תורה: תמלול נוסף של אותה הקלטה, ממנוע אחר.
 *
 * למה: כשהמתקן מקבל שני תמלולים של אותה הקלטה, הוא מכריע במקומות שבהם הם חלוקים
 * לפי שתי עדויות מהקול במקום לנחש. במדידה על 11 שיעורים זה העלה את אחוזי ההצלחה
 * מ-93.06 ל-93.54 (01.12.2026).
 *
 * העורך כבר שומר כל "תמלול נוסף מאותה הקלטה" כגרסה עם שם המנוע שיצר אותה. כאן רק
 * בוחרים מתוך הגרסאות האלה את אלה שמתאימות לשמש עד שני.
 */

export interface WitnessSource {
  id: string;
  text: string;
  timestamp?: Date;
  source?: string;
  engineLabel?: string | null;
}

export interface WitnessCandidate {
  id: string;
  label: string;
  text: string;
}

const squash = (value: string) => value.normalize('NFKC').replace(/\s+/g, ' ').trim();

/** מספר המילים, לבדיקה שהעד באמת מכסה את אותה הקלטה. */
const wordCount = (value: string) => value.split(/\s+/).filter(Boolean).length;

/**
 * הגרסאות שיכולות לשמש עד שני לטקסט הראשי, מהחדשה לישנה.
 *
 * עד מתאים הוא תמלול של מנוע (יש לו שם מנוע), שאינו הטקסט הראשי עצמו, ושאורכו
 * קרוב לאורך הטקסט הראשי — תמלול של חצי הקלטה, או של הקלטה אחרת, היה מטעה את המתקן.
 */
export function witnessCandidates(versions: WitnessSource[], mainText: string): WitnessCandidate[] {
  const main = squash(mainText);
  const mainWords = wordCount(main);
  if (!mainWords) return [];
  const seen = new Set<string>([main]);
  const found: Array<WitnessCandidate & { time: number }> = [];
  for (const version of versions) {
    const engine = (version.engineLabel || '').trim();
    if (!engine || typeof version.text !== 'string') continue;
    // רק תמלול מקורי של מנוע הוא עד עצמאי. גרסה מתוקנת או ערוכה (גם אם נשמר לה שם המנוע)
    // כבר מכילה את הכרעות המתקן, ושליחתה כעד מוסיפה רק רעש (נמצא ב-03.12.2026).
    if (version.source && version.source !== 'original') continue;
    const text = squash(version.text);
    if (!text || seen.has(text)) continue;
    const ratio = wordCount(text) / mainWords;
    if (ratio < 0.7 || ratio > 1.3) continue;
    seen.add(text);
    found.push({ id: version.id, label: engine, text: version.text, time: version.timestamp?.getTime() ?? 0 });
  }
  return found
    .sort((a, b) => b.time - a.time)
    .map(({ id, label, text }) => ({ id, label, text }));
}
