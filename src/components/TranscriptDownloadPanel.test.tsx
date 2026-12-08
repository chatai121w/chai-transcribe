import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

const saved: Array<{ name: string; blob: Blob }> = [];
vi.mock("file-saver", () => ({ saveAs: (blob: Blob, name: string) => saved.push({ blob, name }) }));
vi.mock("@/hooks/useTranscriptFormatting", () => ({
  useTranscriptFormatting: () => ({ run: async (t: string) => t }),
}));

import { TranscriptDownloadPanel } from "./TranscriptDownloadPanel";

const words = [{ word: "אמר", start: 0, end: 0.4 }, { word: "רבי", start: 0.4, end: 0.9 }];

describe("אזור ההורדה בחלון ההגדרות", () => {
  beforeEach(() => { saved.length = 0; });

  it("בלי הקלטה שמורה מוצג רק 'תמלול בלבד'", () => {
    render(<TranscriptDownloadPanel text="אמר רבי" title="שיעור" />);
    expect(screen.getByText("תמלול בלבד")).toBeTruthy();
    expect(screen.queryByText("הקלטה בלבד")).toBeNull();
    expect(screen.queryByText("הקלטה ותמלול")).toBeNull();
    // בלי זמני מילים אין כתוביות
    expect(screen.queryByText("כתוביות (סוג נפוץ)")).toBeNull();
  });

  it("תמלול בלבד: טקסט פשוט יורד כקובץ טקסט בשם התמלול", async () => {
    render(<TranscriptDownloadPanel text="אמר רבי" title="שיעור" wordTimings={words} />);
    expect(screen.getByText("כתוביות (סוג נפוץ)")).toBeTruthy();
    fireEvent.click(screen.getByText("טקסט פשוט"));
    await waitFor(() => expect(saved.length).toBe(1));
    expect(saved[0].name).toBe("שיעור.txt");
    expect(await saved[0].blob.text()).toBe("אמר רבי");
  });

  it("הקלטה בלבד מורידה את קובץ ההקלטה כמו שהוא", async () => {
    const audio = new Blob(["abc"], { type: "audio/mpeg" });
    render(<TranscriptDownloadPanel text="אמר רבי" title="שיעור" getAudio={async () => ({ name: "שיעור.mp3", blob: audio })} />);
    fireEvent.click(screen.getByText("הקלטה בלבד"));
    fireEvent.click(screen.getByText("הורדת ההקלטה (הקובץ המקורי)"));
    await waitFor(() => expect(saved.length).toBe(1));
    expect(saved[0].name).toBe("שיעור.mp3");
    expect(saved[0].blob).toBe(audio);
  });

  it("הקלטה ותמלול: קובץ דחוס אחד שמכיל את ההקלטה ואת התמלול", async () => {
    const audio = new Blob(["abc"], { type: "audio/mpeg" });
    render(<TranscriptDownloadPanel text="אמר רבי" title="שיעור" wordTimings={words}
      getAudio={async () => ({ name: "שיעור.mp3", blob: audio })} />);
    fireEvent.click(screen.getByText("הקלטה ותמלול"));
    fireEvent.click(screen.getByText("הקלטה + כתוביות (סוג נפוץ)"));
    await waitFor(() => expect(saved.length).toBe(1));
    expect(saved[0].name).toBe("שיעור - הקלטה ותמלול.zip");
    const { default: JSZip } = await import("jszip");
    const zip = await JSZip.loadAsync(await saved[0].blob.arrayBuffer());
    expect(Object.keys(zip.files).sort()).toEqual(["שיעור.mp3", "שיעור.srt"]);
    expect(await zip.file("שיעור.srt")!.async("string")).toContain("00:00:00,000 --> ");
  });
});
