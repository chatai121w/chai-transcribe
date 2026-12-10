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
  /** תנאי (09.12.2026): הכלל חל רק כשהמילה הבאה היא אחת מאלה ("אתה" ← "תתאה" רק לפני "טועה" / "גבר"). */
  next?: string[];
  /** רמת הכלל: חסר או true — "ודאי", מחליף לבד. false — "אחוזים גבוהים": רק מציע, והמשתמש מאשר. */
  sure?: boolean;
  /** כמה פעמים הכלל נערך. עותק מקומי שנערך יותר מהעותק שבענן גובר עליו, עד שהמחשב מתעדכן. */
  edits?: number;
  /** מתי הכלל נערך בטלפון (אלפיות שנייה). עריכה שלא נקלטה במחשב אחרי זמן — העותק המקומי יורד. */
  at?: number;
  /** כלל קבוע (09.12.2026): חל בכל השיעורים, ולא רק בשיעור שבו נוצר. */
  scope?: "global";
  /** כלל קבוע "לפי נושא" (10.12.2026): חל רק על שיעורים שיש להם אחד מהנושאים האלה (גמרא, הלכה...). */
  topics?: string[];
}

/** כלל חל על שיעור עם הנושאים האלה: כלל בלי נושאים — על כולם; עם נושאים — רק כשיש נושא משותף. כמו במחשב. */
export const appliesTo = (r: Pick<Rule, "topics">, topics: string[]): boolean => !r.topics?.length || r.topics.some(t => topics.includes(t));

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

/** מילת תנאי, וגם בלי ה' הידיעה שבראשה: תנאי "היד" מתאים גם ל"יד" ול"ביד". */
const condForms = (word: string): string[] => (word.startsWith("ה") && word.length >= 3 ? [word, word.slice(1)] : [word]);
/** המילה השכנה היא מילת התנאי, לבדה או עם אותיות שימוש לפניה. רק בכיוון הזה: תנאי על "שמאי" לא נתפס אחרי "מאי". כמו במחשב. */
const near = (cond: string[], forms: string[]): boolean => forms.some(f => !!f && cond.some(a => condForms(a).some(v => prefixed(f, v))));

/** כלל עם תנאי "רק אחרי המילה..." חל רק כשהמילה הקודמת מתאימה; כלל בלי תנאי חל תמיד. כמו במחשב. */
export function prevOk(rule: Rule, prev?: string | null): boolean {
  if (!rule.after?.length) return true;
  return near(rule.after, [core(prev || "")]);
}

/** כלל עם תנאי על המילה הצמודה: "רק אחרי..." או "רק לפני...". */
export const hasCondition = (r: Rule): boolean => !!(r.after?.length || r.next?.length);
/** "ודאי" (מחליף לבד) — ברירת המחדל, וכל הכללים הישנים. */
export const isSure = (r: Rule): boolean => r.sure !== false;

/**
 * הכללים כפי שהם חלים בפועל: כלל חדש שאחת הצורות השגויות שלו היא הצורה ה"נכונה" של כלל ישן — הישן מוביל ליעד הסופי
 * ("תטוא ← תתוא" ואחר כך "תתוא ← תתואה": שתיהן נעשות "תתואה"). כלל עם תנאי אינו חלק משרשרת.
 */
export function effective(rules: Rule[]): Rule[] {
  const bySource = new Map<string, Rule>();
  for (const r of rules) if (!hasCondition(r)) for (const f of r.from) if (!bySource.has(f)) bySource.set(f, r);      // הכלל הראשון קובע
  return rules.map(r => {
    let final = r.to;
    const seen = new Set<string>();
    for (let i = 0; i < (hasCondition(r) ? 0 : 6); i++) {
      const key = final.replace(INNER, "");
      const nxt = bySource.get(key);
      if (!nxt || nxt === r || seen.has(key)) break;
      seen.add(key);
      final = nxt.to;
    }
    return final === r.to ? r : { ...r, to: final };
  });
}

