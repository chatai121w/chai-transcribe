import { describe, it, expect } from "vitest";
import { shouldFollowMainEditorText } from "./aiEditorSourceSync";

describe("מתי תיבת הטקסט בעורך הבינה המלאכותית מקבלת את טקסט העורך הראשי", () => {
  it("כשהטקסט בעורך הראשי השתנה והתיבה לא נערכה — מעתיקים", () => {
    expect(shouldFollowMainEditorText("ישן", "חדש", false)).toBe(true);
  });

  it("כשהתיבה נערכה ידנית — לא דורסים את העריכה גם אם העורך הראשי השתנה", () => {
    expect(shouldFollowMainEditorText("ישן", "חדש", true)).toBe(false);
  });

  it("כשרק הסימון 'נערך ידנית' כבה (למשל אחרי טעינה מחדש של גרסה) — לא דורסים את הגרסה שנטענה", () => {
    expect(shouldFollowMainEditorText("אותו טקסט", "אותו טקסט", false)).toBe(false);
  });
});
