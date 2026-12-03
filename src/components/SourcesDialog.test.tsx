import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { FoundSource } from '@/lib/sourceFinder';

const findSources = vi.fn();
vi.mock('@/lib/sourceFinder', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/sourceFinder')>();
  return { ...actual, findSources: (...args: unknown[]) => findSources(...args) };
});
vi.mock('@/hooks/use-toast', () => ({ toast: vi.fn() }));

import { SourcesDialog } from './SourcesDialog';
import { insertReferences, quoteEnd } from '@/lib/sourceFinder';

const TEXT = 'אמר רב חסדא, במותר להכניס חולין לעזרה קמיפלגי. ואז אומר המגיד הסבר משלו.';
const source = (extra: Partial<FoundSource>): FoundSource => ({
  quote: 'במותר להכניס חולין לעזרה קמיפלגי', ref: 'Menachot 106a', label: 'מנחות קו ע״א', kind: 'גמרא',
  status: 'מדויק', score: 100, found_ref: 'Menachot 106a', snippet: '', ...extra,
});

beforeEach(() => findSources.mockReset());

describe('זיהוי מקורות', () => {
  it('ההפניה נכנסת מיד אחרי הציטוט, לפני הפיסוק', () => {
    expect(insertReferences(TEXT, [source({})]).text)
      .toBe('אמר רב חסדא, במותר להכניס חולין לעזרה קמיפלגי (מנחות קו ע״א). ואז אומר המגיד הסבר משלו.');
  });

  it('ציטוט עם פיסוק שונה בין המילים עדיין נמצא', () => {
    expect(quoteEnd('אמר רב חסדא, במותר', 'אמר רב חסדא במותר')).toBe('אמר רב חסדא, במותר'.length);
    expect(quoteEnd('טקסט אחר לגמרי', 'אמר רב חסדא')).toBe(-1);
  });

  it('רק מקורות שאומתו מסומנים מראש, והתוצאה נשמרת כגרסה', async () => {
    findSources.mockResolvedValue({
      sources: [source({}), source({ quote: 'ואז אומר המגיד', status: 'לא אומת', score: 50, label: 'מנחות קה ע״ב' })],
      dollars: 0.07, model: 'claude-fable-5-2',
    });
    const onResult = vi.fn();
    render(<SourcesDialog text={TEXT} onResult={onResult} />);
    await userEvent.click(screen.getByRole('button', { name: /זיהוי מקורות/ }));
    await waitFor(() => expect(screen.getByText('מקורות שזוהו בשיעור')).toBeTruthy());
    expect(screen.getByRole('button', { name: 'הוסף לטקסט (1)' })).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: 'הוסף לטקסט (1)' }));
    expect(onResult).toHaveBeenCalledWith(expect.stringContaining('קמיפלגי (מנחות קו ע״א).'), 'מקורות (1)');
    expect(onResult.mock.calls[0][0]).not.toContain('מנחות קה ע״ב');
  });

  it('הפניה שתוקנה לעמוד השכן מוצגת עם ההסבר', async () => {
    findSources.mockResolvedValue({ sources: [source({ proposed_label: 'מנחות קו ע״א', label: 'מנחות קו ע״ב' })], dollars: 0, model: 'm' });
    render(<SourcesDialog text={TEXT} onResult={vi.fn()} />);
    await userEvent.click(screen.getByRole('button', { name: /זיהוי מקורות/ }));
    expect(await screen.findByText(/נמצא בעמוד השכן/)).toBeTruthy();
  });
});
