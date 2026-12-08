import { describe, expect, it } from "vitest";
import { phoneQuizUrl, testingCenterUrl } from "./testingCenter";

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

describe("קישור לבדיקה בטלפון", () => {
  it("מהרשת הפרטית (.ts.net) עם השרת דרך /whisper — אותה כתובת, /whisper/lab/quiz/", () => {
    expect(phoneQuizUrl("/whisper", "yt.taild6ea03.ts.net")).toBe("/whisper/lab/quiz/");
    expect(phoneQuizUrl("/whisper/", "YT.TAILD6EA03.TS.NET")).toBe("/whisper/lab/quiz/");
  });

  it("במחשב עצמו, באתר בענן או ברשת הביתית — אין קישור (שם יש את מרכז הבדיקות הרגיל, או שאין גישה)", () => {
    expect(phoneQuizUrl("/whisper", "localhost")).toBeNull();
    expect(phoneQuizUrl("/whisper", "my-site.lovable.app")).toBeNull();
    expect(phoneQuizUrl("/whisper", "192.168.1.20")).toBeNull();
  });

  it("כתובת שרת מלאה או ריקה — אין קישור (הבדיקה עוברת רק דרך שרת האתר שבמחשב)", () => {
    expect(phoneQuizUrl("http://127.0.0.1:3000", "yt.taild6ea03.ts.net")).toBeNull();
    expect(phoneQuizUrl("https://evil.example", "yt.taild6ea03.ts.net")).toBeNull();
    expect(phoneQuizUrl("//evil.example", "yt.taild6ea03.ts.net")).toBeNull();
    expect(phoneQuizUrl("", "yt.taild6ea03.ts.net")).toBeNull();
    expect(phoneQuizUrl(null, "yt.taild6ea03.ts.net")).toBeNull();
  });
});
