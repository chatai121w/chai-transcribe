/**
 * בדיקת קושי אוטומטית (03.12.2026): רצה מעצמה פעם אחת על תמלול חדש — רק על הפלט המקורי של
 * המנוע, רק כשהשרת פנוי, ורק כשהאפשרות מסומנת. תוצאה שנמדדה נזכרת ומוצגת מיד בפתיחה הבאה.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';

const transcribeStream = vi.fn();
let serverFree = true;
const toastCalls: unknown[] = [];

vi.mock('@/hooks/useLocalServer', () => ({
  useLocalServer: () => ({ checkConnection: async () => true, transcribeStream }),
}));
vi.mock('@/lib/serverConfig', () => ({
  getServerUrl: () => 'http://localhost:3000',
  fetchLocalServer: async () => ({ ok: true, json: async () => ({ transcribe_active: !serverFree, model_loading: false }) }),
}));
vi.mock('@/lib/audioSegment', () => ({
  probeAudioDurationSec: async () => 60,
  extractAudioSegment: vi.fn(),
}));
vi.mock('@/hooks/use-toast', () => ({ toast: (args: unknown) => { toastCalls.push(args); } }));

import { DifficultyCheck } from './DifficultyCheck';

const TEXT = Array.from({ length: 120 }, (_, i) => `מילה${i}`).join(' ');
// רבע מהמילים שונות בתמלול הבדיקה ← שיעור קשה
const CHECK = TEXT.split(' ').map((w, i) => (i % 4 === 0 ? `אחר${i}` : w)).join(' ');
const audio = () => new Blob(['x'.repeat(1000)], { type: 'audio/mpeg' });

beforeEach(() => {
  vi.useRealTimers();
  localStorage.clear();
  transcribeStream.mockReset();
  transcribeStream.mockResolvedValue({ text: CHECK });
  serverFree = true;
  toastCalls.length = 0;
});

async function afterDelay() {
  await new Promise((resolve) => setTimeout(resolve, 4300));
}

describe('בדיקת קושי אוטומטית', () => {
  it('על פלט מקורי של המנוע, כשהשרת פנוי — רצה מעצמה, מציגה ושומרת', async () => {
    render(<DifficultyCheck text={TEXT} originalText={TEXT} audioBlob={audio()} />);
    await afterDelay();
    await waitFor(() => expect(screen.getByText(/שיעור קשה/)).toBeTruthy());
    expect(transcribeStream).toHaveBeenCalledTimes(1);
    expect(Object.keys(localStorage).some((key) => key.startsWith('difficulty:'))).toBe(true);
  }, 10000);

  it('תוצאה שנשמרה מוצגת מיד בפתיחה הבאה, בלי להריץ שוב', async () => {
    const first = render(<DifficultyCheck text={TEXT} originalText={TEXT} audioBlob={audio()} />);
    await afterDelay();
    await waitFor(() => expect(screen.getByText(/שיעור קשה/)).toBeTruthy());
    first.unmount();
    transcribeStream.mockClear();
    render(<DifficultyCheck text={TEXT} originalText={TEXT} audioBlob={audio()} />);
    expect(screen.getByText(/שיעור קשה/)).toBeTruthy();
    await afterDelay();
    expect(transcribeStream).not.toHaveBeenCalled();
  }, 15000);

  it('טקסט שכבר נערך בתחילתו — לא רצה מעצמה', async () => {
    const edited = TEXT.replace('מילה3 ', 'תוקן ');
    render(<DifficultyCheck text={edited} originalText={TEXT} audioBlob={audio()} />);
    await afterDelay();
    expect(transcribeStream).not.toHaveBeenCalled();
    expect(screen.getByText('בדוק קושי')).toBeTruthy();
  }, 10000);

  it('השרת באמצע תמלול — לא מתחרה בו, ולא מציג שגיאה', async () => {
    serverFree = false;
    render(<DifficultyCheck text={TEXT} originalText={TEXT} audioBlob={audio()} />);
    await afterDelay();
    expect(transcribeStream).not.toHaveBeenCalled();
    expect(toastCalls).toHaveLength(0);
  }, 10000);

  it('כשהאפשרות כבויה — לא רצה מעצמה', async () => {
    localStorage.setItem('difficulty-auto', '0');
    render(<DifficultyCheck text={TEXT} originalText={TEXT} audioBlob={audio()} />);
    expect((screen.getByLabelText('בדיקת קושי אוטומטית') as HTMLInputElement).checked).toBe(false);
    await afterDelay();
    expect(transcribeStream).not.toHaveBeenCalled();
  }, 10000);

  it('בדיקה אוטומטית שנכשלה אינה מטרידה בהודעה', async () => {
    transcribeStream.mockRejectedValue(new Error('נפל'));
    render(<DifficultyCheck text={TEXT} originalText={TEXT} audioBlob={audio()} />);
    await afterDelay();
    await waitFor(() => expect(transcribeStream).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByText('בדוק קושי')).toBeTruthy());
    expect(toastCalls).toHaveLength(0);
  }, 10000);
});
