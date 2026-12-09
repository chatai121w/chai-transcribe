import { describe, expect, it } from "vitest";
import { addedWords, audioPiece, baseKey, counts, expand, fixKeyOf, fixRuns, isFix, isLooseWord, looseRun, settled, staleSpots, type LocalFixes, type RawChunk } from "./fulltext";

const CHUNKS: RawChunk[] = [
  { key: "0", t0: 0.5, u: ["שמו", "את", ["הקדירה", "הגדירה", "h", "", 1], "על", ["האש הגדולה", "אש", "f", "c1", 1], "ואז"] },
  { key: "6", t0: 9, u: [["בן", "בן", "c", "c2", 1], ["יומו לא", "יומו לא", "o", "", 2], ["סולדת", "צולדת", "r", "", 1], "בו"] },
];

describe("התמלול המלא: פריסת הקטעים ליחידות, ותיקונים שנעשו בטלפון (09.12.2026)", () => {
  it("כל יחידה יודעת את המקום שלה בסרגל, מה היה כתוב, ומה לשלוח למחשב", () => {
    const [a, b] = expand(CHUNKS, "zil/one");
    expect(a.units.map(u => [u.s, u.e, u.text, u.kind])).toEqual([[0, 1, "שמו", ""], [1, 2, "את", ""], [2, 3, "הקדירה", "h"], [3, 4, "על", ""], [4, 5, "האש הגדולה", "f"], [5, 6, "ואז", ""]]);
    expect(a.units[2]).toMatchObject({ was: "הגדירה", base: "הקדירה" });           // הוכרע בשמיעה: בסרגל כתובה ההכרעה
    expect(a.units[4]).toMatchObject({ was: "אש", base: "אש", id: "c1" });          // תוקן ביד: בסרגל המקורי כתוב "אש"
    expect(b.units.map(u => [u.s, u.e, u.kind])).toEqual([[6, 7, "c"], [7, 9, "o"], [9, 10, "r"], [10, 11, ""]]);   // יחידה של שתי מילים מקדמת בשתיים
    expect(b.units[2]).toMatchObject({ text: "סולדת", was: "צולדת", base: "צולדת" });
    expect(b.t0).toBe(9);
  });

  it("סופרים תיקונים, מקומות פתוחים ומילים", () => {
    expect(counts(expand(CHUNKS, "zil/one"))).toEqual({ fixed: 3, open: 1, words: 11, hints: 0 });
    expect(expand(CHUNKS, "zil/one").flatMap(c => c.units).filter(isFix).map(u => u.text)).toEqual(["הקדירה", "האש הגדולה", "סולדת"]);
  });

  it("תיקון שנעשה בטלפון מוצג מיד, מסומן כמחכה למחשב, ורק בהקלטה שלו", () => {
    const local = { [fixKeyOf("zil/one", 3)]: { text: "מעל", opId: "op1" }, [fixKeyOf("zil/other", 0)]: { text: "אחר", opId: "op2" } };
    const [a] = expand(CHUNKS, "zil/one", local);
    expect(a.units[3]).toMatchObject({ text: "מעל", kind: "p", was: "על", base: "על" });
    expect(a.units[0].text).toBe("שמו");
  });

  it("תיקון על מקום שכבר תוקן מחליף אותו; החזרה למקור מציגה את המילה המקורית", () => {
    const [a] = expand(CHUNKS, "zil/one", { [fixKeyOf("zil/one", 4)]: { text: "האש", opId: "op3" } });
    expect(a.units[4]).toMatchObject({ text: "האש", kind: "p", was: "אש", base: "אש" });
    const [r] = expand(CHUNKS, "zil/one", { [fixKeyOf("zil/one", 4)]: { text: "", opId: "op4", restore: true } });
    expect(r.units[4]).toMatchObject({ text: "אש", kind: "" });
  });

  it("תיקון מקומי שהמחשב כבר החיל יורד מהרשימה המקומית", () => {
    const local = {
      [fixKeyOf("zil/one", 4)]: { text: "האש הגדולה", opId: "a" },                  // המחשב כבר מציג אותו טקסט
      [fixKeyOf("zil/one", 3)]: { text: "מעל", opId: "b" },                         // עוד לא הוחל
      [fixKeyOf("zil/one", 5)]: { text: "", opId: "c", restore: true },             // הוחזר למקור, והמקום רגיל
      [fixKeyOf("zil/one", 99)]: { text: "x", opId: "d" },                          // המקום כבר לא בטקסט
    };
    expect(settled(CHUNKS, "zil/one", local).sort()).toEqual([fixKeyOf("zil/one", 4), fixKeyOf("zil/one", 5), fixKeyOf("zil/one", 99)].sort());
  });
});

