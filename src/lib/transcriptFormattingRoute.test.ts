/**
 * בדיקות לבחירת המנוע של פעולות התיקון והפסקאות, ולבדיקת התשובה שחזרה.
 *
 * מה שנבדק בעיקר: הבחירה והבדיקה זהות למה שהכפתורים בעורך ו-run עשו לפני האיחוד,
 * וההודעות שהעורך מציג לא השתנו.
 */
import { describe, expect, it } from 'vitest';
import {
  BEST_TORAH_FIX_MODEL,
  TranscriptFormattingError,
  checkFormattingResult,
  claudeUnavailable,
  chooseFormattingRoute,
  editorFormattingErrorMessage,
} from './transcriptFormattingRoute';

const MODELS = [{ name: 'nomic-embed-text' }, { name: 'gemma3:4b' }, { name: 'qwen3.5:9b' }];
const base = { action: 'fix_and_split', isConnected: true, models: MODELS };

function codeOf(fn: () => unknown): string | undefined {
  try { fn(); } catch (error) { return error instanceof TranscriptFormattingError ? error.code : 'שגיאה אחרת'; }
  return undefined;
}

describe('לאן נשלחת הפעולה', () => {
  it('אוטומטי עם מנוע מקומי מחובר: המנוע המקומי המועדף', () => {
    expect(chooseFormattingRoute({ ...base, selectedModel: 'auto' })).toEqual({ kind: 'local', model: 'gemma3:4b' });
  });

  it('אוטומטי בלי מנוע מקומי מחובר: ענן, בלי לציין מנוע', () => {
    expect(chooseFormattingRoute({ ...base, selectedModel: 'auto', isConnected: false })).toEqual({ kind: 'cloud', model: undefined });
  });

  it('מחובר אבל אין אף מנוע מותקן: ענן', () => {
    expect(chooseFormattingRoute({ ...base, selectedModel: 'auto', models: [] })).toEqual({ kind: 'cloud', model: undefined });
  });

  it('בחירה בענן: שם המנוע נשלח בלי הקידומת', () => {
    expect(chooseFormattingRoute({ ...base, selectedModel: 'cloud:gemini-2.5-pro' })).toEqual({ kind: 'cloud', model: 'gemini-2.5-pro' });
    expect(chooseFormattingRoute({ ...base, selectedModel: 'cloud:claude-fable-5-2' })).toEqual({ kind: 'cloud', model: 'claude-fable-5-2' });
    expect(chooseFormattingRoute({ ...base, selectedModel: 'cloud:auto' })).toEqual({ kind: 'cloud', model: undefined });
  });

  it('מנוע מקומי שנבחר ומותקן', () => {
    expect(chooseFormattingRoute({ ...base, selectedModel: 'ollama:qwen3.5:9b' })).toEqual({ kind: 'local', model: 'qwen3.5:9b' });
  });

  it('מנוע מקומי שנבחר ואינו מותקן נפסל לפני השליחה', () => {
    expect(() => chooseFormattingRoute({ ...base, selectedModel: 'ollama:llama9' })).toThrow('המנוע שנבחר אינו מותקן: llama9');
    expect(codeOf(() => chooseFormattingRoute({ ...base, selectedModel: 'ollama:llama9' }))).toBe('model_not_installed');
  });

  it('אוטומטי כשאין מנוע מקומי מתאים: סוג תקלה נפרד', () => {
    const only = { ...base, selectedModel: 'auto', models: [{ name: 'translategemma:4b' }] };
    expect(codeOf(() => chooseFormattingRoute(only))).toBe('no_local_model');
    expect(() => chooseFormattingRoute(only)).toThrow('המנוע שנבחר אינו מותקן: auto');
  });

  it('תמלול שני בתיקון שיעור תורה עובר תמיד בענן', () => {
    expect(chooseFormattingRoute({ ...base, action: 'fix_torah_lesson', selectedModel: 'cloud:auto', secondText: '  עד  ' }))
      .toEqual({ kind: 'cloud', model: undefined, secondText: 'עד' });
  });

  it('תיקון שיעור תורה באוטומטי: המודל הטוב ביותר שנמדד, גם כשיש מנוע מקומי', () => {
    expect(chooseFormattingRoute({ ...base, action: 'fix_torah_lesson', selectedModel: 'auto' }))
      .toEqual({ kind: 'cloud', model: BEST_TORAH_FIX_MODEL });
    expect(chooseFormattingRoute({ ...base, action: 'fix_torah_lesson', selectedModel: 'auto', secondText: 'עד', thirdText: 'שלישי' }))
      .toEqual({ kind: 'cloud', model: BEST_TORAH_FIX_MODEL, secondText: 'עד', thirdText: 'שלישי' });
  });

  it('בחירה מפורשת של משתמש גוברת על "הטוב ביותר"', () => {
    expect(chooseFormattingRoute({ ...base, action: 'fix_torah_lesson', selectedModel: 'cloud:claude-opus-5-5' }))
      .toEqual({ kind: 'cloud', model: 'claude-opus-5-5' });
  });

  it('כשקלוד לא זמין: אוטומטי חוזר לדרך הקודמת (מנוע מקומי)', () => {
    expect(chooseFormattingRoute({ ...base, action: 'fix_torah_lesson', selectedModel: 'auto', plainAuto: true }))
      .toEqual({ kind: 'local', model: 'gemma3:4b' });
  });

  it('מזהה שגיאה של "קלוד לא זמין", ולא שגיאה של תשובה פגומה', () => {
    expect(claudeUnavailable(new Error('מודלי קלוד פועלים דרך שרת התמלול המקומי, והוא אינו זמין.'))).toBe(true);
    expect(claudeUnavailable(new Error('אין מפתח גישה לקלוד במחשב. הרץ: ...'))).toBe(true);
    expect(claudeUnavailable(new Error('מודלי קלוד זמינים רק כשהאתר פתוח מהמחשב הזה עצמו'))).toBe(true);
    expect(claudeUnavailable(new Error('התוצאה נפסלה כי אורך הטקסט השתנה בהרבה'))).toBe(false);
  });

  it('תמלול שני בפעולה אחרת מתעלמים ממנו', () => {
    expect(chooseFormattingRoute({ ...base, selectedModel: 'auto', secondText: 'עד' })).toEqual({ kind: 'local', model: 'gemma3:4b' });
  });
});

