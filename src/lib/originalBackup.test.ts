/**
 * בדיקות לשמירת התמלול המקורי לפני החלפה.
 */
import { describe, expect, it } from 'vitest';
import { comparableText, originalNeedsBackup } from './originalBackup';

const ENGINE = 'אמר רבי אלעזר דלא קרמר דתנן';
const FIXED = 'אמר רבי אליעזר דלא כרבי מאיר דתנן';

describe('שמירת המקור לפני החלפה', () => {
  it('מקור שעומד להידרס ואינו שמור בשום גרסה חייב להישמר', () => {
    expect(originalNeedsBackup(ENGINE, FIXED, [])).toBe(true);
    expect(originalNeedsBackup(ENGINE, FIXED, [FIXED, 'גרסה אחרת לגמרי'])).toBe(true);
  });

  it('מקור שכבר שמור באחת הגרסאות אינו נשמר שוב', () => {
    // אחרת כל לחיצה על "שמור" הייתה מוסיפה עוד עותק של אותו טקסט
    expect(originalNeedsBackup(ENGINE, FIXED, [ENGINE])).toBe(false);
    expect(originalNeedsBackup(ENGINE, FIXED, [`  ${ENGINE.replace(/ /g, '\n')}  `])).toBe(false);
  });

  it('כשהטקסט החדש זהה למקור אין מה לאבד', () => {
    expect(originalNeedsBackup(ENGINE, ENGINE, [])).toBe(false);
    expect(originalNeedsBackup(ENGINE, `${ENGINE}\n`, [])).toBe(false);
  });

  it('בלי מקור אין מה לשמור', () => {
    expect(originalNeedsBackup('', FIXED, [])).toBe(false);
    expect(originalNeedsBackup(null, FIXED, [])).toBe(false);
    expect(originalNeedsBackup('   \n ', FIXED, [])).toBe(false);
  });

  it('גרסאות ריקות או חסרות ברשימה אינן מפריעות', () => {
    expect(originalNeedsBackup(ENGINE, FIXED, [null, undefined, ''])).toBe(true);
  });
});

describe('טקסט להשוואה', () => {
  it('רווחים ומעברי שורה אינם הופכים שני טקסטים לשונים, אבל מילה אחת כן', () => {
    expect(comparableText('א  ב\n\nג ')).toBe(comparableText('א ב ג'));
    expect(comparableText('א ב ג')).not.toBe(comparableText('א ב ד'));
  });
});
