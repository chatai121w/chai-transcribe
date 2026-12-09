/**
 * רוחב החיפוש של המנוע (09.12.2026).
 *
 * נמדד: רוחב 5 עדיף על רוחב 1 בכל המבחנים — 11 שיעורים +220 מילים, המבחן הגדול +259,
 * שיעורים שהמנוע לא ראה +26, עברית רגילה 71.50% ← 73.19%, בלי מילים מומצאות על שקט,
 * ופי 1.06 בלבד בזמן. רוחב 8 כבר לא מוסיף. המשתמש אישר להפעיל באתר.
 *
 * הערכה "מאוזן" (ברירת המחדל) קבעה עד היום רוחב 1. כאן: הרוחב החדש, וההעברה החד-פעמית
 * של משתמש קיים שנמצא ב"מאוזן" עם רוחב 1 (או "לפי ערכה") — אל 5. "מהיר" נשאר 1 בכוונה.
 */
export const BALANCED_BEAM_SIZE = 5;

/** סימן בדפדפן שההעברה כבר נעשתה, כדי שבחירה ידנית מאוחרת של 1 לא תידרס. */
export const BEAM_UPGRADE_FLAG = "beam5_upgrade_20261209";

/** הרוחב החדש אם צריך להעביר, אחרת null. */
export function upgradedBeamSize(preset: string | null | undefined, beamSize: number | null | undefined): number | null {
  if ((preset || "balanced") !== "balanced") return null;
  if (beamSize && beamSize !== 1) return null;
  return BALANCED_BEAM_SIZE;
}
