/**
 * תווית קטנה של מסכת ודף על תמלול. מזוהה מעצמה משם הקובץ או מהכותרת, ואפשר לערוך אותה
 * במקום: לחיצה, הקלדה, אנטר. השמירה נכנסת לתגיות של התמלול (ראה transcriptMeta).
 */
import { useState } from "react";
import { BookOpen, Plus } from "lucide-react";
import { cn } from "@/lib/utils";
import { transcriptDaf, withDafTag } from "@/lib/transcriptMeta";
import { parseDaf } from "@/lib/dafHint";

interface Props {
  transcript: { tags?: string[] | null; title?: string | null };
  onSaveTags: (tags: string[]) => void;
  className?: string;
}

export function DafChip({ transcript, onSaveTags, className }: Props) {
  const daf = transcriptDaf(transcript);
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState("");

  const start = (event: React.MouseEvent) => {
    event.stopPropagation();
    setValue(daf?.label ?? "");
    setEditing(true);
  };

  const save = () => {
    setEditing(false);
    const typed = value.trim();
    if (typed === (daf?.label ?? "")) return;
    // "ערכין 20" או "arachin20" נשמרים בצורה אחידה: "ערכין כ"
    onSaveTags(withDafTag(transcript.tags, typed ? parseDaf(typed)?.label ?? typed : ""));
  };

  if (editing) {
    return (
      <input
        autoFocus
        dir="rtl"
        value={value}
        placeholder="למשל: ערכין כ"
        aria-label="מסכת ודף"
        className={cn("h-6 w-32 rounded-md border border-primary/40 bg-background px-2 text-xs outline-none", className)}
        onClick={(event) => event.stopPropagation()}
        onDoubleClick={(event) => event.stopPropagation()}
        onChange={(event) => setValue(event.target.value)}
        onBlur={save}
        onKeyDown={(event) => {
          event.stopPropagation();
          if (event.key === "Enter") save();
          if (event.key === "Escape") setEditing(false);
        }}
      />
    );
  }

  if (!daf) {
    return (
      <button
        type="button"
        data-testid="daf-chip-empty"
        className={cn("inline-flex h-6 items-center gap-1 rounded-full border border-dashed border-border px-2 text-[10px] text-muted-foreground hover:border-primary/50 hover:text-primary", className)}
        onClick={start}
        title="הוסף מסכת ודף"
      >
        <Plus className="h-2.5 w-2.5" />
        מסכת ודף
      </button>
    );
  }

  return (
    <button
      type="button"
      data-testid="daf-chip"
      className={cn(
        "inline-flex h-6 items-center gap-1 rounded-full border px-2 text-[11px] font-medium",
        "border-emerald-500/30 bg-emerald-500/10 text-emerald-800 hover:bg-emerald-500/20 dark:text-emerald-200",
        className,
      )}
      onClick={start}
      title={daf.source === "auto" ? "זוהה לפי שם הקובץ או הכותרת · לחיצה לעריכה" : "מסכת ודף · לחיצה לעריכה"}
    >
      <BookOpen className="h-3 w-3" />
      {daf.label}
    </button>
  );
}
