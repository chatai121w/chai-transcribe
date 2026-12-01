/**
 * בניית קובץ כתוביות מתזמוני המילים האמיתיים. מקור אחד לכל המסכים.
 *
 * התקלה שזה פותר (נמצאה ב-01.12.2026): במסך העורך היו שני ייצואים של כתוביות. האחד
 * השתמש בתזמונים האמיתיים. השני, בסרגל הכלים של העורך הקלאסי, המציא אותם: עשר מילים
 * לכל חמש שניות, בלי קשר להקלטה. שני כפתורים באותו שם נתנו קבצים שונים לגמרי, והשני
 * נראה תקין ואינו מסונכרן לשום דבר.
 *
 * כתוביות בלי תזמונים אמיתיים אינן נבנות כלל: עדיף הודעה ברורה מקובץ שנראה נכון ומטעה.
 */

export interface TimedWord {
  word: string;
  start: number;
  end: number;
}

export interface SubtitleSegment {
  start: number;
  end: number;
  text: string;
}

/** כמה מילים לכל היותר בכתובית אחת. */
export const SEGMENT_MAX_WORDS = 8;
/** כתובית נסגרת גם כשהיא נמשכת יותר מכך, בשניות. */
export const SEGMENT_MAX_SECONDS = 5;

/**
 * מחלק את המילים לכתוביות. אותה חלוקה בדיוק שהייצוא הראשי השתמש בה עד היום, כדי
 * שהקבצים שיוצאים ממנו לא ישתנו.
 */
export function buildSubtitleSegments(words: TimedWord[] | null | undefined): SubtitleSegment[] {
  if (!words || words.length === 0) return [];
  const segments: SubtitleSegment[] = [];
  let current: TimedWord[] = [];
  const close = () => {
    segments.push({
      start: current[0].start,
      end: current[current.length - 1].end,
      text: current.map((item) => item.word).join(" "),
    });
    current = [];
  };
  for (const item of words) {
    current.push(item);
    if (current.length >= SEGMENT_MAX_WORDS || (segments.length > 0 && item.end - current[0].start > SEGMENT_MAX_SECONDS)) {
      close();
    }
  }
  if (current.length > 0) close();
  return segments;
}

/** שעה בתבנית של קובצי כתוביות: שעות:דקות:שניות,אלפיות. */
export function formatSrtTime(seconds: number): string {
  const safe = Math.max(0, seconds);
  const h = Math.floor(safe / 3600);
  const m = Math.floor((safe % 3600) / 60);
  const s = Math.floor(safe % 60);
  const ms = Math.round((safe % 1) * 1000);
  const pad = (value: number, width = 2) => String(value).padStart(width, "0");
  return `${pad(h)}:${pad(m)}:${pad(s)},${pad(ms, 3)}`;
}

/** תוכן קובץ הכתוביות, או מחרוזת ריקה כשאין תזמונים אמיתיים. */
export function buildSrt(words: TimedWord[] | null | undefined): string {
  return buildSubtitleSegments(words)
    .map((segment, index) => `${index + 1}\n${formatSrtTime(segment.start)} --> ${formatSrtTime(segment.end)}\n${segment.text}\n`)
    .join("\n");
}
