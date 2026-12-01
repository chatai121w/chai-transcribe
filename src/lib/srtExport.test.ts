/**
 * בדיקות לבניית כתוביות מהתזמונים האמיתיים.
 */
import { describe, expect, it } from 'vitest';
import { SEGMENT_MAX_WORDS, buildSrt, buildSubtitleSegments, formatSrtTime } from './srtExport';

/** מילים שנאמרות בקצב קבוע, החל מזמן נתון. */
const spoken = (count: number, from = 0, each = 0.4) =>
  Array.from({ length: count }, (_, i) => ({ word: `מילה${i + 1}`, start: from + i * each, end: from + (i + 1) * each }));

describe('כתוביות מהתזמונים האמיתיים', () => {
  it('הזמנים בקובץ הם הזמנים שבהם המילים נאמרו, לא חלוקה קבועה', () => {
    // השיעור מתחיל בדקה 2:05. הייצוא המזויף היה כותב שהכתובית הראשונה מתחילה ב-00:00:00
    const srt = buildSrt(spoken(3, 125.5));
    expect(srt).toContain('00:02:05,500 --> 00:02:06,700');
    expect(srt).not.toContain('00:00:00,000');
  });

  it('בלי תזמונים אין קובץ: לא ממציאים זמנים', () => {
    expect(buildSrt([])).toBe('');
    expect(buildSrt(null)).toBe('');
    expect(buildSubtitleSegments(undefined)).toEqual([]);
  });

  it('כתובית נסגרת אחרי שמונה מילים, ואף מילה אינה אובדת או חוזרת', () => {
    const words = spoken(19);
    const segments = buildSubtitleSegments(words);
    expect(segments[0].text.split(' ')).toHaveLength(SEGMENT_MAX_WORDS);
    expect(segments.map((s) => s.text).join(' ')).toBe(words.map((w) => w.word).join(' '));
  });

  it('כל כתובית מתחילה במילה הראשונה שלה ומסתיימת באחרונה', () => {
    const segments = buildSubtitleSegments(spoken(10, 30));
    expect(segments[0].start).toBeCloseTo(30);
    expect(segments[0].end).toBeCloseTo(30 + SEGMENT_MAX_WORDS * 0.4);
    expect(segments[1].start).toBeCloseTo(segments[0].end);
  });

  it('דיבור איטי: כתובית נסגרת גם לפי משך, לא רק לפי מספר מילים', () => {
    const slow = spoken(12, 0, 2);                       // מילה כל שתי שניות
    const segments = buildSubtitleSegments(slow);
    expect(segments.slice(1).every((s) => s.text.split(' ').length < SEGMENT_MAX_WORDS)).toBe(true);
  });

  it('המספור רציף ומתחיל ב-1', () => {
    const srt = buildSrt(spoken(20));
    expect(srt.startsWith('1\n')).toBe(true);
    expect(srt).toContain('\n\n2\n');
    expect(srt).toContain('\n\n3\n');
  });
});

describe('תבנית השעה', () => {
  it('שעות, דקות, שניות ואלפיות', () => {
    expect(formatSrtTime(0)).toBe('00:00:00,000');
    expect(formatSrtTime(3661.25)).toBe('01:01:01,250');
    expect(formatSrtTime(59.999)).toBe('00:00:59,999');
  });

  it('זמן שלילי אינו שובר את הקובץ', () => {
    expect(formatSrtTime(-3)).toBe('00:00:00,000');
  });
});
