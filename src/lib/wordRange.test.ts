import { describe, expect, it } from 'vitest';
import { wordRange } from './wordRange';

describe('מיקום מילה בטקסט', () => {
  const text = '  שלום\nעולם  טוב ';
  it('מוצא לפי מספר המילה, גם עם רווחים כפולים ומעברי שורה', () => {
    for (const [index, word] of ['שלום', 'עולם', 'טוב'].entries()) {
      const range = wordRange(text, index)!;
      expect(text.slice(range.start, range.end)).toBe(word);
    }
  });
  it('מילה שאינה קיימת', () => {
    expect(wordRange(text, 3)).toBeNull();
    expect(wordRange(text, -1)).toBeNull();
    expect(wordRange('', 0)).toBeNull();
  });
});
