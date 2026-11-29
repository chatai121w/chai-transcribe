import { describe, expect, it } from 'vitest';
import type { LocalTranscript } from './localDb';
import { cloudIsNewer, cloudRowForLocal, idsDeletedInCloud, localCopyIsCurrent, withPendingLocalEdits } from './syncEngine';

function local(overrides: Partial<LocalTranscript> = {}): LocalTranscript {
  return {
    id: 'a', user_id: 'u', text: 'טקסט', engine: 'local', tags: [], notes: '', title: 'שם',
    folder: '', category: '', is_favorite: false, audio_file_path: null,
    created_at: '2026-11-01T10:00:00.000Z', updated_at: '2026-11-01T10:00:00.000Z',
    _dirty: false, _deleted: false,
    ...overrides,
  };
}

const cloudRow = (overrides: Record<string, unknown> = {}) => ({
  id: 'a', user_id: 'u', text: 'טקסט', engine: 'local', title: 'שם', folder: 'תיקייה',
  folder_id: 'f1', audio_file_path: null, created_at: '2026-11-01T10:00:00.000Z',
  updated_at: '2026-11-02T10:00:00.000Z',
  ...overrides,
});

describe('רשומה מהענן שנשמרת במחשב', () => {
  it('שומרת על השמע ששמור רק במחשב', () => {
    const audio = new Blob(['audio']);
    const record = cloudRowForLocal(cloudRow(), local({ audio_blob: audio }));
    expect(record.audio_blob).toBe(audio);
  });

  it('שומרת את שיוך התיקייה ואת שאר השדות מהענן', () => {
    const record = cloudRowForLocal(cloudRow({ language: 'he' }), null);
    expect(record.folder_id).toBe('f1');
    expect(record.folder).toBe('תיקייה');
    expect((record as unknown as { language: string }).language).toBe('he');
  });

  it('ממלאת ערכי ברירת מחדל לשדות ריקים, ואינה מסומנת כממתינה', () => {
    const record = cloudRowForLocal(cloudRow({ tags: null, notes: null, title: null, folder: null }), null);
    expect(record.tags).toEqual([]);
    expect(record.notes).toBe('');
    expect(record.title).toBe('');
    expect(record.folder).toBe('');
    expect(record._dirty).toBe(false);
    expect(record._deleted).toBe(false);
  });

  it('בלי שמע מקומי אינה ממציאה שדה שמע', () => {
    expect('audio_blob' in cloudRowForLocal(cloudRow(), local())).toBe(false);
  });
});

describe('האם העותק המקומי כבר מעודכן', () => {
  const row = cloudRow();

  it('מעודכן כשזמן העדכון, התיקייה ונתיב השמע זהים', () => {
    expect(localCopyIsCurrent(row, local({ updated_at: row.updated_at, folder_id: 'f1' }))).toBe(true);
  });

  it('לא מעודכן כשזמן העדכון שונה', () => {
    expect(localCopyIsCurrent(row, local({ folder_id: 'f1' }))).toBe(false);
  });

  it('לא מעודכן כשחסר שיוך התיקייה — כך מתוקנות רשומות שנפגעו בעבר', () => {
    expect(localCopyIsCurrent(row, local({ updated_at: row.updated_at }))).toBe(false);
  });

  it('לא מעודכן כשאין רשומה מקומית, או כשלענן אין זמן עדכון', () => {
    expect(localCopyIsCurrent(row, null)).toBe(false);
    expect(localCopyIsCurrent(cloudRow({ updated_at: null }), local())).toBe(false);
  });
});

describe('מי חדש יותר — הענן או המחשב', () => {
  it('משווה זמנים, גם בכתיב שונה של אותו רגע', () => {
    expect(cloudIsNewer('2026-11-02T10:00:00.000Z', '2026-11-01T10:00:00.000Z')).toBe(true);
    expect(cloudIsNewer('2026-11-01T10:00:00.000Z', '2026-11-02T10:00:00.000Z')).toBe(false);
    expect(cloudIsNewer('2026-11-01T10:00:00+00:00', '2026-11-01T10:00:00.000Z')).toBe(false);
  });

  it('בלי זמן בענן המחשב קובע; בלי זמן במחשב הענן קובע', () => {
    expect(cloudIsNewer(null, '2026-11-01T10:00:00.000Z')).toBe(false);
    expect(cloudIsNewer('2026-11-01T10:00:00.000Z', '')).toBe(true);
  });
});

