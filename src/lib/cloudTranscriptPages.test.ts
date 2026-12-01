/**
 * בדיקות לטעינת רשימת התמלולים מהענן בעמודים.
 *
 * מה שנבדק בעיקר: העמודים הישנים רק מוסיפים ולעולם לא מוחקים ולא מחליפים,
 * הלולאה תמיד נגמרת, ונעצרת מיד כשהמשתמש התחלף או התנתק.
 */
import { describe, expect, it } from 'vitest';
import {
  CLOUD_MAX_PAGES,
  CLOUD_PAGE_SIZE,
  appendOlderPage,
  firstPageWindowStart,
  idsPendingWhenRequested,
  keepOlderRowsOnReload,
  loadOlderCloudPages,
  nextPageDecision,
  type CloudListRow,
} from './cloudTranscriptPages';
import { idsDeletedInCloud } from './syncEngine';

type Row = CloudListRow & { title?: string };

const BASE = Date.parse('2026-11-01T00:00:00.000Z');
/** רשומה שנוצרה n דקות אחרי נקודת הבסיס */
function row(id: string, minute: number, extra: Partial<Row> = {}): Row {
  const created = new Date(BASE + minute * 60_000).toISOString();
  return { id, created_at: created, updated_at: created, ...extra };
}

/** ענן מדומה: מחזיר עמוד ממוין מהחדש לישן (ואז לפי מזהה), עם המשך "קטן או שווה" */
function fakeCloud(all: Row[]) {
  const sorted = [...all].sort((a, b) =>
    Date.parse(b.created_at) - Date.parse(a.created_at) || b.id.localeCompare(a.id));
  return (cursor: string | null) =>
    sorted.filter(r => cursor === null || Date.parse(r.created_at) <= Date.parse(cursor)).slice(0, CLOUD_PAGE_SIZE);
}

function many(count: number, prefix = 'r', startMinute = 0): Row[] {
  return Array.from({ length: count }, (_, i) => row(`${prefix}${String(i).padStart(5, '0')}`, startMinute + i));
}

/** הלולאה האמיתית, עם מסך מדומה: העמוד הראשון על המסך, והעמודים הישנים מתווספים */
async function runOlderPages({
  firstPage,
  fetchPage,
  stillWanted = async () => true,
  screen = [...firstPage],
}: {
  firstPage: Row[];
  fetchPage: (cursor: string, index: number) => Row[];
  stillWanted?: () => Promise<boolean>;
  screen?: Row[];
}) {
  let list = screen;
  const stored: Row[][] = [];
  const fetched: string[] = [];
  const result = await loadOlderCloudPages({
    firstPage,
    fetchPage: async (cursor) => {
      fetched.push(cursor);
      return fetchPage(cursor, fetched.length - 1);
    },
    stillWanted,
    addPage: async (page) => {
      list = appendOlderPage(list, page);
      stored.push(page);
    },
  });
  return { ...result, list, stored, fetched };
}

describe('העמוד הראשון', () => {
  it('עמוד שאינו מלא: אין חלון ואין עמודים ישנים — בדיוק כמו קודם', () => {
    expect(firstPageWindowStart(many(24))).toBeNull();
    expect(firstPageWindowStart([])).toBeNull();
  });

  it('עמוד מלא: החלון הוא זמן היצירה של הרשומה הישנה ביותר בעמוד, כמו קודם', () => {
    const page = many(CLOUD_PAGE_SIZE).reverse();
    expect(firstPageWindowStart(page)).toBe(page[page.length - 1].created_at);
  });

  it('עמוד שאינו מלא: הלולאה לא מבקשת אף עמוד ולא נוגעת בכלום', async () => {
    const first = many(24);
    const result = await runOlderPages({ firstPage: first, fetchPage: () => { throw new Error('לא אמור לקרות'); } });
    expect(result.fetched).toEqual([]);
    expect(result.stored).toEqual([]);
    expect(result.reason).toBe('short');
  });
});

