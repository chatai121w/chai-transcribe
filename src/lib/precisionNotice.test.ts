import { describe, expect, it } from "vitest";
import { precisionNotice } from "./precisionNotice";

describe("הודעה על תמלול בדיוק נמוך מהרגיל", () => {
  it("אין הודעה כשהתמלול רץ כמו שהתבקש", () => {
    expect(precisionNotice(null)).toBeNull();
    expect(precisionNotice(undefined)).toBeNull();
    expect(precisionNotice({})).toBeNull();
  });

  it("אומרת בעברית שהתמלול רץ על המעבד, ומה לעשות", () => {
    const text = precisionNotice({ reason: "ran-on-processor", device: "cpu" });
    expect(text).toContain("על המעבד");
    expect(text).toContain("לתמלל שוב");
    expect(text).not.toMatch(/[A-Za-z]/);
  });

  it("אומרת בעברית שהתמלול רץ בדיוק חישוב נמוך", () => {
    const text = precisionNotice({ reason: "lower-precision", requested: "float16", actual: "int8_float32" });
    expect(text).toContain("בדיוק חישוב נמוך");
    expect(text).not.toMatch(/[A-Za-z]/);
  });

  it("סיבה שאינה מוכרת אינה מייצרת הודעה מטעה", () => {
    expect(precisionNotice({ reason: "something-new" })).toBeNull();
  });
});
