import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { activeRules, applyText, applyToItem, applyToItems, applyWord, applyWords, suggestWord, staleEdits, isRealWord, coversRule, isTarget, normalizePair, opNames, prevOk, sharedPrefix, resolvedBy, rulesFromReadings, seenCount, type Rule } from "./rules";
import type { Reading, ReviewItem } from "./types";

const KEDERA: Rule = { id: "a", from: ["גדרה", "גדירה", "קדרה"], to: "קדירה", prefixes: true };
const ZEA: Rule = { id: "b", from: ["זיה", "זייה"], to: "זיעה", prefixes: true };

const rd = (text: string, names: string[], extra: Partial<Reading> = {}): Reading =>
  ({ text, key: text, count: names.length, families: [], names, is_ref: false, is_main: false, ...extra });
const item = (id: string, readings: Reading[], over: Partial<ReviewItem> = {}): ReviewItem => ({
  id, set_id: "zil", item_id: "one", set_title: null, item_title: null, place_key: id, kind: "listen", tier: "b", priority: 0, why: "",
  context_before: [], place: readings[0]?.text ?? "", context_after: [], readings, old_key: null, t0: 1, t1: 2, clip_path: null,
  clip_t0: null, clip_t1: null, status: "open", conflict_note: null, ...over,
});

