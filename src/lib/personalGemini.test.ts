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

describe("שני מפתחות: חינמי ובתשלום", () => {
  it("בלי מפתח בתשלום — המפתח החינמי פעיל, כמו קודם", async () => {
    const m = await import("./personalGemini");
    store.gemini_api_key = "AIza-free";
    expect(m.getActiveGeminiKeySlot()).toBe("free");
    expect(m.getPersonalGeminiKey()).toBe("AIza-free");
  });

  it("מפתח בתשלום שנשמר הופך לפעיל, ואפשר לחזור לחינמי", async () => {
    const m = await import("./personalGemini");
    store.gemini_api_key = "AIza-free";
    m.setPaidGeminiKey("AIza-paid");
    expect(m.getPersonalGeminiKey()).toBe("AIza-paid");
    m.setActiveGeminiKeySlot("free");
    expect(m.getPersonalGeminiKey()).toBe("AIza-free");
  });

  it("אם המפתח שנבחר ריק — משתמשים במפתח השני ולא נשארים בלי מפתח", async () => {
    const m = await import("./personalGemini");
    store.gemini_api_key_paid = "AIza-paid";
    m.setActiveGeminiKeySlot("free");
    expect(m.getPersonalGeminiKey()).toBe("AIza-paid");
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
