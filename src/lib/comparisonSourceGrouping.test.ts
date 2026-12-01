/**
 * בדיקות למיון ולסיווג בחלון בחירת ההקלטות.
 *
 * מה שנבדק בעיקר: פריט בלי תאריך תמיד בסוף, גבולות הימים לפי השעון המקומי,
 * וסדר הפריטים בתוך קבוצה נשאר כמו שהגיע מהמיון.
 */
import { describe, expect, it } from 'vitest';
import {
  groupSources,
  parseSourceView,
  serializeSourceView,
  sortSources,
} from './comparisonSourceGrouping';

interface Item {
  id: string;
  title: string;
  date?: unknown;
  engine?: unknown;
}

const get = {
  date: (item: Item) => item.date,
  name: (item: Item) => item.title,
  engine: (item: Item) => item.engine,
};

const ids = (items: Item[]) => items.map((item) => item.id);

// בוקר ה-1 בינואר, כדי שאתמול ייפול בשנה הקודמת
const NOW = new Date(2026, 0, 1, 9, 0);
const local = (y: number, m: number, d: number, h = 12, min = 0) => new Date(y, m, d, h, min).toISOString();

describe('מיון', () => {
  const items: Item[] = [
    { id: 'mid', title: 'ב', date: '2026-05-02T10:00:00Z' },
    { id: 'none', title: 'א', date: undefined },
    { id: 'old', title: 'ג', date: '2025-01-01T10:00:00Z' },
    { id: 'bad', title: 'ד', date: 'לא תאריך' },
    { id: 'new', title: 'ה', date: new Date('2026-08-01T10:00:00Z') },
  ];

  it('מהחדש לישן, ותאריך חסר או לא תקין בסוף', () => {
    expect(ids(sortSources(items, 'newest', get))).toEqual(['new', 'mid', 'old', 'none', 'bad']);
  });

  it('מהישן לחדש, ותאריך חסר או לא תקין עדיין בסוף', () => {
    expect(ids(sortSources(items, 'oldest', get))).toEqual(['old', 'mid', 'new', 'none', 'bad']);
  });

  it('לפי שם, בסדר האלף-בית העברי', () => {
    const named: Item[] = [
      { id: '3', title: 'תמלול' },
      { id: '1', title: 'אבא' },
      { id: '2', title: 'גמרא' },
    ];
    expect(ids(sortSources(named, 'name', get))).toEqual(['1', '2', '3']);
  });

  it('מיון יציב: פריטים שווים נשארים בסדר המקורי', () => {
    const same: Item[] = [
      { id: 'a', title: 'זהה', date: '2026-01-01T00:00:00Z' },
      { id: 'b', title: 'זהה', date: '2026-01-01T00:00:00Z' },
      { id: 'c', title: 'זהה', date: '2026-01-01T00:00:00Z' },
    ];
    expect(ids(sortSources(same, 'newest', get))).toEqual(['a', 'b', 'c']);
    expect(ids(sortSources(same, 'oldest', get))).toEqual(['a', 'b', 'c']);
    expect(ids(sortSources(same, 'name', get))).toEqual(['a', 'b', 'c']);
  });

  it('מחזיר מערך חדש ולא משנה את הקלט', () => {
    const before = ids(items);
    const sorted = sortSources(items, 'oldest', get);
    expect(sorted).not.toBe(items);
    expect(ids(items)).toEqual(before);
  });

  it('אפס ומספר לא תקין נחשבים בלי תאריך', () => {
    const odd: Item[] = [
      { id: 'zero', title: '', date: 0 },
      { id: 'ok', title: '', date: 1_700_000_000_000 },
      { id: 'nan', title: '', date: Number.NaN },
    ];
    expect(ids(sortSources(odd, 'newest', get))).toEqual(['ok', 'zero', 'nan']);
  });
});

