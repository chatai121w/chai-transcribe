/**
 * "דיוק מרבי" בלחיצה אחת (03.12.2026): השיטה שנמדדה הכי טובה (94.01% על שיעורי המבחן),
 * בלי לעבור ידנית דרך "תמלל שוב":
 *   1. מתמלל את אותה הקלטה בעוד שני מנועים, בשרת המקומי (חינם, בכרטיס המסך), ושומר כל
 *      תמלול כגרסה — כמו "תמלל שוב".
 *   2. מתקן את הטקסט הנוכחי בקלוד, עם שני התמלולים כעדים (התיקון של "תיקון שיעור תורה").
 * המנועים הנוספים נבחרים כך שיהיו שונים מהמנוע שתמלל: המדויק, ומנוע שאומן או המהיר.
 */
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Loader2, Sparkles } from 'lucide-react';
import { toast } from '@/hooks/use-toast';
import { useLocalServer } from '@/hooks/useLocalServer';
import { useTrainedModels } from '@/hooks/useTrainedModels';
import { useTranscriptFormatting } from '@/hooks/useTranscriptFormatting';
import { withRunMark } from '@/lib/runReport';
import type { RetranscriptionResult } from '@/lib/retranscriptionRunner';
import { pickWitnessModels } from '@/lib/maxAccuracy';

interface Props {
  text: string;
  audioBlob: Blob | null;
  audioFileName?: string;
  currentEngine?: string | null;
  disabled?: boolean;
  /** שומר תמלול של מנוע נוסף כגרסה (כמו "תמלל שוב"). */
  saveEngineVersion: (result: RetranscriptionResult) => Promise<void>;
  onResult: (text: string, label: string) => void;
}

export function MaxAccuracyButton({ text, audioBlob, audioFileName, currentEngine, disabled = false, saveEngineVersion, onResult }: Props) {
  const localServer = useLocalServer();
  const formatter = useTranscriptFormatting();
  const trainedModels = useTrainedModels(localServer.isConnected);
  const [status, setStatus] = useState('');

  const run = async () => {
    if (!audioBlob || !text.trim()) return;
    const trained = trainedModels.filter((model) => !model.recommended).map((model) => model.value)
      .concat(trainedModels.filter((model) => model.recommended).map((model) => model.value));
    const engines = pickWitnessModels(currentEngine, trained);
    try {
      setStatus('בודק את שרת התמלול המקומי');
      if (!(await localServer.checkConnection())) throw new Error('שרת התמלול המקומי אינו מחובר. הפעל אותו ונסה שוב.');
      const file = new File([audioBlob], audioFileName || 'audio.mp3', { type: audioBlob.type || 'audio/mpeg' });
      const witnesses: string[] = [];
      for (const [index, model] of engines.entries()) {
        setStatus(`תמלול ${index + 1} מתוך ${engines.length}`);
        const result = await localServer.transcribeStream(file, model, 'he', (partial) => {
          setStatus(`תמלול ${index + 1} מתוך ${engines.length}: ${Math.round(partial.progress || 0)}%`);
        });
        if (!result.text.trim()) throw new Error(`התמלול במנוע ${model} חזר ריק`);
        witnesses.push(result.text);
        await saveEngineVersion({
          text: result.text,
          wordTimings: result.wordTimings,
          engine: 'local-server',
          engineLabel: withRunMark(`Local CUDA (${result.model || model})`, result.runReport),
          detectedLanguage: result.language,
          model: result.model || model,
        });
      }
      setStatus('מתקן בקלוד עם שלושה תמלולים');
      // אותה בחירת "חצי מחיר" של כפתור תיקון שיעור תורה (עיבוד לא דחוף, דקות עד שעה)
      let halfPrice = false;
      try { halfPrice = localStorage.getItem('torah-fix-half-price') === '1'; } catch { /* בלי אחסון: מחיר רגיל */ }
      if (halfPrice) setStatus('מתקן בקלוד בחצי מחיר (דקות עד שעה)');
      const fixed = await formatter.run(text, 'fix_torah_lesson', { secondText: witnesses[0], thirdText: witnesses[1], ...(halfPrice ? { batch: true } : {}) });
      const fallback = formatter.takeFallbackNote();
      onResult(fixed, fallback ? 'דיוק מרבי (דרך רגילה, קלוד לא זמין)' : 'דיוק מרבי: שלושה תמלולים ותיקון בקלוד');
      toast({ title: 'דיוק מרבי הושלם', description: 'שני התמלולים הנוספים והטקסט המתוקן נשמרו כגרסאות' });
    } catch (error) {
      toast({ title: 'דיוק מרבי נכשל', description: error instanceof Error ? error.message : 'שגיאה', variant: 'destructive' });
    } finally {
      setStatus('');
    }
  };

  return (
    <Button variant="default" size="sm" className="h-7 gap-1 text-xs" disabled={disabled || !!status || !audioBlob || !text.trim()}
      onClick={() => void run()}
      title={audioBlob
        ? 'מתמלל את אותה הקלטה בעוד שני מנועים (בכרטיס המסך, חינם), ומתקן בקלוד עם שלושת התמלולים — השיטה הכי מדויקת שנמדדה. כ-10 ₪ לשעת שיעור.'
        : 'צריך את קובץ ההקלטה בעורך כדי לתמלל אותו שוב'}>
      {status ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
      {status || 'דיוק מרבי'}
    </Button>
  );
}
