/**
 * מצב סימון לקלוד (04.12.2026): שכבה שקופה מעל האתר, כמו לוח ציור. בעל האתר מסמן רכיבים
 * (מקבלים מספר ומסגרת), מצייר בעט, ומוסיף הערה בכתב או בקול — ו"שלח" מעביר לקלוד את הכול:
 * אילו רכיבים בדיוק (טקסט, סוג, מיקום ובורר), מה צויר וליד מה, ומה נאמר.
 * אחרי השליחה הסימונים נשארים על המסך, כדי שקלוד יצלם ויראה אותם.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Eraser, Loader2, Mic, MousePointerClick, PenLine, Send, Square, Undo2, X } from 'lucide-react';
import { assistantCall } from '@/lib/assistantApi';
import { useServerDictation } from '@/hooks/useServerDictation';
import { describe, elementAt, summarize, type Mark, type Stroke } from '@/lib/annotation';

interface Props { onClose: () => void }

export function AnnotationLayer({ onClose }: Props) {
  const [tool, setTool] = useState<'select' | 'pen'>('select');
  const [marks, setMarks] = useState<Mark[]>([]);
  const [strokes, setStrokes] = useState<Stroke[]>([]);
  const [drawing, setDrawing] = useState<Array<[number, number]> | null>(null);
  const [hover, setHover] = useState<DOMRect | null>(null);
  const [editing, setEditing] = useState<number | null>(null);
  const [note, setNote] = useState('');
  const [message, setMessage] = useState('');
  const [sent, setSent] = useState(false);
  const [sending, setSending] = useState(false);
  const [, setTick] = useState(0);
  const order = useRef<Array<'mark' | 'stroke'>>([]);
  const noteInput = useRef<HTMLInputElement>(null);
  // תיבת ההערה של סימון חדש מקבלת מיקוד אחרי שהלחיצה הסתיימה
  useEffect(() => {
    if (editing == null) return;
    const timer = window.setTimeout(() => noteInput.current?.focus(), 30);
    return () => window.clearTimeout(timer);
  }, [editing]);
  const dictation = useServerDictation({
    onText: (text) => setNote((current) => (current.trim() ? `${current.trim()} ${text}` : text)),
    onMessage: setMessage,
  });

  // הסימונים צמודים לרכיבים ולדף: מציירים מחדש בגלילה ובשינוי גודל
  useEffect(() => {
    let frame = 0;
    const redraw = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(() => setTick((n) => n + 1)); };
    window.addEventListener('scroll', redraw, true);
    window.addEventListener('resize', redraw);
    return () => { window.removeEventListener('scroll', redraw, true); window.removeEventListener('resize', redraw); cancelAnimationFrame(frame); };
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape' && editing == null) onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [editing, onClose]);

  const page = (x: number, y: number): [number, number] => [Math.round(x + window.scrollX), Math.round(y + window.scrollY)];

  const onDown = (event: React.PointerEvent<HTMLDivElement>) => {
    if (sent) return;
    if (tool === 'pen') {
      event.currentTarget.setPointerCapture(event.pointerId);
      setDrawing([page(event.clientX, event.clientY)]);
      return;
    }
    // בלי זה הלחיצה מעבירה את המיקוד לדף, ותיבת ההערה שנפתחת מאבדת אותו — וההערה הולכת לאיבוד (נמצא בבדיקה)
    event.preventDefault();
    const element = elementAt(event.clientX, event.clientY);
    if (!element) return;
    const n = marks.length + 1;
    setMarks((current) => [...current, { n, note: '', element, ...describe(element) }]);
    order.current.push('mark');
    setEditing(n);
  };

  const onMove = (event: React.PointerEvent<HTMLDivElement>) => {
    if (drawing) { setDrawing((points) => (points ? [...points, page(event.clientX, event.clientY)] : points)); return; }
    if (tool === 'select' && !sent) {
      const element = elementAt(event.clientX, event.clientY);
      setHover(element ? element.getBoundingClientRect() : null);
    }
  };

  const onUp = () => {
    if (!drawing) return;
    if (drawing.length > 2) {
      const xs = drawing.map(([x]) => x - window.scrollX);
      const ys = drawing.map(([, y]) => y - window.scrollY);
      const center = elementAt((Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2);
      setStrokes((current) => [...current, { points: drawing, near: center ? describe(center).label.slice(0, 40) : '' }]);
      order.current.push('stroke');
    }
    setDrawing(null);
  };

  const undo = () => {
    const last = order.current.pop();
    if (last === 'mark') setMarks((current) => current.slice(0, -1));
    if (last === 'stroke') setStrokes((current) => current.slice(0, -1));
  };

  const clear = () => { setMarks([]); setStrokes([]); order.current = []; setSent(false); setMessage(''); };

  const send = async () => {
    if (!marks.length && !strokes.length && !note.trim()) { setMessage('סמן רכיב, צייר או כתוב הערה לפני השליחה.'); return; }
    setSending(true);
    const path = window.location.pathname;
    const annotation = {
      page: path,
      viewport: { width: window.innerWidth, height: window.innerHeight },
      scroll: { x: Math.round(window.scrollX), y: Math.round(window.scrollY) },
      marks: marks.map(({ element, ...rest }) => {
        const rect = element.getBoundingClientRect();
        return { ...rest, rect: { x: Math.round(rect.x), y: Math.round(rect.y), width: Math.round(rect.width), height: Math.round(rect.height) } };
      }),
      strokes: strokes.map((stroke) => ({ near: stroke.near, points: stroke.points.filter((_, i) => i % 2 === 0) })),
      note: note.trim(),
    };
    try {
      await assistantCall('/assistant/message', { method: 'POST', body: JSON.stringify({ text: summarize(path, marks, strokes, note), annotation }) });
      setSent(true);
      setNote('');
      setMessage('נשלח לקלוד ✓ — הסימונים נשארים על המסך כדי שיראה אותם.');
    } catch (failure) {
      setMessage(failure instanceof Error ? failure.message : 'השליחה נכשלה');
    } finally {
      setSending(false);
    }
  };

  const toSvgPath = (points: Array<[number, number]>) =>
    points.map(([x, y], i) => `${i ? 'L' : 'M'}${x - window.scrollX},${y - window.scrollY}`).join(' ');

  const counts = useMemo(() => `${marks.length} סימונים · ${strokes.length} קווים`, [marks.length, strokes.length]);

  return (
    <>
      {/* השכבה עצמה: לוכדת לחיצות וציור; אחרי שליחה — שקופה ללחיצות, והסימונים נשארים */}
      <div data-annotation="layer" className="fixed inset-0 z-[55]"
        style={{ cursor: sent ? 'default' : tool === 'pen' ? 'crosshair' : 'pointer', pointerEvents: sent ? 'none' : 'auto', touchAction: 'none' }}
        onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerLeave={() => setHover(null)}>
        <svg className="absolute inset-0 h-full w-full" style={{ pointerEvents: 'none' }}>
          {[...strokes.map((s) => s.points), ...(drawing ? [drawing] : [])].map((points, i) => (
            <path key={i} d={toSvgPath(points)} fill="none" stroke="#e11d48" strokeWidth={4} strokeLinecap="round" strokeLinejoin="round" opacity={0.85} />
          ))}
        </svg>
        {hover && tool === 'select' && !sent && (
          <div className="absolute rounded border-2 border-dashed border-sky-500 bg-sky-400/10" style={{ pointerEvents: 'none',
            left: hover.left - 3, top: hover.top - 3, width: hover.width + 6, height: hover.height + 6 }} />
        )}
        {marks.map((mark) => {
          const rect = mark.element.getBoundingClientRect();
          return (
            <div key={mark.n} style={{ pointerEvents: 'none' }}>
              <div className="absolute rounded-md border-[3px] border-amber-500" style={{ left: rect.left - 4, top: rect.top - 4, width: rect.width + 8, height: rect.height + 8 }} />
              <div className="absolute flex h-6 min-w-6 items-center justify-center rounded-full bg-amber-500 px-1.5 text-xs font-bold text-white shadow"
                style={{ left: rect.right - 8, top: rect.top - 14 }}>{mark.n}</div>
              {mark.note && editing !== mark.n && (
                <div className="absolute max-w-[260px] rounded bg-slate-900 px-2 py-1 text-xs text-white shadow" dir="rtl"
                  style={{ left: Math.max(8, rect.left), top: rect.bottom + 6 }}>{mark.note}</div>
              )}
            </div>
          );
        })}
      </div>

      {editing != null && (() => {
        const mark = marks.find((m) => m.n === editing);
        if (!mark) return null;
        const rect = mark.element.getBoundingClientRect();
        return (
          <div data-annotation="note" className="fixed z-[61] flex gap-1 rounded-lg bg-white p-1.5 shadow-xl" dir="rtl"
            style={{ left: Math.max(8, Math.min(window.innerWidth - 300, rect.left)), top: Math.min(window.innerHeight - 50, rect.bottom + 8) }}>
            <input ref={noteInput} autoFocus className="w-56 rounded border px-2 py-1 text-sm text-slate-900" placeholder={`הערה לסימון ${mark.n} (לא חובה)`}
              defaultValue={mark.note} aria-label={`הערה לסימון ${mark.n}`}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === 'Escape') {
                  const value = (event.target as HTMLInputElement).value.trim();
                  setMarks((current) => current.map((m) => (m.n === mark.n ? { ...m, note: value } : m)));
                  setEditing(null);
                }
              }}
              onBlur={(event) => {
                const value = event.target.value.trim();
                setMarks((current) => current.map((m) => (m.n === mark.n ? { ...m, note: value } : m)));
                setEditing(null);
              }} />
          </div>
        );
      })()}

      {/* סרגל הכלים */}
      <div data-annotation="toolbar" dir="rtl"
        className="fixed left-1/2 top-3 z-[61] flex max-w-[calc(100vw-1rem)] -translate-x-1/2 flex-wrap items-center gap-1.5 rounded-xl border bg-background/95 p-2 shadow-2xl backdrop-blur">
        <span className="px-1 text-sm font-semibold">סימון לקלוד</span>
        <Button size="sm" variant={tool === 'select' ? 'default' : 'outline'} className="h-8 gap-1" onClick={() => setTool('select')} disabled={sent}>
          <MousePointerClick className="h-4 w-4" /> סמן רכיב
        </Button>
        <Button size="sm" variant={tool === 'pen' ? 'default' : 'outline'} className="h-8 gap-1" onClick={() => setTool('pen')} disabled={sent}>
          <PenLine className="h-4 w-4" /> עט
        </Button>
        <Button size="sm" variant="ghost" className="h-8 w-8 p-0" onClick={undo} disabled={sent || !order.current.length} aria-label="בטל אחרון" title="בטל אחרון">
          <Undo2 className="h-4 w-4" />
        </Button>
        <Button size="sm" variant="ghost" className="h-8 w-8 p-0" onClick={clear} aria-label="נקה הכול" title="נקה הכול">
          <Eraser className="h-4 w-4" />
        </Button>
        <span className="text-xs text-muted-foreground">{counts}</span>
        {!sent && (
          <>
            <input value={note} onChange={(event) => setNote(event.target.value)} placeholder="הערה כללית (לא חובה)"
              aria-label="הערה כללית לקלוד" className="h-8 w-48 rounded-md border bg-background px-2 text-sm"
              onKeyDown={(event) => { if (event.key === 'Enter') void send(); }} />
            <Button size="sm" variant={dictation.state === 'recording' ? 'destructive' : 'outline'} className="h-8 w-8 p-0"
              onClick={() => void dictation.toggle()} disabled={dictation.state === 'transcribing'}
              aria-label={dictation.state === 'recording' ? 'עצור הקלטה' : 'הערה בקול'} title="הערה בקול">
              {dictation.state === 'transcribing' ? <Loader2 className="h-4 w-4 animate-spin" /> : dictation.state === 'recording' ? <Square className="h-3.5 w-3.5" /> : <Mic className="h-4 w-4" />}
            </Button>
            <Button size="sm" className="h-8 gap-1" onClick={() => void send()} disabled={sending}>
              {sending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />} שלח לקלוד
            </Button>
          </>
        )}
        {sent && <Button size="sm" variant="outline" className="h-8" onClick={() => setSent(false)}>המשך לסמן</Button>}
        <Button size="sm" variant="ghost" className="h-8 w-8 p-0" onClick={onClose} aria-label="סגור את מצב הסימון" title="סגור (Esc)">
          <X className="h-4 w-4" />
        </Button>
        {(dictation.state === 'recording' && dictation.partial) && <span className="w-full text-xs italic text-muted-foreground">{dictation.partial}</span>}
        {message && <span className="w-full text-xs text-muted-foreground">{message}</span>}
      </div>
    </>
  );
}