/** המילה (בלי פיסוק) אחרי הכלל הראשון שתופס אותה, או null. צורה שכתובה במפורש קודמת לפירוק אותיות שימוש. */
function match(plain: string, rules: Rule[]): string | null {
  for (const rule of rules) if (rule.from.includes(plain)) return rule.to;
  for (const rule of rules) {
    if (!rule.prefixes) continue;
    // ה' הידיעה לא נכפלת: "אסיר ← הסיר" הופך "האסיר" ל"הסיר", לא ל"ההסיר"
    for (const [prefix, stem] of splitPrefix(plain)) if (rule.from.includes(stem)) return (prefix.endsWith("ה") && rule.to.startsWith("ה") ? prefix.slice(0, -1) : prefix) + rule.to;
  }
  return null;
}

/** שלב א: הכללים בלי תנאי. מילה שכבר כתובה בצורה הנכונה של אחד מהם לא משתנה. */
function basicWord(plain: string, basic: Rule[]): string {
  // צורה שכתובה במפורש כשגויה גוברת על ההגנה ("מצווה ← צווה")
  if (!plain || (isTarget(plain, basic) && !basic.some(r => r.from.includes(plain)))) return plain;
  return match(plain, basic) ?? plain;
}

export type RuleLevel = "sure" | "all";

/**
 * מחיל את הכללים על מילה אחת (עם הפיסוק שלה). אותה התנהגות כמו במחשב (replace_rules.apply_word):
 * קודם כלל עם תנאי, ואחריו הכללים בלי תנאי. בכלל עם תנאי, המילה והשכנות נבדקות כפי שנכתבו וגם אחרי הכללים בלי תנאי.
 * level "sure" — רק כללים ודאיים; "all" — גם "אחוזים גבוהים" (כך מחשבים מה להציע).
 */
export function applyWord(word: string, rules: Rule[], prev?: string | null, next?: string | null, level: RuleLevel = "sure"): string {
  const m = EDGE.exec(word || "");
  if (!m) return word;
  const [, lead, body, tail] = m;
  const plain = body.replace(INNER, "");
  if (!plain) return word;
  const active = rules.filter(r => level === "all" || isSure(r));
  const basic = effective(active.filter(r => !hasCondition(r)));
  const fixed = basicWord(plain, basic);
  const cond = active.filter(hasCondition);
  if (cond.length) {
    const p = core(prev || ""), n = core(next || "");
    const before = p ? [p, basicWord(p, basic)] : [], behind = n ? [n, basicWord(n, basic)] : [];
    const ok = cond.filter(r => (!r.after?.length || near(r.after, before)) && (!r.next?.length || near(r.next, behind)));
    const both = (r: Rule) => Number(!!r.after?.length) + Number(!!r.next?.length);
    const sorted = [...ok.filter(r => both(r) === 2), ...ok.filter(r => both(r) < 2)];       // שני תנאים קודמים לתנאי אחד
    for (const form of [...new Set([plain, fixed])]) {
      // מילה שכבר כתובה בצורה הנכונה של הכלל לא משתנה ("שנה ← משנה" לא הופך "משנה" ל"ממשנה")
      const hit = match(form, sorted.filter(r => r.from.includes(form) || !isTarget(form, [r])));
      if (hit !== null) return lead + hit + tail;
    }
  }
  return fixed === plain ? word : lead + fixed + tail;
}

/** מה כלל של "אחוזים גבוהים" מציע לכתוב במקום המילה (null אם אין הצעה). */
export function suggestWord(word: string, rules: Rule[], prev?: string | null, next?: string | null): string | null {
  if (rules.every(isSure)) return null;
  const now = applyWord(word, rules, prev, next), then = applyWord(word, rules, prev, next, "all");
  return then !== now ? then : null;
}

/** מחיל את הכללים על רשימת מילים. כל מילה רואה את שכנותיה כפי שנכתבו (לפני ההחלפה). */
export function applyWords(words: string[], rules: Rule[], prev?: string | null, next?: string | null, level: RuleLevel = "sure"): string[] {
  const last = words.length - 1;
  return words.map((w, i) => applyWord(w, rules, i ? words[i - 1] : prev, i < last ? words[i + 1] : next, level));
}

