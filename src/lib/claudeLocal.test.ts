/**
 * בדיקות לניתוב מודלי קלוד דרך השרת המקומי.
 *
 * הדבר החשוב ביותר שנבדק: בקשה למודל של קלוד לעולם אינה מגיעה לענן של האתר.
 * הענן מחליף בשקט כל מודל שאינו של גוגל במודל של גוגל, ולכן מי שבחר קלוד היה
 * מקבל מודל אחר בלי לדעת.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

const fetchLocalServer = vi.fn();
const rpc = vi.fn();
const invoke = vi.fn();

vi.mock('@/lib/serverConfig', () => ({
  fetchLocalServer: (...args: unknown[]) => fetchLocalServer(...args),
  getServerUrl: () => 'http://127.0.0.1:3000',
}));
vi.mock('@/lib/keyCrypto', () => ({ getApiKey: () => '' }));
vi.mock('@/integrations/supabase/client', () => ({
  supabase: { rpc: (...args: unknown[]) => rpc(...args), functions: { invoke: (...args: unknown[]) => invoke(...args) } },
}));
vi.mock('sonner', () => ({ toast: { warning: vi.fn(), error: vi.fn(), info: vi.fn(), success: vi.fn() } }));

import { ACTION_PROMPTS } from '@/lib/prompts';
import { editTranscriptCloud } from '@/utils/editTranscriptApi';
import { claudeModelId, claudeSystemPrompt, claudeUsesChunks, editWithLocalClaude, isClaudeModel } from './claudeLocal';

const ok = (body: unknown) => ({ ok: true, status: 200, json: async () => body });
const sentBody = () => JSON.parse(fetchLocalServer.mock.calls[0][1].body);

beforeEach(() => {
  fetchLocalServer.mockReset();
  rpc.mockReset();
  invoke.mockReset();
  localStorage.clear();
});

describe('זיהוי מודל של קלוד', () => {
  it('מזהה בכל צורות הכתיבה שבאתר', () => {
    for (const name of ['claude-opus-5-5', 'cloud:claude-fable-5-2', 'anthropic/claude-haiku-5-5']) {
      expect(isClaudeModel(name)).toBe(true);
    }
  });

  it('אינו מזהה מודלים אחרים', () => {
    for (const name of ['gemini-2.5-flash', 'google/gemini-2.5-pro', 'gpt-5', 'ollama:gemma3:4b', '', undefined, null]) {
      expect(isClaudeModel(name)).toBe(false);
    }
  });

  it('מנקה את הקידומות לשם שהשרת מכיר', () => {
    expect(claudeModelId('cloud:claude-fable-5-2')).toBe('claude-fable-5-2');
    expect(claudeModelId('anthropic/claude-opus-5-5')).toBe('claude-opus-5-5');
  });
});

describe('ההנחיה שנשלחת', () => {
  it('לתיקון שיעור תורה — בדיוק הנוסח שנמדד, בלי שום תוספת', () => {
    localStorage.setItem('hebrew_only_output_enabled', 'true');   // גם כשהשומר על עברית דלוק
    expect(claudeSystemPrompt({ action: 'fix_torah_lesson' })).toBe(ACTION_PROMPTS.fix_torah_lesson);
  });

  it('לפעולה רגילה — ההנחיה של הפעולה, עם בקשה להחזיר רק את הטקסט', () => {
    const prompt = claudeSystemPrompt({ action: 'summarize' });
    expect(prompt).toContain(ACTION_PROMPTS.summarize);
    expect(prompt).toContain('ללא הסברים');
  });

  it('להנחיה אישית — ההנחיה של המשתמש', () => {
    expect(claudeSystemPrompt({ action: 'custom', customPrompt: 'כתוב בחרוזים' })).toContain('כתוב בחרוזים');
  });

  it('רק תיקון שיעור תורה נחתך לקטעים', () => {
    expect(claudeUsesChunks('fix_torah_lesson')).toBe(true);
    for (const action of ['summarize', 'improve', 'split_paragraphs', 'custom']) {
      expect(claudeUsesChunks(action)).toBe(false);
    }
  });
});

describe('ניתוב בקשת העריכה', () => {
  it('מודל של קלוד הולך לשרת המקומי, ולא לענן', async () => {
    fetchLocalServer.mockResolvedValue(ok({ text: 'אמר הברייתא', truncated: 0, dollars: 0.01 }));

    const result = await editTranscriptCloud({ text: 'אמר אברייסה', action: 'fix_torah_lesson', model: 'claude-fable-5-2' });

    expect(result).toBe('אמר הברייתא');
    expect(fetchLocalServer.mock.calls[0][0]).toBe('http://127.0.0.1:3000/claude-edit');
    expect(sentBody()).toEqual({
      text: 'אמר אברייסה',
      system: ACTION_PROMPTS.fix_torah_lesson,
      model: 'claude-fable-5-2',
      chunked: true,
    });
    expect(rpc).not.toHaveBeenCalled();
    expect(invoke).not.toHaveBeenCalled();
  });

  it('כשהשרת המקומי כבוי — הודעה ברורה, ולא נפילה שקטה למודל אחר בענן', async () => {
    fetchLocalServer.mockRejectedValue(new TypeError('Failed to fetch'));

    await expect(editTranscriptCloud({ text: 'טקסט', action: 'fix_torah_lesson', model: 'cloud:claude-opus-5-5' }))
      .rejects.toThrow(/שרת התמלול המקומי/);
    expect(rpc).not.toHaveBeenCalled();
    expect(invoke).not.toHaveBeenCalled();
  });

  it('שגיאה מהשרת מוצגת למשתמש כלשונה', async () => {
    fetchLocalServer.mockResolvedValue({ ok: false, status: 503, json: async () => ({ error: 'אין מפתח גישה לקלוד במחשב' }) });

    await expect(editTranscriptCloud({ text: 'טקסט', action: 'improve', model: 'anthropic/claude-haiku-5-5' }))
      .rejects.toThrow('אין מפתח גישה לקלוד במחשב');
    expect(rpc).not.toHaveBeenCalled();
  });

  it('שרת בגרסה ישנה מזוהה, והמשתמש מתבקש להפעיל אותו מחדש', async () => {
    fetchLocalServer.mockResolvedValue({ ok: false, status: 404, json: async () => ({}) });

    await expect(editTranscriptCloud({ text: 'טקסט', action: 'improve', model: 'claude-opus-5-5' }))
      .rejects.toThrow(/גרסה ישנה/);
  });

  it('מודל של גוגל ממשיך לענן כרגיל, ואינו נוגע בשרת המקומי', async () => {
    rpc.mockReturnValue(Promise.resolve({ data: { text: 'תוצאה מהענן' }, error: null }));

    const result = await editTranscriptCloud({ text: 'טקסט', action: 'fix_errors', model: 'gemini-2.5-flash' });

    expect(result).toBe('תוצאה מהענן');
    expect(fetchLocalServer).not.toHaveBeenCalled();
  });
});

describe('תמלול שני כעד נוסף (דיוק מרבי)', () => {
  it('עם תמלול שני נשלחים הנוסח שנמדד לשני תמלולים והתמלול עצמו', async () => {
    fetchLocalServer.mockResolvedValue(ok({ text: 'אמר רבי אליעזר', truncated: 0, dollars: 0.01 }));

    await editTranscriptCloud({ text: 'אמר רבי אלעזר', action: 'fix_torah_lesson', model: 'claude-fable-5-2', secondText: ' אמר רבי אליעזר ' });

    expect(sentBody()).toEqual({
      text: 'אמר רבי אלעזר',
      system: ACTION_PROMPTS.fix_torah_lesson_witness,
      model: 'claude-fable-5-2',
      chunked: true,
      second_text: 'אמר רבי אליעזר',
    });
  });

  it('תמלול שני ריק אינו משנה דבר: אותה בקשה שנמדדה, בלי שדה נוסף', async () => {
    fetchLocalServer.mockResolvedValue(ok({ text: 'אמר הברייתא', truncated: 0, dollars: 0.01 }));

    await editTranscriptCloud({ text: 'אמר אברייסה', action: 'fix_torah_lesson', model: 'claude-fable-5-2', secondText: '   ' });

    expect(sentBody()).toEqual({ text: 'אמר אברייסה', system: ACTION_PROMPTS.fix_torah_lesson, model: 'claude-fable-5-2', chunked: true });
  });

  it('בפעולה אחרת התמלול השני אינו נשלח, כי הוא נמדד רק בתיקון שיעור תורה', async () => {
    fetchLocalServer.mockResolvedValue(ok({ text: 'טקסט', truncated: 0, dollars: 0.01 }));

    await editWithLocalClaude({ text: 'טקסט', action: 'grammar', model: 'claude-fable-5-2', secondText: 'טקסט אחר' });

    expect(sentBody().second_text).toBeUndefined();
    expect(sentBody().system).not.toBe(ACTION_PROMPTS.fix_torah_lesson_witness);
  });

  it('עם מודל שאינו קלוד הבקשה נעצרת בהודעה ברורה, ושום דבר לא נשלח', async () => {
    await expect(editTranscriptCloud({ text: 'טקסט', action: 'fix_torah_lesson', model: 'gemini-2.5-flash', secondText: 'טקסט אחר' }))
      .rejects.toThrow(/דיוק מרבי/);
    expect(fetchLocalServer).not.toHaveBeenCalled();
    expect(rpc).not.toHaveBeenCalled();
    expect(invoke).not.toHaveBeenCalled();
  });

  it('עם שני תמלולים נוספים נשלחים שניהם והנוסח לשלושה תמלולים', async () => {
    fetchLocalServer.mockResolvedValue(ok({ text: 'אמר רבי אליעזר', truncated: 0, dollars: 0.01 }));

    await editTranscriptCloud({ text: 'אמר רבי אלעזר', action: 'fix_torah_lesson', model: 'claude-fable-5-2', secondText: 'אמר רבי אליעזר', thirdText: ' אמר ר אליעזר ' });

    expect(sentBody()).toEqual({
      text: 'אמר רבי אלעזר',
      system: ACTION_PROMPTS.fix_torah_lesson_witness3,
      model: 'claude-fable-5-2',
      chunked: true,
      second_text: 'אמר רבי אליעזר',
      third_text: 'אמר ר אליעזר',
    });
    expect(ACTION_PROMPTS.fix_torah_lesson_witness3).toContain('<third_transcript>');
  });

  it('תמלול שלישי בלי שני אינו נשלח, והבקשה נשארת זו שנמדדה', async () => {
    fetchLocalServer.mockResolvedValue(ok({ text: 'טקסט', truncated: 0, dollars: 0.01 }));

    await editTranscriptCloud({ text: 'טקסט', action: 'fix_torah_lesson', model: 'claude-fable-5-2', thirdText: 'טקסט אחר' });

    expect(sentBody()).toEqual({ text: 'טקסט', system: ACTION_PROMPTS.fix_torah_lesson, model: 'claude-fable-5-2', chunked: true });
  });

  it('הנוסח לשני תמלולים מסביר את שני הסימונים שהשרת שולח', () => {
    expect(ACTION_PROMPTS.fix_torah_lesson_witness).toContain('<main_transcript>');
    expect(ACTION_PROMPTS.fix_torah_lesson_witness).toContain('<second_transcript>');
    expect(ACTION_PROMPTS.fix_torah_lesson).not.toContain('<second_transcript>');
  });
});

describe('חצי מחיר: עיבוד לא דחוף ברקע', () => {
  it('שולח batch, מחכה לעבודה עד שהיא מסתיימת, ומוחק את הזיכרון שלה', async () => {
    const { pendingJobKey, waitForClaudeJob } = await import('./claudeLocal');
    const job = 'a'.repeat(32);
    fetchLocalServer
      .mockResolvedValueOnce({ ok: true, status: 202, json: async () => ({ job, status: 'running' }) })
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ status: 'running' }) })
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ status: 'done', text: 'מתוקן', dollars: 0.5, truncated: 0 }) });
    vi.useFakeTimers();
    const promise = editWithLocalClaude({ text: 'אמר אברייסה', action: 'fix_torah_lesson', model: 'claude-fable-5-2', batch: true });
    await vi.runAllTimersAsync();
    const result = await promise;
    vi.useRealTimers();
    expect(sentBody().batch).toBe(true);
    expect(fetchLocalServer.mock.calls[1][0]).toBe(`http://127.0.0.1:3000/claude-edit/job/${job}`);
    expect(result).toEqual({ text: 'מתוקן', truncated: 0, dollars: 0.5 });
    expect(localStorage.getItem(pendingJobKey('אמר אברייסה'))).toBeNull();
    expect(typeof waitForClaudeJob).toBe('function');
  });

  it('עבודה שנכשלה מחזירה שגיאה ברורה', async () => {
    const { waitForClaudeJob } = await import('./claudeLocal');
    fetchLocalServer.mockResolvedValueOnce({ ok: false, status: 404, json: async () => ({ status: 'missing', error: 'העבודה לא נמצאה' }) });
    await expect(waitForClaudeJob('b'.repeat(32), 'טקסט', undefined, async () => {})).rejects.toThrow('העבודה לא נמצאה');
  });

  it('בלי batch לא נשלח שדה batch', async () => {
    fetchLocalServer.mockResolvedValue({ ok: true, status: 200, json: async () => ({ text: 'x', truncated: 0, dollars: 0 }) });
    await editWithLocalClaude({ text: 'אמר', action: 'fix_torah_lesson', model: 'claude-fable-5-2' });
    expect(sentBody().batch).toBeUndefined();
  });
});

describe('פיסוק וחלוקה לפסקאות אינם משנים מילים', () => {
  it('מילה שמודל הענן שינה בזמן הפיסוק חוזרת למקור, והפיסוק נשמר', async () => {
    rpc.mockReturnValue(Promise.resolve({ data: { text: 'אומר רבי יוחנן: מאי טעמא?' }, error: null }));
    const result = await editTranscriptCloud({ text: 'אמר רבי יוחנן מאי טעמא', action: 'punctuation', model: 'gemini-2.5-flash' });
    expect(result).toBe('אמר רבי יוחנן: מאי טעמא?');
  });

  it('גם בחלוקה לפסקאות דרך קלוד', async () => {
    fetchLocalServer.mockResolvedValue(ok({ text: 'זה סוף הנושא.\n\nועכשיו נושאים שניים.', truncated: 0, dollars: 0 }));
    const result = await editTranscriptCloud({ text: 'זה סוף הנושא ועכשיו נושא שני', action: 'paragraphs', model: 'claude-opus-5-5' });
    expect(result).toBe('זה סוף הנושא.\n\nועכשיו נושא שני.');
  });

  it('פעולה שמותר לה לשנות מילים אינה נעולה', async () => {
    rpc.mockReturnValue(Promise.resolve({ data: { text: 'אמר רבי יוחנן' }, error: null }));
    const result = await editTranscriptCloud({ text: 'אמר רבי יוחנא', action: 'fix_errors', model: 'gemini-2.5-flash' });
    expect(result).toBe('אמר רבי יוחנן');
  });
});
