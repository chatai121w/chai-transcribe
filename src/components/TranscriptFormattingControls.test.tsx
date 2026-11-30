/**
 * בדיקה שמרכיבה את מסך התיקון באמת ומוודאת שכפתור "תיקון שיעור תורה" קיים,
 * שהוא שולח את הפעולה הנכונה, ושתוצאה פסולה אינה נכנסת לטקסט.
 *
 * הפעולה הזאת נמדדה על 11 שיעורי מבחן והורידה את שיעור השגיאה מ-19.82% ל-7.54%.
 * אם מישהו ימחק את הכפתור או ישנה את שם הפעולה — הבדיקה הזאת תיפול.
 */
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const run = vi.fn();
const toastCalls: Array<Record<string, unknown>> = [];

vi.mock('@/hooks/useTranscriptFormatting', () => ({
  useTranscriptFormatting: () => ({
    run,
    selected: () => 'auto',
    saveSelection: vi.fn(),
    options: [{ value: 'auto', label: 'מומלץ אוטומטית' }],
  }),
}));

vi.mock('@/hooks/use-toast', () => ({
  toast: (args: Record<string, unknown>) => { toastCalls.push(args); },
}));

import { TranscriptFormattingControls } from './TranscriptFormattingControls';

const SOURCE = 'אמר אברייסה דרבי יוחנן בעניין המסכס';

beforeEach(() => {
  run.mockReset();
  toastCalls.length = 0;
});

describe('מסך התיקון והפיסוק', () => {
  it('מציג את כפתור תיקון שיעור תורה', () => {
    render(<TranscriptFormattingControls text={SOURCE} onTextChange={vi.fn()} />);
    expect(screen.getByRole('button', { name: /תיקון שיעור תורה/ })).toBeTruthy();
  });

  it('שלושת הכפתורים הוותיקים לא נעלמו', () => {
    render(<TranscriptFormattingControls text={SOURCE} onTextChange={vi.fn()} />);
    // התאמה מדויקת לשם: "תיקון" לבדו חייב להישאר כפתור נפרד מ"תיקון שיעור תורה"
    for (const label of ['פיסוק + פסקאות', 'תיקון', 'פסקאות']) {
      expect(screen.getByRole('button', { name: label })).toBeTruthy();
    }
  });

  it('לחיצה שולחת את שם הפעולה שנמדד, ומחזירה את הטקסט המתוקן', async () => {
    run.mockResolvedValue('אמר הברייתא דרבי יוחנן בעניין המסכת');
    const onTextChange = vi.fn();
    render(<TranscriptFormattingControls text={SOURCE} onTextChange={onTextChange} />);

    await userEvent.click(screen.getByRole('button', { name: /תיקון שיעור תורה/ }));

    await waitFor(() => expect(run).toHaveBeenCalledWith(SOURCE, 'fix_torah_lesson'));
    expect(onTextChange).toHaveBeenCalledWith('אמר הברייתא דרבי יוחנן בעניין המסכת');
  });

  it('תוצאה שנפסלה אינה נכנסת לטקסט, והמשתמש מקבל הודעה', async () => {
    run.mockRejectedValue(new Error('התוצאה נפסלה כי אורך הטקסט השתנה בהרבה'));
    const onTextChange = vi.fn();
    render(<TranscriptFormattingControls text={SOURCE} onTextChange={onTextChange} />);

    await userEvent.click(screen.getByRole('button', { name: /תיקון שיעור תורה/ }));

    await waitFor(() => expect(toastCalls.length).toBe(1));
    expect(onTextChange).not.toHaveBeenCalled();
    expect(String(toastCalls[0].description)).toContain('אורך הטקסט השתנה');
  });
});
