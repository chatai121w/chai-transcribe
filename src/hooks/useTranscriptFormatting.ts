import { useCallback, useMemo } from 'react';
import { useCloudPreferences } from '@/hooks/useCloudPreferences';
import { useOllama } from '@/hooks/useOllama';
import { editTranscriptCloud } from '@/utils/editTranscriptApi';
import {
  chooseTranscriptFormattingModel,
  keepsTranscriptLength,
  preservesTranscriptWords,
  requiresExactWordPreservation,
} from '@/lib/transcriptFormatting';

export type TranscriptFormattingAction = 'fix_errors' | 'split_paragraphs' | 'fix_and_split' | 'fix_torah_lesson';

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

  const run = useCallback(async (text: string, action: TranscriptFormattingAction, extra?: { secondText?: string }): Promise<string> => {
    const selectedModel = selected(action);
    const secondText = action === 'fix_torah_lesson' ? (extra?.secondText || '').trim() : '';
    // תמלול שני עובר רק דרך מסלול הענן (שמנתב מודלי קלוד לשרת המקומי). מנוע מקומי אחר אינו מכיר אותו.
    const useCloud = !!secondText || selectedModel.startsWith('cloud:') || (!ollama.isConnected && selectedModel === 'auto');
    let result: string;
    if (!useCloud && ollama.isConnected && ollama.models.length) {
      const model = selectedModel.startsWith('ollama:')
        ? selectedModel.slice('ollama:'.length)
        : chooseTranscriptFormattingModel(ollama.models);
      if (!model || !ollama.models.some((item) => item.name === model)) {
        throw new Error(`המנוע שנבחר אינו מותקן: ${model || selectedModel}`);
      }
      result = await ollama.editText({ text, action, model });
    } else {
      const model = selectedModel === 'auto' || selectedModel === 'cloud:auto'
        ? undefined
        : selectedModel.replace(/^cloud:/, '');
      result = await editTranscriptCloud({ text, action, model, ...(secondText ? { secondText } : {}) });
    }
    if (requiresExactWordPreservation(action) && !preservesTranscriptWords(text, result)) {
      throw new Error('התוצאה נפסלה כי המנוע שינה או השמיט מילים');
    }
    // תיקון שיבושים משנה מילים בכוונה, ולכן אין לדרוש ממנו מילים זהות. אבל
    // טקסט שהתקצר או התארך בהרבה מעיד על תשובה שנקטעה או על ניסוח מחדש —
    // ושניהם מורידים את הדיוק. במדידה זה היה ההבדל בין שיפור לנזק.
    if (action === 'fix_torah_lesson' && !keepsTranscriptLength(text, result)) {
      throw new Error('התוצאה נפסלה כי אורך הטקסט השתנה בהרבה — ייתכן שהתשובה נקטעה');
    }
    return result;
  }, [ollama, selected]);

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

  return { ...ollama, options, run, saveSelection, selected };
}
