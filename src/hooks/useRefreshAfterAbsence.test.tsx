import { renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { shareInFlight } from '@/lib/shareInFlight';
import { useRefreshAfterAbsence } from './useRefreshAfterAbsence';

let visibility: DocumentVisibilityState = 'visible';
const go = (next: DocumentVisibilityState) => {
  visibility = next;
  document.dispatchEvent(new Event('visibilitychange'));
};

beforeEach(() => {
  vi.useFakeTimers();
  visibility = 'visible';
  vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visibility);
});
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); });

describe('רענון אחרי היעדרות', () => {
  it('יציאה קצרה אינה מרעננת; יציאה ארוכה מרעננת פעם אחת', () => {
    const refresh = vi.fn();
    renderHook(() => useRefreshAfterAbsence(refresh));
    go('hidden'); vi.advanceTimersByTime(10_000); go('visible');
    expect(refresh).not.toHaveBeenCalled();
    go('hidden'); vi.advanceTimersByTime(130_000); go('visible'); go('visible');
    expect(refresh).toHaveBeenCalledTimes(1);
  });
});

describe('פנייה משותפת', () => {
  it('בקשות באותו רגע יוצאות פעם אחת, ובקשה מאוחרת יוצאת מחדש', async () => {
    const load = vi.fn(async () => 7);
    expect(await Promise.all([shareInFlight('k', load), shareInFlight('k', load)])).toEqual([7, 7]);
    expect(load).toHaveBeenCalledTimes(1);
    await shareInFlight('k', load);
    expect(load).toHaveBeenCalledTimes(2);
  });
  it('כישלון אינו נתקע: הבקשה הבאה מנסה שוב', async () => {
    const load = vi.fn().mockRejectedValueOnce(new Error('נפל')).mockResolvedValue(1);
    await expect(shareInFlight('f', load)).rejects.toThrow('נפל');
    expect(await shareInFlight('f', load)).toBe(1);
  });
});
