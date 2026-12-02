import { describe, expect, it } from 'vitest';
import { hebrewErrorText } from './hebrewErrorText';

const hasEnglish = (text: string) => /[A-Za-z]/.test(text);

describe('הודעות שגיאה בעברית', () => {
  it.each([
    ['Failed to fetch', 'חיבור'],
    ['TypeError: Failed to fetch', 'חיבור'],
    ['Server not responding', 'השרת'],
    ['HTTP 404', 'לא נמצא'],
    ['HTTP 500: Internal Server Error', 'השרת'],
    ['new row violates row-level security policy for table "x"', 'הרשאה'],
    ['JWT expired', 'התחבר'],
    ['No transcription received', 'תשובה'],
    ['Aborted', 'בוטלה'],
    ['memory access out of bounds', 'זיכרון'],
  ])('%s', (message, expected) => {
    const text = hebrewErrorText(message);
    expect(text).toContain(expected);
    expect(hasEnglish(text)).toBe(false);
  });

  it('שגיאה לא מוכרת באנגלית מקבלת הודעה כללית בעברית', () => {
    expect(hebrewErrorText('Unknown error')).toBe('אירעה תקלה. נסה שוב.');
  });

  it('הודעה בעברית אינה משתנה, גם עם שם או מספר באנגלית', () => {
    for (const text of ['לא ניתן להעביר תיקייה אל תוך עצמה', 'הקובץ lesson.mp3 לא נמצא', 'Ollama לא עלה בזמן']) {
      expect(hebrewErrorText(text)).toBe(text);
    }
  });

  it('הודעה מעורבת: רק החלק האנגלי המוכר מוחלף', () => {
    expect(hebrewErrorText('שלב 1 (פיסוק) נכשל: Failed to fetch')).toBe('שלב 1 (פיסוק) נכשל: אין תשובה. בדוק את החיבור לאינטרנט ואת שרת התמלול.');
  });

  it('שם קובץ, כתובת ומספר נשארים כמו שהם', () => {
    for (const text of ['lesson one.mp3', 'https://example.com/a', '12 / 30', '']) expect(hebrewErrorText(text)).toBe(text);
  });
});
