import { describe, it, expect } from "vitest";
import {
  TRANSCRIPTION_MODELS,
  DEFAULT_TRANSCRIPTION_MODEL,
  modelLabel,
  readPreferredModel,
  writePreferredModel,
  availableModels,
  recommendedModel,
  shouldSwitchToRecommended,
  trainedModels,
} from "./transcriptionModels";

describe("רשימת מנועי התמלול", () => {
  it("אין בה כפילויות", () => {
    const values = TRANSCRIPTION_MODELS.map((model) => model.value);
    expect(new Set(values).size).toBe(values.length);
  });

  it("כוללת את כל המנועים ששני המסכים הציעו, כולל היידיש המלא שהיה חסר באחד", () => {
    const values = TRANSCRIPTION_MODELS.map((model) => model.value);
    expect(values).toContain("ivrit-ai/whisper-large-v3-turbo-ct2");
    expect(values).toContain("ivrit-ai/whisper-large-v3-ct2");
    expect(values).toContain("ivrit-ai/yi-whisper-large-v3-turbo-ct2");
    expect(values).toContain("ivrit-ai/yi-whisper-large-v3-ct2");
    expect(values).toContain("large-v3-turbo");
    expect(values).toContain("large-v3");
  });

  it("לכל מנוע יש שם והסבר בעברית", () => {
    for (const model of TRANSCRIPTION_MODELS) {
      expect(model.label.trim().length).toBeGreaterThan(0);
      expect(model.hint.trim().length).toBeGreaterThan(0);
      // ההסבר חייב להיות בעברית, כי המשתמש אינו קורא אנגלית
      expect(model.hint).toMatch(/[֐-׿]/);
    }
  });

  it("ברירת המחדל היא המנוע המהיר, והיא ברשימה", () => {
    expect(DEFAULT_TRANSCRIPTION_MODEL).toBe("ivrit-ai/whisper-large-v3-turbo-ct2");
    expect(TRANSCRIPTION_MODELS.some((m) => m.value === DEFAULT_TRANSCRIPTION_MODEL)).toBe(true);
  });
});

describe("שם המנוע לתצוגה", () => {
  it("מחזיר את השם הקצר למנוע מוכר", () => {
    expect(modelLabel("ivrit-ai/whisper-large-v3-turbo-ct2")).toBe("Ivrit.ai Turbo V3");
  });

  it("מסתדר עם מנוע שאינו ברשימה", () => {
    expect(modelLabel("someone/other-model")).toBe("other-model");
    expect(modelLabel("plain-model")).toBe("plain-model");
  });

  it("אומר בעברית כשאין מנוע", () => {
    expect(modelLabel(null)).toBe("לא נבחר");
    expect(modelLabel("")).toBe("לא נבחר");
  });
});

/** אחסון מדומה, כדי לבדוק בלי לגעת באחסון האמיתי. */
function fakeStorage(initial: Record<string, string> = {}) {
  const data = new Map(Object.entries(initial));
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => { data.set(key, value); },
    read: () => Object.fromEntries(data),
  };
}

describe("המנוע המועדף", () => {
  it("מחזיר את מה שנשמר", () => {
    const store = fakeStorage({ preferred_local_model: "large-v3" });
    expect(readPreferredModel(store)).toBe("large-v3");
  });

  it("מחזיר ברירת מחדל כשאין שמירה", () => {
    expect(readPreferredModel(fakeStorage())).toBe(DEFAULT_TRANSCRIPTION_MODEL);
  });

  it("שומר במפתח המשותף, כדי שהבחירה תחול בכל המסכים", () => {
    const store = fakeStorage();
    writePreferredModel("ivrit-ai/whisper-large-v3-ct2", store);
    expect(store.read()).toEqual({ preferred_local_model: "ivrit-ai/whisper-large-v3-ct2" });
  });

  it("אינו קורס כשאין אחסון", () => {
    const broken = { getItem: () => { throw new Error("חסום"); } };
    expect(readPreferredModel(broken)).toBe(DEFAULT_TRANSCRIPTION_MODEL);
  });
});

describe("אילו מנועים להציג", () => {
  it("מציג רק את מה שכבר הורד", () => {
    const result = availableModels(["ivrit-ai/whisper-large-v3-ct2", "large-v3"]);
    expect(result.map((m) => m.value)).toEqual(["ivrit-ai/whisper-large-v3-ct2", "large-v3"]);
  });

  it("מציג הכול כשהשרת לא דיווח", () => {
    expect(availableModels(null)).toHaveLength(TRANSCRIPTION_MODELS.length);
    expect(availableModels([])).toHaveLength(TRANSCRIPTION_MODELS.length);
  });

  it("אינו משאיר רשימה ריקה כששום מנוע מוכר לא הורד", () => {
    // עדיף להציע הכול מאשר תפריט ריק שאי אפשר לבחור בו דבר
    expect(availableModels(["מנוע-לא-מוכר"])).toHaveLength(TRANSCRIPTION_MODELS.length);
  });
});

