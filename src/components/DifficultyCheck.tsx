/**
 * כפתור "בדוק קושי" לעורך (03.12.2026): מתמלל את 3 הדקות הראשונות במנוע המהיר (חינם, שניות),
 * משווה לתחילת הטקסט שבעורך, וממליץ: שיעור קשה ← "דיוק מרבי"; שיעור קל ← המנוע מספיק.
 * הסף והשיטה נמדדו על 38 שיעורי מבחן (src/lib/difficulty.ts).
 */
import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Gauge, Loader2 } from 'lucide-react';
import { toast } from '@/hooks/use-toast';
import { useLocalServer } from '@/hooks/useLocalServer';
import { extractAudioSegment, probeAudioDurationSec } from '@/lib/audioSegment';
import { CHECK_SECONDS, isHardLesson, startDisagreement } from '@/lib/difficulty';

const FAST = 'ivrit-ai/whisper-large-v3-turbo-ct2';
const PRECISE = 'ivrit-ai/whisper-large-v3-ct2';

interface Props {
  text: string;
  audioBlob: Blob | null;
  audioFileName?: string;
  currentEngine?: string | null;
}

export function DifficultyCheck({ text, audioBlob, audioFileName, currentEngine }: Props) {
  const localServer = useLocalServer();
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<number | null>(null);

  const run = async () => {
    if (!audioBlob || !text.trim()) return;
    setRunning(true);
    try {
      if (!(await localServer.checkConnection())) throw new Error('שרת התמלול המקומי אינו מחובר');
      const file = new File([audioBlob], audioFileName || 'audio.mp3', { type: audioBlob.type || 'audio/mpeg' });
      const duration = await probeAudioDurationSec(file);
      const head = duration > CHECK_SECONDS + 5 ? await extractAudioSegment(file, 0, CHECK_SECONDS) : file;
      // ההשוואה נמדדה מול המנוע המהיר; אם הטקסט עצמו מהמהיר — משווים למדויק
      const engine = (currentEngine || '').includes(FAST) ? PRECISE : FAST;
      const check = await localServer.transcribeStream(head, engine, 'he');
      const value = startDisagreement(text, check.text);
      if (value == null) throw new Error('תחילת ההקלטה קצרה מדי כדי להחליט');
      setResult(value);
    } catch (error) {
      toast({ title: 'בדיקת הקושי נכשלה', description: error instanceof Error ? error.message : 'שגיאה', variant: 'destructive' });
    } finally {
      setRunning(false);
    }
  };

  if (result != null) {
    const hard = isHardLesson(result);
    return (
      <Badge className={hard ? 'bg-amber-500 text-white' : 'bg-emerald-600 text-white'}
        title={`מחלוקת של ${result}% בין שני מנועים בתחילת השיעור. מעל 8% — המנוע לבדו טועה בדרך כלל ביותר מ-10% מהמילים.`}>
        {hard ? `שיעור קשה (${result}%) — מומלץ "דיוק מרבי"` : `שיעור קל (${result}%) — המנוע מספיק`}
      </Badge>
    );
  }
  return (
    <Button variant="outline" size="sm" className="h-7 gap-1 text-xs" disabled={running || !audioBlob || !text.trim()}
      onClick={() => void run()}
      title="מתמלל את 3 הדקות הראשונות במנוע שני (חינם, שניות) ובודק כמה הם חלוקים — וממליץ אם כדאי דיוק מרבי בתשלום">
      {running ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Gauge className="h-3.5 w-3.5" />}
      בדוק קושי
    </Button>
  );
}
