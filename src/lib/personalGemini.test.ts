import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  callPersonalGemini,
  getLovableGatewayUsage,
  getPersonalGeminiUsage,
  normalizeGeminiUsage,
  recordLovableGatewayUsage,
  recordPersonalGeminiUsage,
} from "./personalGemini";

const store: Record<string, string> = {};

beforeEach(() => {
  Object.keys(store).forEach((key) => delete store[key]);
  Object.defineProperty(globalThis, "localStorage", {
    configurable: true,
    value: {
      getItem: (key: string) => store[key] ?? null,
      setItem: (key: string, value: string) => { store[key] = value; },
      removeItem: (key: string) => { delete store[key]; },
    },
  });
  Object.defineProperty(globalThis, "window", {
    configurable: true,
    value: { dispatchEvent: vi.fn() },
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Gemini usage route separation", () => {
  it("retries temporary 503 overload responses before returning the translation", async () => {
    store.gemini_api_key = "AIza-test-key";
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ error: { code: 503 } }), { status: 503, headers: { "retry-after": "0" } }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ error: { code: 503 } }), { status: 503, headers: { "retry-after": "0" } }))
      .mockResolvedValueOnce(new Response(JSON.stringify({
        candidates: [{ content: { parts: [{ text: "Translated successfully" }] } }],
        usageMetadata: { promptTokenCount: 4, candidatesTokenCount: 2, totalTokenCount: 6 },
      }), { status: 200, headers: { "content-type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(callPersonalGemini({ userPrompt: "תרגם", model: "gemini-flash-latest" }))
      .resolves.toBe("Translated successfully");
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("normalizes Google and Lovable token metadata and includes thinking tokens", () => {
    expect(normalizeGeminiUsage({
      promptTokenCount: 100,
      candidatesTokenCount: 20,
      thoughtsTokenCount: 30,
      totalTokenCount: 150,
    })).toEqual({
      promptTokens: 100,
      completionTokens: 50,
      totalTokens: 150,
    });
    expect(normalizeGeminiUsage({
      prompt_tokens: 80,
      completion_tokens: 25,
      total_tokens: 105,
    })).toEqual({
      promptTokens: 80,
      completionTokens: 25,
      totalTokens: 105,
    });
  });

  it("records personal API usage without changing Lovable usage", () => {
    recordPersonalGeminiUsage("gemini-flash-latest", 120, 30, "transcription");

    expect(getPersonalGeminiUsage()).toMatchObject({
      calls: 1,
      promptTokens: 120,
      completionTokens: 30,
      totalTokens: 150,
    });
    expect(getLovableGatewayUsage()).toMatchObject({
      calls: 0,
      totalTokens: 0,
    });
  });

  it("records Lovable usage independently and groups each route by model", () => {
    recordPersonalGeminiUsage("gemini-pro-latest", 200, 50, "editing");
    recordLovableGatewayUsage("gemini-flash-latest", 80, 20, "transcription");
    recordLovableGatewayUsage("gemini-flash-latest", 40, 10, "summary");

    const personal = getPersonalGeminiUsage();
    const lovable = getLovableGatewayUsage();

    expect(personal.totalTokens).toBe(250);
    expect(personal.byModel["gemini-pro-latest"].totalTokens).toBe(250);
    expect(personal.byModel["gemini-flash-latest"]).toBeUndefined();

    expect(lovable.calls).toBe(2);
    expect(lovable.totalTokens).toBe(150);
    expect(lovable.byModel["gemini-flash-latest"]).toMatchObject({
      calls: 2,
      promptTokens: 120,
      completionTokens: 30,
      totalTokens: 150,
    });
    expect(lovable.byModel["gemini-pro-latest"]).toBeUndefined();
  });
});

describe("חינם בלבד (ברירת מחדל)", () => {
  it("כשהחינמי נגמר — לא עוברים למפתח בתשלום; אין מפתח זמין", async () => {
    const m = await import("./personalGemini");
    store.gemini_api_key = "AIza-free";
    m.addGeminiKey({ key: "AIza-paid", kind: "paid" });
    expect(m.isGeminiFreeOnly()).toBe(true);
    m.markGeminiKeyExhausted(m.getGeminiKeys()[0].id, 60);
    expect(m.getPersonalGeminiKey()).toBe("");
    expect(m.pickGeminiKey()).toBeNull();
    expect(m.getPaidGeminiKey()).toBe("");
  });

  it("רק כשהמשתמש מכבה את המתג — המפתח בתשלום משמש", async () => {
    const m = await import("./personalGemini");
    store.gemini_api_key = "AIza-free";
    m.addGeminiKey({ key: "AIza-paid", kind: "paid" });
    m.markGeminiKeyExhausted(m.getGeminiKeys()[0].id, 60);
    m.setGeminiFreeOnly(false);
    expect(m.getPersonalGeminiKey()).toBe("AIza-paid");
  });
});

describe("כמה מפתחות: תקרה חודשית ומעבר אוטומטי", () => {
  it("המפתח הישן (הראשי) נכנס לרשימה כחינמי, ומשמש כמו קודם", async () => {
    const m = await import("./personalGemini");
    store.gemini_api_key = "AIza-free";
    expect(m.getGeminiKeys().map((e) => [e.kind, e.key])).toEqual([["free", "AIza-free"]]);
    expect(m.getPersonalGeminiKey()).toBe("AIza-free");
  });

  it("מפתח בתשלום מאתמול עובר לרשימה עם תקרה של 10 דולר, בלי כפילות כשהוא גם המפתח הראשי", async () => {
    const m = await import("./personalGemini");
    store.gemini_api_key = "AIza-paid";
    store.gemini_api_key_paid = "AIza-paid";
    const keys = m.getGeminiKeys();
    expect(keys).toHaveLength(1);
    expect(keys[0].kind).toBe("paid");
    expect(keys[0].monthlyCapUsd).toBe(10);
  });

  it("כשהמפתח הראשון נגמר — עוברים לבא אחריו", async () => {
    store.gemini_free_only_v1 = "0"; // הבדיקה הזו עוסקת במעבר למפתח בתשלום — מכבים "חינם בלבד"
    const m = await import("./personalGemini");
    store.gemini_api_key = "AIza-free";
    m.addGeminiKey({ key: "AIza-paid", kind: "paid" });
    expect(m.getPersonalGeminiKey()).toBe("AIza-free");
    m.markGeminiKeyExhausted(m.getGeminiKeys()[0].id, 60);
    expect(m.getPersonalGeminiKey()).toBe("AIza-paid");
  });

  it("מפתח בתשלום נעצר בתקרה, וממשיך רק אחרי אישור", async () => {
    store.gemini_free_only_v1 = "0"; // הבדיקה הזו עוסקת במעבר למפתח בתשלום — מכבים "חינם בלבד"
    const m = await import("./personalGemini");
    vi.stubGlobal("window", { dispatchEvent: vi.fn(), addEventListener: vi.fn() });
    const paid = m.addGeminiKey({ key: "AIza-paid", kind: "paid", monthlyCapUsd: 1 })!;
    // מיליון יחידות קלט בגמיני 4 "פחמן" = 4 דולר — מעל התקרה של דולר אחד
    m.recordGeminiKeySpend("AIza-paid", "gemini-4-carbon", 1_000_000, 0);
    expect(m.getGeminiKeyStatus(paid).reason).toBe("capped");
    expect(m.getPersonalGeminiKey()).toBe("");
    m.approveExtraGeminiSpend(paid.id, 5);
    expect(m.getPersonalGeminiKey()).toBe("AIza-paid");
  });

  it("מפתח חינמי לא נספר לתקרה ולא נעצר בה", async () => {
    const m = await import("./personalGemini");
    store.gemini_api_key = "AIza-free";
    m.recordGeminiKeySpend("AIza-free", "gemini-4-carbon", 10_000_000, 0);
    expect(m.getGeminiKeyStatus(m.getGeminiKeys()[0]).reason).toBe("ok");
  });

  it("מקטע תמלול שעבר לגיבוי כי המפתח נגמר — מסמן אותו, והבא בתור נבחר", async () => {
    store.gemini_free_only_v1 = "0"; // הבדיקה הזו עוסקת במעבר למפתח בתשלום — מכבים "חינם בלבד"
    const m = await import("./personalGemini");
    store.gemini_api_key = "AIza-free";
    m.addGeminiKey({ key: "AIza-paid", kind: "paid" });
    m.noteGeminiTranscriptionResult("AIza-free", { provider: "lovable", fallbackReason: "personal_exhausted" });
    expect(m.getPersonalGeminiKey()).toBe("AIza-paid");
  });

  it("קריאה לגוגל שנחסמה במכסה עוברת לבד למפתח הבא", async () => {
    store.gemini_free_only_v1 = "0"; // הבדיקה הזו עוסקת במעבר למפתח בתשלום — מכבים "חינם בלבד"
    const m = await import("./personalGemini");
    store.gemini_api_key = "AIza-free";
    m.addGeminiKey({ key: "AIza-paid", kind: "paid" });
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ error: { message: "Quota exceeded per day" } }), { status: 429 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({
        candidates: [{ content: { parts: [{ text: "תשובה" }] } }],
        usageMetadata: { promptTokenCount: 10, candidatesTokenCount: 5, totalTokenCount: 15 },
      }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(m.callPersonalGemini({ userPrompt: "שלום", model: "gemini-3.8-flash" })).resolves.toBe("תשובה");
    expect(String(fetchMock.mock.calls[0][0])).toContain("AIza-free");
    expect(String(fetchMock.mock.calls[1][0])).toContain("AIza-paid");
  });

  it("רשימת המנועים מגוגל: רק מנועי טקסט של גמיני, ומצטרפת לבורר בלי כפילויות", async () => {
    const m = await import("./personalGemini");
    store.gemini_api_key = "AIza-free";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ models: [
      { name: "models/gemini-3.8-flash", displayName: "Gemini 3.8 Flash", supportedGenerationMethods: ["generateContent"] },
      { name: "models/gemini-2.5-flash", displayName: "Gemini 2.5 Flash", supportedGenerationMethods: ["generateContent"] },
      { name: "models/gemini-2.5-flash-preview-tts", displayName: "TTS", supportedGenerationMethods: ["generateContent"] },
      { name: "models/text-embedding-004", displayName: "Embedding", supportedGenerationMethods: ["embedContent"] },
    ] }), { status: 200 })));
    const list = await m.fetchPersonalGeminiModels();
    expect(list.map((x) => x.id)).toEqual(["gemini-3.8-flash", "gemini-2.5-flash"]);
    const merged = m.mergeWithPersonalModels([{ value: "google/gemini-2.5-flash", label: "קיים" }], "google/");
    expect(merged.map((x) => x.value)).toEqual(["google/gemini-2.5-flash", "google/gemini-3.8-flash"]);
  });
});

describe("רשימת המנועים לא נמחקת בשמירה חוזרת של אותו מפתח", () => {
  it("שמירה של אותו מפתח משאירה את הרשימה; מפתח אחר מוחק אותה", async () => {
    const m = await import("./personalGemini");
    store.gemini_api_key = "AIza-free";
    store.personal_gemini_model_list = JSON.stringify({ at: 1, models: [{ id: "gemini-3.8-flash", label: "3.8" }] });
    m.setPersonalGeminiKey("AIza-free");
    expect(m.getCachedPersonalGeminiModels()).toHaveLength(1);
    m.setPersonalGeminiKey("AIza-other");
    expect(m.getCachedPersonalGeminiModels()).toHaveLength(0);
  });
});
