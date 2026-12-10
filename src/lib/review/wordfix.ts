/**
 * מילים שהמשתמש קבע במקום המודגש גוברות על כל נוסח שנבחר (09.12.2026, בקשת המשתמש):
 * "מה שקובע זה המילים שסימנתי, והמילים האחרות של אותו מתמלל שלא שיניתי".
 *
 * המשתמש מתקן (או מאשר) מילים רק בטקסט שלמעלה. כשהוא בוחר נוסח — זה שלמעלה או נוסח של מתמלל אחר —
 * התוצאה היא הנוסח שנבחר, ובמקומות שהמשתמש קבע עומדות המילים שלו. ההתאמה בין שני הנוסחים נעשית לפי
 * המילים המשותפות לשניהם; מילה שנקבעה בתוך קטע שבו הנוסחים חלוקים מחליפה את המילה שעומדת מולה.
 */
import { core } from "./rules";

export interface Piece { text: string; fixed: boolean }

const EDGE = /^([^א-ת0-9]*)([\s\S]*?)([^א-ת0-9]*)$/;

/** המילה שנקבעה, עם הפיסוק שהיה צמוד למילה שהיא מחליפה (אם המשתמש לא כתב פיסוק משלו). */
function withPunct(fix: string, replaced: string | undefined): string {
  if (!fix || !replaced) return fix;
  const f = EDGE.exec(fix), r = EDGE.exec(replaced);
  if (!f || !r || !f[2]) return fix;
  return (f[1] || r[1]) + f[2] + (f[3] || r[3]);
}

/** זוגות של מילים זהות בשני הנוסחים, לפי הסדר (הרצף המשותף הארוך ביותר). */
function matches(a: string[], b: string[]): [number, number][] {
  const n = a.length, m = b.length;
  const t: number[][] = Array.from({ length: n + 1 }, () => new Array<number>(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) t[i][j] = a[i] && a[i] === b[j] ? t[i + 1][j + 1] + 1 : Math.max(t[i + 1][j], t[i][j + 1]);
  const out: [number, number][] = [];
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (a[i] && a[i] === b[j]) { out.push([i, j]); i++; j++; } else if (t[i + 1][j] >= t[i][j + 1]) i++; else j++;
  }
  return out;
}

/** מילה אחת בתוצאה: base = המילה של הנוסח שנבחר (או מילה שנכנסה כי הנוסח לא כתב שם כלום); fix = מה שהמשתמש קבע עליה ("" = לא נאמרה). */
interface Slot { base: string; fix?: string }

function slots(place: string[], fixes: Record<number, string>, target: string[]): Slot[] {
  const fixedAt = Object.keys(fixes).map(Number).filter(i => i >= 0 && i < place.length).sort((x, y) => x - y);
  if (!fixedAt.length) return target.map(base => ({ base }));
  const pairs = matches(place.map(core), target.map(core));
  const out: Slot[] = [];
  const gap = (a0: number, a1: number, b0: number, b1: number) => {
    const na = a1 - a0, nb = b1 - b0;
    const mine = fixedAt.filter(i => i >= a0 && i < a1);
    if (!nb) {                                                       // המתמלל לא כתב כאן כלום: המילים שנקבעו נכנסות
      for (const i of mine) if (fixes[i]) out.push({ base: "", fix: fixes[i] });     // אין מתחתיה מילה של הנוסח: ביטול התיקון מוריד אותה
      return;
    }
    const slot: Record<number, string[]> = {};
    for (const i of mine) { const pos = b0 + Math.min(nb - 1, Math.floor(((i - a0) * nb) / na)); (slot[pos] ??= []).push(fixes[i]); }
    for (let j = b0; j < b1; j++) {
      if (!slot[j]) { out.push({ base: target[j] }); continue; }
      const words = slot[j].filter(Boolean);
      out.push({ base: target[j], fix: words.length ? withPunct(words.join(" "), target[j]) : "" });
    }
  };
  let ai = 0, bj = 0;
  for (const [i, j] of pairs) {
    gap(ai, i, bj, j);
    if (fixes[i] === undefined) out.push({ base: target[j] });
    else out.push({ base: target[j], fix: fixes[i] ? withPunct(fixes[i], target[j]) : "" });
    ai = i + 1; bj = j + 1;
  }
  gap(ai, place.length, bj, target.length);
  return out;
}

