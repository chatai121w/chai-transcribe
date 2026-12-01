/**
 * בדיקות להחלפת מילה אחת בטקסט בלי לפגוע במבנה שלו.
 *
 * מה שנבדק בעיקר: תיקון של מילה אחת אינו מוחק את חלוקת הפסקאות.
 */
import { describe, expect, it } from 'vitest';
import { countWords, replaceWordKeepingLayout } from './wordReplaceText';

const LESSON = 'אמר רבי אלעזר הלכה.\n\nמאי טעמא דרבנן?\nתנו רבנן כך וכך.';

describe('תיקון מילה שומר על הפסקאות', () => {
  it('החלפת מילה משנה רק אותה: מעברי השורה והשורה הריקה נשארים', () => {
    expect(replaceWordKeepingLayout(LESSON, 2, ['אליעזר']))
      .toBe('אמר רבי אליעזר הלכה.\n\nמאי טעמא דרבנן?\nתנו רבנן כך וכך.');
  });

  it('זו בדיוק התקלה: בנייה מחדש עם רווחים הייתה מוחקת את הפסקאות', () => {
    const flattened = LESSON.trim().split(/\s+/).join(' ');
    expect(flattened).not.toContain('\n');                                    // כך זה היה
    expect(replaceWordKeepingLayout(LESSON, 0, ['אמר'])).toBe(LESSON);        // כך זה עכשיו
  });

  it('מילה שהופכת לשתיים נכנסת עם רווח ביניהן, והשורה שלה לא נשברת', () => {
    expect(replaceWordKeepingLayout('דלא קרמר דתנן\nשורה שנייה', 1, ['כרבי', 'מאיר']))
      .toBe('דלא כרבי מאיר דתנן\nשורה שנייה');
  });

  it('המילה הראשונה והאחרונה, וגם מילה מיד אחרי מעבר שורה', () => {
    expect(replaceWordKeepingLayout('אחד שתיים\nשלוש', 0, ['א'])).toBe('א שתיים\nשלוש');
    expect(replaceWordKeepingLayout('אחד שתיים\nשלוש', 2, ['ג'])).toBe('אחד שתיים\nג');
  });
});

describe('מחיקת מילה', () => {
  it('מחיקה באמצע שורה משאירה רווח אחד', () => {
    expect(replaceWordKeepingLayout('אחד שתיים שלוש', 1, [])).toBe('אחד שלוש');
  });

  it('מחיקה בסוף פסקה אינה מחברת אותה לפסקה הבאה', () => {
    expect(replaceWordKeepingLayout('אחד שתיים\n\nשלוש ארבע', 1, [])).toBe('אחד\n\nשלוש ארבע');
  });

  it('מחיקה בתחילת פסקה אינה מחברת אותה לפסקה הקודמת', () => {
    expect(replaceWordKeepingLayout('אחד שתיים\n\nשלוש ארבע', 2, [])).toBe('אחד שתיים\n\nארבע');
  });

  it('מחיקת המילה הראשונה, האחרונה והיחידה', () => {
    expect(replaceWordKeepingLayout('אחד שתיים שלוש', 0, [])).toBe('שתיים שלוש');
    expect(replaceWordKeepingLayout('אחד שתיים שלוש', 2, [])).toBe('אחד שתיים');
    expect(replaceWordKeepingLayout('אחד', 0, [])).toBe('');
  });

  it('מילה לבדה בשורה: השורה יורדת, והמבנה שמסביב נשאר', () => {
    expect(replaceWordKeepingLayout('אחד\nשתיים\n\nשלוש', 1, [])).toBe('אחד\n\nשלוש');
  });
});

describe('מקום שאינו קיים', () => {
  it('מחזיר "אין" במקום לשנות את הטקסט במקום הלא נכון', () => {
    expect(replaceWordKeepingLayout('אחד שתיים', 2, ['x'])).toBeNull();
    expect(replaceWordKeepingLayout('אחד שתיים', -1, ['x'])).toBeNull();
    expect(replaceWordKeepingLayout('   ', 0, ['x'])).toBeNull();
    expect(replaceWordKeepingLayout('אחד', 0.5, ['x'])).toBeNull();
  });
});

describe('ספירת מילים', () => {
  it('זהה לספירה של העורך: רווחים ומעברי שורה אינם מילים', () => {
    expect(countWords(LESSON)).toBe(11);
    expect(countWords('  \n ')).toBe(0);
  });
});
