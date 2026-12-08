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