describe('סיווג לפי תאריך', () => {
  const at = (id: string, date: unknown): Item => ({ id, title: id, date });

  it('אתמול בלילה מול היום בבוקר', () => {
    const groups = groupSources(
      [at('morning', local(2026, 0, 1, 0, 5)), at('night', local(2025, 11, 31, 23, 55))],
      'date', get, NOW,
    );
    expect(groups.map((g) => [g.label, ids(g.items)])).toEqual([
      ['היום', ['morning']],
      ['אתמול', ['night']],
    ]);
  });

  it('גבולות השבוע והחודש', () => {
    const groups = groupSources(
      [
        at('d2', local(2025, 11, 30)),
        at('d7', local(2025, 11, 25)),
        at('d8', local(2025, 11, 24)),
        at('d30', local(2025, 11, 2)),
        at('d31', local(2025, 11, 1)),
      ],
      'date', get, NOW,
    );
    expect(groups.map((g) => [g.label, ids(g.items)])).toEqual([
      ['השבוע האחרון', ['d2', 'd7']],
      ['החודש האחרון', ['d8', 'd30']],
      ['דצמבר 2025', ['d31']],
    ]);
  });

  it('מעבר חודש ושנה: כל חודש קבוצה משלו', () => {
    const groups = groupSources(
      [at('nov', local(2025, 10, 15)), at('aug26', local(2025, 7, 3)), at('nov-b', local(2025, 10, 1)), at('dec24', local(2024, 11, 31))],
      'date', get, NOW,
    );
    expect(groups.map((g) => [g.key, g.label, ids(g.items)])).toEqual([
      ['month:2025-11', 'נובמבר 2025', ['nov', 'nov-b']],
      ['month:2025-08', 'אוגוסט 2025', ['aug26']],
      ['month:2024-12', 'דצמבר 2024', ['dec24']],
    ]);
  });

  it('"תאריך לא נשמר" תמיד אחרונה, גם כשהפריט הראשון בקלט בלי תאריך', () => {
    const groups = groupSources(
      [at('none', undefined), at('today', local(2026, 0, 1, 8)), at('bad', 'שבור'), at('y', local(2025, 11, 31))],
      'date', get, NOW,
    );
    expect(groups.map((g) => [g.label, ids(g.items)])).toEqual([
      ['היום', ['today']],
      ['אתמול', ['y']],
      ['תאריך לא נשמר', ['none', 'bad']],
    ]);
  });

  it('סדר הקבוצות נקבע לפי הסדר שהתבקש, ולא לפי סדר הפריטים בקלט', () => {
    const items = [at('old', local(2025, 5, 1)), at('today', local(2026, 0, 1, 8)), at('y', local(2025, 11, 31))];
    for (const input of [items, [...items].reverse()]) {
      expect(groupSources(input, 'date', get, NOW).map((g) => g.label)).toEqual(['היום', 'אתמול', 'יוני 2025']);
      expect(groupSources(input, 'date', get, NOW, 'newest').map((g) => g.label)).toEqual(['היום', 'אתמול', 'יוני 2025']);
      expect(groupSources(input, 'date', get, NOW, 'oldest').map((g) => g.label)).toEqual(['יוני 2025', 'אתמול', 'היום']);
    }
  });

  it('מיון לפי שם עם סיווג לפי תאריך: "היום" לפני "אתמול", ובתוך קבוצה הסדר לפי שם', () => {
    const items = [
      { id: 'y-a', title: 'א', date: local(2025, 11, 31) },
      { id: 't-b', title: 'ב', date: local(2026, 0, 1, 8) },
      { id: 'y-c', title: 'ג', date: local(2025, 11, 31, 9) },
      { id: 't-d', title: 'ד', date: local(2026, 0, 1, 7) },
    ];
    const groups = groupSources(sortSources(items, 'name', get), 'date', get, NOW);
    expect(groups.map((g) => [g.label, ids(g.items)])).toEqual([
      ['היום', ['t-b', 't-d']],
      ['אתמול', ['y-a', 'y-c']],
    ]);
  });

  it('"תאריך לא נשמר" אחרונה גם בסדר מהישן לחדש', () => {
    const groups = groupSources([at('none', undefined), at('old', local(2025, 5, 1)), at('today', local(2026, 0, 1, 8))], 'date', get, NOW, 'oldest');
    expect(groups.map((g) => g.label)).toEqual(['יוני 2025', 'היום', 'תאריך לא נשמר']);
  });

  it('הקבוצות מכילות רק מפתח, שם ופריטים', () => {
    const [group] = groupSources([at('a', local(2026, 0, 1, 8))], 'date', get, NOW);
    expect(Object.keys(group).sort()).toEqual(['items', 'key', 'label']);
  });

  it('תאריך עתידי נחשב להיום', () => {
    expect(groupSources([at('f', local(2026, 0, 3))], 'date', get, NOW)[0].label).toBe('היום');
  });
});

