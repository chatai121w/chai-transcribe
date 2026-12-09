/**
 * "התמלול המלא" (09.12.2026, בקשת המשתמש): כל הטקסט של ההקלטה מההתחלה עד הסוף, עם סימון של כל מה שתוקן,
 * ותיקון של כל מילה מתוכו. המחשב שולח קטעים (scripts/lab/check_queue.py full_text); כאן הם נפרסים ליחידות,
 * ומעליהם מולבשים התיקונים שנעשו בטלפון ועוד לא חזרו מהמחשב. פונקציות טהורות; נבדקות ב-fulltext.test.ts.
 */

/** יחידה כפי שהמחשב שולח: מילה רגילה, או [הטקסט המוצג, המקור, סוג, מזהה התיקון, כמה מילים מקוריות]. */
export type RawUnit = string | [string, string, string, string, number];
export interface RawChunk { key: string; t0: number | null; u: RawUnit[] }

/**
 * סוג היחידה: "" רגילה · f תוקן ביד · c אושר ביד · u לא ברור · r הוחלף בכלל · h השתנה בהכרעה בשמיעה ·
 * o מקום שעוד לא הוכרע. מזהה "s:12": כל המקום יחידה אחת, והוא המקום שבתור — עונים עליו מכאן כתשובה רגילה.
 *   מזהה "w:12": מילה של מקום פתוח שכבר אינו בתור (תוקנה בו מילה) — מתקנים או מאשרים אותה כמילה ·
 * s כלל של "אחוזים גבוהים" מציע כאן מילה אחרת (ההצעה נוסעת במזהה) ·
 * p תוקן או נענה כאן, ומחכה למחשב.
 */
export type UnitKind = "" | "f" | "c" | "u" | "r" | "h" | "o" | "s" | "p";
export interface TextUnit {
  s: number; e: number; text: string; kind: UnitKind; id: string;
  /** מה שהיה כתוב לפני התיקון (להצגה). */
  was: string;
  /** המילים כפי שהן כתובות בסרגל המקורי — נשלחות למחשב כדי שיוודא שזה אותו מקום. */
  base: string;
}
export interface TextChunk { key: string; t0: number | null; units: TextUnit[] }
/** תיקון שנעשה בטלפון: המקום ← הטקסט החדש ומזהה הפעולה (לביטול). restore: הוחזר למקור.
    spot: תשובה על מקום שעוד לא הוכרע (מזהה המקום בענן, ומתי נענה) — opId הוא מזהה התשובה.
    confirm: המילה אושרה כמו שהיא ("נכון"). */
export type LocalFixes = Record<string, { text: string; opId: string; restore?: boolean; spot?: { itemId: string; at: number }; confirm?: boolean }>;

/** מילה שכלל של "אחוזים גבוהים" מציע להחליף: ההצעה עצמה נוסעת במזהה היחידה. */
export const isSuggestion = (u: Pick<TextUnit, "kind" | "id">) => u.kind === "s" && !!u.id;
/** מילה שאפשר לאשר כמו שהיא ("נכון"): מילה פתוחה, או מילה שכלל מציע להחליף. */
export const canConfirm = (u: Pick<TextUnit, "kind" | "id">) => isLooseWord(u) || isSuggestion(u);

/** מילה פתוחה שמתקנים או מאשרים כמילה (של מקום שכבר אינו בתור). */
export const isLooseWord = (u: Pick<TextUnit, "kind" | "id">) => u.kind === "o" && u.id.startsWith("w:");

/** הרצף של מילים פתוחות מאותו מקום שהמילה נמצאת בו, בחלקים של עד max מילים (פעולה אחת לכל חלק). */
export function looseRun(chunks: TextChunk[], unit: TextUnit, max = 6): TextUnit[][] {
  const all = chunks.flatMap(c => c.units);
  const at = all.findIndex(u => u.s === unit.s);
  if (at < 0 || !isLooseWord(all[at])) return [];
  let a = at, b = at;
  while (a > 0 && isLooseWord(all[a - 1]) && all[a - 1].id === unit.id && all[a - 1].e === all[a].s) a--;
  while (b + 1 < all.length && isLooseWord(all[b + 1]) && all[b + 1].id === unit.id && all[b].e === all[b + 1].s) b++;
  const run = all.slice(a, b + 1), parts: TextUnit[][] = [];
  for (let i = 0; i < run.length; i += max) parts.push(run.slice(i, i + max));
  return parts;
}

