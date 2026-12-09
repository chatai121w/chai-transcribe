import { describe, expect, it } from "vitest";
import { counts, expand, fixKeyOf, isFix, settled, type RawChunk } from "./fulltext";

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
    expect(counts(expand(CHUNKS, "zil/one"))).toEqual({ fixed: 3, open: 1, words: 11 });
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
