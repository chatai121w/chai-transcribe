/**
 * האחסון בטלפון לבדיקת התמלולים (08.12.2026) — IndexedDB, כדי שהבדיקה תעבוד גם בלי חיבור:
 *   outbox — תשובות שעוד לא נשלחו לענן;
 *   kv     — העותק האחרון של רשימת המקומות, וההערות מהמחשב;
 *   clips  — קטעי השמע שכבר הורדו (לפי הנתיב במאגר).
 * אין כאן שום סוד: רק טקסט של מקומות, תשובות וקטעי שמע קצרים.
 */
import type { AnswerOp } from "./types";
import type { OutboxStore } from "./outbox";

const DB = "review-app";
const VERSION = 1;
let dbp: Promise<IDBDatabase> | null = null;

function open(): Promise<IDBDatabase> {
  if (!dbp) {
    dbp = new Promise((resolve, reject) => {
      const req = indexedDB.open(DB, VERSION);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains("outbox")) db.createObjectStore("outbox", { keyPath: "id" });
        if (!db.objectStoreNames.contains("kv")) db.createObjectStore("kv");
        if (!db.objectStoreNames.contains("clips")) db.createObjectStore("clips");
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => { dbp = null; reject(req.error); };
    });
  }
  return dbp;
}

function tx<T>(store: string, mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T> | void): Promise<T | undefined> {
  return open().then(db => new Promise<T | undefined>((resolve, reject) => {
    const t = db.transaction(store, mode);
    const req = fn(t.objectStore(store));
    t.oncomplete = () => resolve(req ? (req.result as T) : undefined);
    t.onerror = () => reject(t.error);
    t.onabort = () => reject(t.error);
  }));
}

export const idbOutbox: OutboxStore = {
  all: async () => ((await tx<AnswerOp[]>("outbox", "readonly", s => s.getAll() as IDBRequest<AnswerOp[]>)) ?? []),
  put: async (op: AnswerOp) => { await tx("outbox", "readwrite", s => s.put(op)); },
  remove: async (id: string) => { await tx("outbox", "readwrite", s => s.delete(id)); },
};

export async function kvGet<T>(key: string): Promise<T | undefined> {
  try { return await tx<T>("kv", "readonly", s => s.get(key) as IDBRequest<T>); } catch { return undefined; }
}
export async function kvSet(key: string, value: unknown): Promise<void> {
  try { await tx("kv", "readwrite", s => s.put(value, key)); } catch { /* אחסון מלא / חסום — ממשיכים בלי */ }
}

export async function clipGet(path: string): Promise<Blob | undefined> {
  try { return await tx<Blob>("clips", "readonly", s => s.get(path) as IDBRequest<Blob>); } catch { return undefined; }
}
export async function clipSet(path: string, blob: Blob): Promise<void> {
  try { await tx("clips", "readwrite", s => s.put(blob, path)); } catch { /* */ }
}
export async function clipKeys(): Promise<string[]> {
  try { return ((await tx<IDBValidKey[]>("clips", "readonly", s => s.getAllKeys())) ?? []).map(String); } catch { return []; }
}
/** מוחק קטעים של מקומות שכבר לא בתור (כדי שהאחסון בטלפון לא יגדל בלי סוף). */
export async function clipPrune(keep: Set<string>): Promise<number> {
  const keys = await clipKeys();
  const drop = keys.filter(k => !keep.has(k));
  for (const k of drop) {
    try { await tx("clips", "readwrite", s => s.delete(k)); } catch { /* */ }
  }
  return drop.length;
}
