import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { GEMINI_3_FLASH_ENGINE } from "@/lib/transcriptionModels";
import { geminiFreeAvailability, type GeminiFreeAvailability } from "@/lib/geminiFreeTranscription";

interface Props {
  /** האם גמיני 3 המהיר הוא הגרסה שנבחרה עכשיו. */
  selected: boolean;
  onSelect: () => void;
}

/** הזמינות מתעדכנת כשמפתחות גמיני משתנים בהגדרות (גם בלשונית אחרת). */
export function useGeminiFreeAvailability(): GeminiFreeAvailability {
  const [state, setState] = useState<GeminiFreeAvailability>(() => geminiFreeAvailability());
  useEffect(() => {
    const refresh = () => setState(geminiFreeAvailability());
    window.addEventListener("personal-gemini-keys", refresh);
    window.addEventListener("storage", refresh);
    return () => {
      window.removeEventListener("personal-gemini-keys", refresh);
      window.removeEventListener("storage", refresh);
    };
  }, []);
  return state;
}

/**
 * אפשרות בולטת בכרטיס של גמיני: "גמיני 3 המהיר", חינם בלבד (08.12.2026).
 * בלי מפתח חינמי — האפשרות כבויה, עם הפניה להגדרות.
 */
export function GeminiFreeEngineOption({ selected, onSelect }: Props) {
  const availability = useGeminiFreeAvailability();
  const noKey = availability === "no-key";
  return (
    <div className="mb-2 w-full text-right" dir="rtl">
      <button
        type="button"
        disabled={noKey}
        aria-pressed={selected}
        onClick={(e) => { e.preventDefault(); e.stopPropagation(); if (!noKey) onSelect(); }}
        className={`w-full rounded-lg border px-2 py-1.5 text-right transition-colors ${
          selected ? "border-primary bg-primary/10" : "border-border/60 bg-background hover:border-primary/60"
        } disabled:cursor-not-allowed disabled:opacity-60`}
      >
        <span className="block text-[11px] font-semibold leading-tight">
          {GEMINI_3_FLASH_ENGINE.label}{selected ? " · נבחר" : ""}
        </span>
        <span className="block text-[9px] leading-tight text-muted-foreground">{GEMINI_3_FLASH_ENGINE.note}</span>
        <span className="block text-[9px] leading-tight text-emerald-700">{GEMINI_3_FLASH_ENGINE.accuracyHint}</span>
      </button>
      {noKey && (
        <p className="mt-1 text-[9px] leading-tight text-muted-foreground">
          אין מפתח חינמי של גמיני.{" "}
          <Link to="/settings" className="underline text-primary" onClick={(e) => e.stopPropagation()}>
            להוספת מפתח בהגדרות
          </Link>
        </p>
      )}
      {availability === "exhausted" && (
        <p className="mt-1 text-[9px] leading-tight text-amber-700">
          המכסה החינמית של היום נגמרה. אפשר לחזור מחר, או להוסיף מפתח חינמי נוסף בהגדרות.
        </p>
      )}
    </div>
  );
}

export default GeminiFreeEngineOption;
