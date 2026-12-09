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
  /** תנאי (09.12.2026): הכלל חל רק כשהמילה הקודמת היא אחת מאלה, עם או בלי אותיות שימוש ("יד" ← גם "היד", "שהיד"). */
  after?: string[];
  /** כלל קבוע (09.12.2026): חל בכל השיעורים, ולא רק בשיעור שבו נוצר. */
  scope?: "global";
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

/** המילה בלי פיסוק בקצוות, אבל עם הגרשיים שבתוכה — כך נשמרת הצורה הנכונה (למשל רש"י). */
export function edges(word: string): string {
  const m = EDGE.exec(word || "");
  return m ? m[2] : "";
}

/**
 * האם המילה כבר כתובה בצורה הנכונה של אחד הכללים (לבדה, או עם עד שלוש אותיות שימוש לפניה).
 * מילה כזאת לא נוגעים בה: כך "שנה ← משנה" לא הופך "משנה" ל"ממשנה", והחלה שנייה לא משנה כלום.
 */
export function isTarget(plain: string, rules: Rule[]): boolean {
  for (const rule of rules) {
    const to = (rule.to || "").replace(INNER, "");
    if (!to) continue;
    if (plain === to) return true;
    if (rule.prefixes && plain.endsWith(to)) {
      const head = plain.slice(0, plain.length - to.length);
      if (head.length > 0 && head.length <= MAX_PREFIX && [...head].every(ch => PREFIX_LETTERS.includes(ch))) return true;
    }
  }
  return false;
}

/**
 * אות שימוש אחת שגם הצורה השגויה וגם הנכונה מתחילות בה ("הגדרה" / "הקדירה" ← "ה"), או "" אם אין.
 * רק הצעה למשתמש: האות היא לפעמים חלק מהמילה עצמה ("מקדש" / "מקדיש"), ולכן לא חותכים אותה לבד.
 */
export function sharedPrefix(source: string, target: string): string {
  const s = core(source), t = core(target);
  return s.length > MIN_STEM && t.length > MIN_STEM && s[0] === t[0] && PREFIX_LETTERS.includes(s[0]) ? s[0] : "";
}

const AUTO_STEM = 4;

/**
 * ה' הידיעה (או "וה") שכל הצורות השגויות וגם הנכונה מתחילות בה — יורדת לבד (09.12.2026): המשתמש יצר
 * "הגדרה ← הקדירה" וציפה שגם "גדרה" ו"בגדרה" יוחלפו. רק כשנשארות לפחות ארבע אותיות ("הבין" לא הופך ל"בין").
 */
export function autoPrefix(sources: string[], target: string): string {
  const words = [...sources.map(core).filter(Boolean), core(target)];
  if (words.length < 2) return "";
  for (const p of ["וה", "ה"]) if (words.every(w => w.startsWith(p) && w.length - p.length >= AUTO_STEM)) return p;
  return "";
}

/**
 * מנקה כלל שהוקלד: בלי פיסוק בקצוות, בלי כפילויות, ובלי צורה שזהה ליעד. אותה התנהגות כמו במחשב:
 * strip לא נמסר — ה' הידיעה המשותפת יורדת לבד; true — יורדת כל אות שימוש משותפת (צורה אחת); false — כפי שנכתב.
 */
export function normalizePair(sources: string[], target: string, strip?: boolean): { from: string[]; to: string } {
  let cut = strip === false ? "" : autoPrefix(sources, target);
  if (!cut && strip && sources.length === 1) cut = sharedPrefix(sources[0], target);
  const to = edges(target).slice(cut.length);
  const out: string[] = [];
  for (const raw of sources) {
    const s = core(raw).slice(cut.length);
    if (s && s !== core(to) && !out.includes(s)) out.push(s);
  }
  return { from: out, to };
}

const prefixed = (longer: string, shorter: string): boolean => {
  if (longer === shorter) return true;
  if (shorter.length < 2 || !longer.endsWith(shorter)) return false;
  const head = longer.slice(0, longer.length - shorter.length);
  return head.length <= MAX_PREFIX && [...head].every(ch => PREFIX_LETTERS.includes(ch));
};

/** כלל עם תנאי "רק אחרי המילה..." חל רק כשהמילה הקודמת מתאימה; כלל בלי תנאי חל תמיד. כמו במחשב. */
export function prevOk(rule: Rule, prev?: string | null): boolean {
  if (!rule.after?.length) return true;
  const p = core(prev || "");
  return !!p && rule.after.some(a => prefixed(p, a) || prefixed(a, p));
}

/**
 * הכללים כפי שהם חלים בפועל: כלל חדש שאחת הצורות השגויות שלו היא הצורה ה"נכונה" של כלל ישן — הישן מוביל ליעד הסופי
 * ("תטוא ← תתוא" ואחר כך "תתוא ← תתואה": שתיהן נעשות "תתואה").
 */
export function effective(rules: Rule[]): Rule[] {
  const bySource = new Map<string, Rule>();
  for (const r of rules) if (!r.after?.length) for (const f of r.from) bySource.set(f, r);      // כלל עם תנאי אינו חלק משרשרת
  return rules.map(r => {
    let final = r.to;
    const seen = new Set<string>();
    for (let i = 0; i < (r.after?.length ? 0 : 6); i++) {
      const key = final.replace(INNER, "");
      const nxt = bySource.get(key);
      if (!nxt || nxt === r || seen.has(key)) break;
      seen.add(key);
      final = nxt.to;
    }
    return final === r.to ? r : { ...r, to: final };
  });
}

