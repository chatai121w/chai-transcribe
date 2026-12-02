/**
 * מצב ההשוואה לגרסה אחרת, בתוך העורך עם שני הצדדים.
 *
 * הבדיקות כאן שומרות על שני דברים: שהמצב החדש עובד מקצה לקצה (כניסה, לקיחת נוסח,
 * יציאה), ושהוא אינו נוגע במה שהיה: בלי גרסאות אין כפתור, מחוץ למצב העורך נראה כמו
 * תמיד, ונעילה חוסמת לקיחה כמו שהיא חוסמת כל עריכה אחרת.
 */
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { SyncMirrorLayout } from './SyncMirrorLayout';
import type { TextVersion } from './TextEditHistory';

vi.mock('./ExportButton', () => ({ ExportButton: () => null }));

const MINE = 'דלא קרמר אמר רב הון כך למדנו במשנה';
const CLAUDE = 'דלא כרבי אמר רב הונא כך למדנו במשנה';
const TIMINGS = MINE.split(' ').map((word, index) => ({ word, start: index, end: index + 0.8 }));

function version(id: string, text: string, extra: Partial<TextVersion> = {}): TextVersion {
  return { id, text, timestamp: new Date(2026, 11, 1, 12, 15), source: 'ai-fix', ...extra };
}

const ONE_OTHER = [version('current-edited', MINE, { source: 'manual' }), version('claude', CLAUDE)];
const TWO_OTHERS = [...ONE_OTHER, version('second', 'דלא קרמר אמר רב הונא כך למדנו במשנה', { source: 'original' })];

function renderSync(props: Partial<React.ComponentProps<typeof SyncMirrorLayout>> = {}) {
  const onTextChange = vi.fn();
  const view = render(
    <SyncMirrorLayout
      wordTimings={TIMINGS}
      currentTime={0}
      text={MINE}
      syncEnabled
      onTextChange={onTextChange}
      onWordReplace={vi.fn()}
      onWordClick={vi.fn()}
      compareVersions={ONE_OTHER}
      {...props}
    />,
  );
  return { ...view, onTextChange };
}

const openButton = () => screen.queryByTestId('open-version-compare');
const pane = () => screen.queryByTestId('editor-version-compare');

beforeEach(() => localStorage.clear());
afterEach(() => { cleanup(); localStorage.clear(); });

describe('כניסה למצב ההשוואה', () => {
  it('בלי גרסאות אין כפתור, והעורך נראה כמו תמיד', async () => {
    renderSync({ compareVersions: undefined });
    await waitFor(() => expect(screen.getAllByText('קרמר').length).toBeGreaterThan(0));
    expect(openButton()).toBeNull();
    expect(pane()).toBeNull();
    expect(screen.getByText(/שני הצדדים זהים כרגע/)).toBeTruthy();
  });

  it('כשכל הגרסאות זהות לטקסט הנוכחי אין למה להשוות, ואין כפתור', () => {
    renderSync({ compareVersions: [version('current-edited', MINE), version('same', MINE)] });
    expect(openButton()).toBeNull();
  });

  it('עד שלוחצים על הכפתור שום דבר לא משתנה במסך', () => {
    renderSync();
    expect(openButton()).not.toBeNull();
    expect(pane()).toBeNull();
    expect(screen.getByText(/שני הצדדים זהים כרגע/)).toBeTruthy();
  });

  it('גרסה אחת בלבד: נכנסים ישר אליה, וההבדלים מסומנים', () => {
    renderSync();
    fireEvent.click(openButton()!);
    expect(pane()).not.toBeNull();
    expect(screen.getByTestId('compare-difference-count').textContent).toBe('הבדל 1 מתוך 2');
    expect(openButton()).toBeNull();
    expect(screen.queryByText(/שני הצדדים זהים כרגע/)).toBeNull();
  });

  it('כמה גרסאות: קודם בוחרים למה להשוות', () => {
    renderSync({ compareVersions: TWO_OTHERS });
    fireEvent.click(openButton()!);
    expect(screen.getByText(/בחר למעלה גרסה אחרת/)).toBeTruthy();
    fireEvent.change(screen.getByRole('combobox', { name: 'גרסה להשוואה' }), { target: { value: 'second' } });
    expect(screen.getByTestId('compare-difference-count').textContent).toBe('הבדל 1 מתוך 1');
  });
});

