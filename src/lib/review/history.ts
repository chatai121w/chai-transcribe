/**
 * "נבדקו" (09.12.2026, בקשת המשתמש): רשימה של מה שכבר נענה בהקלטה, מחולקת לפי השלבים שבוצעו —
 * "אם בפעם אחת ביצעתי מדקה 1 עד דקה 3 זה יהיה חלק אחד, מ-3 עד 5 שתיים" — עם כמה נענו וכמה לא,
 * כדי שאפשר יהיה לשמוע שוב ולשנות. פונקציות טהורות בלבד; נבדקות ב-history.test.ts.
 *
 * שלב = קטע הדקות שהיה בחור כשענו (נשמר בטלפון לכל תשובה). תשובה בלי קטע שמור (מכשיר אחר, התקנה מחדש,
 * או "כל ההקלטה") משויכת לפי הזמן: תשובות שנענו ברצף, בלי הפסקה של חצי שעה, הן שלב אחד.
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
export interface Stage {
  key: string; from: number; to: number; tagged: boolean; first: string; last: string; answers: HistoryAnswer[];
  unclear: number; notApplied: number; waiting: number;
}
export type StageTags = Record<string, [number, number]>;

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

function makeStage(key: string, answers: HistoryAnswer[], tag: [number, number] | null): Stage {
  const mins = answers.map(a => minuteOf(a.item.t0)).filter((m): m is number => m != null);
  const sorted = [...answers].sort((a, b) => (a.item.t0 ?? 0) - (b.item.t0 ?? 0) || a.at.localeCompare(b.at));
  const times = answers.map(a => a.at).sort();
  return {
    key, tagged: !!tag, from: tag ? tag[0] : (mins.length ? Math.min(...mins) : 0), to: tag ? tag[1] : (mins.length ? Math.max(...mins) + 1 : 0),
    first: times[0] ?? "", last: times[times.length - 1] ?? "", answers: sorted,
    unclear: answers.filter(a => a.kind === "unclear").length,
    notApplied: answers.filter(a => a.status === "conflict" || a.status === "error").length,
    waiting: answers.filter(a => a.status === "pending" || a.status === "local").length,
  };
}

/** מחלק את התשובות לשלבים. tags: מזהה המקום ← קטע הדקות שהיה בחור כשענו עליו. */
export function buildStages(answers: HistoryAnswer[], tags: StageTags = {}, gapMinutes = 30): Stage[] {
  const tagged = new Map<string, HistoryAnswer[]>(), loose: HistoryAnswer[] = [];
  for (const a of answers) {
    const t = tags[a.item.id];
    if (t) { const k = `${t[0]}-${t[1]}`; tagged.set(k, [...(tagged.get(k) ?? []), a]); } else loose.push(a);
  }
  const out: Stage[] = [];
  tagged.forEach((list, k) => out.push(makeStage(`t:${k}`, list, k.split("-").map(Number) as [number, number])));
  let run: HistoryAnswer[] = [];
  const close = () => { if (run.length) out.push(makeStage(`s:${run[0].firstAt}`, run, null)); run = []; };
  for (const a of [...loose].sort((x, y) => x.firstAt.localeCompare(y.firstAt))) {
    const prev = run[run.length - 1];
    if (prev && Date.parse(a.firstAt) - Date.parse(prev.firstAt) > gapMinutes * 60000) close();
    run.push(a);
  }
  close();
  return out.sort((a, b) => a.from - b.from || a.first.localeCompare(b.first));
}

export const answerText = (a: Pick<HistoryAnswer, "kind" | "text">): string =>
  a.kind === "unclear" ? "לא ברור" : (a.text || "(כלום — המילים לא נאמרו)");

export function statusText(a: Pick<HistoryAnswer, "status" | "note"> & { moved?: boolean }): string {
  if (a.moved) return "הוחל במחשב · המקום זז, ואפשר לשנות אותו רק במחשב";
  if (a.status === "applied") return "הוחל במחשב";
  if (a.status === "conflict" || a.status === "error") return "לא הוחל" + (a.note ? `: ${a.note}` : "");
  return "מחכה למחשב";
}

/** השורה שמסכמת שלב: כמה נענו, כמה "לא ברור", כמה עוד פתוחים באותן דקות. */
export function stageLine(s: Stage, openNow: number | null): string {
  const parts = [`נענו ${s.answers.length}`];
  if (s.unclear) parts.push(`מהם "לא ברור" ${s.unclear}`);
  if (s.waiting) parts.push(`מחכות למחשב ${s.waiting}`);
  if (s.notApplied) parts.push(`לא הוחלו ${s.notApplied}`);
  // שלב ישן (בלי קטע דקות שמור) משתרע על דקות שחופפות לשלבים אחרים, ולכן לא סופרים בו מקומות פתוחים (כדי לא לספור פעמיים)
  if (openNow != null) parts.push(openNow ? `עוד לא נענו בדקות האלה: ${openNow}` : "לא נשארו מקומות פתוחים בדקות האלה");
  return parts.join(" · ");
}

/** כותרת של שלב: "דקות 1–3". */
export const stageTitle = (s: Pick<Stage, "from" | "to">): string => `דקות ${s.from}–${s.to}`;
