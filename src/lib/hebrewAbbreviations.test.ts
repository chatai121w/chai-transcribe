import { describe, expect, it } from 'vitest';
import { ABBREVIATIONS, applyAbbreviations, findAbbreviations } from './hebrewAbbreviations';

const TEXT = 'כל שכן שאפשר, ואחר כך אמר רבי. אף על פי שאמרו, על פי הדין. תא שמע מן הגמרא, וכל שכן זה.';

describe('ראשי תיבות', () => {
  it('מוצא צירופים, סופר הופעות ומראה דוגמה מההקשר', () => {
    const found = findAbbreviations(TEXT);
    const byPhrase = Object.fromEntries(found.map((item) => [item.rule.phrase, item]));
    expect(byPhrase['כל שכן'].count).toBe(2);
    expect(byPhrase['אחר כך'].count).toBe(1);
    expect(byPhrase['תא שמע'].samples[0]).toContain('[תא שמע]');
  });

  it('צירוף קצר אינו נספר בתוך צירוף ארוך יותר', () => {
    const found = findAbbreviations(TEXT);
    const byPhrase = Object.fromEntries(found.map((item) => [item.rule.phrase, item.count]));
    expect(byPhrase['אף על פי']).toBe(1);
    expect(byPhrase['על פי']).toBe(1);
  });

  it('מחליף רק את מה שנבחר, ושומר אותיות שימוש לפני הקיצור', () => {
    const result = applyAbbreviations(TEXT, ['כל שכן', 'אחר כך']);
    expect(result.text).toContain('כ״ש שאפשר');
    expect(result.text).toContain('ואח״כ אמר');
    expect(result.text).toContain('וכ״ש זה');
    expect(result.text).toContain('תא שמע מן');
    expect(result.count).toBe(3);
  });

  it('בחירה בצירוף קצר לא פוגעת בצירוף ארוך שלא נבחר', () => {
    const result = applyAbbreviations(TEXT, ['על פי']);
    expect(result.text).toContain('אף על פי שאמרו');
    expect(result.text).toContain('ע״פ הדין');
  });

  it('לא נתפס בתוך מילה ארוכה יותר', () => {
    expect(findAbbreviations('בית דינם ובית דין')).toEqual([
      expect.objectContaining({ count: 1, rule: expect.objectContaining({ phrase: 'בית דין' }) }),
    ]);
  });

  it('בלי בחירה הטקסט לא משתנה', () => {
    expect(applyAbbreviations(TEXT, [])).toEqual({ text: TEXT, count: 0 });
  });

  it('כל צירוף ארוך מופיע ברשימה לפני הצירופים הקצרים שבתוכו', () => {
    ABBREVIATIONS.forEach((rule, index) => {
      ABBREVIATIONS.slice(0, index).forEach((earlier) => {
        expect(` ${earlier.phrase} `.includes(` ${rule.phrase} `) || !` ${rule.phrase} `.includes(` ${earlier.phrase} `)).toBe(true);
      });
    });
  });
});
