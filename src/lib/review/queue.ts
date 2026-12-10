/**
 * התור בטלפון (08.12.2026): שאלה אחת בכל פעם, מהחשודה ביותר — אותה התנהגות כמו בבדיקה המקומית
 * (scripts/lab/static/lab-quiz.js): "דלג" שולח לסוף התור, "בטל" מחזיר את התשובה האחרונה,
 * ורענון מהענן לא מקפיץ את השאלה הנוכחית ולא מחזיר שאלות שכבר נענו.
 * פונקציות טהורות בלבד (בלי דפדפן) — נבדקות ב-queue.test.ts.
 */
import type { Severity } from "./types";
import type { ReviewItem, Tier } from "./types";

export interface QueueState {
  byId: Record<string, ReviewItem>;
  order: string[];
  current: string | null;
  answered: string[];
  skipped: string[];
  done: number;
  /** התשובות לפי הסדר, לביטול: מזהה המקום ומזהה התשובה. */
  history: { itemId: string; answerId: string }[];
}

export const emptyQueue = (): QueueState => ({
  byId: {}, order: [], current: null, answered: [], skipped: [], done: 0, history: [],
});

const byPriority = (a: ReviewItem, b: ReviewItem) => a.priority - b.priority || a.place_key.localeCompare(b.place_key);

/** רק מקומות פתוחים, של ההקלטה שנבחרה, ברמת החשד שנבחרה. */
/** קטע של ההקלטה, בדקות: [מדקה, עד דקה). null = כל ההקלטה. */
export type MinuteRange = [number, number] | null;

/** האם המקום מתחיל בתוך הקטע. מקום בלי זמן שייך רק ל"כל ההקלטה". */
export function inMinuteRange(it: Pick<ReviewItem, "t0">, range: MinuteRange): boolean {
  if (!range) return true;
  return it.t0 != null && it.t0 >= range[0] * 60 && it.t0 < range[1] * 60;
}

/** קטע של דקות שכבר נבדק: [from, to) — הסוף לא כלול, כמו בבחירת הדקות. light: מקומות קלים שנשארו בו פתוחים. */
export interface CheckedRange { from: number; to: number; done: number; light: number }

/**
 * אילו דקות של ההקלטה כבר נבדקו (09.12.2026) — המשתמש: "שיהיה כתוב, כשאכנס לשיעור, שמדקה X עד Y כבר סומן".
 * דקה נחשבת בדוקה כשלא נשאר בה מקום משמעותי פתוח. דקה בלי מקומות בכלל מחברת בין דקות בדוקות, אבל קטע
 * מוצג רק אם יש בו לפחות מקום אחד שנענה, והוא מתחיל ומסתיים בדקה שבאמת נעשתה בה עבודה.
 * open: המקומות שעוד פתוחים בהקלטה; done: מקומות שכבר נענו (בענן, במחשב, או בטלפון ועוד לא נשלחו).
 */
export function checkedRanges(open: Pick<ReviewItem, "t0" | "readings">[], done: { t0: number | null }[]): CheckedRange[] {
  const minute = (t: number | null) => (t == null || !Number.isFinite(t) ? null : Math.floor(t / 60));
  const sig = new Map<number, number>(), light = new Map<number, number>(), ok = new Map<number, number>();
  const add = (m: Map<number, number>, k: number | null) => { if (k != null) m.set(k, (m.get(k) || 0) + 1); };
  open.forEach(it => add(isSignificant(it) ? sig : light, minute(it.t0)));
  done.forEach(d => add(ok, minute(d.t0)));
  if (!ok.size) return [];
  const last = Math.max(...ok.keys(), ...sig.keys(), ...light.keys());
  const out: CheckedRange[] = [];
  let run: number[] = [];
  const close = () => {
    const worked = run.filter(m => ok.has(m));
    if (worked.length) {
      const from = worked[0], to = worked[worked.length - 1] + 1;
      let l = 0, d = 0;
      for (let m = from; m < to; m++) { l += light.get(m) || 0; d += ok.get(m) || 0; }
      out.push({ from, to, done: d, light: l });
    }
    run = [];
  };
  for (let m = 0; m <= last; m++) { if (sig.has(m)) close(); else run.push(m); }
  close();
  return out;
}

