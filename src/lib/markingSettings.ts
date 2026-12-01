/**
 * הגדרות סימון השגיאות של העורך — מקור אחד לכל המסך.
 *
 * התקלה שזה פותר (נמצאה ב-01.12.2026): היו שתי קבוצות הגדרות נפרדות עם אותם חמישה מתגים.
 * הראשונה (בתוך useTextMarking) נשמרה בדפדפן וקבעה את הקו הגלי בעמודת המראה, אבל שום מתג
 * במסך לא שינה אותה. השנייה (בחלונית "הגדרות סימון" שב-TextMarkingOverlay) הייתה מצב זמני
 * בזיכרון: היא קבעה רק את הסימון בעורך עצמו ונעלמה בכל ריענון. כיבוי מתג בחלונית לא הוריד
 * את הקו הגלי מעמודת המראה.
 *
 * כאן יש מחסן אחד: שני המקומות קוראים ממנו וכותבים אליו, כל שינוי מגיע מיד לכל מי שמאזין,
 * והוא נשמר בדפדפן תחת אותו מפתח שהיה קיים, כדי שבחירות שכבר נשמרו לא יאבדו.
 */

export interface MarkingSettings {
  showUnknown: boolean;
  showGrammar: boolean;
  showContext: boolean;
  showDuplicates: boolean;
  localSpellCheck: boolean;
}

/** המפתח הישן נשמר בכוונה: מי שכבר שמר הגדרות ימשיך לקבל אותן. */
export const MARKING_SETTINGS_KEY = "marking_settings_v1";

export const DEFAULT_MARKING_SETTINGS: Readonly<MarkingSettings> = Object.freeze({
  showUnknown: true,
  showGrammar: true,
  showContext: false,
  showDuplicates: true,
  localSpellCheck: true,
});

const SETTING_NAMES = Object.keys(DEFAULT_MARKING_SETTINGS) as (keyof MarkingSettings)[];

/**
 * קורא הגדרות שנשמרו. כל שדה חסר, פגום או שאינו כן/לא מקבל את ברירת המחדל — כדי שערך
 * שבור בדפדפן לא יכבה סימון בלי שהמשתמש בחר בזה.
 */
export function parseMarkingSettings(raw: string | null | undefined): MarkingSettings {
  const result: MarkingSettings = { ...DEFAULT_MARKING_SETTINGS };
  if (!raw) return result;
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return result;
  }
  if (!parsed || typeof parsed !== "object") return result;
  for (const name of SETTING_NAMES) {
    const value = (parsed as Record<string, unknown>)[name];
    if (typeof value === "boolean") result[name] = value;
  }
  return result;
}

function sameSettings(a: MarkingSettings, b: MarkingSettings): boolean {
  return SETTING_NAMES.every((name) => a[name] === b[name]);
}

export interface SettingsStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

export type MarkingSettingsUpdate = MarkingSettings | ((prev: MarkingSettings) => MarkingSettings);

export interface MarkingSettingsStore {
  get(): MarkingSettings;
  set(update: MarkingSettingsUpdate): void;
  subscribe(listener: () => void): () => void;
}

/**
 * יוצר מחסן הגדרות. האחסון מתקבל כפונקציה כדי שהבדיקות יוכלו לתת אחסון מדומה, ושאם
 * הדפדפן חוסם אחסון — ההגדרות עדיין יעבדו בזיכרון עד הריענון.
 */
export function createMarkingSettingsStore(getStorage: () => SettingsStorage | null): MarkingSettingsStore {
  // נקרא רק בפעם הראשונה שמישהו צריך את ההגדרות, ולא בזמן טעינת הקובץ
  let current: MarkingSettings | null = null;
  const listeners = new Set<() => void>();

  const read = (): MarkingSettings => {
    if (current) return current;
    let raw: string | null = null;
    try { raw = getStorage()?.getItem(MARKING_SETTINGS_KEY) ?? null; } catch { /* אחסון חסום */ }
    current = parseMarkingSettings(raw);
    return current;
  };

  return {
    get: read,
    set(update) {
      const prev = read();
      const next = typeof update === "function" ? update(prev) : update;
      // אותו אובייקט בדיוק כשאין שינוי — כדי לא לגרום לרכיבים להתרנדר לחינם
      if (sameSettings(prev, next)) return;
      current = { ...next };
      try { getStorage()?.setItem(MARKING_SETTINGS_KEY, JSON.stringify(current)); } catch { /* מקום מלא או אחסון חסום */ }
      listeners.forEach((listener) => listener());
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
  };
}

/** המחסן המשותף של כל המסך, שמור באחסון של הדפדפן. */
export const markingSettingsStore = createMarkingSettingsStore(() => {
  try { return typeof localStorage === "undefined" ? null : localStorage; } catch { return null; }
});
