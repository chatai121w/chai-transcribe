import { describe, expect, it } from "vitest";
import { answerText, buildMinutes, liveAnswers, statusText, type AnswerRow } from "./history";
import type { ReviewItem } from "./types";
import { OPS_KEY } from "./rules";

const item = (id: string, t0: number, over: Partial<ReviewItem> = {}): ReviewItem => ({
  id, set_id: "zil", item_id: "one", set_title: null, item_title: null, place_key: id, kind: "ref", tier: "b", priority: 0, why: "",
  context_before: [], place: "מילה", context_after: [], readings: [], old_key: null, t0, t1: t0 + 1, clip_path: null, clip_t0: null, clip_t1: null,
  status: "answered", conflict_note: null, ...over,
});
const ans = (id: string, it: ReviewItem, at: string, over: Partial<AnswerRow> = {}): AnswerRow => ({
  id, item_id: it.id, kind: "pick", chosen_text: "נכון", typed_text: null, certain: false, undo_of: null, answered_at: at, status: "applied", item: it, ...over,
});
const T = (hhmm: string) => `2026-12-09T${hhmm}:00.000Z`;

describe("נבדקו: התשובות שבתוקף (09.12.2026; החלוקה לשלבים בוטלה — לוח הדקות במקומה)", () => {
  const a = item("a", 70), b = item("b", 130), c = item("c", 200), d = item("d", 250);

  it("רק תשובות שבתוקף: בלי ביטולים, בלי מה שבוטל, בלי פעולות מיוחדות, ורק ההקלטה הזאת", () => {
    const rows: AnswerRow[] = [
      ans("1", a, T("10:00")), ans("2", b, T("10:01")),
      ans("u", b, T("10:02"), { kind: "undo", undo_of: "2" }),                       // התשובה על ב בוטלה
      ans("3", item("ops", 0, { place_key: OPS_KEY }), T("10:03"), { kind: "typed" }), // פעולה מיוחדת (כלל / תיקון מילה)
      ans("4", item("x", 10, { item_id: "other" }), T("10:04")),                       // הקלטה אחרת
      ans("1", a, T("10:00")),                                                         // אותה שורה פעמיים (ענן + הסבב)
    ];
    expect(liveAnswers(rows, "zil/one").map(x => x.id)).toEqual(["1"]);
  });

  it("לכל מקום רק התשובה האחרונה, עם הטקסט שלה", () => {
    const rows = [ans("1", a, T("10:00")), ans("u", a, T("10:05"), { kind: "undo", undo_of: "1" }),
      ans("2", a, T("10:06"), { kind: "typed", chosen_text: null, typed_text: "תיקון" })];
    const live = liveAnswers(rows, "zil/one");
    expect(live.map(x => [x.id, x.text])).toEqual([["2", "תיקון"]]);
    expect(answerText(live[0])).toBe("תיקון");
    expect(answerText({ kind: "unclear", text: "" })).toBe("לא ברור");
    expect(answerText({ kind: "pick", text: "" })).toBe("(כלום — המילים לא נאמרו)");
  });

  it("מצב התשובה: הוחל, מחכה למחשב, או לא הוחל עם ההערה", () => {
    const live = liveAnswers([ans("1", a, T("10:00")), ans("2", b, T("10:01"), { status: "pending" }), ans("3", c, T("10:02"), { status: "local" }),
      ans("4", d, T("10:03"), { status: "conflict", conflict_note: "כבר הוכרע אחרת" })], "zil/one");
    expect(live.map(statusText)).toEqual(["הוחל במחשב", "מחכה למחשב", "מחכה למחשב", "לא הוחל: כבר הוכרע אחרת"]);
  });

  it("ביטול שהמחשב לא ביצע (נדחה או דולג) לא מוריד את התשובה מהרשימה; ביטול שמחכה או בוצע כן", () => {
    const rows = [ans("1", a, T("10:00")), ans("2", b, T("10:01")), ans("3", c, T("10:02")), ans("4", d, T("10:03")),
      ans("u1", a, T("11:00"), { kind: "undo", undo_of: "1", status: "conflict" }),                       // נדחה: ההכרעה השתנתה בינתיים
      ans("u2", b, T("11:01"), { kind: "undo", undo_of: "2", status: "applied", apply_result: { skipped: true } }),   // "אין מה לבטל"
      ans("u3", c, T("11:02"), { kind: "undo", undo_of: "3", status: "applied" }),                        // בוצע
      ans("u4", d, T("11:03"), { kind: "undo", undo_of: "4", status: "pending" })];                       // מחכה למחשב
    expect(liveAnswers(rows, "zil/one").map(x => x.id)).toEqual(["1", "2"]);
  });

  it("שורה בענן שקיבלה מקום אחר: התשובה נשארת ברשימה, מסומנת שהמקום זז, עם המילים שעליהן ענו", () => {
    const reused = item("r1", 1725, { old_key: "יומו", place: "יומו.", status: "open" });
    const live = liveAnswers([ans("1", reused, T("10:19"), { chosen_text: "אפילו", old_key: "אפילו" }), ans("2", item("r2", 60, { old_key: "מה" }), T("10:20"), { old_key: "מה" })], "zil/one");
    expect(live.map(x => [x.id, x.moved, x.was])).toEqual([["1", true, "אפילו"], ["2", false, "מה"]]);
    expect(statusText(live[0])).toContain("המקום זז");
  });

  it("לפי דקות ההקלטה: דקה שנענתה ואין בה מקום פתוח היא 'בוצע'; דקה עם מקום פתוח 'נשאר'; ודקה בלי מקומות ריקה", () => {
    // תשובות בדקות 1, 2, 3 (שתיים בדקה 1); מקומות פתוחים בדקות 3 ו-5
    const live = liveAnswers([ans("1", a, T("10:00")), ans("2", item("a2", 100), T("10:05")), ans("3", b, T("10:01")), ans("4", c, T("10:02"))], "zil/one");
    const mins = buildMinutes(live, [190, 310, null]);
    expect(mins.map(m => m.minute)).toEqual([0, 1, 2, 3, 4, 5]);
    expect(mins.map(m => m.state)).toEqual(["empty", "done", "done", "partial", "empty", "open"]);
    expect(mins[1].answers.map(x => x.id)).toEqual(["1", "2"]);          // לפי הסדר בהקלטה (70 שניות, אחר כך 100)
    expect([mins[3].open, mins[5].open]).toEqual([1, 1]);
    expect(buildMinutes([], [])).toEqual([]);
  });

  it("תשובה שהמקום שלה זז אינה משויכת לדקה (הזמן שבשורה הוא של מקום אחר)", () => {
    const reused = item("r1", 1725, { old_key: "יומו" });
    const live = liveAnswers([ans("1", reused, T("10:19"), { old_key: "אפילו" }), ans("2", a, T("10:20"))], "zil/one");
    const mins = buildMinutes(live, []);
    expect(mins.filter(m => m.answers.length).map(m => m.minute)).toEqual([1]);
    expect(live.filter(x => x.moved).map(x => x.id)).toEqual(["1"]);
  });
});