/** השורה שמוצגת בכניסה להקלטה. ריק כשעוד לא נבדק כלום. */
export function checkedLine(ranges: CheckedRange[]): string {
  if (!ranges.length) return "";
  const one = (r: CheckedRange) => `${r.from}–${r.to}` + (r.light ? ` (${r.light === 1 ? "נשאר מקום קל אחד" : `נשארו ${r.light} מקומות קלים`})` : "");
  return `כבר נבדקו: דקות ${ranges.map(one).join(" · ")}`;
}

/** דרגת המשמעות של ההבדל במקום, אם המחשב חישב אותה. */
export function severityOf(it: Pick<ReviewItem, "readings">): Severity | null {
  return it.readings.find(r => r.sev)?.sev ?? null;
}

/** משמעותי = בינוני ומעלה. מקום בלי דרגה (הועלה לפני 09.12.2026) לא מוסתר. */
export function isSignificant(it: Pick<ReviewItem, "readings">): boolean {
  const s = severityOf(it);
  return !s || s.rank >= 2;
}

/** איזו קבוצה מיוחדת לבדוק: הכול, רק המקומות שבהם הטקסט שלנו לבד, או רק המדגם האקראי. */
export type Group = "" | "alone" | "sample";
export const flagsOf = (it: Pick<ReviewItem, "readings">) => it.readings.find(r => r.flags)?.flags ?? {};
export const inGroup = (it: Pick<ReviewItem, "readings">, group: Group): boolean => !group || !!flagsOf(it)[group];

/** `range` (09.12.2026): עבודה בשלבים — רק המקומות שמתחילים בין הדקות האלה. `significantOnly`: בלי קלים ולא-מהותיים.
 *  המדגם האקראי (10.12.2026, החלטת המשתמש: "שיהיה אקראי כולל הכול"): הסינון "רק משמעותיים" לא חל עליו,
 *  אחרת המקומות הקלים שבמדגם מוסתרים והמדגם כבר אינו אקראי. */
export function selectItems(items: ReviewItem[], recording: string | null, tier: Tier | "" = "", range: MinuteRange = null,
  significantOnly = false, group: Group = ""): ReviewItem[] {
  return items
    .filter(it => it.status === "open")
    .filter(it => !recording || recordingKey(it) === recording)
    .filter(it => !tier || it.tier === tier)
    .filter(it => inMinuteRange(it, range))
    .filter(it => !significantOnly || group === "sample" || isSignificant(it))
    .filter(it => inGroup(it, group))
    .sort(byPriority);
}

export const recordingKey = (it: Pick<ReviewItem, "set_id" | "item_id">) => `${it.set_id}/${it.item_id}`;

/**
 * מכניס רשימה חדשה מהענן (או מהזיכרון בטלפון) לתור הקיים:
 * מה שכבר נענה כאן — לא חוזר; השאלה הנוכחית נשארת אם היא עדיין ברשימה; מה שדילגו עליו — בסוף.
 * `locallyAnswered` — מקומות שיש עליהם תשובה שעוד לא נשלחה (או נשלחה ועוד לא חזרה ברשימה).
 */
export function mergeItems(state: QueueState, items: ReviewItem[], locallyAnswered: Iterable<string> = []): QueueState {
  const answered = new Set([...state.answered, ...locallyAnswered]);
  const skipped = new Set(state.skipped);
  const byId: Record<string, ReviewItem> = {};
  items.forEach(it => { byId[it.id] = it; });
  const ids = [...items].sort(byPriority).map(it => it.id);
  let current = state.current;
  if (current && !byId[current]) current = null;
  const fresh = ids.filter(id => !answered.has(id) && !skipped.has(id) && id !== current);
  const late = state.order.filter(id => skipped.has(id) && byId[id] && id !== current && !answered.has(id));
  const lateSet = new Set(late);
  const skippedNew = ids.filter(id => skipped.has(id) && !lateSet.has(id) && id !== current && !answered.has(id));
  if (current && byId[current]) byId[current] = { ...state.byId[current], ...byId[current] };
  return { ...state, byId, order: [...fresh, ...late, ...skippedNew], current, answered: [...answered] };
}

