import { describe, it, expect } from "vitest";
import {
  SPEAKER_MODELS,
  DEFAULT_SPEAKER_MODEL,
  SPEAKER_MODEL_KEY,
  isSpeakerModel,
  pyannoteModelId,
  localEngineParams,
  speakerModelInfo,
  readPreferredSpeakerModel,
  writePreferredSpeakerModel,
  unavailableNote,
  shouldWarmSpeakerEngine,
  readFastSpeakers,
  writeFastSpeakers,
  speakerEngineFields,
  fastSpeakersHint,
} from "./speakerEngines";

function memoryStorage(initial: Record<string, string> = {}) {
  const data = { ...initial };
  return {
    getItem: (key: string) => (key in data ? data[key] : null),
    setItem: (key: string, value: string) => { data[key] = value; },
    data,
  };
}

describe("רשימת מנועי הדוברים", () => {
  it("המנוע החדש ראשון, והוא ברירת המחדל", () => {
    expect(SPEAKER_MODELS[0].id).toBe("diarizen");
    expect(DEFAULT_SPEAKER_MODEL).toBe("diarizen");
  });

  it("לכל מנוע שם והסבר בעברית, בלי אנגלית", () => {
    for (const model of SPEAKER_MODELS) {
      expect(model.label).not.toMatch(/[A-Za-z]/);
      expect(model.hint).not.toMatch(/[A-Za-z]/);
      expect(model.hint.length).toBeGreaterThan(10);
    }
  });

  it("אין מזהים כפולים", () => {
    const ids = SPEAKER_MODELS.map((m) => m.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("מזהה לא מוכר אינו מנוע", () => {
    expect(isSpeakerModel("diarizen")).toBe(true);
    expect(isSpeakerModel("whisperx")).toBe(false);
    expect(isSpeakerModel(null)).toBe(false);
  });

  it("מנוע לא מוכר מציג את הראשון, ולא קורס", () => {
    expect(speakerModelInfo(undefined).id).toBe("diarizen");
    expect(speakerModelInfo("3.1").label).toBe("המודל הישן");
  });
});

describe("מה נשלח לשרת", () => {
  it("המנוע החדש נשלח בשמו, עם המודל הרגיל כגיבוי", () => {
    expect(localEngineParams("diarizen")).toEqual({
      diarization_engine: "diarizen",
      pyannote_model: "pyannote/speaker-diarization-community-1",
    });
  });

  it("המודל הרגיל והישן נשלחים כ״אוטומטי״ — השרת מחליט אם אפשר להפעיל אותם", () => {
    expect(localEngineParams("community-1").diarization_engine).toBe("auto");
    expect(localEngineParams("3.1")).toEqual({
      diarization_engine: "auto",
      pyannote_model: "pyannote/speaker-diarization-3.1",
    });
  });

  it("בחירה מפורשת בשיטה המהירה גוברת על המנוע", () => {
    expect(localEngineParams("diarizen", true).diarization_engine).toBe("silence-gap");
  });

  it("בלי בחירה — מתנהג כמו המודל הרגיל", () => {
    expect(localEngineParams(undefined).diarization_engine).toBe("auto");
    expect(pyannoteModelId(null)).toBe("pyannote/speaker-diarization-community-1");
  });
});

describe("שמירת ההעדפה", () => {
  it("בלי העדפה שמורה — המנוע החדש", () => {
    expect(readPreferredSpeakerModel(memoryStorage())).toBe("diarizen");
  });

  it("העדפה נשמרת ונקראת", () => {
    const storage = memoryStorage();
    writePreferredSpeakerModel("community-1", storage);
    expect(storage.data[SPEAKER_MODEL_KEY]).toBe("community-1");
    expect(readPreferredSpeakerModel(storage)).toBe("community-1");
  });

  it("ערך משובש באחסון אינו שובר — חוזרים לברירת המחדל", () => {
    expect(readPreferredSpeakerModel(memoryStorage({ [SPEAKER_MODEL_KEY]: "משהו" }))).toBe("diarizen");
  });

  it("אחסון שזורק שגיאה אינו מפיל את הדף", () => {
    const broken = {
      getItem: () => { throw new Error("חסום"); },
      setItem: () => { throw new Error("חסום"); },
    };
    expect(readPreferredSpeakerModel(broken)).toBe("diarizen");
    expect(() => writePreferredSpeakerModel("3.1", broken)).not.toThrow();
  });
});

describe("הערה כשהמנוע אינו מותקן", () => {
  it("מותקן, או שעוד לא ידוע — אין הערה", () => {
    expect(unavailableNote("diarizen", true)).toBeNull();
    expect(unavailableNote("diarizen", null)).toBeNull();
  });

  it("לא מותקן — אומרים זאת, בעברית", () => {
    const note = unavailableNote("diarizen", false);
    expect(note).toMatch(/אינו מותקן/);
    expect(note).not.toMatch(/[A-Za-z]/);
  });

  it("כשנבחר מודל אחר, ההערה אינה רלוונטית", () => {
    expect(unavailableNote("community-1", false)).toBeNull();
  });
});

describe("טעינה מוקדמת של המנוע החדש", () => {
  it("רק בעבודה במחשב, כשהמנוע החדש נבחר ומותקן", () => {
    expect(shouldWarmSpeakerEngine("local", "diarizen", true)).toBe(true);
  });

  it("לא טוענים כשלא ברור אם הוא מותקן, או כשאינו מותקן", () => {
    expect(shouldWarmSpeakerEngine("local", "diarizen", null)).toBe(false);
    expect(shouldWarmSpeakerEngine("local", "diarizen", false)).toBe(false);
  });

  it("לא טוענים כשנבחר מנוע אחר או שיטה אחרת", () => {
    expect(shouldWarmSpeakerEngine("local", "community-1", true)).toBe(false);
    expect(shouldWarmSpeakerEngine("browser", "diarizen", true)).toBe(false);
  });
});

describe("זיהוי מהיר", () => {
  const memory = () => {
    const data = new Map<string, string>();
    return {
      getItem: (key: string) => data.get(key) ?? null,
      setItem: (key: string, value: string) => { data.set(key, value); },
    };
  };

  it("כבוי כברירת מחדל — הדיוק קודם", () => {
    expect(readFastSpeakers(memory())).toBe(false);
  });

  it("הבחירה נשמרת", () => {
    const storage = memory();
    writeFastSpeakers(true, storage);
    expect(readFastSpeakers(storage)).toBe(true);
    writeFastSpeakers(false, storage);
    expect(readFastSpeakers(storage)).toBe(false);
  });

  it("אחסון חסום אינו מפיל את הדף", () => {
    const broken = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } };
    expect(readFastSpeakers(broken)).toBe(false);
    expect(() => writeFastSpeakers(true, broken)).not.toThrow();
  });

  it("נשלח לשרת רק עם המנוע החדש, ורק כשדולק", () => {
    expect(speakerEngineFields("diarizen", true)).toEqual({ diarizen_fast: "1" });
    expect(speakerEngineFields("diarizen", false)).toEqual({});
    expect(speakerEngineFields("community-1", true)).toEqual({});
  });

  it("ההסבר בעברית, ואומר מה המחיר", () => {
    expect(fastSpeakersHint(true)).toMatch(/חצי/);
    expect(fastSpeakersHint(true)).not.toMatch(/[A-Za-z]/);
    expect(fastSpeakersHint(false)).not.toMatch(/[A-Za-z]/);
  });
});
