import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { CloudTranscript } from "@/hooks/useCloudTranscripts";
import type { FolderNode, FolderTreeNode } from "@/hooks/useFolderTree";
import type { TextVersion } from "./TextEditHistory";

const folderState: { folders: FolderNode[]; tree: FolderTreeNode[] } = { folders: [], tree: [] };

vi.mock("@/hooks/useFolderTree", () => ({
  useFolderTree: () => ({
    folders: folderState.folders,
    tree: folderState.tree,
    createFolder: vi.fn(),
    updateFolder: vi.fn(),
    moveFolder: vi.fn(),
  }),
}));
vi.mock("@/hooks/useCloudTranscripts", () => ({
  useCloudTranscripts: () => ({ updateTranscript: vi.fn() }),
}));
vi.mock("@/hooks/use-toast", () => ({ toast: vi.fn() }));
// רשימת הבחירה של ספריית הממשק אינה נפתחת בסביבת הבדיקה, ולכן מוחלפת כאן ברשימה רגילה
// שמקבלת את השם הנגיש מהכפתור הפותח, כמו שהיא מקבלת אותו באתר
vi.mock("@/components/ui/select", () => {
  const SelectTrigger = (_props: { "aria-label"?: string; children?: React.ReactNode }) => null;
  const SelectValue = () => null;
  const SelectContent = ({ children }: { children: React.ReactNode }) => <>{children}</>;
  const SelectItem = ({ value, children }: { value: string; children: React.ReactNode }) => <option value={value}>{children}</option>;
  const Select = ({ value, onValueChange, children }: { value: string; onValueChange: (value: string) => void; children: React.ReactNode }) => {
    const parts = React.Children.toArray(children) as React.ReactElement[];
    const trigger = parts.find((part) => part.type === SelectTrigger);
    const content = parts.find((part) => part.type === SelectContent);
    return (
      <select aria-label={trigger?.props["aria-label"]} value={value} onChange={(event) => onValueChange(event.target.value)}>
        {content?.props.children}
      </select>
    );
  };
  return { Select, SelectTrigger, SelectValue, SelectContent, SelectItem };
});

import { ComparisonSourceDialog } from "./ComparisonSourceDialog";

const DAY = 86_400_000;
const NOW = Date.now();

function folder(id: string, name: string): FolderNode {
  return {
    id, name, user_id: "u", parent_id: null, color: null, emoji: null, pinned: false, position: 0,
    drive_folder_id: null, drive_folder_name: null, drive_synced_at: null,
    created_at: new Date(NOW).toISOString(), updated_at: new Date(NOW).toISOString(),
  };
}

function transcript(id: string, title: string, engine: string, ageDays: number, extra: Partial<CloudTranscript> = {}): CloudTranscript {
  const iso = new Date(NOW - ageDays * DAY).toISOString();
  return {
    id, title, engine, user_id: "u", text: `טקסט של ${title}`, tags: [], notes: "", folder: "", folder_id: null,
    category: "", is_favorite: false, audio_file_path: null, created_at: iso, updated_at: iso, ...extra,
  };
}

// כמו שמקור הנתונים מחזיר: מהחדש לישן
const TRANSCRIPTS: CloudTranscript[] = [
  transcript("t1", "שיעור ראשון", "groq", 0, { folder_id: "f1" }),
  transcript("t2", "שיעור שני", "openai", 1, { audio_file_path: "a.webm" }),
  transcript("t3", "שיעור שלישי", "Groq Whisper", 3, { folder_id: "deleted-folder", folder: "תיקייה ישנה" }),
];

const VERSIONS: TextVersion[] = [
  { id: "v-old", text: "גרסה ישנה", timestamp: new Date(NOW - 5 * DAY), source: "original", engineLabel: "openai" },
  { id: "v-new", text: "גרסה חדשה", timestamp: new Date(NOW), source: "manual", engineLabel: "groq" },
];

function renderDialog(overrides: Partial<React.ComponentProps<typeof ComparisonSourceDialog>> = {}) {
  const props = {
    open: true,
    side: "base" as const,
    versions: VERSIONS,
    transcripts: TRANSCRIPTS,
    getVersionLabel: (version: TextVersion) => version.text,
    onOpenChange: vi.fn(),
    onSelectVersion: vi.fn(),
    onSelectTranscript: vi.fn(),
    ...overrides,
  };
  render(<ComparisonSourceDialog {...props} />);
  return props;
}

