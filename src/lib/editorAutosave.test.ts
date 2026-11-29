import { describe, expect, it } from 'vitest';
import { editorHasUnsavedChanges } from './editorAutosave';

describe('מתי העורך שומר לענן', () => {
  it('תמלול שנפתח ולא נגעו בו — אין מה לשמור', () => {
    expect(editorHasUnsavedChanges('טקסט מקורי', 0, { text: 'טקסט מקורי', edited_text: null })).toBe(false);
  });

  it('תמלול שכבר נערך בעבר, ונפתח שוב בלי שינוי — אין מה לשמור', () => {
    const stored = { text: 'טקסט מקורי', edited_text: 'טקסט ערוך' };
    expect(editorHasUnsavedChanges('טקסט ערוך', 0, stored)).toBe(false);
  });

  it('שינוי בטקסט — שומרים', () => {
    expect(editorHasUnsavedChanges('טקסט מקורי ועוד מילה', 0, { text: 'טקסט מקורי' })).toBe(true);
  });

  it('חזרה לטקסט המקורי אחרי עריכה — שומרים, כי השמור הוא הגרסה הערוכה', () => {
    const stored = { text: 'טקסט מקורי', edited_text: 'טקסט ערוך' };
    expect(editorHasUnsavedChanges('טקסט מקורי', 0, stored)).toBe(true);
  });

  it('התמלול עוד לא נטען לרשימה — שומרים, כדי לא לאבד עריכה', () => {
    expect(editorHasUnsavedChanges('משהו', 0, null)).toBe(true);
    expect(editorHasUnsavedChanges('משהו', 0, undefined)).toBe(true);
  });

  it('אותו טקסט עם אותם תזמונים — אין מה לשמור', () => {
    const stored = { text: 'שלום עולם', word_timings: [{}, {}] };
    expect(editorHasUnsavedChanges('שלום עולם', 2, stored)).toBe(false);
  });

  it('אותו טקסט, אבל נוספו תזמונים שלא היו שמורים — שומרים', () => {
    expect(editorHasUnsavedChanges('שלום עולם', 2, { text: 'שלום עולם', word_timings: null })).toBe(true);
    expect(editorHasUnsavedChanges('שלום עולם', 3, { text: 'שלום עולם', word_timings: [{}, {}] })).toBe(true);
  });

  it('בעורך אין תזמונים, ואצל התמלול יש — לא דורסים אותם בגלל זה', () => {
    expect(editorHasUnsavedChanges('שלום עולם', 0, { text: 'שלום עולם', word_timings: [{}, {}] })).toBe(false);
  });
});
