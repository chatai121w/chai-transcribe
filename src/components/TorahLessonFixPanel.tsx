/**
 * כפתור "תיקון שיעור תורה" לעורך, עם מצב "דיוק מרבי".
 *
 * בדף הראשי הכפתור הזה זמין רק לרגע, כי אחרי התמלול עוברים אוטומטית לעורך — ושם
 * הוא לא היה. כאן הוא יושב בעורך, והתוצאה חוזרת למי שמציג אותו כדי להישמר כגרסה.
 *
 * דיוק מרבי: אם לאותה הקלטה יש "תמלול נוסף" ממנוע אחר, אפשר לבחור אותו כעד שני.
 * המתקן מקבל את שני התמלולים ומכריע ביניהם. במדידה: 93.54% הצלחה מול 93.06%.
 * כשיש שני תמלולים נוספים אפשר לשלוח את שניהם: 93.87% (03.12.2026), ומומלץ.
 * מ-03.12.2026 הבחירה המוגדרת מראש היא הטובה ביותר שיש: שני התמלולים כשיש שניים, אחרת
 * התמלול הנוסף היחיד. מי שבוחר אחרת — הבחירה שלו נשמרת עד שמחליפים הקלטה.
 */
import { useEffect, useMemo, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { BookOpen, Loader2 } from 'lucide-react';
import { toast } from '@/hooks/use-toast';
import { useTranscriptFormatting } from '@/hooks/useTranscriptFormatting';
import { witnessCandidates, type WitnessSource } from '@/lib/secondWitness';
import { readPendingJob, waitForClaudeJob } from '@/lib/claudeLocal';
import { checkFormattingResult } from '@/lib/transcriptFormattingRoute';

/** חצי מחיר (עיבוד לא דחוף): הבחירה נשמרת בדפדפן. מ-03.12.2026 מסומן מראש — אותה איכות,
 *  חצי מחיר, והמתנה של דקות עד שעה. מי שמוריד את הסימון — הבחירה שלו נשמרת. */
const HALF_PRICE_KEY = 'torah-fix-half-price';
function readHalfPrice(): boolean {
  try { return localStorage.getItem(HALF_PRICE_KEY) !== '0'; } catch { return true; }
}

const NO_WITNESS = 'none';
/** שני התמלולים הנוספים החדשים ביותר, יחד. */
const BOTH_WITNESSES = 'both';

interface Props {
  text: string;
  /** כל הגרסאות של ההקלטה. מתוכן נבחרים התמלולים שיכולים לשמש עד שני. */
  versions?: WitnessSource[];
  disabled?: boolean;
  /** הטקסט המתוקן, ותיאור קצר של מה שנעשה (לשם הגרסה שתישמר). */
  onResult: (text: string, label: string) => void;
}

export function TorahLessonFixPanel({ text, versions = [], disabled = false, onResult }: Props) {
  const formatter = useTranscriptFormatting();
  const [running, setRunning] = useState(false);
  const [chosenWitness, setWitnessId] = useState<string | null>(null);
  const candidates = useMemo(() => witnessCandidates(versions, text), [versions, text]);
  const bestWitness = candidates.length >= 2 ? BOTH_WITNESSES : candidates[0]?.id ?? NO_WITNESS;
  const witnessId = chosenWitness ?? bestWitness;
  const both = witnessId === BOTH_WITNESSES && candidates.length >= 2;
  const witness = both ? candidates[0] : candidates.find((item) => item.id === witnessId);
  const third = both ? candidates[1] : undefined;
  const [halfPrice, setHalfPrice] = useState(readHalfPrice);

  const toggleHalfPrice = (on: boolean) => {
    setHalfPrice(on);
    try { localStorage.setItem(HALF_PRICE_KEY, on ? '1' : '0'); } catch { /* בלי אחסון: רק לפעם הזאת */ }
  };

  // עבודה בחצי מחיר שנשלחה קודם ועוד לא חזרה (למשל, העורך נסגר באמצע): ממשיכים לחכות לה
  useEffect(() => {
    const job = text.trim() ? readPendingJob(text) : null;
    if (!job) return undefined;
    const controller = new AbortController();
    setRunning(true);
    waitForClaudeJob(job, text, controller.signal)
      .then((result) => {
        checkFormattingResult('fix_torah_lesson', text, result.text);
        onResult(result.text, 'תיקון שיעור תורה (חצי מחיר)');
        toast({ title: 'התיקון בחצי מחיר הושלם', description: 'הטקסט המתוקן נשמר כגרסה' });
      })
      .catch((error) => {
        if (!controller.signal.aborted) {
          toast({ title: 'התיקון בחצי מחיר נכשל', description: error instanceof Error ? error.message : 'שגיאה', variant: 'destructive' });
        }
      })
      .finally(() => { if (!controller.signal.aborted) setRunning(false); });
    return () => controller.abort();
    // רק בפתיחה ובהחלפת טקסט — לא בכל שינוי של onResult
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text]);

  const apply = async () => {
    if (!text.trim()) {
      toast({ title: 'אין טקסט לתיקון', variant: 'destructive' });
      return;
    }
    setRunning(true);
    if (halfPrice) {
      toast({ title: 'נשלח לתיקון בחצי מחיר', description: 'התוצאה תגיע תוך דקות עד שעה. אפשר להמשיך לעבוד, וגם לסגור את העורך ולחזור.' });
    }
    try {
      const batch = halfPrice ? { batch: true } : {};
      const result = witness
        ? await formatter.run(text, 'fix_torah_lesson', { secondText: witness.text, ...(third ? { thirdText: third.text } : {}), ...batch })
        : halfPrice ? await formatter.run(text, 'fix_torah_lesson', { batch: true }) : await formatter.run(text, 'fix_torah_lesson');
      const base = third
        ? `תיקון שיעור תורה, דיוק מרבי (עדים: ${witness?.label}, ${third.label})`
        : witness ? `תיקון שיעור תורה, דיוק מרבי (עד שני: ${witness.label})` : 'תיקון שיעור תורה';
      const label = halfPrice ? `${base}, חצי מחיר` : base;
      const fallback = formatter.takeFallbackNote();
      if (fallback) {
        onResult(result, 'תיקון שיעור תורה (דרך רגילה, קלוד לא זמין)');
        toast({ title: 'התיקון הושלם בדרך הרגילה', description: `התיקון המדויק בקלוד לא זמין כאן: ${fallback}` });
        return;
      }
      onResult(result, label);
      toast({ title: 'התיקון הושלם', description: third ? 'נעשה שימוש בשלושה תמלולים' : witness ? 'נעשה שימוש בשני תמלולים' : 'הטקסט המתוקן נשמר כגרסה' });
    } catch (error) {
      toast({ title: 'התיקון נכשל', description: error instanceof Error ? error.message : 'שגיאה', variant: 'destructive' });
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="inline-flex flex-wrap items-center gap-1" dir="rtl">
      <Button
        variant="outline"
        size="sm"
        className="h-7 gap-1 text-xs"
        disabled={disabled || running}
        onClick={() => void apply()}
        title={candidates.length
          ? 'תיקון שיבושי הגייה בשיעור תורה. לדיוק מרבי בחר ברשימה שמשמאל תמלול נוסף של אותה הקלטה.'
          : 'תיקון שיבושי הגייה בשיעור תורה. לדיוק מרבי: לחץ "תמלל שוב", בחר מנוע אחר, ואז תופיע כאן בחירה של התמלול הנוסף.'}
      >
        {running ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <BookOpen className="h-3.5 w-3.5" />}
        תיקון שיעור תורה
      </Button>
      <label className="inline-flex cursor-pointer items-center gap-1 text-xs text-muted-foreground"
        title="עיבוד לא דחוף: אותו תיקון בדיוק, בחצי מחיר. התוצאה מגיעה תוך דקות עד שעה.">
        <input type="checkbox" className="h-3.5 w-3.5" checked={halfPrice} disabled={running}
          onChange={(event) => toggleHalfPrice(event.target.checked)} aria-label="חצי מחיר (לא דחוף)" />
        חצי מחיר
      </label>
      <Select value={formatter.selected('fix_torah_lesson')} onValueChange={(value) => formatter.saveSelection('fix_torah_lesson', value)}>
        <SelectTrigger className="h-7 w-[150px] min-w-0 text-xs" dir="rtl" aria-label="בחירת מנוע עבור תיקון שיעור תורה">
          <SelectValue placeholder="בחר מנוע" />
        </SelectTrigger>
        <SelectContent dir="rtl" align="end">
          {formatter.options.map((option) => (
            <SelectItem key={option.value} value={option.value}>
              {option.value === 'auto' ? 'מומלץ אוטומטית: הטוב ביותר (קלוד Fable)' : option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {candidates.length > 0 && (
        <Select value={both ? BOTH_WITNESSES : witness ? witness.id : NO_WITNESS} onValueChange={setWitnessId}>
          <SelectTrigger className="h-7 w-[190px] min-w-0 text-xs" dir="rtl" aria-label="דיוק מרבי: בחירת תמלול נוסף כעד שני">
            <SelectValue />
          </SelectTrigger>
          <SelectContent dir="rtl" align="end">
            <SelectItem value={NO_WITNESS}>בלי תמלול נוסף</SelectItem>
            {candidates.length >= 2 && (
              <SelectItem value={BOTH_WITNESSES}>הכי מדויק, עם שניהם: {candidates[0].label} ו{candidates[1].label}</SelectItem>
            )}
            {candidates.map((item) => (
              <SelectItem key={item.id} value={item.id}>דיוק מרבי, עם: {item.label}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      )}
    </div>
  );
}
