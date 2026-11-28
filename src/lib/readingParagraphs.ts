/**
 * בונה פסקאות קריאה מתוך קטעי התמלול.
 *
 * אחרי שיוך לפי מילה יש מאות קטעים קצרים. לקריאה רוצים פסקה לכל רצף דיבור
 * של אותו דובר — אבל לא פסקת ענק של חמש דקות. לכן פסקה נסגרת כשהדובר מתחלף,
 * כשיש הפסקה ארוכה, או כשהיא ארוכה מדי ומגיעים לסוף משפט.
 *
 * הסינון נעשה אחרי בניית הפסקאות, ולא לפני: אחרת הסתרת דובר הייתה מדביקה
 * יחד קטעים של דובר אחר שנאמרו בהפרש של דקות.
 */

export interface ReadingSegment {
  speaker_label: string;
  start: number;
  end: number;
  text: string;
}

export interface ReadingParagraph {
  speaker: string;
  start: number;
  end: number;
  text: string;
}

export interface ReadingOptions {
  /** הפסקה ארוכה מזו פותחת פסקה חדשה, גם אצל אותו דובר. */
  maxGapSec?: number;
  /** מעבר לאורך הזה הפסקה נסגרת בסוף המשפט הבא. */
  maxChars?: number;
}

const SENTENCE_END = /[.?!…]["'״׳)]*$/;

export function buildReadingParagraphs(
  segments: ReadingSegment[],
  options: ReadingOptions = {},
): ReadingParagraph[] {
  const maxGap = options.maxGapSec ?? 2.5;
  const maxChars = options.maxChars ?? 420;
  const paragraphs: ReadingParagraph[] = [];

  for (const segment of segments) {
    const text = (segment.text || "").trim();
    if (!text) continue;
    const last = paragraphs[paragraphs.length - 1];
    const sameSpeaker = last && last.speaker === segment.speaker_label;
    const gap = last ? segment.start - last.end : 0;
    const tooLong = last ? last.text.length >= maxChars && SENTENCE_END.test(last.text) : false;

    if (sameSpeaker && gap <= maxGap && !tooLong) {
      last.text = `${last.text} ${text}`;
      last.end = Math.max(last.end, segment.end);
    } else {
      paragraphs.push({ speaker: segment.speaker_label, start: segment.start, end: segment.end, text });
    }
  }
  return paragraphs;
}

/** סינון הפסקאות: לפי דוברים מוצגים, ולפי טקסט חיפוש. */
export function filterParagraphs(
  paragraphs: ReadingParagraph[],
  isSpeakerShown: (speaker: string) => boolean,
  query = "",
): ReadingParagraph[] {
  const needle = query.trim().toLowerCase();
  return paragraphs.filter((paragraph) => {
    if (!isSpeakerShown(paragraph.speaker)) return false;
    return needle ? paragraph.text.toLowerCase().includes(needle) : true;
  });
}
