/**
 * כללי החלפה לכל ההקלטה — "כמו בוורד: כל X יוחלף ב-Y" (09.12.2026).
 *
 * אותה התנהגות בדיוק כמו בצד של המחשב (scripts/lab/replace_rules.py):
 *   - התאמה של מילה שלמה, בלי הפיסוק שסביבה;
 *   - עם אותיות שימוש: "הגדרה" ← "הקדירה"; צורה שנכתבה במפורש קודמת לפירוק;
 *   - הפיסוק שצמוד למילה נשמר.
 * הכלל חל רק על ההקלטה שבה נוצר.
 */
import type { Reading, ReviewItem } from "./types";

export interface Rule {
  id: string;
  from: string[];
  to: string;
  prefixes: boolean;
  /** נוצר בטלפון ועוד לא אושר מהמחשב. */
  pending?: boolean;
}

/** השורה המיוחדת של כל הקלטה בענן, שאליה נשלחים תיקוני מילה וכללי החלפה. */
export const OPS_KEY = "@ops";
/** names = ["@op", "<המטען כטקסט>"] */
export const OPS_MARK = "@op";

const PREFIX_LETTERS = "ובכלמשה";
const MAX_PREFIX = 3;
const MIN_STEM = 3;
const EDGE = /^([^א-ת0-9]*)([\s\S]*?)([^א-ת0-9]*)$/;
const INNER = /["'׳״ְ-ׇ]/g;

/** המילה כפי שמשווים אותה: בלי פיסוק בקצוות, בלי ניקוד וגרשיים. */
export function core(word: string): string {
  const m = EDGE.exec(word || "");
  return (m ? m[2] : "").replace(INNER, "");
}

function* splitPrefix(word: string): Generator<[string, string]> {
  for (let n = 1; n <= Math.min(MAX_PREFIX, word.length - MIN_STEM); n++) {
    if ([...word.slice(0, n)].every(ch => PREFIX_LETTERS.includes(ch))) yield [word.slice(0, n), word.slice(n)];
    else break;
  }
}

/** מנקה כלל שהוקלד. צורה אחת שחולקת אות שימוש עם היעד ("הגדרה" ← "הקדירה") נשמרת בלי האות ("גדרה" ← "קדירה"). */
export function normalizePair(sources: string[], target: string): { from: string[]; to: string } {
  let to = core(target);
  const out: string[] = [];
  for (const raw of sources) {
    let s = core(raw);
    if (!s) continue;
    let t = to;
    while (sources.length === 1 && s.length > MIN_STEM && t.length > MIN_STEM && s[0] === t[0] && PREFIX_LETTERS.includes(s[0])) {
      s = s.slice(1);
      t = t.slice(1);
    }
    if (sources.length === 1) to = t;
    if (s && s !== to && !out.includes(s)) out.push(s);
  }
  return { from: out, to };
}

/** מחיל את הכללים על מילה אחת (עם הפיסוק שלה). */
export function applyWord(word: string, rules: Rule[]): string {
  const m = EDGE.exec(word || "");
  if (!m) return word;
  const [, lead, body, tail] = m;
  const plain = body.replace(INNER, "");
  if (!plain) return word;
  for (const rule of rules) if (rule.from.includes(plain)) return lead + rule.to + tail;
  for (const rule of rules) {
    if (!rule.prefixes) continue;
    for (const [prefix, stem] of splitPrefix(plain)) if (rule.from.includes(stem)) return lead + prefix + rule.to + tail;
  }
  return word;
}

/** מחיל את הכללים על טקסט שלם: רווחים נשמרים. */
export function applyText(text: string, rules: Rule[]): { text: string; count: number } {
  if (!rules.length || !text) return { text, count: 0 };
  let count = 0;
  const out = text.replace(/\S+/g, w => {
    const n = applyWord(w, rules);
    if (n !== w) count++;
    return n;
  });
  return { text: out, count };
}

const keyOf = (text: string) => text.split(/\s+/).map(core).filter(Boolean).join(" ");

/**
 * מחיל את הכללים על מקום אחד: כל נוסח עובר דרך הכללים, ונוסחים שנעשו זהים מתאחדים.
 * מחזיר null כשנשאר נוסח אחד בלבד — הכלל פתר את המקום, והוא לא נשאל.
 * המילים המקוריות של ההקשר נשמרות ב-orig, כי תיקון מילה נשלח למחשב לפי המילה כפי שהיא כתובה אצלו.
 */
export function applyToItem(item: ReviewItem, rules: Rule[]): ReviewItem | null {
  if (!rules.length) return item;
  const merged = new Map<string, Reading>();
  for (const r of item.readings) {
    const text = applyText(r.text || "", rules).text;
    const key = keyOf(text);
    const g = merged.get(key);
    if (!g) { merged.set(key, { ...r, text, names: [...r.names], families: [...r.families] }); continue; }
    for (const n of r.names) if (!g.names.includes(n)) g.names.push(n);
    g.families = [...new Set([...g.families, ...r.families])].sort();
    g.count = g.names.length || g.count + r.count;
    g.is_ref = g.is_ref || r.is_ref;
    g.is_main = g.is_main || r.is_main;
  }
  if (merged.size <= 1) return null;
  return {
    ...item, readings: [...merged.values()], place: applyText(item.place || "", rules).text,
    context_before: item.context_before.map(w => applyWord(w, rules)), context_after: item.context_after.map(w => applyWord(w, rules)),
    orig: item.orig ?? { before: item.context_before, after: item.context_after, place: item.place },
  };
}

/** כל התור אחרי הכללים של כל הקלטה. rulesOf מקבל "מבחן/הקלטה". */
export function applyToItems(items: ReviewItem[], rulesOf: (recording: string) => Rule[]): ReviewItem[] {
  const out: ReviewItem[] = [];
  for (const it of items) {
    const rules = rulesOf(`${it.set_id}/${it.item_id}`);
    const next = rules.length ? applyToItem(it, rules) : it;
    if (next) out.push(next);
  }
  return out;
}

/** כמה מקומות בתור ייפתרו אם הכלל יתווסף (להצגה לפני האישור). */
export function resolvedBy(items: ReviewItem[], rule: Rule): number {
  return items.reduce((n, it) => n + (applyToItem(it, [rule]) === null ? 1 : 0), 0);
}

/** כמה פעמים אחת הצורות מופיעה במילים שהטלפון רואה (הקשר, מקום ונוסחים של התור). */
export function seenCount(items: ReviewItem[], rule: Rule): number {
  let n = 0;
  for (const it of items) {
    const words = [...it.context_before, ...(it.place || "").split(/\s+/), ...it.context_after];
    n += words.filter(w => w && applyWord(w, [rule]) !== w).length;
  }
  return n;
}

/** הכללים מהשורה המיוחדת שבענן: כל כלל נוסע כ"נוסח" (text = הנכון, names = השגויות, key = מזהה, is_main = אותיות שימוש). */
export function rulesFromReadings(readings: Reading[]): Rule[] {
  return (readings || []).filter(r => r.key && r.text).map(r => ({ id: r.key, from: [...r.names], to: r.text, prefixes: r.is_main !== false }));
}

/**
 * הכללים שבתוקף בטלפון: מה שהמחשב אישר, ועוד מה שנוצר כאן ועוד לא אושר, בלי מה שנמחק כאן.
 * כלל מקומי נחשב מאושר כשבענן יש כלל עם אותו יעד שמכיל את כל הצורות שלו (המחשב מאחד כללים עם אותו יעד).
 */
export function activeRules(cloud: Rule[], local: Rule[], removed: string[]): Rule[] {
  const kept = cloud.filter(r => !removed.includes(r.id));
  const waiting = local.filter(l => !removed.includes(l.id) && !cloud.some(c => c.id === l.id || (c.to === l.to && l.from.every(f => c.from.includes(f)))));
  return [...kept, ...waiting.map(r => ({ ...r, pending: true }))];
}

/** המטען של פעולה מיוחדת, כפי שהוא נשלח בשדה names. */
export const opNames = (payload: Record<string, unknown>): string[] => [OPS_MARK, JSON.stringify(payload)];
