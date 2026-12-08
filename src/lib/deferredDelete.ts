/**
 * מחיקה עם אפשרות ביטול.
 *
 * הפריט נעלם מהרשימה מיד, ומופיעה הודעה "השיעור נמחק" עם כפתור "בטל". המחיקה האמיתית
 * (בענן ובמחשב) נעשית רק כשהזמן עובר. ביטול מחזיר את הפריט בדיוק למקום שבו היה, ובלי
 * לגעת בתיקייה ובתגיות שלו, כי עד אז לא נמחק כלום.
 *
 * אם הדף נסגר לפני שהזמן עבר: רשימת המחיקות הממתינות נשמרת בזיכרון הדפדפן, ובכניסה
 * הבאה המחיקה מושלמת (מחיקה שזמנה עוד לא הגיע — מחכה לזמנה, ואם בוטלה בלשונית אחרת
 * בינתיים, היא לא מתבצעת).
 *
 * מחיקות שמתבקשות באותו רגע (בחירה מרובה, "נקה הכל") מתאחדות לקבוצה אחת: הודעה אחת,
 * ביטול אחד שמחזיר את כולן, ומחיקה אמיתית אחת.
 */

export const UNDO_DELETE_MS = 8000;
export const PENDING_DELETES_KEY = 'pending-transcript-deletes-v1';

export interface PendingDeleteRecord {
  batchId: string;
  userId: string;
  ids: string[];
  dueAt: number;
}

export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

export interface DeleteAnnouncement {
  batchId: string;
  count: number;
  /** מחזיר אמת אם הביטול הצליח (כלומר המחיקה עוד לא בוצעה) */
  undo: () => boolean;
}

export interface DeferredDeleteOptions {
  delayMs?: number;
  storage?: StorageLike | null;
  now?: () => number;
  /** המחיקה האמיתית */
  commit: (ids: string[]) => Promise<void>;
  /** הצגת ההודעה עם כפתור הביטול, פעם אחת לכל קבוצה */
  announce?: (announcement: DeleteAnnouncement) => void;
}

interface Batch {
  batchId: string;
  userId: string;
  ids: string[];
  restores: Array<() => void>;
  dueAt: number;
  timer: ReturnType<typeof setTimeout>;
  open: boolean;
}

// ─── הסתרה והחזרה למקום המדויק ─────────────────────────────────────────

export interface RemovedItem<T> {
  item: T;
  index: number;
  prevId: string | null;
  nextId: string | null;
}

/** מוציא את הפריטים מהרשימה אחד אחרי השני, וזוכר לכל אחד את שכניו. */
export function hideItems<T extends { id: string }>(list: T[], ids: Iterable<string>): { list: T[]; removed: RemovedItem<T>[] } {
  let current = list;
  const removed: RemovedItem<T>[] = [];
  for (const id of ids) {
    const index = current.findIndex((item) => item.id === id);
    if (index < 0) continue;
    removed.push({
      item: current[index],
      index,
      prevId: index > 0 ? current[index - 1].id : null,
      nextId: index < current.length - 1 ? current[index + 1].id : null,
    });
    current = [...current.slice(0, index), ...current.slice(index + 1)];
  }
  return { list: current, removed };
}

/**
 * מחזיר את הפריטים בסדר הפוך להוצאה: אחרי השכן שקדם לו, ואם הוא כבר לא ברשימה — לפני
 * השכן שאחריו, ואם גם הוא לא — באותו מספר מקום. פריט שכבר חזר לרשימה לא נכפל.
 */
export function restoreItems<T extends { id: string }>(list: T[], removed: RemovedItem<T>[]): T[] {
  const next = [...list];
  for (let i = removed.length - 1; i >= 0; i--) {
    const { item, index, prevId, nextId } = removed[i];
    if (next.some((existing) => existing.id === item.id)) continue;
    let at = -1;
    if (prevId !== null) {
      const prev = next.findIndex((existing) => existing.id === prevId);
      if (prev >= 0) at = prev + 1;
    }
    if (at < 0 && nextId !== null) {
      const after = next.findIndex((existing) => existing.id === nextId);
      if (after >= 0) at = after;
    }
    if (at < 0) at = Math.min(index, next.length);
    next.splice(at, 0, item);
  }
  return next;
}

// ─── התור ────────────────────────────────────────────────────────────────

export class DeferredDeleteQueue {
  private batches = new Map<string, Batch>();
  private openBatch: Batch | null = null;
  /** מזהים שהמחיקה האמיתית שלהם רצה עכשיו, או ממתינה מכניסה קודמת */
  private committing = new Set<string>();
  /** קבוצות שנוצרו בלשונית הזאת (כדי להבדיל אותן מרשומות של לשוניות אחרות) */
  private ownedBatchIds = new Set<string>();
  private readonly delayMs: number;
  private readonly storage: StorageLike | null;
  private readonly now: () => number;

  constructor(private readonly options: DeferredDeleteOptions) {
    this.delayMs = options.delayMs ?? UNDO_DELETE_MS;
    this.storage = options.storage ?? null;
    this.now = options.now ?? (() => Date.now());
  }

  /** האם הפריט ממתין למחיקה (ולכן אסור להציג אותו שוב, גם אם הוא חוזר מהענן) */
  isPending(id: string): boolean {
    if (this.committing.has(id)) return true;
    for (const batch of this.batches.values()) if (batch.ids.includes(id)) return true;
    return false;
  }