describe("כללי החלפה לכל ההקלטה (09.12.2026) — אותה התנהגות כמו במחשב", () => {
  it("מילה שלמה בלבד, וכל הצורות שברשימה", () => {
    for (const w of ["גדרה", "גדירה", "קדרה"]) expect(applyWord(w, [KEDERA])).toBe("קדירה");
    expect(applyWord("קדירה", [KEDERA])).toBe("קדירה");
    expect(applyWord("הגדרות", [KEDERA])).toBe("הגדרות");
    expect(applyWord("גדר", [KEDERA])).toBe("גדר");
  });

  it("אותיות שימוש נשמרות; בלי האפשרות הזאת מוחלפת רק המילה עצמה", () => {
    expect(applyWord("הגדרה", [KEDERA])).toBe("הקדירה");
    expect(applyWord("ובגדירה", [KEDERA])).toBe("ובקדירה");
    expect(applyWord("הזיה", [ZEA])).toBe("הזיעה");
    expect(applyWord("ההזייה", [ZEA])).toBe("ההזיעה");
    const off = { ...KEDERA, prefixes: false };
    expect(applyWord("הגדרה", [off])).toBe("הגדרה");
    expect(applyWord("גדרה", [off])).toBe("קדירה");
  });

  it("צורה שנכתבה במפורש קודמת לפירוק אות השימוש", () => {
    const rule: Rule = { id: "x", from: ["גדרה", "הגדרה"], to: "קדירה", prefixes: true };
    expect(applyWord("הגדרה", [rule])).toBe("קדירה");
    expect(applyWord("בגדרה", [rule])).toBe("בקדירה");
  });

  it("פיסוק נשמר, והטקסט שומר על הרווחים ועל השורות", () => {
    expect(applyWord("גדרה,", [KEDERA])).toBe("קדירה,");
    expect(applyWord("(הגדרה).", [KEDERA])).toBe("(הקדירה).");
    expect(applyWord("...", [KEDERA])).toBe("...");
    expect(applyText("שמו את הגדרה על האש.\nוהגדירה רתחה, והזיה עלתה  מהקדרה", [KEDERA, ZEA]))
      .toEqual({ text: "שמו את הקדירה על האש.\nוהקדירה רתחה, והזיעה עלתה  מהקדירה", count: 4 });
    expect(applyText("גדרה", [])).toEqual({ text: "גדרה", count: 0 });
  });

  it("תיקון שהוקלד עם אות שימוש משותפת נשמר בצורה הכללית", () => {
    // הכלל נשמר כפי שנכתב; האות הראשונה נחתכת רק כשהמשתמש ביקש, כי לפעמים היא חלק מהמילה ("מקדש")
    // ה' הידיעה המשותפת יורדת לבד, אלא אם ביקשו לשמור כפי שנכתב — בדיוק כמו במחשב
    expect(normalizePair(["הגדרה"], "הקדירה")).toEqual({ from: ["גדרה"], to: "קדירה" });
    expect(normalizePair(["הגדרה"], "הקדירה", false)).toEqual({ from: ["הגדרה"], to: "הקדירה" });
    expect(normalizePair(["והגדירה", "והגדרה"], "והקדירה")).toEqual({ from: ["גדירה", "גדרה"], to: "קדירה" });
    expect(normalizePair(["המרשל"], 'המהרש"ל')).toEqual({ from: ["מרשל"], to: 'מהרש"ל' });
    expect(normalizePair(["הבין"], "הבינו")).toEqual({ from: ["הבין"], to: "הבינו" });
    expect(normalizePair(["הזיה"], "הזיעה")).toEqual({ from: ["הזיה"], to: "הזיעה" });
    expect(normalizePair(["הגדרה", "גדירה"], "הקדירה")).toEqual({ from: ["הגדרה", "גדירה"], to: "הקדירה" });
    expect(normalizePair(["מקדה"], "מקדא", true)).toEqual({ from: ["קדה"], to: "קדא" });
    expect(sharedPrefix("הגדרה", "הקדירה")).toBe("ה");
    expect(sharedPrefix("אמר", "אומר")).toBe("");
    expect(sharedPrefix("בין", "בן")).toBe("");
    const mikdash: Rule = { id: "m", ...normalizePair(["מקדש"], "מקדיש"), prefixes: true };
    expect(mikdash.from).toEqual(["מקדש"]);
    expect(applyWord("המקדש", [mikdash])).toBe("המקדיש");
    expect(applyWord("הקדש", [mikdash])).toBe("הקדש");
    expect(applyWord("קדש", [mikdash])).toBe("קדש");
    expect(normalizePair(["גדרה,"], "קדירה.")).toEqual({ from: ["גדרה"], to: "קדירה" });
    expect(normalizePair(["ראשי"], 'רש"י,')).toEqual({ from: ["ראשי"], to: 'רש"י' });          // הגרשיים של הצורה הנכונה נשמרים
    expect(applyWord("בראשי.", [{ id: "q", from: ["ראשי"], to: 'רש"י', prefixes: true }])).toBe('ברש"י.');
    expect(normalizePair(["רשי"], 'רש"י').from).toEqual([]);                                    // הבדל של גרשיים בלבד אינו כלל
    expect(normalizePair(["אמר"], "אומר")).toEqual({ from: ["אמר"], to: "אומר" });
    expect(normalizePair(["בין"], "בן")).toEqual({ from: ["בין"], to: "בן" });
    expect(normalizePair(["גדרה", "גדירה", "קדירה", "גדרה"], "קדירה")).toEqual({ from: ["גדרה", "גדירה"], to: "קדירה" });
  });

  it("מקום שהכלל פותר נעלם מהתור; במקום אחר הנוסחים מתאחדים, והמילים המקוריות נשמרות", () => {
    const solved = item("s1", [rd("על הגדרה", ["א", "ב"]), rd("על הקדירה,", ["ג"]), rd("על הגדירה", ["ד"])]);
    const partly = item("s2", [rd("גדרה רותחת", ["א"], { is_ref: true, sev: { level: 2, label: "מהותי", why: "", rank: 3 } }),
      rd("קדירה רותחת", ["ב"]), rd("קדירה רוטטת", ["ג"])], { context_before: ["שמו", "הגדרה"], context_after: ["בגדירה"] });
    const other = item("s3", [rd("אמר", ["א"]), rd("אומר", ["ב"])]);
    expect(applyToItem(solved, [KEDERA])).toBeNull();
    const two = applyToItem(partly, [KEDERA])!;
    expect(two.readings.map(r => r.text)).toEqual(["קדירה רותחת", "קדירה רוטטת"]);
    expect(two.readings[0].names).toEqual(["א", "ב"]);
    expect(two.readings[0].count).toBe(2);
    expect(two.readings[0].is_ref).toBe(true);
    expect(two.readings[0].sev?.label).toBe("מהותי");                      // הדרגה והסימונים נשארים על הנוסח הראשון
    expect(two.place).toBe("קדירה רותחת");
    expect(two.context_before).toEqual(["שמו", "הקדירה"]);
    expect(two.orig).toEqual({ before: ["שמו", "הגדרה"], after: ["בגדירה"], place: "גדרה רותחת" });
    expect(applyToItem(other, [KEDERA])).toEqual(expect.objectContaining({ id: "s3" }));
    expect(applyToItem(other, [])).toBe(other);
    // כלל של הקלטה אחת לא נוגע בהקלטה אחרת
    const elsewhere = item("s4", [rd("גדרה", ["א"]), rd("קדירה", ["ב"])], { item_id: "two" });
    const out = applyToItems([solved, partly, other, elsewhere], rec => (rec === "zil/one" ? [KEDERA] : []));
    expect(out.map(i => i.id)).toEqual(["s2", "s3", "s4"]);
    expect(resolvedBy([solved, partly, other], KEDERA)).toBe(1);
    expect(seenCount([partly], KEDERA)).toBe(3);                           // "הגדרה", "גדרה" (במקום), "בגדירה"
  });

  it("הכללים שבתוקף: מהענן, ועוד מה שמחכה בטלפון, בלי מה שנמחק כאן", () => {
    const cloud = rulesFromReadings([rd("קדירה", ["גדרה", "גדירה"], { key: "r1", is_main: true }), rd("", [], { key: "" })]);
    expect(cloud).toEqual([{ id: "r1", from: ["גדרה", "גדירה"], to: "קדירה", prefixes: true }]);
    const mine: Rule = { id: "l1", from: ["זיה"], to: "זיעה", prefixes: true };
    const merged: Rule = { id: "l2", from: ["גדרה"], to: "קדירה", prefixes: true };          // המחשב איחד אותו לתוך r1
    expect(activeRules(cloud, [mine, merged], [])).toEqual([cloud[0], { ...mine, pending: true }]);
    expect(activeRules(cloud, [mine], ["r1"])).toEqual([{ ...mine, pending: true }]);
    expect(activeRules(cloud, [mine], ["l1"])).toEqual([cloud[0]]);
  });

  it("המטען נשלח כשתי מחרוזות, כדי לעבור גם בשולח הרקע של האפליקציה", () => {
    const names = opNames({ op: "rule", id: "r1", from: ["גדרה"], to: "קדירה" });
    expect(names[0]).toBe("@op");
    expect(JSON.parse(names[1])).toEqual({ op: "rule", id: "r1", from: ["גדרה"], to: "קדירה" });
    expect(names.every(n => typeof n === "string")).toBe(true);
  });

  it("מילה שכבר נכונה לא משתנה, והחלה שנייה לא משנה כלום", () => {
    const rule: Rule = { id: "s", from: ["שנה"], to: "משנה", prefixes: true };
    expect(applyWord("שנה", [rule])).toBe("משנה");
    expect(applyWord("משנה", [rule])).toBe("משנה");
    expect(applyWord("המשנה", [rule])).toBe("המשנה");
    expect(applyWord("בשנה", [rule])).toBe("במשנה");
    expect(isTarget("משנה", [rule])).toBe(true);
    const once = applyText("שנה אחת, המשנה אומרת ובשנה השנייה", [rule, KEDERA]).text;
    expect(applyText(once, [rule, KEDERA])).toEqual({ text: once, count: 0 });
    // כלל חדש שממשיך כלל ישן: שתי הצורות מגיעות ליעד הסופי, גם בהחלה חוזרת — כמו במחשב
    const chain: Rule[] = [{ id: "1", from: ["תטוא"], to: "תתוא", prefixes: true }, { id: "2", from: ["תתוא", "תתואר"], to: "תתואה", prefixes: true }];
    expect(["תטוא", "תתוא", "תתואר", "תתואה", "ותטוא"].map(w => applyWord(w, chain))).toEqual(["תתואה", "תתואה", "תתואה", "תתואה", "ותתואה"]);
    expect(applyText(applyText("תטוא תתוא", chain).text, chain)).toEqual({ text: "תתואה תתואה", count: 0 });
    const hasir: Rule = { id: "h", from: ["אסיר"], to: "הסיר", prefixes: true };
    expect(["אסיר", "האסיר", "שהאסיר", "באסיר", "הסיר"].map(w => applyWord(w, [hasir]))).toEqual(["הסיר", "הסיר", "שהסיר", "בהסיר", "הסיר"]);
    const loop: Rule[] = [{ id: "1", from: ["אאא"], to: "בבב", prefixes: false }, { id: "2", from: ["בבב"], to: "אאא", prefixes: false }];
    expect(["אאא", "בבב"]).toContain(applyWord("אאא", loop));
    expect(coversRule({ id: "c", from: ["גדרה", "גדירה"], to: "קדירה", prefixes: true }, { id: "l", from: ["הגדרה"], to: "הקדירה", prefixes: true })).toBe(true);
  });

  it("מקום עם נוסח אחד מלכתחילה לא נעלם בגלל כלל, וכלל מאוחד מכסה את התוספת שלו", () => {
    const single = item("one", [rd("גדרה", ["המנוע"])]);
    expect(applyToItem(single, [KEDERA])).not.toBeNull();
    expect(coversRule(KEDERA, { id: "x", from: ["גדירה"], to: "קדירה", prefixes: true })).toBe(true);
    expect(coversRule(KEDERA, { id: "x", from: ["אחרת"], to: "קדירה", prefixes: true })).toBe(false);
  });

  it("כלל עם תנאי \"רק אחרי יד\": חל אחרי יד, היד, שהיד; לא חל במקום אחר; ו\"היד לשלוט\" נשאר", () => {
    const yad: Rule = { id: "y", from: ["צוללת", "צודדת", "תולדת"], to: "סולדת", prefixes: true, after: ["יד"] };
    const text = "שאין היד צוללת בו, אבל הצוללת טבעה. כשהיד תולדת, וזו תולדת האש. היד לשלוט, ויד צודדת.";
    expect(applyText(text, [yad])).toEqual({ text: "שאין היד סולדת בו, אבל הצוללת טבעה. כשהיד סולדת, וזו תולדת האש. היד לשלוט, ויד סולדת.", count: 3 });
    expect(applyWord("צוללת", [yad])).toBe("צוללת");
    expect(applyWord("צוללת", [yad], "היד")).toBe("סולדת");
    expect([prevOk(yad, "והיד,"), prevOk(yad, "יד"), prevOk(yad, "ידיים"), prevOk(yad, null)]).toEqual([true, true, false, false]);
    // בתור: המילה שלפני המקום היא חלק מההקשר
    const q = item("y1", [rd("צוללת", ["המנוע"]), rd("סולדת", ["מילאי"])], { context_before: ["שאין", "היד"], context_after: ["בו"] });
    expect(applyToItem(q, [yad])).toBeNull();                                  // שני הנוסחים מתאחדים: המקום נפתר
    const far = item("y2", [rd("צוללת", ["המנוע"]), rd("סולדת", ["מילאי"])], { context_before: ["וזו", "הייתה"] });
    expect(applyToItem(far, [yad])).not.toBeNull();                            // בלי "יד" לפני: הכלל לא חל
    expect(coversRule(yad, { id: "l", from: ["צוללת"], to: "סולדת", prefixes: true })).toBe(false);          // בלי תנאי: כלל אחר
    expect(coversRule(yad, { id: "l", from: ["צוללת"], to: "סולדת", prefixes: true, after: ["יד"] })).toBe(true);
    // כלל קבוע (לכל השיעורים) וכלל של השיעור הם שני כללים, והסימון מגיע מהענן
    expect(coversRule({ ...yad, scope: "global" }, { id: "l", from: ["צוללת"], to: "סולדת", prefixes: true, after: ["יד"] })).toBe(false);
    expect(coversRule({ ...yad, scope: "global" }, { id: "l", from: ["צוללת"], to: "סולדת", prefixes: true, after: ["יד"], scope: "global" })).toBe(true);
    const fromCloud = rulesFromReadings([{ key: "g1", text: "קדירה", names: ["גדרה"], is_main: true, scope: "global" } as never, { key: "l1", text: "גובר", names: ["גובה"], is_main: true } as never]);
    expect(fromCloud.map(r => r.scope)).toEqual(["global", undefined]);
  });
});

