import { beforeEach, describe, expect, it, vi } from 'vitest';

const cloud = vi.hoisted(() => ({
  rows: [] as Array<Record<string, unknown>>,
  inserted: [] as Array<Record<string, unknown>>,
  failInsert: false,
  failRead: false,
}));

vi.mock('@/integrations/supabase/client', () => ({
  supabase: {
    from: () => {
      const filters: Array<[string, unknown]> = [];
      const matching = () => cloud.rows.filter((row) => filters.every(([key, value]) => row[key] === value));
      const chain: Record<string, unknown> = {
        select: () => chain,
        order: () => chain,
        limit: async () => (cloud.failRead ? { data: null, error: new Error('אין חיבור') } : { data: matching(), error: null }),
        eq: (key: string, value: unknown) => { filters.push([key, value]); return chain; },
        range: async (from: number, to: number) => ({ data: matching().slice(from, to + 1), error: null }),
        maybeSingle: async () => {
          const row = matching()[0];
          if (!row) return { data: null, error: null };
          const { id: _id, folder_id: _folder, ...rest } = row;
          return { data: rest, error: null };
        },
        insert: async (row: Record<string, unknown>) => {
          if (cloud.failInsert) return { error: new Error('הענן סירב') };
          cloud.inserted.push(row);
          return { error: null };
        },
      };
      return chain;
    },
  },
}));

import type { FolderNode } from '@/hooks/useFolderTree';
import { copyFolder, copyTranscript } from './copyLibraryItems';
import { isAudioStillUsed } from './sharedAudio';

const folder = (id: string, parent_id: string | null) =>
  ({ id, parent_id, name: id, color: null, emoji: null, position: 0 }) as FolderNode;

beforeEach(() => {
  cloud.inserted = [];
  cloud.failInsert = false;
  cloud.failRead = false;
  cloud.rows = [
    { id: 't1', folder_id: 'אב', title: 'שיעור', text: 'מקור', edited_text: 'ערוך', audio_file_path: 'a.mp3', word_timings: [1] },
    { id: 't2', folder_id: 'בן', title: 'שני', text: 'שני' },
  ];
});

describe('העתקת תמלול', () => {
  it('העותק כולל את העריכה, התזמונים והשמע', async () => {
    await copyTranscript('t1', 'יעד', 'אב / יעד', (title) => `${title} (עותק)`);
    expect(cloud.inserted).toEqual([{
      title: 'שיעור (עותק)', text: 'מקור', edited_text: 'ערוך', audio_file_path: 'a.mp3', word_timings: [1], folder_id: 'יעד', folder: 'אב / יעד',
    }]);
  });
  it('כשהענן מסרב השגיאה נזרקת, ולא מוצגת הצלחה', async () => {
    cloud.failInsert = true;
    await expect(copyTranscript('t1', null, '')).rejects.toThrow('הענן סירב');
  });
  it('תמלול שכבר לא קיים הוא כישלון', async () => {
    await expect(copyTranscript('אין', null, '')).rejects.toThrow('לא נמצא');
  });
});

describe('העתקת תיקייה', () => {
  it('מעתיקה תיקיות משנה ותמלולים, גם לתוך עצמה, בלי לולאה', async () => {
    const folders = [folder('אב', null), folder('בן', 'אב')];
    const created: Array<{ name: string; parent: unknown }> = [];
    const createFolder = vi.fn(async (input: Partial<FolderNode> & { name: string }) => {
      created.push({ name: input.name, parent: input.parent_id });
      return folder(`חדש-${created.length}`, input.parent_id ?? null);
    });
    await copyFolder(folders[0], 'אב', folders, createFolder, 'אב');
    expect(created).toEqual([{ name: 'אב (עותק)', parent: 'אב' }, { name: 'בן', parent: 'חדש-1' }]);
    expect(cloud.inserted.map((row) => [row.title, row.folder_id])).toEqual([['שיעור', 'חדש-1'], ['שני', 'חדש-2']]);
  });
});

describe('האם ההקלטה עדיין בשימוש', () => {
  it('כן כשתמלול אחר מחובר אליה, לא כשאין אף אחד', async () => {
    expect(await isAudioStillUsed('a.mp3')).toBe(true);
    expect(await isAudioStillUsed('b.mp3')).toBe(false);
  });
  it('כשאי אפשר לבדוק — לא מוחקים', async () => {
    cloud.failRead = true;
    expect(await isAudioStillUsed('b.mp3')).toBe(true);
  });
});
