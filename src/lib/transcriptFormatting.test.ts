import { describe, expect, it } from 'vitest';
import {
  keepsTranscriptLength,
  chooseTranscriptFormattingModel,
  preservesTranscriptWords,
  splitExportParagraphs,
} from './transcriptFormatting';

describe('transcript formatting safety', () => {
  it('allows punctuation and paragraph breaks without changing words', () => {
    expect(preservesTranscriptWords(
      'שלום לכולם היום נלמד דבר חדש',
      'שלום לכולם.\n\nהיום נלמד דבר חדש!',
    )).toBe(true);
  });

  it('rejects an omitted or replaced word', () => {
    expect(preservesTranscriptWords('שלום לכולם היום נלמד', 'שלום לכולם. נלמד.')).toBe(false);
    expect(preservesTranscriptWords('שלום לכולם היום נלמד', 'שלום לכולם. מחר נלמד.')).toBe(false);
  });

  it('chooses the safe practical installed model instead of list order', () => {
    expect(chooseTranscriptFormattingModel([
      { name: 'translategemma:4b' },
      { name: 'qwen3.5:9b' },
      { name: 'gemma3:4b' },
    ])).toBe('gemma3:4b');
  });

  it('converts blank-line groups into real export paragraphs', () => {
    expect(splitExportParagraphs('פסקה ראשונה.\r\n\r\nפסקה שנייה,\nממשיכה כאן.')).toEqual([
      'פסקה ראשונה.',
      'פסקה שנייה, ממשיכה כאן.',
    ]);
  });

  it('creates visible paragraphs for a long punctuated single block', () => {
    const sentence = 'זהו משפט ארוך שמכיל מספיק מילים כדי לבדוק חלוקה תקינה וברורה במסמך וורד.';
    const paragraphs = splitExportParagraphs(Array.from({ length: 12 }, () => sentence).join(' '));
    expect(paragraphs.length).toBeGreaterThan(1);
    expect(paragraphs.join(' ').replace(/\s+/g, ' ')).toBe(Array.from({ length: 12 }, () => sentence).join(' '));
  });
});

describe('שומר האורך בתיקון שיבושי שיעור תורה', () => {
  const words = (count: number) => Array.from({ length: count }, (_, index) => `מילה${index}`).join(' ');

  it('מאשר תיקון שמחליף מילים בלי לשנות את האורך', () => {
    expect(keepsTranscriptLength('אמר אברייסה דרבי', 'אמר הברייתא דרבי')).toBe(true);
  });

  it('מאשר איחוד ופיצול מילים בשיעור קטן', () => {
    // שלוש מילים משובשות הופכות לשתיים נכונות — תיקון אמיתי, לא השמטה
    expect(keepsTranscriptLength(words(100), words(93))).toBe(true);
    expect(keepsTranscriptLength(words(100), words(108))).toBe(true);
  });

  it('פוסל תשובה שנקטעה באמצע', () => {
    expect(keepsTranscriptLength(words(100), words(60))).toBe(false);
  });

  it('פוסל ניסוח מחדש שמנפח את הטקסט', () => {
    expect(keepsTranscriptLength(words(100), words(140))).toBe(false);
  });

  it('פוסל תשובה ריקה', () => {
    expect(keepsTranscriptLength(words(100), '')).toBe(false);
  });

  it('אינו נופל על טקסט מקור ריק', () => {
    expect(keepsTranscriptLength('', '')).toBe(true);
    expect(keepsTranscriptLength('', 'משהו')).toBe(false);
  });

  it('הסובלנות ניתנת לשינוי', () => {
    expect(keepsTranscriptLength(words(100), words(80), 0.25)).toBe(true);
    expect(keepsTranscriptLength(words(100), words(80), 0.05)).toBe(false);
  });
});
