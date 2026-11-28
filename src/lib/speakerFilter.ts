/**
 * סינון התמלול לפי דוברים — בחירה מרובה, לפי דובר ולפי סיווג.
 *
 * קודם אפשר היה לבחור דובר אחד בלבד. בשיעור עם מרצה, אורח וכמה שואלים רוצים
 * לראות למשל "רק המרצה והאורח", או "כל התלמידים" בלחיצה אחת.
 *
 * הכלל: סינון ריק = רואים את כולם. כשנבחר משהו, דובר מוצג אם הוא נבחר בעצמו
 * **או** שהסיווג שלו נבחר. כך "דובר 1 + כל התלמידים" עובד כמו שמצפים.
 */

export interface SpeakerFilter {
  /** תוויות הדוברים שנבחרו. */
  speakers: string[];
  /** הסיווגים שנבחרו (מרצה, תלמיד וכדומה). */
  roles: string[];
}

export const EMPTY_FILTER: SpeakerFilter = { speakers: [], roles: [] };

export function isFilterActive(filter: SpeakerFilter): boolean {
  return filter.speakers.length > 0 || filter.roles.length > 0;
}

function toggle(list: string[], value: string): string[] {
  return list.includes(value) ? list.filter((item) => item !== value) : [...list, value];
}

export function toggleSpeaker(filter: SpeakerFilter, speaker: string): SpeakerFilter {
  return { ...filter, speakers: toggle(filter.speakers, speaker) };
}

export function toggleRole(filter: SpeakerFilter, role: string): SpeakerFilter {
  if (!role) return filter;
  return { ...filter, roles: toggle(filter.roles, role) };
}

/** האם הדובר מוצג תחת הסינון הנוכחי. */
export function speakerPasses(
  filter: SpeakerFilter,
  speaker: string,
  roles: Record<string, string | undefined> = {},
): boolean {
  if (!isFilterActive(filter)) return true;
  if (filter.speakers.includes(speaker)) return true;
  const role = roles[speaker];
  return Boolean(role) && filter.roles.includes(role as string);
}

export function visibleSpeakers(
  filter: SpeakerFilter,
  allSpeakers: string[],
  roles: Record<string, string | undefined> = {},
): string[] {
  return allSpeakers.filter((speaker) => speakerPasses(filter, speaker, roles));
}

/** הסיווגים שבאמת ניתנו לדובר כלשהו, לפי סדר ההופעה. */
export function rolesInUse(allSpeakers: string[], roles: Record<string, string | undefined> = {}): string[] {
  const seen: string[] = [];
  for (const speaker of allSpeakers) {
    const role = roles[speaker];
    if (role && !seen.includes(role)) seen.push(role);
  }
  return seen;
}

/**
 * מנקה מהסינון דוברים וסיווגים שכבר אינם קיימים — למשל אחרי זיהוי מחדש,
 * או אחרי שהוסר סיווג. בלי זה סינון "רפאים" היה מסתיר את כל התמלול.
 */
export function pruneFilter(
  filter: SpeakerFilter,
  allSpeakers: string[],
  roles: Record<string, string | undefined> = {},
): SpeakerFilter {
  const used = rolesInUse(allSpeakers, roles);
  const speakers = filter.speakers.filter((speaker) => allSpeakers.includes(speaker));
  const keptRoles = filter.roles.filter((role) => used.includes(role));
  if (speakers.length === filter.speakers.length && keptRoles.length === filter.roles.length) return filter;
  return { speakers, roles: keptRoles };
}

/** "מוצגים 2 מתוך 5 דוברים", או null כשרואים את כולם. */
export function filterSummary(
  filter: SpeakerFilter,
  allSpeakers: string[],
  roles: Record<string, string | undefined> = {},
): string | null {
  if (!isFilterActive(filter)) return null;
  const shown = visibleSpeakers(filter, allSpeakers, roles).length;
  if (shown === 0) return "אף דובר אינו מתאים לסינון";
  return `מוצגים ${shown} מתוך ${allSpeakers.length} דוברים`;
}

// ── העדפות תצוגה שנשמרות בדפדפן ──

export const COLOR_BY_SPEAKER_KEY = "diarization_color_by_speaker";
export const TRANSCRIPT_VIEW_KEY = "diarization_transcript_view";
export type TranscriptView = "read" | "edit";

type ReadStorage = Pick<Storage, "getItem">;
type WriteStorage = Pick<Storage, "setItem">;

export function readColorBySpeaker(storage?: ReadStorage): boolean {
  try {
    const value = (storage ?? localStorage).getItem(COLOR_BY_SPEAKER_KEY);
    return value === null ? true : value === "1";   // ברירת המחדל: צבעים דולקים
  } catch {
    return true;
  }
}

export function writeColorBySpeaker(on: boolean, storage?: WriteStorage): void {
  try {
    (storage ?? localStorage).setItem(COLOR_BY_SPEAKER_KEY, on ? "1" : "0");
  } catch {
    /* בלי אחסון ההעדפה פשוט לא נשמרת */
  }
}

export function readTranscriptView(storage?: ReadStorage): TranscriptView {
  try {
    return (storage ?? localStorage).getItem(TRANSCRIPT_VIEW_KEY) === "edit" ? "edit" : "read";
  } catch {
    return "read";
  }
}

export function writeTranscriptView(view: TranscriptView, storage?: WriteStorage): void {
  try {
    (storage ?? localStorage).setItem(TRANSCRIPT_VIEW_KEY, view);
  } catch {
    /* בלי אחסון ההעדפה פשוט לא נשמרת */
  }
}