describe('הרשימה המוצגת: הענן ומעליו עריכות שממתינות להעלאה', () => {
  it('בלי עריכות ממתינות מחזירה את רשימת הענן כמו שהיא', () => {
    const cloud = [cloudRow()];
    expect(withPendingLocalEdits(cloud, [local()])).toBe(cloud);
  });

  it('עריכה מקומית חדשה מהענן מוצגת במקום הגרסה שבענן', () => {
    const cloud = [cloudRow({ title: 'שם ישן' })];
    const edit = local({ title: 'שם שנערך בלי רשת', updated_at: '2026-11-03T10:00:00.000Z', _dirty: true });
    expect(withPendingLocalEdits(cloud, [edit])[0].title).toBe('שם שנערך בלי רשת');
  });

  it('כשהענן חדש יותר (נערך ממכשיר אחר) הענן קובע', () => {
    const cloud = [cloudRow({ title: 'שם ממכשיר אחר', updated_at: '2026-11-05T10:00:00.000Z' })];
    const edit = local({ title: 'עריכה ישנה', updated_at: '2026-11-03T10:00:00.000Z', _dirty: true });
    expect(withPendingLocalEdits(cloud, [edit])[0].title).toBe('שם ממכשיר אחר');
  });

  it('תמלול שהשמירה שלו בענן נכשלה עדיין מופיע', () => {
    const unsaved = local({ id: 'only-here', title: 'לא נשמר בענן', _dirty: true });
    const list = withPendingLocalEdits([cloudRow()], [unsaved]);
    expect(list.map(item => item.id)).toEqual(['only-here', 'a']);
  });

  it('תמלול "במחשב בלבד" ותמלול שנמחק אינם נחשבים עריכה ממתינה', () => {
    const cloud = [cloudRow({ title: 'שם בענן' })];
    const localOnly = local({ id: 'x', _dirty: true, local_only: true });
    const deleted = local({ title: 'נמחק', _dirty: true, _deleted: true, updated_at: '2026-11-09T10:00:00.000Z' });
    const list = withPendingLocalEdits(cloud, [localOnly, deleted]);
    expect(list).toHaveLength(1);
    expect(list[0].title).toBe('שם בענן');
  });
});

describe('אילו רשומות מקומיות נמחקו בענן', () => {
  const row = (id: string, created_at: string, extra: Partial<LocalTranscript> = {}) => local({ id, created_at, ...extra });

  it('רשימה שלמה: מה שחסר בענן נמחק', () => {
    const rows = [row('a', '2026-11-01T10:00:00Z'), row('b', '2026-10-01T10:00:00Z')];
    expect(idsDeletedInCloud(rows, new Set(['a']))).toEqual(['b']);
  });

  it('רשימה שהגיעה לגבול: תמלול ישן מהחלון אינו נמחק, רק מי שחסר בתוך החלון', () => {
    const rows = [
      row('new-in-cloud', '2026-11-20T10:00:00Z'),
      row('deleted-in-cloud', '2026-11-10T10:00:00Z'),
      row('older-than-window', '2026-01-05T10:00:00Z'),
    ];
    const deleted = idsDeletedInCloud(rows, new Set(['new-in-cloud']), '2026-11-01T00:00:00Z');
    expect(deleted).toEqual(['deleted-in-cloud']);
  });

  it('השוואת הזמנים אינה תלויה בכתיב שלהם', () => {
    const rows = [row('edge', '2026-11-01T02:00:00+02:00')];
    expect(idsDeletedInCloud(rows, new Set(), '2026-11-01T00:00:00.000Z')).toEqual(['edge']);
  });

  it('עריכה ממתינה, תמלול שסומן למחיקה ותמלול "במחשב בלבד" לעולם אינם נמחקים כאן', () => {
    const rows = [
      row('pending', '2026-11-01T10:00:00Z', { _dirty: true }),
      row('marked', '2026-11-01T10:00:00Z', { _deleted: true }),
      row('private', '2026-11-01T10:00:00Z', { local_only: true }),
    ];
    expect(idsDeletedInCloud(rows, new Set())).toEqual([]);
  });
});
