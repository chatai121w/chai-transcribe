import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  GeminiFreeNoKeyError,
  GeminiFreePaidRouteError,
  GeminiFreeQuotaError,
  geminiFreeAvailability,
  prepareFreeGeminiForm,
  sendSegmentWithFreeKey,
} from "./geminiFreeTranscription";
import {
  getGeminiKeyStatus,
  getGeminiKeys,
  markGeminiKeyExhausted,
  pickFreeGeminiKey,
  saveGeminiKeys,
  setGeminiFreeOnly,
  type GeminiKeyEntry,
} from "./personalGemini";
import { GEMINI_3_FLASH_ENGINE, isFreeOnlyCloudModel, TRANSCRIPTION_MODELS } from "./transcriptionModels";
import { engineIdentity } from "./engineDisplay";
import { GEMINI_TRANSCRIPTION_MODELS } from "@/components/GeminiModelSelect";

const FREE_A: GeminiKeyEntry = { id: "a", label: "חינמי א", key: "free-key-a", kind: "free", monthlyCapUsd: null };
const FREE_B: GeminiKeyEntry = { id: "b", label: "חינמי ב", key: "free-key-b", kind: "free", monthlyCapUsd: null };
const PAID: GeminiKeyEntry = { id: "p", label: "בתשלום", key: "paid-key", kind: "paid", monthlyCapUsd: 10 };

const ok = (text = "תמלול") => ({ data: { text, provider: "personal", model: "gemini-3-flash-preview" } });
const quota = () => ({ error: { status: 429, quotaExhausted: true } });

beforeEach(() => {
  localStorage.clear();
});

describe("גמיני 3 המהיר כאפשרות תמלול", () => {
  it("מוצג בשם עברי, עם הערת המכסה והדיוק שנמדד", () => {
    expect(GEMINI_3_FLASH_ENGINE.label).toBe("גמיני 3 המהיר");
    expect(GEMINI_3_FLASH_ENGINE.note).toBe("חינם עד 20 בקשות ביום; כשהמכסה נגמרת התמלול נעצר");
    expect(GEMINI_3_FLASH_ENGINE.accuracyHint).toBe("90.7% בשיעור ההלכה (מנוע לבד)");
    expect(GEMINI_3_FLASH_ENGINE.model).toBe("gemini-3-flash-preview");
  });

  it("נמצא בראש רשימת הגרסאות של גמיני לתמלול, ולא ברשימת המנועים המקומיים", () => {
    expect(GEMINI_TRANSCRIPTION_MODELS[0].value).toBe("google/gemini-3-flash-preview");
    expect(GEMINI_TRANSCRIPTION_MODELS[0].label).toContain("גמיני 3 המהיר");
    expect(TRANSCRIPTION_MODELS.some((m) => m.value.includes("gemini"))).toBe(false);
  });

  it("מזוהה כמנוע חינמי עם הקידומת ובלעדיה, וגרסאות אחרות לא", () => {
    expect(isFreeOnlyCloudModel("gemini-3-flash-preview")).toBe(true);
    expect(isFreeOnlyCloudModel("google/gemini-3-flash-preview")).toBe(true);
    expect(isFreeOnlyCloudModel("gemini-3.6-flash")).toBe(false);
    expect(isFreeOnlyCloudModel("gemini-2.5-flash")).toBe(false);
    expect(isFreeOnlyCloudModel(null)).toBe(false);
  });

  it("תמלול שלו מקובץ בנפרד משאר גרסאות גמיני", () => {
    expect(engineIdentity("Gemini (gemini-3-flash-preview)")).toEqual({ key: "gemini-3-flash", label: "גמיני 3 המהיר" });
    expect(engineIdentity("Gemini (gemini-3-flash-preview, מפתח אישי)").key).toBe("gemini-3-flash");
    expect(engineIdentity("Gemini (gemini-3.6-flash)").key).toBe("gemini");
    expect(engineIdentity("Gemini (gemini-2.5-pro)").label).toBe("ג׳מיני");
  });
});

