import { describe, expect, it } from "vitest";
import {
  answerCurrent, currentItem, emptyQueue, mergeItems, next, progress, readingLine, recordings, selectItems,
  skipCurrent, undoLast, visibleReadings,
} from "./queue";
import type { ReviewItem } from "./types";

const item = (id: string, priority: number, extra: Partial<ReviewItem> = {}): ReviewItem => ({
  id, set_id: "zilberman", item_id: "lesson", set_title: "שיעור זילברמן", item_title: "שיעור זילברמן · 34 דקות",
  place_key: "r:" + id, kind: "ref", tier: "a", priority, why: "", context_before: [], place: id, context_after: [],
  readings: [], old_key: id, t0: priority, t1: priority + 1, clip_path: null, clip_t0: null, clip_t1: null,
  status: "open", conflict_note: null, ...extra,
});

const start = (items: ReviewItem[]) => next(mergeItems(emptyQueue(), items));

describe("התור", () => {
  it("לפי סדר החשד, ו'12 מתוך 87'", () => {
    let q = start([item("c", 2), item("a", 0), item("b", 1)]);
    expect(currentItem(q)?.id).toBe("a");
    expect(progress(q)).toEqual({ pos: 1, total: 3, done: 0 });
    q = answerCurrent(q, "ans-1");
    expect(currentItem(q)?.id).toBe("b");
    expect(progress(q)).toEqual({ pos: 2, total: 3, done: 1 });
  });

  it("דלג — לסוף התור", () => {
    let q = start([item("a", 0), item("b", 1), item("c", 2)]);
    q = skipCurrent(q);
    expect(currentItem(q)?.id).toBe("b");
    q = answerCurrent(q, "x");
    q = answerCurrent(q, "y");
    expect(currentItem(q)?.id).toBe("a");                // חזר בסוף
    expect(progress(q).total).toBe(3);
  });

  it("בטל — התשובה האחרונה חוזרת, והנוכחית חוזרת לראש התור", () => {
    let q = start([item("a", 0), item("b", 1), item("c", 2)]);
    q = answerCurrent(q, "ans-a");
    const { state, undone } = undoLast(q);
    expect(undone).toEqual({ itemId: "a", answerId: "ans-a" });
    expect(currentItem(state)?.id).toBe("a");
    expect(state.order[0]).toBe("b");
    expect(progress(state)).toEqual({ pos: 1, total: 3, done: 0 });
    expect(undoLast(start([item("a", 0)])).undone).toBeNull();
  });

  it("רענון מהענן: לא מקפיץ את השאלה הנוכחית ולא מחזיר מה שנענה", () => {
    let q = start([item("a", 0), item("b", 1), item("c", 2)]);
    q = answerCurrent(q, "1");                             // ענו על a, עכשיו b
    q = mergeItems(q, [item("a", 0), item("b", 1), item("c", 2), item("d", 3)]);
    expect(currentItem(q)?.id).toBe("b");
    expect(q.order).toEqual(["c", "d"]);
    // b הוכרע בינתיים במכשיר אחר — יורד מהתור
    q = mergeItems(q, [item("c", 2), item("d", 3)]);
    expect(q.current).toBeNull();
    expect(currentItem(next(q))?.id).toBe("c");
  });

  it("תשובות שממתינות לשליחה לא חוזרות אחרי פתיחה מחדש", () => {
    const q = next(mergeItems(emptyQueue(), [item("a", 0), item("b", 1)], ["a"]));
    expect(currentItem(q)?.id).toBe("b");
  });

  it("בחירת הקלטה ורמת חשד; רק מקומות פתוחים", () => {
    const items = [item("a", 0), item("b", 1, { tier: "b" }), item("c", 2, { status: "answered" }),
      item("d", 3, { set_id: "clean-gemara", item_id: "x" })];
    expect(selectItems(items, "zilberman/lesson").map(i => i.id)).toEqual(["a", "b"]);
    expect(selectItems(items, "zilberman/lesson", "b").map(i => i.id)).toEqual(["b"]);
    // 09.12.2026 — קטע לפי דקות: רק מקומות שמתחילים בתוך הקטע (הסוף לא כלול); מקום בלי זמן רק ב"כל ההקלטה"
    const timed = [item("x", 0, { t0: 30 }), item("y", 1, { t0: 60 }), item("z", 2, { t0: 119.9 }), item("w", 3, { t0: 120 }), item("n", 4, { t0: null })];
    expect(selectItems(timed, null, "", [1, 2]).map(i => i.id)).toEqual(["y", "z"]);
    expect(selectItems(timed, null, "", [0, 1]).map(i => i.id)).toEqual(["x"]);
    expect(selectItems(timed, null, "", null).map(i => i.id)).toEqual(["x", "y", "z", "w", "n"]);
    // 09.12.2026 — רק משמעותיים: בינוני ומעלה; מקום בלי דרגה לא מוסתר
    const rd = (rank: number) => [{ text: "א", key: "א", count: 1, families: [], names: [], is_ref: true, is_main: false, sev: { level: 0, label: "", why: "", rank } }];
    const graded = [item("q0", 0, { readings: rd(0) }), item("q1", 1, { readings: rd(1) }), item("q2", 2, { readings: rd(2) }), item("q4", 3, { readings: rd(4) }), item("old", 4)];
    expect(selectItems(graded, null, "", null, true).map(i => i.id)).toEqual(["q2", "q4", "old"]);
    expect(selectItems(graded, null, "", null, false).length).toBe(5);
    const recs = recordings(items);
    expect(recs.find(r => r.key === "zilberman/lesson")).toMatchObject({ total: 2, counts: { a: 1, b: 1, c: 0 } });
  });

  it("נוסחים: שישה ראשונים ו'עוד'; השורה 'כתבו כך'", () => {
    expect(visibleReadings([1, 2, 3, 4, 5, 6, 7], false).hidden).toBe(0);   // שבעה — מציגים הכול
    expect(visibleReadings([1, 2, 3, 4, 5, 6, 7, 8, 9], false)).toEqual({ shown: [1, 2, 3, 4, 5, 6], hidden: 3 });
    expect(readingLine({ count: 5, families: ["גוגל", "מילאי"], is_ref: false })).toBe("כתבו כך: 5 · גוגל, מילאי");
    expect(readingLine({ count: 0, families: [], is_ref: true })).toContain("אף נוסח");
  });
});
