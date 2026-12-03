/**
 * זיהוי שיעור קשה (03.12.2026): מחלוקת בין שני מנועים חינמיים בתחילת השיעור מנבאת כמה המנוע
 * יטעה בשיעור כולו. נמדד על 38 שיעורי מבחן (scripts/difficulty_signal.py): מתאם 0.71; בסף 8%
 * נתפסים 20 מתוך 25 השיעורים הקשים (שגיאה מעל 10%), עם 5 התרעות שווא — שעולות רק כמה שקלים.
 */

export const HARD_THRESHOLD = 8;
export const FIRST_WORDS = 300;
/** כמה שניות מתחילת ההקלטה מתמללים לבדיקה — מספיק לכ-300 מילים. */
export const CHECK_SECONDS = 180;

const FINALS: Record<string, string> = { 'ך': 'כ', 'ם': 'מ', 'ן': 'נ', 'ף': 'פ', 'ץ': 'צ' };

/** כמו normalise בכלי המדידה: בלי ניקוד, בלי פיסוק, בלי הבדל באותיות סופיות. */
export function normalizeWords(text: string): string[] {
  return (text || '')
    .normalize('NFC')
    .replace(/[֑-ׇ]/g, '')
    .replace(/[^א-תA-Za-z0-9\s]/g, ' ')
    .split(/\s+/)
    .filter(Boolean)
    .map((word) => word.replace(/[ךםןףץ]/g, (letter) => FINALS[letter]).toLowerCase());
}

/** כמה מילים של א נמצאות במקומן ב-ב (יישור מילה מול מילה). */
function matchedWords(a: string[], b: string[]): number {
  const rows = a.length + 1;
  const cols = b.length + 1;
  const dist = new Uint32Array(rows * cols);
  for (let i = 0; i < rows; i += 1) dist[i * cols] = i;
  for (let j = 0; j < cols; j += 1) dist[j] = j;
  for (let i = 1; i < rows; i += 1) {
    for (let j = 1; j < cols; j += 1) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      dist[i * cols + j] = Math.min(dist[(i - 1) * cols + j] + 1, dist[i * cols + j - 1] + 1, dist[(i - 1) * cols + j - 1] + cost);
    }
  }
  let i = a.length;
  let j = b.length;
  let matched = 0;
  while (i > 0 && j > 0) {
    const here = dist[i * cols + j];
    if (a[i - 1] === b[j - 1] && here === dist[(i - 1) * cols + j - 1]) { matched += 1; i -= 1; j -= 1; }
    else if (here === dist[(i - 1) * cols + j - 1] + 1) { i -= 1; j -= 1; }
    else if (here === dist[(i - 1) * cols + j] + 1) i -= 1;
    else j -= 1;
  }
  return matched;
}

/**
 * אחוז המחלוקת בתחילת השיעור: הטקסט שבעורך מול תמלול של מנוע שני על אותן דקות.
 * משווים רק את החלק המשותף — כמה מילים שהתמלול הקצר הספיק לכסות, ולכל היותר 300.
 */
export function startDisagreement(mainText: string, checkText: string): number | null {
  const check = normalizeWords(checkText);
  if (check.length < 40) return null;              // מעט מדי מילים כדי להחליט
  const main = normalizeWords(mainText).slice(0, Math.min(FIRST_WORDS, Math.round(check.length * 0.9)));
  if (!main.length) return null;
  return Math.round(1000 * (1 - matchedWords(main, check.slice(0, Math.round(main.length * 1.2))) / main.length)) / 10;
}

export function isHardLesson(disagreement: number): boolean {
  return disagreement >= HARD_THRESHOLD;
}

/** תחילת הטקסט (300 המילים שהבדיקה משווה), אחרי ניקוי. */
function startWords(text: string): string[] {
  return normalizeWords(text).slice(0, FIRST_WORDS);
}

/**
 * האם תחילת הטקסט שבעורך היא עדיין הפלט המקורי של המנוע. הבדיקה האוטומטית רצה רק אז:
 * הסף נמדד מול פלט גולמי, וטקסט שכבר תוקן בקלוד היה נראה "קשה" או "קל" שלא בצדק.
 * שינויים אחרי 300 המילים הראשונות לא משנים את התוצאה, ולכן לא נחשבים.
 */
export function startUnchanged(text: string, original: string | null | undefined): boolean {
  if (!original?.trim()) return false;
  const a = startWords(text);
  const b = startWords(original);
  return a.length >= 40 && a.length === b.length && a.every((word, index) => word === b[index]);
}

/** מפתח לזכירת התוצאה: תחילת הטקסט וגודל ההקלטה. אותו תמלול ואותה הקלטה ← אותה תוצאה. */
export function difficultyKey(text: string, audioSize: number): string {
  let hash = 5381;
  for (const char of startWords(text).join(' ')) hash = ((hash * 33) ^ char.charCodeAt(0)) >>> 0;
  return `difficulty:${audioSize}:${hash.toString(36)}`;
}
