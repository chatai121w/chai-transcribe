import { describe, expect, it } from "vitest";
import {
  answerCurrent, answerItem, backTo, reopenItem, currentItem, emptyQueue, mergeItems, next, progress, readingLine, recordings, selectItems,
  skipCurrent, passCurrent, undoLast, visibleReadings, checkedLine, checkedRanges } from "./queue";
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
    // 09.12.2026 — קבוצות מיוחדות: "הטקסט שלנו לבד" ו"מדגם אקראי"
    const fl = (flags: object) => [{ text: "א", key: "א", count: 1, families: [], names: [], is_ref: true, is_main: false, flags }];
    const marked = [item("al", 0, { readings: fl({ alone: true }) }), item("sm", 1, { readings: fl({ sample: true }) }),
      item("both", 2, { readings: fl({ alone: true, sample: true }) }), item("none", 3)];
    expect(selectItems(marked, null, "", null, false, "alone").map(i => i.id)).toEqual(["al", "both"]);
    expect(selectItems(marked, null, "", null, false, "sample").map(i => i.id)).toEqual(["sm", "both"]);
    expect(selectItems(marked, null, "", null, false, "").length).toBe(4);
    // 10.12.2026 — "שיהיה אקראי כולל הכול": במדגם האקראי "רק משמעותיים" לא מסתיר מקומות קלים; בשאר הקבוצות כן
    const both = (rank: number, flags: object) => [{ ...rd(rank)[0], flags }];
    const mixed = [item("light", 0, { readings: both(0, { sample: true, alone: true }) }), item("heavy", 1, { readings: both(4, { sample: true, alone: true }) })];
    expect(selectItems(mixed, null, "", null, true, "sample").map(i => i.id)).toEqual(["light", "heavy"]);
    expect(selectItems(mixed, null, "", null, true, "alone").map(i => i.id)).toEqual(["heavy"]);
    expect(selectItems(mixed, null, "", null, true, "").map(i => i.id)).toEqual(["heavy"]);
    const recs = recordings(items);
    expect(recs.find(r => r.key === "zilberman/lesson")).toMatchObject({ total: 2, counts: { a: 1, b: 1, c: 0 } });
  });

  it("הקודם (10.12.2026): חוזרים לשאלה שנענתה — היא נפתחת, \"הבא\" משאיר את התשובה, והנוכחית חוזרת לראש התור", () => {
    let q = start([item("a", 0), item("b", 1), item("c", 2)]);
    q = answerCurrent(q, "op-a");                                   // ענינו על a, עכשיו b
    expect(currentItem(q)?.id).toBe("b");
    const { state, resume, answerId } = backTo(q, "a");
    expect(currentItem(state)?.id).toBe("a");
    expect(answerId).toBe("op-a");
    expect(state.answered).not.toContain("a");
    expect(state.history.map(h => h.itemId)).not.toContain("a");    // "בטל" לא יבטל אותה פעמיים
    expect(state.order[0]).toBe("b");                               // הנוכחית חוזרת לראש התור
    expect(progress(state).done).toBe(progress(q).done - 1);
    // "הבא" בלי שינוי: התשובה נשארת, וחוזרים לאותה שאלה שהיינו בה
    expect(currentItem(resume!)?.id).toBe("b");
    expect(resume!.answered).toContain("a");
    expect(resume!.history).toContainEqual({ itemId: "a", answerId: "op-a" });
    expect(progress(resume!).done).toBe(progress(q).done);
    // שאלה שדילגנו עליה: פשוט חוזרת להיות הנוכחית, בלי תשובה להחליף
    const skipped = skipCurrent(q);                                 // דילגנו על b, עכשיו c
    const back = backTo(skipped, "b");
    expect(currentItem(back.state)?.id).toBe("b");
    expect(back.resume).toBeNull();
    expect(back.state.order.filter(x => x === "b")).toEqual([]);    // לא כפולה בתור
    // שאלה שהיא כבר הנוכחית, או שאינה קיימת — אין שינוי
    expect(backTo(q, "b").state).toBe(q);
    expect(backTo(q, "zzz").state).toBe(q);
  });

  it("נוסחים: שישה ראשונים ו'עוד'; השורה 'כתבו כך'", () => {
    expect(visibleReadings([1, 2, 3, 4, 5, 6, 7], false).hidden).toBe(0);   // שבעה — מציגים הכול
    expect(visibleReadings([1, 2, 3, 4, 5, 6, 7, 8, 9], false)).toEqual({ shown: [1, 2, 3, 4, 5, 6], hidden: 3 });
    expect(readingLine({ count: 5, families: ["גוגל", "מילאי"], is_ref: false })).toBe("כתבו כך: 5 · גוגל, מילאי");
    expect(readingLine({ count: 0, families: [], is_ref: true })).toContain("אף נוסח");
  });
});

