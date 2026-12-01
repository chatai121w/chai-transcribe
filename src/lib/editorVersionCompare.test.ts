/**
 * בדיקות להשוואה בין הטקסט הנערך לגרסה אחרת, בתוך העורך.
 */
import { describe, expect, it } from 'vitest';
import {
  blockTopMargins,
  buildVersionCompare,
  groupUnitsByBlocks,
  takeVersionWording,
  visibleDifferences,
  type CompareUnit,
} from './editorVersionCompare';

function unitsOf(edited: string, version: string, options = {}): CompareUnit[] {
  const result = buildVersionCompare(edited, version, options);
  expect(result.tooLarge).toBe(false);
  return result.units;
}

const left = (units: CompareUnit[]) => units.map((unit) => unit.leftText).join('');
const right = (units: CompareUnit[]) => units.map((unit) => unit.rightText).join('');

/** טקסט ארוך ומגוון: כל מילה שונה משכנותיה, כדי שיהיו בו רצפים ייחודיים */
function longText(words: number, change: (word: string, index: number) => string | null = (word) => word): string {
  const out: string[] = [];
  for (let index = 0; index < words; index++) {
    const word = change(`מילה${index}`, index);
    if (word !== null) out.push(word);
  }
  return out.join(' ');
}

describe('היישור משחזר את שני הטקסטים', () => {
  it('חיבור הצדדים נותן בדיוק את הטקסט הנערך ואת הגרסה, כולל מעברי שורה', () => {
    const edited = 'אמר רבי מאיר.\n\nדלא קרמר אמר כך,\nוכן הלאה';
    const version = 'אמר רבי מאיר.\n\nדלא כרבי מאיר אמר כך, וכן הלאה ועוד';
    const units = unitsOf(edited, version);
    expect(left(units)).toBe(edited);
    expect(right(units)).toBe(version);
  });

  it('טקסטים זהים: אין אף הבדל', () => {
    const text = 'שלום עליכם רבי ומורי';
    expect(visibleDifferences(unitsOf(text, text), true)).toEqual([]);
  });

  it('טקסט ריק מול גרסה: כל הגרסה היא הבדל אחד', () => {
    const units = unitsOf('', 'שלום עליכם');
    expect(visibleDifferences(units, false)).toHaveLength(1);
    expect(units[0].rightText).toBe('שלום עליכם');
  });
});

describe('סיווג ההבדלים', () => {
  it('מילה שונה היא הבדל של מילים', () => {
    const [difference] = visibleDifferences(unitsOf('דלא קרמר אמר', 'דלא כרבי אמר'), false);
    expect(difference.type).toBe('words');
    expect(difference.leftText.trim()).toBe('קרמר');
    expect(difference.rightText.trim()).toBe('כרבי');
  });

  it('הבדל של פיסוק בלבד מוסתר, ומוצג רק כשמבקשים', () => {
    const units = unitsOf('אמר רבי מאיר שלום', 'אמר רבי מאיר, שלום.');
    expect(visibleDifferences(units, false)).toEqual([]);
    expect(visibleDifferences(units, true).map((unit) => unit.type)).toEqual(['punctuation', 'punctuation']);
  });

  it('הבדל של ניקוד או גרשיים בלבד נחשב פיסוק ולא מילה שונה', () => {
    const units = unitsOf('רבי מאיר אמר', 'רַבִּי מאיר אמר');
    expect(visibleDifferences(units, false)).toEqual([]);
    expect(visibleDifferences(units, true)).toHaveLength(1);
  });

  it('הבדל של רווח או מעבר שורה בלבד אינו מוצג לעולם', () => {
    const units = unitsOf('שורה ראשונה\nשורה שנייה', 'שורה ראשונה שורה שנייה');
    expect(visibleDifferences(units, true)).toEqual([]);
    expect(units.some((unit) => unit.type === 'spacing')).toBe(true);
  });

  it('סימן פיסוק שעומד לבדו אינו מילה: הוספה או הסרה שלו היא הבדל של פיסוק', () => {
    const units = unitsOf('אמר רבי - מאיר', 'אמר רבי מאיר');
    expect(visibleDifferences(units, false)).toEqual([]);
    expect(visibleDifferences(units, true)).toHaveLength(1);
    expect(visibleDifferences(unitsOf('אמר רבי מאיר', 'אמר רבי . מאיר'), false)).toEqual([]);
  });

  it('מילה שנוספה יחד עם פיסוק היא עדיין הבדל של מילים', () => {
    expect(visibleDifferences(unitsOf('אמר רבי מאיר', 'אמר רבי - יהודה מאיר'), false)).toHaveLength(1);
  });

  it('מילים שנוספו או נמחקו הן הבדל של מילים', () => {
    expect(visibleDifferences(unitsOf('אמר רבי מאיר', 'אמר רבי יהודה ורבי מאיר'), false)).toHaveLength(1);
    expect(visibleDifferences(unitsOf('אמר רבי יהודה ורבי מאיר', 'אמר רבי מאיר'), false)).toHaveLength(1);
  });
});

