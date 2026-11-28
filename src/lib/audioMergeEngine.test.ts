import { describe, it, expect } from "vitest";
import { wavSampleRate, pickMergeSampleRate } from "./audioMergeEngine";

/** בונה כותרת WAV מינימלית, עם אפשרות למקטע נוסף לפני מקטע התיאור. */
function wavHeader(sampleRate: number, extraChunkBytes = 0): ArrayBuffer {
  const extra = extraChunkBytes > 0 ? 8 + extraChunkBytes + (extraChunkBytes % 2) : 0;
  const buffer = new ArrayBuffer(44 + extra);
  const view = new DataView(buffer);
  const put = (offset: number, text: string) => { for (let i = 0; i < 4; i++) view.setUint8(offset + i, text.charCodeAt(i)); };
  put(0, "RIFF");
  view.setUint32(4, 36 + extra, true);
  put(8, "WAVE");
  let offset = 12;
  if (extraChunkBytes > 0) {
    put(offset, "LIST");
    view.setUint32(offset + 4, extraChunkBytes, true);
    offset += extra;
  }
  put(offset, "fmt ");
  view.setUint32(offset + 4, 16, true);
  view.setUint16(offset + 8, 1, true);          // PCM
  view.setUint16(offset + 10, 1, true);         // ערוץ אחד
  view.setUint32(offset + 12, sampleRate, true);
  view.setUint32(offset + 16, sampleRate * 2, true);
  view.setUint16(offset + 20, 2, true);
  view.setUint16(offset + 22, 16, true);
  put(offset + 24, "data");
  view.setUint32(offset + 28, 0, true);
  return buffer;
}

describe("קצב הדגימה מתוך כותרת הקובץ", () => {
  it("קורא את הקצב מקובץ רגיל", () => {
    expect(wavSampleRate(wavHeader(16000))).toBe(16000);
    expect(wavSampleRate(wavHeader(44100))).toBe(44100);
  });

  it("מוצא את מקטע התיאור גם כשיש מקטע אחר לפניו", () => {
    expect(wavSampleRate(wavHeader(22050, 26))).toBe(22050);
    expect(wavSampleRate(wavHeader(22050, 27))).toBe(22050);   // אורך אי-זוגי מרופד בבית אחד
  });

  it("קובץ שאינו מהסוג הזה מחזיר null, בלי לקרוס", () => {
    expect(wavSampleRate(new ArrayBuffer(0))).toBeNull();
    expect(wavSampleRate(new ArrayBuffer(10))).toBeNull();
    expect(wavSampleRate(new TextEncoder().encode("ID3 this is an mp3 file, not a wav at all").buffer)).toBeNull();
  });

  it("כותרת קטועה מחזירה null", () => {
    expect(wavSampleRate(wavHeader(16000).slice(0, 20))).toBeNull();
  });
});

describe("באיזה קצב לאחד", () => {
  it("כל הקטעים באותו קצב — שומרים עליו", () => {
    expect(pickMergeSampleRate([16000, 16000, 16000])).toBe(16000);
  });

  it("קצבים שונים — הדפדפן בוחר, כמו קודם", () => {
    expect(pickMergeSampleRate([16000, 44100])).toBeUndefined();
  });

  it("קטע אחד שהקצב שלו אינו ידוע — הדפדפן בוחר", () => {
    expect(pickMergeSampleRate([16000, null])).toBeUndefined();
    expect(pickMergeSampleRate([])).toBeUndefined();
  });

  it("קצב שהדפדפן אינו תומך בו — הדפדפן בוחר", () => {
    expect(pickMergeSampleRate([4000, 4000])).toBeUndefined();
    expect(pickMergeSampleRate([192000, 192000])).toBeUndefined();
  });
});
