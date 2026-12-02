import { readFileSync } from 'node:fs';
import { useState } from 'react';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { SyncMirrorLayout } from './SyncMirrorLayout';

vi.mock('./ExportButton', () => ({ ExportButton: () => null }));

/**
 * נעילת צד, ושמירות.
 *
 * הנעילה מבטיחה למשתמש דבר אחד: "שחרר את הנעילה כדי לערוך". הבטחה
 * כזאת שווה בדיוק כמו המסלול החלש ביותר שעוקף אותה — ונמצאו שניים
 * שעקפו, בלי הודעה ובלי שום סימן.
 *
 * הבדיקות כאן נכתבו אחרי שהתגלו, והן קוראות את הקוד עצמו ולא רק
 * מריצות אותו: מסלול שעוקף נראה בדיוק כמו מסלול תקין בזמן ריצה,
 * וההבדל ביניהם הוא שורה אחת בקוד.
 */

const SRC = readFileSync('src/components/SyncMirrorLayout.tsx', 'utf8');
const TEXT = 'מסכת בכורות עוסקת בדיני בכורות';

beforeEach(() => localStorage.clear());
afterEach(() => { cleanup(); localStorage.clear(); });

describe('מי רשאי לשנות את הטקסט', () => {
  it('העריכה בצד עוברת דרך שומר הנעילה', () => {
    expect(SRC).toContain("onChange={(v) => handleTextChangeFromPane('left', v)}");
  });

  it('סרגל הסימון עובר דרך שומר הנעילה', () => {
    // הוא שינה את הטקסט בשלושה מקומות וקיבל את הפונקציה הגולמית,
    // ולכן סימון שינה טקסט גם בצד נעול.
    const i = SRC.indexOf('<TextMarkingOverlay');
    expect(i).toBeGreaterThan(-1);
    const block = SRC.slice(i, i + 400);
    expect(block).toContain('handleTextChangeFromPane');
    expect(block).not.toMatch(/onTextChange=\{onTextChange\}/);
  });

  it('השומר באמת חוסם את הצד הנעול', () => {
    const i = SRC.indexOf('const handleTextChangeFromPane');
    const block = SRC.slice(i, i + 400);
    expect(block).toContain('lockedPane === side');
    expect(block).toContain('return');
  });

  it('הנעילה נשמרת בין טעינות', () => {
    expect(SRC).toContain("localStorage.setItem('sync_mirror_locked_pane'");
    expect(SRC).toContain("localStorage.getItem('sync_mirror_locked_pane')");
  });
});

