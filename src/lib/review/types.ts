/**
 * בדיקת תמלולים בענן (08.12.2026) — הצורות של הנתונים.
 * הטבלאות: supabase/migrations/20261208200000_cloud_review.sql. המחשב ממלא את review_items
 * (scripts/lab/cloud_review_sync.py), והטלפון כותב ל-review_answers.
 */

export type Tier = "a" | "b" | "c";

/** נוסח אחד שנכתב במקום: מה נכתב, כמה נוסחים כתבו כך, ומאילו שירותים חיצוניים. */
export interface Reading {
  text: string;
  key: string;
  count: number;
  families: string[];
  names: string[];
  is_ref: boolean;
  is_main: boolean;
  /** דרגת המשמעות של ההבדל במקום (09.12.2026). המחשב שם אותה על הנוסח הראשון, כדי לא לשנות את הטבלה בענן. */
  sev?: Severity;
  /** סימונים מהמחשב, על הנוסח הראשון (09.12.2026): הטקסט שלנו לבד מול המקורות החזקים; המקום במדגם האקראי. */
  flags?: { alone?: boolean; sample?: boolean; fixed?: CtxFix[];
    /** כלל של "אחוזים גבוהים" מציע במקום הזה את הטקסט הזה (09.12.2026). */
    rule?: string;
    /** השאלה היא על מילים שנשארו בלי הכרעה במקום שתוקן בחלקו: כלל החלפה לא מוריד אותה מהתור. */
    partial?: boolean;
    /** מה המנועים כתבו במקום מילות ההקשר (13.12.2026): b = לפני, a = אחרי; המפתח = המרחק מהמקום המודגש; [טקסט, כמה מנועים]. */
    ctx?: { b?: Record<string, [string, number][]>; a?: Record<string, [string, number][]> } };
}

/** מילת הקשר שכבר תוקנה ביד במחשב (09.12.2026): הצד, המרחק מהמקום המודגש, המילה הישנה והחדשה, ומזהה התיקון (לביטול).
    keep: המילה אושרה כמו שהיא — מוחרגת מכללי ההחלפה של השיעור. */
export interface CtxFix { side: "before" | "after"; d: number; old: string; new: string; id: string; keep?: boolean }

/** דרגת המשמעות: rank עולה עם המשמעות — 0 לא מהותי, 1 קל, 2 בינוני, 3 מהותי, 4 הכי חמור. */
export interface Severity {
  level: number;
  label: string;
  why: string;
  rank: number;
}

/** מקום לבדיקה. */
export interface ReviewItem {
  id: string;
  set_id: string;
  item_id: string;
  set_title: string | null;
  item_title: string | null;
  place_key: string;
  kind: "ref" | "listen";
  tier: Tier;
  priority: number;
  why: string | null;
  context_before: string[];
  place: string;
  context_after: string[];
  readings: Reading[];
  old_key: string | null;
  t0: number | null;
  t1: number | null;
  clip_path: string | null;
  clip_t0: number | null;
  clip_t1: number | null;
  status: string;
  conflict_note: string | null;
  updated_at?: string;
  /** מצב ניסיון בלבד: השמע המלא מהמחשב (בלי קטע), והזמנים מוחלטים. */
  audio_url?: string | null;
  /** רק בטלפון (09.12.2026): המילים כפי שהן כתובות במחשב, לפני כללי ההחלפה — תיקון מילה נשלח לפיהן. */
  orig?: { before: string[]; after: string[]; place: string };
}

export type AnswerKind = "pick" | "typed" | "unclear" | "undo";

/** תשובה שנשמרת קודם בטלפון, ונשלחת לענן כשיש חיבור. המזהה נוצר בטלפון — שליחה חוזרת לא מכפילה. */
export interface AnswerOp {
  id: string;
  item_id: string;
  kind: AnswerKind;
  chosen_text: string | null;
  typed_text: string | null;
  certain: boolean;
  names: string[];
  old_key: string | null;
  undo_of: string | null;
  device: string;
  answered_at: string;
  /** לתצוגה בלבד (לא נשלח): המקום שעליו ענו. */
  label?: string;
}

/** הערה מהמחשב: תשובה שלא הוחלה כי המקום כבר הוכרע אחרת (הראשון קובע). */
export interface ConflictNote {
  answer_id: string;
  item_id: string;
  place: string;
  item_title: string | null;
  note: string;
  answered_at: string;
}
