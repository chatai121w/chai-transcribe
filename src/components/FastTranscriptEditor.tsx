/**
 * העורך המהיר לתמלול ארוך: תיבת טקסט אחת, בלי מילה-מילה, כדי שהדף לא ייתקע.
 *
 * ההשוואה לגרסה אחרת היא אותו רכיב של העורך הראשי. כאן היא מוצגת ליד התיבה, והתיבה נגללת
 * אל ההבדל שנבחר. המילה אינה מסומנת בתיבה: סימון נראה רק כשהמיקוד בתיבה, ואז לחיצה נוספת
 * על אנטר (מי שעובר בין ההבדלים במקלדת) הייתה מוחקת את המילה.
 */
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { GitCompareArrows, Link } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { comparableVersions, EditorVersionCompare } from "@/components/EditorVersionCompare";
import { wordRange } from "@/lib/wordRange";
import type { TextVersion } from "@/components/TextEditHistory";

/** גודל הפסקה בתצוגת הגרסה. כאן אין גושים מקבילים ליישר אליהם. */
const BLOCK_WORDS = 120;

/** כמה זמן בלי הקלדה עד שההשוואה מתעדכנת. */
const SETTLE_MS = 400;

interface Props {
  text: string;
  wordCount: number;
  versions: readonly TextVersion[];
  textStyle: CSSProperties;
  onChange: (text: string) => void;
  onOpenFullSync: () => void;
}

export function FastTranscriptEditor({ text, wordCount, versions, textStyle, onChange, onOpenFullSync }: Props) {
  const [comparing, setComparing] = useState(false);
  const [versionId, setVersionId] = useState<string | null>(null);
  const boxRef = useRef<HTMLTextAreaElement>(null);
  const versionRef = useRef<HTMLDivElement>(null);
  // ההשוואה מחכה להפסקה בהקלדה, כדי שהיא לא תאט כל תו
  // גם רשימת הגרסאות: היא נבנית מחדש בדף בכל תו, כי גם הטקסט הנוכחי נמצא בה
  const [settled, setSettled] = useState({ text, versions });
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled({ text, versions }), SETTLE_MS);
    return () => window.clearTimeout(timer);
  }, [text, versions]);
  const settledText = settled.text;
  const options = useMemo(() => comparableVersions(settled.versions, settled.text), [settled]);
  const blocks = Math.ceil(settledText.trim().split(/\s+/).length / BLOCK_WORDS);
  const blockSizes = useMemo(() => Array<number>(blocks).fill(BLOCK_WORDS), [blocks]);

  // סגנון יציב, כדי שרכיב ההשוואה לא ייבנה מחדש בכל תו
  const { fontFamily, fontSize, lineHeight } = textStyle;
  const compareStyle = useMemo(() => ({ fontFamily, fontSize, lineHeight }), [fontFamily, fontSize, lineHeight]);

  const open = () => {
    if (!options.some((version) => version.id === versionId)) setVersionId(options.length === 1 ? options[0].id : null);
    setComparing(true);
  };
  const close = useCallback(() => setComparing(false), []);

  const textRef = useRef(text);
  textRef.current = text;
  const latestChange = useRef(onChange);
  latestChange.current = onChange;
  // לקיחה מחושבת על הטקסט שההשוואה כבר ראתה. אם הוקלד משהו מאז, היא הייתה מוחקת אותו
  const settledRef = useRef(settledText);
  settledRef.current = settledText;
  const takeWording = useCallback((next: string) => {
    if (settledRef.current !== textRef.current) return;
    setSettled((current) => ({ ...current, text: next }));
    latestChange.current(next);
  }, []);
  const showDifference = useCallback((element: HTMLElement | null, wordIndex: number) => {
    const list = versionRef.current;
    // גלילה בתוך הרשימה בלבד, בלי להזיז את הדף
    if (list && element) {
      list.scrollTop += element.getBoundingClientRect().top - list.getBoundingClientRect().top - list.clientHeight / 2;
    }
    const box = boxRef.current;
    const range = wordRange(textRef.current, wordIndex);
    if (!box || !range) return;
    box.scrollTop = Math.max(0, (range.start / textRef.current.length) * box.scrollHeight - box.clientHeight / 2);
  }, []);

  return (
    <div className="rounded-2xl border border-border/50 bg-card shadow-sm overflow-hidden p-3 space-y-3" dir="rtl">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="text-xs text-muted-foreground">
          מצב מהיר פעיל לתמלול גדול · {wordCount.toLocaleString("he-IL")} מילים
        </div>
        <div className="flex flex-wrap gap-2">
          {!comparing && options.length > 0 && (
            <Button variant="outline" size="sm" className="h-8 text-xs gap-1.5" data-testid="open-fast-compare" onClick={open}>
              <GitCompareArrows className="w-3.5 h-3.5" />
              השוואה לגרסה אחרת
            </Button>
          )}
          <Button variant="outline" size="sm" className="h-8 text-xs gap-1.5" onClick={onOpenFullSync}>
            <Link className="w-3.5 h-3.5" />
            פתח סנכרון מלא
          </Button>
        </div>
      </div>
      <div className={comparing ? "grid gap-3 lg:grid-cols-2" : undefined}>
        <Textarea
          ref={boxRef}
          value={text}
          onChange={(event) => onChange(event.target.value)}
          dir="rtl"
          aria-label="עריכת התמלול"
          className={comparing ? "h-[65vh] resize-none text-base leading-8" : "min-h-[55vh] resize-y text-base leading-8"}
          style={textStyle}
        />
        {comparing && (
          <div ref={versionRef} className="h-[65vh] overflow-y-auto rounded-md border border-border/60">
            <EditorVersionCompare
              editedText={settledText}
              versions={settled.versions}
              versionId={versionId}
              onVersionChange={setVersionId}
              onClose={close}
              blockSizes={blockSizes}
              textStyle={compareStyle}
              onTakeWording={takeWording}
              onShowDifference={showDifference}
            />
          </div>
        )}
      </div>
    </div>
  );
}
