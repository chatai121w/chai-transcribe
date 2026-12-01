import { afterEach, describe, expect, it, vi } from "vitest";
import { renderHook, waitFor } from "@testing-library/react";
import { forgetTrainedModels, loadTrainedModels, useTrainedModels } from "./useTrainedModels";
import { modelLabel } from "@/lib/transcriptionModels";

const answer = (body: unknown, ok = true) =>
  Promise.resolve({ ok, json: () => Promise.resolve(body) } as Response);

const MODELS = { models: [{ model_id: "lora:night", label: "מהיר + לשון הקודש", quality_gate: true }] };

afterEach(() => {
  forgetTrainedModels();
  vi.unstubAllGlobals();
});

describe("טעינת המנועים שאומנו מהשרת", () => {
  it("פונה לנתיב של רשימת המנועים ומחזירה את המאושרים", async () => {
    const fetcher = vi.fn(() => answer(MODELS));
    const models = await loadTrainedModels(fetcher, "http://127.0.0.1:3000");
    expect(fetcher).toHaveBeenCalledWith("http://127.0.0.1:3000/training/models");
    expect(models?.map((model) => model.value)).toEqual(["lora:night"]);
  });

  it("שרת שלא ענה או שענה בשגיאה מחזיר null ולא רשימה ריקה", async () => {
    expect(await loadTrainedModels(() => Promise.reject(new Error("כבוי")), "x")).toBeNull();
    expect(await loadTrainedModels(() => answer({}, false), "x")).toBeNull();
  });
});

describe("הרשימה ברכיבי האתר", () => {
  it("אינה פונה לשרת כל עוד הוא לא מחובר", () => {
    const fetchSpy = vi.fn(() => answer(MODELS));
    vi.stubGlobal("fetch", fetchSpy);
    const { result } = renderHook(() => useTrainedModels(false));
    expect(result.current).toEqual([]);
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("כשהשרת מחובר המנוע מופיע, ושמו ידוע גם למי שמציג רק שם", async () => {
    const fetchSpy = vi.fn(() => answer(MODELS));
    vi.stubGlobal("fetch", fetchSpy);
    const { result } = renderHook(() => useTrainedModels(true));
    await waitFor(() => expect(result.current.length).toBe(1));
    expect(result.current[0].label).toBe("מהיר + לשון הקודש");
    expect(modelLabel("lora:night")).toBe("מהיר + לשון הקודש");
    // מסך שני באותו דף אינו פונה שוב לשרת
    renderHook(() => useTrainedModels(true));
    expect(fetchSpy).toHaveBeenCalledTimes(1);
  });

  it("כישלון רגעי אינו נשמר: בחיבור הבא מנסים שוב", async () => {
    const fetchSpy = vi.fn((): Promise<Response> => Promise.reject(new Error("כבוי")));
    vi.stubGlobal("fetch", fetchSpy);
    const first = renderHook(() => useTrainedModels(true));
    await waitFor(() => expect(fetchSpy).toHaveBeenCalledTimes(1));
    first.unmount();
    fetchSpy.mockImplementation(() => answer(MODELS));
    const second = renderHook(() => useTrainedModels(true));
    await waitFor(() => expect(second.result.current.length).toBe(1));
  });
});
