import { describe, expect, it } from "vitest";
import { testingCenterUrl } from "./testingCenter";

describe("קישור למרכז הבדיקות", () => {
  it("כתובת מקומית — קישור ל-/lab/ באותו שרת", () => {
    expect(testingCenterUrl("http://127.0.0.1:3000")).toBe("http://127.0.0.1:3000/lab/");
    expect(testingCenterUrl("http://localhost:3000/")).toBe("http://localhost:3000/lab/");
  });

  it("כתובת שאינה מקומית (רשת, ענן) — אין קישור, כי השרת מגיש את מרכז הבדיקות רק למחשב עצמו", () => {
    expect(testingCenterUrl("http://192.168.1.20:3000")).toBeNull();
    expect(testingCenterUrl("https://example.trycloudflare.com")).toBeNull();
  });

  it("כתובת יחסית (/whisper): במחשב — ישירות לשרת; מהטלפון ברשת הפרטית — אין קישור", () => {
    expect(testingCenterUrl("/whisper", "localhost")).toBe("http://127.0.0.1:3000/lab/");
    expect(testingCenterUrl("/whisper", "127.0.0.1", "http://127.0.0.1:3005")).toBe("http://127.0.0.1:3005/lab/");
    expect(testingCenterUrl("/whisper", "my-pc.tail1234.ts.net")).toBeNull();
  });

  it("כתובת ריקה או שבורה — אין קישור", () => {
    expect(testingCenterUrl("")).toBeNull();
    expect(testingCenterUrl(null)).toBeNull();
    expect(testingCenterUrl("לא כתובת")).toBeNull();
  });
});
