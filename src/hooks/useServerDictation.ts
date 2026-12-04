/**
 * דיבור במקום הקלדה, דרך שרת התמלול (04.12.2026): השרת מקליט מהמיקרופון של המחשב (הדפדפן
 * הפנימי של קלוד חוסם מיקרופון), מציג מילים חיות בזמן הדיבור, ובסיום מתמלל במנוע המדויק.
 * משותף לחלון העוזר ולהערות במצב הסימון.
 */
import { useEffect, useState } from 'react';
import { assistantCall } from '@/lib/assistantApi';

export type DictationState = 'idle' | 'recording' | 'transcribing';

interface Options {
  /** הטקסט הסופי בסיום. */
  onText: (text: string) => void;
  /** הודעה למשתמש (שגיאה או אזהרה). */
  onMessage: (message: string) => void;
}

export function useServerDictation({ onText, onMessage }: Options) {
  const [state, setState] = useState<DictationState>('idle');
  const [level, setLevel] = useState(0);
  const [partial, setPartial] = useState('');

  // בזמן הקלטה: עוצמת הקול והמילים החיות מהשרת, חמש פעמים בשנייה
  useEffect(() => {
    if (state !== 'recording') { setLevel(0); if (state === 'idle') setPartial(''); return; }
    const timer = window.setInterval(async () => {
      try {
        const status = await assistantCall('/assistant/record');
        setLevel(status.level || 0);
        if (typeof status.partial === 'string') setPartial(status.partial);
      } catch { /* נמשיך */ }
    }, 200);
    return () => window.clearInterval(timer);
  }, [state]);

  const toggle = async () => {
    onMessage('');
    if (state === 'idle') {
      try {
        await assistantCall('/assistant/record', { method: 'POST', body: JSON.stringify({ action: 'start' }) });
        setState('recording');
      } catch (failure) {
        onMessage(failure instanceof Error ? failure.message : 'לא ניתן להתחיל הקלטה');
      }
      return;
    }
    if (state !== 'recording') return;
    setState('transcribing');
    try {
      const result = await assistantCall('/assistant/record', { method: 'POST', body: JSON.stringify({ action: 'stop' }) });
      const text = String(result.text || '').trim();
      if (text) onText(text);
      else onMessage('לא נשמע דיבור. נסה שוב, קרוב יותר למיקרופון.');
      if (result.draft) onMessage('התמלול המדויק לא הצליח, ונכנסה הטיוטה החיה. כדאי לעבור עליה לפני שליחה.');
    } catch (failure) {
      onMessage(failure instanceof Error ? failure.message : 'התמלול נכשל');
    } finally {
      setState('idle');
    }
  };

  return { state, level, partial, toggle };
}
