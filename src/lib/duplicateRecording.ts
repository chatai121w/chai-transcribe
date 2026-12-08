/**
 * "ההקלטה הזו כבר תומללה": לפני תמלול בודקים אם אותה הקלטה (לפי חתימת התוכן, לא לפי השם)
 * כבר יש לה תמלול. ההתראה לא עוצרת כלום — התמלול ממשיך כרגיל.
 *
 * איפה מחפשים:
 *  1. בחתימה שנשמרת בתגיות של כל תמלול חדש (ראה transcriptMeta).
 *  2. לתמלולים ישנים בלי חתימה: בקובצי השמע שנשמרו במחשב, רק באלה שגודלם זהה בדיוק
 *     (כך לא מחשבים חתימה לכל קובץ).
 */
import { fingerprintFile } from '@/lib/recordingFingerprint';
import { storedFingerprint } from '@/lib/transcriptMeta';

export interface TranscriptLike {
  id: string;
  title?: string | null;
  tags?: string[] | null;
  text?: string | null;
  created_at?: string;
}

export interface LocalAudioRow {
  id: string;
  audio_blob?: Blob | null;
}

export interface DuplicateCheckOptions {
  fingerprint?: (blob: Blob) => Promise<string>;
  /** שורות מהמחשב עם שמע, לחיפוש בתמלולים ישנים בלי חתימה */
  localAudioRows?: () => Promise<LocalAudioRow[]>;
}

export async function findExistingTranscriptForRecording<T extends TranscriptLike>(
  file: Blob,
  transcripts: readonly T[],
  options: DuplicateCheckOptions = {},
): Promise<T | null> {
  const fingerprint = options.fingerprint ?? fingerprintFile;
  const fp = await fingerprint(file);
  const byTag = transcripts.find((t) => storedFingerprint(t.tags) === fp && (t.text ?? '').trim());
  if (byTag) return byTag;

  if (!options.localAudioRows) return null;
  const candidates = (await options.localAudioRows()).filter((row) => row.audio_blob && row.audio_blob.size === file.size);
  for (const row of candidates) {
    const transcript = transcripts.find((t) => t.id === row.id && (t.text ?? '').trim());
    if (!transcript) continue;
    try {
      if (await fingerprint(row.audio_blob as Blob) === fp) return transcript;
    } catch { /* קובץ פגום במחשב — מדלגים */ }
  }
  return null;
}
