/**
 * חזרה ללשונית מפעילה "התחברת" עם אובייקט משתמש חדש של אותו אדם. עד 02.12.2026 זה גרם לכל
 * הרכיבים לטעון הכול מחדש ולרשימות להיעלם לרגע.
 */
import { act, render } from '@testing-library/react';
import { useEffect } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => ({
  emit: (_event: string, _session: unknown): void => undefined,
  roleChecks: vi.fn(),
}));

vi.mock('@/integrations/supabase/client', () => ({
  supabase: {
    auth: {
      onAuthStateChange: (callback: (event: string, session: unknown) => void) => {
        mocks.emit = callback;
        return { data: { subscription: { unsubscribe: vi.fn() } } };
      },
      getSession: async () => ({ error: null }),
      signOut: vi.fn(),
    },
    from: () => {
      mocks.roleChecks();
      const chain: Record<string, unknown> = { select: () => chain, eq: () => chain, maybeSingle: async () => ({ data: null, error: null }) };
      return chain;
    },
  },
}));

import { AuthProvider, useAuth } from './AuthContext';

const session = (id: string, token: string, updated = '1') => ({ access_token: token, user: { id, email: `${id}@x`, updated_at: updated } });

describe('זהות המשתמש יציבה', () => {
  const loads = vi.fn();
  const Probe = () => {
    const { user, session: current } = useAuth();
    useEffect(() => { if (user) loads(user.id); }, [user]);
    return <span>{current?.access_token}</span>;
  };
  const emit = (event: string, value: unknown) => act(async () => { mocks.emit(event, value); });

  beforeEach(() => { loads.mockClear(); mocks.roleChecks.mockClear(); });

  it('אותו משתמש שוב ושוב: טעינה אחת ובדיקת הרשאה אחת', async () => {
    render(<AuthProvider><Probe /></AuthProvider>);
    await emit('INITIAL_SESSION', session('a', 't1'));
    await emit('SIGNED_IN', session('a', 't1'));
    await emit('SIGNED_IN', session('a', 't1'));
    expect(loads).toHaveBeenCalledTimes(1);
    expect(mocks.roleChecks).toHaveBeenCalledTimes(1);
  });

  it('מפתח התחברות חדש נכנס לתוקף בלי לטעון הכול מחדש', async () => {
    const view = render(<AuthProvider><Probe /></AuthProvider>);
    await emit('INITIAL_SESSION', session('a', 't1'));
    await emit('TOKEN_REFRESHED', session('a', 't2'));
    expect(view.container.textContent).toBe('t2');
    expect(loads).toHaveBeenCalledTimes(1);
  });

  it('משתמש אחר, או פרטים שהשתנו, כן טוענים מחדש', async () => {
    render(<AuthProvider><Probe /></AuthProvider>);
    await emit('INITIAL_SESSION', session('a', 't1'));
    await emit('SIGNED_IN', session('b', 't2'));
    await emit('USER_UPDATED', session('b', 't2', '2'));
    expect(loads.mock.calls.map(([id]) => id)).toEqual(['a', 'b', 'b']);
    expect(mocks.roleChecks).toHaveBeenCalledTimes(2);
  });
});