/** מחיל את הכללים על מילה אחת (עם הפיסוק שלה). */
export function applyWord(word: string, rules: Rule[], prev?: string | null): string {
  const m = EDGE.exec(word || "");
  if (!m) return word;
  const [, lead, body, tail] = m;
  const plain = body.replace(INNER, "");
  rules = effective(rules).filter(r => prevOk(r, prev));
  if (!plain || isTarget(plain, rules)) return word;
  for (const rule of rules) if (rule.from.includes(plain)) return lead + rule.to + tail;
  for (const rule of rules) {
    if (!rule.prefixes) continue;
    // ה' הידיעה לא נכפלת: "אסיר ← הסיר" הופך "האסיר" ל"הסיר", לא ל"ההסיר"
    for (const [prefix, stem] of splitPrefix(plain)) if (rule.from.includes(stem)) return lead + (prefix.endsWith("ה") && rule.to.startsWith("ה") ? prefix.slice(0, -1) : prefix) + rule.to + tail;
  }
  return word;
}

/** מחיל את הכללים על טקסט שלם: רווחים נשמרים. */
export function applyText(text: string, rules: Rule[], prev?: string | null): { text: string; count: number } {
  if (!rules.length || !text) return { text, count: 0 };
  let count = 0, before = prev;
  const out = text.replace(/\S+/g, w => {
    const n = applyWord(w, rules, before);
    before = w;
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
  const last = item.context_before[item.context_before.length - 1];      // המילה שלפני המקום, לכללים עם תנאי
  for (const r of item.readings) {
    const text = applyText(r.text || "", rules, last).text;
    const key = keyOf(text);
    const g = merged.get(key);
    if (!g) { merged.set(key, { ...r, text, names: [...r.names], families: [...r.families] }); continue; }
    for (const n of r.names) if (!g.names.includes(n)) g.names.push(n);
    g.families = [...new Set([...g.families, ...r.families])].sort();
    g.count = g.names.length || g.count + r.count;
    g.is_ref = g.is_ref || r.is_ref;
    g.is_main = g.is_main || r.is_main;
  }
  if (merged.size <= 1 && item.readings.length > 1) return null;      // רק מקום שהכלל באמת איחד בו נוסחים
  return {
    ...item, readings: [...merged.values()], place: applyText(item.place || "", rules, last).text,
    context_before: item.context_before.map((w, k) => applyWord(w, rules, k ? item.context_before[k - 1] : null)),
    context_after: item.context_after.map((w, k) => applyWord(w, rules, k ? item.context_after[k - 1] : (item.place || "").split(/\s+/).filter(Boolean).pop() ?? null)),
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
  return (readings || []).filter(r => r.key && r.text).map(r => {
    const extra = r as Reading & { after?: string[]; scope?: string };
    return { id: r.key, from: [...r.names], to: r.text, prefixes: r.is_main !== false, ...(extra.after?.length ? { after: [...extra.after] } : {}),
      ...(extra.scope === "global" ? { scope: "global" as const } : {}) };
  });
}

/**
 * הכללים שבתוקף בטלפון: מה שהמחשב אישר, ועוד מה שנוצר כאן ועוד לא אושר, בלי מה שנמחק כאן.
 * כלל מקומי נחשב מאושר כשבענן יש כלל עם אותו יעד שמכיל את כל הצורות שלו (המחשב מאחד כללים עם אותו יעד).
 */
export function activeRules(cloud: Rule[], local: Rule[], removed: string[]): Rule[] {
  const kept = cloud.filter(r => !removed.includes(r.id));
  const waiting = local.filter(l => !removed.includes(l.id) && !cloud.some(c => coversRule(c, l)));
  return [...kept, ...waiting.map(r => ({ ...r, pending: true }))];
}

/** האם הכלל covers מכיל את הכלל rule: אותו מזהה, או אותה צורה נכונה וכל הצורות השגויות שלו (המחשב מאחד כללים כאלה). */
export const coversRule = (covers: Rule, rule: Rule): boolean => {
  if (covers.id === rule.id) return true;
  if ([...(covers.after ?? [])].sort().join(" ") !== [...(rule.after ?? [])].sort().join(" ")) return false;     // תנאי אחר: כלל אחר
  if ((covers.scope === "global") !== (rule.scope === "global")) return false;                                    // כלל קבוע וכלל של השיעור: שני כללים
  if (covers.to === rule.to && rule.from.every(f => covers.from.includes(f))) return true;
  // עותק מקומי מגרסה ישנה ("הגדרה ← הקדירה") מול הכלל כפי שהמחשב שומר אותו היום ("גדרה ← קדירה")
  const n = rule.prefixes ? normalizePair(rule.from, rule.to) : { from: rule.from, to: rule.to };
  return covers.to === n.to && n.from.length > 0 && n.from.every(f => covers.from.includes(f));
};

/** המטען של פעולה מיוחדת, כפי שהוא נשלח בשדה names. */
export const opNames = (payload: Record<string, unknown>): string[] => [OPS_MARK, JSON.stringify(payload)];
