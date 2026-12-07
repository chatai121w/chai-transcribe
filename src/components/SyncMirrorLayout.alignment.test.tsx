import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { replaceAllTextareaWordOccurrences } from '@/lib/replaceAllWords';
import { SyncMirrorLayout } from './SyncMirrorLayout';

vi.mock('./ExportButton', () => ({ ExportButton: () => null }));

const makeTranscript = () => Array.from({ length: 5_619 }, (_, index) => (
  index % 60 === 59 ? `word-${index}.` : `word-${index}`
));

const makeTimings = (words: readonly string[]) => words.map((word, index) => ({
  word,
  start: index * 0.25,
  end: index * 0.25 + 0.2,
}));

describe('SyncMirrorLayout padded alignment', () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem('sync_mirror_locked_pane', 'right');
    localStorage.setItem('sync_mirror_alignment_mode', 'mirrored-padded');
  });

  afterEach(() => {
    cleanup();
    localStorage.clear();
  });

  it('builds synthetic timings when a transcript has no word timings', async () => {
    const text = 'תמלול ללא חותמות זמן שעדיין צריך להופיע בעורך';
    const view = render(
      <SyncMirrorLayout
        wordTimings={[]}
        currentTime={0}
        text={text}
        syncEnabled={false}
        onTextChange={vi.fn()}
        onWordReplace={vi.fn()}
        onWordClick={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(view.container.textContent).toContain(text);
    });
  });

  it('replaces every exact word occurrence while preserving adjacent punctuation', () => {
    expect(replaceAllTextareaWordOccurrences('מומן אמר מומן, אבל מומנים נשאר', 'מומן', 'ממון')).toEqual({
      text: 'ממון אמר ממון, אבל מומנים נשאר',
      count: 2,
    });
  });

  it('מחליף גם מילים עם גרשיים באמצע, ומשאיר פיסוק וסוגריים מסביב', () => {
    expect(replaceAllTextareaWordOccurrences('רש"י אמר (רש"י), "רש״י" ולרש"י', 'רש"י', 'רבינו')).toEqual({
      text: 'רבינו אמר (רבינו), "רבינו" ולרש"י',
      count: 3,
    });
  });

  it('opens one precise word on double click without native multi-word selection', async () => {
    const text = 'שלום עולם טוב';
    const user = userEvent.setup();
    const onWordReplace = vi.fn();
    const view = render(
      <SyncMirrorLayout
        wordTimings={makeTimings(text.split(' '))}
        currentTime={0}
        text={text}
        syncEnabled={false}
        onTextChange={vi.fn()}
        onWordReplace={onWordReplace}
        onWordClick={vi.fn()}
      />,
    );

    const word = await waitFor(() => {
      const element = view.container.querySelector<HTMLElement>('[data-word-index="1"][data-word-side="left"]:not([data-readonly])');
      expect(element).not.toBeNull();
      return element!;
    });
    expect(fireEvent.mouseDown(word, { detail: 2, button: 0 })).toBe(false);
    fireEvent.doubleClick(word, { clientX: 40, clientY: 40 });

    const menu = await screen.findByRole('menu');
    const panel = screen.getByTestId('floating-word-correction');
    const dragHandle = screen.getByTestId('word-correction-drag-handle');
    expect(panel).toHaveStyle({ resize: 'both' });
    fireEvent.pointerDown(dragHandle, { pointerId: 1, button: 0, clientX: 0, clientY: 0 });
    fireEvent.pointerMove(dragHandle, { pointerId: 1, clientX: 40, clientY: 30 });
    fireEvent.pointerUp(dragHandle, { pointerId: 1, clientX: 40, clientY: 30 });
    expect(panel.style.translate).not.toBe('0px 0px');

    await user.click(screen.getByRole('button', { name: 'מזער חלון תיקון' }));
    expect(screen.queryByRole('textbox', { name: 'תיקון מהיר' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'שחזר חלון תיקון' }));
    expect(await screen.findByRole('textbox', { name: 'תיקון מהיר' })).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'הגדל חלון תיקון' }));
    expect(panel).toHaveStyle({ resize: 'none' });
    await user.click(screen.getByRole('button', { name: 'החזר לגודל רגיל' }));
    expect(panel).toHaveStyle({ resize: 'both' });

    expect(within(menu).getByRole('textbox', { name: 'תיקון מהיר' })).toHaveValue('עולם');
    expect(within(menu).queryByText('שלום עולם טוב', { exact: true })).not.toBeInTheDocument();

    const nextWord = view.container.querySelector<HTMLElement>('[data-word-index="2"][data-word-side="left"]:not([data-readonly])');
    expect(nextWord).not.toBeNull();
    fireEvent.mouseDown(nextWord!, { detail: 2, button: 0 });
    fireEvent.doubleClick(nextWord!, { clientX: 80, clientY: 40 });

    await waitFor(() => {
      expect(within(screen.getByRole('menu')).getByRole('textbox', { name: 'תיקון מהיר' })).toHaveValue('טוב');
    });

    const quickInput = screen.getByRole('textbox', { name: 'תיקון מהיר' });
    await waitFor(() => expect(quickInput).toHaveFocus());
    await user.keyboard('חדש{Enter}');
    expect(onWordReplace).toHaveBeenCalledWith(2, 'חדש');
  });

  it('keeps a large locked snapshot block-aligned after distant edits', async () => {
    const originalWords = makeTranscript();
    const originalText = originalWords.join(' ');
    const callbacks = {
      onTextChange: vi.fn(),
      onWordReplace: vi.fn(),
      onWordClick: vi.fn(),
    };
    const view = render(
      <SyncMirrorLayout
        wordTimings={makeTimings(originalWords)}
        currentTime={0}
        text={originalText}
        syncEnabled={false}
        {...callbacks}
      />,
    );

    await waitFor(() => {
      expect(view.container.querySelectorAll('[data-line]').length).toBeGreaterThan(120);
    }, { timeout: 10_000 });

    const editedWords = [...originalWords];
    editedWords[80] = 'edited-near-start';
    editedWords[5_500] = 'edited-near-end';
    view.rerender(
      <SyncMirrorLayout
        wordTimings={makeTimings(editedWords)}
        currentTime={0}
        text={editedWords.join(' ')}
        syncEnabled={false}
        {...callbacks}
      />,
    );

    await waitFor(() => {
      const editedMarkers = view.container.querySelectorAll('[title="שורה שנערכה"]');
      expect(editedMarkers.length).toBeGreaterThan(0);
      expect(editedMarkers.length).toBeLessThanOrEqual(8);
    }, { timeout: 10_000 });
    // שתי ההמתנות למעלה מקבלות 10 שניות כל אחת, אבל הבדיקה כולה נעצרה אחרי 5 (ברירת המחדל),
    // ולכן נכשלה בגיטהאב תחת עומס (07.12.2026, 7.7 שניות לקובץ). המגבלה מכסה עכשיו את שתיהן.
  }, 25_000);
});
