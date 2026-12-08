/**
 * חשבון החלון של ההשמעה בתוך קטע השמע (08.12.2026).
 *
 * המחשב חותך לכל מקום קטע: מ-1.5 שניות לפני המקום עד 1.5 שניות אחריו (clip_t0..clip_t1 בהקלטה המלאה).
 * הטלפון משמיע בתוך הקטע: המקום עצמו, ועוד "שניות לפני / אחרי" לפי ההגדרה — אבל לא מעבר לגבולות הקטע.
 * אותו חשבון בצד המחשב: place_in_clip ב-scripts/lab/cloud_review_sync.py (ונבדק בשני הצדדים באותם מספרים).
 */

const r2 = (x: number) => Math.round(x * 100) / 100;

/** המקום בתוך הקטע (שניות מתחילת הקטע). בלי זמן — null. */
export function placeInClip(
  t0: number | null | undefined,
  t1: number | null | undefined,
  clipT0: number | null | undefined,
  clipT1: number | null | undefined,
): [number, number] | null {
  if (t0 == null || clipT0 == null || clipT1 == null) return null;
  const length = clipT1 - clipT0;
  const s = Math.max(0, Math.min(length, t0 - clipT0));
  const end = (t1 ?? t0 + 2) - clipT0;
  const e = Math.max(s, Math.min(length, end));
  return [r2(s), r2(e)];
}

export interface PlayWindowInput {
  t0: number | null;
  t1: number | null;
  clip_t0: number | null;
  clip_t1: number | null;
  /** יש קטע (בענן) או שמשמיעים מתוך ההקלטה המלאה (מצב ניסיון). */
  hasClip: boolean;
}

/**
 * החלון להשמעה [התחלה, סוף] בזמן של מקור השמע:
 * בקטע — יחסית לתחילת הקטע, ובתוך גבולותיו; בהקלטה מלאה — זמן מוחלט (לא לפני 0).
 * before / after — כמה שניות להוסיף מסביב למקום.
 */
export function playWindow(it: PlayWindowInput, before: number, after: number): [number, number] | null {
  if (it.t0 == null) return null;
  const t1 = it.t1 ?? it.t0 + 2;
  if (it.hasClip) {
    const p = placeInClip(it.t0, t1, it.clip_t0, it.clip_t1);
    if (!p || it.clip_t0 == null || it.clip_t1 == null) return null;
    const length = it.clip_t1 - it.clip_t0;
    return [r2(Math.max(0, p[0] - before)), r2(Math.min(length, p[1] + after))];
  }
  return [r2(Math.max(0, it.t0 - before)), r2(t1 + after)];
}

/** כמה אפשר להוסיף לפני / אחרי בתוך הקטע (כדי שהכפתורים לא יבטיחו יותר ממה שיש). */
export function marginsInClip(it: PlayWindowInput): { before: number; after: number } {
  if (!it.hasClip) return { before: 10, after: 10 };
  const p = placeInClip(it.t0, it.t1, it.clip_t0, it.clip_t1);
  if (!p || it.clip_t0 == null || it.clip_t1 == null) return { before: 0, after: 0 };
  return { before: p[0], after: r2(it.clip_t1 - it.clip_t0 - p[1]) };
}