describe('לקיחת נוסח מהגרסה', () => {
  it('רק היחידה שנבחרה משתנה', () => {
    const edited = 'דלא קרמר אמר רב הון כך';
    const version = 'דלא כרבי אמר רב הונא כך';
    const units = unitsOf(edited, version);
    const [first, second] = visibleDifferences(units, false);
    expect(takeVersionWording(edited, units, first.id)).toBe('דלא כרבי אמר רב הון כך');
    expect(takeVersionWording(edited, units, second.id)).toBe('דלא קרמר אמר רב הונא כך');
  });

  it('מעבר השורה שאחרי המילה נשאר, גם כשבגרסה יש שם רווח', () => {
    const edited = 'פסקה ראשונה קרמר\n\nפסקה שנייה';
    const version = 'פסקה ראשונה כרבי פסקה שנייה';
    const units = unitsOf(edited, version);
    const [difference] = visibleDifferences(units, false);
    expect(takeVersionWording(edited, units, difference.id)).toBe('פסקה ראשונה כרבי\n\nפסקה שנייה');
  });

  it('מילים שקיימות רק בגרסה נכנסות עם רווחים, ולא נדבקות לשכנות', () => {
    const edited = 'אמר רבי מאיר';
    const version = 'אמר רבי יהודה ורבי מאיר';
    const units = unitsOf(edited, version);
    const [difference] = visibleDifferences(units, false);
    expect(takeVersionWording(edited, units, difference.id)).toBe(version);
  });

  it('מילים שקיימות רק בגרסה, בסוף הטקסט', () => {
    const edited = 'אמר רבי מאיר';
    const version = 'אמר רבי מאיר שלום עליכם';
    const units = unitsOf(edited, version);
    const [difference] = visibleDifferences(units, false);
    expect(takeVersionWording(edited, units, difference.id)).toBe(version);
  });

  it('מילים שאינן בגרסה נמחקות בלי להשאיר שני רווחים', () => {
    const edited = 'אמר רבי מיותר מאיר';
    const version = 'אמר רבי מאיר';
    const units = unitsOf(edited, version);
    const [difference] = visibleDifferences(units, false);
    expect(takeVersionWording(edited, units, difference.id)).toBe(version);
  });

  it('מחיקה של מילים שאחריהן מעבר שורה אינה ממזגת שתי פסקאות', () => {
    const edited = 'סוף פסקה מיותר\nפסקה חדשה';
    const version = 'סוף פסקה פסקה חדשה';
    const units = unitsOf(edited, version);
    const [difference] = visibleDifferences(units, false);
    expect(takeVersionWording(edited, units, difference.id)).toBe('סוף פסקה \nפסקה חדשה');
  });

  it('מעבר פסקה שבאמצע המילים שנמחקות נשאר, ושתי הפסקאות אינן מתמזגות', () => {
    const edited = 'א ב\n\nג ד';
    const version = 'א ד';
    const units = unitsOf(edited, version);
    const [difference] = visibleDifferences(units, false);
    const result = takeVersionWording(edited, units, difference.id)!;
    expect(result).toBe('א \n\nד');
    expect(result.split(/\n\n/)).toHaveLength(2);
  });

  it('מעבר פסקה שבאמצע מילים שמוחלפות נשאר במקומו', () => {
    const edited = 'פתיחה קרמר\n\nאמר סיום';
    const version = 'פתיחה כרבי מאיר סיום';
    const units = unitsOf(edited, version);
    const [difference] = visibleDifferences(units, false);
    expect(takeVersionWording(edited, units, difference.id)).toBe('פתיחה כרבי\n\nמאיר סיום');
  });

  it('כשבגרסה יש פחות מילים, מעבר הפסקה של המשתמש עובר לסוף ואינו נעלם', () => {
    const edited = 'פתיחה אחת\n\nשתיים שלוש סיום';
    const version = 'פתיחה אחרת סיום';
    const units = unitsOf(edited, version);
    const [difference] = visibleDifferences(units, false);
    expect(takeVersionWording(edited, units, difference.id)).toBe('פתיחה אחרת\n\nסיום');
  });

  it('מעבר פסקה שקיים רק בגרסה אינו נכנס לטקסט של המשתמש', () => {
    const edited = 'א ג';
    const version = 'א ב\n\nג';
    const units = unitsOf(edited, version);
    const [difference] = visibleDifferences(units, false);
    expect(takeVersionWording(edited, units, difference.id)).toBe('א ב ג');
  });

  it('מעבר שורה שבין שתי מילים חדשות מהגרסה אינו נכנס', () => {
    const edited = 'א ד';
    const version = 'א ב\nג ד';
    const units = unitsOf(edited, version);
    const [difference] = visibleDifferences(units, false);
    expect(takeVersionWording(edited, units, difference.id)).toBe('א ב ג ד');
  });

  it('מעבר שורה שבין מילים מהגרסה אינו נכנס גם בהחלפה', () => {
    const edited = 'פתיחה קרמר סיום';
    const version = 'פתיחה כרבי\nמאיר סיום';
    const units = unitsOf(edited, version);
    const [difference] = visibleDifferences(units, false);
    expect(takeVersionWording(edited, units, difference.id)).toBe('פתיחה כרבי מאיר סיום');
  });

  it('לקיחת פיסוק כשאחרי המילה יש מעבר פסקה: הפיסוק מתחלף והפסקה נשארת', () => {
    const edited = 'א ב.\n\nג ד';
    const version = 'א ב ג ד';
    const units = unitsOf(edited, version);
    const [difference] = visibleDifferences(units, true);
    expect(takeVersionWording(edited, units, difference.id)).toBe('א ב\n\nג ד');
  });

  it('בשום לקיחה, בשום כיוון, מספר מעברי השורה של המשתמש אינו משתנה', () => {
    const mine = 'פסקה ראשונה קרמר אמר\n\nפסקה שנייה מיותר רב הון\nשורה חדשה כך למדנו\n\nסוף';
    const theirs = 'פסקה ראשונה כרבי מאיר אמר פסקה\nשנייה רב הונא שורה חדשה, כך\n\n\nלמדנו ועוד סוף דבר';
    for (const [edited, version] of [[mine, theirs], [theirs, mine]]) {
      const breaks = (edited.match(/\n/g) || []).length;
      const units = unitsOf(edited, version);
      for (const difference of visibleDifferences(units, true)) {
        const result = takeVersionWording(edited, units, difference.id)!;
        expect((result.match(/\n/g) || []).length, difference.id).toBe(breaks);
      }
    }
  });

  it('רווח או מעבר שורה בתחילת הטקסט הנערך נשמר', () => {
    const edited = '\n  דלא קרמר אמר';
    const version = 'דלא כרבי אמר';
    const units = unitsOf(edited, version);
    const [difference] = visibleDifferences(units, false);
    expect(takeVersionWording(edited, units, difference.id)).toBe('\n  דלא כרבי אמר');
  });

  it('לקיחת פיסוק מהגרסה', () => {
    const edited = 'אמר רבי מאיר שלום';
    const version = 'אמר רבי מאיר, שלום';
    const units = unitsOf(edited, version);
    const [difference] = visibleDifferences(units, true);
    expect(takeVersionWording(edited, units, difference.id)).toBe(version);
  });

  it('יחידה שאינה קיימת או שאין בה הבדל: לא נוגעים בטקסט', () => {
    const edited = 'דלא קרמר אמר';
    const units = unitsOf(edited, 'דלא כרבי אמר');
    expect(takeVersionWording(edited, units, 'unit-999')).toBeNull();
    expect(takeVersionWording(edited, units, units.find((unit) => unit.type === 'equal')!.id)).toBeNull();
  });

  it('אחרי שלוקחים את כל ההבדלים, אחד אחד, הטקסט שווה לגרסה במילים', () => {
    let edited = 'דלא קרמר אמר רב הון כך למדנו במשתה';
    const version = 'דלא כרבי מאיר אמר רב הונא כך למדנו במשנה';
    for (let round = 0; round < 10; round++) {
      const units = unitsOf(edited, version);
      const [next] = visibleDifferences(units, false);
      if (!next) break;
      edited = takeVersionWording(edited, units, next.id)!;
    }
    expect(edited).toBe(version);
  });
});

