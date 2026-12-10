/**
 * איפה רצה בדיקת התמלולים (08.12.2026): באתר (ברירת המחדל), או בתוך האפליקציה לטלפון
 * (C:\Users\jj121\chai-review-android), שמחליפה כאן כמה חלקים בלי לשנות את הלוגיקה של הדף:
 *   - איפה נשמרות התשובות שעוד לא נשלחו (באפליקציה: במקום שגם השליחה ברקע קוראת ממנו);
 *   - מסך כניסה בתוך האפליקציה במקום מעבר לדף הכניסה של האתר;
 *   - פסי המערכת, מסך דולק בזמן בדיקה, פקדי השמעה במסך הנעילה, כפתור החזרה של הטלפון.
 * באתר כל אלה ריקים, והדף מתנהג בדיוק כמו קודם.
 */
import type { ComponentType } from "react";
import type { OutboxStore } from "./outbox";
import { idbOutbox } from "./storage";

export type MediaAction = "toggle" | "play" | "pause" | "replay";

export interface HomeExtraProps {
  /** כמה מקומות פתוחים נטענו (מהענן או מהעותק בטלפון). */
  items: number;
  loaded: boolean;
  cloudState: "ok" | "notready" | "error";
  online: boolean;
}

export interface ReviewPlatform {
  /** true בתוך האפליקציה לטלפון. */
  inApp: boolean;
  /** איפה נשמרות התשובות שעוד לא נשלחו. */
  outboxStore: OutboxStore;
  /** כמה קטעי שמע להוריד מראש. */
  prefetch: number;
  /** ערכת הצבעים כשהמשתמש עוד לא בחר. */
  defaultTheme?: string;
  /** מסך כניסה בתוך הדף (באפליקציה). בלעדיו — כפתור לדף הכניסה של האתר. */
  LoginView?: ComponentType;
  /** תוספת בתחתית מסך הבית (באפליקציה: תזכורות, החשבון). */
  HomeExtra?: ComponentType<HomeExtraProps>;
  /** הערכה השתנתה: צבע הפס העליון והאם הוא כהה (לצביעת פסי המערכת). */
  onTheme?(theme: string, barColor: string, dark: boolean): void;
  /** האם עכשיו עונים על שאלה (באפליקציה: המסך לא נכבה). */
  onAnswering?(active: boolean): void;
  /** פקדי ההשמעה במסך הנעילה ובהתראות. */
  media?: {
    update(info: { title: string; text: string; playing: boolean }): void;
    clear(): void;
    onAction(fn: (a: MediaAction) => void): () => void;
  };
  /** כפתור החזרה של הטלפון. המטפל מחזיר true אם טיפל (סגר חלונית / חזר מסך). */
  onBack?(fn: () => boolean): () => void;
  /** צילום של המסך כמו שהוא עכשיו, כתמונה (באפליקציה). בלעדיו — הודעה למחשב נשלחת בלי תמונה. */
  capture?(): Promise<string | null>;
  /** מספר התשובות שממתינות לשליחה השתנה. */
  onPending?(n: number): void;
}

let current: ReviewPlatform = { inApp: false, outboxStore: idbOutbox, prefetch: 30 };

export function reviewPlatform(): ReviewPlatform {
  return current;
}

/** נקרא פעם אחת לפני שהדף עולה (באפליקציה). */
export function setReviewPlatform(patch: Partial<ReviewPlatform>): void {
  current = { ...current, ...patch };
}
