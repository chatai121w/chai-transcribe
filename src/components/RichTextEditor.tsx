import { useState, useRef, useCallback, useEffect, useLayoutEffect, useMemo, memo } from "react";
import { flushSync } from "react-dom";
import DOMPurify from "dompurify";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { 
  Copy, Scissors, FileDown, 
  Bold, Italic, Underline, Strikethrough,
  Highlighter, Undo, Redo, Type, 
  AlignRight, AlignCenter, AlignLeft, AlignJustify, 
  Palette, List, ListOrdered, Eraser,
  Maximize2, Minimize2,
  Search, X, ChevronDown, SpellCheck, Save, Trash2, RotateCcw
} from "lucide-react";
import { toast } from "@/hooks/use-toast";
import { FloatingFormatToolbar } from "@/components/FloatingFormatToolbar";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { spellCheckText, type SuspectWord, type SpellSuggestion } from "@/utils/hebrewSpellCheck";
import { learnFromCorrections, type CorrectionEntry } from "@/utils/correctionLearning";
import { WordContextMenu } from "@/components/WordContextMenu";
import { buildSrt, type TimedWord } from "@/lib/srtExport";
import { deleteWordRange, isDeleteRequest } from "@/lib/deleteWordRange";
import { isWordApproved } from "@/lib/personalPronunciationModel";
import { withoutApprovedWords } from "@/lib/spellSuspects";
import { addDictionaryReplacement } from "@/utils/hebrewGrammarDictionary";
import { openPrintWindow } from "@/lib/printDocument";
import { replaceAllTextareaWordOccurrences } from "@/lib/replaceAllWords";
import { htmlToPlain, richTextToPlain } from "@/lib/richTextToPlain";

interface RichTextEditorProps {
  text: string;
  onChange: (text: string) => void;
  onWordCorrected?: (original: string, corrected: string) => void;
  onSaveReplaceOriginal?: () => Promise<void> | void;
  onDuplicateSave?: () => Promise<void> | void;
  /** Controlled horizontal text alignment. When provided together with
   *  `onTextAlignChange`, the alignment buttons broadcast the change to the
   *  parent (so a mirror layout can apply the same alignment to BOTH
   *  columns) instead of running execCommand on the local selection. */
  textAlign?: 'right' | 'left' | 'center' | 'justify';
  onTextAlignChange?: (align: 'right' | 'left' | 'center' | 'justify') => void;
  /** תזמוני המילים האמיתיים, לייצוא כתוביות. בלעדיהם לא נוצר קובץ כתוביות. */
  wordTimings?: TimedWord[] | null;
  /** הזמן בהקלטה של המילה, לפי מספרה בטקסט. */
  getWordTime?: (wordIndex: number) => number | undefined;
  /** קפיצה לזמן בהקלטה. */
  onSeek?: (time: number) => void;
}

/** כמה זמן בלי הקלדה עד שהטקסט נשלח לשאר הדף. */
const TYPING_PAUSE_MS = 250;

const sanitize = (html: string): string => DOMPurify.sanitize(html, {
  ALLOWED_TAGS: ['b', 'i', 'u', 's', 'br', 'p', 'div', 'span', 'ul', 'ol', 'li', 'h1', 'h2', 'h3', 'mark', 'font', 'strong', 'em'],
  ALLOWED_ATTR: ['style', 'color', 'size', 'face', 'dir', 'class', 'data-spell-word'],
});

const prepareHtml = (text: string): string => {
  if (!text) return '';
  if (/<[a-z][\s\S]*>/i.test(text)) return sanitize(text);
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/\n/g, '<br>');
};

// מחוץ לרכיב: בתוכו הוא נוצר מחדש בכל ציור, וכל כפתורי הסרגל נהרסו ונבנו שוב
const ToolBtn = ({ icon: Icon, label, onClick, active, disabled }: {
  icon: React.ElementType; label: string; onClick: () => void; active?: boolean; disabled?: boolean;
}) => (
  <TooltipProvider delayDuration={300}>
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          variant={active ? "secondary" : "ghost"}
          size="sm"
          onClick={onClick}
          disabled={disabled}
          aria-label={label}
          className={cn("h-8 w-8 p-0", active && "bg-accent ring-1 ring-primary/30")}
        >
          <Icon className="w-4 h-4" />
        </Button>
      </TooltipTrigger>
      <TooltipContent side="bottom"><p>{label}</p></TooltipContent>
    </Tooltip>
  </TooltipProvider>
);

