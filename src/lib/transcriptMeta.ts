/**
 * פרטים נוספים על תמלול, שנשמרים בתוך רשימת התגיות הקיימת (בלי לשנות את מבנה הטבלה בענן):
 *  - "מסכת ודף:ערכין כ" — המסכת והדף של השיעור. "מסכת ודף:" ריק = המשתמש מחק בכוונה.
 *  - "טביעת הקלטה:<16 תווים>" — חתימה של קובץ השמע, כדי לזהות הקלטה שכבר תומללה.
 * התגיות האלה מוסתרות מרשימת התגיות הרגילה (isInternalTag).
 */
import { fingerprintFile } from '@/lib/recordingFingerprint';
import { parseDaf } from '@/lib/dafHint';

export const DAF_TAG_PREFIX = 'מסכת ודף:';
export const FINGERPRINT_TAG_PREFIX = 'טביעת הקלטה:';

export function isInternalTag(tag: string): boolean {
  return tag.startsWith(DAF_TAG_PREFIX) || tag.startsWith(FINGERPRINT_TAG_PREFIX);
}

/** התגיות שהמשתמש רואה ועורך */
export function visibleTags(tags: readonly string[] | null | undefined): string[] {
  return (tags || []).filter((tag) => !isInternalTag(tag));
}

/** undefined = לא נשמר ערך; '' = נמחק בכוונה; אחרת — הערך שנשמר */
export function storedDaf(tags: readonly string[] | null | undefined): string | undefined {
  const tag = (tags || []).find((t) => t.startsWith(DAF_TAG_PREFIX));
  return tag === undefined ? undefined : tag.slice(DAF_TAG_PREFIX.length).trim();
}

/** מחליף את ערך המסכת והדף ושומר על כל שאר התגיות ועל הסדר שלהן */
export function withDafTag(tags: readonly string[] | null | undefined, value: string): string[] {
  const clean = value.trim().replace(/\s+/g, ' ');
  const rest = (tags || []).filter((t) => !t.startsWith(DAF_TAG_PREFIX));
  return [...rest, `${DAF_TAG_PREFIX}${clean}`];
}

export interface TranscriptDaf {
  label: string;
  /** שם המסכת בלבד, לסינון */
  tractate: string;
  /** saved = נשמר בתמלול; auto = זוהה עכשיו מהכותרת */
  source: 'saved' | 'auto';
}

/** המסכת והדף של תמלול: הערך שנשמר, ואם אין — מה שמזוהה מהכותרת */
export function transcriptDaf(t: { tags?: readonly string[] | null; title?: string | null }): TranscriptDaf | null {
  const saved = storedDaf(t.tags);
  if (saved !== undefined) {
    if (!saved) return null;
    const parsed = parseDaf(saved);
    return { label: parsed?.label ?? saved, tractate: parsed?.hebrew ?? saved.split(' ')[0], source: 'saved' };
  }
  const parsed = parseDaf(t.title);
  return parsed ? { label: parsed.label, tractate: parsed.hebrew, source: 'auto' } : null;
}

export function fingerprintTag(fingerprint: string): string {
  return `${FINGERPRINT_TAG_PREFIX}${fingerprint}`;
}

export function storedFingerprint(tags: readonly string[] | null | undefined): string | null {
  const tag = (tags || []).find((t) => t.startsWith(FINGERPRINT_TAG_PREFIX));
  return tag ? tag.slice(FINGERPRINT_TAG_PREFIX.length).trim() || null : null;
}

/** התגיות הפנימיות לתמלול חדש: חתימת ההקלטה, ומסכת ודף משם הקובץ או מהכותרת */
export async function transcriptMetaTagsForNewRecording(audioFile?: File | null, title?: string | null): Promise<string[]> {
  const tags: string[] = [];
  if (audioFile) {
    try {
      tags.push(fingerprintTag(await fingerprintFile(audioFile)));
    } catch { /* בלי חתימה — רק לא תהיה התראה על כפילות */ }
  }
  const daf = parseDaf(audioFile?.name) ?? parseDaf(title);
  if (daf) tags.push(`${DAF_TAG_PREFIX}${daf.label}`);
  return tags;
}