/** השאלה הבאה: הראשונה בתור שעוד לא נענתה. */
export function next(state: QueueState): QueueState {
  const order = [...state.order];
  const answered = new Set(state.answered);
  let current: string | null = null;
  while (order.length && !current) {
    const id = order.shift()!;
    if (state.byId[id] && !answered.has(id)) current = id;
  }
  return { ...state, order, current };
}

/** תשובה על השאלה הנוכחית → לשאלה הבאה. */
/**
 * תשובה על מקום מתוך הטקסט המלא (09.12.2026): המקום יורד מהתור. אינה נכנסת לרשימת "בטל" של השאלות —
 * מבטלים אותה מאותו מקום בטקסט המלא. אם זו השאלה המוצגת, התור ממשיך לבאה.
 */
export function answerItem(state: QueueState, itemId: string): QueueState {
  if (state.answered.includes(itemId)) return state;
  const s = { ...state, answered: [...state.answered, itemId], skipped: state.skipped.filter(x => x !== itemId),
    order: state.order.filter(x => x !== itemId), done: state.done + 1 };
  return state.current === itemId ? next({ ...s, current: null }) : s;
}

/** ביטול של תשובה כזאת: המקום חוזר להיות פתוח (mergeItems יחזיר אותו לתור). */
export function reopenItem(state: QueueState, itemId: string): QueueState {
  if (!state.answered.includes(itemId)) return state;
  return { ...state, answered: state.answered.filter(x => x !== itemId), done: Math.max(0, state.done - 1) };
}

export function answerCurrent(state: QueueState, answerId: string): QueueState {
  if (!state.current) return state;
  const id = state.current;
  return next({
    ...state,
    answered: [...state.answered, id],
    skipped: state.skipped.filter(x => x !== id),
    done: state.done + 1,
    history: [...state.history, { itemId: id, answerId }],
    current: null,
  });
}

/** מעבר הלאה בלי תשובה ובלי חזרה לסוף התור (מצב עריכה: "השאר כמו שהוא"). לא נרשם ברשימת הביטולים. */
export function passCurrent(state: QueueState): QueueState {
  if (!state.current) return state;
  const id = state.current;
  return next({ ...state, answered: [...state.answered, id], done: state.done + 1, current: null });
}

/** דלג: השאלה עוברת לסוף התור. */
export function skipCurrent(state: QueueState): QueueState {
  if (!state.current) return state;
  const id = state.current;
  return next({
    ...state,
    order: [...state.order, id],
    skipped: state.skipped.includes(id) ? state.skipped : [...state.skipped, id],
    current: null,
  });
}

/**
 * "הקודם" (10.12.2026, בקשת המשתמש: "חץ ימינה — הקודם", לשמוע שוב או לשנות את התשובה): חזרה לשאלה שכבר עברת עליה.
 * השאלה הנוכחית חוזרת לראש התור. אם ענית על השאלה ההיא — היא נפתחת שוב (ובלי התשובה ברשימת הביטולים), ומוחזר
 * גם `resume`: המצב שאליו "הבא" מחזיר בלי לשנות כלום (התשובה הקודמת נשארת), ומזהה התשובה הקודמת, כדי שתשובה חדשה
 * תחליף אותה. אם דילגת עליה — היא פשוט הנוכחית, ו"הבא" ידלג עליה שוב.
 */
