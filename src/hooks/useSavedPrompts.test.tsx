import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

type Row = { id: string; label: string; prompt: string; category: string };
const cloud = vi.hoisted(() => ({ rows: [] as Row[], fail: false, user: { id: 'u1' } as { id: string } | null, nextId: 1 }));

vi.mock('@/hooks/use-toast', () => ({ toast: vi.fn() }));
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => ({ user: cloud.user }) }));
vi.mock('@/integrations/supabase/client', () => ({
  supabase: {
    from: () => {
      const result = <T,>(data: T) => (cloud.fail ? { data: null, error: new Error('הענן סירב') } : { data, error: null });
      return {
        select: () => ({ order: async () => result([...cloud.rows]) }),
        insert: (input: object | object[]) => ({
          select: () => {
            const added = (Array.isArray(input) ? input : [input]).map((row) => ({ ...(row as Row), id: `cloud-${cloud.nextId++}` }));
            if (!cloud.fail) cloud.rows.push(...added);
            return { then: (done: (v: unknown) => void) => done(result(added)), single: async () => result(added[0]) };
          },
        }),
        update: (patch: object) => ({ eq: async (_: string, id: string) => {
          if (!cloud.fail) cloud.rows = cloud.rows.map((row) => (row.id === id ? { ...row, ...patch } : row));
          return result(null);
        } }),
        delete: () => ({ eq: async (_: string, id: string) => {
          if (!cloud.fail) cloud.rows = cloud.rows.filter((row) => row.id !== id);
          return result(null);
        } }),
      };
    },
  },
}));

import { useCustomActions } from './useCustomActions';
import { useSavedPrompts } from './useSavedPrompts';

const stored = (key: string) => JSON.parse(localStorage.getItem(key) || '[]');
const names = (rows: Array<{ label: string }>) => rows.map((row) => row.label);

beforeEach(() => {
  localStorage.clear();
  Object.assign(cloud, { rows: [], fail: false, user: { id: 'u1' }, nextId: 1 });
});

describe('ההנחיות האישיות', () => {
  it('פעולות שנוצרו בעורך עוברות לענן עם הסמל והקטגוריה, והמובנות נשארות', async () => {
    localStorage.setItem('ai_editor_custom_actions_v1', JSON.stringify([
      { id: 'improve', label: 'שפר ניסוח', prompt: 'x', icon: 'Wand2', category: 'language', builtin: true, hidden: true, order: 0 },
      { id: 'custom_1', label: 'שלי', prompt: 'עשה', icon: 'Users', category: 'structure', builtin: false, hidden: false, order: 40 },
    ]));
    const { result } = renderHook(() => useCustomActions());
    await waitFor(() => expect(names(cloud.rows)).toEqual(['שלי']));
    expect(cloud.rows[0].category).toBe('מבנה');
    await waitFor(() => expect(result.current.actions.find((a) => a.label === 'שלי')).toMatchObject({ id: 'cloud-1', icon: 'Users', category: 'structure', builtin: false }));
    expect(result.current.actions.find((a) => a.id === 'improve')?.hidden).toBe(true);
    expect(names(stored('ai_editor_custom_actions_v1'))).not.toContain('שלי');
  });

  it('בלי חיבור לענן ההנחיה הישנה אינה אובדת, ועולה בפעם הבאה', async () => {
    cloud.fail = true;
    localStorage.setItem('ai_editor_custom_actions_v1', JSON.stringify([
      { id: 'custom_1', label: 'שלי', prompt: 'עשה', icon: 'Users', category: 'custom', builtin: false, hidden: false, order: 40 },
    ]));
    const first = renderHook(() => useSavedPrompts());
    await waitFor(() => expect(names(first.result.current.prompts)).toEqual(['שלי']));
    first.unmount();
    cloud.fail = false;
    renderHook(() => useSavedPrompts());
    await waitFor(() => expect(names(cloud.rows)).toEqual(['שלי']));
  });

  it('הנחיה שנמחקה במחשב אחר אינה חוזרת לחיים', async () => {
    localStorage.setItem('custom_prompts_library', JSON.stringify([{ id: 'cloud-9', label: 'נמחקה', prompt: 'p', category: 'c' }]));
    const { result } = renderHook(() => useSavedPrompts());
    await waitFor(() => expect(result.current.prompts).toEqual([]));
    expect(cloud.rows).toEqual([]);
  });

  it('הנחיה שנוספה בספרייה מופיעה מיד בפעולות העורך, ולהפך', async () => {
    const library = renderHook(() => useSavedPrompts());
    const editor = renderHook(() => useCustomActions());
    await act(async () => { await library.result.current.add({ label: 'מהספרייה', prompt: 'p', category: 'אקדמי' }); });
    expect(editor.result.current.actions.find((a) => a.label === 'מהספרייה')?.category).toBe('custom');
    await act(async () => { await editor.result.current.addAction({ label: 'מהעורך', prompt: 'p', icon: 'Wand2', category: 'length' }); });
    expect(names(library.result.current.prompts)).toEqual(['מהספרייה', 'מהעורך']);
  });

  it('מחיקה ועדכון שהענן דחה אינם משנים את הרשימה', async () => {
    cloud.rows = [{ id: 'cloud-5', label: 'קיימת', prompt: 'p', category: 'c' }];
    const { result } = renderHook(() => useSavedPrompts());
    await waitFor(() => expect(result.current.prompts).toHaveLength(1));
    cloud.fail = true;
    await act(async () => {
      expect(await result.current.remove('cloud-5')).toBe(false);
      expect(await result.current.update('cloud-5', { label: 'אחר' })).toBe(false);
    });
    expect(names(result.current.prompts)).toEqual(['קיימת']);
  });
});
