import { describe, it, expect } from "vitest";
import {
  buildSystemCudaOptions,
  appendCudaOptions,
  forceCompleteTranscription,
  readCompleteTranscription,
  writeCompleteTranscription,
  COMPLETE_TRANSCRIPTION_KEY,
  systemTranscribeFields,
  appendFields,
  presetLabel,
  type TranscribeContext,
} from "./systemTranscribeOptions";

const plain: TranscribeContext = {
  profilePrompt: null,
  profileLoshonKodesh: false,
  loshonKodeshEnabled: false,
  loshonKodeshPrompt: null,
  buildHotwords: ({ manual, loshonKodesh }) => [manual, loshonKodesh ? "מילות-קודש" : ""].filter(Boolean).join(", "),
};

function fields(form: FormData): Record<string, string> {
  const out: Record<string, string> = {};
  form.forEach((value, key) => { out[key] = String(value); });
  return out;
}

describe("בניית הגדרות התמלול מההעדפות", () => {
  it("בלי העדפות — רמת הדיוק המאוזנת", () => {
    const options = buildSystemCudaOptions({}, "he", "שיעור.mp4", plain);
    expect(options.preset).toBe("balanced");
    expect(options.loshonKodesh).toBe(false);
    expect(options.initialPrompt).toBeUndefined();
  });

  it("ההעדפות של המשתמש עוברות כמו שהן", () => {
    const options = buildSystemCudaOptions({
      cuda_preset: "accurate", cuda_beam_size: 5, cuda_compute_type: "float16",
      cuda_hotwords: "טומאה, אוהל", cuda_vad_aggressive: true, cuda_paragraph_threshold: 2,
    }, "he", "שיעור.mp4", plain);
    expect(options.preset).toBe("accurate");
    expect(options.beamSize).toBe(5);
    expect(options.computeType).toBe("float16");
    expect(options.hotwords).toBe("טומאה, אוהל");
    expect(options.vadAggressive).toBe(true);
    expect(options.paragraphThreshold).toBe(2);
  });

  it("לשון הקודש מוסיפה את המילים שלה ואת הרמז שלה", () => {
    const options = buildSystemCudaOptions({ cuda_hotwords: "שלי" }, "he", "שיעור.mp4", {
      ...plain, loshonKodeshEnabled: true, loshonKodeshPrompt: "רמז תורני", profilePrompt: "רמז פרופיל",
    });
    expect(options.loshonKodesh).toBe(true);
    expect(options.hotwords).toBe("שלי, מילות-קודש");
    expect(options.initialPrompt).toBe("רמז תורני");
  });

  it("פרופיל שמחייב לשון הקודש מדליק אותה גם בלי המתג", () => {
    const options = buildSystemCudaOptions({}, "he", "x", { ...plain, profileLoshonKodesh: true });
    expect(options.loshonKodesh).toBe(true);
  });

  it("בלי לשון הקודש — רמז הפרופיל", () => {
    const options = buildSystemCudaOptions({}, "he", "x", { ...plain, profilePrompt: "רמז פרופיל" });
    expect(options.initialPrompt).toBe("רמז פרופיל");
  });

  it("בשפה אחרת אין מילים מיוחדות, רמז או לשון הקודש", () => {
    const options = buildSystemCudaOptions({ cuda_hotwords: "טומאה" }, "en", "x", {
      ...plain, loshonKodeshEnabled: true, loshonKodeshPrompt: "רמז", profilePrompt: "רמז",
    });
    expect(options.hotwords).toBeUndefined();
    expect(options.initialPrompt).toBeUndefined();
    expect(options.loshonKodesh).toBe(false);
  });
});