/** מפתח המקום כפי שהמחשב מכיר אותו: בלי הסיומת שמבדילה שורה חדשה בענן משורה ישנה שנענתה ("s:12~ab12"). */
export const baseKey = (placeKey: string) => String(placeKey || "").split("~", 1)[0];

export const fixKeyOf = (recording: string, s: number) => `${recording}|${s}`;

export function expand(chunks: RawChunk[], recording: string, local: LocalFixes = {}): TextChunk[] {
  return (chunks || []).map(c => {
    let at = Number(c.key) || 0;
    const units: TextUnit[] = [];
    for (const raw of c.u || []) {
      const plain = typeof raw === "string";
      const text = plain ? raw : raw[0], was = plain ? "" : raw[1], kind = (plain ? "" : raw[2]) as UnitKind;
      const span = plain ? 1 : Math.max(1, raw[4] || 1);
      // "המקור" של יחידה שהשתנתה בשמיעה הוא מה שהמנוע כתב; בסרגל כתובה כבר ההכרעה עצמה
      const unit: TextUnit = { s: at, e: at + span, text, kind, id: plain ? "" : raw[3], was: kind === "c" ? "" : was, base: plain || kind === "h" ? text : was };
      const mine = local[fixKeyOf(recording, at)];
      if (mine) units.push({ ...unit, text: mine.restore ? unit.base : mine.text, kind: mine.restore ? "" : "p", was: mine.restore ? "" : (unit.kind === "f" ? unit.was : unit.text) });
      else units.push(unit);
      at += span;
    }
    return { key: c.key, t0: c.t0 ?? null, units };
  });
}

/** האם היחידה מסומנת כתיקון (להצגה "רק תיקונים"). */
export const isFix = (u: TextUnit) => u.kind === "f" || u.kind === "h" || u.kind === "p" || u.kind === "r";

export function counts(chunks: TextChunk[]): { fixed: number; open: number; words: number; hints: number } {
  let fixed = 0, open = 0, words = 0;
  let hints = 0;
  for (const c of chunks) for (const u of c.units) { words += u.e - u.s; if (isFix(u)) fixed++; if (u.kind === "o") open++; if (u.kind === "s") hints++; }
  return { fixed, open, words, hints };
}

/** תיקונים מקומיים שהמחשב כבר החיל (היחידה שבמקום מציגה אותו טקסט, או שהוחזרה למקור) — אפשר להוריד אותם. */
export function settled(chunks: RawChunk[], recording: string, local: LocalFixes): string[] {
  const bare = expand(chunks, recording);
  const byStart = new Map<number, TextUnit>();
  bare.forEach(c => c.units.forEach(u => byStart.set(u.s, u)));
  return Object.keys(local).filter(k => {
    if (!k.startsWith(recording + "|")) return false;
    const u = byStart.get(Number(k.slice(recording.length + 1)));
    if (!u) return true;                                              // המקום כבר לא קיים בטקסט (הסרגל זז)
    const fix = local[k];
    if (fix.spot || fix.confirm) return u.kind !== "o" && u.kind !== "s";     // המחשב הכריע את המקום או אישר את המילה: כבר לא "פתוח" ולא "מוצע"
    return fix.restore ? u.kind === "" || u.kind === "h" : u.kind === "f" && u.text === fix.text;
  });
}

/**
 * תשובות מקומיות על מקומות פתוחים שלא נקלטו: אחרי stale מילישניות המקום עדיין פתוח בענן, והתשובה כבר לא מחכה
 * בטלפון — כנראה נדחתה במחשב. מורידים את הסימון כדי שהטקסט לא יציג תשובה שלא קיימת.
 */
export function staleSpots(local: LocalFixes, openIds: Set<string>, pendingIds: Set<string>, now: number, stale = 30 * 60 * 1000): string[] {
  return Object.keys(local).filter(k => {
    const sp = local[k].spot;
    return !!sp && now - sp.at > stale && openIds.has(sp.itemId) && !pendingIds.has(sp.itemId);
  });
}