describe('הוספת עמוד ישן לרשימה שעל המסך', () => {
  it('רשומה שעל המסך אינה מוחלפת ברשומה מעמוד ישן', () => {
    const onScreen = row('x', 5, { title: 'על המסך', updated_at: '2026-11-01T00:00:00.000Z' });
    const fromOldPage = row('x', 5, { title: 'מהעמוד הישן', updated_at: '2026-11-30T00:00:00.000Z' });
    const result = appendOlderPage([onScreen], [fromOldPage, row('y', 1)]);
    expect(result.find(r => r.id === 'x')!.title).toBe('על המסך');
    expect(result.map(r => r.id)).toEqual(['x', 'y']);
  });

  it('עמוד ישן אינו מסיר שום רשומה מהמסך', () => {
    const screen = [row('live-new', 90), row('local-only', 80), row('a', 70), row('b', 60)];
    const result = appendOlderPage(screen, [row('c', 10), row('d', 5)]);
    for (const r of screen) expect(result).toContain(r);
    expect(result.map(r => r.id)).toEqual(['live-new', 'local-only', 'a', 'b', 'c', 'd']);
  });

  it('הרשימה נשארת ממוינת מהחדש לישן, ורשומות עם אותו זמן שומרות על הסדר שלהן', () => {
    const merged = appendOlderPage([row('c', 9), row('b', 5), row('a', 5)], [row('d', 1), row('e', 7)]);
    expect(merged.map(r => r.id)).toEqual(['c', 'e', 'b', 'a', 'd']);
  });

  it('כשאין מה להוסיף מוחזרת אותה רשימה בדיוק', () => {
    const screen = [row('a', 5)];
    expect(appendOlderPage(screen, [row('a', 5)])).toBe(screen);
    expect(appendOlderPage(screen, [])).toBe(screen);
  });
});

describe('טעינה חוזרת של העמוד הראשון בלבד', () => {
  it('הרשומות הישנות שעמודי הרקע הביאו נשארות, ורשומה שנמחקה בתוך הטווח נעלמת', () => {
    const firstPageList = [row('n2', 100), row('n1', 90)];
    const screen = [row('n2', 100), row('deleted-in-range', 95), row('n1', 90), row('old1', 50), row('old2', 10)];
    const result = keepOlderRowsOnReload(firstPageList, screen, firstPageList[1].created_at, new Set(['old1', 'old2']));
    expect(result.map(r => r.id)).toEqual(['n2', 'n1', 'old1', 'old2']);
  });

  it('רשומה ישנה שנמצאת על המסך רק מהעותק שבמחשב אינה נשארת (אולי נמחקה בענן ממכשיר אחר)', () => {
    const firstPageList = [row('n2', 100), row('n1', 90)];
    // בטעינה חוזרת המסך מתמלא קודם מהמחשב: old1 הגיע מעמוד רקע, stale קיים רק במחשב
    const screen = [row('n2', 100), row('n1', 90), row('old1', 50), row('stale', 40)];
    const result = keepOlderRowsOnReload(firstPageList, screen, firstPageList[1].created_at, new Set(['old1']));
    expect(result.map(r => r.id)).toEqual(['n2', 'n1', 'old1']);
  });

  it('בלי עמודי רקע בכניסה הזאת שום רשומה ישנה אינה נשארת — כמו בקוד שלפני השינוי', () => {
    const firstPageList = [row('n1', 90)];
    const result = keepOlderRowsOnReload(firstPageList, [row('n1', 90), row('old', 1)], firstPageList[0].created_at, new Set());
    expect(result).toBe(firstPageList);
  });

  it('הרשומה מהעמוד הראשון היא שמוצגת, לא העותק הישן שעל המסך', () => {
    const fresh = row('n1', 90, { title: 'מהענן' });
    const result = keepOlderRowsOnReload([fresh], [row('n1', 90, { title: 'ישן' }), row('old', 1)], fresh.created_at, new Set(['old']));
    expect(result[0].title).toBe('מהענן');
    expect(result.map(r => r.id)).toEqual(['n1', 'old']);
  });

  it('המסך והמחשב מסכימים: מה שנשאר על המסך הוא בדיוק מה שהמחשב לא מוחק', () => {
    const firstPageList = [row('n1', 90), row('edge', 50)];
    const windowStart = firstPageList[1].created_at;
    // אותו זמן יצירה כמו קצה החלון, אבל לא בעמוד: נמחק במחשב, ולכן גם יורד מהמסך
    const tie = row('tie', 50);
    const older = row('older', 49);
    const result = keepOlderRowsOnReload(firstPageList, [tie, older], windowStart, new Set(['tie', 'older']));
    const deleted = idsDeletedInCloud(
      [tie, older].map(r => ({ ...r, _dirty: false, _deleted: false })),
      new Set(firstPageList.map(r => r.id)),
      windowStart,
    );
    expect(deleted).toEqual(['tie']);
    expect(result.map(r => r.id)).toEqual(['n1', 'edge', 'older']);
  });

  it('בלי חלון (העמוד לא מלא) מוחזרת הרשימה מהעמוד הראשון עצמה, בלי שום שינוי', () => {
    const firstPageList = [row('a', 5)];
    expect(keepOlderRowsOnReload(firstPageList, [row('old', 1)], null, new Set(['old']))).toBe(firstPageList);
  });
});