describe("רק המסלול החינמי", () => {
  it("בלי מפתח חינמי — האפשרות כבויה, ושליחה נעצרת לפני כל פנייה", async () => {
    saveGeminiKeys([PAID]);
    expect(geminiFreeAvailability()).toBe("no-key");
    const send = vi.fn();
    await expect(sendSegmentWithFreeKey(send)).rejects.toBeInstanceOf(GeminiFreeNoKeyError);
    expect(send).not.toHaveBeenCalled();
  });

  it("מפתח בתשלום לא נבחר לעולם, גם כש'חינם בלבד' כבוי", async () => {
    setGeminiFreeOnly(false);
    saveGeminiKeys([PAID, FREE_A]);
    expect(pickFreeGeminiKey()?.key).toBe("free-key-a");
    const send = vi.fn(async () => ok());
    await sendSegmentWithFreeKey(send);
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith("free-key-a");
  });

  it("כשהמכסה נגמרת — המפתח מסומן עד מחר, ועוברים למפתח החינמי הבא", async () => {
    saveGeminiKeys([FREE_A, FREE_B, PAID]);
    const send = vi.fn(async (key: string) => (key === "free-key-a" ? quota() : ok("מהמפתח השני")));
    const result = await sendSegmentWithFreeKey(send);
    expect(result.text).toBe("מהמפתח השני");
    expect(send.mock.calls.map(([key]) => key)).toEqual(["free-key-a", "free-key-b"]);
    const first = getGeminiKeys().find((e) => e.id === "a")!;
    expect(getGeminiKeyStatus(first).reason).toBe("exhausted");
  });

  it("כשכל המפתחות החינמיים נגמרו — התמלול נעצר, ולא עובר למפתח בתשלום", async () => {
    saveGeminiKeys([FREE_A, PAID]);
    const send = vi.fn(async (_key: string) => quota());
    await expect(sendSegmentWithFreeKey(send, 3)).rejects.toBeInstanceOf(GeminiFreeQuotaError);
    expect(send.mock.calls.map(([key]) => key)).toEqual(["free-key-a"]);
    expect(geminiFreeAvailability()).toBe("exhausted");
  });

  it("מפתח שכבר נגמר היום לא נשלח בכלל", async () => {
    saveGeminiKeys([FREE_A]);
    markGeminiKeyExhausted("a", 60, true);
    const send = vi.fn();
    await expect(sendSegmentWithFreeKey(send)).rejects.toBeInstanceOf(GeminiFreeQuotaError);
    expect(send).not.toHaveBeenCalled();
  });

  it("תשובה שעברה בשירות הגיבוי (פונקציה ישנה בענן) עוצרת את התמלול", async () => {
    saveGeminiKeys([FREE_A]);
    const send = vi.fn(async () => ({ data: { text: "טקסט", provider: "lovable", fallbackReason: "personal_exhausted" } }));
    await expect(sendSegmentWithFreeKey(send)).rejects.toBeInstanceOf(GeminiFreePaidRouteError);
    expect(geminiFreeAvailability()).toBe("exhausted");
  });

  it("עומס רגעי (בלי סימון מכסה) אינו פוסל את המפתח ליום שלם", async () => {
    saveGeminiKeys([FREE_A]);
    const send = vi.fn(async () => ({ error: { status: 503, message: "עומס" } }));
    await expect(sendSegmentWithFreeKey(send)).rejects.toMatchObject({ status: 503 });
    expect(geminiFreeAvailability()).toBe("ready");
  });

  it("הטופס מבקש מהענן לא לעבור לשירות בתשלום", () => {
    const form = new FormData();
    form.append("model", "gemini-2.5-flash");
    prepareFreeGeminiForm(form);
    expect(form.get("model")).toBe("gemini-3-flash-preview");
    expect(form.get("noFallback")).toBe("1");
  });
});
