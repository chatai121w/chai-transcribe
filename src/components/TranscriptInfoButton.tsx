import { useState } from "react";
import { Info } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import { visibleTags } from "@/lib/transcriptMeta";
import type { CloudTranscript } from "@/hooks/useCloudTranscripts";

/**
 * סמל קטן ליד כל תמלול שמור: לחיצה פותחת חלון עם כל הפרטים — באיזה מנוע תומלל, מתי נוצר ומתי נערך,
 * כמה מילים, אורך השמע, חותמות זמן, איפה נשמרו ההקלטה והתמלול (08.12.2026, בקשת המשתמש).
 * מציג רק מה שבאמת נשמר עם התמלול; שדה שאין לו ערך מוצג "לא נשמר", ולא מנוחש.
 */
type TranscriptLike = Partial<CloudTranscript> & { id: string };

const countWords = (text?: string | null) => (text || "").split(/\s+/).filter(Boolean).length;

function formatDateTime(value?: string | null): string {
  if (!value) return "לא נשמר";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "לא נשמר";
  return d.toLocaleString("he-IL", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

function formatDuration(seconds?: number | null): string {
  if (!seconds || !Number.isFinite(seconds) || seconds <= 0) return "לא ידוע";
  const total = Math.round(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  return h > 0 ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")} שעות` : `${m}:${String(s).padStart(2, "0")} דקות`;
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[8.5rem_1fr] gap-2 py-1.5 border-b border-border/50 last:border-0">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </div>
  );
}

export function TranscriptInfoDetails({ transcript: t }: { transcript: TranscriptLike }) {
  const words = countWords(t.text);
  const editedWords = t.edited_text ? countWords(t.edited_text) : null;
  const timings = Array.isArray(t.word_timings) ? t.word_timings : [];
  const audioSeconds = timings.length ? timings[timings.length - 1]?.end : null;
  return (
    <dl className="text-sm text-right" dir="rtl">
      <Row label="כותרת">{t.title || "ללא כותרת"}</Row>
      <Row label="מנוע">{t.engine ? <Badge variant="outline" className="text-xs font-normal">{t.engine}</Badge> : "לא נשמר"}</Row>
      <Row label="נוצר">{formatDateTime(t.created_at)}</Row>
      <Row label="נערך לאחרונה">{formatDateTime(t.updated_at)}</Row>
      <Row label="מילים">
        {words.toLocaleString("he-IL")}
        {editedWords != null && <span className="text-muted-foreground"> · אחרי עריכה: {editedWords.toLocaleString("he-IL")}</span>}
      </Row>
      <Row label="אורך השמע">{formatDuration(audioSeconds)}</Row>
      <Row label="חותמות זמן למילים">{timings.length ? `יש (${timings.length.toLocaleString("he-IL")} מילים)` : "אין"}</Row>
      <Row label="הקלטת השמע">{t.audio_file_path ? "שמורה בענן" : t.audio_blob ? "שמורה במחשב הזה" : "לא נשמרה"}</Row>
      <Row label="התמלול שמור">{t.local_only ? "רק במחשב הזה" : "בענן"}</Row>
      <Row label="תיקייה">{t.folder || "ללא תיקייה"}</Row>
      <Row label="קטגוריה">{t.category || "ללא"}</Row>
      <Row label="תגיות">
        {visibleTags(t.tags).length ? (
          <span className="flex flex-wrap gap-1">{visibleTags(t.tags).map((tag) => <Badge key={tag} variant="secondary" className="text-xs">{tag}</Badge>)}</span>
        ) : "אין"}
      </Row>
      <Row label="מועדף">{t.is_favorite ? "כן" : "לא"}</Row>
      {t.notes ? <Row label="הערה">{t.notes}</Row> : null}
      <Row label="מזהה"><span className="font-mono text-xs text-muted-foreground" dir="ltr">{t.id}</span></Row>
    </dl>
  );
}

export function TranscriptInfoButton({ transcript, className }: { transcript: TranscriptLike; className?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button
        type="button"
        size="icon"
        variant="ghost"
        className={cn("h-6 w-6 shrink-0 rounded-full text-muted-foreground hover:text-foreground", className)}
        title="פרטי התמלול: מנוע, שעה ועוד"
        aria-label="פרטי התמלול"
        data-testid="transcript-info"
        onClick={(e) => { e.stopPropagation(); e.preventDefault(); setOpen(true); }}
      >
        <Info className="h-3.5 w-3.5" />
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent dir="rtl" className="max-w-md" onClick={(e) => e.stopPropagation()}>
          <DialogHeader>
            <DialogTitle className="text-right">פרטי התמלול</DialogTitle>
          </DialogHeader>
          <div className="max-h-[70vh] overflow-y-auto">
            <TranscriptInfoDetails transcript={transcript} />
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}

export default TranscriptInfoButton;
