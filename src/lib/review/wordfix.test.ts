import { describe, expect, it } from "vitest";
import { contextFixesInPlace, mergeFixes, moveFixes, piecesText, refSpan } from "./wordfix";

const w = (s: string) => s.split(" ").filter(Boolean);
const merged = (place: string, fixes: Record<number, string>, target: string) => piecesText(mergeFixes(w(place), fixes, w(target)));

describe("מילים שנקבעו במקום המודגש גוברות על הנוסח שנבחר (09.12.2026)", () => {
  it("בלי מילים שנקבעו: הנוסח שנבחר נשאר כמו שהוא", () => {
    expect(merged("נת ברנת צדיקי", {}, "נותן טעם בר נותן טעם")).toBe("נותן טעם בר נותן טעם");
  });

  it("אותו נוסח: המילה שנקבעה מחליפה את המילה שבמקומה, והשאר נשאר", () => {
    expect(merged("ויש מחמירים בכיסוי דאפילו בשביל", { 2: "בבישול" }, "ויש מחמירים בכיסוי דאפילו בשביל")).toBe("ויש מחמירים בבישול דאפילו בשביל");
    expect(merged("ויש מחמירים בכיסוי", { 1: "" }, "ויש מחמירים בכיסוי")).toBe("ויש בכיסוי");               // "לא נאמרה"
  });

  it("נוסח של מתמלל אחר: המילים שנקבעו שלי, שאר המילים שלו — גם כשהוא כתב שם אחרת", () => {
    // קבעתי "בבישול" במקום "בכיסוי"; המתמלל האחר כתב "בכסוי" ובסוף "דאף על פי"
    expect(merged("ויש מחמירים בכיסוי דאפילו בשביל", { 2: "בבישול" }, "ויש מחמירים בכסוי דאף על פי")).toBe("ויש מחמירים בבישול דאף על פי");
    // מילה שהמתמלל האחר כתב כמוני, וקבעתי אותה אחרת
    expect(merged("אמר רבא הלכה", { 1: "רבה" }, "אמר רבא הילכתא כוותיה")).toBe("אמר רבה הילכתא כוותיה");
  });

  it("מילה שאושרה כמו שהיא נקבעת: היא נכנסת גם כשהמתמלל האחר כתב אחרת", () => {
    const pieces = mergeFixes(w("זה נקרא נת ברנת"), { 2: "נת" }, w("זה נקרא נותן ברנת"));
    expect(piecesText(pieces)).toBe("זה נקרא נת ברנת");
    expect(pieces.map(p => p.fixed)).toEqual([false, false, true, false]);
  });

  it("קטע שבו הנוסחים באורך שונה: המילה שנקבעה מחליפה את המילה שמולה, ושאר המילים של המתמלל נשארות", () => {
    expect(merged("שמו את הגדרה על האש", { 2: "הקדירה" }, "שמו את הקדרה הגדולה על האש")).toBe("שמו את הקדירה הגדולה על האש");
    expect(merged("על האש הגדולה מאוד", { 3: "ממש" }, "על האש הזאת")).toBe("על האש ממש");
  });

  it("מילה שנקבעה במקום שהמתמלל האחר דילג עליו נכנסת; מילה ש\"לא נאמרה\" לא נכנסת", () => {
    expect(merged("אמר לו רבי יוחנן", { 1: "ליה" }, "אמר רבי יוחנן")).toBe("אמר ליה רבי יוחנן");
    expect(merged("אמר לו רבי יוחנן", { 1: "" }, "אמר רבי יוחנן")).toBe("אמר רבי יוחנן");
  });

  it("הפיסוק שצמוד למילה שהוחלפה נשמר, אלא אם המשתמש כתב פיסוק משלו", () => {
    expect(merged("נקרא נת ברנת. צדיקי", { 2: "ברנ\"ט" }, "נקרא נת ברנת. צדיקי")).toBe("נקרא נת ברנ\"ט. צדיקי");
    expect(merged("נקרא נת ברנת. צדיקי", { 2: "ברנט," }, "נקרא נת ברנת. צדיקי")).toBe("נקרא נת ברנט, צדיקי");
  });

  it("כמה מילים שנקבעו בבת אחת", () => {
    expect(merged("נת ברנת צדיקי סילביית הרמוא", { 2: "", 3: "שולחן" }, "נת ברנת צדיקי סילביית הרמוא")).toBe("נת ברנת שולחן הרמוא");
    expect(merged("נת ברנת צדיקי סילביית הרמוא", { 0: "נותן", 4: "הרמ\"א" }, "נת בר נת ציטט הרמא")).toBe("נותן בר נת ציטט הרמ\"א");
  });
});

