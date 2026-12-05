import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react';
import { ListenReviewButton, versionName, isLocalPage, type ListenReviewVersion } from './ListenReviewButton';

const learn = vi.fn();
vi.mock('@/utils/correctionLearning', () => ({ learnFromCorrections: (...a: unknown[]) => learn(...a) }));
vi.mock('@/hooks/useLoraTraining', () => ({ addApprovedLoraPair: vi.fn(async () => ({})) }));
vi.mock('@/lib/audioSegment', () => ({ extractAudioSegment: vi.fn(async () => new File(['x'], 'c.wav')) }));
vi.mock('@/lib/serverConfig', () => ({ getServerUrl: () => 'http://127.0.0.1:3000' }));

const timings = [{ word: 'אמר', start: 0, end: 0.4 }, { word: 'רבא', start: 0.5, end: 0.9 }];
const versions: ListenReviewVersion[] = [
  { id: 'current-original', text: 'אמר רבא', timestamp: new Date(1), source: 'original', engineLabel: 'Local CUDA (ivrit-ai/whisper-large-v3-turbo-ct2)', wordTimings: timings },
  { id: 'v2', text: 'אמר אביי', timestamp: new Date(2), source: 'original', engineLabel: 'Local CUDA (ivrit-ai/whisper-large-v3-ct2)', wordTimings: timings },
  { id: 'v3', text: 'אמר רבא.', timestamp: new Date(3), source: 'ai-fix', customPrompt: 'דיוק מרבי: שלושה תמלולים ותיקון בקלוד' },
];

describe('ListenReviewButton', () => {
  beforeEach(() => { learn.mockReset(); });

  it('names versions in Hebrew and recognises a local page', () => {
    expect(versionName(versions[2])).toBe('דיוק מרבי');
    expect(versionName(versions[0]).startsWith('מקורי')).toBe(true);
    expect(isLocalPage('localhost')).toBe(true);
    expect(isLocalPage('chai-transcribe.lovable.app')).toBe(false);
  });

  it('creates the review with main and base, opens it, and applies the returned text', async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      const form = init?.body as FormData;
      const list = JSON.parse(String(form.get('versions')));
      expect(list).toHaveLength(3);                                   // שני מנועים + דיוק מרבי
      expect(form.get('main')).toBe(versionName(versions[0]));
      expect(form.get('base')).toBe('דיוק מרבי');
      return new Response(JSON.stringify({ url: '/listen/r-t1/' }), { status: 200 });
    });
    vi.stubGlobal('fetch', fetchMock);
    const onApply = vi.fn();
    render(<ListenReviewButton transcriptId="t1" title="שיעור" versions={versions} audioBlob={new Blob(['a'])} onApply={onApply} />);
    fireEvent.click(screen.getByText('בדיקה בשמיעה'));
    fireEvent.click(await screen.findByText('פתח בדיקה'));
    const frame = await screen.findByTitle('בדיקה בשמיעה');
    expect(frame.getAttribute('src')).toBe('http://127.0.0.1:3000/listen/r-t1/');
    // הודעה ממקור אחר — נדחית
    await act(async () => {
      window.dispatchEvent(new MessageEvent('message', { origin: 'https://evil.example', data: { type: 'listen-review-apply', review: 'r', text: 'x', corrections: [], gold: [], summary: { n: 0, rows: [] } } }));
    });
    expect(onApply).not.toHaveBeenCalled();
    await act(async () => {
      window.dispatchEvent(new MessageEvent('message', { origin: 'http://127.0.0.1:3000', data: {
        type: 'listen-review-apply', review: 'r-t1', text: 'אמר רבא.', gold: [],
        corrections: [{ original: 'גדירה', corrected: 'קדירה' }], summary: { n: 5, rows: [] } } }));
    });
    await waitFor(() => expect(onApply).toHaveBeenCalledWith('אמר רבא.', 'נבדק בשמיעה (5 הכרעות)'));
    expect(learn).toHaveBeenCalledWith([expect.objectContaining({ original: 'גדירה', corrected: 'קדירה', confidence: 0.3, category: 'word' })]);
    vi.unstubAllGlobals();
  });
});
