import { Play, Square } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { ReadingParagraph } from "@/lib/readingParagraphs";

/**
 * תצוגת קריאה של התמלול לפי דוברים.
 *
 * תצוגת העריכה שמה חמישה כפתורים ליד כל קטע — טוב לתיקונים, קשה לקריאה כשיש
 * מאות קטעים. כאן כל רצף דיבור של אותו דובר הוא פסקה אחת נקייה: מי, מתי, ומה
 * אמר. כשהצבעים דולקים, כל הטקסט של דובר מופיע בצבע הקבוע שלו — מספיק מבט
 * כדי לדעת מי מדבר.
 */

/** צבעי טקסט לפי סדר הדוברים — קריאים גם ברקע בהיר וגם בכהה. */
export const SPEAKER_TEXT_CLASSES = [
  "text-blue-700 dark:text-blue-300",
  "text-green-700 dark:text-green-300",
  "text-purple-700 dark:text-purple-300",
  "text-orange-700 dark:text-orange-300",
  "text-pink-700 dark:text-pink-300",
  "text-cyan-700 dark:text-cyan-300",
  "text-yellow-700 dark:text-yellow-300",
  "text-red-700 dark:text-red-300",
  "text-indigo-700 dark:text-indigo-300",
  "text-teal-700 dark:text-teal-300",
];

interface Props {
  paragraphs: ReadingParagraph[];
  nameOf: (speaker: string) => string;
  roleLabelOf: (speaker: string) => string | null;
  indexOf: (speaker: string) => number;
  dotColorOf: (speaker: string) => string;
  colorBySpeaker: boolean;
  currentTime: number;
  playingKey: number | null;
  canPlay: boolean;
  onPlay: (key: number, start: number, end: number) => void;
  formatTime: (sec: number) => string;
}

/** מזהה ניגון לפסקאות הקריאה — רחוק ממספרי הקטעים של תצוגת העריכה. */
export const READING_KEY_BASE = 1_000_000;

export function SpeakerReadingView({
  paragraphs, nameOf, roleLabelOf, indexOf, dotColorOf, colorBySpeaker,
  currentTime, playingKey, canPlay, onPlay, formatTime,
}: Props) {
  if (paragraphs.length === 0) {
    return (
      <div className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground" data-testid="reading-empty">
        אין מה להציג בסינון הזה.
      </div>
    );
  }

  return (
    <div className="max-h-[560px] space-y-2 overflow-y-auto pe-1" dir="rtl" data-testid="speaker-reading-view">
      {paragraphs.map((paragraph, i) => {
        const key = READING_KEY_BASE + i;
        const isNow = currentTime >= paragraph.start && currentTime <= paragraph.end;
        const role = roleLabelOf(paragraph.speaker);
        const textClass = colorBySpeaker
          ? SPEAKER_TEXT_CLASSES[indexOf(paragraph.speaker) % SPEAKER_TEXT_CLASSES.length]
          : "text-foreground";
        return (
          <div
            key={`${paragraph.start}-${i}`}
            className={`rounded-lg border-s-4 px-3 py-1.5 transition-colors ${isNow ? "bg-primary/10" : "hover:bg-muted/40"}`}
            style={{ borderInlineStartColor: colorBySpeaker ? dotColorOf(paragraph.speaker) : "transparent" }}
            data-testid="reading-paragraph"
            data-speaker={paragraph.speaker}
            data-colored={colorBySpeaker ? "true" : "false"}
          >
            <div className="mb-0.5 flex items-center gap-2">
              {canPlay && (
                <button
                  type="button"
                  onClick={() => onPlay(key, paragraph.start, paragraph.end)}
                  title={playingKey === key ? "עצור" : "נגן מכאן"}
                  aria-label={playingKey === key ? "עצור" : "נגן מכאן"}
                  className={`flex h-6 w-6 items-center justify-center rounded-full transition-all ${
                    playingKey === key
                      ? "bg-primary text-primary-foreground"
                      : "bg-muted text-muted-foreground hover:bg-primary/20 hover:text-foreground"
                  }`}
                >
                  {playingKey === key ? <Square className="h-2.5 w-2.5" /> : <Play className="h-2.5 w-2.5" />}
                </button>
              )}
              <span className={`text-xs font-semibold ${textClass}`}>{nameOf(paragraph.speaker)}</span>
              {role && <Badge variant="outline" className="h-4 py-0 text-[9px]">{role}</Badge>}
              <span className="font-mono text-[11px] tabular-nums text-muted-foreground" dir="ltr">
                {formatTime(paragraph.start)}
              </span>
            </div>
            <p className={`text-sm leading-relaxed ${textClass}`} data-testid="reading-text">{paragraph.text}</p>
          </div>
        );
      })}
    </div>
  );
}

export default SpeakerReadingView;
