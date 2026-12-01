/**
 * בדיקות לכתובת של קובץ שהשרת המקומי מגיש.
 */
import { describe, expect, it } from 'vitest';
import { localFileUrl } from './localFileUrl';

describe('כתובת של קובץ מהשרת המקומי', () => {
  it('כתובת בלי קידומת מקבלת אותה', () => {
    expect(localFileUrl('/whisper', '/yt/file/abc/audio.m4a')).toBe('/whisper/yt/file/abc/audio.m4a');
  });

  it('כתובת שכבר כוללת את הקידומת אינה מקבלת אותה שוב', () => {
    // זו בדיוק התקלה: "/whisper/whisper/yt/file/..." החזיר "לא נמצא" על כל קובץ
    expect(localFileUrl('/whisper', '/whisper/yt/file/abc/transcript.txt')).toBe('/whisper/yt/file/abc/transcript.txt');
  });

  it('שם שרק מתחיל באותן אותיות אינו נחשב לקידומת', () => {
    expect(localFileUrl('/whisper', '/whisperer/file')).toBe('/whisper/whisperer/file');
  });

  it('כתובת מלאה נשארת כמו שהיא', () => {
    expect(localFileUrl('/whisper', 'https://example.com/a.mp3')).toBe('https://example.com/a.mp3');
  });

  it('שרת בכתובת מלאה, עם קו נטוי בסוף או בלעדיו', () => {
    expect(localFileUrl('http://127.0.0.1:3000/', '/yt/file/a')).toBe('http://127.0.0.1:3000/yt/file/a');
    expect(localFileUrl('http://127.0.0.1:3000', 'yt/file/a')).toBe('http://127.0.0.1:3000/yt/file/a');
  });

  it('בלי שרת מוחזר הנתיב עצמו', () => {
    expect(localFileUrl(null, 'yt/file/a')).toBe('/yt/file/a');
  });
});