describe('מחיקה בזמן טעינת הרקע', () => {
  it('עמוד שיצא לדרך לפני המחיקה אינו מחזיר את התמלול שנמחק', () => {
    const screen = [row('a', 70)];
    const result = appendOlderPage(screen, [row('deleted', 20), row('b', 10)], new Set(['deleted']));
    expect(result.map(r => r.id)).toEqual(['a', 'b']);
  });

  it('עמוד שכל מה שחדש בו נמחק בינתיים אינו משנה את המסך', () => {
    const screen = [row('a', 70)];
    expect(appendOlderPage(screen, [row('deleted', 20)], new Set(['deleted']))).toBe(screen);
  });
});

describe('רשומות שהמתינו להעלאה כשהבקשה לענן יצאה', () => {
  it('תמלול שנשמר בלי רשת והועלה בזמן שהתשובה בדרך אינו נמחק מהמחשב', () => {
    // כך נראה המחשב ברגע שהבקשה יצאה: x ממתין להעלאה, עם שמע ששמור רק במחשב
    const whenRequested = [
      { ...row('x', 80), _dirty: true },
      { ...row('synced', 70), _dirty: false },
      { ...row('mine-only', 60), local_only: true },
    ];
    expect(idsPendingWhenRequested(whenRequested)).toEqual(['x', 'mine-only']);

    // התשובה מהענן נוצרה לפני ההעלאה ולכן x חסר בה; עד שהיא מגיעה x כבר אינו "ממתין"
    const cloudIds = new Set(['synced']);
    const nowLocal = [
      { ...row('x', 80), _dirty: false, _deleted: false },
      { ...row('synced', 70), _dirty: false, _deleted: false },
    ];
    expect(idsDeletedInCloud(nowLocal, cloudIds, null)).toEqual(['x']);          // בלי ההגנה: נמחק
    idsPendingWhenRequested(whenRequested).forEach(id => cloudIds.add(id));
    expect(idsDeletedInCloud(nowLocal, cloudIds, null)).toEqual([]);             // עם ההגנה: נשאר
  });

  it('רשומה מסונכרנת שנמחקה בענן עדיין נמחקת מהמחשב', () => {
    const whenRequested = [{ ...row('gone', 80), _dirty: false }, { ...row('here', 70), _dirty: false }];
    const cloudIds = new Set(['here']);
    idsPendingWhenRequested(whenRequested).forEach(id => cloudIds.add(id));
    expect(idsDeletedInCloud(whenRequested.map(r => ({ ...r, _deleted: false })), cloudIds, null)).toEqual(['gone']);
  });

  it('אין רשומות ממתינות: שום דבר לא נוסף', () => {
    expect(idsPendingWhenRequested([])).toEqual([]);
    expect(idsPendingWhenRequested([{ id: 'a' }, { id: 'b', _dirty: false, local_only: false }])).toEqual([]);
  });
});

