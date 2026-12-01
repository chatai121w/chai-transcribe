/**
 * מיון וסיווג של הרשימות בחלון בחירת ההקלטות.
 *
 * החישוב לא יודע מה הפריטים (תמלולים או גרסאות): מי שקורא לו מסביר איך
 * מוציאים מכל פריט תאריך, שם ומנוע. כך אותו מיון משרת את שתי הלשוניות.
 */
import { engineIdentity, UNKNOWN_ENGINE_KEY } from './engineDisplay';

export type SourceSort = 'newest' | 'oldest' | 'name';
export type SourceGrouping = 'folder' | 'date' | 'engine';

export interface SourceView {
  sort: SourceSort;
  grouping: SourceGrouping;
}

export interface SourceGroup<T> {
  key: string;
  label: string;
  items: T[];
}

export const DEFAULT_SOURCE_VIEW: Readonly<SourceView> = { sort: 'newest', grouping: 'folder' };

const SORTS: readonly SourceSort[] = ['newest', 'oldest', 'name'];
const GROUPINGS: readonly SourceGrouping[] = ['folder', 'date', 'engine'];

const NO_DATE_KEY = 'no-date';
const NO_DATE_LABEL = 'תאריך לא נשמר';

const HEBREW_MONTHS = [
  'ינואר', 'פברואר', 'מרץ', 'אפריל', 'מאי', 'יוני',
  'יולי', 'אוגוסט', 'ספטמבר', 'אוקטובר', 'נובמבר', 'דצמבר',
];

/** תאריך תקין או כלום. אפס נחשב "לא נשמר", כמו בתצוגת הגרסאות. */
function toTime(value: unknown): number | null {
  let date: Date | null = null;
  if (value instanceof Date) date = value;
  else if (typeof value === 'string' && value.trim()) date = new Date(value);
  else if (typeof value === 'number') date = new Date(value);
  if (!date) return null;
  const time = date.getTime();
  return Number.isNaN(time) || time <= 0 ? null : time;
}

export function sortSources<T>(
  items: readonly T[],
  sort: SourceSort,
  get: { date(item: T): unknown; name(item: T): string },
): T[] {
  // מיון יציב גם במקרה של שוויון: הסדר המקורי מכריע
  const decorated = items.map((item, index) => ({ item, index }));
  if (sort === 'name') {
    decorated.sort((a, b) => get.name(a.item).localeCompare(get.name(b.item), 'he') || a.index - b.index);
  } else {
    const times = new Map(decorated.map((entry) => [entry.index, toTime(get.date(entry.item))]));
    const direction = sort === 'newest' ? -1 : 1;
    decorated.sort((a, b) => {
      const ta = times.get(a.index) ?? null;
      const tb = times.get(b.index) ?? null;
      // בלי תאריך אין מקום הגיוני ברצף, ולכן תמיד בסוף — בשני הכיוונים
      if (ta === null || tb === null) {
        if (ta === tb) return a.index - b.index;
        return ta === null ? 1 : -1;
      }
      return (ta - tb) * direction || a.index - b.index;
    });
  }
  return decorated.map((entry) => entry.item);
}

function startOfLocalDay(time: number): number {
  const date = new Date(time);
  return new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
}

function dateBucket(time: number | null, now: Date): { key: string; label: string } {
  if (time === null) return { key: NO_DATE_KEY, label: NO_DATE_LABEL };
  // עיגול ולא חלוקה מדויקת: ביום של מעבר שעון יש 23 או 25 שעות
  const days = Math.round((startOfLocalDay(now.getTime()) - startOfLocalDay(time)) / 86_400_000);
  // תאריך עתידי נובע מהפרש שעונים בין מכשירים, ולכן נחשב להיום
  if (days <= 0) return { key: 'today', label: 'היום' };
  if (days === 1) return { key: 'yesterday', label: 'אתמול' };
  if (days <= 7) return { key: 'week', label: 'השבוע האחרון' };
  if (days <= 30) return { key: 'month', label: 'החודש האחרון' };
  const date = new Date(time);
  const month = date.getMonth();
  const year = date.getFullYear();
  return { key: `month:${year}-${String(month + 1).padStart(2, '0')}`, label: `${HEBREW_MONTHS[month]} ${year}` };
}

