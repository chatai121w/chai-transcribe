import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, act } from "@testing-library/react";
import {
  parseMarkingSettings,
  createMarkingSettingsStore,
  DEFAULT_MARKING_SETTINGS,
  MARKING_SETTINGS_KEY,
  markingSettingsStore,
  type SettingsStorage,
} from "./markingSettings";

// הבדיקות כאן לא צריכות ענן ולא ניתוח מילים — רק את הבדיקה המקומית המיידית
vi.mock("@/integrations/supabase/client", () => ({
  supabase: { functions: { invoke: vi.fn() }, auth: { getUser: vi.fn(async () => ({ data: { user: null } })) }, from: vi.fn() },
}));
vi.mock("@/utils/dictaApi", () => ({ analyzeMorphology: vi.fn() }));

import { useTextMarking } from "@/hooks/useTextMarking";
import { TextMarkingOverlay } from "@/components/TextMarkingOverlay";

function memoryStorage(initial: Record<string, string> = {}): SettingsStorage & { data: Record<string, string> } {
  const data = { ...initial };
  return {
    data,
    getItem: (key) => (key in data ? data[key] : null),
    setItem: (key, value) => { data[key] = value; },
  };
}

describe("קריאת הגדרות סימון שנשמרו", () => {
  it("בלי ערך שמור מתקבלות ברירות המחדל", () => {
    expect(parseMarkingSettings(null)).toEqual(DEFAULT_MARKING_SETTINGS);
  });

  it("ערך שמור גובר על ברירת המחדל, ושדה חסר מקבל ברירת מחדל", () => {
    const parsed = parseMarkingSettings(JSON.stringify({ localSpellCheck: false }));
    expect(parsed).toEqual({ ...DEFAULT_MARKING_SETTINGS, localSpellCheck: false });
  });

  it("ערך פגום או שדה שאינו כן/לא לא מכבים סימון", () => {
    expect(parseMarkingSettings("{לא תקין")).toEqual(DEFAULT_MARKING_SETTINGS);
    expect(parseMarkingSettings(JSON.stringify({ showUnknown: "false", extra: 1 }))).toEqual(DEFAULT_MARKING_SETTINGS);
  });
});

describe("מחסן הגדרות הסימון המשותף", () => {
  it("שינוי נשמר באחסון ונטען שוב אחרי ריענון", () => {
    const storage = memoryStorage();
    const store = createMarkingSettingsStore(() => storage);
    store.set((s) => ({ ...s, showDuplicates: false }));
    expect(JSON.parse(storage.data[MARKING_SETTINGS_KEY]).showDuplicates).toBe(false);

    // ריענון הדף = מחסן חדש שקורא מאותו אחסון
    const afterReload = createMarkingSettingsStore(() => storage);
    expect(afterReload.get().showDuplicates).toBe(false);
  });

  it("כל המאזינים מקבלים הודעה על שינוי, ושינוי שאינו משנה דבר לא מודיע", () => {
    const store = createMarkingSettingsStore(() => memoryStorage());
    const first = vi.fn();
    const second = vi.fn();
    store.subscribe(first);
    const stop = store.subscribe(second);
    store.set((s) => ({ ...s, showContext: true }));
    expect(first).toHaveBeenCalledTimes(1);
    expect(second).toHaveBeenCalledTimes(1);

    stop();
    store.set((s) => ({ ...s }));
    store.set((s) => ({ ...s, showContext: false }));
    expect(first).toHaveBeenCalledTimes(2);
    expect(second).toHaveBeenCalledTimes(1);
  });

  it("כשהאחסון חסום ההגדרות עדיין עובדות בזיכרון", () => {
    const broken: SettingsStorage = {
      getItem: () => { throw new Error("חסום"); },
      setItem: () => { throw new Error("חסום"); },
    };
    const store = createMarkingSettingsStore(() => broken);
    expect(store.get()).toEqual(DEFAULT_MARKING_SETTINGS);
    store.set((s) => ({ ...s, showGrammar: false }));
    expect(store.get().showGrammar).toBe(false);
  });
});

/** מדמה את עמודת המראה: מציגה את סוג הסימון שהיא נותנת למילה הראשונה. */
function MirrorColumn({ words }: { words: string[] }) {
  const marking = useTextMarking(words);
  return <span data-testid="mirror-style">{marking.getWordMarkingStyle(0)}</span>;
}

describe("מתג בחלונית הגדרות הסימון משפיע גם על עמודת המראה", () => {
  it("כיבוי הבדיקה המקומית בחלונית מוריד את הקו הגלי מעמודת המראה ונשמר בדפדפן", async () => {
    localStorage.removeItem(MARKING_SETTINGS_KEY);
    act(() => markingSettingsStore.set({ ...DEFAULT_MARKING_SETTINGS }));
    // מילה באותיות לטיניות מסומנת בבדיקה המקומית המיידית
    const words = ["hello", "שלום"];
    render(
      <>
        <TextMarkingOverlay text={words.join(" ")} onTextChange={() => {}} toolbarOnly />
        <MirrorColumn words={words} />
      </>,
    );
    expect(screen.getByTestId("mirror-style").textContent).toContain("decoration-wavy");

    fireEvent.click(screen.getByRole("button", { name: /הגדרות סימון/ }));
    const localSwitch = await screen.findAllByRole("switch");
    // המתג הראשון בחלונית הוא "בדיקה מקומית מיידית"
    act(() => { fireEvent.click(localSwitch[0]); });

    expect(screen.getByTestId("mirror-style").textContent).toBe("");
    expect(JSON.parse(localStorage.getItem(MARKING_SETTINGS_KEY) ?? "{}").localSpellCheck).toBe(false);
  });
});
