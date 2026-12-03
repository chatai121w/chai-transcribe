import { describe, expect, it } from 'vitest';
import { findRepeatedWords, removeRepeatedWords } from './repeatedWords';

const TEXT = 'אז אומרת של של הברייתא, יביא חמש מנחות של שישים שישים עשרונים. הוא הוא זה, וזה, וזה.';

describe('חזרות ברצף', () => {
  it('מוצא חזרות, ומסמן מראש רק מילות קישור', () => {
    const found = findRepeatedWords(TEXT);
    expect(found.map((item) => [item.word, item.suggested])).toEqual([['של', true], ['שישים', false], ['הוא', true]]);
    expect(found[1].context).toContain('[שישים שישים]');
  });

  it('מילים עם פסיק ביניהן אינן חזרה טכנית', () => {
    expect(findRepeatedWords('וזה, וזה, וזה')).toEqual([]);
  });

  it('מוחק רק את מה שנבחר, בלי רווחים כפולים', () => {
    const found = findRepeatedWords(TEXT).filter((item) => item.suggested);
    const result = removeRepeatedWords(TEXT, found);
    expect(result.count).toBe(2);
    expect(result.text).toBe('אז אומרת של הברייתא, יביא חמש מנחות של שישים שישים עשרונים. הוא זה, וזה, וזה.');
  });
});

describe('חזרות בארמית', () => {
  it('"ליה ליה" מסומן מראש, "סוף סוף" לא', () => {
    const found = findRepeatedWords('דאושמינא ליה ליה ליה זיל, ואז סוף סוף הבנו');
    expect(found.map((item) => [item.word, item.suggested])).toEqual([['ליה', true], ['ליה', true], ['סוף', false]]);
  });
});
