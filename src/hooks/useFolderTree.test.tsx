import { act, renderHook, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

const update = vi.hoisted(() => vi.fn());
vi.mock('@/contexts/AuthContext', () => {
  const user = { id: 'user-1' };
  return { useAuth: () => ({ user, isAuthenticated: true }) };
});
vi.mock('@/hooks/use-toast', () => ({ toast: vi.fn() }));
vi.mock('@/integrations/supabase/client', () => {
  const data = [{ id: 'אב', parent_id: null, name: 'אב' }, { id: 'בן', parent_id: 'אב', name: 'בן' }];
  return {
    supabase: {
      from: () => {
        const chain: Record<string, unknown> = {
          select: () => chain,
          eq: () => chain,
          order: () => chain,
          then: (resolve: (value: unknown) => void) => resolve({ data, error: null }),
          update: (patch: unknown) => { update(patch); return { eq: async () => ({ error: null }) }; },
        };
        return chain;
      },
      channel: () => { const ch = { on: () => ch, subscribe: () => ch }; return ch; },
      removeChannel: vi.fn(),
    },
  };
});

import { useFolderTree } from './useFolderTree';

describe('העברת תיקייה', () => {
  it('אל תוך עצמה או אל תיקיית משנה שלה — נזרקת שגיאה ושום דבר לא זז', async () => {
    const { result } = renderHook(() => useFolderTree());
    await waitFor(() => expect(result.current.folders).toHaveLength(2));
    await expect(result.current.moveFolder('אב', 'בן')).rejects.toThrow('אל תוך עצמה');
    await expect(result.current.moveFolder('אב', 'אב')).rejects.toThrow('אל תוך עצמה');
    expect(update).not.toHaveBeenCalled();
    await act(async () => { await result.current.moveFolder('בן', null); });
    expect(update).toHaveBeenCalledWith({ parent_id: null });
  });
});
