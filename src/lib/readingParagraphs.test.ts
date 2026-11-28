import { describe, it, expect } from "vitest";
import { buildReadingParagraphs, filterParagraphs, type ReadingSegment } from "./readingParagraphs";

const seg = (speaker: string, start: number, end: number, text: string): ReadingSegment =>
  ({ speaker_label: speaker, start, end, text });

describe("בניית פסקאות קריאה", () => {
  it("קטעים רצופים של אותו דובר הופכים לפסקה אחת", () => {
    const out = buildReadingParagraphs([
      seg("א", 0, 1, "אז זה הנידון,"),
      seg("א", 1.1, 2, "וזה חוצץ,"),
      seg("א", 2.1, 3, "אבל יש הבדל."),
    ]);
    expect(out).toHaveLength(1);
    expect(out[0]).toEqual({ speaker: "א", start: 0, end: 3, text: "אז זה הנידון, וזה חוצץ, אבל יש הבדל." });
  });

  it("החלפת דובר פותחת פסקה חדשה", () => {
    const out = buildReadingParagraphs([
      seg("א", 0, 1, "שאלה?"),
      seg("ב", 1, 2, "תשובה."),
      seg("א", 2, 3, "הבנתי."),
    ]);
    expect(out.map((p) => p.speaker)).toEqual(["א", "ב", "א"]);
  });

  it("הפסקה ארוכה פותחת פסקה חדשה גם אצל אותו דובר", () => {
    const out = buildReadingParagraphs([
      seg("א", 0, 1, "לפני ההפסקה."),
      seg("א", 10, 11, "אחרי ההפסקה."),
    ]);
    expect(out).toHaveLength(2);
    expect(out[1].start).toBe(10);
  });

  it("פסקה ארוכה מדי נסגרת בסוף משפט, ולא באמצעו", () => {
    const long = "מילה ".repeat(30).trim();          // כ-150 תווים, בלי סוף משפט
    const out = buildReadingParagraphs([
      seg("א", 0, 1, long),
      seg("א", 1, 2, long),
      seg("א", 2, 3, `${long}.`),                     // כאן נגמר המשפט, ועברנו את האורך
      seg("א", 3, 4, "משפט חדש."),
    ], { maxChars: 300 });
    expect(out).toHaveLength(2);
    expect(out[0].text.endsWith(".")).toBe(true);
    expect(out[1].text).toBe("משפט חדש.");
  });

  it("קטע ריק אינו יוצר פסקה", () => {
    expect(buildReadingParagraphs([seg("א", 0, 1, "  "), seg("א", 1, 2, "טקסט.")])).toHaveLength(1);
    expect(buildReadingParagraphs([])).toEqual([]);
  });

  it("אינו משנה את הקטעים המקוריים", () => {
    const input = [seg("א", 0, 1, "אחת"), seg("א", 1, 2, "שתיים")];
    buildReadingParagraphs(input);
    expect(input[0].text).toBe("אחת");
  });
});

describe("סינון הפסקאות", () => {
  const paragraphs = buildReadingParagraphs([
    seg("א", 0, 1, "דין טומאת אוהל."),
    seg("ב", 1, 2, "ומה עם בניין?"),
    seg("א", 20, 21, "בבניין זה תלוי בדלת."),
  ]);

  /* הסיבה שמסננים אחרי בניית הפסקאות: שתי אמירות של א' בהפרש של 20 שניות
     נשארות שתי פסקאות, גם כשמסתירים את ב'. */
  it("הסתרת דובר אינה מדביקה פסקאות רחוקות של דובר אחר", () => {
    const only = filterParagraphs(paragraphs, (speaker) => speaker === "א");
    expect(only).toHaveLength(2);
    expect(only[0].text).toBe("דין טומאת אוהל.");
  });

  it("חיפוש מסנן לפי הטקסט", () => {
    expect(filterParagraphs(paragraphs, () => true, "בניין")).toHaveLength(2);
    expect(filterParagraphs(paragraphs, () => true, "אוהל")).toHaveLength(1);
  });

  it("חיפוש ריק אינו מסנן", () => {
    expect(filterParagraphs(paragraphs, () => true, "  ")).toHaveLength(3);
  });

  it("דובר וחיפוש יחד", () => {
    expect(filterParagraphs(paragraphs, (speaker) => speaker === "ב", "בניין")).toHaveLength(1);
  });
});
