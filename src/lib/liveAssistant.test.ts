/**
 * העוזר החי: הכלי שקלוד לוחץ בו בדף. מה שחשוב: כשבעל האתר לחץ "עצור" — שום דבר לא נלחץ,
 * גם אם העצירה הגיעה באמצע הסימון; ונמצא הכפתור הנכון, לא כפתור בתוך חלון העוזר עצמו.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('@/lib/serverConfig', () => ({
  getServerUrl: () => 'http://localhost:3000',
  fetchLocalServer: vi.fn(async () => ({ ok: true, json: async () => ({}) })),
}));

import { findTarget, liveAssistant, setPaused, setShowClicks } from './liveAssistant';

beforeEach(() => {
  document.body.innerHTML = `
    <div data-live-assistant="panel"><button>דיוק מרבי</button></div>
    <button id="max">דיוק מרבי</button>
    <button aria-label="בדיקת קושי">בדוק קושי</button>
    <button>דיוק מרבי בחצי מחיר</button>
    <textarea aria-label="הודעה"></textarea>`;
  // בסביבת הבדיקה אין פריסה: כל רכיב "נראה"
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue({ width: 80, height: 24, top: 100, left: 100, bottom: 124, right: 180, x: 100, y: 100, toJSON: () => ({}) } as DOMRect);
  Element.prototype.scrollIntoView = vi.fn();
  setPaused(false);
  setShowClicks(false);
});
afterEach(() => vi.restoreAllMocks());

describe('מציאת הכפתור', () => {
  it('התאמה מדויקת קודמת לחלקית, ולא בתוך חלון העוזר', () => {
    expect(findTarget('דיוק מרבי')?.id).toBe('max');
  });
  it('לפי תווית, לפי טקסט חלקי ולפי בורר', () => {
    expect(findTarget('בדיקת קושי')?.textContent).toBe('בדוק קושי');
    expect(findTarget('בחצי מחיר')?.textContent).toBe('דיוק מרבי בחצי מחיר');
    expect(findTarget('#max')?.id).toBe('max');
    expect(findTarget('אין כזה')).toBeNull();
  });
});

describe('לחיצה והקלדה', () => {
  it('לוחץ על הכפתור הנכון', async () => {
    const clicked = vi.fn();
    document.getElementById('max')!.addEventListener('click', clicked);
    expect((await liveAssistant.click('דיוק מרבי')).ok).toBe(true);
    expect(clicked).toHaveBeenCalledTimes(1);
  });

  it('כשהמצב "עצור" — לא לוחץ, ומחזיר שההדגמה עצורה', async () => {
    const clicked = vi.fn();
    document.getElementById('max')!.addEventListener('click', clicked);
    setPaused(true);
    expect(await liveAssistant.click('דיוק מרבי')).toEqual({ ok: false, paused: true });
    expect(clicked).not.toHaveBeenCalled();
  });

  it('"עצור" באמצע הסימון — הלחיצה לא קורית', async () => {
    setShowClicks(true);
    const clicked = vi.fn();
    document.getElementById('max')!.addEventListener('click', clicked);
    const pending = liveAssistant.click('דיוק מרבי', 'עכשיו לוחץ');
    await new Promise((resolve) => setTimeout(resolve, 500));
    setPaused(true);
    expect(await pending).toEqual({ ok: false, paused: true });
    expect(clicked).not.toHaveBeenCalled();
  });

  it('כפתור שלא קיים — מחזיר הסבר, בלי ללחוץ על משהו אחר', async () => {
    expect(await liveAssistant.click('כפתור שאין')).toEqual({ ok: false, error: 'לא נמצא בדף: כפתור שאין' });
  });

  it('הקלדה מעדכנת את התיבה ומודיעה לאתר', async () => {
    const changed = vi.fn();
    const box = document.querySelector('textarea')!;
    box.addEventListener('input', changed);
    expect((await liveAssistant.type('הודעה', 'שלום')).ok).toBe(true);
    expect(box.value).toBe('שלום');
    expect(changed).toHaveBeenCalled();
  });
});