describe("תשובה על מקום שעוד לא הוכרע, מתוך התמלול המלא (09.12.2026)", () => {
  const OPEN: RawChunk[] = [{ key: "0", t0: 1, u: ["אמר", ["מורהר להלז", "מורהר להלז", "o", "s:12", 2], "סוף"] }];
  it("המקום הפתוח הוא יחידה אחת עם המזהה של המקום בתור; תשובה מקומית מוצגת מיד כ'מחכה'", () => {
    const [c] = expand(OPEN, "zil/one");
    expect(c.units[1]).toMatchObject({ s: 1, e: 3, text: "מורהר להלז", kind: "o", id: "s:12" });
    expect(counts([c]).open).toBe(1);
    const local: LocalFixes = { [fixKeyOf("zil/one", 1)]: { text: 'מהר"ל', opId: "a1", spot: { itemId: "row-1", at: 1000 } } };
    const [d] = expand(OPEN, "zil/one", local);
    expect(d.units[1]).toMatchObject({ s: 1, e: 3, text: 'מהר"ל', kind: "p", was: "מורהר להלז" });
    expect(d.units[2].s).toBe(3);                                                   // שאר המילים לא זזות
  });
  it("הסימון המקומי יורד כשהמחשב הכריע את המקום, ולא לפני כן", () => {
    const local: LocalFixes = { [fixKeyOf("zil/one", 1)]: { text: 'מהר"ל', opId: "a1", spot: { itemId: "row-1", at: 1000 } } };
    expect(settled(OPEN, "zil/one", local)).toEqual([]);                             // עדיין פתוח במחשב
    const decided: RawChunk[] = [{ key: "0", t0: 1, u: ["אמר", ['מהר"ל', "מורהר להלז", "h", "", 1], "סוף"] }];
    expect(settled(decided, "zil/one", local)).toEqual([fixKeyOf("zil/one", 1)]);
  });
  it("תשובה שלא נקלטה: אחרי חצי שעה, כשהמקום עדיין פתוח ואין מה שמחכה לשליחה — הסימון יורד", () => {
    const k = fixKeyOf("zil/one", 1);
    const local: LocalFixes = { [k]: { text: "x", opId: "a1", spot: { itemId: "row-1", at: 0 } }, other: { text: "y", opId: "b" } };
    const min = 60 * 1000;
    expect(staleSpots(local, new Set(["row-1"]), new Set(), 10 * min)).toEqual([]);            // עוד מוקדם
    expect(staleSpots(local, new Set(["row-1"]), new Set(["row-1"]), 40 * min)).toEqual([]);   // עוד מחכה לשליחה
    expect(staleSpots(local, new Set(), new Set(), 40 * min)).toEqual([]);                     // המקום כבר לא פתוח: נקלט
    expect(staleSpots(local, new Set(["row-1"]), new Set(), 40 * min)).toEqual([k]);
  });
  it("כשכלל של 'אחוזים גבוהים' מציע מילה באותו מקום, תשובה והחזרה למקור עדיין יורדות", () => {
    const hinted: RawChunk[] = [{ key: "0", t0: 1, u: ["אמר", ["צוללת", "צוללת", "s", "סולדת", 1], "סוף"] }];
    expect(settled(hinted, "zil/one", { [fixKeyOf("zil/one", 1)]: { text: "x", opId: "a", spot: { itemId: "r", at: 0 } } })).toEqual([fixKeyOf("zil/one", 1)]);
    expect(settled(hinted, "zil/one", { [fixKeyOf("zil/one", 1)]: { text: "", opId: "a", restore: true } })).toEqual([fixKeyOf("zil/one", 1)]);
    expect(settled(hinted, "zil/one", { [fixKeyOf("zil/one", 1)]: { text: "צוללת", opId: "a", confirm: true } })).toEqual([]);      // אישור: מחכה שהמחשב יסמן
  });
  it("מפתח המקום בלי הסיומת של שורה חדשה בענן", () => {
    expect(baseKey("s:12~ab12")).toBe("s:12");
    expect(baseKey("s:12")).toBe("s:12");
  });
});