function collect<T, B extends { key: string; label: string }>(
  items: readonly T[],
  bucketOf: (item: T) => B,
): Array<SourceGroup<T> & { first: B }> {
  const groups = new Map<string, SourceGroup<T> & { first: B }>();
  for (const item of items) {
    const bucket = bucketOf(item);
    let group = groups.get(bucket.key);
    if (!group) {
      group = { key: bucket.key, label: bucket.label, items: [], first: bucket };
      groups.set(bucket.key, group);
    }
    group.items.push(item);
  }
  return [...groups.values()];
}

function moveToEnd<T>(groups: SourceGroup<T>[], key: string): SourceGroup<T>[] {
  return [...groups.filter((group) => group.key !== key), ...groups.filter((group) => group.key === key)];
}

/** רק המפתח, השם והפריטים יוצאים החוצה; שדות העזר של החישוב נשארים בפנים. */
function publicGroup<T>({ key, label, items }: SourceGroup<T>): SourceGroup<T> {
  return { key, label, items };
}

export function groupSources<T>(
  items: readonly T[],
  by: 'date' | 'engine',
  get: { date(item: T): unknown; engine(item: T): unknown },
  now: Date,
  order: 'newest' | 'oldest' = 'newest',
): SourceGroup<T>[] {
  if (by === 'date') {
    // סדר הקבוצות נקבע לפי הזמן ולא לפי הופעה בקלט: במיון לפי שם ההופעה הראשונה
    // אקראית, ו"אתמול" יכלה להופיע לפני "היום". טווחי הקבוצות לא חופפים, ולכן
    // הזמן של פריט אחד מכל קבוצה מספיק כדי לסדר אותן
    const groups = collect(items, (item) => {
      const time = toTime(get.date(item));
      return { ...dateBucket(time, now), time };
    });
    const direction = order === 'oldest' ? 1 : -1;
    // "תאריך לא נשמר" היא הקבוצה היחידה בלי זמן, והיא תמיד אחרונה
    const dated = groups.filter((group) => group.first.time !== null);
    const undated = groups.filter((group) => group.first.time === null);
    dated.sort((a, b) => ((a.first.time as number) - (b.first.time as number)) * direction);
    return [...dated, ...undated].map(publicGroup);
  }
  const groups = collect(items, (item) => engineIdentity(get.engine(item))).map(publicGroup);
  groups.sort((a, b) => a.label.localeCompare(b.label, 'he'));
  return moveToEnd(groups, UNKNOWN_ENGINE_KEY);
}

function isSort(value: unknown): value is SourceSort {
  return typeof value === 'string' && (SORTS as readonly string[]).includes(value);
}

function isGrouping(value: unknown): value is SourceGrouping {
  return typeof value === 'string' && (GROUPINGS as readonly string[]).includes(value);
}

/** הבחירה השמורה בדפדפן. ערך שבור לא יכול להשאיר את החלון בלי מיון. */
export function parseSourceView(raw: string | null | undefined): SourceView {
  if (!raw) return { ...DEFAULT_SOURCE_VIEW };
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return { ...DEFAULT_SOURCE_VIEW };
  }
  if (!parsed || typeof parsed !== 'object') return { ...DEFAULT_SOURCE_VIEW };
  const record = parsed as Record<string, unknown>;
  // כל שדה נבדק לבד, כדי שערך פגום באחד לא ימחק בחירה תקינה בשני
  return {
    sort: isSort(record.sort) ? record.sort : DEFAULT_SOURCE_VIEW.sort,
    grouping: isGrouping(record.grouping) ? record.grouping : DEFAULT_SOURCE_VIEW.grouping,
  };
}

export function serializeSourceView(view: SourceView): string {
  return JSON.stringify({ sort: view.sort, grouping: view.grouping });
}