describe('חלוקה לגושים של העורך', () => {
  it('כל יחידה בגוש של המילה הראשונה שלה, ותוספת בסוף בגוש האחרון', () => {
    const edited = 'א ב ג ד ה ו';
    const version = 'א ב ג שונה ה ו נוסף';
    const units = unitsOf(edited, version);
    const groups = groupUnitsByBlocks(units, [3, 3]);
    expect(groups).toHaveLength(2);
    expect(left(groups[0])).toBe('א ב ג ');
    expect(left(groups[1])).toBe('ד ה ו');
    expect(right(groups[1])).toContain('נוסף');
    expect(groups.flat()).toHaveLength(units.length);
  });

  it('בלי גושים: קבוצה אחת עם הכול', () => {
    const units = unitsOf('א ב', 'א ג');
    expect(groupUnitsByBlocks(units, [])).toEqual([units]);
    expect(groupUnitsByBlocks([], [])).toEqual([]);
  });
});

describe('טקסט ארוך מחולק למקטעים', () => {
  const SMALL = { segmentTarget: 50, directCells: 1_000 };

  it('התוצאה משחזרת את שני הטקסטים, וההבדלים הם בדיוק אלה שנשתלו', () => {
    const edited = longText(1_200);
    const version = longText(1_200, (word, index) => (index % 97 === 13 ? `אחרת${index}` : word));
    const planted = Array.from({ length: 1_200 }, (_, index) => index).filter((index) => index % 97 === 13).length;
    const units = unitsOf(edited, version, SMALL);
    expect(left(units)).toBe(edited);
    expect(right(units)).toBe(version);
    expect(visibleDifferences(units, false)).toHaveLength(planted);
  });

  it('אותם הבדלים כמו ביישור בלי חלוקה', () => {
    const edited = longText(900, (word, index) => (index === 400 ? null : word));
    const version = longText(900, (word, index) => (index % 61 === 7 ? `אחרת${index}` : word));
    const whole = visibleDifferences(unitsOf(edited, version, { directCells: Number.MAX_SAFE_INTEGER }), false);
    const split = visibleDifferences(unitsOf(edited, version, SMALL), false);
    expect(split.map((unit) => [unit.leftStart, unit.leftEnd, unit.rightStart, unit.rightEnd]))
      .toEqual(whole.map((unit) => [unit.leftStart, unit.leftEnd, unit.rightStart, unit.rightEnd]));
  });

  it('לקיחת נוסח עובדת גם ביחידה שבמקטע מאוחר', () => {
    const edited = longText(600);
    const version = longText(600, (word, index) => (index === 555 ? 'שונה' : word));
    const units = unitsOf(edited, version, SMALL);
    const [difference] = visibleDifferences(units, false);
    expect(difference.leftStart).toBe(555);
    expect(takeVersionWording(edited, units, difference.id)).toBe(version);
  });

  it('מספרי המילים רציפים לאורך כל המקטעים', () => {
    const units = unitsOf(longText(500), longText(500, (word, index) => (index % 50 === 0 ? `ש${index}` : word)), SMALL);
    let leftAt = 0;
    let rightAt = 0;
    for (const unit of units) {
      expect(unit.leftStart).toBe(leftAt);
      expect(unit.rightStart).toBe(rightAt);
      leftAt = unit.leftEnd;
      rightAt = unit.rightEnd;
    }
    expect(new Set(units.map((unit) => unit.id)).size).toBe(units.length);
  });

  it('קטע שלם שקיים רק בגרסה (המשתמש מחק כמה דקות מהאמצע) אינו פוסל את כל ההשוואה', () => {
    // 8,500 מילים מול 10,000: הקטע 4,000 עד 5,500 קיים רק בגרסה
    const edited = longText(10_000, (word, index) => (index >= 4_000 && index < 5_500 ? null : word));
    const version = longText(10_000);
    const result = buildVersionCompare(edited, version);
    expect(result.tooLarge).toBe(false);
    expect(left(result.units)).toBe(edited);
    expect(right(result.units)).toBe(version);
    const differences = visibleDifferences(result.units, false);
    expect(differences).toHaveLength(1);
    expect(differences[0].rightEnd - differences[0].rightStart).toBe(1_500);
  });

  it('קטע שלם שקיים רק בטקסט הנערך אינו פוסל את ההשוואה', () => {
    const edited = longText(9_000);
    const version = longText(9_000, (word, index) => (index >= 2_000 && index < 4_000 ? null : word));
    const result = buildVersionCompare(edited, version);
    expect(result.tooLarge).toBe(false);
    expect(visibleDifferences(result.units, false)).toHaveLength(1);
  });

  it('שני טקסטים שונים לגמרי וארוכים מדי: ההשוואה מסומנת כגדולה מדי במקום לתקוע את הדפדפן', () => {
    const edited = longText(300, (_, index) => `א${index}`);
    const version = longText(300, (_, index) => `ב${index}`);
    const result = buildVersionCompare(edited, version, { ...SMALL, maxSegmentCells: 10_000 });
    expect(result).toEqual({ tooLarge: true, units: [] });
  });

  it('שיעור של עשרת אלפים מילים מיושר מהר, בזכות החלוקה', () => {
    const edited = longText(10_000);
    const version = longText(10_000, (word, index) => (index % 15 === 4 ? `אחרת${index}` : word));
    const started = performance.now();
    const result = buildVersionCompare(edited, version);
    const took = performance.now() - started;
    expect(result.tooLarge).toBe(false);
    expect(left(result.units)).toBe(edited);
    expect(took).toBeLessThan(3_000);
  });
});

