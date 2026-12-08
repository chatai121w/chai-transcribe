import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Archive, Braces, Captions, File, FileText, Loader2, Music, Layers } from "lucide-react";
import { toast } from "@/hooks/use-toast";
import { cn } from "@/lib/utils";
import { useTranscriptFormatting } from "@/hooks/useTranscriptFormatting";
import { openPrintWindow, printableTextDocument } from "@/lib/printDocument";
import {
  buildAllTranscriptFiles, buildTranscriptFile, hasTimings, saveBlob, zipFiles,
  type BuiltFile, type TimedWordLike, type TranscriptFormat,
} from "@/lib/transcriptFiles";

type Mode = "text" | "audio" | "both";

interface Props {
  text: string;
  title: string;
  wordTimings?: TimedWordLike[];
  /** מביא את קובץ ההקלטה. בלי זה (אין הקלטה שמורה) מוצג רק "תמלול בלבד". */
  getAudio?: () => Promise<BuiltFile | null>;
}

const FORMATS: Array<{ id: TranscriptFormat | "all"; label: string; icon: typeof FileText; needsTimings?: boolean }> = [
  { id: "docx-ai", label: "וורד עם פיסוק ופסקאות", icon: FileText },
  { id: "docx", label: "וורד כפי שמופיע", icon: FileText },
  { id: "txt", label: "טקסט פשוט", icon: FileText },
  { id: "json", label: "מידע מלא עם זמני מילים", icon: Braces },
  { id: "srt", label: "כתוביות (סוג נפוץ)", icon: Captions, needsTimings: true },
  { id: "vtt", label: "כתוביות לאתרים", icon: Captions, needsTimings: true },
  { id: "all", label: "הכול בקובץ דחוס אחד", icon: Archive },
];

/**
 * אזור ההורדה בחלון ההגדרות של תמלול: תמלול בלבד, הקלטה בלבד, או הקלטה ותמלול יחד (קובץ דחוס),
 * בכל הפורמטים של כפתור ההורדה.
 */
export function TranscriptDownloadPanel({ text, title, wordTimings, getAudio }: Props) {
  const [mode, setMode] = useState<Mode>("text");
  const [busy, setBusy] = useState<string | null>(null);
  const formatter = useTranscriptFormatting();
  const input = { text, title, wordTimings, formatWithAi: (t: string) => formatter.run(t, "fix_and_split") };
  const timings = hasTimings(input);
  const hasText = text.trim().length > 0;

  const run = async (key: string, job: () => Promise<void>) => {
    setBusy(key);
    try { await job(); } catch (e) {
      console.error("download error:", e);
      toast({ title: "ההורדה נכשלה", description: e instanceof Error ? e.message : undefined, variant: "destructive" });
    } finally { setBusy(null); }
  };

  const fetchAudio = async () => {
    const a = getAudio ? await getAudio() : null;
    if (!a) throw new Error("לא נמצאה הקלטה שמורה לתמלול הזה");
    return a;
  };

  const download = (id: TranscriptFormat | "all") => run(`${mode}:${id}`, async () => {
    const files: BuiltFile[] = id === "all" ? await buildAllTranscriptFiles(input) : [];
    if (id !== "all") {
      const f = await buildTranscriptFile(input, id);
      if (!f) throw new Error("לתמלול הזה אין זמני מילים, ולכן אי אפשר לבנות כתוביות");
      files.push(f);
    }
    if (mode === "both") {
      files.unshift(await fetchAudio());
      await saveBlob(await zipFiles(files), `${title} - הקלטה ותמלול.zip`);
    } else if (id === "all") {
      await saveBlob(await zipFiles(files), `${title}.zip`);
    } else {
      await saveBlob(files[0].blob, files[0].name);
    }
    toast({ title: "ההורדה מוכנה" });
  });

  const printPdf = () => {
    if (!openPrintWindow(printableTextDocument({ title, text, dateLabel: new Date().toLocaleString("he-IL") }))) {
      toast({ title: "חלון ההדפסה נחסם", description: "צריך לאפשר לאתר לפתוח חלונות קופצים, ולנסות שוב.", variant: "destructive" });
    }
  };

  const tabs: Array<{ id: Mode; label: string; icon: typeof FileText; show: boolean }> = [
    { id: "text", label: "תמלול בלבד", icon: FileText, show: true },
    { id: "audio", label: "הקלטה בלבד", icon: Music, show: !!getAudio },
    { id: "both", label: "הקלטה ותמלול", icon: Layers, show: !!getAudio },
  ];

  return (
    <section className="space-y-3 rounded-lg border p-3" data-testid="transcript-download-panel">
      <p className="text-sm font-semibold text-right">הורדה</p>
      <div className="flex flex-wrap gap-1.5" role="tablist">
        {tabs.filter(t => t.show).map(t => (
          <Button key={t.id} type="button" size="sm" role="tab" aria-selected={mode === t.id}
            variant={mode === t.id ? "default" : "outline"} className="text-xs gap-1.5"
            onClick={() => setMode(t.id)}>
            <t.icon className="w-3.5 h-3.5" />{t.label}
          </Button>
        ))}
      </div>

      {mode === "audio" ? (
        <Button type="button" size="sm" variant="outline" className="text-xs gap-1.5" disabled={!!busy}
          onClick={() => run("audio", async () => { const a = await fetchAudio(); await saveBlob(a.blob, a.name); })}>
          {busy === "audio" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Music className="w-3.5 h-3.5" />}
          הורדת ההקלטה (הקובץ המקורי)
        </Button>
      ) : (
        <>
          {mode === "both" && (
            <p className="text-xs text-muted-foreground text-right">כל אפשרות יורדת כקובץ דחוס אחד: ההקלטה ולידה התמלול בפורמט שבחרת.</p>
          )}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
            {mode === "text" && (
              <Button type="button" size="sm" variant="outline" className="text-xs gap-1.5 justify-start" disabled={!hasText}
                onClick={printPdf} title='נפתח חלון ההדפסה. כדי לקבל קובץ, בוחרים שם "שמירה כ-PDF"'>
                <File className="w-3.5 h-3.5" />קובץ להדפסה (דרך חלון ההדפסה)
              </Button>
            )}
            {FORMATS.filter(f => !f.needsTimings || timings).map(f => {
              const key = `${mode}:${f.id}`;
              return (
                <Button key={f.id} type="button" size="sm" variant="outline" className={cn("text-xs gap-1.5 justify-start")}
                  disabled={!hasText || !!busy} onClick={() => void download(f.id)}>
                  {busy === key ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <f.icon className="w-3.5 h-3.5" />}
                  {mode === "both" ? `הקלטה + ${f.label}` : f.label}
                </Button>
              );
            })}
          </div>
          {!timings && <p className="text-[11px] text-muted-foreground text-right">כתוביות לא מוצגות: לתמלול הזה אין זמני מילים.</p>}
        </>
      )}
    </section>
  );
}
