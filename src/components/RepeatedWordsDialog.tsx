/**
 * כפתור "חזרות" לעורך: מציג כל מילה שחוזרת פעמיים ברצף, עם הקשר. חזרות של מילות קישור
 * ("של של") מסומנות מראש; חזרה כמו "שישים שישים" — להחלטת המשתמש. נשמר כגרסה.
 */
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Repeat } from 'lucide-react';
import { toast } from '@/hooks/use-toast';
import { findRepeatedWords, removeRepeatedWords, type RepeatedWord } from '@/lib/repeatedWords';

interface Props {
  text: string;
  disabled?: boolean;
  onResult: (text: string, label: string) => void;
}

export function RepeatedWordsDialog({ text, disabled = false, onResult }: Props) {
  const [open, setOpen] = useState(false);
  const [found, setFound] = useState<RepeatedWord[]>([]);
  const [chosen, setChosen] = useState<Set<number>>(new Set());

  const start = () => {
    const items = findRepeatedWords(text);
    setFound(items);
    setChosen(new Set(items.map((item, index) => (item.suggested ? index : -1)).filter((index) => index >= 0)));
    setOpen(true);
  };

  const apply = () => {
    const result = removeRepeatedWords(text, found.filter((_, index) => chosen.has(index)));
    if (!result.count) return;
    onResult(result.text, `ניקוי חזרות (${result.count})`);
    toast({ title: 'החזרות נוקו', description: `${result.count} מילים כפולות נמחקו. הגרסה הקודמת שמורה בהיסטוריה.` });
    setOpen(false);
  };

  return (
    <>
      <Button variant="outline" size="sm" className="h-7 gap-1 text-xs" disabled={disabled || !text.trim()}
        onClick={start} title='מילים שחוזרות פעמיים ברצף ("של של"). רק מה שמסומן יימחק'>
        <Repeat className="h-3.5 w-3.5" />
        חזרות
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-2xl" dir="rtl">
          <DialogHeader>
            <DialogTitle>מילים שחוזרות ברצף</DialogTitle>
            <DialogDescription>
              חזרות של מילים קטנות ("של של", "הוא הוא") מסומנות מראש. חזרה כמו "שישים שישים" יכולה להיות נכונה,
              ולכן היא לא מסומנת — החלט לבד. רק מה שמסומן יימחק, והגרסה הקודמת נשמרת.
            </DialogDescription>
          </DialogHeader>
          {found.length === 0 ? (
            <p className="py-6 text-center text-sm text-muted-foreground">אין מילים שחוזרות ברצף.</p>
          ) : (
            <>
              <div className="flex items-center gap-2 text-sm">
                <Button variant="ghost" size="sm" onClick={() => setChosen(new Set(found.map((_, index) => index)))}>סמן הכול</Button>
                <Button variant="ghost" size="sm" onClick={() => setChosen(new Set())}>נקה הכול</Button>
                <span className="text-muted-foreground">{found.length} חזרות</span>
              </div>
              <ScrollArea className="max-h-[55vh] pe-2">
                <div className="space-y-1.5">
                  {found.map((item, index) => (
                    <label key={item.start} className="flex cursor-pointer items-center gap-3 rounded-md border p-2 text-sm hover:bg-muted/40">
                      <Checkbox checked={chosen.has(index)} aria-label={`${item.word} ${item.word}`}
                        onCheckedChange={(value) => setChosen((current) => {
                          const next = new Set(current);
                          if (value === true) next.add(index); else next.delete(index);
                          return next;
                        })} />
                      <span className="min-w-0 flex-1 truncate">…{item.context}…</span>
                    </label>
                  ))}
                </div>
              </ScrollArea>
            </>
          )}
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setOpen(false)}>סגור</Button>
            <Button onClick={apply} disabled={!chosen.size}>מחק {chosen.size} חזרות</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
