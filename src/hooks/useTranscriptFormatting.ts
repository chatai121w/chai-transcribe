import { useCallback, useMemo, useRef } from 'react';
import { useCloudPreferences } from '@/hooks/useCloudPreferences';
import { useOllama } from '@/hooks/useOllama';
import { editTranscriptCloud } from '@/utils/editTranscriptApi';
import { checkFormattingResult, chooseFormattingRoute, claudeUnavailable } from '@/lib/transcriptFormattingRoute';

export type TranscriptFormattingAction = 'fix_errors' | 'split_paragraphs' | 'fix_and_split' | 'fix_torah_lesson' | 'chapters_headings';

export function useTranscriptFormatting() {
  const ollama = useOllama();
  const { preferences, patchTabSettings } = useCloudPreferences();
  const selections = useMemo<Record<string, string>>(() => {
    try {
      const parsed = JSON.parse(preferences.tab_settings_json || '{}');
      return parsed.aiTaskModels && typeof parsed.aiTaskModels === 'object' ? parsed.aiTaskModels : {};
    } catch { return {}; }
  }, [preferences.tab_settings_json]);

  const selected = useCallback((action: TranscriptFormattingAction) => selections[action] || 'auto', [selections]);
  const saveSelection = useCallback((action: TranscriptFormattingAction, model: string) => {
    patchTabSettings({ aiTaskModels: { ...selections, [action]: model } });
  }, [patchTabSettings, selections]);

  // המקור היחיד לשליחת פעולות התיקון והפסקאות ולבדיקת התשובה: משמש את הכפתורים
  // המהירים בעורך, את ייצוא הוורד עם הפיסוק, את תיקון שיעור תורה ואת לוח הפעולות.
  // הבחירה לאן לשלוח והבדיקה עצמן נמצאות בחישוב נפרד (transcriptFormattingRoute).
  const lastFallback = useRef<string>('');
  const send = useCallback(async (text: string, action: TranscriptFormattingAction, extra: { secondText?: string; thirdText?: string; batch?: boolean } | undefined, plainAuto: boolean): Promise<string> => {
    // תמלול שני עובר רק דרך מסלול הענן (שמנתב מודלי קלוד לשרת המקומי). מנוע מקומי אחר אינו מכיר אותו.
    const route = chooseFormattingRoute({
      action,
      selectedModel: selected(action),
      secondText: plainAuto ? undefined : extra?.secondText,
      thirdText: plainAuto ? undefined : extra?.thirdText,
      isConnected: ollama.isConnected,
      models: ollama.models,
      plainAuto,
    });
    const result = route.kind === 'local'
      ? await ollama.editText({ text, action, model: route.model })
      : await editTranscriptCloud({ text, action, model: route.model, ...(route.secondText ? { secondText: route.secondText } : {}), ...(route.thirdText ? { thirdText: route.thirdText } : {}), ...(extra?.batch && !plainAuto ? { batch: true } : {}) });
    checkFormattingResult(action, text, result);
    return result;
  }, [ollama, selected]);

  /** כשהתיקון האוטומטי בקלוד לא זמין ועבר לדרך הרגילה — כאן נשמרת הסיבה, כדי שהמסך יציג אותה. */
  const run = useCallback(async (text: string, action: TranscriptFormattingAction, extra?: { secondText?: string; thirdText?: string; batch?: boolean }): Promise<string> => {
    const bestByDefault = action === 'fix_torah_lesson' && selected(action) === 'auto';
    try {
      return await send(text, action, extra, false);
    } catch (error) {
      // רק כשקלוד עצמו אינו זמין חוזרים לדרך הקודמת; תשובה פגומה או שגיאה אחרת עולות כמו שהן.
      if (!bestByDefault || !claudeUnavailable(error)) throw error;
      const result = await send(text, action, undefined, true);
      lastFallback.current = error instanceof Error ? error.message : String(error);
      return result;
    }
  }, [send, selected]);
  const takeFallbackNote = useCallback(() => {
    const note = lastFallback.current;
    lastFallback.current = '';
    return note;
  }, []);

  const options = useMemo(() => [
    { value: 'auto', label: 'מומלץ אוטומטית' },
    { value: 'cloud:auto', label: 'ענן אוטומטי' },
    { value: 'cloud:gemini-2.5-flash', label: 'Gemini 2.5 Flash' },
    { value: 'cloud:gemini-2.5-pro', label: 'Gemini 2.5 Pro' },
    // מודלי קלוד רצים דרך שרת התמלול המקומי (ראה claudeLocal.ts), לא דרך הענן.
    // המספר: שיעור השגיאה שנמדד על שיעורי תורה אחרי תיקון (לפני: 19.8%).
    { value: 'cloud:claude-fable-5-2', label: 'קלוד Fable 5.2 — הטוב ביותר לשיעורי תורה, שגיאה 7.5% (שרת מקומי)' },
    { value: 'cloud:claude-opus-5-5', label: 'קלוד Opus 5.5 — חזק, שגיאה 10.2% (שרת מקומי)' },
    { value: 'cloud:claude-sonnet-5-5', label: 'קלוד Sonnet 5.5 — בינוני, שגיאה 13.5% (שרת מקומי)' },
    { value: 'cloud:claude-haiku-5-5', label: 'קלוד Haiku 5.5 — זול ומהיר, שגיאה 16.6% (שרת מקומי)' },
    ...ollama.models
      .filter((model) => !/embedding|translate/i.test(model.name))
      .map((model) => ({ value: `ollama:${model.name}`, label: model.name })),
  ], [ollama.models]);

  return { ...ollama, options, run, saveSelection, selected, takeFallbackNote };
}
