import { describe, expect, it } from "vitest";
import { marginsInClip, placeInClip, playWindow } from "./clipWindow";

// אותם מקרים כמו test_place_in_clip_matches_phone_math ב-scripts/lab/test_cloud_review_sync.py
describe("placeInClip", () => {
  it("המקום בתוך הקטע, עם 1.5 שניות לכל צד", () => {
    expect(placeInClip(10, 12, 8.5, 13.5)).toEqual([1.5, 3.5]);
  });
  it("מקום בתחילת ההקלטה (הקטע מתחיל ב-0)", () => {
    expect(placeInClip(0.4, 1.0, 0, 2.5)).toEqual([0.4, 1]);
  });
  it("בלי זמן — אין חלון", () => {
    expect(placeInClip(null, 1, 0, 2)).toBeNull();
    expect(placeInClip(1, 2, null, 2)).toBeNull();
  });
  it("לא יוצא מגבולות הקטע", () => {
    expect(placeInClip(5, 80, 3.5, 43.5)).toEqual([1.5, 40]);
  });
});

describe("playWindow", () => {
  const clip = { t0: 10, t1: 12, clip_t0: 8.5, clip_t1: 13.5, hasClip: true };
  it("מוסיף לפני ואחרי, אבל לא מעבר לקטע", () => {
    expect(playWindow(clip, 1, 0.5)).toEqual([0.5, 4]);
    expect(playWindow(clip, 5, 5)).toEqual([0, 5]);
  });
  it("בלי קטע (מצב ניסיון) — זמן מוחלט בהקלטה המלאה", () => {
    expect(playWindow({ ...clip, hasClip: false }, 2, 1)).toEqual([8, 13]);
    expect(playWindow({ t0: 0.5, t1: null, clip_t0: null, clip_t1: null, hasClip: false }, 2, 0)).toEqual([0, 2.5]);
  });
  it("כמה אפשר להוסיף בתוך הקטע", () => {
    expect(marginsInClip(clip)).toEqual({ before: 1.5, after: 1.5 });
  });
});
