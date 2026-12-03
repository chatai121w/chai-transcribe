/**
 * כפתור "פרקים וכותרות" לעורך (03.12.2026): קלוד מחלק את השיעור לפסקאות לפי נושא, ומוסיף לכל
 * פסקה כותרת קצרה (### ...). בניגוד לאקו־תורה, הטקסט עצמו לא משוכתב: האתר בודק שכל מילה נשארה,
 * ופוסל תוצאה ששינתה מילים. התוצאה נשמרת כגרסה.
 */
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Heading, Loader2 } from 'lucide-react';
import { toast } from '@/hooks/use-toast';
import { useTranscriptFormatting } from '@/hooks/useTranscriptFormatting';

interface Props {
  text: string;
  disabled?: boolean;
  onResult: (text: string, label: string) => void;
}

export function ChaptersButton({ text, disabled = false, onResult }: Props) {
  const formatter = useTranscriptFormatting();
  const [running, setRunning] = useState(false);

  const run = async () => {
    if (!text.trim()) return;
    setRunning(true);
    try {
      const result = await formatter.run(text, 'chapters_headings');
      onResult(result, 'פרקים וכותרות');
      toast({ title: 'החלוקה לפרקים הושלמה', description: 'נוספו כותרות לפסקאות; הטקסט עצמו לא שונה. נשמר כגרסה.' });
    } catch (error) {
      toast({ title: 'החלוקה לפרקים נכשלה', description: error instanceof Error ? error.message : 'שגיאה', variant: 'destructive' });
    } finally {
      setRunning(false);
    }
  };

  return (
    <Button variant="outline" size="sm" className="h-7 gap-1 text-xs" disabled={disabled || running || !text.trim()}
      onClick={() => void run()}
      title="חלוקה לפסקאות לפי נושא, עם כותרת קצרה לכל פסקה — בלי לשנות אף מילה בטקסט. מתאים לעלון ולספר.">
      {running ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Heading className="h-3.5 w-3.5" />}
      פרקים וכותרות
    </Button>
  );
}