describe('עקיפות מוכרות שנשארו בכוונה', () => {
  /**
   * מסלולים שמשנים טקסט בלי לעבור בשומר: העריכה המלאה (שאינה נפתחת
   * כשצד העריכה נעול), והחזרה לגרסת בסיס, שהיא פעולה מפורשת מתפריט.
   *
   * הבדיקה אינה אוסרת עליהם — היא רק מוודאת שמספרם לא גדל בלי
   * שאף אחד שם לב.
   */
  it('מספר המסלולים הישירים אינו גדל', () => {
    const direct = (SRC.match(/[^a-zA-Z]onTextChange\(/g) || []).length;
    expect(direct).toBeLessThanOrEqual(5);
  });
});

describe('שמירות', () => {
  it('שמירה מתוך העורך עוברת באותה עטיפה כמו הכפתור', () => {
    // בלעדיה שמירה מהעורך הייתה שקטה: בלי אישור ובלי הודעת שגיאה.
    expect(SRC).toContain('onSaveReplaceOriginal={onSaveReplace ? handleSaveLocalAndCloud : undefined}');
  });

  it('העטיפה מודיעה גם על הצלחה וגם על כישלון', () => {
    const i = SRC.indexOf('const handleSaveLocalAndCloud');
    const block = SRC.slice(i, i + 500);
    expect(block).toContain('נשמר');
    expect(block).toContain('destructive');
  });

  it('אין שתי עטיפות שמירה שונות', () => {
    // שתי עטיפות פירושן שתי התנהגויות לאותה פעולה, וזה בדיוק
    // מה שהיה כאן.
    const wrappers = (SRC.match(/const handleSave\w*LocalAndCloud/g) || []).length;
    expect(wrappers).toBe(1);
  });
});

describe('המסך עדיין עובד', () => {
  it('נטען ומציג את הטקסט', async () => {
    const view = render(
      <SyncMirrorLayout
        wordTimings={[]}
        currentTime={0}
        text={TEXT}
        syncEnabled={false}
        onTextChange={vi.fn()}
        onWordReplace={vi.fn()}
        onWordClick={vi.fn()}
      />,
    );
    await waitFor(() => expect(view.container.textContent).toContain('בכורות'));
  });

});

describe('עריכה מלאה', () => {
  const Host = ({ onChange }: { onChange: (text: string) => void }) => {
    const [text, setText] = useState(TEXT);
    return (
      <SyncMirrorLayout
        wordTimings={[]} currentTime={0} text={text} syncEnabled={false} enableRichEdit
        onTextChange={(next) => { onChange(next); setText(next); }}
        onWordReplace={vi.fn()} onWordClick={vi.fn()}
      />
    );
  };
  const openEdit = () => fireEvent.click(screen.getByTitle('פתח עורך טקסט מלא'));

  it('ביטול מחזיר את הטקסט, גם אחרי שהטיוטה כבר נשלחה לבד', async () => {
    const onChange = vi.fn();
    render(<Host onChange={onChange} />);
    openEdit();
    const box = await screen.findByTestId('full-edit-textarea');
    fireEvent.change(box, { target: { value: 'טקסט אחר' } });
    fireEvent.blur(box);
    expect(onChange).toHaveBeenLastCalledWith('טקסט אחר');
    fireEvent.click(screen.getByText('ביטול'));
    expect(onChange).toHaveBeenLastCalledWith(TEXT);
  });

  it('החלה שומרת את מה שנכתב, וביטול בלי שינוי אינו שולח דבר', async () => {
    const onChange = vi.fn();
    render(<Host onChange={onChange} />);
    openEdit();
    fireEvent.blur(await screen.findByTestId('full-edit-textarea'));
    fireEvent.click(screen.getByText('ביטול'));
    expect(onChange).not.toHaveBeenCalled();
    openEdit();
    fireEvent.change(await screen.findByTestId('full-edit-textarea'), { target: { value: 'נוסח סופי' } });
    fireEvent.click(screen.getByText('החל וסגור'));
    expect(onChange).toHaveBeenLastCalledWith('נוסח סופי');
  });

  it('כשצד העריכה נעול היא אינה נפתחת', () => {
    localStorage.setItem('sync_mirror_locked_pane', 'left');
    render(<Host onChange={vi.fn()} />);
    openEdit();
    expect(screen.queryByTestId('full-edit-textarea')).toBeNull();
  });
});

describe('מילה בצד נעול', () => {
  /*
    הצד הנעול מציג את הטקסט מרגע הנעילה. תיקון נעשה לפי מספר המילה בטקסט הנוכחי, ולכן אחרי
    עריכה בצד השני תיקון מהצד הנעול פגע במילה אחרת.
  */
  const words = (container: HTMLElement, index: number) =>
    Array.from(container.querySelectorAll<HTMLElement>(`[data-word-index="${index}"]`));
  for (const alignment of ['free', 'mirrored-padded']) {
    it(`אינה פותחת תפריט תיקון, והצד השני כן (${alignment})`, async () => {
      localStorage.setItem('sync_mirror_locked_pane', 'right');
      localStorage.setItem('sync_mirror_alignment_mode', alignment);
      const view = render(
        <SyncMirrorLayout wordTimings={[]} currentTime={0} text={TEXT} syncEnabled={false}
          onTextChange={vi.fn()} onWordReplace={vi.fn()} onWordClick={vi.fn()} />,
      );
      await waitFor(() => expect(words(view.container, 1)).toHaveLength(2));
      const [locked, open] = words(view.container, 1);
      fireEvent.contextMenu(locked);
      expect(screen.queryByRole('menu')).toBeNull();
      fireEvent.contextMenu(open);
      expect(await screen.findByRole('menu')).toBeTruthy();
    });
  }
});

describe('גרסת בסיס', () => {
  it('הבסיס הישן, שהיה משותף לכל התמלולים, אינו בשימוש', () => {
    expect(SRC).not.toContain('sync_mirror_baseline_v1');
    expect(SRC).toContain('`sync_mirror_baseline_v2:${correctionStorageKey}`');
  });
});
