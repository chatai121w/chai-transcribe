/**
 * כפתור "בדוק קושי" לעורך (03.12.2026): מתמלל את 3 הדקות הראשונות במנוע המהיר (חינם, שניות),
 * משווה לתחילת הטקסט שבעורך, וממליץ: שיעור קשה ← "דיוק מרבי"; שיעור קל ← המנוע מספיק.
 * הסף והשיטה נמדדו על 38 שיעורי מבחן (src/lib/difficulty.ts).
 *
 * בדיקה אוטומטית (03.12.2026): בתמלול חדש הבדיקה רצה מעצמה, פעם אחת — רק כשתחילת הטקסט היא
 * עדיין הפלט המקורי של המנוע ושרת התמלול פנוי. התוצאה נשמרת בדפדפן, ומוצגת מיד בפתיחה הבאה.
 * אפשר לכבות בתיבה "אוטומטית".
 */
import { useEffect, useRef, useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Gauge, Loader2 } from 'lucide-react';
import { toast } from '@/hooks/use-toast';
import { useLocalServer } from '@/hooks/useLocalServer';
import { extractAudioSegment, probeAudioDurationSec } from '@/lib/audioSegment';
import { CHECK_SECONDS, difficultyKey, isHardLesson, startDisagreement, startUnchanged } from '@/lib/difficulty';
import { fetchLocalServer, getServerUrl } from '@/lib/serverConfig';

const FAST = 'ivrit-ai/whisper-large-v3-turbo-ct2';
const PRECISE = 'ivrit-ai/whisper-large-v3-ct2';
const AUTO_KEY = 'difficulty-auto';
/** המתנה אחרי פתיחת העורך, כדי לא להתחרות בטעינת הדף ובטעינת ההקלטה. */
const AUTO_DELAY_MS = 4000;

interface Props {
  text: string;
  audioBlob: Blob | null;
  audioFileName?: string;
  currentEngine?: string | null;
  /** הפלט המקורי של המנוע. בלעדיו אין בדיקה אוטומטית. */
  originalText?: string | null;
}

function readSaved(key: string): number | null {
  try {
    const value = localStorage.getItem(key);
    return value == null ? null : Number(value);
  } catch { return null; }
}

/** האם השרת מחובר ופנוי (לא מתמלל ולא טוען מנוע). נקרא ישירות, כדי לא להסתמך על מצב ישן. */
async function serverIsFree(): Promise<boolean> {
  try {
    const response = await fetchLocalServer(`${getServerUrl()}/health`, { signal: AbortSignal.timeout(3000) });
    if (!response.ok) return false;
    const status = await response.json() as { transcribe_active?: boolean; model_loading?: boolean };
    return !status.transcribe_active && !status.model_loading;
  } catch { return false; }
}

function autoEnabled(): boolean {
  try { return localStorage.getItem(AUTO_KEY) !== '0'; } catch { return true; }
}

export function DifficultyCheck({ text, audioBlob, audioFileName, currentEngine, originalText }: Props) {
  const localServer = useLocalServer();
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<number | null>(null);
  const [auto, setAuto] = useState(autoEnabled);
  const tried = useRef(new Set<string>());
  const key = audioBlob && text.trim() ? difficultyKey(text, audioBlob.size) : '';

  // תוצאה שכבר נמדדה לאותו תמלול ולאותה הקלטה — מוצגת מיד
  useEffect(() => {
    setResult(key ? readSaved(key) : null);
  }, [key]);

  const run = async (automatic: boolean) => {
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
      try { localStorage.setItem(difficultyKey(text, audioBlob.size), String(value)); } catch { /* בלי אחסון: רק לפעם הזאת */ }
    } catch (error) {
      // בבדיקה אוטומטית שנכשלה לא מטרידים בהודעה: הכפתור נשאר, ואפשר ללחוץ ידנית
      if (!automatic) {
        toast({ title: 'בדיקת הקושי נכשלה', description: error instanceof Error ? error.message : 'שגיאה', variant: 'destructive' });
      }
    } finally {
      setRunning(false);
    }
  };

  // בדיקה אוטומטית: פעם אחת לכל תמלול, רק על פלט מקורי של המנוע, ורק כשהשרת פנוי
  useEffect(() => {
    if (!auto || !key || running || result != null || tried.current.has(key)) return;
    if (readSaved(key) != null || !startUnchanged(text, originalText)) return;
    const timer = window.setTimeout(async () => {
      if (tried.current.has(key)) return;
      tried.current.add(key);
      if (!(await serverIsFree())) return;   // שרת כבוי, או באמצע תמלול — לא מתחרים בו
      void run(true);
    }, AUTO_DELAY_MS);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- רץ לפי התמלול, לא לפי כל הקלדה
  }, [auto, key, originalText]);

  const toggleAuto = (checked: boolean) => {
    setAuto(checked);
    try { localStorage.setItem(AUTO_KEY, checked ? '1' : '0'); } catch { /* בלי אחסון */ }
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
    <span className="inline-flex items-center gap-1">
      <Button variant="outline" size="sm" className="h-7 gap-1 text-xs" disabled={running || !audioBlob || !text.trim()}
        onClick={() => void run(false)}
        title="מתמלל את 3 הדקות הראשונות במנוע שני (חינם, שניות) ובודק כמה הם חלוקים — וממליץ אם כדאי דיוק מרבי בתשלום">
        {running ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Gauge className="h-3.5 w-3.5" />}
        {running ? 'בודק קושי…' : 'בדוק קושי'}
      </Button>
      <label className="inline-flex items-center gap-1 text-[11px] text-muted-foreground cursor-pointer"
        title="בתמלול חדש, הבדיקה רצה מעצמה פעם אחת כשהשרת פנוי (חינם, שניות)">
        <input type="checkbox" className="h-3 w-3" checked={auto} onChange={(event) => toggleAuto(event.target.checked)}
          aria-label="בדיקת קושי אוטומטית" />
        אוטומטית
      </label>
    </span>
  );
}
