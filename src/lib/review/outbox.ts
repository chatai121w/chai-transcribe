/**
 * תיבת היציאה של התשובות (08.12.2026): כל תשובה נשמרת קודם בטלפון, ונשלחת לענן לפי הסדר כשיש חיבור.
 *
 * - בלי חיבור (או תקלת רשת / שרת) — נעצרים ומנסים שוב אחר כך; שום תשובה לא הולכת לאיבוד.
 * - שליחה חוזרת של אותה תשובה (המזהה נוצר בטלפון) — הענן אומר "כבר קיים", וזה נחשב הצלחה.
 * - שגיאה קבועה (למשל המקום נמחק מהענן) — התשובה יוצאת מהתיבה ומדווחת, כדי לא לתקוע את השאר.
 * - "בטל" לתשובה שעוד לא נשלחה — פשוט מוציאים אותה מהתיבה.
 * האחסון מוזרק: בדפדפן — IndexedDB (storage.ts), בבדיקות — זיכרון.
 */
import type { AnswerOp } from "./types";

export interface OutboxStore {
  all(): Promise<AnswerOp[]>;
  put(op: AnswerOp): Promise<void>;
  remove(id: string): Promise<void>;
}

export type SendResult = "ok" | "duplicate";

/** שגיאה מהשליחה. retry=true — לנסות שוב אחר כך (רשת, שרת, התחברות שפגה). */
export class SendError extends Error {
  constructor(message: string, readonly retry: boolean) {
    super(message);
  }
}

export interface FlushReport {
  sent: string[];
  dropped: { op: AnswerOp; reason: string }[];
  waiting: number;
  stoppedOnError: string | null;
}

export class MemoryStore implements OutboxStore {
  private rows: AnswerOp[] = [];
  async all() { return [...this.rows]; }
  async put(op: AnswerOp) { this.rows = this.rows.filter(r => r.id !== op.id).concat([op]); }
  async remove(id: string) { this.rows = this.rows.filter(r => r.id !== id); }
}

export class Outbox {
  private flushing: Promise<FlushReport> | null = null;
  private listeners = new Set<(n: number) => void>();

  constructor(private store: OutboxStore, private send: (op: AnswerOp) => Promise<SendResult>) {}

  onChange(fn: (pending: number) => void): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  private async notify() {
    const n = (await this.store.all()).length;
    this.listeners.forEach(fn => fn(n));
  }

  async pending(): Promise<AnswerOp[]> {
    return (await this.store.all()).sort((a, b) => a.answered_at.localeCompare(b.answered_at));
  }

  async add(op: AnswerOp): Promise<void> {
    await this.store.put(op);
    await this.notify();
  }

  /** מוציא תשובה שעוד לא נשלחה. מחזיר true אם הייתה בתיבה. */
  async withdraw(id: string): Promise<boolean> {
    // מזהה שאינו בתיבה (כבר נשלח מזמן): אין למה לחכות. מזהה שבתיבה בזמן שליחה: מחכים שתסתיים, כדי לדעת אם נשלח
    if (!(await this.store.all()).some(r => r.id === id)) return false;
    if (this.flushing) await this.flushing.catch(() => undefined);
    const had = (await this.store.all()).some(r => r.id === id);
    if (had) {
      await this.store.remove(id);
      await this.notify();
    }
    return had;
  }

  /** שולח את כל מה שבתיבה, לפי הסדר. קריאה כפולה בזמן שליחה מחזירה את אותה הבטחה. */
  flush(): Promise<FlushReport> {
    if (!this.flushing) {
      // מה שנכנס לתיבה בזמן השליחה (למשל תשובה חדשה מיד אחרי ביטול) נשלח מיד אחריה, ולא מחכה לפעם הבאה
      this.flushing = (async () => {
        let report = await this.run();
        for (let i = 0; i < 5 && !report.stoppedOnError && report.waiting > 0; i++) {
          const more = await this.run();
          report = { ...more, sent: [...report.sent, ...more.sent], dropped: [...report.dropped, ...more.dropped] };
        }
        return report;
      })().finally(() => { this.flushing = null; });
    }
    return this.flushing;
  }

  private async run(): Promise<FlushReport> {
    const report: FlushReport = { sent: [], dropped: [], waiting: 0, stoppedOnError: null };
    for (const op of await this.pending()) {
      try {
        await this.send(op);
        await this.store.remove(op.id);
        report.sent.push(op.id);
      } catch (e) {
        const err = e instanceof SendError ? e : new SendError(String((e as Error)?.message || e), true);
        if (err.retry) {
          report.stoppedOnError = err.message;
          break;
        }
        await this.store.remove(op.id);
        report.dropped.push({ op, reason: err.message });
      }
    }
    report.waiting = (await this.store.all()).length;
    await this.notify();
    return report;
  }
}

/** תשובה חדשה. המזהה נוצר כאן (גם בלי חיבור), כדי ששליחה חוזרת לא תכפיל. */
export function makeAnswer(fields: Omit<AnswerOp, "id" | "answered_at" | "device" | "undo_of" | "chosen_text" | "typed_text" | "names" | "old_key" | "certain"> &
  Partial<AnswerOp>, now: Date = new Date()): AnswerOp {
  return {
    id: fields.id ?? newId(),
    item_id: fields.item_id,
    kind: fields.kind,
    chosen_text: fields.chosen_text ?? null,
    typed_text: fields.typed_text ?? null,
    certain: !!fields.certain && fields.kind !== "unclear" && fields.kind !== "undo",
    names: (fields.names ?? []).slice(0, 8),
    old_key: fields.old_key ?? null,
    undo_of: fields.undo_of ?? null,
    device: fields.device ?? deviceLabel(),
    answered_at: now.toISOString(),
    label: fields.label,
  };
}

export function newId(): string {
  const c = (globalThis as { crypto?: Crypto }).crypto;
  if (c && typeof c.randomUUID === "function") return c.randomUUID();
  // גיבוי לדפדפן ישן: מזהה בצורה של uuid גרסה 4
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, ch => {
    const r = (Math.random() * 16) | 0;
    return (ch === "x" ? r : (r & 0x3) | 0x8).toString(16);
  });
}

export function deviceLabel(): string {
  if (typeof navigator === "undefined") return "בדיקה";
  const ua = navigator.userAgent || "";
  const m = ua.match(/Android [\d.]+; ([^;)]+)/);
  if (m) return ("טלפון " + m[1]).slice(0, 60);
  if (/iPhone|iPad/.test(ua)) return "טלפון אפל";
  return /Mobi/.test(ua) ? "טלפון" : "מחשב";
}