describe("שליחת ההגדרות לשרת", () => {
  it("נשלח רק מה שהוגדר", () => {
    const form = new FormData();
    appendCudaOptions(form, { preset: "balanced" });
    expect(fields(form)).toEqual({ preset: "balanced" });
  });

  it("כל הגדרה נשלחת בשם השדה שהשרת מצפה לו", () => {
    const form = new FormData();
    appendCudaOptions(form, {
      preset: "accurate", fastMode: true, computeType: "float16", beamSize: 5,
      noConditionOnPrevious: true, vadAggressive: true, hotwords: "א, ב",
      paragraphThreshold: 1.5, initialPrompt: "רמז", loshonKodesh: true,
    });
    expect(fields(form)).toEqual({
      preset: "accurate", fast_mode: "1", compute_type: "float16", beam_size: "5",
      no_condition_on_previous: "1", vad_aggressive: "1", hotwords: "א, ב",
      paragraph_threshold: "1.5", initial_prompt: "רמז", loshon_kodesh: "1",
    });
  });

  it("סף פסקה של אפס אינו נשלח", () => {
    const form = new FormData();
    appendCudaOptions(form, { paragraphThreshold: 0 });
    expect(fields(form)).toEqual({});
  });

  it("בלי הגדרות — כלום לא נשלח, ולא קורס", () => {
    const form = new FormData();
    appendCudaOptions(form, undefined);
    appendCudaOptions(form, null);
    expect(fields(form)).toEqual({});
  });
});

describe("תמלול שלם לזיהוי דוברים", () => {
  it("דורס רק את שתי ההגדרות שלו, ומשאיר את השאר", () => {
    const form = new FormData();
    appendCudaOptions(form, { preset: "balanced", fastMode: true, beamSize: 3, hotwords: "טומאה" });
    forceCompleteTranscription(form);
    expect(fields(form)).toEqual({
      preset: "balanced", fast_mode: "0", beam_size: "3", hotwords: "טומאה",
      no_condition_on_previous: "1",
    });
  });

  it("דולק כברירת מחדל, וההעדפה נשמרת", () => {
    const data: Record<string, string> = {};
    const storage = {
      getItem: (key: string) => (key in data ? data[key] : null),
      setItem: (key: string, value: string) => { data[key] = value; },
    };
    expect(readCompleteTranscription(storage)).toBe(true);
    writeCompleteTranscription(false, storage);
    expect(data[COMPLETE_TRANSCRIPTION_KEY]).toBe("0");
    expect(readCompleteTranscription(storage)).toBe(false);
  });

  it("אחסון חסום אינו מפיל את הדף", () => {
    const broken = {
      getItem: () => { throw new Error("חסום"); },
      setItem: () => { throw new Error("חסום"); },
    };
    expect(readCompleteTranscription(broken)).toBe(true);
    expect(() => writeCompleteTranscription(true, broken)).not.toThrow();
  });
});

describe("השדות שדף זיהוי הדוברים שולח", () => {
  it("המנוע, השפה והגדרות המערכת — ועם תמלול שלם", () => {
    const fields = systemTranscribeFields(
      { cuda_preset: "balanced", cuda_hotwords: "טומאה" }, "he", "שיעור.mp4", true, "ivrit-ai/whisper-large-v3-ct2", plain,
    );
    expect(fields).toEqual({
      model: "ivrit-ai/whisper-large-v3-ct2", language: "he", preset: "balanced", hotwords: "טומאה",
      fast_mode: "0", no_condition_on_previous: "1",
    });
  });

  it("בלי תמלול שלם — בדיוק הגדרות המערכת, בלי דריסה", () => {
    const fields = systemTranscribeFields({ cuda_preset: "fast" }, "he", "x", false, null, plain);
    expect(fields).toEqual({ language: "he", preset: "fast" });
  });

  it("השדות נכנסים לבקשה, ודורסים ערך קודם באותו שם", () => {
    const form = new FormData();
    form.append("language", "en");
    appendFields(form, { language: "he", preset: "accurate" });
    expect(fields(form)).toEqual({ language: "he", preset: "accurate" });
    appendFields(form, null);
    expect(fields(form)).toEqual({ language: "he", preset: "accurate" });
  });

  it("שם רמת הדיוק בעברית", () => {
    expect(presetLabel("accurate")).toBe("מדויק");
    expect(presetLabel(undefined)).toBe("מאוזן");
    expect(presetLabel("לא-קיים")).toBe("מאוזן");
  });
});
