import { describe, expect, it } from 'vitest';
import { dafHintForUpload, hebrewNumeral, parseDaf } from './dafHint';
import { DAF_TAG_PREFIX, storedDaf, transcriptDaf, visibleTags, withDafTag, fingerprintTag, storedFingerprint } from './transcriptMeta';

describe('זיהוי מסכת ודף — זהה לכללי השרת', () => {
  // התוצאות הצפויות הופקו מהפונקציה parse_daf שבשרת (server/daf_hint.py) על אותם שמות בדיוק
  const sameAsServer: Array<[string, [string, number] | null]> = [
    ['ערכין כ', ['Arakhin', 20]],
    ["מסכת ערכין דף כ'", ['Arakhin', 20]],
    ['שיעור_מנחות_דף_קו.mp3', ['Menachot', 106]],
    ["חולין כ'", ['Chullin', 20]],
    ['ב"ק טו', ['Bava Kamma', 15]],
    ['בבא קמא דף טו', ['Bava Kamma', 15]],
    ['שבת שלום', null],
    ['לשבת קדש', null],
    ['ערכין20.mp3', ['Arakhin', 20]],
    ['ראש השנה דף ט"ז', ['Rosh Hashanah', 16]],
    ['סוכה-מב-עמוד-ב', ['Sukkah', 42]],
    ['הדף היומי - נדה ע"ג', ['Niddah', 73]],
    ['שיעור כללי', null],
  ];
  it.each(sameAsServer)('%s', (text, expected) => {
    const parsed = parseDaf(text);
    expect(parsed ? [parsed.tractate, parsed.daf] : null).toEqual(expected);
  });

  it('שמות לועזיים (תוספת של האתר)', () => {
    expect(parseDaf('arachin20')?.label).toBe('ערכין כ');
    expect(parseDaf('Arachin_20.mp3')?.label).toBe('ערכין כ');
    expect(parseDaf('shiur-bava-metzia-daf-45.m4a')?.label).toBe('בבא מציעא מה');
    expect(parseDaf('menachos106')?.label).toBe('מנחות קו');
    expect(parseDaf('lecture2024.mp3')).toBeNull();
    expect(parseDaf('yoma500')).toBeNull();
  });

  it('מספר באותיות כמו בשרת, כולל טו וטז', () => {
    expect(hebrewNumeral(20)).toBe('כ');
    expect(hebrewNumeral(15)).toBe('טו');
    expect(hebrewNumeral(16)).toBe('טז');
    expect(hebrewNumeral(106)).toBe('קו');
  });

  it('מה נשלח לשרת: דף מזוהה בעברית, ואם לא זוהה — שם הקובץ כמו קודם', () => {
    expect(dafHintForUpload('arachin20.mp3')).toBe('ערכין כ');
    expect(dafHintForUpload('ערכין כ.mp3')).toBe('ערכין כ');
    expect(dafHintForUpload('recording.mp3')).toBe('recording.mp3');
    expect(dafHintForUpload('recording.mp3', 'חולין קי')).toBe('חולין קי');
  });
});

describe('שמירת מסכת ודף בתוך התגיות', () => {
  it('ערך שנשמר גובר על הכותרת, וריק פירושו "אין"', () => {
    expect(transcriptDaf({ title: 'ערכין כ', tags: [] })).toEqual({ label: 'ערכין כ', tractate: 'ערכין', source: 'auto' });
    const tags = withDafTag(['חשוב'], 'חולין קי');
    expect(tags).toEqual(['חשוב', `${DAF_TAG_PREFIX}חולין קי`]);
    expect(transcriptDaf({ title: 'ערכין כ', tags })).toEqual({ label: 'חולין קי', tractate: 'חולין', source: 'saved' });
    expect(transcriptDaf({ title: 'ערכין כ', tags: withDafTag(tags, '') })).toBeNull();
    expect(storedDaf(['x'])).toBeUndefined();
  });

  it('התגיות הפנימיות מוסתרות מרשימת התגיות הרגילה', () => {
    const tags = ['חשוב', fingerprintTag('abcdef0123456789'), `${DAF_TAG_PREFIX}ערכין כ`];
    expect(visibleTags(tags)).toEqual(['חשוב']);
    expect(storedFingerprint(tags)).toBe('abcdef0123456789');
  });
});