  /**
   * בקשת מחיקה. restore מחזיר את מה שהוסתר. בקשות באותו רגע מצטרפות לאותה קבוצה.
   * מחזיר את מזהה הקבוצה.
   */
  request(userId: string, ids: string[], restore: () => void): string | null {
    const fresh = [...new Set(ids)].filter((id) => !this.isPending(id));
    if (fresh.length === 0) return null;
    let batch = this.openBatch && this.openBatch.userId === userId ? this.openBatch : null;
    if (!batch) {
      const batchId = `${this.now()}-${Math.random().toString(36).slice(2, 10)}`;
      const dueAt = this.now() + this.delayMs;
      batch = {
        batchId,
        userId,
        ids: [],
        restores: [],
        dueAt,
        open: true,
        timer: setTimeout(() => { void this.commitBatch(batchId); }, this.delayMs),
      };
      this.batches.set(batchId, batch);
      this.openBatch = batch;
      // הקבוצה נסגרת אחרי שכל הבקשות של אותו רגע הצטרפו, ואז מוצגת הודעה אחת
      setTimeout(() => this.closeBatch(batchId), 0);
    }
    batch.ids.push(...fresh);
    batch.restores.push(restore);
    this.persist();
    return batch.batchId;
  }

  /** ביטול: מחזיר את הפריטים. שקר אם המחיקה כבר בוצעה. */
  undo(batchId: string): boolean {
    const batch = this.batches.get(batchId);
    if (!batch) return false;
    clearTimeout(batch.timer);
    this.batches.delete(batchId);
    if (this.openBatch === batch) this.openBatch = null;
    this.persist();
    for (let i = batch.restores.length - 1; i >= 0; i--) batch.restores[i]();
    return true;
  }

  /**
   * בכניסה לאתר: משלים מחיקות שנשארו מכניסה קודמת (הדף נסגר לפני שהזמן עבר).
   * מחזיר את המזהים שבטיפול, כדי שהרשימה לא תציג אותם בינתיים.
   */
  resumeStored(userId: string): string[] {
    const mine = this.readStored().filter((record) => record.userId === userId && !this.batches.has(record.batchId));
    const handled: string[] = [];
    for (const record of mine) {
      record.ids.forEach((id) => { this.committing.add(id); handled.push(id); });
      const finish = async () => {
        // בוטלה בלשונית אחרת בזמן ההמתנה — לא מוחקים, ומחזירים להצגה
        if (!this.readStored().some((stored) => stored.batchId === record.batchId)) {
          record.ids.forEach((id) => this.committing.delete(id));
          return;
        }
        try {
          await this.options.commit(record.ids);
        } finally {
          record.ids.forEach((id) => this.committing.delete(id));
          this.removeStored(record.batchId);
        }
      };
      const wait = record.dueAt - this.now();
      if (wait <= 0) void finish();
      else setTimeout(() => { void finish(); }, wait);
    }
    return handled;
  }

  /** לבדיקות ולסגירה: כמה קבוצות ממתינות כרגע */
  get pendingBatchCount(): number {
    return this.batches.size;
  }

  private closeBatch(batchId: string) {
    const batch = this.batches.get(batchId);
    if (!batch || !batch.open) return;
    batch.open = false;
    if (this.openBatch === batch) this.openBatch = null;
    this.options.announce?.({ batchId, count: batch.ids.length, undo: () => this.undo(batchId) });
  }

  private async commitBatch(batchId: string) {
    const batch = this.batches.get(batchId);
    if (!batch) return;
    this.batches.delete(batchId);
    if (this.openBatch === batch) this.openBatch = null;
    batch.ids.forEach((id) => this.committing.add(id));
    try {
      await this.options.commit(batch.ids);
    } finally {
      batch.ids.forEach((id) => this.committing.delete(id));
      this.removeStored(batchId);
    }
  }

  // ─── שמירה בזיכרון הדפדפן ───

  private readStored(): PendingDeleteRecord[] {
    if (!this.storage) return [];
    try {
      const parsed = JSON.parse(this.storage.getItem(PENDING_DELETES_KEY) || '[]');
      return Array.isArray(parsed)
        ? parsed.filter((r) => r && typeof r.batchId === 'string' && typeof r.userId === 'string' && Array.isArray(r.ids))
        : [];
    } catch {
      return [];
    }
  }

  private writeStored(records: PendingDeleteRecord[]) {
    if (!this.storage) return;
    try { this.storage.setItem(PENDING_DELETES_KEY, JSON.stringify(records)); } catch { /* מקום מלא: המחיקה תתבצע בזמנה כרגיל */ }
  }

  /** הקבוצות של הלשונית הזאת, יחד עם רשומות של לשוניות אחרות שעוד ממתינות */
  private persist() {
    const live = [...this.batches.values()].map((b) => ({ batchId: b.batchId, userId: b.userId, ids: [...b.ids], dueAt: b.dueAt }));
    const knownHere = new Set(live.map((r) => r.batchId));
    const others = this.readStored().filter((r) => !knownHere.has(r.batchId) && !this.ownedBatchIds.has(r.batchId));
    live.forEach((r) => this.ownedBatchIds.add(r.batchId));
    this.writeStored([...others, ...live]);
  }

  private removeStored(batchId: string) {
    this.writeStored(this.readStored().filter((r) => r.batchId !== batchId));
  }
}
