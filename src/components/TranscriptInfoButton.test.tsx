import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { TranscriptInfoButton } from "./TranscriptInfoButton";

describe("סמל פרטי התמלול", () => {
  it("לחיצה פותחת חלון עם המנוע, השעה, מספר המילים ואורך השמע", () => {
    render(
      <TranscriptInfoButton
        transcript={{
          id: "t-1",
          title: "שיעור בערכין",
          text: "אמר רבי יוחנן כל הנהנה",
          engine: "Gemini (gemini-3.8-flash, מפתח אישי)",
          created_at: "2026-12-08T10:15:00Z",
          updated_at: "2026-12-08T11:00:00Z",
          word_timings: [{ word: "אמר", start: 0, end: 0.4 }, { word: "רבי", start: 0.4, end: 125 }],
          audio_file_path: "user/a.mp3",
          tags: ["גמרא"],
        }}
      />,
    );
    expect(screen.queryByText("פרטי התמלול")).toBeNull();
    fireEvent.click(screen.getByTestId("transcript-info"));
    expect(screen.getByText("פרטי התמלול")).toBeTruthy();
    expect(screen.getByText("Gemini (gemini-3.8-flash, מפתח אישי)")).toBeTruthy();
    expect(screen.getByText("שיעור בערכין")).toBeTruthy();
    expect(screen.getByText("5")).toBeTruthy(); // מילים
    expect(screen.getByText("2:05 דקות")).toBeTruthy(); // אורך השמע לפי חותמות הזמן
    expect(screen.getByText("שמורה בענן")).toBeTruthy();
    expect(screen.getByText("גמרא")).toBeTruthy();
  });

  it("שדה שלא נשמר מוצג כ'לא נשמר' ולא מנוחש", () => {
    render(<TranscriptInfoButton transcript={{ id: "t-2", text: "" }} />);
    fireEvent.click(screen.getByTestId("transcript-info"));
    expect(screen.getAllByText("לא נשמר").length).toBeGreaterThan(0);
    expect(screen.getByText("לא ידוע")).toBeTruthy();
  });
});
