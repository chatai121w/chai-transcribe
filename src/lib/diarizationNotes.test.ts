import { describe, it, expect } from "vitest";
import { isSilenceGapMethod, usedSpeakerModel, methodLabel, localModeNote } from "./diarizationNotes";

describe("זיהוי השיטה שבה זוהו הדוברים", () => {
  it("מודל דוברים אמיתי", () => {
    expect(usedSpeakerModel("pyannote")).toBe(true);
    expect(usedSpeakerModel("whisperx+pyannote")).toBe(true);
    expect(isSilenceGapMethod("pyannote")).toBe(false);
  });

  it("הפסקות שקט בלבד", () => {
    expect(isSilenceGapMethod("silence-gap")).toBe(true);
    expect(usedSpeakerModel("silence-gap")).toBe(false);
    expect(isSilenceGapMethod("whisperx+silence-gap")).toBe(true);
    expect(usedSpeakerModel("whisperx+silence-gap")).toBe(false);
  });

  it("בלי שיטה — שום דבר אינו נכון", () => {
    expect(isSilenceGapMethod(undefined)).toBe(false);
    expect(usedSpeakerModel(null)).toBe(false);
  });
});

describe("המנוע החדש", () => {
  it("נחשב מודל דוברים אמיתי, ויש לו שם משלו", () => {
    expect(usedSpeakerModel("diarizen")).toBe(true);
    expect(isSilenceGapMethod("diarizen")).toBe(false);
    expect(methodLabel("diarizen")).toBe("המנוע החדש");
    expect(localModeNote("diarizen")).toMatch(/מנוע החדש/);
  });
});

describe("שם השיטה בעברית", () => {
  it("כל שיטה מוכרת מקבלת שם בעברית, בלי אנגלית", () => {
    for (const method of ["pyannote", "whisperx+pyannote", "whisperx+silence-gap", "silence-gap", "loaded", "background"]) {
      const label = methodLabel(method);
      expect(label).not.toBe("");
      expect(label).not.toMatch(/[A-Za-z]/);
    }
  });

  it("שיטה ריקה — בלי תווית", () => {
    expect(methodLabel(undefined)).toBe("");
  });

  it("שיטה לא מוכרת מוצגת כמו שהיא, ולא נעלמת", () => {
    expect(methodLabel("משהו-חדש")).toBe("משהו-חדש");
  });
});

describe("ההסבר שבתחתית הדף", () => {
  /* זה הבאג: ההודעה ביקשה מפתח גם כשהמודל האמיתי כבר רץ. */
  it("כשהמודל האמיתי רץ, לא מבקשים מפתח", () => {
    const note = localModeNote("pyannote");
    expect(note).not.toMatch(/הזן/);
    expect(note).toMatch(/כל מילה/);
  });

  it("כשנפלנו לשיטת השקט, אומרים זאת במפורש", () => {
    const note = localModeNote("silence-gap");
    expect(note).toMatch(/לא הופעל/);
    expect(note).toMatch(/הפסקות שקט/);
  });

  it("לפני שיש תוצאה, מסבירים מה יקרה ולא מזהירים", () => {
    const note = localModeNote(undefined);
    expect(note).not.toMatch(/שים לב/);
    expect(note).not.toMatch(/[A-Za-z]/);
  });

  it("אף הודעה אינה מכילה אנגלית", () => {
    for (const method of [undefined, "pyannote", "silence-gap", "whisperx+pyannote", "loaded"]) {
      expect(localModeNote(method)).not.toMatch(/[A-Za-z]/);
    }
  });
});
