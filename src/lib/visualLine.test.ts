import { describe, expect, it } from 'vitest';
import { wordsOnSameVisualLine } from './visualLine';

/** בונה מילים בגבהים נתונים; סביבת הבדיקה אינה מחשבת מיקום, ולכן הוא נקבע כאן. */
function build(tops: number[]) {
  const row = document.createElement('div');
  return tops.map((top, index) => {
    const el = document.createElement('span');
    el.dataset.wordIndex = String(index);
    Object.defineProperty(el, 'offsetTop', { value: top });
    Object.defineProperty(el, 'offsetHeight', { value: 20 });
    row.append(el, ' ');
    return el;
  });
}
const indexes = (els: HTMLElement[]) => els.map((el) => Number(el.dataset.wordIndex));

describe('המילים שבאותה שורה על המסך', () => {
  it('מחזיר רק את השורה של המילה, משני הצדדים', () => {
    const words = build([0, 0, 24, 24, 24, 48]);
    expect(indexes(wordsOnSameVisualLine(words[3]))).toEqual([2, 3, 4]);
    expect(indexes(wordsOnSameVisualLine(words[5]))).toEqual([5]);
  });
  it('סטייה של פיקסל או שניים אינה שוברת את השורה', () => {
    expect(indexes(wordsOnSameVisualLine(build([0, 2, 1, 24])[0]))).toEqual([0, 1, 2]);
  });
});
