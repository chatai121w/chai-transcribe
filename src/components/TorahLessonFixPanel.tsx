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
import { useMemo, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { BookOpen, Loader2 } from 'lucide-react';
import { toast } from '@/hooks/use-toast';
import { useTranscriptFormatting } from '@/hooks/useTranscriptFormatting';
import { witnessCandidates, type WitnessSource } from '@/lib/secondWitness';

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

  const apply = async () => {
    if (!text.trim()) {
      toast({ title: 'אין טקסט לתיקון', variant: 'destructive' });
      return;
    }
    setRunning(true);
    try {
      const result = witness
        ? await formatter.run(text, 'fix_torah_lesson', { secondText: witness.text, ...(third ? { thirdText: third.text } : {}) })
        : await formatter.run(text, 'fix_torah_lesson');
      const label = third
        ? `תיקון שיעור תורה, דיוק מרבי (עדים: ${witness?.label}, ${third.label})`
        : witness ? `תיקון שיעור תורה, דיוק מרבי (עד שני: ${witness.label})` : 'תיקון שיעור תורה';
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