export function backTo(state: QueueState, itemId: string): { state: QueueState; resume: QueueState | null; answerId: string | null } {
  if (!state.byId[itemId] || state.current === itemId) return { state, resume: null, answerId: null };
  const last = [...state.history].reverse().find(h => h.itemId === itemId) ?? null;
  const wasAnswered = state.answered.includes(itemId);
  const order = [...(state.current ? [state.current] : []), ...state.order.filter(x => x !== itemId)];
  const back: QueueState = {
    ...state, current: itemId, order,
    answered: state.answered.filter(x => x !== itemId),
    skipped: state.skipped.filter(x => x !== itemId),
    history: state.history.filter(h => h.itemId !== itemId),
    done: wasAnswered ? Math.max(0, state.done - 1) : state.done,
  };
  if (!wasAnswered || !last) return { state: back, resume: null, answerId: null };
  const resume = next({ ...back, current: null, answered: [...back.answered, itemId], done: back.done + 1,
    history: [...back.history, { itemId, answerId: last.answerId }] });
  return { state: back, resume, answerId: last.answerId };
}

/** ביטול התשובה האחרונה: השאלה חוזרת להיות הנוכחית, והנוכחית חוזרת לראש התור. */
export function undoLast(state: QueueState): { state: QueueState; undone: { itemId: string; answerId: string } | null } {
  const last = state.history[state.history.length - 1];
  if (!last) return { state, undone: null };
  const order = state.current && state.current !== last.itemId ? [state.current, ...state.order] : [...state.order];
  return {
    undone: last,
    state: {
      ...state,
      history: state.history.slice(0, -1),
      answered: state.answered.filter(x => x !== last.itemId),
      done: Math.max(0, state.done - 1),
      order: order.filter(x => x !== last.itemId),
      current: last.itemId,
    },
  };
}

/** "12 מתוך 87": המיקום של השאלה הנוכחית, ומספר השאלות בסבב הזה. */
export function progress(state: QueueState): { pos: number; total: number; done: number } {
  const total = state.done + state.order.filter(id => state.byId[id]).length + (state.current ? 1 : 0);
  return { pos: state.current ? state.done + 1 : state.done, total, done: state.done };
}

export const currentItem = (state: QueueState): ReviewItem | null =>
  (state.current ? state.byId[state.current] ?? null : null);

/** הקלטות ברשימה, עם ספירה לפי רמת חשד. */
export function recordings(items: ReviewItem[]): { key: string; title: string; setTitle: string; counts: Record<Tier, number>; total: number }[] {
  const out = new Map<string, { key: string; title: string; setTitle: string; counts: Record<Tier, number>; total: number; first: number }>();
  for (const it of items) {
    if (it.status !== "open") continue;
    const key = recordingKey(it);
    const row = out.get(key) ?? { key, title: it.item_title || it.item_id, setTitle: it.set_title || it.set_id, counts: { a: 0, b: 0, c: 0 }, total: 0, first: it.priority };
    row.counts[it.tier] += 1;
    row.total += 1;
    out.set(key, row);
  }
  return [...out.values()].sort((a, b) => a.title.localeCompare(b.title, "he")).map(({ first: _f, ...r }) => r);
}

/** הנוסחים לכפתורים: כמו בבדיקה המקומית — שישה ראשונים מיד, והשאר ב"עוד". */
export const SHOW_FIRST = 6;
export function visibleReadings<T>(readings: T[], expanded: boolean): { shown: T[]; hidden: number } {
  if (expanded || readings.length <= SHOW_FIRST + 1) return { shown: readings, hidden: 0 };
  return { shown: readings.slice(0, SHOW_FIRST), hidden: readings.length - SHOW_FIRST };
}

/** השורה הקטנה מתחת לכל נוסח: "כתבו כך: 5 · גוגל, מילאי". */
export function readingLine(r: { count: number; families: string[]; is_ref: boolean }): string {
  if (!r.count) return r.is_ref ? "כך בטקסט הנכון עכשיו · אף נוסח לא כתב כך" : "";
  return `כתבו כך: ${r.count}${r.families.length ? " · " + r.families.join(", ") : ""}`;
}