describe("מנועים שאומנו במחשב", () => {
  const rows = [
    { model_id: "lora:night", label: "מהיר + לשון הקודש", quality_gate: true },
    { model_id: "lora:blocked", label: "חסום", quality_gate: false },
    { model_id: "lora:no-name", quality_gate: true },
    { model_id: "small", label: "מתחזה", quality_gate: true },
  ];

  it("מוצגים רק מנועים שעברו את שער האיכות, עם השם שניתן להם", async () => {
    const { trainedModels } = await import("./transcriptionModels");
    const shown = trainedModels(rows);
    expect(shown.map((model) => model.value)).toEqual(["lora:night", "lora:no-name"]);
    expect(shown[0].label).toBe("מהיר + לשון הקודש");
    expect(shown[1].label).toBe("מנוע שאומן");
    expect(shown[0].hint).toMatch(/[֐-׿]/);
  });

  it("רשימה ריקה או חסרה אינה מפילה", async () => {
    const { trainedModels } = await import("./transcriptionModels");
    expect(trainedModels(null)).toEqual([]);
    expect(trainedModels(undefined)).toEqual([]);
  });

  it("נוספים בסוף הרשימה, אחרי המנועים הקבועים, ואינם מחליפים את ברירת המחדל", async () => {
    const { trainedModels, allTranscriptionModels } = await import("./transcriptionModels");
    const all = allTranscriptionModels(trainedModels(rows));
    expect(all[0].value).toBe(DEFAULT_TRANSCRIPTION_MODEL);
    expect(all.slice(-2).map((model) => model.value)).toEqual(["lora:night", "lora:no-name"]);
    expect(all.length).toBe(TRANSCRIPTION_MODELS.length + 2);
  });

  it("מוצגים גם כשהשרת מדווח רק על חלק מהמנועים הקבועים", async () => {
    const { trainedModels } = await import("./transcriptionModels");
    const shown = availableModels(["ivrit-ai/whisper-large-v3-ct2"], trainedModels(rows));
    expect(shown.map((model) => model.value)).toEqual(["ivrit-ai/whisper-large-v3-ct2", "lora:night", "lora:no-name"]);
  });

  it("שם המנוע מוצג בעברית גם במקום שמציג רק שם, ולא את המזהה הטכני", async () => {
    const { trainedModels, rememberTrainedModels } = await import("./transcriptionModels");
    expect(modelLabel("lora:night")).toBe("מנוע שאומן");          // עוד לא נטען מהשרת
    rememberTrainedModels(trainedModels(rows));
    expect(modelLabel("lora:night")).toBe("מהיר + לשון הקודש");
    rememberTrainedModels([]);
  });
});

describe("המנוע שהמחשב הזה ממליץ עליו", () => {
  const rows = [
    { model_id: "lora:a", quality_gate: true, label: "א" },
    { model_id: "lora:b", quality_gate: true, label: "ב", recommended: true },
    { model_id: "lora:c", quality_gate: false, label: "ג", recommended: true },
  ];

  it("רק מנוע שעבר את שער האיכות ומסומן כמומלץ", () => {
    expect(recommendedModel(trainedModels(rows))).toBe("lora:b");
    expect(trainedModels(rows).find((model) => model.value === "lora:b")?.hint).toContain("מומלץ");
  });

  it("בלי המלצה, או כשהשרת לא ענה, נשארת ברירת המחדל הרגילה", () => {
    expect(recommendedModel(trainedModels(rows.slice(0, 1)))).toBeNull();
    expect(recommendedModel([])).toBeNull();
  });
});

describe("מעבר למנוע מומלץ חדש", () => {
  it("מנוע רגיל מוחלף", () => {
    expect(shouldSwitchToRecommended(DEFAULT_TRANSCRIPTION_MODEL, undefined)).toBe(true);
    expect(shouldSwitchToRecommended("ivrit-ai/whisper-large-v3-ct2", "lora:a|2")).toBe(true);
  });

  it("מי שעדיין על המנוע שהומלץ קודם עובר לחדש", () => {
    expect(shouldSwitchToRecommended("lora:night-20261201-1215", "lora:night-20261201-1215|2")).toBe(true);
  });

  it("מנוע אחר שנבחר ביד נשאר", () => {
    expect(shouldSwitchToRecommended("lora:night-20261201-0221", "lora:night-20261201-1215|2")).toBe(false);
    expect(shouldSwitchToRecommended("large-v3", "lora:night-20261201-1215|2")).toBe(false);
    expect(shouldSwitchToRecommended("lora:x", undefined)).toBe(false);
  });
});