describe('סיווג לפי מנוע', () => {
  const by = (id: string, engine: unknown): Item => ({ id, title: id, engine });

  it('צורות שונות של אותו מנוע באותה קבוצה, בסדר הקלט', () => {
    const groups = groupSources(
      [by('1', 'groq'), by('2', 'OpenAI Whisper'), by('3', 'Live (Groq Whisper)'), by('4', 'Groq Whisper')],
      'engine', get, NOW,
    );
    const groq = groups.find((g) => g.key === 'groq');
    expect(groq?.label).toBe('גרוק');
    expect(ids(groq?.items ?? [])).toEqual(['1', '3', '4']);
    expect(groups).toHaveLength(2);
  });

  it('קבוצות לפי האלף-בית של השם העברי, ו"המנוע לא נשמר" אחרונה', () => {
    const groups = groupSources(
      [by('u', ''), by('g', 'groq'), by('o', 'openai'), by('n', null), by('d', 'deepgram'), by('x', 42)],
      'engine', get, NOW,
    );
    expect(groups.map((g) => g.label)).toEqual(['אופן איי איי', 'גרוק', 'דיפגרם', 'המנוע לא נשמר']);
    expect(ids(groups[3].items)).toEqual(['u', 'n', 'x']);
  });

  it('מנועים לא מוכרים ומודלים לא מוכרים בשרת המקומי: קבוצה אחת לכל סוג, בלי כותרות כפולות', () => {
    const groups = groupSources(
      [by('1', 'Whisper X'), by('2', 'Mystery'), by('3', 'Local CUDA (a/model)'), by('4', 'Local CUDA (b/model)')],
      'engine', get, NOW,
    );
    expect(groups.map((g) => [g.key, g.label, ids(g.items)])).toEqual([
      ['local-server:other', 'השרת המקומי · מודל אחר', ['3', '4']],
      ['other', 'מנוע אחר', ['1', '2']],
    ]);
  });

  it('רשימה ריקה מחזירה בלי קבוצות', () => {
    expect(groupSources([], 'engine', get, NOW)).toEqual([]);
    expect(groupSources([], 'date', get, NOW)).toEqual([]);
  });
});

describe('הבחירה השמורה בדפדפן', () => {
  const DEFAULT = { sort: 'newest', grouping: 'folder' };

  it('ערך חסר, שבור או לא מוכר מחזיר את ברירת המחדל', () => {
    for (const raw of [null, undefined, '', '{', 'null', '42', '"newest"', '[]', '{"sort":"x","grouping":"y"}']) {
      expect(parseSourceView(raw), String(raw)).toEqual(DEFAULT);
    }
  });

  it('שדה פגום אחד לא מוחק את השני', () => {
    expect(parseSourceView('{"sort":"name","grouping":"bogus"}')).toEqual({ sort: 'name', grouping: 'folder' });
    expect(parseSourceView('{"grouping":"engine"}')).toEqual({ sort: 'newest', grouping: 'engine' });
  });

  it('שמירה וקריאה חוזרת מחזירות את אותה בחירה', () => {
    for (const sort of ['newest', 'oldest', 'name'] as const) {
      for (const grouping of ['folder', 'date', 'engine'] as const) {
        expect(parseSourceView(serializeSourceView({ sort, grouping }))).toEqual({ sort, grouping });
      }
    }
  });
});
