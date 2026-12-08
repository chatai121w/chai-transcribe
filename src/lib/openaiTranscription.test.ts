import { describe, expect, it, vi } from 'vitest';
import {
  OPENAI_LEGACY_MODEL,
  OPENAI_SUCCESSOR_MODEL,
  buildOpenAiTranscriptionForm,
  isRetiredModelError,
  postOpenAiTranscription,
  readOpenAiTranscriptionText,
  type OpenAiTranscriptionOptions,
} from './openaiTranscription';

const retiredBody = JSON.stringify({
  error: {
    message: 'The model `whisper-1` does not exist or you do not have access to it.',
    type: 'invalid_request_error',
    code: 'model_not_found',
  },
});

const textOptions: OpenAiTranscriptionOptions = { language: 'he', legacyResponseFormat: 'text' };
const wordOptions: OpenAiTranscriptionOptions = {
  language: 'he',
  legacyResponseFormat: 'verbose_json',
  timestampGranularities: ['segment', 'word'],
};

function audio() {
  return new Blob(['abc'], { type: 'audio/mpeg' });
}

function formEntries(form: FormData) {
  return [...form.entries()].filter(([key]) => key !== 'file').map(([key, value]) => [key, String(value)]);
}

describe('isRetiredModelError', () => {
  it('recognizes the documented model_not_found error', () => {
    expect(isRetiredModelError(404, retiredBody)).toBe(true);
  });

  it('recognizes a deprecation message without a code', () => {
    expect(isRetiredModelError(400, JSON.stringify({ error: { message: 'This model has been deprecated.' } }))).toBe(true);
    expect(isRetiredModelError(410, 'The model whisper-1 is no longer available')).toBe(true);
  });

  it('does not treat other failures as a retired model', () => {
    expect(isRetiredModelError(429, retiredBody)).toBe(false);
    expect(isRetiredModelError(401, retiredBody)).toBe(false);
    expect(isRetiredModelError(500, retiredBody)).toBe(false);
    expect(isRetiredModelError(400, JSON.stringify({ error: { message: 'Invalid file format. Supported formats: mp3, wav' } }))).toBe(false);
    expect(isRetiredModelError(400, '')).toBe(false);
  });
});

describe('buildOpenAiTranscriptionForm', () => {
  it('keeps the exact whisper-1 request the system sends today', () => {
    expect(formEntries(buildOpenAiTranscriptionForm(OPENAI_LEGACY_MODEL, audio(), 'a.mp3', wordOptions))).toEqual([
      ['model', 'whisper-1'],
      ['language', 'he'],
      ['response_format', 'verbose_json'],
      ['timestamp_granularities[]', 'segment'],
      ['timestamp_granularities[]', 'word'],
    ]);
    expect(formEntries(buildOpenAiTranscriptionForm(OPENAI_LEGACY_MODEL, audio(), 'a.mp3', textOptions))).toEqual([
      ['model', 'whisper-1'],
      ['language', 'he'],
      ['response_format', 'text'],
    ]);
  });

  it('sends gpt-transcribe a languages list and json, without timestamps', () => {
    expect(formEntries(buildOpenAiTranscriptionForm(OPENAI_SUCCESSOR_MODEL, audio(), 'a.mp3', wordOptions))).toEqual([
      ['model', 'gpt-transcribe'],
      ['languages[]', 'he'],
      ['response_format', 'json'],
    ]);
  });

  it('omits the language hint for auto', () => {
    const entries = formEntries(buildOpenAiTranscriptionForm(OPENAI_LEGACY_MODEL, audio(), 'a.mp3', { ...textOptions, language: 'auto' }));
    expect(entries.map(([key]) => key)).not.toContain('language');
    const successor = formEntries(buildOpenAiTranscriptionForm(OPENAI_SUCCESSOR_MODEL, audio(), 'a.mp3', { ...textOptions, language: 'auto' }));
    expect(successor.map(([key]) => key)).not.toContain('languages[]');
  });
});

describe('postOpenAiTranscription', () => {
  it('uses only whisper-1 while it works', async () => {
    const fetchFn = vi.fn(async () => new Response('שלום עולם', { status: 200 }));
    const attempt = await postOpenAiTranscription(fetchFn, 'k', audio(), 'a.mp3', textOptions, true);
    expect(fetchFn).toHaveBeenCalledTimes(1);
    expect(attempt.model).toBe(OPENAI_LEGACY_MODEL);
    expect(attempt.legacyRetired).toBe(false);
    expect(await readOpenAiTranscriptionText(attempt, textOptions)).toBe('שלום עולם');
  });

  it('moves to gpt-transcribe once whisper-1 is gone', async () => {
    const fetchFn = vi.fn(async (_url: string, init: { body: FormData; headers: Record<string, string> }) => (
      init.body.get('model') === 'whisper-1'
        ? new Response(retiredBody, { status: 404 })
        : new Response(JSON.stringify({ text: 'שלום עולם' }), { status: 200 })
    ));
    const attempt = await postOpenAiTranscription(fetchFn, 'k', audio(), 'a.mp3', textOptions, true);
    expect(fetchFn).toHaveBeenCalledTimes(2);
    expect(fetchFn.mock.calls[1][1].body.get('model')).toBe('gpt-transcribe');
    expect(fetchFn.mock.calls[1][1].headers).toEqual({ Authorization: 'Bearer k' });
    expect(attempt.model).toBe(OPENAI_SUCCESSOR_MODEL);
    expect(attempt.legacyRetired).toBe(true);
    expect(await readOpenAiTranscriptionText(attempt, textOptions)).toBe('שלום עולם');
  });

  it('does not move when timestamps are required, and reports the retirement', async () => {
    const fetchFn = vi.fn(async () => new Response(retiredBody, { status: 404 }));
    const attempt = await postOpenAiTranscription(fetchFn, 'k', audio(), 'a.mp3', wordOptions, false);
    expect(fetchFn).toHaveBeenCalledTimes(1);
    expect(attempt.legacyRetired).toBe(true);
    expect(attempt.response.ok).toBe(false);
    expect(await attempt.response.text()).toBe(retiredBody);
  });

  it('keeps every other failure as it is today, so key rotation still works', async () => {
    const fetchFn = vi.fn(async () => new Response('rate limited', { status: 429, headers: { 'retry-after': '7' } }));
    const attempt = await postOpenAiTranscription(fetchFn, 'k', audio(), 'a.mp3', textOptions, true);
    expect(fetchFn).toHaveBeenCalledTimes(1);
    expect(attempt.model).toBe(OPENAI_LEGACY_MODEL);
    expect(attempt.legacyRetired).toBe(false);
    expect(attempt.response.status).toBe(429);
    expect(attempt.response.headers.get('retry-after')).toBe('7');
    expect(await attempt.response.text()).toBe('rate limited');
  });
});
