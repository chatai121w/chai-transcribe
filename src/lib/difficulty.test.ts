import { describe, expect, it } from 'vitest';
import { HARD_THRESHOLD, difficultyKey, isHardLesson, normalizeWords, startDisagreement, startUnchanged } from './difficulty';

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

describe('בדיקת קושי אוטומטית', () => {
  it('רצה רק כשתחילת הטקסט היא עדיין הפלט המקורי של המנוע', () => {
    const original = words(400);
    expect(startUnchanged(original, original)).toBe(true);
    expect(startUnchanged(original + ' תוספת בסוף', original)).toBe(true);       // שינוי אחרי 300 המילים — לא משנה
    expect(startUnchanged(original.replace('מילה3 ', 'אחרת '), original)).toBe(false);
    expect(startUnchanged(original, '')).toBe(false);                            // אין מקור — לא מריצים
    expect(startUnchanged(words(10), words(10))).toBe(false);                    // קצר מדי כדי להחליט
  });

  it('ניקוד ופיסוק אינם שינוי', () => {
    expect(startUnchanged(words(100).replace('מילה5', 'מילה5,'), words(100))).toBe(true);
  });

  it('המפתח תלוי בתחילת הטקסט ובהקלטה', () => {
    const text = words(400);
    expect(difficultyKey(text, 100)).toBe(difficultyKey(text + ' סוף', 100));
    expect(difficultyKey(text, 100)).not.toBe(difficultyKey(text, 101));
    expect(difficultyKey(text, 100)).not.toBe(difficultyKey(words(400, 'אחר'), 100));
  });
});
