import { describe, expect, it } from "vitest";
import { makeAnswer, MemoryStore, Outbox, SendError } from "./outbox";
import type { AnswerOp } from "./types";

const op = (n: number, extra: Partial<AnswerOp> = {}) =>
  makeAnswer({ item_id: "item-" + n, kind: "pick", chosen_text: "נוסח " + n, ...extra }, new Date(Date.UTC(2026, 11, 8, 10, 0, n)));

describe("תיבת היציאה", () => {
  it("בלי חיבור — נשמר, ונשלח לפי הסדר כשהחיבור חוזר", async () => {
    let online = false;
    const sent: string[] = [];
    const box = new Outbox(new MemoryStore(), async o => {
      if (!online) throw new SendError("אין חיבור", true);
      sent.push(o.chosen_text!);
      return "ok";
    });
    await box.add(op(2));
    await box.add(op(1));
    const r1 = await box.flush();
    expect(r1.sent).toEqual([]);
    expect(r1.waiting).toBe(2);
    expect(r1.stoppedOnError).toBe("אין חיבור");
    online = true;
    const r2 = await box.flush();
    expect(sent).toEqual(["נוסח 1", "נוסח 2"]);           // לפי זמן התשובה
    expect(r2.waiting).toBe(0);
  });

  it("שליחה חוזרת (כבר קיים בענן) נחשבת הצלחה", async () => {
    const box = new Outbox(new MemoryStore(), async () => "duplicate");
    await box.add(op(1));
    expect((await box.flush()).sent.length).toBe(1);
    expect((await box.pending()).length).toBe(0);
  });

  it("שגיאה קבועה לא תוקעת את השאר", async () => {
    const box = new Outbox(new MemoryStore(), async o => {
      if (o.chosen_text === "נוסח 1") throw new SendError("המקום נמחק", false);
      return "ok";
    });
    await box.add(op(1));
    await box.add(op(2));
    const r = await box.flush();
    expect(r.dropped.map(d => d.reason)).toEqual(["המקום נמחק"]);
    expect(r.sent.length).toBe(1);
  });

  it("בטל לפני שליחה — יוצא מהתיבה", async () => {
    const box = new Outbox(new MemoryStore(), async () => { throw new SendError("אין חיבור", true); });
    const a = op(1);
    await box.add(a);
    expect(await box.withdraw(a.id)).toBe(true);
    expect(await box.withdraw(a.id)).toBe(false);
    expect((await box.pending()).length).toBe(0);
  });

  it("שתי קריאות בבת אחת — שליחה אחת", async () => {
    let calls = 0;
    const box = new Outbox(new MemoryStore(), async () => { calls++; await new Promise(r => setTimeout(r, 5)); return "ok"; });
    await box.add(op(1));
    await Promise.all([box.flush(), box.flush()]);
    expect(calls).toBe(1);
  });

  it("מונה הממתינות מתעדכן", async () => {
    const seen: number[] = [];
    const box = new Outbox(new MemoryStore(), async () => "ok");
    box.onChange(n => seen.push(n));
    await box.add(op(1));
    await box.flush();
    expect(seen).toEqual([1, 0]);
  });

  it("תשובה: מזהה מהטלפון, 'ודאי' לא נשמר ל'לא ברור'", () => {
    const a = makeAnswer({ item_id: "x", kind: "unclear", certain: true });
    expect(a.certain).toBe(false);
    expect(a.id).toMatch(/^[0-9a-f-]{36}$/);
    expect(makeAnswer({ item_id: "x", kind: "pick", certain: true, names: Array(12).fill("n") }).names.length).toBe(8);
  });

  it("מה שנכנס לתיבה בזמן שליחה נשלח מיד אחריה (ביטול ואחריו תשובה חדשה), ולא מחכה לפעם הבאה", async () => {
    const sent: string[] = [];
    let release: () => void = () => undefined;
    const gate = new Promise<void>(r => { release = r; });
    const box = new Outbox(new MemoryStore(), async o => { if (o.kind === "undo") await gate; sent.push(o.kind); return "ok"; });
    await box.add(op(1, { kind: "undo", undo_of: "x", chosen_text: null }));
    const first = box.flush();                            // השליחה של הביטול התחילה
    await box.add(op(2));                                 // התשובה החדשה נכנסת בזמן שהביטול בדרך
    const second = box.flush();                           // מקבלת את אותה שליחה
    release();
    await Promise.all([first, second]);
    expect(sent).toEqual(["undo", "pick"]);               // שתיהן נשלחו, לפי הסדר
    expect((await box.pending()).length).toBe(0);
  });

  it("משיכה של מזהה שאינו בתיבה חוזרת מיד, גם בזמן שליחה", async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>(r => { release = r; });
    const box = new Outbox(new MemoryStore(), async () => { await gate; return "ok"; });
    await box.add(op(1));
    const flushing = box.flush();
    const got = await Promise.race([box.withdraw("כבר-נשלח-מזמן"), new Promise(r => setTimeout(() => r("נתקע"), 200))]);
    expect(got).toBe(false);
    release();
    await flushing;
  });
});
