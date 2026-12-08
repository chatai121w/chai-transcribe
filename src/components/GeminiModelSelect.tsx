import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { GeminiBadge } from "@/components/GeminiBadge";
import { mergeWithPersonalModels } from "@/lib/personalGemini";
import { GEMINI_3_FLASH_ENGINE } from "@/lib/transcriptionModels";

/** Canonical Gemini model list used across the app (Lovable AI Gateway format). */
export const GEMINI_MODELS: Array<{ value: string; label: string }> = [
  { value: "google/gemini-2.5-flash",         label: "Gemini 2.5 Flash (מהיר, ברירת מחדל)" },
  { value: "google/gemini-2.5-pro",           label: "Gemini 2.5 Pro (איכות מקסימלית)" },
  { value: "google/gemini-2.5-flash-lite",    label: "Gemini 2.5 Flash Lite (הכי זול)" },
  { value: "google/gemini-3-flash-preview",   label: "Gemini 3 Flash (preview)" },
  { value: "google/gemini-3.1-pro-preview",   label: "Gemini 3.1 Pro (preview)" },
];

/**
 * הגרסאות שמסלול התמלול (supabase/functions/transcribe-gemini) באמת מכיר.
 * עד 07.12.2026 הוצגה בבורר התמלול הרשימה הכללית, ו"3 Flash" / "3.1 Pro" עברו בשקט לגרסת ברירת המחדל,
 * כי השרת לא מכיר אותן. מנוע התמלול הייעודי (3.5 Transcribe) היה מחובר בשרת אבל לא היה אפשר לבחור בו.
 */
// 3.5 Transcribe נבדק ב-07.12.2026 על שיעורי גמרא: רוב הקטעים חזרו "completed" עם תמלול ריק (גם בלי קוד שפה,
// גם בקובץ לא דחוס, בכל אורך); רק הדקות הראשונות תומללו. בתיעוד של גוגל העברית "ניסיונית". כשהוא מחזיר ריק,
// השרת עובר בשקט לגרסה הרגילה — לכן הוא אחרון ומסומן, ולא ברירת מחדל.
// גמיני 3 המהיר נוסף 08.12.2026 בראש הרשימה: הטוב ביותר שנמדד על שיעור ההלכה כמנוע לבד, ורץ במפתח חינמי בלבד.
export const GEMINI_TRANSCRIPTION_MODELS: Array<{ value: string; label: string }> = [
  { value: GEMINI_3_FLASH_ENGINE.value,     label: `${GEMINI_3_FLASH_ENGINE.label} (חינם בלבד)` },
  { value: "google/gemini-2.5-flash",       label: "Gemini 2.5 Flash (מהיר)" },
  { value: "google/gemini-2.5-pro",         label: "Gemini 2.5 Pro (איכות גבוהה)" },
  { value: "google/gemini-2.5-flash-lite",  label: "Gemini 2.5 Flash Lite (הכי זול)" },
  { value: "google/gemini-3.5-transcribe",  label: "Gemini 3.5 Transcribe (ניסיוני בעברית — לעיתים מחזיר ריק; דורש מפתח אישי)" },
];

interface GeminiModelSelectProps {
  value: string;
  onChange: (v: string) => void;
  /** רשימת גרסאות אחרת מהכללית (למשל רק מה שמסלול התמלול מכיר). */
  models?: Array<{ value: string; label: string }>;
  /** localStorage key to persist the choice (optional). */
  storageKey?: string;
  className?: string;
  compact?: boolean;
  /** גרסאות שמוצגות אבל אי אפשר לבחור בהן עכשיו (למשל מנוע חינמי בלי מפתח חינמי). */
  disabledValues?: string[];
}

export function loadGeminiModel(storageKey: string, fallback = "google/gemini-2.5-flash"): string {
  try { return localStorage.getItem(storageKey) || fallback; } catch { return fallback; }
}

/**
 * Compact Gemini model picker — reusable across screens that let the user
 * pick which Gemini variant to use for the current AI action.
 */
export function GeminiModelSelect({ value, onChange, storageKey, className, compact, models = GEMINI_MODELS, disabledValues }: GeminiModelSelectProps) {
  const handle = (v: string) => {
    onChange(v);
    if (storageKey) { try { localStorage.setItem(storageKey, v); } catch { /* noop */ } }
  };
  return (
    <Select value={value} onValueChange={handle}>
      <SelectTrigger className={className || (compact ? "w-[190px] h-8 text-xs" : "w-[220px] text-sm")} dir="rtl">
        {/* הערך כולל כבר את הסמל. עוטף נוסף הכפיל אותו והוציא את השם מהתיבה */}
        <SelectValue />
      </SelectTrigger>
      <SelectContent dir="rtl">
        {/* מנועים נוספים שהמפתח האישי רואה (נטענים בהגדרות) — עם הקידומת של הרשימה */}
        {mergeWithPersonalModels(models, models[0]?.value.startsWith("google/") ? "google/" : "").map((m) => (
          <SelectItem key={m.value} value={m.value} disabled={disabledValues?.includes(m.value)}>
            <GeminiBadge size={11} /> {m.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

export default GeminiModelSelect;