describe("מילים של מקום פתוח שכבר אינו בתור: מתקנים או מאשרים מילה מילה (09.12.2026)", () => {
  // מקום 22: "מובהר [להלן] ברמו וגם" — המילה השנייה כבר תוקנה, והשאר פתוחות. מקום 23 מיד אחריו.
  const LIMBO: RawChunk[] = [{ key: "10", t0: 5, u: ["אמר", ["מובהר", "מובהר", "o", "w:22", 1], ["להלן", "להלום", "f", "c9", 1],
    ["ברמו", "ברמו", "o", "w:22", 1], ["וגם", "וגם", "o", "w:22", 1], ["חומה", "חומה", "o", "w:23", 1], "סוף"] }];
  it("מזהים אותן, והרצף הוא רק מילים צמודות מאותו מקום", () => {
    const chunks = expand(LIMBO, "zil/one");
    const [, a, fixed, b, c, d] = chunks[0].units;
    expect([a, fixed, b, d].map(isLooseWord)).toEqual([true, false, true, true]);
    expect(looseRun(chunks, a).map(p => p.map(u => u.text))).toEqual([["מובהר"]]);            // התיקון שבאמצע עוצר את הרצף
    expect(looseRun(chunks, c).map(p => p.map(u => u.text))).toEqual([["ברמו", "וגם"]]);       // מקום 23 לא נכלל
    expect(looseRun(chunks, fixed)).toEqual([]);
    expect(looseRun(chunks, b, 1).map(p => p.map(u => u.text))).toEqual([["ברמו"], ["וגם"]]);   // חלקים של עד max מילים
  });
  it("אישור מקומי מוצג כ'מחכה', יוצא מהרצף, ויורד כשהמחשב אישר", () => {
    const local: LocalFixes = { [fixKeyOf("zil/one", 13)]: { text: "ברמו", opId: "k1", confirm: true } };
    const chunks = expand(LIMBO, "zil/one", local);
    expect(chunks[0].units[3]).toMatchObject({ text: "ברמו", kind: "p" });
    expect(looseRun(chunks, chunks[0].units[4]).flat().map(u => u.text)).toEqual(["וגם"]);
    expect(settled(LIMBO, "zil/one", local)).toEqual([]);
    const done: RawChunk[] = [{ key: "10", t0: 5, u: ["אמר", "מובהר", "להלן", ["ברמו", "ברמו", "c", "c10", 1], "וגם", "חומה", "סוף"] }];
    expect(settled(done, "zil/one", local)).toEqual([fixKeyOf("zil/one", 13)]);
  });
});