/**
 * place: מילות המקום המודגש. fixes: מספר המילה במקום ← מה שהמשתמש קבע ("" = לא נאמרה; אותה מילה = אושרה כמו שהיא).
 * target: מילות הנוסח שנבחר. מחזיר את מילות התוצאה, עם סימון של המילים שהמשתמש קבע.
 */
export function mergeFixes(place: string[], fixes: Record<number, string>, target: string[]): Piece[] {
  return slots(place, fixes, target).filter(x => x.fix !== "").map(x => ({ text: x.fix ?? x.base, fixed: x.fix !== undefined }));
}

/**
 * 10.12.2026 — אותן מילים שנקבעו, מעוגנות על הנוסח שנבחר: המילים של הנוסח עצמו (לפני התיקון), ומספר המילה בו ← מה שנקבע.
 * כך המילים נשארות קבועות גם כשבוחרים אחר כך נוסח אחר, וגם מילה שסומנה "לא נאמרה" זוכרת איזו מילה היא מחקה.
 * (נמצא בבדיקה במכשיר המדומה: כשהתיקון נשמר בתוך הטקסט עצמו, המילה הקבועה נפלה על המילה הלא נכונה בנוסחים האחרים.)
 * תמיד מתקיים: mergeFixes(base, fixes, base) נותן אותו טקסט כמו mergeFixes(place, fixesבמקור, target).
 */
export function moveFixes(place: string[], fixes: Record<number, string>, target: string[]): { base: string[]; fixes: Record<number, string> } {
  const base: string[] = [], out: Record<number, string> = {};
  for (const x of slots(place, fixes, target)) { if (x.fix !== undefined) out[base.length] = x.fix; base.push(x.base); }
  return { base, fixes: out };
}

export const piecesText = (pieces: Piece[]): string => pieces.map(p => p.text).filter(Boolean).join(" ");

/** המקום בסרגל של שאלת "מקום בטקסט" ("r:התחלה-סוף", גם עם סיומת "~...") — או null לשאלת שמיעה. */
export function refSpan(placeKey: string): [number, number] | null {
  const m = /^r:(\d+)-(\d+)/.exec(String(placeKey || "").split("~")[0]);
  return m ? [Number(m[1]), Number(m[2])] : null;
}

/**
 * 10.12.2026 (המשתמש: "לקבל את התיקון ולהראות את התיקון מיידי בכותרת שבה הטקסט, ואת השאר להשאיר כשאלה"):
 * מילה שתוקנה מתוך ההקשר של שאלה אחת, ושייכת למקום המודגש של שאלה אחרת — מוצגת מתוקנת בשאלה ההיא.
 * מחזיר: מספר המילה במקום המודגש ← מה שנקבע. מילת הקשר במרחק d: לפני — המילה s−d; אחרי — המילה e+d−1 (כמו במחשב).
 */
export function contextFixesInPlace(placeKey: string, fixes: { placeKey: string; side: string; d: number; text: string }[]): Record<number, string> {
  const span = refSpan(placeKey);
  const out: Record<number, string> = {};
  if (!span) return out;
  for (const f of fixes) {
    const o = refSpan(f.placeKey);
    if (!o || f.placeKey === placeKey) continue;
    const pos = f.side === "before" ? o[0] - f.d : o[1] + f.d - 1;
    if (pos >= span[0] && pos < span[1]) out[pos - span[0]] = f.text;
  }
  return out;
}