describe('בזמן ההשוואה', () => {
  it('הטקסט הנערך נשאר בצד השני, עם סימני המילים שלו', async () => {
    const view = renderSync();
    fireEvent.click(openButton()!);
    await waitFor(() => expect(view.container.querySelectorAll('[data-word-index]').length).toBe(MINE.split(' ').length));
    expect(pane()!.querySelector('[data-word-index]')).toBeNull();
  });

  it('גם כשהעורך בעמודה אחת, במצב ההשוואה מוצגות שתי העמודות — והבחירה השמורה אינה משתנה', async () => {
    localStorage.setItem('sync_mirror_single_column_v1', '1');
    const view = renderSync();
    fireEvent.click(openButton()!);
    await waitFor(() => expect(view.container.querySelectorAll('[data-word-index]').length).toBeGreaterThan(0));
    expect(view.container.querySelector('[role="separator"]')).not.toBeNull();
    expect(localStorage.getItem('sync_mirror_single_column_v1')).toBe('1');
  });

  it('לקיחת נוסח שולחת לעורך את הטקסט המתוקן, ורק ההבדל שנבחר משתנה', () => {
    const { onTextChange } = renderSync();
    fireEvent.click(openButton()!);
    fireEvent.click(screen.getByRole('button', { name: 'קח את הנוסח מהגרסה' }));
    expect(onTextChange).toHaveBeenCalledTimes(1);
    expect(onTextChange).toHaveBeenCalledWith('דלא כרבי אמר רב הון כך למדנו במשנה');
  });

  it('כשהצד השמאלי נעול הלקיחה חסומה, כמו כל עריכה אחרת מהצד הזה', () => {
    localStorage.setItem('sync_mirror_locked_pane', 'left');
    const { onTextChange } = renderSync();
    fireEvent.click(openButton()!);
    const take = screen.getByRole('button', { name: 'קח את הנוסח מהגרסה' }) as HTMLButtonElement;
    expect(take.disabled).toBe(true);
    fireEvent.click(take);
    expect(onTextChange).not.toHaveBeenCalled();
    // הקריאה והמעבר בין ההבדלים ממשיכים לעבוד גם בצד נעול
    fireEvent.click(screen.getByRole('button', { name: 'ההבדל הבא' }));
    expect(screen.getByTestId('compare-difference-count').textContent).toBe('הבדל 2 מתוך 2');
  });

  it('מעבר להבדל מסמן לרגע את המילה המקבילה בטקסט הנערך', async () => {
    const view = renderSync();
    fireEvent.click(openButton()!);
    await waitFor(() => expect(view.container.querySelector('[data-word-index="4"]')).not.toBeNull());
    fireEvent.click(screen.getByRole('button', { name: 'ההבדל הבא' }));
    await waitFor(() => expect(view.container.querySelector('[data-compare-flash="true"]')).not.toBeNull());
    expect(view.container.querySelector('[data-compare-flash="true"]')!.getAttribute('data-word-index')).toBe('4');
  });
});

describe('מצבים אחרים של העורך בזמן ההשוואה', () => {
  const EDITED = 'דלא קרמר אמר רב הון כך למדנו במשנה ונוסף';

  it('גם כשהצד הימני נעול עם יישור אחד לאחד, בזמן ההשוואה הוא מציג את הטקסט הנערך ולא את הצילום הנעול', async () => {
    // בלי זה נוסח שנלקח לא היה נראה בשום מקום, והמילה המקבילה הייתה מסומנת בטקסט אחר
    localStorage.setItem('sync_mirror_locked_pane', 'right');
    localStorage.setItem('sync_mirror_alignment_mode', 'mirrored-padded');
    const props = {
      wordTimings: TIMINGS, currentTime: 0, syncEnabled: true, compareVersions: ONE_OTHER,
      onTextChange: vi.fn(), onWordReplace: vi.fn(), onWordClick: vi.fn(),
    };
    const view = render(<SyncMirrorLayout {...props} text={MINE} />);
    // הטקסט משתנה אחרי הנעילה: הצילום הנעול נשאר הטקסט הישן
    view.rerender(<SyncMirrorLayout {...props} text={EDITED} />);
    fireEvent.click(openButton()!);
    await waitFor(() => {
      const words = [...view.container.querySelectorAll('[data-word-index]')].map((node) => node.textContent);
      expect(words).toContain('ונוסף');
    });
    const shown = [...view.container.querySelectorAll('[data-word-index]')];
    expect(shown).toHaveLength(EDITED.split(' ').length);
  });

  it('כפתור העמודות אינו פעיל בזמן ההשוואה, וחוזר לפעול אחריה', () => {
    renderSync();
    const columns = () => screen.getByRole('button', { name: /שתיים|עמודה/ }) as HTMLButtonElement;
    expect(columns().disabled).toBe(false);
    fireEvent.click(openButton()!);
    expect(columns().disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'סיום ההשוואה' }));
    expect(columns().disabled).toBe(false);
  });
});

describe('יציאה ממצב ההשוואה', () => {
  it('"סיום ההשוואה" מחזיר את הצד השמאלי למצב הרגיל, והכפתור חוזר', () => {
    renderSync();
    fireEvent.click(openButton()!);
    fireEvent.click(screen.getByRole('button', { name: 'סיום ההשוואה' }));
    expect(pane()).toBeNull();
    expect(openButton()).not.toBeNull();
    expect(screen.getByText(/שני הצדדים זהים כרגע/)).toBeTruthy();
  });
});

describe('גרסת בסיס', () => {
  const BASE = 'דלא קרמר אמר רב הון כך למדנו בברייתא';
  const saveBase = (key: string) => localStorage.setItem(`sync_mirror_baseline_v2:${key}`, JSON.stringify({ text: BASE, at: 1 }));

  it('מוצעת באותה השוואה, ולקיחה ממנה מתקנת רק את ההבדל', () => {
    saveBase('שיעור-א');
    const { onTextChange } = renderSync({ compareVersions: undefined, correctionStorageKey: 'שיעור-א' });
    fireEvent.click(openButton()!);
    expect(screen.getByRole('combobox', { name: 'גרסה להשוואה' }).textContent).toContain('גרסת בסיס');
    fireEvent.click(screen.getByRole('button', { name: 'קח את הנוסח מהגרסה' }));
    expect(onTextChange).toHaveBeenCalledWith('דלא קרמר אמר רב הון כך למדנו בברייתא');
  });

  it('בסיס של שיעור אחד אינו מופיע בשיעור אחר', () => {
    saveBase('שיעור-א');
    localStorage.setItem('sync_mirror_baseline_v1', 'טקסט של שיעור אחר לגמרי');
    renderSync({ compareVersions: undefined, correctionStorageKey: 'שיעור-ב' });
    expect(openButton()).toBeNull();
  });
});
