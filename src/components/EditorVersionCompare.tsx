/**
 * מצב השוואה בתוך העורך: העמודה הזאת מציגה גרסה אחרת של התמלול לקריאה בלבד, עם
 * ההבדלים מול הטקסט הנערך צבועים. לחיצה על הבדל מראה מה כתוב בכל צד, ובלחיצה נוספת
 * הנוסח של הגרסה נכנס לטקסט הנערך.
 *
 * הרכיב נפרד בכוונה מהעמודות של העורך. המילים שם נושאות סימנים שהסנכרון לשמע,
 * החיפוש ותפריט התיקון מחפשים בכל המסך; מילה כאן עם אותם סימנים הייתה מודגשת,
 * נגללת ומתוקנת במקום הלא נכון. לכן לרכיב הזה סימנים משלו, ואין בו שום משטח עריכה.
 */
import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { ChevronLeft, ChevronRight, CornerDownLeft, Undo2, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { engineSearchLabel, legacyEngineLabel } from "@/lib/engineDisplay";
import {
  blockTopMargins,
  buildVersionCompare,
  groupUnitsByBlocks,
  takeVersionWording,
  visibleDifferences,
  type CompareUnit,
} from "@/lib/editorVersionCompare";
import type { TextVersion } from "@/components/TextEditHistory";

const UNDO_DEPTH = 20;
/** לחיצה שנייה בתוך הזמן הזה נחשבת לחיצה כפולה: אחרי לקיחה הבחירה עוברת מיד להבדל הבא,
 *  ובלי ההגנה לחיצה כפולה הייתה לוקחת גם אותו, לפני שהמשתמש ראה אותו. */
const DOUBLE_CLICK_MS = 400;

/** מה נעשה בגרסה, לפי הסוג שלה. בעברית בלבד: הרשימה הזאת מוצגת למשתמש. */
const SOURCE_NAMES: Partial<Record<TextVersion["source"], string>> = {
  original: "תמלול ראשון",
  manual: "עריכה ידנית",
  "ai-improve": "שיפור ניסוח",
  "ai-sources": "הוספת מקורות",
  "ai-readable": "ניסוח זורם",
  "ai-custom": "עיבוד מותאם",
  "ai-fix": "תיקון ועיבוד",
  "ai-grammar": "דקדוק ואיות",
  "ai-punctuation": "פיסוק",
  "ai-paragraphs": "חלוקה לפסקאות",
  "ai-bullets": "נקודות מפתח",
  "ai-headings": "כותרות",
  "ai-expand": "הרחבה",
  "ai-shorten": "קיצור",
  "ai-summarize": "סיכום",
  "ai-translate": "תרגום",
  "ai-speakers": "חלוקה לדוברים",
  "ai-tone": "שינוי סגנון",
};

function sourceLabel(source: TextVersion["source"]): string {
  return SOURCE_NAMES[source] ?? "עיבוד בבינה מלאכותית";
}

const HAS_LATIN = /[A-Za-z]/;

function sameWords(first: string, second: string): boolean {
  return first.trim().replace(/\s+/g, " ") === second.trim().replace(/\s+/g, " ");
}

function shortTime(value: Date | string | number | null | undefined): string {
  const date = value instanceof Date ? value : new Date(value ?? NaN);
  if (!Number.isFinite(date.getTime()) || date.getTime() === 0) return "";
  const minutes = String(date.getMinutes()).padStart(2, "0");
  return `${date.getDate()}.${date.getMonth() + 1} ${date.getHours()}:${minutes}`;
}

/** השם שמוצג לגרסה ברשימת הבחירה: מה היא, מאיזה מנוע, מתי, וכמה מילים. */
export function compareVersionLabel(version: TextVersion): string {
  // שם פעולה שנשמר באנגלית (כך שומר עורך הבינה המלאכותית: "improve", "merge-improve")
  // אינו מוצג; במקומו בא השם העברי של סוג הגרסה
  const action = version.actionLabel?.trim();
  const parts = [action && !HAS_LATIN.test(action) ? action : sourceLabel(version.source)];
  const rawEngine = legacyEngineLabel(version);
  const engine = engineSearchLabel(rawEngine);
  if (engine) {
    parts.push(engine);
  } else {
    // בגרסה שנוצרה מתיקון, השדה הזה מחזיק תיאור של הפעולה ("תיקון שיעור תורה, דיוק מרבי (עד שני: …)")
    // ולא שם של מנוע. מציגים את התיאור עצמו, בלי הסוגריים הטכניים, ורק אם הוא בעברית.
    const described = (rawEngine || "").split("(")[0].trim();
    if (described && !HAS_LATIN.test(described) && described !== parts[0]) parts.push(described);
  }
  const time = shortTime(version.timestamp);
  if (time) parts.push(time);
  const words = version.wordCount ?? version.text.trim().split(/\s+/).filter(Boolean).length;
  parts.push(`${words.toLocaleString("he-IL")} מילים`);
  return parts.join(" · ");
}

/**
 * הגרסאות שיש טעם להשוות אליהן: כל גרסה שהמילים שלה שונות מהטקסט שבעורך.
 * הסינון הוא לפי הטקסט ולא לפי המזהה: הגרסה שהדף קורא לה "הטקסט הנוכחי" נבנית מהמצב
 * השמור, וכשיש עריכות שעוד לא נשמרו היא שונה מהטקסט החי — ואז דווקא שימושי להשוות אליה.
 * גרסה שנבדלת רק ברווחים ובמעברי שורה אינה מוצעת, כי לא יהיה בה אף הבדל להציג.
 */
export function comparableVersions(versions: readonly TextVersion[], editedText: string): TextVersion[] {
  const seen: string[] = [];
  return versions.filter((version) => {
    if (!version.text.trim() || sameWords(version.text, editedText)) return false;
    if (seen.some((text) => sameWords(text, version.text))) return false;
    seen.push(version.text);
    return true;
  });
}

/** שם לכל גרסה ברשימה. שני שמות זהים (כמה עריכות באותה דקה) מקבלים מספר, כדי שאפשר יהיה להבחין. */
export function versionOptionLabels(versions: readonly TextVersion[]): Map<string, string> {
  const labels = versions.map(compareVersionLabel);
  const total = new Map<string, number>();
  for (const label of labels) total.set(label, (total.get(label) ?? 0) + 1);
  const used = new Map<string, number>();
  const result = new Map<string, string>();
  versions.forEach((version, index) => {
    const label = labels[index];
    if ((total.get(label) ?? 0) < 2) {
      result.set(version.id, label);
      return;
    }
    const number = (used.get(label) ?? 0) + 1;
    used.set(label, number);
    result.set(version.id, `${label} (${number})`);
  });
  return result;
}

interface EditorVersionCompareProps {
  /** הטקסט שנערך בעורך. */
  editedText: string;
  versions: readonly TextVersion[];
  versionId: string | null;
  onVersionChange: (id: string | null) => void;
  onClose: () => void;
  /** מספר המילים בכל גוש שבו העורך מציג את הטקסט הנערך, כדי להציג גוש מול גוש. */
  blockSizes: readonly number[];
  textStyle?: CSSProperties;
  /** הצד נעול: אפשר לקרוא ולנווט, אבל לא לקחת נוסח. */
  locked?: boolean;
  /** הטקסט הנערך אחרי לקיחת נוסח. הקורא אחראי להעביר אותו דרך שומר הנעילה. */
  onTakeWording: (nextText: string) => void;
  /**
   * המשתמש עבר להבדל: העורך גולל אליו (בתוך אזור הגלילה שלו בלבד, בלי להזיז את הדף)
   * ומראה בצד השני את המילה המקבילה, לפי מספרה בטקסט הנערך.
   */
  onShowDifference?: (element: HTMLElement | null, wordIndex: number) => void;
  /**
   * הגושים של הטקסט הנערך כפי שהם מוצגים בצד השני, לפי הסדר. כשניתנים, כל גוש של הגרסה
   * מתחיל בגובה של הגוש המקביל לו, כך ששני הצדדים נשארים זה מול זה לאורך כל הטקסט.
   */
  getPeerBlocks?: () => HTMLElement[];
}

function wordsOf(text: string): string {
  return text.trim().replace(/\s+/g, " ");
}

export const EditorVersionCompare = memo(function EditorVersionCompare({
  editedText,
  versions,
  versionId,
  onVersionChange,
  onClose,
  blockSizes,
  textStyle,
  locked = false,
  onTakeWording,
  onShowDifference,
  getPeerBlocks,
}: EditorVersionCompareProps) {
  const options = useMemo(() => comparableVersions(versions, editedText), [versions, editedText]);
  const version = useMemo(
    () => versions.find((item) => item.id === versionId) ?? null,
    [versions, versionId],
  );
  const optionLabels = useMemo(
    () => versionOptionLabels(version && !options.some((item) => item.id === version.id) ? [version, ...options] : options),
    [options, version],
  );

  const [includePunctuation, setIncludePunctuation] = useState(false);
  const [cursor, setCursor] = useState(0);

  const compare = useMemo(
    () => (version ? buildVersionCompare(editedText, version.text) : null),
    [editedText, version],
  );
  const units = compare && !compare.tooLarge ? compare.units : null;
  const differences = useMemo(
    () => (units ? visibleDifferences(units, includePunctuation) : []),
    [units, includePunctuation],
  );
  const blocks = useMemo(() => (units ? groupUnitsByBlocks(units, blockSizes) : []), [units, blockSizes]);
  const shownIds = useMemo(() => new Set(differences.map((unit) => unit.id)), [differences]);

  const position = differences.length ? Math.min(cursor, differences.length - 1) : -1;
  const selected = position >= 0 ? differences[position] : null;

  // ── ביטול: הטקסט שלפני כל לקיחה. עריכה שלא נעשתה כאן מרוקנת את הרשימה, כדי שביטול לא ימחק אותה ──
  const [undoStack, setUndoStack] = useState<string[]>([]);
  const expectedText = useRef<string | null>(null);
  useEffect(() => {
    if (expectedText.current !== null && editedText === expectedText.current) return;
    expectedText.current = null;
    setUndoStack((stack) => (stack.length ? [] : stack));
  }, [editedText]);
  useEffect(() => {
    setCursor(0);
    setUndoStack((stack) => (stack.length ? [] : stack));
  }, [versionId]);

  const bodyRef = useRef<HTMLDivElement>(null);

  // ── יישור הגושים לגובה של הגושים המקבילים בצד השני ──
  const alignBlocks = useCallback(() => {
    const mine = Array.from(bodyRef.current?.querySelectorAll<HTMLElement>("[data-compare-block]") ?? []);
    if (!mine.length) return;
    for (const block of mine) block.style.marginTop = "";
    const peers = getPeerBlocks?.() ?? [];
    if (!peers.length) return;
    const first = mine[0].getBoundingClientRect();
    const peerFirst = peers[0].getBoundingClientRect();
    // במסך צר הצדדים מוצגים זה מתחת לזה, ואין מה ליישר
    const sideBySide = first.right <= peerFirst.left + 1 || peerFirst.right <= first.left + 1;
    if (!sideBySide) return;
    const margins = blockTopMargins(
      mine.map((block) => block.getBoundingClientRect().top - first.top),
      peers.map((block) => block.getBoundingClientRect().top - peerFirst.top),
    );
    margins.forEach((margin, index) => { if (margin) mine[index].style.marginTop = `${margin}px`; });
  }, [getPeerBlocks]);
  // אחרי כל ציור של הרכיב (הוא שמור מפני ציור חוזר, כך שזה קורה רק כשמשהו בו השתנה),
  // ולפני הגלילה אל ההבדל שנבחר — אחרת הגלילה הייתה מכוונת למקום שעוד יזוז
  useLayoutEffect(() => { alignBlocks(); });
  useEffect(() => {
    if (typeof ResizeObserver === "undefined") return;
    let frame = 0;
    const schedule = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(alignBlocks); };
    const observer = new ResizeObserver(schedule);
    // הצד השני נטען בהדרגה ומשנה גובה; גם רוחב החלון משנה את שבירת השורות בשני הצדדים
    const peerHost = getPeerBlocks?.()[0]?.parentElement;
    if (peerHost) observer.observe(peerHost);
    window.addEventListener("resize", schedule);
    return () => { observer.disconnect(); window.removeEventListener("resize", schedule); cancelAnimationFrame(frame); };
  }, [alignBlocks, getPeerBlocks, versionId]);

  // ── גלילה אל ההבדל שנבחר, רק אחרי פעולה של המשתמש (לא בכל ציור מחדש) ──
  const scrollWanted = useRef(false);
  const selectedKey = selected ? `${selected.leftStart}:${selected.rightStart}:${selected.rightText}` : "";
  const showSelected = useCallback(() => {
    if (!selected) return;
    const element = bodyRef.current?.querySelector<HTMLElement>(`[data-compare-unit="${selected.id}"]`) ?? null;
    onShowDifference?.(element, selected.leftStart);
  }, [selected, onShowDifference]);
  useEffect(() => {
    // הסימן נכבה בכל מקרה. אילו נשאר דלוק כשאין הבדל נבחר, תיקון מאוחר יותר בצד השני
    // (שמזיז את מספרי המילים) היה מקפיץ פתאום את הדף אל הבדל כלשהו.
    const wanted = scrollWanted.current;
    scrollWanted.current = false;
    if (wanted) showSelected();
    // selectedKey מייצג את ההבדל שנבחר; היחידות עצמן נבנות מחדש בכל שינוי טקסט
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedKey]);

  const goTo = useCallback((next: number) => {
    if (next === position) {
      // אותו הבדל שכבר נבחר: שום דבר לא ישתנה, ולכן מראים אותו עכשיו ולא מחכים לשינוי
      showSelected();
      return;
    }
    scrollWanted.current = true;
    setCursor(next);
  }, [position, showSelected]);

  const lastTakeAt = useRef(0);
  const take = useCallback(() => {
    if (!selected || !units || locked) return;
    const now = Date.now();
    if (now - lastTakeAt.current < DOUBLE_CLICK_MS) return;
    lastTakeAt.current = now;
    const next = takeVersionWording(editedText, units, selected.id);
    if (next === null || next === editedText) return;
    setUndoStack((stack) => [...stack.slice(-(UNDO_DEPTH - 1)), editedText]);
    expectedText.current = next;
    scrollWanted.current = true;
    onTakeWording(next);
  }, [selected, units, locked, editedText, onTakeWording]);

  const undo = useCallback(() => {
    if (!undoStack.length || locked) return;
    const previous = undoStack[undoStack.length - 1];
    setUndoStack((stack) => stack.slice(0, -1));
    expectedText.current = previous;
    onTakeWording(previous);
  }, [undoStack, locked, onTakeWording]);

  const renderDifference = (unit: CompareUnit) => {
    const mine = wordsOf(unit.leftText);
    const theirs = wordsOf(unit.rightText);
    const isSelected = selected?.id === unit.id;
    return (
      <span key={unit.id}>
        <button
          type="button"
          data-compare-unit={unit.id}
          data-compare-type={unit.type}
          aria-pressed={isSelected}
          aria-label={`הבדל: אצלך ${mine ? `"${mine}"` : "אין מילים"}, בגרסה ${theirs ? `"${theirs}"` : "אין מילים"}`}
          onClick={() => goTo(differences.findIndex((item) => item.id === unit.id))}
          className={cn(
            "rounded px-0.5 text-start transition-colors",
            unit.type === "punctuation"
              ? "bg-sky-100 text-sky-950 hover:bg-sky-200 dark:bg-sky-500/25 dark:text-sky-50"
              : "bg-amber-200/70 text-amber-950 hover:bg-amber-300 dark:bg-amber-500/30 dark:text-amber-50",
            isSelected && "outline outline-2 outline-offset-1 outline-primary",
          )}
        >
          {theirs || <del className="opacity-70" title="המילים האלה אינן בגרסה">{mine}</del>}
        </button>{" "}
        {isSelected && (
          /* הפעולות מוצגות ליד ההבדל עצמו ולא בסרגל שלמעלה: בדף העורך כל הדף גולל, וסרגל
             בראש העמודה נעלם מהעין אחרי כמה שורות. כך מה שלוחצים עליו תמיד מול העיניים. */
          <span
            data-testid="compare-selected-difference"
            className="mx-1 inline-flex flex-wrap items-center gap-x-2 gap-y-1 rounded-md border border-primary/40 bg-background px-2 py-1 align-middle font-sans shadow-sm"
            style={{ fontSize: 12, lineHeight: 1.5 }}
          >
            <span>
              <span className="text-muted-foreground">אצלך: </span>
              <span className="font-semibold">{mine || "אין כאן מילים"}</span>
            </span>
            <span>
              <span className="text-muted-foreground">בגרסה: </span>
              <span className="font-semibold">{theirs || "אין כאן מילים"}</span>
            </span>
            <button
              type="button"
              disabled={locked}
              onClick={take}
              title={locked ? "הצד נעול. שחרר את הנעילה כדי לקחת נוסח" : undefined}
              className="flex h-6 items-center gap-1 rounded bg-primary px-2 font-medium text-primary-foreground hover:bg-primary/90 disabled:opacity-50"
            >
              <CornerDownLeft className="h-3 w-3" />
              קח את הנוסח מהגרסה
            </button>
            <button
              type="button"
              aria-label="דלג להבדל הבא"
              disabled={position >= differences.length - 1}
              onClick={() => goTo(position + 1)}
              className="flex h-6 items-center gap-0.5 rounded border border-border px-1.5 hover:bg-muted disabled:opacity-40"
            >
              דלג
              <ChevronLeft className="h-3 w-3" />
            </button>
          </span>
        )}
      </span>
    );
  };

  const renderBlock = (block: CompareUnit[], blockIndex: number) => {
    const parts: React.ReactNode[] = [];
    let plain = "";
    const flush = () => {
      if (!plain) return;
      parts.push(<span key={`text-${blockIndex}-${parts.length}`}>{plain}</span>);
      plain = "";
    };
    for (const unit of block) {
      if (shownIds.has(unit.id)) {
        flush();
        parts.push(renderDifference(unit));
      } else {
        plain += unit.rightText;
      }
    }
    flush();
    return (
      // אותו ריווח כמו הגושים של העורך בצד השני (בלי רווח בין גושים), כדי שגוש מול גוש יהיו באותו גובה
      <p key={blockIndex} data-compare-block={blockIndex} className="min-h-[1.4em] py-[1px]">
        {parts}
      </p>
    );
  };

  return (
    <div
      data-testid="editor-version-compare"
      dir="rtl"
      className="flex min-h-0 flex-1 flex-col"
      // תפריט תיקון המילה של העורך רשום על כל אזור הגלילה; כאן אין מילים לתיקון
      onContextMenu={(event) => event.stopPropagation()}
    >
      <div className="space-y-1.5 border-b border-border/40 bg-background/95 px-2 py-2">
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex min-w-0 flex-1 items-center gap-1.5 text-xs">
            <span className="shrink-0 font-medium text-foreground">גרסה להשוואה</span>
            <select
              aria-label="גרסה להשוואה"
              value={version ? version.id : ""}
              onChange={(event) => onVersionChange(event.target.value || null)}
              className="h-7 min-w-0 flex-1 rounded-md border border-input bg-background px-1.5 text-xs"
            >
              <option value="">בחר גרסה…</option>
              {version && !options.some((item) => item.id === version.id) && (
                <option value={version.id}>{optionLabels.get(version.id)}</option>
              )}
              {options.map((item) => (
                <option key={item.id} value={item.id}>{optionLabels.get(item.id)}</option>
              ))}
            </select>
          </label>
          <button
            type="button"
            onClick={onClose}
            className="flex h-7 shrink-0 items-center gap-1 rounded-md border border-border px-2 text-xs hover:bg-muted"
          >
            <X className="h-3 w-3" />
            סיום ההשוואה
          </button>
        </div>

        {units && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
            <span data-testid="compare-difference-count" className="font-medium text-foreground">
              {differences.length
                ? `הבדל ${position + 1} מתוך ${differences.length.toLocaleString("he-IL")}`
                : includePunctuation ? "אין הבדלים" : "אין הבדלים במילים"}
            </span>
            <span className="flex items-center gap-1">
              <button
                type="button"
                disabled={position <= 0}
                onClick={() => goTo(position - 1)}
                className="flex h-6 items-center gap-0.5 rounded border border-border px-1.5 hover:bg-muted disabled:opacity-40"
              >
                <ChevronRight className="h-3 w-3" />
                ההבדל הקודם
              </button>
              <button
                type="button"
                disabled={position < 0 || position >= differences.length - 1}
                onClick={() => goTo(position + 1)}
                className="flex h-6 items-center gap-0.5 rounded border border-border px-1.5 hover:bg-muted disabled:opacity-40"
              >
                ההבדל הבא
                <ChevronLeft className="h-3 w-3" />
              </button>
            </span>
            <label className="flex items-center gap-1 text-muted-foreground">
              <input
                type="checkbox"
                checked={includePunctuation}
                onChange={(event) => { setIncludePunctuation(event.target.checked); setCursor(0); }}
              />
              הצג גם הבדלי פיסוק וניקוד
            </label>
            {undoStack.length > 0 && (
              <button
                type="button"
                disabled={locked}
                onClick={undo}
                className="flex h-6 items-center gap-1 rounded border border-border px-1.5 hover:bg-muted disabled:opacity-40"
              >
                <Undo2 className="h-3 w-3" />
                בטל את הלקיחה האחרונה
              </button>
            )}
          </div>
        )}

        {locked && units && (
          <p className="text-[11px] text-amber-700 dark:text-amber-300">
            הצד הזה נעול, ולכן אי אפשר לקחת נוסח. שחרר את הנעילה כדי לתקן.
          </p>
        )}
      </div>

      <div ref={bodyRef} className="p-4" style={textStyle}>
        {!version && (
          <p className="text-sm text-muted-foreground">
            {options.length
              ? "בחר למעלה גרסה אחרת של התמלול. היא תוצג כאן, וההבדלים מול הטקסט שלך יסומנו בצבע."
              : "אין עדיין גרסה אחרת להשוות אליה. גרסה נוצרת אחרי תיקון, עיבוד או תמלול נוסף של אותה הקלטה."}
          </p>
        )}
        {compare?.tooLarge && (
          <p className="text-sm text-muted-foreground">
            שתי הגרסאות שונות מדי וארוכות מדי להשוואה בתוך העורך. אפשר להשוות אותן במסך ההשוואה, בכפתור "השוואה" שלמעלה.
          </p>
        )}
        {blocks.map(renderBlock)}
      </div>
    </div>
  );
});