describe("אילו דקות כבר נבדקו (09.12.2026)", () => {
  const rd = (rank: number) => [{ text: "א", key: "א", count: 1, families: [], names: [], is_ref: true, is_main: false, sev: { level: 0, label: "", why: "", rank } }];
  const open = (sec: number, rank = 3) => ({ t0: sec, readings: rd(rank) });
  const done = (...secs: number[]) => secs.map(t0 => ({ t0 }));

  it("דקה בדוקה = לא נשאר בה מקום משמעותי פתוח; הקטע מוצג מדקה עד דקה, והסוף לא כלול", () => {
    // המקרה של המשתמש: ענה על דקות 1 עד 3; בדקה 1 נשאר מקום קל; דקות 0 ו-4 עוד פתוחות
    const r = checkedRanges([open(30), open(79.8, 1), open(250)], done(74, 128, 137, 146, 178, 200, 230));
    expect(r).toEqual([{ from: 1, to: 4, done: 7, light: 1 }]);
    expect(checkedLine(r)).toBe("כבר נבדקו: דקות 1–4 (נשאר מקום קל אחד)");
  });

  it("מקום משמעותי פתוח שובר את הקטע; דקה בלי מקומות מחברת; קטע בלי עבודה לא מוצג", () => {
    const r = checkedRanges([open(190), open(600, 0), open(610, 1)], done(10, 130, 420, 540));
    // דקה 0 ודקה 2 נבדקו (דקה 1 ריקה ומחברת); דקה 3 פתוחה; 7 עד 9 נבדקו (8 ריקה); דקה 10: רק קלים, בלי עבודה
    expect(r).toEqual([{ from: 0, to: 3, done: 2, light: 0 }, { from: 7, to: 10, done: 2, light: 0 }]);
    expect(checkedLine(r)).toBe("כבר נבדקו: דקות 0–3 · 7–10");
    expect(checkedLine([{ from: 2, to: 5, done: 3, light: 4 }])).toBe("כבר נבדקו: דקות 2–5 (נשארו 4 מקומות קלים)");
  });

  it("בלי תשובות אין שורה; מקום בלי זמן לא מפיל; מקום בלי דרגה נחשב משמעותי", () => {
    expect(checkedRanges([open(10)], [])).toEqual([]);
    expect(checkedLine([])).toBe("");
    expect(checkedRanges([{ t0: null, readings: rd(4) }], [{ t0: null }, { t0: 70 }])).toEqual([{ from: 1, to: 2, done: 1, light: 0 }]);
    expect(checkedRanges([{ t0: 65, readings: [] }], done(70))).toEqual([]);
  });

  it("מעבר הלאה בלי תשובה (מצב עריכה): לא חוזר לסוף התור, ולא נכנס לרשימת הביטולים", () => {
    let q = start([item("a", 0), item("b", 1), item("c", 2)]);
    q = passCurrent(q);                                   // "השאר" על א
    expect(currentItem(q)?.id).toBe("b");
    expect(q.history).toEqual([]);
    q = answerCurrent(q, "new-b");                        // תשובה חדשה על ב
    q = passCurrent(q);                                   // "השאר" על ג
    expect(currentItem(q)).toBeNull();                    // התור נגמר; א לא חזר
    const { state, undone } = undoLast(q);                // "בטל": רק התשובה שניתנה עכשיו, על ב
    expect(undone).toEqual({ itemId: "b", answerId: "new-b" });
    expect(undoLast(state).undone).toBeNull();            // ואין עוד מה לבטל: התשובות שרק עברו עליהן לא נגעו בהן
  });
});

describe("תשובה על מקום מתוך הטקסט המלא (09.12.2026)", () => {
  it("המקום יורד מהתור בלי להזיז את השאלה המוצגת, ולא נכנס לרשימת 'בטל'", () => {
    let q = start([item("a", 0), item("b", 1), item("c", 2)]);
    q = answerItem(q, "c");
    expect(currentItem(q)?.id).toBe("a");
    expect(q.order).toEqual(["b"]);
    expect(progress(q)).toMatchObject({ done: 1 });
    expect(q.history).toEqual([]);
    expect(answerItem(q, "c")).toBe(q);                                   // פעמיים על אותו מקום: בלי שינוי
    // רענון מהענן לא מחזיר את המקום לתור
    expect(mergeItems(q, [item("a", 0), item("b", 1), item("c", 2)]).order).toEqual(["b"]);
  });
  it("כשזו השאלה המוצגת, התור ממשיך לבאה", () => {
    const q = answerItem(start([item("a", 0), item("b", 1)]), "a");
    expect(currentItem(q)?.id).toBe("b");
  });
  it("ביטול מחזיר את המקום לתור", () => {
    const all = [item("a", 0), item("b", 1), item("c", 2)];
    let q = answerItem(start(all), "c");
    q = mergeItems(reopenItem(q, "c"), all);
    expect(q.order).toEqual(["b", "c"]);
    expect(progress(q)).toMatchObject({ done: 0 });
    expect(reopenItem(q, "zzz")).toBe(q);
  });
});
