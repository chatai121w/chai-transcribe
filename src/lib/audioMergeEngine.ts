import { audioBufferToWav } from "./harmony-engine";
import { getServerUrl } from "./serverConfig";
import { isServerAvailable } from "./conversionRouter";

function baseName(name: string): string {
  return name.replace(/\.[^.]+$/, "");
}

/**
 * קצב הדגימה שרשום בכותרת של קובץ WAV, או null אם זה אינו קובץ WAV תקין.
 *
 * למה צריך את זה: הדפדפן מפענח כל קובץ לקצב של כרטיס הקול (בדרך כלל 48 אלף),
 * ולכן איחוד של הקלטות דיבור ב-16 אלף יצא תמיד ב-48 אלף — קובץ גדול פי שלושה
 * בלי שום תוספת איכות. כשיודעים את הקצב המקורי אפשר לבקש מהדפדפן לשמור עליו.
 */
export function wavSampleRate(bytes: ArrayBuffer): number | null {
  if (bytes.byteLength < 28) return null;
  const view = new DataView(bytes);
  const tag = (offset: number) =>
    String.fromCharCode(view.getUint8(offset), view.getUint8(offset + 1), view.getUint8(offset + 2), view.getUint8(offset + 3));
  if (tag(0) !== "RIFF" || tag(8) !== "WAVE") return null;
  // מחפשים את מקטע התיאור; בדרך כלל הוא הראשון, אבל לא תמיד
  let offset = 12;
  while (offset + 8 <= view.byteLength) {
    const size = view.getUint32(offset + 4, true);
    if (tag(offset) === "fmt ") {
      if (offset + 16 > view.byteLength) return null;
      const rate = view.getUint32(offset + 12, true);
      return rate > 0 ? rate : null;
    }
    offset += 8 + size + (size % 2);
  }
  return null;
}

/**
 * הקצב שבו לאחד: הקצב המשותף לכל הקטעים, אם כולם ידועים, זהים ובטווח שהדפדפן
 * תומך בו. אחרת undefined — והדפדפן יבחר בעצמו, כמו קודם.
 */
export function pickMergeSampleRate(rates: Array<number | null>): number | undefined {
  if (rates.length === 0 || rates.some((rate) => rate === null)) return undefined;
  const first = rates[0] as number;
  if (rates.some((rate) => rate !== first)) return undefined;
  return first >= 8000 && first <= 96000 ? first : undefined;
}

async function mergeInBrowser(files: File[], outputName: string): Promise<File> {
  const sources = await Promise.all(files.map((file) => file.arrayBuffer()));
  const sampleRateHint = pickMergeSampleRate(sources.map(wavSampleRate));
  let context: AudioContext;
  try {
    context = sampleRateHint ? new AudioContext({ sampleRate: sampleRateHint }) : new AudioContext();
  } catch {
    context = new AudioContext();      // דפדפן שאינו מסכים לקצב המבוקש
  }
  try {
    const buffers = [] as AudioBuffer[];
    for (const source of sources) {
      buffers.push(await context.decodeAudioData(source.slice(0)));
    }
    const sampleRate = buffers[0].sampleRate;
    const channels = Math.max(...buffers.map((buffer) => buffer.numberOfChannels));
    if (buffers.some((buffer) => buffer.sampleRate !== sampleRate)) {
      throw new Error("לקטעים קצבי דגימה שונים; נדרש שרת FFmpeg מקומי לאיחוד");
    }
    const totalLength = buffers.reduce((sum, buffer) => sum + buffer.length, 0);
    const merged = context.createBuffer(channels, totalLength, sampleRate);
    let offset = 0;
    for (const buffer of buffers) {
      for (let channel = 0; channel < channels; channel++) {
        const source = buffer.getChannelData(Math.min(channel, buffer.numberOfChannels - 1));
        merged.copyToChannel(source, channel, offset);
      }
      offset += buffer.length;
    }
    return new File([audioBufferToWav(merged)], `${outputName}.wav`, { type: "audio/wav" });
  } finally {
    void context.close();
  }
}

export async function mergeAudioFiles(files: File[], outputName?: string): Promise<File> {
  if (files.length < 2) throw new Error("יש לבחור לפחות שני קטעים לאיחוד");
  const name = outputName?.trim() || `${baseName(files[0].name)}-מאוחד`;

  if (await isServerAvailable()) {
    const form = new FormData();
    files.forEach((file) => form.append("files", file, file.name));
    form.append("outputName", name);
    const response = await fetch(`${getServerUrl()}/merge-audio`, { method: "POST", body: form });
    if (response.ok) {
      const blob = await response.blob();
      const disposition = response.headers.get("content-disposition") || "";
      const match = disposition.match(/filename\*?=(?:UTF-8''|\")?([^\";]+)/i);
      const filename = match ? decodeURIComponent(match[1].replace(/\"/g, "")) : `${name}.m4a`;
      return new File([blob], filename, { type: blob.type || "audio/mp4" });
    }
  }

  return mergeInBrowser(files, name);
}