describe('לולאת העמודים הישנים', () => {
  it('כל הרשומות נטענות, בלי כפילויות, גם כשיש רשומות עם אותו זמן על הגבול', async () => {
    const ties = Array.from({ length: 20 }, (_, i) => row(`tie${String(i).padStart(2, '0')}`, 1000));
    const all = [...many(CLOUD_PAGE_SIZE - 10, 'new', 2000), ...ties, ...many(300, 'old', 0)];
    const cloud = fakeCloud(all);
    const result = await runOlderPages({ firstPage: cloud(null), fetchPage: c => cloud(c) });
    expect(result.reason).toBe('short');
    expect(result.list).toHaveLength(all.length);
    expect(new Set(result.list.map(r => r.id)).size).toBe(all.length);
    expect(result.pagesLoaded).toBe(2);
  });

  it('עוצרים בעמוד קצר, וכל הרשומות נטענות', async () => {
    const all = many(CLOUD_PAGE_SIZE * 2 + 37);
    const cloud = fakeCloud(all);
    const result = await runOlderPages({ firstPage: cloud(null), fetchPage: c => cloud(c) });
    expect(result.reason).toBe('short');
    expect(result.pagesLoaded).toBe(3);
    expect(result.list).toHaveLength(all.length);
  });

  it('עמוד ריק אחרי עמוד מלא מסיים בלי שום שינוי', async () => {
    const first = many(CLOUD_PAGE_SIZE).reverse();
    const screen = [row('local-only', 99999), ...first];
    const result = await runOlderPages({ firstPage: first, screen, fetchPage: () => [] });
    expect(result.reason).toBe('short');
    expect(result.stored).toEqual([]);
    expect(result.list).toBe(screen);
  });

  it('השירות מחזיר שוב את אותו עמוד (כמו התחליפים בבדיקות הדפדפן): הלולאה נעצרת בלי שינוי', async () => {
    const same = many(CLOUD_PAGE_SIZE);
    const result = await runOlderPages({ firstPage: same, fetchPage: () => same });
    expect(result.reason).toBe('no-progress');
    expect(result.pagesLoaded).toBe(2);
    expect(result.stored).toEqual([]);
  });

  it('תקרת הבטיחות עוצרת את הטעינה', async () => {
    const pageAt = (n: number) => many(CLOUD_PAGE_SIZE, `p${n}-`, -n * CLOUD_PAGE_SIZE - CLOUD_PAGE_SIZE).reverse();
    const result = await runOlderPages({ firstPage: pageAt(0), fetchPage: (_c, i) => pageAt(i + 1) });
    expect(result.reason).toBe('cap');
    expect(result.pagesLoaded).toBe(CLOUD_MAX_PAGES);
  });

  it('כישלון באמצע: עוצרים, ומה שכבר נוסף נשאר', async () => {
    const all = many(CLOUD_PAGE_SIZE * 3);
    const cloud = fakeCloud(all);
    const result = await runOlderPages({
      firstPage: cloud(null),
      fetchPage: (c, i) => { if (i === 1) throw new Error('אין חיבור'); return cloud(c); },
    });
    expect(result.reason).toBe('failed');
    // העמוד השני מתחיל ברשומה האחרונה של הראשון ("קטן או שווה"), ולכן הוסיף 499
    expect(result.list).toHaveLength(CLOUD_PAGE_SIZE * 2 - 1);
  });

  it('המשתמש התחלף או התנתק לפני בקשה: לא מבקשים ולא נוגעים בכלום', async () => {
    const cloud = fakeCloud(many(CLOUD_PAGE_SIZE * 3));
    const first = cloud(null);
    const result = await runOlderPages({ firstPage: first, fetchPage: c => cloud(c), stillWanted: async () => false });
    expect(result.reason).toBe('not-wanted');
    expect(result.fetched).toEqual([]);
    expect(result.stored).toEqual([]);
  });

  it('המשתמש התחלף בזמן הבקשה: העמוד שהגיע לא מתווסף', async () => {
    const cloud = fakeCloud(many(CLOUD_PAGE_SIZE * 3));
    const first = cloud(null);
    let checks = 0;
    // הבדיקה הראשונה (לפני הבקשה) עוברת, השנייה (לפני ההוספה) כבר לא
    const result = await runOlderPages({
      firstPage: first,
      fetchPage: c => cloud(c),
      stillWanted: async () => ++checks === 1,
    });
    expect(result.reason).toBe('not-wanted');
    expect(result.fetched).toHaveLength(1);
    expect(result.stored).toEqual([]);
    expect(result.list).toHaveLength(first.length);
  });

  it('ההמשך הוא זמן היצירה של הרשומה האחרונה בעמוד', () => {
    const page = many(CLOUD_PAGE_SIZE).reverse();
    const decision = nextPageDecision({ page, newIds: page.length, pagesLoaded: 1 });
    expect(decision).toEqual({ continue: true, cursor: page[page.length - 1].created_at });
  });
});
