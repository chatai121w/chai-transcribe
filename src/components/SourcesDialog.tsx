/**
 * כפתור "זיהוי מקורות" לעורך: קלוד מזהה ציטוטים בשיעור, והשרת מאמת כל אחד מול הטקסט האמיתי
 * בספריא (כולל העמודים השכנים — הפניה לעמוד הלא נכון מתוקנת). רק מקורות שאומתו מסומנים מראש;
 * "הוסף לטקסט" מכניס "(חולין יט ע״ב)" אחרי כל ציטוט שנבחר, ונשמר כגרסה.
 */
import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Library, Loader2 } from 'lucide-react';
import { toast } from '@/hooks/use-toast';
import { findSources, insertReferences, isTrusted, type FoundSource, type SourceStatus } from '@/lib/sourceFinder';

interface Props {
  text: string;
  disabled?: boolean;
  onResult: (text: string, label: string) => void;
}

const STATUS_STYLE: Record<SourceStatus, string> = {
  'מדויק': 'bg-emerald-600 text-white',
  'מאומת': 'bg-emerald-500 text-white',
  'על פי': 'bg-amber-500 text-white',
  'לא אומת': 'bg-muted text-muted-foreground',
  'לא נבדק': 'bg-muted text-muted-foreground',
};

const STATUS_HELP: Record<SourceStatus, string> = {
  'מדויק': 'הציטוט נמצא במקור מילה במילה',
  'מאומת': 'הציטוט נמצא במקור, בהבדלים קטנים',
  'על פי': 'דומה למקור — כנראה המגיד אמר במילים שלו',
  'לא אומת': 'לא נמצא במקור שהוצע — לא מומלץ להוסיף',
  'לא נבדק': 'אין לנו את הטקסט של המקור הזה לבדיקה',
};

export function SourcesDialog({ text, disabled = false, onResult }: Props) {
  const [open, setOpen] = useState(false);
  const [running, setRunning] = useState(false);
  const [sources, setSources] = useState<FoundSource[]>([]);
  const [chosen, setChosen] = useState<Set<number>>(new Set());
  const [cost, setCost] = useState(0);

  const run = async () => {
    setRunning(true);
    try {
      const result = await findSources(text);
      setSources(result.sources);
      setChosen(new Set(result.sources.map((source, index) => (isTrusted(source) ? index : -1)).filter((index) => index >= 0)));
      setCost(result.dollars);
      setOpen(true);
    } catch (error) {
      toast({ title: 'זיהוי המקורות נכשל', description: error instanceof Error ? error.message : 'שגיאה', variant: 'destructive' });
    } finally {
      setRunning(false);
    }
  };

  const apply = () => {
    const picked = sources.filter((_, index) => chosen.has(index));
    const result = insertReferences(text, picked);
    if (!result.count) {
      toast({ title: 'לא נוספו מקורות', description: 'הציטוטים שנבחרו לא נמצאו בטקסט הנוכחי.', variant: 'destructive' });
      return;
    }
    onResult(result.text, `מקורות (${result.count})`);
    toast({ title: 'המקורות נוספו', description: `${result.count} הפניות נוספו לטקסט. הגרסה הקודמת שמורה בהיסטוריה.` });
    setOpen(false);
  };

  const toggle = (index: number, on: boolean) => setChosen((current) => {
    const next = new Set(current);
    if (on) next.add(index); else next.delete(index);
    return next;
  });

  return (
    <>
      <Button variant="outline" size="sm" className="h-7 gap-1 text-xs" disabled={disabled || running || !text.trim()}
        onClick={() => void run()} title="קלוד מזהה ציטוטים (גמרא, משנה, פסוקים), וכל מקור נבדק מול הטקסט האמיתי בספריא">
        {running ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Library className="h-3.5 w-3.5" />}
        זיהוי מקורות
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-3xl" dir="rtl">
          <DialogHeader>
            <DialogTitle>מקורות שזוהו בשיעור</DialogTitle>
            <DialogDescription>
              כל מקור נבדק מול הטקסט האמיתי בספריא. רק מקורות שאומתו מסומנים מראש. "הוסף לטקסט" מכניס את ההפניה
              בסוגריים אחרי הציטוט, והגרסה הקודמת נשמרת.{cost > 0 && ` עלות הזיהוי: ${cost.toFixed(2)} דולר.`}
            </DialogDescription>
          </DialogHeader>
          {sources.length === 0 ? (
            <p className="py-6 text-center text-sm text-muted-foreground">לא זוהו ציטוטים ממקורות בשיעור הזה.</p>
          ) : (
            <ScrollArea className="max-h-[60vh] pe-2">
              <div className="space-y-2">
                {sources.map((source, index) => (
                  <label key={`${source.ref}-${index}`} className="flex cursor-pointer gap-3 rounded-md border p-2 hover:bg-muted/40">
                    <Checkbox checked={chosen.has(index)} aria-label={`${source.label}: ${source.quote}`}
                      onCheckedChange={(value) => toggle(index, value === true)} />
                    <div className="min-w-0 flex-1 space-y-1 text-sm">
                      <div className="flex flex-wrap items-center gap-2">
                        <b>{source.label}</b>
                        <Badge className={STATUS_STYLE[source.status] || ''} title={STATUS_HELP[source.status]}>{source.status}</Badge>
                        {source.score > 0 && <span className="text-xs text-muted-foreground">התאמה {Math.round(source.score)}</span>}
                        {source.proposed_label && (
                          <span className="text-xs text-amber-700">תוקן מ"{source.proposed_label}" — נמצא בעמוד השכן</span>
                        )}
                      </div>
                      <div>"{source.quote}"</div>
                      {source.snippet && <div className="truncate text-xs text-muted-foreground">במקור: {source.snippet}</div>}
                    </div>
                  </label>
                ))}
              </div>
            </ScrollArea>
          )}
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setOpen(false)}>סגור</Button>
            <Button onClick={apply} disabled={!chosen.size}>הוסף לטקסט ({chosen.size})</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