/** מחיל את הכללים על טקסט שלם: רווחים נשמרים. */
export function applyText(text: string, rules: Rule[], prev?: string | null, next?: string | null, level: RuleLevel = "sure"): { text: string; count: number } {
  if (!rules.length || !text) return { text, count: 0 };
  const parts = text.split(/(\s+)/);
  const at = parts.map((x, i) => (x && !/^\s+$/.test(x) ? i : -1)).filter(i => i >= 0);
  const out = applyWords(at.map(i => parts[i]), rules, prev, next, level);
  let count = 0;
  at.forEach((i, k) => { if (out[k] !== parts[i]) { count++; parts[i] = out[k]; } });
  return { text: parts.join(""), count };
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
  const last = item.context_before[item.context_before.length - 1];      // המילה שלפני המקום ושאחריו, לכללים עם תנאי
  const first = item.context_after[0];
  const placeWords = (item.place || "").split(/\s+/).filter(Boolean);
  for (const r of item.readings) {
    const text = applyText(r.text || "", rules, last, first).text;
    const key = keyOf(text);
    const g = merged.get(key);
    if (!g) { merged.set(key, { ...r, text, names: [...r.names], families: [...r.families] }); continue; }
    for (const n of r.names) if (!g.names.includes(n)) g.names.push(n);
    g.families = [...new Set([...g.families, ...r.families])].sort();
    g.count = g.names.length || g.count + r.count;
    g.is_ref = g.is_ref || r.is_ref;
    g.is_main = g.is_main || r.is_main;
  }
  // רק מקום שהכלל באמת איחד בו נוסחים. שאלה על מילים שנשארו במקום שתוקן בחלקו (המחשב מסמן אותה) לא יורדת גם אז:
  // המילים שלה אינן ידועות עד שאדם מכריע (כמו במחשב, check_queue.with_rules).
  const partial = !!item.readings.find(r => r.flags)?.flags?.partial;
  if (merged.size <= 1 && item.readings.length > 1 && !partial) return null;
  return {
    ...item, readings: [...merged.values()], place: applyText(item.place || "", rules, last, first).text,
    context_before: applyWords(item.context_before, rules, null, placeWords[0] ?? first ?? null),
    context_after: applyWords(item.context_after, rules, placeWords[placeWords.length - 1] ?? last ?? null, null),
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
    const clean = words.filter(Boolean), after = applyWords(clean, [{ ...rule, sure: true }]);
    n += clean.filter((w, i) => after[i] !== w).length;
  }
  return n;
}

/** הכללים מהשורה המיוחדת שבענן: כל כלל נוסע כ"נוסח" (text = הנכון, names = השגויות, key = מזהה, is_main = אותיות שימוש). */
export function rulesFromReadings(readings: Reading[]): Rule[] {
  // כלל עם תנאי "לפני" או ברמת "אחוזים גבוהים" נוסע עם text ריק והיעד ב-to: גרסה ישנה של האפליקציה מתעלמת ממנו,
  // במקום להחיל אותו ככלל ודאי בלי תנאי.
  type Extra = Reading & { after?: string[]; next?: string[]; scope?: string; sure?: boolean; edits?: number; to?: string; topics?: string[] };
  return (readings || []).filter(r => r.key && (r.text || (r as Extra).to)).map(r => {
    const extra = r as Extra;
    return { id: r.key, from: [...r.names], to: r.text || extra.to || "", prefixes: r.is_main !== false,
      ...(extra.after?.length ? { after: [...extra.after] } : {}), ...(extra.next?.length ? { next: [...extra.next] } : {}),
      ...(extra.sure === false ? { sure: false } : {}), ...(extra.edits ? { edits: extra.edits } : {}),
      ...(extra.scope === "global" ? { scope: "global" as const } : {}), ...(extra.topics?.length ? { topics: [...extra.topics] } : {}) };
  });
}

/**
 * הכללים שבתוקף בטלפון: מה שהמחשב אישר, ועוד מה שנוצר כאן ועוד לא אושר, בלי מה שנמחק כאן.
 * כלל מקומי נחשב מאושר כשבענן יש כלל עם אותו יעד שמכיל את כל הצורות שלו (המחשב מאחד כללים עם אותו יעד).
 */
