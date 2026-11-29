/*
  מתי העורך שומר לענן.

  השמירה האוטומטית רצה שלוש שניות אחרי כל שינוי בטקסט — וגם אחרי הטעינה עצמה,
  כי גם טעינה "משנה" את הטקסט מריק למלא. כך כל פתיחה של תמלול נשמרה כגרסה ערוכה
  ושינתה את זמן העדכון שלו, אף שלא נגעו בו. כאן ההחלטה: שומרים רק כשמה שבעורך
  שונה ממה שכבר שמור.
*/

export interface StoredTranscriptText {
  text?: string | null;
  edited_text?: string | null;
  word_timings?: unknown[] | null;
}

/** האם יש בעורך משהו שעוד לא שמור אצל התמלול. */
export function editorHasUnsavedChanges(
  editorText: string,
  timingsCount: number,
  stored: StoredTranscriptText | null | undefined,
): boolean {
  // התמלול עוד לא נטען לרשימה, ואין למה להשוות: עדיף לשמור מאשר לאבד עריכה
  if (!stored) return true;

  const storedText = stored.edited_text || stored.text || '';
  if (editorText !== storedText) return true;

  // אותו טקסט, אבל התזמונים של המילים השתנו (למשל אחרי יישור מחדש)
  const storedTimings = stored.word_timings?.length ?? 0;
  return timingsCount > 0 && timingsCount !== storedTimings;
}
