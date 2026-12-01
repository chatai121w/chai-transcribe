/**
 * בדיקות למצב ההשוואה שבתוך העורך: הצגת גרסה אחרת, מעבר בין ההבדלים, ולקיחת נוסח.
 */
import { useState } from 'react';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  EditorVersionCompare,
  comparableVersions,
  compareVersionLabel,
  versionOptionLabels,
} from './EditorVersionCompare';
import type { TextVersion } from './TextEditHistory';

// השעון נשלט בבדיקות: שתי לקיחות בזו אחר זו הן שתי לחיצות נפרדות, לא לחיצה כפולה
let clock = 1_000_000;
beforeEach(() => {
  clock = 1_000_000;
  vi.spyOn(Date, 'now').mockImplementation(() => clock);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const takeButton = () => screen.getByRole('button', { name: 'קח את הנוסח מהגרסה' }) as HTMLButtonElement;
function takeWording() {
  clock += 1_000;
  fireEvent.click(takeButton());
}

const MINE = 'דלא קרמר אמר רב הון כך למדנו';
const CLAUDE = 'דלא כרבי אמר רב הונא, כך למדנו';

function version(id: string, text: string, extra: Partial<TextVersion> = {}): TextVersion {
  return { id, text, timestamp: new Date(2026, 11, 1, 12, 15), source: 'ai-fix', ...extra };
}

const VERSIONS: TextVersion[] = [
  version('current-edited', MINE, { source: 'manual' }),
  version('engine', MINE, { source: 'original', engineLabel: 'Local CUDA (ivrit-ai/whisper-large-v3-turbo-ct2)' }),
  version('claude', CLAUDE, { actionLabel: 'תיקון שיעור תורה' }),
  version('other', 'טקסט אחר לגמרי של שיעור אחר', { source: 'manual' }),
];

/** הרכיב בתוך "עורך" קטן שמחזיק את הטקסט, כמו שהעורך האמיתי עושה */
function Harness({ initial = MINE, locked = false, onTake = vi.fn(), onShow = vi.fn(), versionId = 'claude' as string | null }) {
  const [text, setText] = useState(initial);
  const [chosen, setChosen] = useState<string | null>(versionId);
  return (
    <>
      <output data-testid="edited-text">{text}</output>
      <button type="button" onClick={() => setText(`${text} ועוד`)}>עריכה ממקום אחר</button>
      <EditorVersionCompare
        editedText={text}
        versions={VERSIONS}
        versionId={chosen}
        onVersionChange={setChosen}
        onClose={vi.fn()}
        blockSizes={[4, 3]}
        locked={locked}
        onTakeWording={(next) => { onTake(next); setText(next); }}
        onShowDifference={onShow}
      />
    </>
  );
}

const differenceButtons = () => screen.getAllByRole('button', { name: /^הבדל:/ });
const editedText = () => screen.getByTestId('edited-text').textContent;

describe('רשימת הגרסאות', () => {
  it('הטקסט הנוכחי וגרסה שזהה לו אינם מוצעים להשוואה', () => {
    expect(comparableVersions(VERSIONS, MINE).map((item) => item.id)).toEqual(['claude', 'other']);
  });

  it('גרסה שנבדלת רק ברווחים ובמעברי שורה אינה מוצעת: לא יהיה בה אף הבדל להציג', () => {
    const spaced = version('spaced', 'דלא קרמר אמר\n\nרב הון  כך למדנו');
    expect(comparableVersions([spaced], MINE)).toEqual([]);
  });

  it('כשיש עריכות שעוד לא נשמרו, המצב השמור האחרון כן מוצע להשוואה', () => {
    // הדף בונה את "הטקסט הנוכחי" מהמצב השמור; כשהטקסט החי שונה ממנו, זו גרסה לכל דבר
    const saved = version('current-edited', MINE, { source: 'manual', actionLabel: 'עריכה ידנית' });
    expect(comparableVersions([saved], `${MINE} ועוד מילה`).map((item) => item.id)).toEqual(['current-edited']);
  });

  it('שתי גרסאות עם אותו טקסט מוצגות פעם אחת', () => {
    const twins = [version('a', CLAUDE), version('b', `${CLAUDE}\n`)];
    expect(comparableVersions(twins, MINE).map((item) => item.id)).toEqual(['a']);
  });

  it('שם פעולה שנשמר באנגלית אינו מוצג; במקומו בא השם העברי של סוג הגרסה', () => {
    // כך שומר עורך הבינה המלאכותית את הגרסאות שלו
    for (const action of ['improve', 'improve • מנוע 1', 'benchmark-fix-3', 'merge-improve']) {
      const label = compareVersionLabel(version('x', CLAUDE, { source: 'ai-improve', actionLabel: action }));
      expect(label, action).toBe('שיפור ניסוח · 1.12 12:15 · 7 מילים');
    }
  });

  it('לכל סוג של גרסה יש שם בעברית', () => {
    const sources: TextVersion['source'][] = ['original', 'manual', 'ai-improve', 'ai-sources', 'ai-readable',
      'ai-custom', 'ai-fix', 'ai-grammar', 'ai-punctuation', 'ai-paragraphs', 'ai-bullets', 'ai-headings',
      'ai-expand', 'ai-shorten', 'ai-summarize', 'ai-translate', 'ai-speakers', 'ai-tone'];
    const labels = sources.map((source) => compareVersionLabel(version('x', CLAUDE, { source })));
    for (const label of labels) expect(label).not.toMatch(/[A-Za-z]/);
    expect(new Set(labels).size).toBe(sources.length);
  });

  it('כמה גרסאות עם אותו שם בדיוק מקבלות מספר, כדי שאפשר יהיה להבחין ביניהן', () => {
    const edits = [
      version('e1', 'טקסט אחד שתיים שלוש', { source: 'manual' }),
      version('e2', 'טקסט אחר שתיים שלוש', { source: 'manual' }),
      version('fix', CLAUDE, { source: 'ai-fix' }),
    ];
    const labels = versionOptionLabels(edits);
    expect(labels.get('e1')).toBe('עריכה ידנית · 1.12 12:15 · 4 מילים (1)');
    expect(labels.get('e2')).toBe('עריכה ידנית · 1.12 12:15 · 4 מילים (2)');
    expect(labels.get('fix')).toBe('תיקון ועיבוד · 1.12 12:15 · 7 מילים');
  });

  it('שם הגרסה אומר מה היא, מאיזה מנוע, מתי וכמה מילים — בעברית', () => {
    const label = compareVersionLabel(VERSIONS[1]);
    expect(label).toBe('תמלול ראשון · השרת המקומי · עברית, מהיר · 1.12 12:15 · 7 מילים');
    expect(compareVersionLabel(VERSIONS[2])).toContain('תיקון שיעור תורה');
    expect(label).not.toMatch(/[A-Za-z]/);
  });

  it('גרסה שנוצרה מתיקון: מוצג תיאור התיקון בעברית, בלי הפרטים הטכניים שבסוגריים', () => {
    // כך נשמרת בפועל גרסה שקלוד תיקן: בשדה המנוע יש תיאור של הפעולה ולא שם של מנוע
    const fixed = version('fix', CLAUDE, {
      actionLabel: 'תיקון ועיבוד',
      engineLabel: 'תיקון שיעור תורה, דיוק מרבי (עד שני: Local CUDA (ivrit-ai/whisper-large-v3-ct2))',
    });
    const label = compareVersionLabel(fixed);
    expect(label).toBe('תיקון ועיבוד · תיקון שיעור תורה, דיוק מרבי · 1.12 12:15 · 7 מילים');
    expect(label).not.toMatch(/[A-Za-z]/);
  });

  it('מנוע שלא זוהה ושמו באנגלית אינו מוצג בשם הגרסה', () => {
    const label = compareVersionLabel(version('x', CLAUDE, { actionLabel: 'עיבוד', engineLabel: 'SomeEngine v2' }));
    expect(label).toBe('עיבוד · 1.12 12:15 · 7 מילים');
  });

  it('בלי גרסה נבחרת מוצגת הנחיה לבחור, ואין הבדלים', () => {
    render(<Harness versionId={null} />);
    expect(screen.getByText(/בחר למעלה גרסה אחרת/)).toBeTruthy();
    expect(screen.queryAllByRole('button', { name: /^הבדל:/ })).toEqual([]);
  });

  it('בחירת גרסה מהרשימה מציגה אותה', () => {
    render(<Harness versionId={null} />);
    fireEvent.change(screen.getByRole('combobox', { name: 'גרסה להשוואה' }), { target: { value: 'claude' } });
    expect(differenceButtons()).toHaveLength(2);
  });
});

describe('הצגת ההבדלים', () => {
  it('רק מילים שונות מסומנות; הבדל של פיסוק מוסתר עד שמבקשים אותו', () => {
    render(<Harness />);
    expect(differenceButtons().map((button) => button.textContent)).toEqual(['כרבי', 'הונא,']);
    expect(screen.getByTestId('compare-difference-count').textContent).toBe('הבדל 1 מתוך 2');
  });

  it('"הצג גם הבדלי פיסוק וניקוד" מוסיף את הבדלי הפיסוק', () => {
    render(<Harness initial={'דלא כרבי אמר רב הונא כך למדנו'} />);
    expect(screen.getByTestId('compare-difference-count').textContent).toBe('אין הבדלים במילים');
    fireEvent.click(screen.getByRole('checkbox', { name: 'הצג גם הבדלי פיסוק וניקוד' }));
    expect(differenceButtons().map((button) => button.textContent)).toEqual(['הונא,']);
  });

  it('הגרסה מוצגת גוש מול גוש, לפי הגושים של העורך', () => {
    const view = render(<Harness />);
    const blocks = view.container.querySelectorAll('[data-compare-block]');
    expect(blocks).toHaveLength(2);
    expect(blocks[0].textContent).toContain('כרבי');
    expect(blocks[1].textContent).toContain('הונא');
  });

  it('אין ברכיב משטח עריכה ואין בו סימני המילים של העורך', () => {
    // הסנכרון לשמע, החיפוש ותפריט התיקון מחפשים את הסימנים האלה בכל המסך
    const view = render(<Harness />);
    const pane = view.container.querySelector('[data-testid="editor-version-compare"]')!;
    expect(pane.querySelector('[contenteditable]')).toBeNull();
    expect(pane.querySelector('textarea')).toBeNull();
    expect(pane.querySelector('[data-word-index]')).toBeNull();
  });
});

describe('מעבר בין ההבדלים', () => {
  it('ההבדל הראשון נבחר, ורואים מה כתוב בכל צד', () => {
    render(<Harness />);
    const selected = screen.getByTestId('compare-selected-difference');
    expect(selected.textContent).toContain('אצלך: קרמר');
    expect(selected.textContent).toContain('בגרסה: כרבי');
  });

  it('"ההבדל הבא" עובר להבדל הבא ומבקש מהעורך להראות את המילה המקבילה', () => {
    const onShow = vi.fn();
    render(<Harness onShow={onShow} />);
    fireEvent.click(screen.getByRole('button', { name: 'ההבדל הבא' }));
    expect(screen.getByTestId('compare-difference-count').textContent).toBe('הבדל 2 מתוך 2');
    expect(screen.getByTestId('compare-selected-difference').textContent).toContain('אצלך: הון');
    // "הון" היא המילה החמישית בטקסט הנערך (מספר 4 בספירה מאפס)
    expect(onShow).toHaveBeenLastCalledWith(expect.anything(), 4);
    expect((screen.getByRole('button', { name: 'ההבדל הבא' }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('לחיצה על הבדל בוחרת אותו', () => {
    render(<Harness />);
    fireEvent.click(differenceButtons()[1]);
    expect(screen.getByTestId('compare-difference-count').textContent).toBe('הבדל 2 מתוך 2');
  });

  it('כניסה למצב ההשוואה אינה מקפיצה את המסך', () => {
    const onShow = vi.fn();
    render(<Harness onShow={onShow} />);
    expect(onShow).not.toHaveBeenCalled();
  });

  it('לחיצה על ההבדל שכבר נבחר מראה אותו מיד, ואינה משאירה גלילה תלויה לעריכה הבאה', () => {
    const onShow = vi.fn();
    render(<Harness onShow={onShow} />);
    fireEvent.click(differenceButtons()[0]);
    expect(onShow).toHaveBeenCalledTimes(1);
    // עריכה ממקום אחר משנה את הטקסט; הדף אינו אמור לקפוץ בגללה
    fireEvent.click(screen.getByRole('button', { name: 'עריכה ממקום אחר' }));
    expect(onShow).toHaveBeenCalledTimes(1);
  });

  it('אחרי שנלקח ההבדל האחרון, עריכה ממקום אחר אינה מקפיצה את הדף', () => {
    const onShow = vi.fn();
    render(<Harness onShow={onShow} initial={'דלא כרבי אמר רב הון כך למדנו'} />);
    takeWording();
    const calls = onShow.mock.calls.length;
    fireEvent.click(screen.getByRole('button', { name: 'עריכה ממקום אחר' }));
    expect(onShow.mock.calls.length).toBe(calls);
  });
});

describe('לקיחת נוסח מהגרסה', () => {
  it('רק ההבדל שנבחר נכנס לטקסט, והמונה מתעדכן', () => {
    const onTake = vi.fn();
    render(<Harness onTake={onTake} />);
    takeWording();
    expect(onTake).toHaveBeenCalledWith('דלא כרבי אמר רב הון כך למדנו');
    expect(editedText()).toBe('דלא כרבי אמר רב הון כך למדנו');
    expect(screen.getByTestId('compare-difference-count').textContent).toBe('הבדל 1 מתוך 1');
    expect(screen.getByTestId('compare-selected-difference').textContent).toContain('אצלך: הון');
  });

  it('אחרי שלוקחים את כל ההבדלים אין עוד מה לקחת', () => {
    render(<Harness />);
    takeWording();
    takeWording();
    expect(editedText()).toBe('דלא כרבי אמר רב הונא, כך למדנו');
    expect(screen.getByTestId('compare-difference-count').textContent).toBe('אין הבדלים במילים');
    expect(screen.queryByRole('button', { name: 'קח את הנוסח מהגרסה' })).toBeNull();
  });

  it('לחיצה כפולה מהירה לוקחת הבדל אחד בלבד, ולא גם את ההבדל הבא שעוד לא נראה', () => {
    const onTake = vi.fn();
    render(<Harness onTake={onTake} />);
    clock += 1_000;
    fireEvent.click(takeButton());
    clock += 120;
    fireEvent.click(takeButton());
    expect(onTake).toHaveBeenCalledTimes(1);
    expect(editedText()).toBe('דלא כרבי אמר רב הון כך למדנו');
    // אחרי רגע הלחיצה הבאה היא לחיצה רגילה
    takeWording();
    expect(onTake).toHaveBeenCalledTimes(2);
  });

  it('"בטל את הלקיחה האחרונה" מחזיר את הטקסט שהיה', () => {
    render(<Harness />);
    expect(screen.queryByRole('button', { name: 'בטל את הלקיחה האחרונה' })).toBeNull();
    takeWording();
    fireEvent.click(screen.getByRole('button', { name: 'בטל את הלקיחה האחרונה' }));
    expect(editedText()).toBe(MINE);
    expect(screen.getByTestId('compare-difference-count').textContent).toBe('הבדל 1 מתוך 2');
  });

  it('עריכה שנעשתה במקום אחר מרוקנת את הביטול, כדי שביטול לא ימחק אותה', () => {
    render(<Harness />);
    takeWording();
    fireEvent.click(screen.getByRole('button', { name: 'עריכה ממקום אחר' }));
    expect(screen.queryByRole('button', { name: 'בטל את הלקיחה האחרונה' })).toBeNull();
    expect(editedText()).toContain('ועוד');
  });

  it('בצד נעול אפשר לקרוא ולעבור בין ההבדלים, אבל לא לקחת נוסח', () => {
    const onTake = vi.fn();
    render(<Harness locked onTake={onTake} />);
    const take = screen.getByRole('button', { name: 'קח את הנוסח מהגרסה' }) as HTMLButtonElement;
    expect(take.disabled).toBe(true);
    fireEvent.click(take);
    expect(onTake).not.toHaveBeenCalled();
    expect(screen.getByText(/הצד הזה נעול/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'ההבדל הבא' }));
    expect(screen.getByTestId('compare-difference-count').textContent).toBe('הבדל 2 מתוך 2');
  });

  it('מילים שאינן בגרסה מוצגות מחוקות, ולקיחה מוחקת אותן', () => {
    render(<Harness initial={'דלא כרבי מיותר אמר רב הונא, כך למדנו'} />);
    const [button] = differenceButtons();
    expect(within(button).getByText('מיותר').tagName).toBe('DEL');
    takeWording();
    expect(editedText()).toBe(CLAUDE);
  });
});

describe('גרסה שונה מדי', () => {
  it('החלפת גרסה מתחילה מההבדל הראשון', () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole('button', { name: 'ההבדל הבא' }));
    fireEvent.change(screen.getByRole('combobox', { name: 'גרסה להשוואה' }), { target: { value: 'other' } });
    expect(screen.getByTestId('compare-difference-count').textContent).toMatch(/^הבדל 1 מתוך/);
  });
});