// ------------------------------------------------------------------ 09.12.2026: תנאי "לפני", רמת "אחוזים גבוהים", עריכה
interface Case { name: string; rules: Rule[]; words: string; expect: string; prev?: string; next?: string; level?: "sure" | "all" }
const CASES: Case[] = JSON.parse(readFileSync("scripts/lab/rule_cases.json", "utf8")).cases;

describe("הדוגמאות המשותפות למחשב, לטלפון ולדף השמיעה (scripts/lab/rule_cases.json)", () => {
  for (const c of CASES) {
    it(c.name, () => {
      const got = applyWords(c.words.split(/\s+/), c.rules, c.prev, c.next, c.level ?? "sure");
      expect(got.join(" ")).toBe(c.expect);
      if ((c.level ?? "sure") === "sure") {
        expect(applyText(c.words, c.rules, c.prev, c.next).text).toBe(c.expect);
        expect(applyWords(got, c.rules, c.prev, c.next).join(" ")).toBe(c.expect);      // החלה שנייה לא משנה כלום
      }
    });
  }
});

describe("רמת הכלל ועריכה", () => {
  const unsure: Rule = { id: "u", from: ["צוללת"], to: "סולדת", prefixes: true, sure: false };
  it("כלל של 'אחוזים גבוהים' מציע ולא מחליף; במקום בתור הוא לא מאחד נוסחים ולא סוגר", () => {
    expect(applyWord("צוללת,", [unsure])).toBe("צוללת,");
    expect(suggestWord("צוללת,", [unsure])).toBe("סולדת,");
    expect(suggestWord("אחרת", [unsure])).toBeNull();
    expect(suggestWord("צוללת", [{ ...unsure, sure: true }])).toBeNull();
    const it0 = { context_before: ["היה"], context_after: ["בו"], place: "צוללת",
      readings: [{ text: "צוללת", key: "a", count: 1, families: [], names: ["א"], is_ref: true, is_main: true },
        { text: "סולדת", key: "b", count: 1, families: [], names: ["ב"], is_ref: false, is_main: false }] } as never;
    expect(applyToItem(it0, [unsure])?.readings.length).toBe(2);
    expect(applyToItem(it0, [{ ...unsure, sure: true }])).toBeNull();
    // שאלה על מילים שנשארו במקום שתוקן בחלקו (המחשב מסמן אותה): כלל ודאי מאחד את הנוסחים, אבל השאלה נשארת
    const left = { ...(it0 as object), readings: (it0 as { readings: object[] }).readings.map((r, k) => (k ? r : { ...r, flags: { partial: true } })) } as never;
    expect(applyToItem(left, [{ ...unsure, sure: true }])?.readings.length).toBe(1);
  });
  it("הכללים מהענן: תנאי 'לפני', רמה ומונה עריכות; כלל כזה נוסע עם text ריק והיעד ב-to", () => {
    const [r] = rulesFromReadings([{ key: "a", text: "", to: "תתאה", names: ["אתה"], is_main: true, next: ["טועה"], sure: false, edits: 2 } as never]);
    expect(r).toEqual({ id: "a", from: ["אתה"], to: "תתאה", prefixes: true, next: ["טועה"], sure: false, edits: 2 });
    expect(rulesFromReadings([{ key: "x", text: "", names: ["א"], is_main: true } as never])).toEqual([]);
  });
  it("כלל שנערך בטלפון גובר על העותק שבענן עד שהמחשב מתעדכן, ואחר כך יורד", () => {
    const cloud: Rule = { id: "g", from: ["גובה"], to: "גובר", prefixes: true };
    const mine: Rule = { id: "g", from: ["גובה", "גובר"], to: "גבר", prefixes: true, after: ["תתאה"], edits: 1 };
    expect(activeRules([cloud], [mine], [])).toEqual([{ ...mine, pending: true }]);
    expect(coversRule(cloud, mine)).toBe(false);
    const updated: Rule = { ...mine };
    expect(coversRule(updated, mine)).toBe(true);
    expect(activeRules([updated], [mine], [])).toEqual([updated]);
    // רמה אחרת או תנאי אחר: כלל אחר
    expect(coversRule({ id: "a", from: ["צוללת"], to: "סולדת", prefixes: true }, { id: "b", from: ["צוללת"], to: "סולדת", prefixes: true, sure: false })).toBe(false);
    expect(coversRule({ id: "a", from: ["אתה"], to: "תתאה", prefixes: true, next: ["טועה"] }, { id: "b", from: ["אתה"], to: "תתאה", prefixes: true })).toBe(false);
  });
});

