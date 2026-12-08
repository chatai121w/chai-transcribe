import { describe, expect, it } from 'vitest';
import { buildDictionaryIndex, dictionaryMatchTitle, findDictionaryMatches } from './dictionaryHighlight';
import type { VocabularyEntry } from '@/utils/customVocabulary';

const entry = (term: string, category: VocabularyEntry['category'], variants: string[] = [], approvalStatus: VocabularyEntry['approvalStatus'] = 'verified'): VocabularyEntry => ({
  term, variants, category, usageCount: 0, createdAt: 0, updatedAt: 0, contextTags: [],
  source: 'user', approvalStatus, confidence: 1,
});

describe('סימון מילים מהמילון האישי', () => {
  const index = buildDictionaryIndex([
    entry('רבי יוחנן', 'amora', ['רבי יוחנאן']),
    entry('אביי', 'amora', ['אבייה']),
    entry('ערכין', 'tractate'),
    entry('נדחה', 'other', [], 'rejected'),
  ]);

  it('מסמן מונח של כמה מילים רק כשכולן ברצף', () => {
    const words = ['אמר', 'רבי', 'יוחנן,', 'ורבי', 'שמעון'];
    const found = findDictionaryMatches(words, index);
    expect([...found.keys()]).toEqual([1, 2]);
    expect(found.get(1)).toEqual({ term: 'רבי יוחנן', category: 'amora', kind: 'term' });
    expect(findDictionaryMatches(['רבי', 'שמעון'], index).size).toBe(0);
  });

  it('מזהה גם עם אות שימוש לפני המילה ועם פיסוק וניקוד', () => {
    const found = findDictionaryMatches(['ואַבַּיֵי', 'אמר', '"ערכין".'], index);
    expect(found.get(0)?.term).toBe('אביי');
    expect(found.get(2)?.term).toBe('ערכין');
  });

  it('כתיב שגוי שרשום במילון מסומן אחרת, ובמעבר עכבר מופיע הכתיב הנכון', () => {
    const found = findDictionaryMatches(['אבייה', 'אמר'], index);
    expect(found.get(0)?.kind).toBe('variant');
    expect(dictionaryMatchTitle(found.get(0)!)).toBe('במילון האישי הכתיב הנכון הוא: אביי · אמורא');
    expect(dictionaryMatchTitle({ term: 'ערכין', category: 'tractate', kind: 'term' })).toBe('מהמילון האישי: ערכין · מסכת');
  });

  it('מונח שנדחה לא מסומן, והטקסט עצמו לא משתנה', () => {
    const words = ['נדחה', 'אביי'];
    const copy = [...words];
    expect(findDictionaryMatches(words, index).has(0)).toBe(false);
    expect(words).toEqual(copy);
  });
});
