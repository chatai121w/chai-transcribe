/**
 * "נבדקו" (09.12.2026): מה שכבר נענה בהקלטה, לפי הדקות של ההקלטה — אילו דקות נסגרו ואילו נשארו —
 * כדי שאפשר יהיה לחזור לדקה, לשמוע שוב ולשנות. (גרסה ראשונה חילקה לפי "שלבים"; המשתמש ביקש לפי זמנים.)
 * פונקציות טהורות בלבד; נבדקות ב-history.test.ts.
 */
import type { ReviewItem } from "./types";
import { OPS_KEY } from "./rules";
import { recordingKey } from "./queue";

/** שורה מטבלת התשובות בענן (או תשובה מהסבב הנוכחי שעוד לא חזרה מהענן), עם המקום שלה. */
export interface AnswerRow {
  id: string; item_id: string; kind: string; chosen_text: string | null; typed_text: string | null; certain: boolean;
  undo_of: string | null; answered_at: string; status?: string | null; conflict_note?: string | null; item: ReviewItem | null;
  /** מילות המקום כפי שהיו כשענו (נשמר עם התשובה), ותוצאת ההחלה במחשב. */
  old_key?: string | null; apply_result?: { skipped?: boolean } | null;
}
export interface HistoryAnswer {
  id: string; item: ReviewItem; kind: "pick" | "typed" | "unclear"; text: string; certain: boolean; at: string;
  /** local / pending — מחכה למחשב; applied — הוחל; conflict / error — לא הוחל. */
  status: string; note: string;
  /** מתי המקום נענה בפעם הראשונה — לפי זה משייכים לשלב, כדי שתשובה ששונתה אחר כך תישאר בשלב שלה. */
  firstAt: string;
  /** השורה בענן קיבלה בינתיים מקום אחר (הסרגל זז): התשובה אמיתית, אבל אי אפשר לשנות אותה מהטלפון. */
  moved: boolean;
  /** מילות המקום כפי שהיו כשענו (להצגה כשהמקום זז). */
  was: string;
}
/** דקה אחת של ההקלטה: מה נענה בה, וכמה מקומות עוד פתוחים בה. */
export interface MinuteCell { minute: number; answers: HistoryAnswer[]; open: number; state: "done" | "partial" | "open" | "empty" }

/** התשובות שבתוקף בהקלטה: בלי פעולות מיוחדות, בלי ביטולים ובלי מה שבוטל; לכל מקום רק התשובה האחרונה. */
export function liveAnswers(rows: AnswerRow[], recording: string): HistoryAnswer[] {
  const seen = new Set<string>(), uniq: AnswerRow[] = [];
  for (const r of rows) if (!seen.has(r.id)) { seen.add(r.id); uniq.push(r); }
  // ביטול מוריד תשובה מהרשימה רק אם המחשב ביצע אותו או שהוא עוד מחכה. ביטול שנדחה או דולג — התשובה עדיין בתוקף
  const failed = (r: AnswerRow) => r.status === "conflict" || r.status === "error" || !!r.apply_result?.skipped;
  const undone = new Set(uniq.filter(r => r.kind === "undo" && r.undo_of && !failed(r)).map(r => r.undo_of as string));
  const byItem = new Map<string, HistoryAnswer>(), firstAt = new Map<string, string>();
  for (const r of uniq) {
    if (r.kind !== "pick" && r.kind !== "typed" && r.kind !== "unclear") continue;
    const f = firstAt.get(r.item_id);
    if (!f || r.answered_at < f) firstAt.set(r.item_id, r.answered_at);
  }
  uniq.filter(r => (r.kind === "pick" || r.kind === "typed" || r.kind === "unclear") && r.item && r.item.place_key !== OPS_KEY
      && recordingKey(r.item) === recording && !undone.has(r.id))
    .sort((a, b) => a.answered_at.localeCompare(b.answered_at))
    .forEach(r => byItem.set(r.item_id, {
      id: r.id, item: r.item as ReviewItem, kind: r.kind as HistoryAnswer["kind"], text: (r.kind === "typed" ? r.typed_text : r.chosen_text) ?? "",
      certain: !!r.certain, at: r.answered_at, status: r.status || "pending", note: r.conflict_note || "", firstAt: firstAt.get(r.item_id) ?? r.answered_at,
      moved: !!r.old_key && !!(r.item as ReviewItem).old_key && r.old_key !== (r.item as ReviewItem).old_key, was: r.old_key || "",
    }));
  return [...byItem.values()].sort((a, b) => a.at.localeCompare(b.at));
}

const minuteOf = (t: number | null) => (t == null || !Number.isFinite(t) ? null : Math.floor(t / 60));

/**
 * כל הדקות של ההקלטה, מ-0 עד האחרונה שיש בה מקום (09.12.2026, בקשת המשתמש: "לפי זמנים, שתראה לי איזה זמנים
 * נסגרו ואיזה נשארו"). דקה "בוצעה" כשיש בה תשובות ולא נשאר בה מקום פתוח. תשובה שהמקום שלה זז אינה משויכת לדקה.
 * openTimes: הזמן (בשניות) של כל מקום שעוד פתוח.
 */
export function buildMinutes(answers: HistoryAnswer[], openTimes: (number | null)[]): MinuteCell[] {
  const byMin = new Map<number, HistoryAnswer[]>(), open = new Map<number, number>();
  for (const a of answers) {
    const m = a.moved ? null : minuteOf(a.item.t0);
    if (m != null) byMin.set(m, [...(byMin.get(m) ?? []), a]);
  }
  for (const t of openTimes) { const m = minuteOf(t); if (m != null) open.set(m, (open.get(m) ?? 0) + 1); }
  const all = [...byMin.keys(), ...open.keys()];
  if (!all.length) return [];
  const out: MinuteCell[] = [];
  for (let m = 0; m <= Math.max(...all); m++) {
    const list = (byMin.get(m) ?? []).sort((x, y) => (x.item.t0 ?? 0) - (y.item.t0 ?? 0)), left = open.get(m) ?? 0;
    out.push({ minute: m, answers: list, open: left, state: list.length ? (left ? "partial" : "done") : (left ? "open" : "empty") });
  }
  return out;
}

export const answerText = (a: Pick<HistoryAnswer, "kind" | "text">): string =>
  a.kind === "unclear" ? "לא ברור" : (a.text || "(כלום — המילים לא נאמרו)");

export function statusText(a: Pick<HistoryAnswer, "status" | "note"> & { moved?: boolean }): string {
  if (a.moved) return "הוחל במחשב · המקום זז, ואפשר לשנות אותו רק במחשב";
  if (a.status === "applied") return "הוחל במחשב";
  if (a.status === "conflict" || a.status === "error") return "לא הוחל" + (a.note ? `: ${a.note}` : "");
  return "מחכה למחשב";
}