describe('יישור הגושים לגובה של הצד השני', () => {
  it('גוש שמתחיל גבוה מהמקביל לו מקבל רווח, והרווח נספר גם לגושים שאחריו', () => {
    // הגושים של הגרסה נמוכים ב-20 כל אחד: בלי יישור הפער היה מצטבר ל-60
    expect(blockTopMargins([0, 100, 200, 300], [0, 120, 240, 360])).toEqual([0, 20, 20, 20]);
  });

  it('גוש של הגרסה שגבוה מהמקביל לו דוחף את הבאים, והפער נסגר בגוש הבא שיש בו מקום', () => {
    // הגוש הראשון של הגרסה גבוה ב-50; השני כבר מאוחר ב-50 ואין מה להוסיף; בשלישי הפער נסגר
    expect(blockTopMargins([0, 150, 250, 350], [0, 100, 260, 400])).toEqual([0, 0, 10, 40]);
  });

  it('הגוש הראשון אינו זז לעולם: לפיו העורך מיישר את תחילת הצד השני', () => {
    expect(blockTopMargins([0, 100], [30, 100])[0]).toBe(0);
  });

  it('גוש שאין לו מקביל (הצד השני עוד נטען) נשאר במקומו', () => {
    expect(blockTopMargins([0, 100, 200], [0, 130])).toEqual([0, 30, 0]);
    expect(blockTopMargins([0, 100], [])).toEqual([0, 0]);
    expect(blockTopMargins([], [0, 10])).toEqual([]);
  });

  it('אחרי היישור כל גוש מתחיל בדיוק בגובה המקביל לו, כשיש מקום', () => {
    const natural = [0, 102, 204, 306, 408];
    const peers = [0, 122, 258, 380, 500];
    const margins = blockTopMargins(natural, peers);
    let pushed = 0;
    natural.forEach((top, index) => {
      pushed += margins[index];
      expect(top + pushed).toBe(peers[index]);
    });
  });
});
