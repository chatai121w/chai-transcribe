/**
 * בדיקות לסינון מילים חשודות לפי רשימת המילים המאושרות.
 */
import { describe, expect, it } from 'vitest';
import { withoutApprovedWords } from './spellSuspects';

const suspects = [
  { word: 'קרמר', suggestions: ['כרבי'] },
  { word: 'דאזלי', suggestions: [] },
  { word: 'הכעור', suggestions: ['הכיעור'] },
];

describe('מילה שאושרה כנכונה אינה מסומנת עוד', () => {
  it('מילים מאושרות יורדות מהרשימה, והשאר נשארות עם ההצעות שלהן ובאותו סדר', () => {
    const approved = new Set(['דאזלי']);
    expect(withoutApprovedWords(suspects, (word) => approved.has(word))).toEqual([suspects[0], suspects[2]]);
  });

  it('בלי מילים מאושרות הרשימה אינה משתנה', () => {
    expect(withoutApprovedWords(suspects, () => false)).toEqual(suspects);
  });

  it('כשכל המילים מאושרות לא נשאר מה לסמן', () => {
    expect(withoutApprovedWords(suspects, () => true)).toEqual([]);
  });

  it('הרשימה המקורית אינה משתנה', () => {
    const copy = [...suspects];
    withoutApprovedWords(suspects, () => true);
    expect(suspects).toEqual(copy);
  });
});