describe("מילה שתוקנה מההקשר של שאלה אחרת (10.12.2026)", () => {
  it("מוצגת מתוקנת במקום המודגש של השאלה שהיא שייכת אליה — באותו חישוב כמו במחשב", () => {
    // שאלה א על מילה 30; שאלה ב על מילים 32–33. תיקון של המילה השנייה אחרי א (d=2) הוא מילה 32 — הראשונה של ב
    expect(contextFixesInPlace("r:32-34", [{ placeKey: "r:30-31", side: "after", d: 2, text: "מתוקנת" }])).toEqual({ 0: "מתוקנת" });
    // לפני: d=1 לפני שאלה על 35 הוא מילה 34 — מחוץ ל-32–33
    expect(contextFixesInPlace("r:32-34", [{ placeKey: "r:35-36", side: "before", d: 1, text: "x" }])).toEqual({});
    expect(contextFixesInPlace("r:32-34", [{ placeKey: "r:35-36", side: "before", d: 2, text: "y" }])).toEqual({ 1: "y" });
    // שאלה עם סיומת, שאלת שמיעה, והשאלה עצמה — לא משנים
    expect(contextFixesInPlace("r:32-34~2", [{ placeKey: "r:30-31~1", side: "after", d: 2, text: "z" }])).toEqual({ 0: "z" });
    expect(contextFixesInPlace("s:5", [{ placeKey: "r:30-31", side: "after", d: 2, text: "z" }])).toEqual({});
    expect(contextFixesInPlace("r:32-34", [{ placeKey: "r:32-34", side: "after", d: 1, text: "z" }])).toEqual({});
    expect(refSpan("r:7-9~x")).toEqual([7, 9]);
    expect(refSpan("s:3")).toBeNull();
  });
});


describe("מילים שנקבעו נשארות על המילה הנכונה גם אחרי שבוחרים נוסח ומתקנים עוד (10.12.2026, נמצא במכשיר המדומה)", () => {
  const P = "ויש מחמירים בכיסוי דאפילו בשביל", R2 = "ויש מחמירים בכסוי דאף על פי";
  it("העיגון החדש נותן בדיוק אותו טקסט שנשמר", () => {
    const cases: [string, Record<number, string>, string][] = [
      [P, { 2: "בבישול" }, R2], [P, { 1: "", 2: "בבישול" }, R2], [P, { 0: "ויש", 4: "" }, R2], [P, { 2: "שתי מילים" }, R2],
      ["אחת שתיים שלוש", { 1: "שניים" }, "אחת שלוש"],                 // הנוסח לא כתב שם כלום: המילה נכנסת
      ["אחת שתיים, שלוש", { 1: "שניים" }, "אחת שתים, שלוש"],          // הפיסוק של המילה שהוחלפה נשמר
    ];
    for (const [place, fixes, target] of cases) {
      const m = moveFixes(w(place), fixes, w(target));
      expect(piecesText(mergeFixes(m.base, m.fixes, m.base))).toBe(merged(place, fixes, target));
    }
  });
  it("המקרה שנמצא: קובעים מילה, בוחרים נוסח אחר, מוחקים שם מילה — ובנוסח הראשון המילה הקבועה עדיין מחליפה את המילה שלה", () => {
    const chosen = moveFixes(w(P), { 2: "בבישול" }, w(R2));           // נבחר הנוסח השני, עם המילה שנקבעה
    expect(chosen.base).toEqual(w(R2));                               // העיגון הוא על המילים של הנוסח עצמו, לפני התיקון
    expect(chosen.fixes).toEqual({ 2: "בבישול" });
    const fixes = { ...chosen.fixes, 1: "" };                         // "מחמירים" לא נאמרה
    expect(piecesText(mergeFixes(chosen.base, fixes, chosen.base))).toBe("ויש בבישול דאף על פי");
    expect(piecesText(mergeFixes(chosen.base, fixes, w(P)))).toBe("ויש בבישול דאפילו בשביל");   // ולא "ויש בבישול בכיסוי דאפילו בשביל"
    expect(piecesText(mergeFixes(chosen.base, fixes, w(R2)))).toBe("ויש בבישול דאף על פי");
  });
  it("מילה שסומנה 'לא נאמרה' זוכרת איזו מילה היא מחקה גם אחרי מעבר לנוסח אחר", () => {
    const m = moveFixes(w(P), { 1: "" }, w(R2));
    expect(m.fixes).toEqual({ 1: "" });
    expect(piecesText(mergeFixes(m.base, m.fixes, w(P)))).toBe("ויש בכיסוי דאפילו בשביל");
  });
  it("בלי מילים שנקבעו — הנוסח כמו שהוא, בלי עיגון", () => {
    expect(moveFixes(w(P), {}, w(R2))).toEqual({ base: w(R2), fixes: {} });
  });
});

describe("מילה שנכנסה למקום שבו הנוסח לא כתב כלום (ביקורת 10.12.2026)", () => {
  it("ביטול התיקון מוריד אותה — ולא משאיר אותה בתשובה", () => {
    const m = moveFixes(w("ויש מחמירים בכיסוי"), { 2: "בבישול" }, w("ויש מחמירים"));
    expect(piecesText(mergeFixes(m.base, m.fixes, m.base))).toBe("ויש מחמירים בבישול");
    expect(piecesText(mergeFixes(m.base, {}, m.base))).toBe("ויש מחמירים");
  });
});
