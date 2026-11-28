import { describe, it, expect } from "vitest";
import {
  EMPTY_FILTER,
  isFilterActive,
  toggleSpeaker,
  toggleRole,
  speakerPasses,
  visibleSpeakers,
  rolesInUse,
  pruneFilter,
  filterSummary,
  readColorBySpeaker,
  writeColorBySpeaker,
  readTranscriptView,
  writeTranscriptView,
} from "./speakerFilter";

const SPEAKERS = ["דובר 1", "דובר 2", "דובר 3", "דובר 4"];
const ROLES = { "דובר 1": "teacher", "דובר 2": "student", "דובר 4": "student" };

function memory(initial: Record<string, string> = {}) {
  const data = { ...initial };
  return {
    getItem: (key: string) => (key in data ? data[key] : null),
    setItem: (key: string, value: string) => { data[key] = value; },
  };
}

describe("סינון דוברים בבחירה מרובה", () => {
  it("בלי סינון רואים את כולם", () => {
    expect(isFilterActive(EMPTY_FILTER)).toBe(false);
    expect(visibleSpeakers(EMPTY_FILTER, SPEAKERS, ROLES)).toEqual(SPEAKERS);
  });

  it("אפשר לבחור כמה דוברים יחד", () => {
    let filter = toggleSpeaker(EMPTY_FILTER, "דובר 1");
    filter = toggleSpeaker(filter, "דובר 3");
    expect(visibleSpeakers(filter, SPEAKERS, ROLES)).toEqual(["דובר 1", "דובר 3"]);
  });

  it("לחיצה שנייה על אותו דובר מסירה אותו מהבחירה", () => {
    let filter = toggleSpeaker(EMPTY_FILTER, "דובר 1");
    filter = toggleSpeaker(filter, "דובר 1");
    expect(isFilterActive(filter)).toBe(false);
  });

  it("הבחירה אינה משנה את האובייקט המקורי", () => {
    toggleSpeaker(EMPTY_FILTER, "דובר 1");
    expect(EMPTY_FILTER.speakers).toEqual([]);
  });
});

describe("סינון לפי סיווג", () => {
  it("בחירת סיווג מציגה את כל הדוברים שסווגו כך", () => {
    const filter = toggleRole(EMPTY_FILTER, "student");
    expect(visibleSpeakers(filter, SPEAKERS, ROLES)).toEqual(["דובר 2", "דובר 4"]);
  });

  it("דובר וסיווג יחד — מוצג מי שעונה על אחד מהם", () => {
    let filter = toggleSpeaker(EMPTY_FILTER, "דובר 3");
    filter = toggleRole(filter, "teacher");
    expect(visibleSpeakers(filter, SPEAKERS, ROLES)).toEqual(["דובר 1", "דובר 3"]);
  });

  it("דובר בלי סיווג אינו נכלל בסינון לפי סיווג", () => {
    const filter = toggleRole(EMPTY_FILTER, "teacher");
    expect(speakerPasses(filter, "דובר 3", ROLES)).toBe(false);
  });

  it("סיווג ריק אינו נבחר", () => {
    expect(toggleRole(EMPTY_FILTER, "")).toBe(EMPTY_FILTER);
  });

  it("רק סיווגים שבאמת ניתנו מוצעים לסינון, בלי כפילויות", () => {
    expect(rolesInUse(SPEAKERS, ROLES)).toEqual(["teacher", "student"]);
    expect(rolesInUse(SPEAKERS, {})).toEqual([]);
  });
});

describe("ניקוי סינון שהתיישן", () => {
  it("דובר שכבר אינו קיים יוצא מהסינון", () => {
    const filter = { speakers: ["דובר 1", "דובר 9"], roles: [] };
    expect(pruneFilter(filter, SPEAKERS, ROLES)).toEqual({ speakers: ["דובר 1"], roles: [] });
  });

  it("סיווג שהוסר מכל הדוברים יוצא מהסינון", () => {
    const filter = { speakers: [], roles: ["student", "guest"] };
    expect(pruneFilter(filter, SPEAKERS, ROLES).roles).toEqual(["student"]);
  });

  /* בלי זה סינון ישן היה מסתיר את כל התמלול אחרי זיהוי מחדש. */
  it("סינון שכולו התיישן חוזר להציג את כולם", () => {
    const pruned = pruneFilter({ speakers: ["דובר 9"], roles: ["guest"] }, SPEAKERS, ROLES);
    expect(isFilterActive(pruned)).toBe(false);
  });

  it("סינון תקין נשאר אותו אובייקט, כדי לא לגרום לרענון מיותר", () => {
    const filter = { speakers: ["דובר 1"], roles: ["student"] };
    expect(pruneFilter(filter, SPEAKERS, ROLES)).toBe(filter);
  });
});

describe("סיכום הסינון למשתמש", () => {
  it("בלי סינון אין מה לסכם", () => {
    expect(filterSummary(EMPTY_FILTER, SPEAKERS, ROLES)).toBeNull();
  });

  it("אומר כמה דוברים מוצגים מתוך כמה", () => {
    const filter = toggleRole(EMPTY_FILTER, "student");
    expect(filterSummary(filter, SPEAKERS, ROLES)).toBe("מוצגים 2 מתוך 4 דוברים");
  });

  it("סינון שלא מתאים לאף אחד נאמר במפורש", () => {
    expect(filterSummary({ speakers: [], roles: ["guest"] }, SPEAKERS, ROLES)).toBe("אף דובר אינו מתאים לסינון");
  });
});

describe("העדפות התצוגה", () => {
  it("צבעים דולקים כברירת מחדל, וההעדפה נשמרת", () => {
    const storage = memory();
    expect(readColorBySpeaker(storage)).toBe(true);
    writeColorBySpeaker(false, storage);
    expect(readColorBySpeaker(storage)).toBe(false);
  });

  it("תצוגת קריאה כברירת מחדל, וההעדפה נשמרת", () => {
    const storage = memory();
    expect(readTranscriptView(storage)).toBe("read");
    writeTranscriptView("edit", storage);
    expect(readTranscriptView(storage)).toBe("edit");
  });

  it("ערך משובש או אחסון חסום אינם מפילים את הדף", () => {
    expect(readTranscriptView(memory({ diarization_transcript_view: "משהו" }))).toBe("read");
    const broken = {
      getItem: () => { throw new Error("חסום"); },
      setItem: () => { throw new Error("חסום"); },
    };
    expect(readColorBySpeaker(broken)).toBe(true);
    expect(readTranscriptView(broken)).toBe("read");
    expect(() => writeColorBySpeaker(true, broken)).not.toThrow();
    expect(() => writeTranscriptView("read", broken)).not.toThrow();
  });
});
