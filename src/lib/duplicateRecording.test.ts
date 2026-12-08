import { describe, expect, it, vi } from 'vitest';
import { findExistingTranscriptForRecording } from './duplicateRecording';
import { fingerprintTag } from './transcriptMeta';

// חתימה מדומה: לפי התוכן, כך ששני קבצים עם אותו תוכן ושם שונה מקבלים אותה חתימה
const fakeFingerprint = async (blob: Blob) => `fp-${await blob.text()}`;
const file = (content: string, name = 'שיעור.mp3') => new File([content], name);

describe('זיהוי הקלטה שכבר תומללה', () => {
  const transcripts = [
    { id: 'a', title: 'ערכין כ', text: 'טקסט', tags: ['חשוב', fingerprintTag('fp-AAAA')] },
    { id: 'b', title: 'ישן', text: 'טקסט ישן', tags: [] },
    { id: 'c', title: 'ריק', text: '', tags: [fingerprintTag('fp-CCCC')] },
  ];

  it('מוצא לפי החתימה שבתגיות, גם כשהשם אחר', async () => {
    const found = await findExistingTranscriptForRecording(file('AAAA', 'שם אחר לגמרי.mp3'), transcripts, { fingerprint: fakeFingerprint });
    expect(found?.id).toBe('a');
  });

  it('הקלטה חדשה — אין התראה', async () => {
    expect(await findExistingTranscriptForRecording(file('ZZZZ'), transcripts, { fingerprint: fakeFingerprint })).toBeNull();
  });

  it('תמלול ריק (רק קובץ שמע בלי טקסט) לא נחשב "כבר תומלל"', async () => {
    expect(await findExistingTranscriptForRecording(file('CCCC'), transcripts, { fingerprint: fakeFingerprint })).toBeNull();
  });

  it('תמלול ישן בלי חתימה: נמצא דרך קובץ השמע שבמחשב, ובודקים רק קבצים באותו גודל', async () => {
    const fingerprint = vi.fn(fakeFingerprint);
    const found = await findExistingTranscriptForRecording(file('BBBB'), transcripts, {
      fingerprint,
      localAudioRows: async () => [
        { id: 'x', audio_blob: new Blob(['גודל אחר לגמרי']) },
        { id: 'b', audio_blob: new Blob(['BBBB']) },
      ],
    });
    expect(found?.id).toBe('b');
    // פעם אחת לקובץ שהועלה ופעם אחת לקובץ באותו גודל; הקובץ בגודל אחר לא נבדק
    expect(fingerprint).toHaveBeenCalledTimes(2);
  });
});
