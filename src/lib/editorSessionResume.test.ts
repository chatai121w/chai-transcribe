/**
 * בדיקות לשמירת הקישור בין העורך לרשומה השמורה בזמן ריענון.
 */
import { describe, expect, it } from 'vitest';
import { resumedTranscriptId } from './editorSessionResume';

const ORIGINAL = 'אמר רבי מאיר שלום עליכם';
const versions = (...texts: string[]) => JSON.stringify(texts.map((text, index) => ({ id: String(index), text, source: index ? 'ai-fix' : 'original' })));

describe('ריענון של עבודה קיימת', () => {
  it('אותו טקסט שממנו התחילה העבודה — הקישור לרשומה נשמר', () => {
    expect(resumedTranscriptId(ORIGINAL, 'rec-1', versions(ORIGINAL))).toBe('rec-1');
  });

  it('גם אחרי שנוספו גרסאות מתוקנות, המקור עדיין מזהה את העבודה', () => {
    expect(resumedTranscriptId(ORIGINAL, 'rec-1', versions(ORIGINAL, 'אמר רבי מאיר שלום עליכם ורחמים'))).toBe('rec-1');
  });

  it('הבדל של רווחים בקצוות אינו נחשב טקסט אחר', () => {
    expect(resumedTranscriptId(`  ${ORIGINAL}\n`, 'rec-1', versions(ORIGINAL))).toBe('rec-1');
  });
});

describe('ייבוא חדש', () => {
  it('טקסט אחר — אין קישור, כדי שלא יישמר לתוך רשומה של הקלטה אחרת', () => {
    expect(resumedTranscriptId('שיעור אחר לגמרי', 'rec-1', versions(ORIGINAL))).toBeNull();
  });

  it('בלי רשומה שמורה אין מה לשחזר', () => {
    expect(resumedTranscriptId(ORIGINAL, null, versions(ORIGINAL))).toBeNull();
    expect(resumedTranscriptId(ORIGINAL, '', versions(ORIGINAL))).toBeNull();
  });

  it('בלי גרסאות שמורות אין הוכחה שזו אותה עבודה', () => {
    expect(resumedTranscriptId(ORIGINAL, 'rec-1', null)).toBeNull();
    expect(resumedTranscriptId(ORIGINAL, 'rec-1', '[]')).toBeNull();
  });

  it('טקסט ריק אינו מתאים לשום דבר', () => {
    expect(resumedTranscriptId('', 'rec-1', versions(''))).toBeNull();
    expect(resumedTranscriptId('   ', 'rec-1', versions('   '))).toBeNull();
  });
});

describe('אחסון פגום', () => {
  it('רשימת גרסאות שבורה או במבנה לא צפוי אינה מפילה את העורך', () => {
    expect(resumedTranscriptId(ORIGINAL, 'rec-1', '{ לא תקין')).toBeNull();
    expect(resumedTranscriptId(ORIGINAL, 'rec-1', '{"text":"x"}')).toBeNull();
    expect(resumedTranscriptId(ORIGINAL, 'rec-1', '[null, 5, {"text": 7}]')).toBeNull();
  });
});
