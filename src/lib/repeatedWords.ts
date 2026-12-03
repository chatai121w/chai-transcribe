/**
 * חזרות טכניות בתמלול ("של של", "הוא הוא") — מציאה ומחיקה של מה שהמשתמש בחר.
 *
 * למה לא מוחקים הכול אוטומטית (03.12.2026): בשיעור גמרא יש חזרות נכונות — "חמש מנחות של
 * שישים שישים עשרונים" (שישים בכל אחת), "כל מנחה ומנחה". לכן חזרה של מילת קישור קצרה מסומנת
 * מראש, וכל חזרה אחרת מוצגת להחלטת המשתמש. הרעיון נלקח מאקו־תורה, שמוחק בלי לשאול.
 */

/** מילים שחזרה שלהן ברצף היא כמעט תמיד גמגום או התחלה מחודשת. */
const FUNCTION_WORDS = new Set([
  'של', 'את', 'הוא', 'היא', 'זה', 'זו', 'זאת', 'אז', 'כן', 'לא', 'גם', 'על', 'אל', 'עם', 'מה', 'מי',
  'כי', 'אם', 'או', 'אבל', 'רק', 'כל', 'יש', 'אין', 'הם', 'הן', 'אנחנו', 'אני', 'אתה', 'שהוא', 'שזה',
  'וזה', 'וגם', 'אה', 'אמ', 'נו', 'כאילו', 'בעצם', 'עכשיו', 'פה', 'כאן', 'שם', 'עוד', 'אחד',
  // ארמית: מילות קישור קצרות שהמנוע חוזר עליהן (נמצא ב"ליה ליה ליה" בתמלול אמיתי)
  'ליה', 'לה', 'ביה', 'בה', 'הא', 'קא', 'נמי', 'מאי', 'דא', 'אי',
]);

export interface RepeatedWord {
  /** המילה כפי שהיא בטקסט (בלי פיסוק). */
  word: string;
  /** מיקום המופע השני בטקסט — הוא שיימחק. */
  start: number;
  end: number;
  /** כמה מילים לפני ואחרי, להחלטה. */
  context: string;
  /** סימון מראש: מילת קישור קצרה. */
  suggested: boolean;
}

const WORD = /[\p{L}\p{M}'"״׳]+/gu;

function bare(word: string): string {
  return word.replace(/["'״׳]/g, '');
}

/** כל מקום שבו אותה מילה מופיעה פעמיים ברצף (בלי פיסוק ביניהן). */
export function findRepeatedWords(text: string): RepeatedWord[] {
  const words = [...text.matchAll(WORD)].map((match) => ({ word: match[0], start: match.index ?? 0 }));
  const found: RepeatedWord[] = [];
  for (let i = 1; i < words.length; i += 1) {
    const previous = words[i - 1];
    const current = words[i];
    if (bare(previous.word) !== bare(current.word)) continue;
    const between = text.slice(previous.start + previous.word.length, current.start);
    if (!/^\s+$/.test(between)) continue;            // פסיק או נקודה ביניהן: זו לא חזרה טכנית
    const before = words.slice(Math.max(0, i - 5), i - 1).map((item) => item.word).join(' ');
    const after = words.slice(i + 1, i + 5).map((item) => item.word).join(' ');
    found.push({
      word: current.word,
      start: previous.start + previous.word.length,    // כולל הרווח שלפני המופע השני
      end: current.start + current.word.length,
      context: `${before} [${previous.word} ${current.word}] ${after}`.trim(),
      suggested: FUNCTION_WORDS.has(bare(current.word)),
    });
  }
  return found;
}

/** מוחק את המופעים השניים שנבחרו (לפי מיקום). */
export function removeRepeatedWords(text: string, chosen: RepeatedWord[]): { text: string; count: number } {
  let out = text;
  const sorted = [...chosen].sort((a, b) => b.start - a.start);
  for (const item of sorted) out = out.slice(0, item.start) + out.slice(item.end);
  return { text: out, count: sorted.length };
}