export function activeRules(cloud: Rule[], local: Rule[], removed: string[]): Rule[] {
  // כלל שנערך בטלפון ועוד לא חזר מהמחשב: העותק המקומי (שנערך יותר פעמים) מחליף את העותק שבענן
  const kept = cloud.filter(r => !removed.includes(r.id) && !local.some(l => l.id === r.id && (l.edits ?? 0) > (r.edits ?? 0)));
  const waiting = local.filter(l => !removed.includes(l.id) && !cloud.some(c => coversRule(c, l)));
  return [...kept, ...waiting.map(r => ({ ...r, pending: true }))];
}

/** האם הכלל covers מכיל את הכלל rule: אותו מזהה, או אותה צורה נכונה וכל הצורות השגויות שלו (המחשב מאחד כללים כאלה). */
export const coversRule = (covers: Rule, rule: Rule): boolean => {
  if (covers.id === rule.id) return (covers.edits ?? 0) >= (rule.edits ?? 0);                                    // אותו כלל: מכוסה, אלא אם נערך כאן מאז
  const cond = (r: Rule) => [...(r.after ?? [])].sort().join(" ") + "|" + [...(r.next ?? [])].sort().join(" ") + "|" + isSure(r);
  if (cond(covers) !== cond(rule)) return false;                                                                  // תנאי אחר או רמה אחרת: כלל אחר
  if ((covers.scope === "global") !== (rule.scope === "global")) return false;                                    // כלל קבוע וכלל של השיעור: שני כללים
  if ([...(covers.topics ?? [])].sort().join(",") !== [...(rule.topics ?? [])].sort().join(",")) return false;     // נושאים אחרים: כלל אחר
  if (covers.to === rule.to && rule.from.every(f => covers.from.includes(f))) return true;
  // עותק מקומי מגרסה ישנה ("הגדרה ← הקדירה") מול הכלל כפי שהמחשב שומר אותו היום ("גדרה ← קדירה")
  const n = rule.prefixes ? normalizePair(rule.from, rule.to) : { from: rule.from, to: rule.to };
  return covers.to === n.to && n.from.length > 0 && n.from.every(f => covers.from.includes(f));
};

/**
 * האם הצורה ה"שגויה" היא מילה אמיתית — כתובה כך (לבד או עם אותיות שימוש) בין המילים הידועות של השיעור.
 * כלל ודאי בלי תנאי על מילה כזאת עלול לקלקל מקום שבו היא נכונה (נמדד 09.12: 29% מהמקומות), ולכן המסך מסמן
 * לה מראש "אחוזים גבוהים". אותה בדיקה כמו במחשב (check_queue.real_words).
 */
export function isRealWord(form: string, words: Iterable<string>, prefixes = true): boolean {
  const plain = core(form);
  if (!plain) return false;
  const probe: Rule[] = [{ id: "p", from: [plain], to: " ", prefixes }];
  for (const w of words) if (applyWord(w, probe) !== w) return true;
  return false;
}

/** שורת התיאור של כלל: "אחרי יד: לפני טועה: צוללת ← סולדת". */
export function ruleLine(r: Pick<Rule, "from" | "to" | "after" | "next">): string {
  return `${r.after?.length ? `אחרי ${r.after.join(", ")}: ` : ""}${r.next?.length ? `לפני ${r.next.join(", ")}: ` : ""}${r.from.join(", ")} ← ${r.to}`;
}

/**
 * עותקים מקומיים של כללים שנערכו בטלפון והעריכה לא נקלטה במחשב (09.12.2026, נמצא בביקורת): הכלל כבר לא קיים בענן,
 * או שעברה חצי שעה ושום דבר לא מחכה לשליחה. בלי זה העותק היה גובר על הכלל האמיתי לתמיד.
 * cloud: הכללים של ההקלטה כפי שהגיעו מהענן, או null אם עוד לא הגיעו.
 */
export function staleEdits(local: Rule[], cloud: Rule[] | null, hasPending: boolean, now: number, stale = 30 * 60 * 1000): string[] {
  if (!cloud) return [];
  return local.filter(l => (l.edits ?? 0) > 0 && !cloud.some(c => coversRule(c, l))
    && (!cloud.some(c => c.id === l.id) || (!hasPending && now - (l.at ?? 0) > stale))).map(l => l.id);
}

/** המטען של פעולה מיוחדת, כפי שהוא נשלח בשדה names. */
export const opNames = (payload: Record<string, unknown>): string[] => [OPS_MARK, JSON.stringify(payload)];