function visibleTitles() {
  return screen.getAllByText(/^שיעור /).map((element) => element.textContent);
}

describe("חלון בחירת המקור: מיון וסיווג", () => {
  beforeEach(() => {
    localStorage.clear();
    const root = folder("f1", "שיעורים");
    folderState.folders = [root];
    folderState.tree = [{ ...root, children: [], depth: 0 }];
  });

  it("ברירת המחדל מציגה את עץ התיקיות, ותיקייה שנמחקה לא מעלימה את ההקלטה", async () => {
    renderDialog();
    expect(screen.getByRole("combobox", { name: "מיון ההקלטות" })).toHaveValue("newest");
    expect(screen.getByRole("combobox", { name: "סיווג ההקלטות" })).toHaveValue("folder");
    expect(screen.getByRole("button", { name: "פתח את תיקיית שיעורים" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "תיקייה חדשה" })).toBeInTheDocument();
    expect(screen.getByText("ללא תיקייה")).toBeInTheDocument();
    // הסדר בברירת המחדל זהה לסדר שהגיע, וההקלטה שהתיקייה שלה נמחקה מופיעה תחת "ללא תיקייה"
    expect(visibleTitles()).toEqual(["שיעור שני", "שיעור שלישי"]);
    expect(screen.queryByRole("button", { name: /^קבוצה:/ })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "פתח את תיקיית שיעורים" }));
    expect(visibleTitles()).toEqual(["שיעור ראשון", "שיעור שני", "שיעור שלישי"]);
  });

  it("סיווג לפי מנוע מציג קבוצות בשמות עבריים, ובחירה בהקלטה קוראת לפעולת הבחירה וסוגרת", async () => {
    const user = userEvent.setup();
    const props = renderDialog();
    await user.selectOptions(screen.getByRole("combobox", { name: "סיווג ההקלטות" }), "engine");

    const groq = screen.getByRole("button", { name: "קבוצה: גרוק" });
    expect(groq).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("button", { name: "קבוצה: אופן איי איי" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "תיקייה חדשה" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^גרור את/ })).not.toBeInTheDocument();

    // שני הכתיבים של אותו מנוע באותה קבוצה, עם שם התיקייה ברכיב נפרד
    const groqGroup = screen.getByTestId("comparison-group-transcripts-groq");
    expect(within(groqGroup).getByText("שיעור ראשון")).toBeInTheDocument();
    expect(within(groqGroup).getByText("שיעור שלישי")).toBeInTheDocument();
    expect(within(groqGroup).getAllByTestId("comparison-transcript-folder").map((element) => element.textContent))
      .toEqual(["שיעורים", "תיקייה ישנה"]);

    await user.click(within(groqGroup).getByText("שיעור ראשון"));
    expect(props.onSelectTranscript).toHaveBeenCalledWith(TRANSCRIPTS[0]);
    expect(props.onOpenChange).toHaveBeenCalledWith(false);
  });

  it("כותרת קבוצה מקפלת ופותחת את הקבוצה", async () => {
    const user = userEvent.setup();
    renderDialog();
    await user.selectOptions(screen.getByRole("combobox", { name: "סיווג ההקלטות" }), "engine");
    const header = screen.getByRole("button", { name: "קבוצה: גרוק" });
    await user.click(header);
    expect(header).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("שיעור ראשון")).not.toBeInTheDocument();
    await user.click(header);
    expect(screen.getByText("שיעור ראשון")).toBeInTheDocument();
  });

  it("סיווג לפי תאריך מקבץ לפי תאריך היצירה", async () => {
    const user = userEvent.setup();
    renderDialog();
    await user.selectOptions(screen.getByRole("combobox", { name: "סיווג ההקלטות" }), "date");
    const headers = screen.getAllByRole("button", { name: /^קבוצה:/ }).map((element) => element.getAttribute("aria-label"));
    expect(headers).toEqual(["קבוצה: היום", "קבוצה: אתמול", "קבוצה: השבוע האחרון"]);
    expect(within(screen.getByTestId("comparison-group-transcripts-yesterday")).getByText("שיעור שני")).toBeInTheDocument();
  });

  it("מיון מהישן לחדש הופך את הסדר", async () => {
    const user = userEvent.setup();
    renderDialog();
    await user.selectOptions(screen.getByRole("combobox", { name: "סיווג ההקלטות" }), "date");
    expect(visibleTitles()).toEqual(["שיעור ראשון", "שיעור שני", "שיעור שלישי"]);
    await user.selectOptions(screen.getByRole("combobox", { name: "מיון ההקלטות" }), "oldest");
    expect(visibleTitles()).toEqual(["שיעור שלישי", "שיעור שני", "שיעור ראשון"]);
    const headers = screen.getAllByRole("button", { name: /^קבוצה:/ }).map((element) => element.getAttribute("aria-label"));
    expect(headers).toEqual(["קבוצה: השבוע האחרון", "קבוצה: אתמול", "קבוצה: היום"]);
  });

  it("במצב שמע מוצגות רק הקלטות עם קובץ שמע, גם אחרי סיווג", async () => {
    const user = userEvent.setup();
    renderDialog({ purpose: "audio", versions: [] });
    expect(screen.queryByRole("tab")).not.toBeInTheDocument();
    await user.selectOptions(screen.getByRole("combobox", { name: "סיווג ההקלטות" }), "engine");
    expect(visibleTitles()).toEqual(["שיעור שני"]);
    expect(screen.getAllByRole("button", { name: /^קבוצה:/ })).toHaveLength(1);
  });

  it("החיפוש מוצא גם לפי שם התיקייה ולפי השם העברי של המנוע", async () => {
    const user = userEvent.setup();
    renderDialog();
    const search = screen.getByRole("textbox", { name: "חיפוש מקור להשוואה" });
    await user.type(search, "שיעורים");
    expect(visibleTitles()).toEqual(["שיעור ראשון"]);
    await user.clear(search);
    await user.type(search, "גרוק");
    expect(visibleTitles()).toEqual(["שיעור ראשון", "שיעור שלישי"]);
  });

  it("החיפוש לא מוצא הקלטה בלי תיקייה ובלי מנוע לפי הכיתובים \"ללא תיקייה\" או \"המנוע לא נשמר\"", async () => {
    const user = userEvent.setup();
    const bare = transcript("t4", "שיעור רביעי", "", 2);
    renderDialog({ transcripts: [...TRANSCRIPTS, bare] });
    const search = screen.getByRole("textbox", { name: "חיפוש מקור להשוואה" });
    const titles = () => screen.queryAllByText(/^שיעור /).map((element) => element.textContent);
    await user.type(search, "לא");
    expect(titles()).not.toContain("שיעור רביעי");
    await user.clear(search);
    await user.type(search, "נשמר");
    expect(titles()).not.toContain("שיעור רביעי");
    // ערכים אמיתיים עדיין נמצאים
    await user.clear(search);
    await user.type(search, "רביעי");
    expect(titles()).toEqual(["שיעור רביעי"]);
  });

  it("מיון לפי שם עם סיווג לפי תאריך: \"היום\" לפני \"אתמול\"", async () => {
    const user = userEvent.setup();
    renderDialog();
    await user.selectOptions(screen.getByRole("combobox", { name: "סיווג ההקלטות" }), "date");
    await user.selectOptions(screen.getByRole("combobox", { name: "מיון ההקלטות" }), "name");
    const headers = screen.getAllByRole("button", { name: /^קבוצה:/ }).map((element) => element.getAttribute("aria-label"));
    expect(headers).toEqual(["קבוצה: היום", "קבוצה: אתמול", "קבוצה: השבוע האחרון"]);
  });

  it("שורת ההקלטה מציגה את השם העברי של המנוע ואת תאריך היצירה, שלפיו ממיינים", async () => {
    const user = userEvent.setup();
    const created = new Date(NOW - 10 * DAY);
    const edited = transcript("t5", "שיעור חמישי", "Local CUDA (ivrit-ai/whisper-large-v3-ct2)", 10, { updated_at: new Date(NOW).toISOString() });
    const missing = transcript("t6", "שיעור שישי", "", 0);
    renderDialog({ transcripts: [edited, missing] });
    await user.selectOptions(screen.getByRole("combobox", { name: "סיווג ההקלטות" }), "engine");
    const row = screen.getByText("שיעור חמישי").parentElement as HTMLElement;
    expect(row).toHaveTextContent(`השרת המקומי · עברית, מדויק · ${created.toLocaleDateString("he-IL")}`);
    expect(row).not.toHaveTextContent("Local CUDA");
    // ערך ריק ממשיך להיות מוצג כמו קודם
    expect(screen.getByText("שיעור שישי").parentElement).toHaveTextContent("לא ידוע ·");
  });

  it("הקלטה בתיקייה שקיימת ברשימה אבל לא בעץ מוצגת תחת \"ללא תיקייה\"", async () => {
    const parentGone = { ...folder("f-child", "תיקיית בן"), parent_id: "f-deleted-parent" };
    folderState.folders = [...folderState.folders, parentGone];
    const hidden = transcript("t7", "שיעור שביעי", "groq", 0, { folder_id: "f-child" });
    renderDialog({ transcripts: [hidden] });
    expect(screen.getByText("ללא תיקייה")).toBeInTheDocument();
    expect(visibleTitles()).toEqual(["שיעור שביעי"]);
  });

  it("הבחירה נשמרת בדפדפן ונקראת ממנו בפתיחה הבאה", async () => {
    const user = userEvent.setup();
    renderDialog();
    await user.selectOptions(screen.getByRole("combobox", { name: "סיווג ההקלטות" }), "engine");
    await user.selectOptions(screen.getByRole("combobox", { name: "מיון ההקלטות" }), "name");
    expect(JSON.parse(localStorage.getItem("comparison_source_view_v1") || "{}")).toEqual({ sort: "name", grouping: "engine" });

    cleanup();
    renderDialog();
    expect(screen.getByRole("combobox", { name: "מיון ההקלטות" })).toHaveValue("name");
    expect(screen.getByRole("combobox", { name: "סיווג ההקלטות" })).toHaveValue("engine");
    expect(screen.getByRole("button", { name: "קבוצה: גרוק" })).toBeInTheDocument();
  });

  it("אחסון חסום בדפדפן לא מפיל את החלון", async () => {
    const user = userEvent.setup();
    const getItem = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("חסום"); });
    const setItem = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("חסום"); });
    try {
      renderDialog();
      expect(screen.getByRole("combobox", { name: "סיווג ההקלטות" })).toHaveValue("folder");
      await user.selectOptions(screen.getByRole("combobox", { name: "סיווג ההקלטות" }), "engine");
      expect(screen.getByRole("button", { name: "קבוצה: גרוק" })).toBeInTheDocument();
    } finally {
      getItem.mockRestore();
      setItem.mockRestore();
    }
  });

  it("לשונית הגרסאות: רשימה אחת בברירת המחדל, וקבוצות מנוע עם אותם כרטיסים אחרי סיווג", async () => {
    const user = userEvent.setup();
    const props = renderDialog();
    await user.click(screen.getByRole("tab", { name: "גרסאות קיימות" }));
    const ids = () => screen.getAllByTestId(/^comparison-version-/).map((element) => element.getAttribute("data-testid"));
    expect(ids()).toEqual(["comparison-version-v-old", "comparison-version-v-new"]);

    await user.selectOptions(screen.getByRole("combobox", { name: "סיווג ההקלטות" }), "engine");
    expect(screen.getByRole("button", { name: "קבוצה: גרוק" })).toBeInTheDocument();
    expect(within(screen.getByTestId("comparison-group-versions-openai")).getByTestId("comparison-version-v-old")).toBeInTheDocument();

    // בסיווג לפי תאריך המיון מהחדש לישן חל גם על הגרסאות
    await user.selectOptions(screen.getByRole("combobox", { name: "סיווג ההקלטות" }), "date");
    expect(ids()).toEqual(["comparison-version-v-new", "comparison-version-v-old"]);

    await user.click(screen.getByTestId("comparison-version-v-old"));
    expect(props.onSelectVersion).toHaveBeenCalledWith("v-old");
    expect(props.onOpenChange).toHaveBeenCalledWith(false);
  });
});
