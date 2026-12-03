/**
 * בדיקות לכפתור "תיקון שיעור תורה" שבעורך, כולל מצב "דיוק מרבי".
 *
 * מה שחשוב כאן: בלי תמלול נוסף הכפתור מתנהג בדיוק כמו שנמדד; עם תמלול נוסף —
 * הוא נבחר מראש (03.12.2026: הבחירה הטובה ביותר כברירת מחדל), ואפשר לבטל; ותוצאה
 * שנפסלה אינה נכנסת לעורך.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const run = vi.fn();
let fallbackNote = '';
const toastCalls: Array<Record<string, unknown>> = [];

vi.mock('@/hooks/useTranscriptFormatting', () => ({
  useTranscriptFormatting: () => ({
    run,
    selected: () => 'cloud:claude-fable-5-2',
    saveSelection: vi.fn(),
    takeFallbackNote: () => { const note = fallbackNote; fallbackNote = ''; return note; },
    options: [{ value: 'cloud:claude-fable-5-2', label: 'קלוד' }],
  }),
}));
vi.mock('@/hooks/use-toast', () => ({
  toast: (args: Record<string, unknown>) => { toastCalls.push(args); },
}));
// רשימת הבחירה של ספריית הממשק אינה נפתחת בסביבת הבדיקה, ולכן מוחלפת כאן ברשימה רגילה
vi.mock('@/components/ui/select', () => ({
  Select: ({ value, onValueChange, children }: { value: string; onValueChange: (value: string) => void; children: React.ReactNode }) => (
    <select value={value} onChange={(event) => onValueChange(event.target.value)} data-testid="select">{children}</select>
  ),
  SelectTrigger: () => null,
  SelectValue: () => null,
  SelectContent: ({ children }: { children: React.ReactNode }) => <>{children}</>,
  SelectItem: ({ value, children }: { value: string; children: React.ReactNode }) => <option value={value}>{children}</option>,
}));

import { TorahLessonFixPanel } from './TorahLessonFixPanel';

const MAIN = 'אמר רבי אלעזר הלכה כדברי חכמים בכל מקום ואין חולקים על זה';
const OTHER = 'אמר רבי אליעזר הלכה כדברי חכמים בכל מקום ואין חולקים על זה';
const VERSIONS = [{ id: 'v1', text: OTHER, engineLabel: 'מהיר + לשון הקודש', timestamp: new Date(2026, 11, 1) }];

beforeEach(() => {
  run.mockReset();
  toastCalls.length = 0;
  fallbackNote = '';
  // הבדיקות הוותיקות בודקות שליחה מיידית; חצי מחיר (ברירת המחדל מ-03.12.2026) נבדק בנפרד
  localStorage.setItem('torah-fix-half-price', '0');
});

describe('תיקון שיעור תורה בעורך', () => {
  it('בלי תמלול נוסף: נשלח רק הטקסט, כמו שנמדד, והתוצאה חוזרת עם שם לגרסה', async () => {
    run.mockResolvedValue('טקסט מתוקן');
    const onResult = vi.fn();
    render(<TorahLessonFixPanel text={MAIN} onResult={onResult} />);

    await userEvent.click(screen.getByRole('button', { name: /תיקון שיעור תורה/ }));

    await waitFor(() => expect(onResult).toHaveBeenCalledWith('טקסט מתוקן', 'תיקון שיעור תורה'));
    expect(run).toHaveBeenCalledWith(MAIN, 'fix_torah_lesson');
  });

  it('בלי תמלול נוסף אין בכלל בחירה של דיוק מרבי', () => {
    render(<TorahLessonFixPanel text={MAIN} onResult={vi.fn()} />);
    expect(screen.queryByText(/דיוק מרבי/)).toBeNull();
  });

  it('תמלול נוסף קיים נבחר מראש, ומי שמבטל אותו שולח רק את הטקסט', async () => {
    run.mockResolvedValue('טקסט מתוקן');
    render(<TorahLessonFixPanel text={MAIN} versions={VERSIONS} onResult={vi.fn()} />);
    expect(screen.getByText('דיוק מרבי, עם: מהיר + לשון הקודש')).toBeTruthy();

    const selects = screen.getAllByTestId('select');
    await userEvent.selectOptions(selects[selects.length - 1], 'none');
    await userEvent.click(screen.getByRole('button', { name: /תיקון שיעור תורה/ }));

    await waitFor(() => expect(run).toHaveBeenCalledWith(MAIN, 'fix_torah_lesson'));
  });

  it('תמלול נוסף אחד: נשלח מראש כעד שני, והגרסה נקראת בהתאם', async () => {
    run.mockResolvedValue('טקסט מתוקן');
    const onResult = vi.fn();
    render(<TorahLessonFixPanel text={MAIN} versions={VERSIONS} onResult={onResult} />);

    await userEvent.click(screen.getByRole('button', { name: /תיקון שיעור תורה/ }));

    await waitFor(() => expect(run).toHaveBeenCalledWith(MAIN, 'fix_torah_lesson', { secondText: OTHER }));
    expect(onResult).toHaveBeenCalledWith('טקסט מתוקן', 'תיקון שיעור תורה, דיוק מרבי (עד שני: מהיר + לשון הקודש)');
  });

  it('עם שני תמלולים נוספים אפשר לשלוח את שניהם, החדש ביותר כעד שני', async () => {
    run.mockResolvedValue('טקסט מתוקן');
    const onResult = vi.fn();
    const THIRD = 'אמר ר אליעזר הלכה כדברי חכמים בכל מקום ואין חולקים על זה';
    const versions = [...VERSIONS, { id: 'v2', text: THIRD, engineLabel: 'מדויק', timestamp: new Date(2026, 10, 30) }];
    render(<TorahLessonFixPanel text={MAIN} versions={versions} onResult={onResult} />);

    // שני תמלולים נוספים: "עם שניהם" נבחר מראש, בלי שהמשתמש צריך לבחור
    await userEvent.click(screen.getByRole('button', { name: /תיקון שיעור תורה/ }));

    await waitFor(() => expect(run).toHaveBeenCalledWith(MAIN, 'fix_torah_lesson', { secondText: OTHER, thirdText: THIRD }));
    expect(onResult).toHaveBeenCalledWith('טקסט מתוקן', 'תיקון שיעור תורה, דיוק מרבי (עדים: מהיר + לשון הקודש, מדויק)');
  });

  it('עם תמלול נוסף אחד בלבד אין אפשרות של שניים', () => {
    render(<TorahLessonFixPanel text={MAIN} versions={VERSIONS} onResult={vi.fn()} />);
    expect(screen.queryByText(/עם שניהם/)).toBeNull();
  });

  it('תוצאה שנפסלה אינה חוזרת לעורך, והמשתמש מקבל הודעה', async () => {
    run.mockRejectedValue(new Error('התוצאה נפסלה כי אורך הטקסט השתנה בהרבה'));
    const onResult = vi.fn();
    render(<TorahLessonFixPanel text={MAIN} onResult={onResult} />);

    await userEvent.click(screen.getByRole('button', { name: /תיקון שיעור תורה/ }));

    await waitFor(() => expect(toastCalls.length).toBe(1));
    expect(toastCalls[0].variant).toBe('destructive');
    expect(onResult).not.toHaveBeenCalled();
  });

  it('כשקלוד לא זמין והתיקון עבר לדרך הרגילה — הגרסה והודעה אומרות זאת', async () => {
    run.mockImplementation(async () => { fallbackNote = 'שרת התמלול המקומי אינו זמין'; return 'טקסט מתוקן'; });
    const onResult = vi.fn();
    render(<TorahLessonFixPanel text={MAIN} versions={VERSIONS} onResult={onResult} />);

    await userEvent.click(screen.getByRole('button', { name: /תיקון שיעור תורה/ }));

    await waitFor(() => expect(onResult).toHaveBeenCalledWith('טקסט מתוקן', 'תיקון שיעור תורה (דרך רגילה, קלוד לא זמין)'));
    expect(String(toastCalls[0].title)).toContain('בדרך הרגילה');
  });

  it('בלי טקסט לא נשלח דבר', async () => {
    render(<TorahLessonFixPanel text="   " onResult={vi.fn()} />);
    await userEvent.click(screen.getByRole('button', { name: /תיקון שיעור תורה/ }));
    expect(run).not.toHaveBeenCalled();
  });
});

describe('חצי מחיר בכפתור התיקון', () => {
  it('בלי בחירה קודמת — חצי מחיר מסומן מראש, ונשלח batch', async () => {
    localStorage.clear();
    run.mockResolvedValue('טקסט מתוקן');
    const onResult = vi.fn();
    render(<TorahLessonFixPanel text={MAIN} onResult={onResult} />);
    expect((screen.getByLabelText('חצי מחיר (לא דחוף)') as HTMLInputElement).checked).toBe(true);
    await userEvent.click(screen.getByRole('button', { name: /תיקון שיעור תורה/ }));
    await waitFor(() => expect(run).toHaveBeenCalledWith(MAIN, 'fix_torah_lesson', { batch: true }));
    expect(onResult).toHaveBeenCalledWith('טקסט מתוקן', 'תיקון שיעור תורה, חצי מחיר');
  });

  it('מי שמוריד את הסימון — נשלח מיידי, והבחירה נזכרת', async () => {
    localStorage.clear();
    run.mockResolvedValue('טקסט מתוקן');
    render(<TorahLessonFixPanel text={MAIN} onResult={vi.fn()} />);
    await userEvent.click(screen.getByLabelText('חצי מחיר (לא דחוף)'));
    await userEvent.click(screen.getByRole('button', { name: /תיקון שיעור תורה/ }));
    await waitFor(() => expect(run).toHaveBeenCalledWith(MAIN, 'fix_torah_lesson'));
    expect(localStorage.getItem('torah-fix-half-price')).toBe('0');
  });
});
