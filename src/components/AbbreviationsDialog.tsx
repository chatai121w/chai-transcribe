/**
 * כפתור "ראשי תיבות" לעורך: סורק את התמלול, מציג צירופים שאפשר לקצר (כל שכן ← כ״ש),
 * עם מספר ההופעות ודוגמה מההקשר. המשתמש מסמן מה להמיר; שום דבר לא משתנה עד "החל".
 * התוצאה נשמרת כגרסה חדשה, ולכן תמיד אפשר לחזור לגרסה הקודמת.
 */
import { useMemo, useState } from 'react';
import type { AbbreviationMatch } from '@/lib/hebrewAbbreviations';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Quote } from 'lucide-react';
import { toast } from '@/hooks/use-toast';
import { applyAbbreviations, findAbbreviations } from '@/lib/hebrewAbbreviations';

interface Props {
  text: string;
  disabled?: boolean;
  onResult: (text: string, label: string) => void;
}

export function AbbreviationsDialog({ text, disabled = false, onResult }: Props) {
  const [open, setOpen] = useState(false);
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  // הסריקה נעשית פעם אחת, בפתיחה: כך הרשימה לא מתרוקנת בזמן שהחלון נסגר
  const [found, setFound] = useState<AbbreviationMatch[]>([]);
  const groups = useMemo(() => {
    const byGroup = new Map<string, typeof found>();
    for (const item of found) byGroup.set(item.rule.group, [...(byGroup.get(item.rule.group) || []), item]);
    return [...byGroup.entries()];
  }, [found]);
  const total = found.reduce((sum, item) => sum + item.count, 0);
  const chosenCount = found.filter((item) => chosen.has(item.rule.phrase)).reduce((sum, item) => sum + item.count, 0);

  const toggle = (phrase: string, on: boolean) => setChosen((current) => {
    const next = new Set(current);
    if (on) next.add(phrase); else next.delete(phrase);
    return next;
  });

  const apply = () => {
    const result = applyAbbreviations(text, chosen);
    if (!result.count) return;
    onResult(result.text, `ראשי תיבות (${result.count} הופעות)`);
    toast({ title: 'ראשי התיבות הוחלו', description: `${result.count} הופעות קוצרו. הגרסה הקודמת שמורה בהיסטוריית הגרסאות.` });
    setOpen(false);
    setChosen(new Set());
  };

  return (
    <>
      <Button variant="outline" size="sm" className="h-7 gap-1 text-xs" disabled={disabled || !text.trim()}
        onClick={() => { setFound(findAbbreviations(text)); setOpen(true); }} title="קיצור צירופים נפוצים לראשי תיבות: כל שכן ← כ״ש, אחר כך ← אח״כ">
        <Quote className="h-3.5 w-3.5" />
        ראשי תיבות
      </Button>
      <Dialog open={open} onOpenChange={(value) => { setOpen(value); if (!value) setChosen(new Set()); }}>
        <DialogContent className="max-w-2xl" dir="rtl">
          <DialogHeader>
            <DialogTitle>כתיבת ראשי תיבות</DialogTitle>
            <DialogDescription>
              סרקנו את התמלול ומצאנו צירופים שנכתבו במלואם ואפשר לקצר. מה שלא מסומן יישאר בדיוק כמו שהוא.
              שום דבר לא משתנה עד הלחיצה על "החל", והגרסה הקודמת נשמרת.
            </DialogDescription>
          </DialogHeader>
          {found.length === 0 ? (
            <p className="py-6 text-center text-sm text-muted-foreground">לא נמצאו צירופים שאפשר לקצר.</p>
          ) : (
            <>
              <div className="flex items-center gap-2 text-sm">
                <Button variant="ghost" size="sm" onClick={() => setChosen(new Set(found.map((item) => item.rule.phrase)))}>סמן הכול</Button>
                <Button variant="ghost" size="sm" onClick={() => setChosen(new Set())}>נקה הכול</Button>
                <span className="text-muted-foreground">{found.length} צירופים, {total} הופעות</span>
              </div>
              <ScrollArea className="max-h-[55vh] pe-2">
                <div className="space-y-4">
                  {groups.map(([group, items]) => (
                    <section key={group} className="space-y-2">
                      <h3 className="text-sm font-semibold">{group}</h3>
                      {items.map((item) => (
                        <label key={item.rule.phrase} className="flex cursor-pointer gap-3 rounded-md border p-2 hover:bg-muted/40">
                          <Checkbox checked={chosen.has(item.rule.phrase)} aria-label={item.rule.phrase}
                            onCheckedChange={(value) => toggle(item.rule.phrase, value === true)} />
                          <div className="min-w-0 flex-1 space-y-1">
                            <div className="text-sm">
                              <b>{item.rule.phrase}</b> ← <b>{item.rule.abbreviation}</b>
                              <span className="ms-2 text-muted-foreground">{item.count === 1 ? 'פעם אחת' : `${item.count} פעמים`}</span>
                            </div>
                            <div className="truncate text-xs text-muted-foreground">…{item.samples[0]}…</div>
                          </div>
                        </label>
                      ))}
                    </section>
                  ))}
                </div>
              </ScrollArea>
            </>
          )}
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setOpen(false)}>סגור</Button>
            <Button onClick={apply} disabled={!chosenCount}>החל על {chosenCount} הופעות</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
