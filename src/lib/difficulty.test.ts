import { describe, expect, it } from 'vitest';
import { HARD_THRESHOLD, isHardLesson, normalizeWords, startDisagreement } from './difficulty';

const words = (n: number, prefix = 'מילה') => Array.from({ length: n }, (_, i) => `${prefix}${i}`).join(' ');

describe('זיהוי שיעור קשה', () => {
  it('ניקוד, פיסוק ואותיות סופיות אינם מחלוקת', () => {
    expect(normalizeWords('שָׁלוֹם, עולם!')).toEqual(normalizeWords('שלומ עולמ'));
  });

  it('אותו טקסט — אין מחלוקת; שיעור קל', () => {
    const text = words(120);
    expect(startDisagreement(text, text)).toBe(0);
    expect(isHardLesson(0)).toBe(false);
  });

  it('כשרבע מהמילים שונות — שיעור קשה', () => {
    const main = words(100);
    const check = main.split(' ').map((w, i) => (i % 4 === 0 ? `אחר${i}` : w)).join(' ');
    const value = startDisagreement(main, check)!;
    expect(value).toBeGreaterThanOrEqual(20);
    expect(isHardLesson(value)).toBe(true);
    expect(HARD_THRESHOLD).toBe(8);
  });

  it('תמלול בדיקה קצר מדי — אין החלטה', () => {
    expect(startDisagreement(words(300), words(10))).toBeNull();
  });

  it('משווים רק את החלק שהבדיקה כיסתה', () => {
    // הטקסט הראשי ארוך בהרבה מהבדיקה: המילים שאחרי סוף הבדיקה לא נספרות כמחלוקת
    expect(startDisagreement(words(1000), words(100))).toBe(0);
  });
});