describe("השמעה של כל מילה, ו'רק תיקונים' (09.12.2026, 20:50)", () => {
  const TIMED: RawChunk[] = [
    { key: "0", t0: 10, u: ["א", ["ב ג", "ב ג", "o", "s:1", 2], "ד"], t: [10, 10.6, 12] },
    { key: "4", t0: 301.5, u: ["ה", "ו"], t: [301.5, null] },
  ];
  it("כל יחידה יודעת מתי היא נאמרת ועד מתי (עד היחידה הבאה, או עד הקטע הבא)", () => {
    const [a, b] = expand(TIMED, "zil/one");
    expect(a.units.map(u => [u.t, u.t1])).toEqual([[10, 10.6], [10.6, 12], [12, 301.5]]);
    expect(b.units.map(u => [u.t, u.t1])).toEqual([[301.5, 303], [undefined, undefined]]);
    expect(expand([{ key: "0", t0: 1, u: ["א"] }], "zil/one")[0].units[0].t).toBeUndefined();          // טקסט ישן, בלי זמנים
  });
  it("השמע המלא: קטעים של חמש דקות עם חפיפה; במצב ניסיון קובץ אחד", () => {
    const cloud = { path: "u/z/l/full-9", seg: 300, pad: 15, duration: 2040 };
    expect(audioPiece(cloud, 10)).toEqual({ path: "u/z/l/full-9/0.ogg", start: 0, end: 315 });
    expect(audioPiece(cloud, 301.5)).toEqual({ path: "u/z/l/full-9/1.ogg", start: 285, end: 615 });
    expect(audioPiece(cloud, 2039)).toEqual({ path: "u/z/l/full-9/6.ogg", start: 1785, end: 2040 });
    expect(audioPiece(cloud, 9999).path).toBe("u/z/l/full-9/6.ogg");                                   // אחרי הסוף: הקטע האחרון
    expect(audioPiece({ url: "http://x/a.mp3" }, 77)).toEqual({ url: "http://x/a.mp3", start: 0, end: null });
  });
  it("'רק תיקונים': רק התיקונים עצמם, עם שלוש מילים מכל צד; תיקונים קרובים מתחברים", () => {
    const words = Array.from({ length: 30 }, (_, i) => `מ${i}`) as (string | [string, string, string, string, number])[];
    words[5] = ["תוקן5", "היה5", "f", "c1", 1]; words[7] = ["תוקן7", "היה7", "h", "", 1]; words[25] = ["תוקן25", "היה25", "r", "", 1];
    const [c] = expand([{ key: "0", t0: 0, u: words }], "zil/one");
    const runs = fixRuns(c.units);
    expect(runs.map(r => [r[0].s, r[r.length - 1].s])).toEqual([[2, 10], [22, 28]]);
    expect(fixRuns(expand([{ key: "0", t0: 0, u: ["א", "ב"] }], "zil/one")[0].units)).toEqual([]);      // אין תיקונים: אין מה להציג
  });
});

describe("מילים שנוספו לטקסט מסומנות בנפרד (09.12.2026, 21:54)", () => {
  it("מזהה מה נוסף לפני המילה, אחריה, או משני הצדדים; תיקון רגיל אינו הוספה", () => {
    expect(addedWords({ kind: "p", text: "כן. אנחנו למדנו", was: "כן." })).toEqual({ before: "", same: "כן.", after: "אנחנו למדנו" });
    expect(addedWords({ kind: "f", text: "קם ואמר", was: "ואמר" })).toEqual({ before: "קם", same: "ואמר", after: "" });
    expect(addedWords({ kind: "f", text: "קם ואמר לו", was: "ואמר" })).toEqual({ before: "קם", same: "ואמר", after: "לו" });
    expect(addedWords({ kind: "f", text: "הקדירה", was: "גדירה" })).toBeNull();
    expect(addedWords({ kind: "f", text: "כן.", was: "כן." })).toBeNull();
    expect(addedWords({ kind: "h", text: "כן. עוד", was: "כן." })).toBeNull();              // רק תיקון יד
  });
  it("אחרי הוספה מהטלפון, ואחרי שהמחשב קלט אותה — אותה תוצאה", () => {
    const raw: RawChunk[] = [{ key: "0", t0: 1, u: ["כיסוי,", "כן.", "אנחנו"] }];
    const local: LocalFixes = { [fixKeyOf("zil/one", 1)]: { text: "כן. המילה שחסרה", opId: "a" } };
    expect(addedWords(expand(raw, "zil/one", local)[0].units[1])).toEqual({ before: "", same: "כן.", after: "המילה שחסרה" });
    const synced: RawChunk[] = [{ key: "0", t0: 1, u: ["כיסוי,", ["כן. המילה שחסרה", "כן.", "f", "c1", 1], "אנחנו"] }];
    expect(addedWords(expand(synced, "zil/one")[0].units[1])).toEqual({ before: "", same: "כן.", after: "המילה שחסרה" });
  });
});
