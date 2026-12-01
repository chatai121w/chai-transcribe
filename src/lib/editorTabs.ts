/**
 * רשימת הלשוניות של מסך העורך, ומיזוג שלה עם הגדרות שמורות (במחשב ובענן).
 *
 * התקלה שזה פותר (נמצאה ב-01.12.2026): רשימת הלשוניות התקפות הוגדרה בשני מקומות.
 * העורך הציג את "לשון הקודש", אבל רשימת ברירת המחדל לא כללה אותה. לכן הניקוי של
 * ההגדרות מחק אותה בכל טעינה, היא אף פעם לא הופיעה בשורת הלשוניות, הפעלה שלה בחלון
 * ניהול הלשוניות התבטלה מיד, וגם "איפוס" לא החזיר אותה.
 *
 * מעכשיו יש רשימה אחת, וכל מי שמציג, מנקה או מאפס את הלשוניות נשען עליה.
 */

export interface TabConfig {
  id: string;
  label: string;
  emoji?: string;
  group: "primary" | "secondary";
}

/** כל הלשוניות של העורך, בסדר ברירת המחדל. הוספת לשונית חדשה נעשית כאן בלבד. */
export const EDITOR_TABS: readonly TabConfig[] = [
  { id: "player", label: "עורך טקסט", emoji: "🎧", group: "primary" },
  { id: "loshon", label: "לשון הקודש", emoji: "🕮", group: "primary" },
  { id: "speakers", label: "זיהוי דוברים", group: "primary" },
  { id: "templates", label: "תבניות", group: "primary" },
  { id: "ai", label: "עריכה עם AI", group: "primary" },
  { id: "pipeline", label: "צינור עיבוד", group: "primary" },
  { id: "prompts", label: "ספריית פרומפטים", group: "primary" },
  { id: "ollama", label: "Ollama", group: "secondary" },
  { id: "vocab", label: "בדיקת איות", group: "secondary" },
  { id: "summary", label: "סיכום", group: "secondary" },
  { id: "analytics", label: "אנליטיקה", group: "secondary" },
  { id: "compare", label: "השוואה", group: "secondary" },
  { id: "history", label: "היסטוריה", group: "secondary" },
];

export const EDITOR_TAB_IDS: readonly string[] = EDITOR_TABS.map((tab) => tab.id);

export interface TabSettings {
  visible: string[];
  order: string[];
}

/** ברירת המחדל: כל הלשוניות גלויות, בסדר של הרשימה. מערכים חדשים בכל קריאה, כדי שאיש לא ישנה את הרשימה עצמה. */
export function defaultTabSettings(): TabSettings {
  return { visible: [...EDITOR_TAB_IDS], order: [...EDITOR_TAB_IDS] };
}

/**
 * משאיר רק מזהים של לשוניות שקיימות היום. כך נמחקות לשוניות שבוטלו או אוחדו
 * (למשל "ab" שאוחדה בהשוואה), וגם ערכים פגומים שהגיעו מהענן.
 */
export function keepValidTabIds(ids: unknown): string[] {
  if (!Array.isArray(ids)) return [];
  const valid = new Set(EDITOR_TAB_IDS);
  return ids.filter((id): id is string => typeof id === "string" && valid.has(id));
}

/**
 * ממזג הגדרה שמורה עם רשימת הלשוניות של היום:
 * - לשונית שבוטלה נמחקת;
 * - לשונית שהמשתמש הסתיר נשארת מוסתרת, והסדר שבחר נשמר;
 * - לשונית שלא הופיעה בכלל בהגדרה השמורה (כי נוספה אחריה) מתווספת בסוף, גלויה.
 *   "לא הופיעה" נמדד מול הסדר השמור כמו שהוא, לפני הניקוי, כדי שלשונית מוסתרת
 *   לא תיחשב חדשה ותחזור להופיע.
 */
export function reconcileTabSettings(saved: { visible?: unknown; order?: unknown }): TabSettings {
  const visible = keepValidTabIds(saved.visible);
  const order = keepValidTabIds(saved.order);
  const knownIds = new Set(Array.isArray(saved.order) ? saved.order : []);
  for (const id of EDITOR_TAB_IDS) {
    if (!order.includes(id)) order.push(id);
    if (!knownIds.has(id) && !visible.includes(id)) visible.push(id);
  }
  return { visible, order };
}