export const RichTextEditor = memo(({ text, onChange, onWordCorrected, onSaveReplaceOriginal, onDuplicateSave, textAlign, onTextAlignChange, wordTimings, getWordTime, onSeek }: RichTextEditorProps) => {
  const editorRef = useRef<HTMLDivElement>(null);
  const [showFormatBar, setShowFormatBar] = useState(false);
  const [textColor, setTextColor] = useState("#000000");
  const [fontSize, setFontSize] = useState("16");
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchTerm, setSearchTerm] = useState("");
  const [htmlContent, setHtmlContent] = useState(() => sanitize(prepareHtml(text)));
  /** טקסטים שנשלחו מכאן ועוד לא חזרו כטקסט הנוכחי. */
  const sentTexts = useRef<string[]>([]);
  const textRef = useRef(text);
  textRef.current = text;

  // Spell check state
  const [spellCheckEnabled, setSpellCheckEnabled] = useState(false);
  const [suspectWords, setSuspectWords] = useState<SuspectWord[]>([]);
  const [spellPopup, setSpellPopup] = useState<{
    word: string;
    suggestions: SpellSuggestion[];
    rect: DOMRect;
    spanEl: HTMLElement;
  } | null>(null);
  const [customCorrection, setCustomCorrection] = useState("");
  const spellCheckTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const contextWordRangeRef = useRef<Range | null>(null);
  const [contextWord, setContextWord] = useState("");
  const [contextWordTime, setContextWordTime] = useState<number | undefined>(undefined);
  /** התוכן כפי שהיה כשנכנסו לעריכה, או כשהגיע טקסט חדש מבחוץ. אליו חוזר "בטל את כל השינויים". */
  const startHtml = useRef(htmlContent);

  const highlightColors = [
    "#ffff00", "#00ff00", "#00ffff", "#ff00ff", "#ffa500", "#ff0000",
  ];

  const textColors = [
    "#000000", "#ffffff", "#ff0000", "#0000ff", "#008000", "#800080", "#ff8c00", "#808080",
  ];

  // Sync external text changes (from parent / AI / version restore)
  useEffect(() => {
    const sent = sentTexts.current.indexOf(text);
    if (sent >= 0) {
      // מה שחזר הוא מה שהוקלד כאן; התצוגה כבר מעודכנת
      sentTexts.current.splice(0, sent + 1);
      return;
    }
    sentTexts.current = [];
    const newHtml = sanitize(prepareHtml(text));
    startHtml.current = newHtml;
    setHtmlContent(newHtml);
    if (editorRef.current && editorRef.current.innerHTML !== newHtml) {
      editorRef.current.innerHTML = newHtml;
    }
  }, [text]);

  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;
  const pendingSync = useRef<number | null>(null);

  /** שולח מיד את מה שכתוב עכשיו. */
  const sendContent = useCallback(() => {
    if (pendingSync.current !== null) window.clearTimeout(pendingSync.current);
    pendingSync.current = null;
    if (!editorRef.current) return;
    setHtmlContent(editorRef.current.innerHTML);
    const next = richTextToPlain(editorRef.current);
    // שינוי עיצוב בלבד אינו משנה את הטקסט, ולא יחזור משם כלום. בלי הבדיקה הזאת העדכון
    // הבא מבחוץ (תיקון של בינה מלאכותית, שחזור גרסה) לא היה מוצג בעורך
    if (next === textRef.current) return;
    sentTexts.current.push(next);
    onChangeRef.current(next);
  }, []);

  /** הקלדה: שאר הדף מתעדכן בהפסקה הראשונה, ולא בכל תו. */
  const queueContent = useCallback(() => {
    if (pendingSync.current !== null) window.clearTimeout(pendingSync.current);
    pendingSync.current = window.setTimeout(sendContent, TYPING_PAUSE_MS);
  }, [sendContent]);

  const flushContent = useCallback(() => {
    if (pendingSync.current !== null) flushSync(sendContent);
  }, [sendContent]);

  // שום תו אינו מחכה כשעוזבים: לפני כל לחיצה, קיצור מקלדת עם שליטה או סגירת הדף
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.ctrlKey || event.metaKey) flushContent(); };
    window.addEventListener('pointerdown', flushContent, true);
    window.addEventListener('keydown', onKey, true);
    window.addEventListener('popstate', flushContent, true);
    window.addEventListener('pagehide', flushContent, true);
    window.addEventListener('beforeunload', flushContent, true);
    document.addEventListener('visibilitychange', flushContent, true);
    return () => {
      window.removeEventListener('pointerdown', flushContent, true);
      window.removeEventListener('keydown', onKey, true);
      window.removeEventListener('popstate', flushContent, true);
      window.removeEventListener('pagehide', flushContent, true);
      window.removeEventListener('beforeunload', flushContent, true);
      document.removeEventListener('visibilitychange', flushContent, true);
    };
  }, [flushContent]);
  // היציאה מהרכיב (מעבר לתצוגה אחרת): האלמנט עדיין קיים בשלב הזה
  useLayoutEffect(() => () => { if (pendingSync.current !== null) sendContent(); }, [sendContent]);

  const syncContent = sendContent;

  const execCommand = useCallback((command: string, value?: string) => {
    editorRef.current?.focus();
    document.execCommand(command, false, value);
    syncContent();
  }, [syncContent]);

  const getHtmlForExport = () => {
    return editorRef.current?.innerHTML || htmlContent;
  };

  const handleCopy = () => {
    const sel = window.getSelection();
    const selectedText = sel?.toString() || '';
    if (selectedText) {
      navigator.clipboard.writeText(selectedText);
      toast({ title: "הועתק", description: "הטקסט הנבחר הועתק ללוח" });
    } else {
      navigator.clipboard.writeText(htmlToPlain(htmlContent));
      toast({ title: "הועתק", description: "כל הטקסט הועתק ללוח" });
    }
  };

  const handleCut = () => {
    const sel = window.getSelection();
    if (sel && sel.toString()) {
      navigator.clipboard.writeText(sel.toString());
      execCommand('delete');
      toast({ title: "נגזר", description: "הטקסט הנבחר נגזר" });
    }
  };

  const handleClearFormatting = () => {
    execCommand('removeFormat');
    toast({ title: "עיצוב נוקה", description: "העיצוב הוסר מהטקסט הנבחר" });
  };

  const handleSearch = () => {
    if (!searchTerm || !editorRef.current) return;
    const sel = window.getSelection();
    if (!sel) return;
    
    const textContent = editorRef.current.textContent || '';
    const idx = textContent.toLowerCase().indexOf(searchTerm.toLowerCase());
    if (idx === -1) {
      toast({ title: "לא נמצא", description: `"${searchTerm}" לא נמצא בטקסט` });
      return;
    }

    // Use window.find for highlight
    (window as any).find?.(searchTerm, false, false, true);
  };

  const plainText = useMemo(() => htmlToPlain(htmlContent), [htmlContent]);

  const stats = useMemo(() => ({
    chars: plainText.length,
    words: plainText.split(/\s+/).filter(w => w).length,
    lines: plainText.split('\n').length,
  }), [plainText]);

  // ── Spell Check Logic ──

  const runSpellCheck = useCallback(() => {
    if (!spellCheckEnabled || !editorRef.current) return;
    const plain = editorRef.current.textContent || '';
    // "אשר כנכון (לא לסמן בעתיד)" מבטיח שהמילה לא תסומן יותר. הבדיקה כאן לא הכירה את
    // רשימת המילים המאושרות, ולכן מילה שאושרה בתצוגה המסונכרנת המשיכה להיות מסומנת כאן.
    const suspects = withoutApprovedWords(spellCheckText(plain), isWordApproved);
    setSuspectWords(suspects);
    applySpellCheckMarks(suspects);
  }, [spellCheckEnabled]);

  const applySpellCheckMarks = useCallback((suspects: SuspectWord[]) => {
    const editor = editorRef.current;
    if (!editor) return;

    // Remove existing spell marks
    clearSpellCheckMarks();

    if (suspects.length === 0) return;

    // Build a Set of suspect words for quick lookup
    const suspectMap = new Map<string, SpellSuggestion[]>();
    for (const s of suspects) {
      const clean = s.word.replace(/[^\u0590-\u05FFa-zA-Z0-9]/g, '');
      if (clean) suspectMap.set(clean, s.suggestions);
    }

    // Walk text nodes and wrap suspect words
    const walker = document.createTreeWalker(editor, NodeFilter.SHOW_TEXT);
    const textNodes: Text[] = [];
    let node: Text | null;
    while ((node = walker.nextNode() as Text | null)) {
      textNodes.push(node);
    }

    for (const textNode of textNodes) {
      const nodeText = textNode.textContent || '';
      if (!nodeText.trim()) continue;

      // Skip if parent is already a spell-error span
      if ((textNode.parentElement as HTMLElement)?.classList?.contains('spell-error')) continue;

      const wordRegex = /\S+/g;
      let match: RegExpExecArray | null;
      const fragments: (string | HTMLElement)[] = [];
      let lastIndex = 0;
      let hasMatch = false;

      while ((match = wordRegex.exec(nodeText)) !== null) {
        const raw = match[0];
        const clean = raw.replace(/[^\u0590-\u05FFa-zA-Z0-9]/g, '');
        if (suspectMap.has(clean)) {
          hasMatch = true;
          // Add text before this word
          if (match.index > lastIndex) {
            fragments.push(nodeText.slice(lastIndex, match.index));
          }
          // Create spell-error span
          const span = document.createElement('span');
          span.className = 'spell-error';
          span.setAttribute('data-spell-word', clean);
          span.textContent = raw;
          span.style.textDecoration = 'underline wavy red';
          span.style.textDecorationSkipInk = 'none';
          span.style.textUnderlineOffset = '3px';
          span.style.cursor = 'pointer';
          fragments.push(span);
          lastIndex = match.index + raw.length;
        }
      }

      if (hasMatch) {
        // Add remaining text
        if (lastIndex < nodeText.length) {
          fragments.push(nodeText.slice(lastIndex));
        }
        // Replace the text node with fragments
        const parent = textNode.parentNode;
        if (parent) {
          for (const frag of fragments) {
            if (typeof frag === 'string') {
              parent.insertBefore(document.createTextNode(frag), textNode);
            } else {
              parent.insertBefore(frag, textNode);
            }
          }
          parent.removeChild(textNode);
        }
      }
    }
  }, []);

  const clearSpellCheckMarks = useCallback(() => {
    const editor = editorRef.current;
    if (!editor) return;
    const marks = editor.querySelectorAll('.spell-error');
    marks.forEach(mark => {
      const parent = mark.parentNode;
      if (parent) {
        const textNode = document.createTextNode(mark.textContent || '');
        parent.replaceChild(textNode, mark);
        parent.normalize(); // merge adjacent text nodes
      }
    });
  }, []);

  // Trigger spell-check when enabled or text changes
  useEffect(() => {
    if (!spellCheckEnabled) {
      clearSpellCheckMarks();
      setSuspectWords([]);
      setSpellPopup(null);
      return;
    }
    if (spellCheckTimerRef.current) clearTimeout(spellCheckTimerRef.current);
    spellCheckTimerRef.current = setTimeout(runSpellCheck, 1500);
    return () => { if (spellCheckTimerRef.current) clearTimeout(spellCheckTimerRef.current); };
  }, [spellCheckEnabled, plainText, runSpellCheck, clearSpellCheckMarks]);

  // Handle click on spell-error spans
  useEffect(() => {
    const editor = editorRef.current;
    if (!editor || !spellCheckEnabled) return;

    const handleClick = (e: MouseEvent) => {
      const target = e.target as HTMLElement;
      if (target.classList?.contains('spell-error')) {
        e.preventDefault();
        e.stopPropagation();
        const word = target.getAttribute('data-spell-word') || target.textContent || '';
        const rect = target.getBoundingClientRect();
        
        // Find suggestions for this word
        const suspect = suspectWords.find(s => {
          const clean = s.word.replace(/[^\u0590-\u05FFa-zA-Z0-9]/g, '');
          return clean === word;
        });

        setCustomCorrection(word);
        setSpellPopup({
          word,
          suggestions: suspect?.suggestions || [],
          rect,
          spanEl: target,
        });
      }
    };

    editor.addEventListener('click', handleClick);
    return () => editor.removeEventListener('click', handleClick);
  }, [spellCheckEnabled, suspectWords]);

  // Close popup when clicking outside
  useEffect(() => {
    if (!spellPopup) return;
    const handleOutsideClick = (e: MouseEvent) => {
      const popup = document.getElementById('spell-popup');
      if (popup && !popup.contains(e.target as Node)) {
        setSpellPopup(null);
      }
    };
    setTimeout(() => document.addEventListener('click', handleOutsideClick), 0);
    return () => document.removeEventListener('click', handleOutsideClick);
  }, [spellPopup]);

  const handleSpellCorrection = useCallback((originalWord: string, correctedWord: string, spanEl: HTMLElement) => {
    // Replace in DOM
    const textNode = document.createTextNode(correctedWord);
    spanEl.parentNode?.replaceChild(textNode, spanEl);
    textNode.parentNode?.normalize();

    // Sync content
    syncContent();

    // Save correction to learning system
    const entry: CorrectionEntry = {
      original: originalWord,
      corrected: correctedWord,
      frequency: 1,
      engine: 'spell-check',
      category: 'word',
      confidence: 0.7,
      lastUsed: Date.now(),
      createdAt: Date.now(),
    };
    learnFromCorrections([entry]);
    onWordCorrected?.(originalWord, correctedWord);

    setSpellPopup(null);
    toast({ title: "תוקן ✅", description: `"${originalWord}" → "${correctedWord}"` });

    // Re-run spell check after correction
    if (spellCheckTimerRef.current) clearTimeout(spellCheckTimerRef.current);
    spellCheckTimerRef.current = setTimeout(runSpellCheck, 500);
  }, [syncContent, onWordCorrected, runSpellCheck]);

  const rememberCorrection = useCallback((originalWord: string, correctedWord: string, engine: string, frequency = 1) => {
    const entry: CorrectionEntry = {
      original: originalWord,
      corrected: correctedWord,
      frequency,
      engine,
      category: correctedWord.includes(' ') ? 'phrase' : 'word',
      confidence: 0.7,
      lastUsed: Date.now(),
      createdAt: Date.now(),
    };
    learnFromCorrections([entry]);
    onWordCorrected?.(originalWord, correctedWord);
  }, [onWordCorrected]);

  const captureContextWord = useCallback((event: React.MouseEvent<HTMLDivElement>) => {
    const doc = event.currentTarget.ownerDocument;
    const caret = doc.caretRangeFromPoint?.(event.clientX, event.clientY);
    const node = caret?.startContainer;
    if (!caret || !node || node.nodeType !== Node.TEXT_NODE || !event.currentTarget.contains(node)) {
      contextWordRangeRef.current = null;
      setContextWord('');
      event.preventDefault();
      event.stopPropagation();
      return;
    }

    const value = node.textContent || '';
    const isLetter = (char: string) => /[\u0590-\u05F2a-zA-Z0-9]/.test(char);
    // גרשיים באמצע מילה (רש"י, חז״ל) הם חלק ממנה
    const isWordCharAt = (index: number) => isLetter(value[index] || '')
      || (/["'׳״]/.test(value[index] || '') && isLetter(value[index - 1] || '') && isLetter(value[index + 1] || ''));
    let start = Math.min(caret.startOffset, value.length);
    let end = start;
    if (start === value.length || !isWordCharAt(start)) start--;
    if (start < 0 || !isWordCharAt(start)) {
      contextWordRangeRef.current = null;
      setContextWord('');
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    while (start > 0 && isWordCharAt(start - 1)) start--;
    end = Math.max(end, start + 1);
    while (end < value.length && isWordCharAt(end)) end++;

    const range = doc.createRange();
    range.setStart(node, start);
    range.setEnd(node, end);
    contextWordRangeRef.current = range;
    setContextWord(range.toString());
    if (getWordTime) {
      // מספר המילה: כמה מילים יש לפניה. סימן שצמוד לפניה (גרשיים, סוגר) שייך לאותה מילה
      const before = doc.createRange();
      before.setStart(event.currentTarget, 0);
      before.setEnd(node, start);
      const textBefore = richTextToPlain(before.cloneContents());
      const count = textBefore.split(/\s+/).filter(Boolean).length;
      setContextWordTime(getWordTime(textBefore && !/\s$/.test(textBefore) ? count - 1 : count));
    }
  }, [getWordTime]);

  const handleContextReplace = useCallback((correctedWord: string) => {
    const range = contextWordRangeRef.current;
    const originalWord = contextWord;
    if (!range || !originalWord || !correctedWord.trim() || correctedWord.trim() === originalWord) return;

    // "מחק מילה": התפריט שולח סימן פנימי. בלי הטיפול הזה הסימן עצמו נכתב בטקסט במקום המילה.
    if (isDeleteRequest(correctedWord)) {
      deleteWordRange(range);
      contextWordRangeRef.current = null;
      setContextWord('');
      syncContent();
      toast({ title: "המילה נמחקה", description: `"${originalWord}"` });
      return;
    }

    const doc = range.startContainer.ownerDocument ?? document;
    const replacement = doc.createTextNode(correctedWord.trim());
    range.deleteContents();
    range.insertNode(replacement);
    replacement.parentNode?.normalize();
    contextWordRangeRef.current = null;
    setContextWord('');
    syncContent();
    rememberCorrection(originalWord, correctedWord.trim(), 'context-menu');
    // גם למילון ההחלפות, כמו תיקון מאותו תפריט בתצוגה המסונכרנת. עד עכשיו אותו תיקון
    // לימד את המילון במסך אחד ולא במסך השני, לפי המקום שבו במקרה תיקנו.
    addDictionaryReplacement(originalWord, correctedWord.trim());
    toast({ title: "התיקון נשמר", description: `"${originalWord}" → "${correctedWord.trim()}"` });
  }, [contextWord, rememberCorrection, syncContent]);

  /** מחליף כל מופע של המילה, בתוך הטקסט שעל המסך, כך שהעיצוב והפסקאות נשארים. */
  const handleReplaceAll = useCallback((correctedWord: string) => {
    const editor = editorRef.current;
    const originalWord = contextWord;
    const fixed = correctedWord.trim();
    if (!editor || !originalWord || !fixed || fixed === originalWord) return;
    let count = 0;
    const walker = document.createTreeWalker(editor, NodeFilter.SHOW_TEXT);
    const nodes: Text[] = [];
    while (walker.nextNode()) nodes.push(walker.currentNode as Text);
    for (const node of nodes) {
      const result = replaceAllTextareaWordOccurrences(node.data, originalWord, fixed);
      if (!result.count) continue;
      node.data = result.text;
      count += result.count;
    }
    contextWordRangeRef.current = null;
    setContextWord('');
    if (!count) {
      toast({ title: 'לא נמצאו מופעים נוספים', description: originalWord });
      return;
    }
    syncContent();
    rememberCorrection(originalWord, fixed, 'context-menu-replace-all', count);
    addDictionaryReplacement(originalWord, fixed);
    toast({ title: 'התיקון הוחל בכל הטקסט', description: `${originalWord} → ${fixed} · ${count} מופעים` });
  }, [contextWord, rememberCorrection, syncContent]);

  const hasChanges = htmlContent !== startHtml.current;
  const handleUndoAll = () => {
    if (!editorRef.current || !confirm('לבטל את כל השינויים שנעשו כאן מאז שנכנסת לעריכה?')) return;
    editorRef.current.innerHTML = startHtml.current;
    syncContent();
    toast({ title: 'כל השינויים בוטלו' });
  };

  const handleExportTXT = () => {
    const blob = new Blob([plainText], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `edited-transcript-${Date.now()}.txt`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    toast({ title: "ייצוא הצליח", description: "הקובץ הורד בהצלחה" });
  };

  const handleExportDOCX = () => {
    const richHtml = getHtmlForExport();
    const htmlDoc = `<html xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:w="urn:schemas-microsoft-com:office:word" xmlns="http://www.w3.org/TR/REC-html40">
<head><meta charset="UTF-8">
<!--[if gte mso 9]><xml><w:WordDocument><w:View>Print</w:View></w:WordDocument></xml><![endif]-->
<style>@page{direction:rtl}body{font-family:Arial,sans-serif;direction:rtl;unicode-bidi:embed;line-height:1.8;}</style>
</head><body dir="rtl"><div style="font-family:Arial;">${richHtml}</div></body></html>`;
    const blob = new Blob(['\ufeff' + htmlDoc], { type: 'application/msword' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `edited-transcript-${Date.now()}.doc`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    toast({ title: "ייצוא הצליח", description: "קובץ Word הורד" });
  };

  const handleExportPDF = () => {
    const richHtml = getHtmlForExport();
    // אותה פתיחה של חלון ההדפסה כמו בכפתור הייצוא הכללי (ראה printDocument)
    if (!openPrintWindow(`<!DOCTYPE html><html dir="rtl"><head><meta charset="UTF-8"><title>ייצוא PDF</title><style>body{font-family:Arial,sans-serif;direction:rtl;padding:40px;line-height:1.8}@media print{body{padding:20px}}</style></head><body>${richHtml}</body></html>`)) {
      toast({ title: "שגיאה", description: "יש לאפשר חלונות קופצים ליצוא PDF", variant: "destructive" });
    }
  };

  const handleExportSRT = () => {
    // כתוביות נבנות רק מהתזמונים האמיתיים. עד 01.12.2026 הכפתור הזה המציא זמנים
    // (עשר מילים לכל חמש שניות), והקובץ נראה תקין ולא היה מסונכרן לשום דבר.
    const srtContent = buildSrt(wordTimings);
    if (!srtContent) {
      toast({
        title: "אין תזמונים אמיתיים",
        description: "כתוביות נבנות מהזמנים שבהם המילים נאמרו. תמלל בשרת המקומי או סנכרן את הטקסט לשמע, ואז ייצא שוב.",
        variant: "destructive",
      });
      return;
    }
    const blob = new Blob([srtContent], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `transcript-${Date.now()}.srt`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    toast({ title: "ייצוא הצליח", description: "קובץ SRT (כתוביות) הורד" });
  };

  const cardClass = cn(
    "p-2 transition-all duration-300",
    isFullscreen && "fixed inset-0 z-50 rounded-none overflow-auto bg-background"
  );

  return (
    <Card className={cardClass} dir="rtl">
      <div className="space-y-3">

        {/* === שורת כלים ראשית === */}
        <div className="flex flex-nowrap items-center gap-1 overflow-x-auto overflow-y-hidden border-b pb-3">

          {/* Undo / Redo */}
          <ToolBtn icon={Undo} label="ביטול (Ctrl+Z)" onClick={() => execCommand('undo')} />
          <ToolBtn icon={Redo} label="ביצוע מחדש (Ctrl+Y)" onClick={() => execCommand('redo')} />
          <ToolBtn icon={RotateCcw} label="בטל את כל השינויים מאז הכניסה" onClick={handleUndoAll} disabled={!hasChanges} />

          <Separator orientation="vertical" className="h-6 mx-1" />

          {/* === כפתור T – עיצוב טקסט === */}
          <Popover open={showFormatBar} onOpenChange={setShowFormatBar}>
            <PopoverTrigger asChild>
              <Button
                variant={showFormatBar ? "secondary" : "outline"}
                size="sm"
                className="gap-1 font-bold text-base px-2"
                title="עיצוב טקסט"
              >
                T
                <ChevronDown className="w-3 h-3" />
              </Button>
            </PopoverTrigger>
            <PopoverContent className="w-auto p-3" dir="rtl" align="start">
              <div className="space-y-3">
                {/* Bold / Italic / Underline / Strikethrough */}
                <div className="flex items-center gap-1">
                  <ToolBtn icon={Bold} label="מודגש" onClick={() => execCommand('bold')} />
                  <ToolBtn icon={Italic} label="נטוי" onClick={() => execCommand('italic')} />
                  <ToolBtn icon={Underline} label="קו תחתון" onClick={() => execCommand('underline')} />
                  <ToolBtn icon={Strikethrough} label="קו חוצה" onClick={() => execCommand('strikeThrough')} />
                  <Separator orientation="vertical" className="h-6 mx-1" />
                  <ToolBtn icon={Eraser} label="נקה עיצוב" onClick={handleClearFormatting} />
                </div>

                {/* גודל פונט */}
                <div className="flex items-center gap-2">
                  <Label className="text-xs whitespace-nowrap">גודל:</Label>
                  <select
                    className="h-7 rounded border bg-background px-2 text-xs"
                    value={fontSize}
                    onChange={(e) => {
                      setFontSize(e.target.value);
                      execCommand('fontSize', '7');
                      // Replace font size 7 with actual px
                      if (editorRef.current) {
                        const fonts = editorRef.current.querySelectorAll('font[size="7"]');
                        fonts.forEach(el => {
                          (el as HTMLElement).removeAttribute('size');
                          (el as HTMLElement).style.fontSize = e.target.value + 'px';
                        });
                        syncContent();
                      }
                    }}
                  >
                    {[12, 14, 16, 18, 20, 24, 28, 32, 36, 48].map(s => (
                      <option key={s} value={s}>{s}px</option>
                    ))}
                  </select>
                </div>

                {/* סוג גופן */}
                <div className="flex items-center gap-2">
                  <Label className="text-xs whitespace-nowrap">גופן:</Label>
                  <select
                    className="h-7 rounded border bg-background px-2 text-xs min-w-[100px]"
                    defaultValue=""
                    onChange={(e) => {
                      if (e.target.value) {
                        execCommand('fontName', e.target.value);
                      }
                    }}
                  >
                    <option value="" disabled>בחר גופן</option>
                    {[
                      { value: 'Arial', label: 'Arial' },
                      { value: 'David', label: 'David' },
                      { value: 'Times New Roman', label: 'Times New Roman' },
                      { value: 'Courier New', label: 'Courier New' },
                      { value: 'Georgia', label: 'Georgia' },
                      { value: 'Tahoma', label: 'Tahoma' },
                      { value: 'Verdana', label: 'Verdana' },
                      { value: 'Frank Ruhl Libre', label: 'Frank Ruhl Libre' },
                      { value: 'Miriam', label: 'Miriam' },
                      { value: 'Narkisim', label: 'Narkisim' },
                    ].map(f => (
                      <option key={f.value} value={f.value} style={{ fontFamily: f.value }}>{f.label}</option>
                    ))}
                  </select>
                </div>

                {/* צבע טקסט */}
                <div className="space-y-1">
                  <Label className="text-xs">צבע טקסט:</Label>
                  <div className="flex gap-1.5 flex-wrap">
                    {textColors.map(c => (
                      <button
                        key={c}
                        onClick={() => { setTextColor(c); execCommand('foreColor', c); }}
                        className={cn(
                          "w-6 h-6 rounded border-2 hover:scale-110 transition-transform",
                          textColor === c ? "border-primary ring-1 ring-primary" : "border-border"
                        )}
                        style={{ backgroundColor: c }}
                      />
                    ))}
                    <input
                      type="color"
                      value={textColor}
                      onChange={(e) => { setTextColor(e.target.value); execCommand('foreColor', e.target.value); }}
                      className="w-6 h-6 rounded cursor-pointer border-0 p-0"
                      title="צבע מותאם"
                    />
                  </div>
                </div>

                {/* הדגשה (highlight) */}
                <div className="space-y-1">
                  <Label className="text-xs">צבע הדגשה:</Label>
                  <div className="flex gap-1.5 flex-wrap">
                    {highlightColors.map(c => (
                      <button
                        key={c}
                        onClick={() => execCommand('hiliteColor', c)}
                        className="w-6 h-6 rounded border-2 border-border hover:scale-110 transition-transform"
                        style={{ backgroundColor: c }}
                      />
                    ))}
                  </div>
                </div>

                {/* רשימות */}
                <div className="flex items-center gap-1">
                  <ToolBtn icon={List} label="רשימה" onClick={() => execCommand('insertUnorderedList')} />
                  <ToolBtn icon={ListOrdered} label="רשימה ממוספרת" onClick={() => execCommand('insertOrderedList')} />
                </div>
              </div>
            </PopoverContent>
          </Popover>

          <Separator orientation="vertical" className="h-6 mx-1" />

          {/* === יישור === */}
          {(() => {
            const handleAlign = (a: 'right' | 'left' | 'center' | 'justify') => {
              if (onTextAlignChange) onTextAlignChange(a);
              else execCommand(a === 'right' ? 'justifyRight' : a === 'left' ? 'justifyLeft' : a === 'center' ? 'justifyCenter' : 'justifyFull');
            };
            return (
              <>
                <ToolBtn icon={AlignRight} label="יישור לימין" active={textAlign === 'right'} onClick={() => handleAlign('right')} />
                <ToolBtn icon={AlignCenter} label="מרכוז" active={textAlign === 'center'} onClick={() => handleAlign('center')} />
                <ToolBtn icon={AlignLeft} label="יישור לשמאל" active={textAlign === 'left'} onClick={() => handleAlign('left')} />
                <ToolBtn icon={AlignJustify} label="יישור לשני הצדדים (שני הצדדים)" active={textAlign === 'justify'} onClick={() => handleAlign('justify')} />
              </>
            );
          })()}

          <Separator orientation="vertical" className="h-6 mx-1" />

          {/* העתק / גזור / מחק */}
          <ToolBtn icon={Copy} label="העתק" onClick={handleCopy} />
          <ToolBtn icon={Scissors} label="גזור" onClick={handleCut} />
          <ToolBtn icon={Trash2} label="מחק נבחר" onClick={() => execCommand('delete')} />
          <ToolBtn icon={Eraser} label="נקה הכל" onClick={() => {
            if (editorRef.current) {
              editorRef.current.innerHTML = '';
              syncContent();
              toast({ title: 'הטקסט נוקה' });
            }
          }} />

          {(onSaveReplaceOriginal || onDuplicateSave) && (
            <>
              <Separator orientation="vertical" className="h-6 mx-1" />
              {onSaveReplaceOriginal && (
                <ToolBtn
                  icon={Save}
                  label="שמור והחלף מקור"
                  onClick={() => { void onSaveReplaceOriginal(); }}
                />
              )}
              {onDuplicateSave && (
                <ToolBtn
                  icon={Copy}
                  label="שכפל ושמור"
                  onClick={() => { void onDuplicateSave(); }}
                />
              )}
            </>
          )}

          <Separator orientation="vertical" className="h-6 mx-1" />

          <ToolBtn
            icon={isFullscreen ? Minimize2 : Maximize2}
            label={isFullscreen ? "יציאה ממסך מלא" : "מסך מלא"}
            onClick={() => setIsFullscreen(f => !f)}
          />

          {/* חיפוש */}
          <ToolBtn icon={Search} label="חיפוש" onClick={() => setSearchOpen(o => !o)} active={searchOpen} />

          {/* בדיקת איות */}
          <ToolBtn
            icon={SpellCheck}
            label={spellCheckEnabled ? `בדיקת איות (${suspectWords.length} חשודים)` : "בדיקת איות"}
            onClick={() => setSpellCheckEnabled(v => !v)}
            active={spellCheckEnabled}
          />

          <Separator orientation="vertical" className="h-6 mx-1" />

          {/* ייצוא */}
          <Popover>
            <PopoverTrigger asChild>
              <Button variant="outline" size="sm" className="gap-1 text-xs">
                <FileDown className="w-4 h-4" />
                ייצא
                <ChevronDown className="w-3 h-3" />
              </Button>
            </PopoverTrigger>
            <PopoverContent className="w-auto p-2" dir="rtl">
              <div className="flex flex-col gap-1">
                <Button variant="ghost" size="sm" onClick={handleExportTXT} className="justify-start">TXT</Button>
                <Button variant="ghost" size="sm" onClick={handleExportDOCX} className="justify-start">DOC (Word)</Button>
                <Button variant="ghost" size="sm" onClick={handleExportPDF} className="justify-start">PDF</Button>
                <Button variant="ghost" size="sm" onClick={handleExportSRT} className="justify-start">SRT (כתוביות)</Button>
              </div>
            </PopoverContent>
          </Popover>
        </div>

        {/* === חיפוש === */}
        {searchOpen && (
          <div className="flex items-center gap-2 pb-2 border-b">
            <Input
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder="חפש בטקסט..."
              className="h-8 text-sm max-w-xs"
              dir="rtl"
              onKeyDown={(e) => e.key === 'Enter' && handleSearch()}
            />
            <Button variant="ghost" size="sm" onClick={handleSearch} className="h-8">
              <Search className="w-4 h-4" />
            </Button>
            <Button variant="ghost" size="sm" onClick={() => { setSearchOpen(false); setSearchTerm(""); }} className="h-8">
              <X className="w-4 h-4" />
            </Button>
          </div>
        )}

        {/* === אזור עריכה === */}
        <div className="grid grid-cols-1 gap-4">
          <div className="space-y-1">
              <div className="relative">
                <FloatingFormatToolbar
                  containerRef={editorRef}
                  onExecCommand={execCommand}
                  onSyncContent={syncContent}
                />
                <WordContextMenu
                  word={contextWord}
                  onReplace={handleContextReplace}
                  onReplaceAll={handleReplaceAll}
                  onPlayFrom={onSeek && contextWordTime !== undefined ? () => onSeek(contextWordTime) : undefined}
                >
                <div
                  ref={editorRef}
                  contentEditable
                  dir="rtl"
                  onContextMenuCapture={captureContextWord}
                  className={cn(
                    "rounded-md border border-input bg-background px-4 py-3",
                    "focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2",
                    "overflow-auto max-w-none",
                    isFullscreen ? "min-h-[calc(100vh-200px)]" : "min-h-[500px]"
                  )}
                  style={{
                    fontFamily: 'inherit',
                    fontSize: 'inherit',
                    lineHeight: 'inherit',
                    letterSpacing: 'inherit',
                    wordSpacing: 'inherit',
                    fontWeight: 'inherit',
                    textAlign: textAlign ?? 'right',
                    whiteSpace: 'pre-wrap',
                    wordBreak: 'break-word',
                  }}
                  onInput={queueContent}
                  onBlur={flushContent}
                  suppressContentEditableWarning
                />
                </WordContextMenu>
              </div>
          </div>
        </div>

        {/* === Spell Check Popup === */}
        {spellPopup && (
          <div
            id="spell-popup"
            className="fixed z-[9999] bg-popover border border-border rounded-lg shadow-xl p-3 min-w-[240px] max-w-[320px]"
            dir="rtl"
            style={{
              top: spellPopup.rect.bottom + 8,
              left: Math.min(spellPopup.rect.left, window.innerWidth - 340),
            }}
          >
            <div className="space-y-2">
              {/* Header */}
              <div className="flex items-center justify-between">
                <span className="text-sm font-medium text-destructive" style={{ textDecoration: 'line-through' }}>
                  {spellPopup.word}
                </span>
                <Button variant="ghost" size="sm" className="h-6 w-6 p-0" onClick={() => setSpellPopup(null)}>
                  <X className="w-3 h-3" />
                </Button>
              </div>

              {/* Suggestions */}
              {spellPopup.suggestions.length > 0 && (
                <div className="space-y-1">
                  <Label className="text-xs text-muted-foreground">הצעות:</Label>
                  <div className="flex flex-wrap gap-1">
                    {spellPopup.suggestions.map((s, i) => (
                      <Button
                        key={i}
                        variant="outline"
                        size="sm"
                        className="h-7 text-xs"
                        onClick={() => handleSpellCorrection(spellPopup.word, s.text, spellPopup.spanEl)}
                      >
                        {s.text}
                        {s.source === 'learned' && <span className="mr-1 text-[10px] opacity-60">🧠</span>}
                        {s.source === 'vocabulary' && <span className="mr-1 text-[10px] opacity-60">📖</span>}
                      </Button>
                    ))}
                  </div>
                </div>
              )}

              {/* Custom correction input */}
              <div className="space-y-1">
                <Label className="text-xs text-muted-foreground">תיקון ידני:</Label>
                <div className="flex gap-1">
                  <Input
                    value={customCorrection}
                    onChange={(e) => setCustomCorrection(e.target.value)}
                    className="h-7 text-sm flex-1"
                    dir="rtl"
                    placeholder="הקלד תיקון..."
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && customCorrection.trim() && spellPopup) {
                        handleSpellCorrection(spellPopup.word, customCorrection.trim(), spellPopup.spanEl);
                      }
                    }}
                  />
                  <Button
                    size="sm"
                    className="h-7 text-xs"
                    disabled={!customCorrection.trim() || customCorrection.trim() === spellPopup.word}
                    onClick={() => {
                      if (customCorrection.trim() && spellPopup) {
                        handleSpellCorrection(spellPopup.word, customCorrection.trim(), spellPopup.spanEl);
                      }
                    }}
                  >
                    תקן
                  </Button>
                </div>
              </div>

              {/* Ignore button */}
              <Button
                variant="ghost"
                size="sm"
                className="w-full h-6 text-xs text-muted-foreground"
                onClick={() => {
                  // Remove this specific mark
                  const textNode = document.createTextNode(spellPopup.spanEl.textContent || '');
                  spellPopup.spanEl.parentNode?.replaceChild(textNode, spellPopup.spanEl);
                  textNode.parentNode?.normalize();
                  setSpellPopup(null);
                }}
              >
                התעלם
              </Button>
            </div>
          </div>
        )}

        {/* Spell check status bar */}
        {spellCheckEnabled && (
          <div className="flex items-center gap-2 text-xs text-muted-foreground border rounded-md px-3 py-1.5 bg-muted/30">
            <SpellCheck className="w-3.5 h-3.5" />
            <span>בדיקת איות פעילה</span>
            {suspectWords.length > 0 ? (
              <span className="text-destructive font-medium">{suspectWords.length} מילים חשודות</span>
            ) : (
              <span className="text-green-600">לא נמצאו שגיאות</span>
            )}
            <span className="opacity-50">•</span>
            <span className="opacity-60">לחץ על מילה אדומה לתיקון</span>
          </div>
        )}

        <p className="text-xs text-muted-foreground text-right">
          סמן טקסט ולחץ <strong>T</strong> לעיצוב • יישור • תצוגה מפוצלת
        </p>

        {/* === סטטיסטיקות === */}
        <div className="flex flex-wrap gap-4 text-xs text-muted-foreground border-t pt-3">
          <span>תווים: {stats.chars}</span>
          <span>מילים: {stats.words}</span>
          <span>שורות: {stats.lines}</span>
        </div>
      </div>
    </Card>
  );
});
