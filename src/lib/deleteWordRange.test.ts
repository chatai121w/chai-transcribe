/**
 * בדיקות למחיקת מילה באזור העריכה החופשי.
 */
import { describe, expect, it } from 'vitest';
import { DELETE_WORD_MARK, deleteWordRange, isDeleteRequest } from './deleteWordRange';

/** בונה אזור עם טקסט, ומחזיר טווח שמסמן את המילה המבוקשת. */
function selectWord(text: string, word: string) {
  const box = document.createElement('div');
  box.textContent = text;
  document.body.appendChild(box);
  const node = box.firstChild as Text;
  const start = text.indexOf(word);
  const range = document.createRange();
  range.setStart(node, start);
  range.setEnd(node, start + word.length);
  return { box, range };
}

describe('מחיקת מילה', () => {
  it('המילה נמחקת, והסימן הפנימי אינו נכתב בטקסט', () => {
    const { box, range } = selectWord('אמר רבי מיותר אליעזר', 'מיותר');
    deleteWordRange(range);
    expect(box.textContent).toBe('אמר רבי אליעזר');
    expect(box.textContent).not.toContain(DELETE_WORD_MARK);
  });

  it('לא נשארים שני רווחים רצופים', () => {
    const { box, range } = selectWord('אחד שתיים שלוש', 'שתיים');
    deleteWordRange(range);
    expect(box.textContent).toBe('אחד שלוש');
  });

  it('מילה אחרונה יורדת עם הרווח שלפניה, ומילה ראשונה עם הרווח שאחריה', () => {
    const last = selectWord('אחד שתיים', 'שתיים');
    deleteWordRange(last.range);
    expect(last.box.textContent).toBe('אחד');

    const first = selectWord('אחד שתיים', 'אחד');
    deleteWordRange(first.range);
    expect(first.box.textContent).toBe('שתיים');
  });

  it('מעבר שורה שליד המילה אינו נמחק', () => {
    const { box, range } = selectWord('שורה ראשונה\nמיותר\nשורה שלישית', 'מיותר');
    deleteWordRange(range);
    expect(box.textContent).toBe('שורה ראשונה\n\nשורה שלישית');
  });

  it('מילה יחידה נמחקת בלי שגיאה', () => {
    const { box, range } = selectWord('לבד', 'לבד');
    deleteWordRange(range);
    expect(box.textContent).toBe('');
  });
});

describe('זיהוי בקשת מחיקה', () => {
  it('רק הסימן הפנימי הוא בקשת מחיקה', () => {
    expect(isDeleteRequest(DELETE_WORD_MARK)).toBe(true);
    expect(isDeleteRequest(`  ${DELETE_WORD_MARK} `)).toBe(true);
    expect(isDeleteRequest('מחק')).toBe(false);
    expect(isDeleteRequest('')).toBe(false);
  });
});