describe("ממצאי הביקורת מ-09.12 (טלפון)", () => {
  const cloud: Rule = { id: "g", from: ["גובה"], to: "גובר", prefixes: true };
  const mine: Rule = { id: "g", from: ["גובה", "גובר"], to: "גבר", prefixes: true, edits: 1, at: 0 };
  const min = 60 * 1000;
  it("עריכה שלא נקלטה במחשב: העותק המקומי יורד כשהכלל בוטל שם, או אחרי חצי שעה בלי שום דבר שמחכה", () => {
    expect(staleEdits([mine], null, false, 99 * min)).toEqual([]);                      // הכללים מהענן עוד לא הגיעו
    expect(staleEdits([mine], [cloud], false, 10 * min)).toEqual([]);                   // עוד מוקדם
    expect(staleEdits([mine], [cloud], true, 40 * min)).toEqual([]);                    // משהו עוד מחכה לשליחה
    expect(staleEdits([mine], [cloud], false, 40 * min)).toEqual(["g"]);                // לא נקלטה
    expect(staleEdits([mine], [], false, 1 * min)).toEqual(["g"]);                      // הכלל כבר לא קיים במחשב
    expect(staleEdits([mine], [{ ...mine }], false, 40 * min)).toEqual([]);             // נקלטה: הענן מכסה
    expect(staleEdits([{ id: "n", from: ["א"], to: "ב", prefixes: true }], [], false, 99 * min)).toEqual([]);     // כלל חדש (לא עריכה) לא נוגעים
  });
  it("מילה אמיתית נבדקת לפי הצורה שהכלל שומר, גם עם אותיות שימוש", () => {
    const words = ["גדרה", "בגדרה", "אתה"];
    expect(isRealWord("גדרה", words)).toBe(true);
    expect(isRealWord("הגדרה", words)).toBe(false);                                     // כך הוקלד; הכלל שומר "גדרה"
    expect(isRealWord("צולדת", words)).toBe(false);
  });
});
