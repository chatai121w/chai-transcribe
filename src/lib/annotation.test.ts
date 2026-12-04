/**
 * מצב סימון לקלוד: זיהוי הרכיב שסומן ותיאורו, והסיכום שקלוד מקבל.
 */
import { describe as group, expect, it, vi } from 'vitest';
import { cssPath, describe, elementAt, summarize } from './annotation';

group('זיהוי רכיב שסומן', () => {
  it('עולה מהטקסט שבתוך הכפתור אל הכפתור עצמו, ומדלג על השכבה שלנו', () => {
    document.body.innerHTML = `
      <div data-annotation="layer"></div>
      <button id="max"><span id="inner">דיוק מרבי</span></button>`;
    const layer = document.querySelector('[data-annotation]')!;
    const inner = document.getElementById('inner')!;
    document.elementsFromPoint = vi.fn(() => [layer, inner, document.body]) as never;
    expect(elementAt(10, 10)?.id).toBe('max');
  });

  it('תיאור: סוג, טקסט ובורר קצר', () => {
    document.body.innerHTML = '<main><div><button aria-label="בדיקת קושי">בדוק</button><button>שני</button></div></main>';
    const second = document.querySelectorAll('button')[1];
    const info = describe(document.querySelector('button')!);
    expect(info).toMatchObject({ tag: 'button', label: 'בדיקת קושי' });
    expect(cssPath(second)).toBe('main > div > button:nth-of-type(2)');
    expect(document.querySelector(cssPath(second))).toBe(second);
  });

  it('בורר לפי מזהה או לפי סימון בדיקה, כשיש', () => {
    document.body.innerHTML = '<div id="editor"><p>טקסט</p></div><section data-testid="lesson-tools"><a>קישור</a></section>';
    expect(cssPath(document.querySelector('p')!)).toBe('#editor > p');
    expect(cssPath(document.querySelector('a')!)).toBe('[data-testid="lesson-tools"] > a');
  });
});

group('הסיכום שקלוד מקבל', () => {
  it('ממוספר, עם סוג הרכיב, ההערות, הציור והערה כללית', () => {
    const text = summarize('/text-editor',
      [{ n: 1, tag: 'button', label: 'דיוק מרבי', note: 'להזיז ימינה' }, { n: 2, tag: 'p', label: '', note: '' }],
      [{ points: [[0, 0], [5, 5]], near: 'כלי עריכה לשיעור' }, { points: [[1, 1], [2, 2]], near: 'כלי עריכה לשיעור' }],
      ' תסדר את זה ');
    expect(text).toBe([
      'סימון מהמסך — עמוד /text-editor',
      '1. כפתור "דיוק מרבי" — להזיז ימינה',
      '2. פסקה "(בלי טקסט)"',
      'ציור: 2 קווים — ליד: "כלי עריכה לשיעור"',
      'הערה: תסדר את זה',
    ].join('\n'));
  });
});