describe('בדיקת התשובה', () => {
  const source = 'אמר רבי אלעזר הלכה כרבי מאיר';

  it('פיסוק שלא שינה מילים עובר', () => {
    expect(() => checkFormattingResult('fix_and_split', source, 'אמר רבי אלעזר: הלכה כרבי מאיר.')).not.toThrow();
  });

  it('פיסוק ששינה מילה נפסל, עם ההודעה שהייתה ב-run', () => {
    expect(() => checkFormattingResult('split_paragraphs', source, 'אמר רבי אליעזר הלכה כרבי מאיר'))
      .toThrow('התוצאה נפסלה כי המנוע שינה או השמיט מילים');
    expect(codeOf(() => checkFormattingResult('split_paragraphs', source, 'אמר רבי'))).toBe('words_changed');
  });

  it('תשובה ריקה לפיסוק נפסלת כסוג נפרד, אבל באותו ניסוח', () => {
    expect(codeOf(() => checkFormattingResult('fix_and_split', source, ''))).toBe('empty_result');
    expect(() => checkFormattingResult('fix_and_split', source, '')).toThrow('התוצאה נפסלה כי המנוע שינה או השמיט מילים');
  });

  it('תיקון שגיאות רשאי לשנות מילים, אבל לא להחזיר ריק או טקסט באורך אחר', () => {
    expect(() => checkFormattingResult('fix_errors', source, 'אמר רבי אליעזר הלכה כרבי מאיר')).not.toThrow();
    expect(codeOf(() => checkFormattingResult('fix_errors', source, ''))).toBe('empty_result');
    expect(codeOf(() => checkFormattingResult('fix_errors', source, 'משהו אחר'))).toBe('length_changed');
  });

  it('תיקון שיעור תורה שקיצר את הטקסט בהרבה נפסל', () => {
    expect(codeOf(() => checkFormattingResult('fix_torah_lesson', source, 'אמר רבי'))).toBe('length_changed');
    expect(() => checkFormattingResult('fix_torah_lesson', source, 'אמר רבי אליעזר הלכה כרבי מאיר')).not.toThrow();
  });
});

describe('ההודעות שהעורך מציג', () => {
  it('הניסוח של העורך נשמר כמו לפני האיחוד', () => {
    expect(editorFormattingErrorMessage(new TranscriptFormattingError('words_changed', 'x'))).toBe('התוצאה נפסלה: המנוע שינה או השמיט מילים');
    expect(editorFormattingErrorMessage(new TranscriptFormattingError('empty_result', 'x'))).toBe('לא התקבלה תשובה מ-AI');
    expect(editorFormattingErrorMessage(new TranscriptFormattingError('no_local_model', 'x'))).toBe('לא נמצא מודל מקומי מתאים לעריכת תמלול');
  });

  it('מנוע שאינו מותקן ושגיאות אחרות מוצגות כמו שהן', () => {
    expect(editorFormattingErrorMessage(new TranscriptFormattingError('model_not_installed', 'המנוע שנבחר אינו מותקן: x'))).toBe('המנוע שנבחר אינו מותקן: x');
    expect(editorFormattingErrorMessage(new Error('השרת לא ענה'))).toBe('השרת לא ענה');
    expect(editorFormattingErrorMessage('משהו')).toBe('שגיאה');
  });
});

describe('פרקים וכותרות', () => {
  const source = 'אמר רבי אלעזר הלכה כרבי מאיר. ועוד אמר רבי יוחנן דבר אחר.';
  it('מותר להוסיף כותרות ומעברי שורה, בלי לשנות מילים', () => {
    expect(() => checkFormattingResult('chapters_headings', source,
      '### דברי רבי אלעזר\nאמר רבי אלעזר הלכה כרבי מאיר.\n\n### דברי רבי יוחנן\nועוד אמר רבי יוחנן דבר אחר.')).not.toThrow();
  });
  it('שינוי מילה בטקסט נפסל, וגם תשובה בלי כותרות', () => {
    expect(codeOf(() => checkFormattingResult('chapters_headings', source,
      '### כותרת\nאמר רבי אליעזר הלכה כרבי מאיר. ועוד אמר רבי יוחנן דבר אחר.'))).toBe('words_changed');
    expect(codeOf(() => checkFormattingResult('chapters_headings', source, source))).toBe('words_changed');
  });
  it('באוטומטי — נשלח לקלוד', () => {
    expect(chooseFormattingRoute({ ...base, action: 'chapters_headings', selectedModel: 'auto' }))
      .toEqual({ kind: 'cloud', model: 'claude-opus-5-5' });
  });
});
