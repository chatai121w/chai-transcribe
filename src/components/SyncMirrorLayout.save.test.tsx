/**
 * כפתור השמירה הראשי של העורך: ההודעה למשתמש חייבת לומר את האמת.
 *
 * עד 01.12.2026 הופיעה ההודעה "נשמר" מיד עם הלחיצה, לפני שהשמירה הסתיימה: גם כשהשמירה
 * לענן נכשלה, גם כשהיא נעצרה כי לא הצליחה לגבות את המקור, וגם כשלא היה תמלול שמור בכלל.
 * המשתמש ראה "נשמר" ולצידו הודעת שגיאה.
 */
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const toast = vi.fn();
vi.mock('@/hooks/use-toast', () => ({
  toast: (...args: unknown[]) => toast(...args),
  useToast: () => ({ toast: (...args: unknown[]) => toast(...args) }),
}));
vi.mock('./ExportButton', () => ({ ExportButton: () => null }));

import { SyncMirrorLayout } from './SyncMirrorLayout';

const TEXT = 'בראשית ברא אלהים את השמים ואת הארץ';
const TIMINGS = TEXT.split(' ').map((word, index) => ({ word, start: index, end: index + 0.8 }));

function renderWithSave(onSaveReplace: React.ComponentProps<typeof SyncMirrorLayout>['onSaveReplace']) {
  render(
    <SyncMirrorLayout
      wordTimings={TIMINGS}
      currentTime={0}
      text={TEXT}
      syncEnabled
      onTextChange={vi.fn()}
      onWordReplace={vi.fn()}
      onWordClick={vi.fn()}
      onSaveReplace={onSaveReplace}
    />,
  );
  fireEvent.click(screen.getByTitle('שמור — מקומי + ענן יחד'));
}

const titles = () => toast.mock.calls.map(([options]) => (options as { title?: string }).title);
const settle = () => new Promise((resolve) => setTimeout(resolve, 20));

beforeEach(() => { localStorage.clear(); toast.mockClear(); });
afterEach(() => { cleanup(); localStorage.clear(); });

describe('ההודעה אחרי לחיצה על "שמור"', () => {
  it('שמירה שנכשלה (הדף מחזיר "לא נשמר") אינה מציגה "נשמר"', async () => {
    renderWithSave(vi.fn().mockResolvedValue(false));
    await settle();
    expect(titles().filter((title) => title?.includes('נשמר'))).toEqual([]);
  });

  it('שמירה שהצליחה והדף כבר הודיע עליה אינה מציגה הודעה שנייה', async () => {
    renderWithSave(vi.fn().mockResolvedValue(true));
    await settle();
    expect(toast).not.toHaveBeenCalled();
  });

  it('ההודעה אינה מופיעה לפני שהשמירה הסתיימה', async () => {
    let finish: (saved: undefined) => void = () => {};
    renderWithSave(() => new Promise<undefined>((resolve) => { finish = resolve; }));
    await settle();
    expect(toast).not.toHaveBeenCalled();
    finish(undefined);
    await waitFor(() => expect(titles()).toContain('נשמר ✓'));
  });

  it('מי שאינו מחזיר תשובה מקבל את ההודעה הרגילה, כמו קודם', async () => {
    renderWithSave(vi.fn());
    await waitFor(() => expect(titles()).toContain('נשמר ✓'));
  });

  it('שמירה שנזרקה ממנה שגיאה מציגה הודעת כישלון ולא "נשמר"', async () => {
    renderWithSave(vi.fn().mockRejectedValue(new Error('אין חיבור')));
    await waitFor(() => expect(titles()).toContain('השמירה נכשלה'));
    expect(titles()).not.toContain('נשמר ✓');
    const failure = toast.mock.calls.find(([options]) => (options as { title?: string }).title === 'השמירה נכשלה')![0];
    expect(failure).toMatchObject({ variant: 'destructive', description: 'אין חיבור' });
  });
});
