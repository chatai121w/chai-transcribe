import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  DeferredDeleteQueue,
  PENDING_DELETES_KEY,
  hideItems,
  restoreItems,
  type DeleteAnnouncement,
  type StorageLike,
} from './deferredDelete';

type Row = { id: string; folder: string; tags: string[] };

function memoryStorage(): StorageLike & { data: Map<string, string> } {
  const data = new Map<string, string>();
  return { data, getItem: (k) => data.get(k) ?? null, setItem: (k, v) => { data.set(k, v); } };
}

function makeList(): Row[] {
  return ['a', 'b', 'c', 'd', 'e'].map((id, i) => ({ id, folder: i % 2 ? 'גמרא' : '', tags: [`תגית-${id}`] }));
}

/** רשימה חיה כמו במאגר של האתר, עם תור מחיקה מעליה */
function setup(storage = memoryStorage()) {
  let list = makeList();
  const commit = vi.fn(async (_ids: string[]) => undefined);
  const announcements: DeleteAnnouncement[] = [];
  const queue = new DeferredDeleteQueue({ delayMs: 8000, storage, commit, announce: (a) => announcements.push(a) });
  const remove = (ids: string[]) => {
    const hidden = hideItems(list, ids);
    list = hidden.list;
    queue.request('user-1', ids, () => { list = restoreItems(list, hidden.removed); });
  };
  return { get list() { return list; }, set list(v: Row[]) { list = v; }, commit, announcements, queue, remove, storage };
}

describe('מחיקה עם ביטול', () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  it('מחיקה ואז ביטול: הפריט חוזר בדיוק למקומו, עם התיקייה והתגיות, ושום דבר לא נמחק', async () => {
    const t = setup();
    const before = t.list;
    t.remove(['c']);
    expect(t.list.map((r) => r.id)).toEqual(['a', 'b', 'd', 'e']);
    await vi.advanceTimersByTimeAsync(0);
    expect(t.announcements).toHaveLength(1);
    expect(t.announcements[0].count).toBe(1);
    expect(t.queue.isPending('c')).toBe(true);

    await vi.advanceTimersByTimeAsync(3000);
    expect(t.announcements[0].undo()).toBe(true);
    expect(t.list).toEqual(before);
    expect(t.list[2]).toBe(before[2]);
    expect(t.queue.isPending('c')).toBe(false);

    await vi.advanceTimersByTimeAsync(20000);
    expect(t.commit).not.toHaveBeenCalled();
    expect(JSON.parse(t.storage.getItem(PENDING_DELETES_KEY) || '[]')).toEqual([]);
  });

  it('מחיקה ואז המתנה: המחיקה האמיתית נקראת פעם אחת בלבד, ואחריה ביטול כבר לא אפשרי', async () => {
    const t = setup();
    t.remove(['b']);
    await vi.advanceTimersByTimeAsync(7999);
    expect(t.commit).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(t.commit).toHaveBeenCalledTimes(1);
    expect(t.commit).toHaveBeenCalledWith(['b']);
    await vi.advanceTimersByTimeAsync(60000);
    expect(t.commit).toHaveBeenCalledTimes(1);
    expect(t.announcements[0].undo()).toBe(false);
    expect(t.list.map((r) => r.id)).toEqual(['a', 'c', 'd', 'e']);
    expect(t.queue.isPending('b')).toBe(false);
  });

  it('מחיקה מרובה באותו רגע: הודעה אחת, ביטול אחד שמחזיר הכול לסדר המקורי, מחיקה אחת', async () => {
    const t = setup();
    const before = t.list;
    // כמו לחיצה על "מחק נבחרים" שקוראת למחיקה לכל פריט בנפרד
    t.remove(['b']);
    t.remove(['c']);
    t.remove(['e']);
    expect(t.list.map((r) => r.id)).toEqual(['a', 'd']);
    await vi.advanceTimersByTimeAsync(0);
    expect(t.announcements).toHaveLength(1);
    expect(t.announcements[0].count).toBe(3);
    t.announcements[0].undo();
    expect(t.list).toEqual(before);
    await vi.advanceTimersByTimeAsync(20000);
    expect(t.commit).not.toHaveBeenCalled();
  });

  it('מחיקה מרובה שלא בוטלה: כל המזהים נמחקים בקריאה אחת', async () => {
    const t = setup();
    t.remove(['a', 'd']);
    await vi.advanceTimersByTimeAsync(8000);
    expect(t.commit).toHaveBeenCalledTimes(1);
    expect(t.commit).toHaveBeenCalledWith(['a', 'd']);
  });

  it('ביטול מחזיר למקום גם אם בינתיים נוסף פריט חדש בראש הרשימה', async () => {
    const t = setup();
    t.remove(['b']);
    t.list = [{ id: 'new', folder: '', tags: [] }, ...t.list];
    await vi.advanceTimersByTimeAsync(0);
    t.announcements[0].undo();
    expect(t.list.map((r) => r.id)).toEqual(['new', 'a', 'b', 'c', 'd', 'e']);
  });

  it('הדף נסגר לפני הזמן: המחיקה נשמרת ומושלמת בכניסה הבאה', async () => {
    const storage = memoryStorage();
    const first = setup(storage);
    first.remove(['c']);
    // "סגירת הדף": התור הראשון נעלם בלי שהזמן שלו עבר
    const stored = JSON.parse(storage.getItem(PENDING_DELETES_KEY) || '[]');
    expect(stored).toHaveLength(1);
    expect(stored[0].ids).toEqual(['c']);

    vi.setSystemTime(Date.now() + 60000);
    const commit = vi.fn(async () => undefined);
    const second = new DeferredDeleteQueue({ storage, commit });
    expect(second.resumeStored('user-1')).toEqual(['c']);
    expect(second.isPending('c')).toBe(true);
    await vi.advanceTimersByTimeAsync(0);
    expect(commit).toHaveBeenCalledWith(['c']);
    expect(JSON.parse(storage.getItem(PENDING_DELETES_KEY) || '[]')).toEqual([]);
    // משתמש אחר לא משלים מחיקות של מישהו אחר
    expect(new DeferredDeleteQueue({ storage, commit }).resumeStored('user-2')).toEqual([]);
  });
});
