import { describe, expect, it } from "vitest";
import { isWordLockedAction, lockWords, sameWords, wordKeys } from "./wordLock";

describe("נעילת מילים בפיסוק ובחלוקה לפסקאות", () => {
  it("תשובה שהוסיפה רק פיסוק נשארת כמו שהיא", () => {
    const original = "אמר רבי יוחנן מאי טעמא דרבי מאיר";
    const edited = "אמר רבי יוחנן: מאי טעמא דרבי מאיר?";
    expect(lockWords(original, edited)).toEqual({ text: edited, revertedPlaces: 0, restoredWords: 0, fallback: "none" });
  });

  it("מילה שהמודל שינה חוזרת למקור, והפיסוק שסביבה נשמר", () => {
    const original = "אמר רבי יוחנן מאי טעמא דרבי מאיר";
    const edited = "אומר רבי יוחנן: מאי טעמא דרבי מאיר?";
    const result = lockWords(original, edited);
    expect(result.text).toBe("אמר רבי יוחנן: מאי טעמא דרבי מאיר?");
    expect(result.revertedPlaces).toBe(1);
    expect(result.fallback).toBe("none");
    expect(sameWords(original, result.text)).toBe(true);
  });

  it("מילה שהמודל מחק חוזרת", () => {
    const original = "תנו רבנן שלשה דברים";
    const result = lockWords(original, "תנו רבנן, דברים.");
    expect(sameWords(original, result.text)).toBe(true);
    expect(result.restoredWords).toBe(1);
  });

  it("מילה שהמודל הוסיף נמחקת", () => {
    const original = "תנו רבנן שלשה דברים";
    const result = lockWords(original, "תנו רבנן: שלשה דברים חשובים.");
    expect(sameWords(original, result.text)).toBe(true);
    expect(result.text).not.toContain("חשובים");
  });

  it("חלוקה לפסקאות נשמרת גם כשמילה בקצה הפסקה תוקנה בחזרה", () => {
    const original = "זה סוף הנושא הראשון ועכשיו נושא שני";
    const edited = "זה סוף הנושא הראשונה.\n\nועכשיו נושא שני.";
    const result = lockWords(original, edited);
    expect(sameWords(original, result.text)).toBe(true);
    expect(result.text).toContain("\n\n");
  });

  it("החלפת גרשיים רגילים בגרשיים עבריים אינה שינוי מילה", () => {
    const original = 'כתב הרמב"ם ורש"י';
    const edited = "כתב הרמב״ם ורש״י.";
    expect(lockWords(original, edited).revertedPlaces).toBe(0);
  });

  it("נקודה שנכנסה לתוך ראשי תיבות נחשבת שינוי מילה, והמקור חוזר", () => {
    const original = 'כתב הרמב"ם כך';
    const result = lockWords(original, "כתב הרמב.ם כך.");
    expect(result.revertedPlaces).toBe(1);
    expect(sameWords(original, result.text)).toBe(true);
  });

  it("הבדיקה מסוגלת להיכשל: מילה אחת שונה מתגלה", () => {
    expect(sameWords("הוא אמר", "היא אמר")).toBe(false);
    expect(sameWords("הוא אמר", "הוא, אמר.")).toBe(true);
    expect(wordKeys("הוא - אמר")).toHaveLength(2);
  });

  it("טקסט ארוך: שינוי אחד באמצע חוזר, וכל השאר נשאר מהתשובה", () => {
    const words = Array.from({ length: 3000 }, (_, index) => `מילה${index}`);
    const original = words.join(" ");
    const editedWords = words.map((word, index) => (index % 20 === 19 ? `${word}.` : word));
    editedWords[1500] = "שונה.";
    const result = lockWords(original, editedWords.join(" "));
    expect(result.fallback).toBe("none");
    expect(result.revertedPlaces).toBe(1);
    expect(sameWords(original, result.text)).toBe(true);
    expect(result.text).toContain("מילה19.");
  });

  it("רק פיסוק וחלוקה לפסקאות נעולים; תיקון וחלוקה יחד משנה מילים בכוונה", () => {
    expect(isWordLockedAction("punctuation")).toBe(true);
    expect(isWordLockedAction("paragraphs")).toBe(true);
    expect(isWordLockedAction("split_paragraphs")).toBe(true);
    expect(isWordLockedAction("fix_and_split")).toBe(false);
    expect(isWordLockedAction("improve")).toBe(false);
    expect(isWordLockedAction(undefined)).toBe(false);
  });
});
