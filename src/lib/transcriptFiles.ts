/**
 * בניית קובצי ההורדה של תמלול: טקסט, מידע מלא, כתוביות, וורד וקובץ דחוס.
 * מקור אחד לכפתור ההורדה ולחלון ההגדרות של התמלול, כדי ששני המקומות יורידו בדיוק אותם קבצים.
 * (קובץ ההדפסה לא כאן: הוא נבנה בחלון ההדפסה של הדפדפן, ולכן אי אפשר לשים אותו בתוך קובץ דחוס.)
 */
import { buildSubtitleSegments, formatSrtTime } from "@/lib/srtExport";

export interface TimedWordLike { word: string; start: number; end: number; probability?: number | null }

export type TranscriptFormat = "txt" | "json" | "srt" | "vtt" | "docx" | "docx-ai";

export interface TranscriptFileInput {
  text: string;
  title: string;
  wordTimings?: TimedWordLike[];
  /** לוורד עם פיסוק: מחזיר את הטקסט אחרי חלוקה לפסקאות */
  formatWithAi?: (text: string) => Promise<string>;
}

export interface BuiltFile { name: string; blob: Blob }

export function formatVttTime(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  const ms = Math.round((seconds % 1) * 1000);
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}.${String(ms).padStart(3, "0")}`;
}

export function hasTimings(input: TranscriptFileInput): boolean {
  return buildSubtitleSegments(input.wordTimings).length > 0;
}

export function buildSrt(words?: TimedWordLike[]): string | null {
  const segs = buildSubtitleSegments(words);
  if (!segs.length) return null;
  return segs.map((s, i) => `${i + 1}\n${formatSrtTime(s.start)} --> ${formatSrtTime(s.end)}\n${s.text}\n`).join("\n");
}

export function buildVtt(words?: TimedWordLike[]): string | null {
  const segs = buildSubtitleSegments(words);
  if (!segs.length) return null;
  return "WEBVTT\n\n" + segs.map((s, i) => `${i + 1}\n${formatVttTime(s.start)} --> ${formatVttTime(s.end)}\n${s.text}\n`).join("\n");
}

export function buildJson(input: TranscriptFileInput, withProbability = true): string {
  const { title, text, wordTimings } = input;
  return JSON.stringify({
    title, text,
    exportedAt: new Date().toISOString(),
    wordCount: text.split(/\s+/).filter(Boolean).length,
    charCount: text.length,
    ...(wordTimings && wordTimings.length > 0 ? {
      wordTimings: wordTimings.map(w => ({
        word: w.word, start: w.start, end: w.end,
        ...(withProbability && w.probability != null ? { probability: w.probability } : {}),
      })),
      audioDuration: wordTimings[wordTimings.length - 1]?.end,
    } : {}),
  }, null, 2);
}

/** קובץ אחד בפורמט המבוקש. null = אי אפשר (כתוביות בלי תזמונים). */
export async function buildTranscriptFile(input: TranscriptFileInput, format: TranscriptFormat): Promise<BuiltFile | null> {
  const base = input.title || "תמלול";
  switch (format) {
    case "txt":
      return { name: `${base}.txt`, blob: new Blob([input.text], { type: "text/plain;charset=utf-8" }) };
    case "json":
      return { name: `${base}.json`, blob: new Blob([buildJson(input)], { type: "application/json;charset=utf-8" }) };
    case "srt": {
      const srt = buildSrt(input.wordTimings);
      return srt ? { name: `${base}.srt`, blob: new Blob([srt], { type: "text/srt;charset=utf-8" }) } : null;
    }
    case "vtt": {
      const vtt = buildVtt(input.wordTimings);
      return vtt ? { name: `${base}.vtt`, blob: new Blob([vtt], { type: "text/vtt;charset=utf-8" }) } : null;
    }
    case "docx":
    case "docx-ai": {
      const text = format === "docx-ai" && input.formatWithAi ? await input.formatWithAi(input.text) : input.text;
      const { buildTranscriptDocxBlob } = await import("@/lib/transcriptDocx");
      const blob = await buildTranscriptDocxBlob(text, base, new Date().toLocaleString("he-IL"));
      return { name: format === "docx-ai" ? `${base} (עם פיסוק).docx` : `${base}.docx`, blob };
    }
  }
}

/** כל קובצי התמלול שאפשר לבנות בלי פנייה לשרת: טקסט, מידע מלא, כתוביות (אם יש תזמונים), וורד. */
export async function buildAllTranscriptFiles(input: TranscriptFileInput): Promise<BuiltFile[]> {
  const out: BuiltFile[] = [];
  for (const f of ["txt", "json", "srt", "vtt", "docx"] as TranscriptFormat[]) {
    const file = await buildTranscriptFile(input, f);
    if (file) out.push(file);
  }
  return out;
}

/** קובץ דחוס אחד מכמה קבצים. */
export async function zipFiles(files: BuiltFile[]): Promise<Blob> {
  const { default: JSZip } = await import("jszip");
  const zip = new JSZip();
  for (const f of files) zip.file(f.name, f.blob);
  return zip.generateAsync({ type: "blob" });
}

export async function saveBlob(blob: Blob, name: string): Promise<void> {
  const { saveAs } = await import("file-saver");
  saveAs(blob, name);
}
