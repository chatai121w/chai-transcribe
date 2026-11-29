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

describe("הערה על דיבור שהושלם", () => {
  it("כשלא הושלם דבר — אין הערה", async () => {
    const { repairNote } = await import("./diarizationNotes");
    expect(repairNote(null)).toBeNull();
    expect(repairNote(undefined)).toBeNull();
    expect(repairNote({ regions: 2, repaired_regions: 0 })).toBeNull();
  });

  it("קטע אחד, עם מספר המילים שנוספו", async () => {
    const { repairNote } = await import("./diarizationNotes");
    expect(repairNote({ regions: 1, repaired_regions: 1, words_before: 4, words_after: 62 }))
      .toBe("הושלמו קטע אחד שהתמלול דילג עליהם (58 מילים נוספו)");
  });

  it("כמה קטעים", async () => {
    const { repairNote } = await import("./diarizationNotes");
    const note = repairNote({ regions: 3, repaired_regions: 3, words_before: 20, words_after: 110 });
    expect(note).toContain("3 קטעים");
    expect(note).toContain("90 מילים");
    expect(note).not.toMatch(/[A-Za-z]/);
  });
});

describe("הערה על מקום שבו התמלול נתקע", () => {
  it("רצף תקוע שתוקן מוזכר, גם בלי קטעים שהושלמו", async () => {
    const { repairNote } = await import("./diarizationNotes");
    expect(repairNote({ repaired_regions: 0, loops_fixed: 1 })).toBe("תוקן מקום אחד שבו התמלול נתקע");
    expect(repairNote({ loops_fixed: 1, stuck_removed: 2 })).toBe("תוקנו 3 מקומות שבהם התמלול נתקע");
  });

  it("שני הסוגים יחד", async () => {
    const { repairNote } = await import("./diarizationNotes");
    const note = repairNote({ repaired_regions: 2, words_before: 5, words_after: 60, loops_fixed: 1 });
    expect(note).toContain("2 קטעים");
    expect(note).toContain("נתקע");
    expect(note).not.toMatch(/[A-Za-z]/);
  });
});

describe("הודעת הסיום של תמלול רגיל", () => {
  it("בלי השלמה: זמן ומעבר לעורך, בעברית בלבד", async () => {
    const { transcriptionDoneMessage } = await import("./diarizationNotes");
    const message = transcriptionDoneMessage(42.46, null);
    expect(message).toBe("התמלול הושלם ב-42 שניות. עובר לעריכת הטקסט.");
    expect(message).not.toMatch(/[A-Za-z]/);
  });

  it("עם השלמה: ההשלמה באותה הודעה, כדי שלא תידרס", async () => {
    const { transcriptionDoneMessage, repairNote } = await import("./diarizationNotes");
    const note = repairNote({ repaired_regions: 2, words_before: 12, words_after: 86 });
    const message = transcriptionDoneMessage(10, note);
    expect(message).toContain("התמלול הושלם ב-10 שניות");
    expect(message).toContain("הושלמו 2 קטעים שהתמלול דילג עליהם (74 מילים נוספו)");
    expect(message).not.toMatch(/[A-Za-z]/);
  });

  it("בלי זמן ידוע אין מספר מומצא", async () => {
    const { transcriptionDoneMessage } = await import("./diarizationNotes");
    expect(transcriptionDoneMessage(undefined)).toBe("התמלול הושלם. עובר לעריכת הטקסט.");
    expect(transcriptionDoneMessage(Number.NaN)).toBe("התמלול הושלם. עובר לעריכת הטקסט.");
  });
});
