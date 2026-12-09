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
 * o מקום שעוד לא הוכרע (לא מתקנים מכאן) · p תוקן כאן ומחכה למחשב.
 */
export type UnitKind = "" | "f" | "c" | "u" | "r" | "h" | "o" | "p";
export interface TextUnit {
  s: number; e: number; text: string; kind: UnitKind; id: string;
  /** מה שהיה כתוב לפני התיקון (להצגה). */
  was: string;
  /** המילים כפי שהן כתובות בסרגל המקורי — נשלחות למחשב כדי שיוודא שזה אותו מקום. */
  base: string;
}
export interface TextChunk { key: string; t0: number | null; units: TextUnit[] }
/** תיקון שנעשה בטלפון: המקום ← הטקסט החדש ומזהה הפעולה (לביטול). restore: הוחזר למקור. */
export type LocalFixes = Record<string, { text: string; opId: string; restore?: boolean }>;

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

export function counts(chunks: TextChunk[]): { fixed: number; open: number; words: number } {
  let fixed = 0, open = 0, words = 0;
  for (const c of chunks) for (const u of c.units) { words += u.e - u.s; if (isFix(u)) fixed++; if (u.kind === "o") open++; }
  return { fixed, open, words };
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
    return fix.restore ? u.kind === "" || u.kind === "h" : u.kind === "f" && u.text === fix.text;
  });
}
