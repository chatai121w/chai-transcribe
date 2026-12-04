/**
 * חלון העוזר החי (03.12.2026): חלון קטן שצף בפינת האתר. בעל האתר כותב לקלוד, וקלוד מדגים
 * באתר עצמו — עם "עצור" ו"המשך", ועם סימון כל לחיצה לפני שהיא קורית.
 * מופיע רק באתר שרץ במחשב הזה (קלוד מחובר רק לשם). ראה server/live_assistant.py.
 */
import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { Button } from '@/components/ui/button';
import { Switch } from '@/components/ui/switch';
import { Loader2, Mic, Minus, MessageSquareText, Pause, PenLine, Play, Send, Smartphone, Square } from 'lucide-react';
import { AnnotationLayer } from '@/components/AnnotationLayer';
import { PhoneDrawingOverlay, type PhoneDrawing, type PhoneStroke, type PhoneText } from '@/components/PhoneDrawingOverlay';
import { captureViewport } from '@/lib/screenCapture';
import { describe, elementAt, summarize } from '@/lib/annotation';
import { assistantCall } from '@/lib/assistantApi';
import { useServerDictation } from '@/hooks/useServerDictation';
import {
  TARGET_EVENT, getAssistantState, installLiveAssistant, liveAssistant, setPaused, setShowClicks, subscribeAssistant,
} from '@/lib/liveAssistant';

interface Row { n: number; role: 'user' | 'assistant' | 'control' | 'step'; text: string; at: string }

const OPEN_KEY = 'live-assistant-open';
const POS_KEY = 'live-assistant-pos';
const PANEL_POS_KEY = 'live-assistant-panel-pos';
const BUBBLE = 44;          // קוטר העיגול
/** תזוזה קטנה מזו היא לחיצה; גדולה ממנה — גרירה. */
const DRAG_PX = 5;

interface Pos { x: number; y: number }

function readPos(key = POS_KEY): Pos | null {
  try {
    const value = JSON.parse(localStorage.getItem(key) || 'null');
    return value && typeof value.x === 'number' && typeof value.y === 'number' ? value : null;
  } catch { return null; }
}

/** שומר עיגול או חלון בתוך המסך, גם אחרי שחלון הדפדפן קטן יותר. */
function clampPos(pos: Pos, width = BUBBLE, height = BUBBLE): Pos {
  return {
    x: Math.min(Math.max(4, pos.x), Math.max(4, window.innerWidth - width - 4)),
    y: Math.min(Math.max(4, pos.y), Math.max(4, window.innerHeight - height - 4)),
  };
}
const POLL_OPEN_MS = 2000;
const POLL_CLOSED_MS = 3000;     // גם ממוזער: הטלפון מבקש צילום ושולח ציורים דרך כאן
/** אחרי כמה זמן בלי תשובה אומרים שכנראה השיחה עם קלוד סגורה. */
const NO_REPLY_MS = 30000;

const call = assistantCall;

export function LiveAssistantPanel() {
  const assistant = useSyncExternalStore(subscribeAssistant, getAssistantState);
  const [open, setOpen] = useState(() => { try { return localStorage.getItem(OPEN_KEY) === '1'; } catch { return false; } });
  const [rows, setRows] = useState<Row[]>([]);
  const [draft, setDraft] = useState('');
  const [online, setOnline] = useState(false);
  const [error, setError] = useState('');
  // דיבור במקום הקלדה: השרת מקליט מהמיקרופון של המחשב ומתמלל (הדפדפן הפנימי חוסם מיקרופון)

  // הכתבה מהטלפון (המקלדת של גוגל): מה שמוכתב שם מופיע כאן בזמן אמת
  const [phoneDraft, setPhoneDraft] = useState('');
  const [phoneLink, setPhoneLink] = useState<{ url: string; qr: string } | null>(null);
  const [phoneOpen, setPhoneOpen] = useState(false);
  // מצב סימון לקלוד: שכבת ציור וסימון מעל האתר (AnnotationLayer)
  const [annotating, setAnnotating] = useState(false);
  // הטלפון כלוח ציור: בקשות צילום מהטלפון, וציור שחוזר משם ומוצג כאן מעל האתר
  const [phoneDrawing, setPhoneDrawing] = useState<PhoneDrawing | null>(null);
  const screenRequestSeen = useRef<number | null>(null);
  const capturing = useRef(false);
  const drawingHandled = useRef<number | null>(null);
  // מתי נשלחה ההודעה שעוד לא נענתה — כדי לומר "כנראה השיחה עם קלוד סגורה" אחרי חצי דקה
  const [waitingSince, setWaitingSince] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [seen, setSeen] = useState(0);
  const last = useRef(0);
  const list = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  // באיזה צד של המסך החלון: עובר לצד השני כשהוא מסתיר את מה שמדגימים
  const [side, setSide] = useState<'left' | 'right'>('left');
  // מיקום העיגול הממוזער: נגרר לכל מקום ונזכר
  const [pos, setPos] = useState<Pos | null>(readPos);
  const drag = useRef<{ startX: number; startY: number; from: Pos; moved: boolean; at?: Pos } | null>(null);
  // מיקום החלון הפתוח: נגרר מהפס העליון ונזכר. בלי מיקום שמור — בפינה, לפי הצד.
  const [panelPos, setPanelPos] = useState<Pos | null>(() => readPos(PANEL_POS_KEY));
  const panelDrag = useRef<{ startX: number; startY: number; from: Pos; width: number; height: number; at?: Pos } | null>(null);

  useEffect(() => { installLiveAssistant(); }, []);

  useEffect(() => {
    const onTarget = (event: Event) => {
      const target = (event as CustomEvent<DOMRect>).detail;
      const mine = box.current?.getBoundingClientRect();
      if (!target || !mine) return;
      const overlaps = target.left < mine.right && target.right > mine.left && target.top < mine.bottom && target.bottom > mine.top;
      if (!overlaps) return;
      // החלון מסתיר את מה שמדגימים: עובר לצד השני של המסך (גם אם נגרר למקום משלו)
      setPanelPos((current) => {
        if (!current) return current;
        const targetOnLeft = target.left + target.width / 2 < window.innerWidth / 2;
        return clampPos({ x: targetOnLeft ? window.innerWidth - mine.width - 16 : 16, y: current.y }, mine.width, mine.height);
      });
      setSide((current) => (current === 'left' ? 'right' : 'left'));
    };
    window.addEventListener(TARGET_EVENT, onTarget);
    return () => window.removeEventListener(TARGET_EVENT, onTarget);
  }, []);

  // לוח הציור בטלפון: (1) הטלפון ביקש צילום — מצלמים את מה שרואים ושולחים לשרת;
  // (2) הגיע ציור מהטלפון — לוקחים אותו (פעם אחת), מציגים כאן, מזהים ליד מה צויר, ושולחים לקלוד.
  async function handleTablet(screenRequest: unknown, waiting: unknown) {
    if (typeof screenRequest === 'number') {
      // לא מצלמים בטעינה; ואחרי הפעלה מחדש של השרת המונה מתחיל מאפס — כל שינוי (לא רק עלייה) הוא בקשה
      if (screenRequestSeen.current == null || screenRequest === 0) screenRequestSeen.current = screenRequest;
      else if (screenRequest !== screenRequestSeen.current && !capturing.current) {
        screenRequestSeen.current = screenRequest;
        capturing.current = true;
        try {
          const shot = await captureViewport();
          await call('/assistant/screen', { method: 'POST', body: JSON.stringify(shot) });
        } catch { /* הטלפון יבקש שוב */ } finally { capturing.current = false; }
      }
    }
    if (typeof waiting === 'number' && waiting !== drawingHandled.current) {
      drawingHandled.current = waiting;
      try {
        const taken = await call('/assistant/tablet/claim', { method: 'POST', body: JSON.stringify({ id: waiting }) });
        const shot = taken.screen?.scroll || { x: 0, y: 0 };
        const toPage = ([x, y]: number[]): [number, number] => [Math.round(x + shot.x), Math.round(y + shot.y)];
        // ליד איזה רכיב: נקודה בדף ← נקודה במסך עכשיו ← הרכיב שם
        const nearAt = (x: number, y: number) => {
          const element = elementAt(x - window.scrollX, y - window.scrollY);
          return element ? describe(element).label.slice(0, 40) : '';
        };
        const strokes: PhoneStroke[] = (taken.strokes || []).map((stroke: { points: number[][]; color: string; width: number }) => ({
          points: stroke.points.map(toPage), color: stroke.color, width: stroke.width,
        }));
        const texts: PhoneText[] = (taken.texts || []).map((word: PhoneText) => {
          const [x, y] = toPage([word.x, word.y]);
          return { ...word, x, y };
        });
        const strokeNear = strokes.map(({ points }) => {
          const xs = points.map(([x]) => x);
          const ys = points.map(([, y]) => y);
          return nearAt((Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2);
        });
        const textNear = texts.map((word) => nearAt(word.x, word.y));
        const page = taken.screen?.page || window.location.pathname;
        setPhoneDrawing({ id: waiting, strokes, texts, note: taken.note || '' });
        toggleOpen(false);          // החלון מתכווץ לעיגול, כדי שהציור כולו ייראה על המסך
        const lines = [summarize(page, [], strokes.map((s, i) => ({ points: s.points, near: strokeNear[i] })), '')
          .replace('סימון מהמסך', 'ציור מהטלפון')];
        texts.forEach((word, i) => lines.push(`כתב על המסך: "${word.text}"${textNear[i] ? ` — ליד "${textNear[i]}"` : ''}`));
        if ((taken.note || '').trim()) lines.push(`הערה: ${taken.note.trim()}`);
        await call('/assistant/message', { method: 'POST', body: JSON.stringify({ text: lines.join('\n'), annotation: {
          source: 'phone', page, screen: taken.screen, note: taken.note || '',
          strokes: strokes.map((s, i) => ({ ...s, near: strokeNear[i] })),
          texts: texts.map((word, i) => ({ ...word, near: textNear[i] })),
        } }) });
      } catch { /* כבר נלקח בחלון אחר */ }
    }
  }

  // הקריאה מהשרת רצה בלולאה קבועה — דרך ההפניה הזו היא תמיד קוראת לגרסה העדכנית של הטיפול
  const tabletRef = useRef(handleTablet);
  tabletRef.current = handleTablet;

  // קריאת היומן: כל שתי שניות כשהחלון פתוח, ולאט יותר כשהוא סגור (בשביל סימן "הודעה חדשה")
  useEffect(() => {
    let stop = false;
    const tick = async () => {
      try {
        const data = await call(`/assistant/messages?after=${last.current}`);
        setOnline(true);
        if (data.messages?.length) {
          const incoming = data.messages as Row[];
          last.current = Math.max(last.current, ...incoming.map((row) => row.n));
          // כל שורה פעם אחת בלבד, גם כששתי קריאות חופפות החזירו אותה
          setRows((current) => {
            const known = new Set(current.map((row) => row.n));
            return [...current, ...incoming.filter((row) => !known.has(row.n))].sort((x, y) => x.n - y.n).slice(-200);
          });
        }
        if (typeof data.paused === 'boolean' && data.paused !== getAssistantState().paused) setPaused(data.paused);
        setPhoneDraft(typeof data.phoneDraft === 'string' ? data.phoneDraft : '');
        void tabletRef.current(data.screenRequest, data.phoneAnnotation);
      } catch {
        setOnline(false);
      }
    };
    void tick();
    const timer = window.setInterval(() => { if (!stop) void tick(); }, open ? POLL_OPEN_MS : POLL_CLOSED_MS);
    return () => { stop = true; window.clearInterval(timer); };
  }, [open]);

  useEffect(() => {
    if (open) {
      setSeen(rows.length);
      list.current?.scrollTo({ top: list.current.scrollHeight });
    }
  }, [open, rows.length]);

  const toggleOpen = (value: boolean) => {
    setOpen(value);
    try { localStorage.setItem(OPEN_KEY, value ? '1' : '0'); } catch { /* בלי אחסון */ }
  };

  // ההודעה האחרונה שלו לא נענתה: זוכרים ממתי, ומעדכנים את השעון כל 5 שניות
  const lastRole = rows.length ? rows[rows.length - 1].role : null;
  useEffect(() => {
    if (lastRole !== 'user') { setWaitingSince(null); return; }
    setWaitingSince((current) => current ?? Date.now());
    const timer = window.setInterval(() => setNow(Date.now()), 5000);
    return () => window.clearInterval(timer);
  }, [lastRole, rows.length]);

  // דיבור במקום הקלדה (משותף עם מצב הסימון): השרת מקליט, מילים חיות, ובסיום הנוסח המדויק
  const dictation = useServerDictation({
    onText: (text) => setDraft((current) => (current.trim() ? `${current.trim()} ${text}` : text)),
    onMessage: setError,
  });
  const mic = dictation.state;
  const micLevel = dictation.level;
  const livePartial = dictation.partial;
  const toggleMic = dictation.toggle;

  // הקישור לטלפון (וקוד מהיר) — רק מהמחשב הזה. renew: קוד סודי חדש, הישן מפסיק לעבוד.
  const [phoneOpenNote, setPhoneOpenNote] = useState('');
  // פותח את דף ההכתבה ישירות בטלפון המחובר, בכתובת שהדפדפן מחשיב מאובטחת — כך המיקרופון מותר בלחיצה
  const openOnPhone = async () => {
    setPhoneOpenNote('פותח בטלפון…');
    try {
      await call(`/assistant/phone/open?port=${window.location.port}`, { method: 'POST' });
      setPhoneOpenNote('נפתח בטלפון. לחץ שם על המיקרופון ודבר (בפעם הראשונה הדפדפן ישאל אם לאשר מיקרופון).');
    } catch (failure) {
      setPhoneOpenNote(failure instanceof Error ? failure.message : 'לא הצלחתי לפתוח בטלפון');
    }
  };

  const togglePhone = async (renew = false) => {
    if (phoneOpen && !renew) { setPhoneOpen(false); return; }
    setPhoneOpen(true);
    try {
      // חומת האש במחשב חוסמת את שרת התמלול מהרשת, ולכן הטלפון נכנס דרך שרת האתר (שמעביר אליו)
      const viaSite = window.location.port ? `?port=${window.location.port}&prefix=/whisper` : '';
      setPhoneLink(await call(`/assistant/phone/link${viaSite}`, renew ? { method: 'POST' } : undefined));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'לא ניתן ליצור קישור לטלפון');
    }
  };

  const send = async () => {
    const text = draft.trim();
    if (!text) return;
    setError('');
    try {
      await call('/assistant/message', { method: 'POST', body: JSON.stringify({ text }) });
      setDraft('');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'השליחה נכשלה');
    }
  };

  const togglePause = async () => {
    const paused = !assistant.paused;
    setPaused(paused);                          // מיד בדף: שום לחיצה לא תצא מכאן והלאה
    if (paused) liveAssistant.clear();
    try { await call('/assistant/state', { method: 'POST', body: JSON.stringify({ paused }) }); } catch { /* הדף כבר עצר */ }
  };

  const unread = rows.slice(seen).filter((row) => row.role === 'assistant').length;
  const waiting = rows.length > 0 && rows[rows.length - 1].role === 'user';
  const silentTooLong = waiting && waitingSince != null && now - waitingSince > NO_REPLY_MS;

  // גרירה חלקה (03.12.2026): בזמן הגרירה מזיזים את הרכיב ישירות, פעם אחת בכל ציור של המסך,
  // בלי לצייר מחדש את כל החלון ובלי הנפשה שרודפת אחרי העכבר. המיקום נשמר רק בשחרור.
  const frame = useRef(0);
  const moveTo = (element: HTMLElement, at: Pos) => {
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => {
      element.style.left = `${at.x}px`;
      element.style.top = `${at.y}px`;
      element.style.right = 'auto';
      element.style.bottom = 'auto';
    });
  };

  const onBubbleDown = (event: React.PointerEvent<HTMLButtonElement>) => {
    const rect = event.currentTarget.getBoundingClientRect();
    drag.current = { startX: event.clientX, startY: event.clientY, from: { x: rect.left, y: rect.top }, moved: false };
    event.currentTarget.setPointerCapture(event.pointerId);
  };
  const onBubbleMove = (event: React.PointerEvent<HTMLButtonElement>) => {
    const state = drag.current;
    if (!state) return;
    const dx = event.clientX - state.startX;
    const dy = event.clientY - state.startY;
    if (!state.moved && Math.hypot(dx, dy) < DRAG_PX) return;
    state.moved = true;
    state.at = clampPos({ x: state.from.x + dx, y: state.from.y + dy });
    moveTo(event.currentTarget, state.at);
  };
  const onBubbleUp = () => {
    const state = drag.current;
    drag.current = null;
    if (!state) return;
    if (!state.moved) {
      // החלון נפתח באותו צד של המסך שבו העיגול נמצא
      if (pos) setSide(pos.x + BUBBLE / 2 > window.innerWidth / 2 ? 'right' : 'left');
      toggleOpen(true);
      return;
    }
    if (state.at) {
      setPos(state.at);
      try { localStorage.setItem(POS_KEY, JSON.stringify(state.at)); } catch { /* בלי אחסון */ }
    }
  };

  // גרירת החלון הפתוח מהפס העליון (לא מכפתור שבתוכו)
  const onPanelDown = (event: React.PointerEvent<HTMLDivElement>) => {
    if ((event.target as HTMLElement).closest('button, input, label, [role="switch"]')) return;
    const rect = box.current?.getBoundingClientRect();
    if (!rect) return;
    panelDrag.current = { startX: event.clientX, startY: event.clientY, from: { x: rect.left, y: rect.top },
      width: rect.width, height: rect.height };
    event.currentTarget.setPointerCapture(event.pointerId);
    event.preventDefault();
  };
  const onPanelMove = (event: React.PointerEvent<HTMLDivElement>) => {
    const state = panelDrag.current;
    if (!state || !box.current) return;
    state.at = clampPos({ x: state.from.x + event.clientX - state.startX, y: state.from.y + event.clientY - state.startY },
      state.width, state.height);
    moveTo(box.current, state.at);
  };
  const onPanelUp = () => {
    const state = panelDrag.current;
    panelDrag.current = null;
    if (!state?.at) return;
    setPanelPos(state.at);
    try { localStorage.setItem(PANEL_POS_KEY, JSON.stringify(state.at)); } catch { /* בלי אחסון */ }
  };

  if (!open) {
    const placed = pos ? clampPos(pos) : null;
    return (
      <>
      {annotating && <AnnotationLayer onClose={() => setAnnotating(false)} />}
      {phoneDrawing && <PhoneDrawingOverlay drawing={phoneDrawing} onClose={() => setPhoneDrawing(null)} />}
      <button type="button" data-live-assistant="button"
        onPointerDown={onBubbleDown} onPointerMove={onBubbleMove} onPointerUp={onBubbleUp}
        onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); toggleOpen(true); } }}
        style={placed ? { left: placed.x, top: placed.y } : undefined}
        className={`fixed ${placed ? '' : 'left-4 bottom-[160px]'} z-[60] h-11 w-11 rounded-full bg-primary text-primary-foreground shadow-lg flex items-center justify-center touch-none cursor-grab active:cursor-grabbing`}
        title="עוזר חי: לחיצה פותחת; אפשר לגרור לכל מקום במסך" aria-label="פתח עוזר חי">
        <MessageSquareText className="h-5 w-5" />
        {unread > 0 && <span className="absolute -top-1 -right-1 h-5 min-w-5 rounded-full bg-amber-500 text-[11px] text-white px-1">{unread}</span>}
        {assistant.paused && <span className="absolute -bottom-1 -right-1 rounded-full bg-red-600 p-0.5"><Pause className="h-3 w-3 text-white" /></span>}
      </button>
      </>
    );
  }

  return (
    <>
    {annotating && <AnnotationLayer onClose={() => setAnnotating(false)} />}
    {phoneDrawing && <PhoneDrawingOverlay drawing={phoneDrawing} onClose={() => setPhoneDrawing(null)} />}
    <div ref={box} data-live-assistant="panel" dir="rtl"
      style={panelPos ? { left: panelPos.x, top: panelPos.y } : undefined}
      className={`fixed ${panelPos ? '' : side === 'left' ? 'left-4 bottom-[160px]' : 'right-4 bottom-[160px]'} z-[60] w-[340px] max-w-[calc(100vw-2rem)] h-[440px] max-h-[70vh] rounded-xl border bg-background shadow-2xl flex flex-col`}>
      <div className="flex items-center gap-2 border-b px-3 py-2 cursor-grab active:cursor-grabbing touch-none select-none"
        title="גרור מכאן כדי להזיז את החלון"
        onPointerDown={onPanelDown} onPointerMove={onPanelMove} onPointerUp={onPanelUp} onPointerCancel={onPanelUp}>
        <span className={`h-2 w-2 rounded-full ${online ? 'bg-emerald-500' : 'bg-red-500'}`} title={online ? 'מחובר לשרת' : 'שרת התמלול כבוי'} />
        <span className="font-semibold text-sm">עוזר חי</span>
        <button type="button" onClick={() => { setAnnotating(true); toggleOpen(false); }} aria-pressed={annotating} aria-label="סמן לקלוד"
          title="סמן לקלוד: מסמנים רכיבים ומציירים על האתר, מוסיפים הערה בכתב או בקול, ושולחים"
          className={`p-1 rounded hover:bg-muted ${annotating ? 'text-primary' : 'text-muted-foreground'}`}>
          <PenLine className="h-4 w-4" />
        </button>
        <button type="button" onClick={() => void togglePhone()} aria-pressed={phoneOpen} aria-label="הכתבה מהטלפון"
          title="הכתבה מהטלפון: סורקים קוד, ומכתיבים עם המקלדת של גוגל"
          className={`p-1 rounded hover:bg-muted ${phoneOpen ? 'text-primary' : 'text-muted-foreground'}`}>
          <Smartphone className="h-4 w-4" />
        </button>
        <Button size="sm" variant={assistant.paused ? 'default' : 'outline'} className="h-7 gap-1 text-xs mr-auto"
          onClick={() => void togglePause()} aria-pressed={assistant.paused}>
          {assistant.paused ? <><Play className="h-3.5 w-3.5" /> המשך</> : <><Pause className="h-3.5 w-3.5" /> עצור</>}
        </Button>
        <button type="button" onClick={() => toggleOpen(false)} aria-label="מזער לעיגול" title="מזער לעיגול קטן שצף (ההדגמה ממשיכה)"
          className="p-1 rounded text-muted-foreground hover:text-foreground hover:bg-muted">
          <Minus className="h-4 w-4" />
        </button>
      </div>
      <label className="flex items-center justify-between gap-2 px-3 py-1.5 text-xs text-muted-foreground border-b">
        הראה לחיצות (מסגרת, סמן וכיתוב לפני כל לחיצה)
        <Switch checked={assistant.showClicks} onCheckedChange={setShowClicks} aria-label="הראה לחיצות" />
      </label>
      {assistant.paused && (
        <div className="px-3 py-1.5 text-xs bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-100">
          ההדגמה עצורה. אפשר לכתוב הוראה או שאלה, ואז "המשך".
        </div>
      )}
      <div ref={list} className="flex-1 min-h-0 overflow-y-auto px-3 py-2 space-y-1.5 text-sm">
        {rows.length === 0 && (
          <p className="text-xs text-muted-foreground leading-relaxed">
            כתוב לי מה להדגים, למשל: "תדגים לי תמלול בדיוק מרבי" או "תראה לי איך מוסיפים פרקים".
            <br />אני עונה רק כשהשיחה איתי פתוחה במחשב. פעולה שעולה כסף — אשאל קודם.
          </p>
        )}
        {rows.map((row) => row.role === 'user' ? (
          <div key={row.n} className="mr-6 rounded-lg bg-primary/10 px-2.5 py-1.5 whitespace-pre-wrap">{row.text}</div>
        ) : row.role === 'assistant' ? (
          <div key={row.n} className="ml-6 rounded-lg bg-muted px-2.5 py-1.5 whitespace-pre-wrap">{row.text}</div>
        ) : row.role === 'step' ? (
          <div key={row.n} className="text-xs text-muted-foreground">▸ {row.text}</div>
        ) : (
          <div key={row.n} className="text-center text-[11px] text-muted-foreground">— {row.text} —</div>
        ))}
        {waiting && !silentTooLong && <div className="text-xs text-muted-foreground animate-pulse">קלוד קורא…</div>}
        {silentTooLong && (
          <div className="rounded-md bg-amber-100 px-2 py-1.5 text-xs text-amber-900 dark:bg-amber-900/40 dark:text-amber-100">
            אין תשובה כבר חצי דקה. כנראה השיחה עם קלוד סגורה במחשב: פתח אותה וכתוב לו "תאזין לעוזר החי".
          </div>
        )}
      </div>
      {phoneOpen && (
        // הקוד המהיר בחלון גדול במרכז המסך — בתוך החלון הקטן הוא היה קטן מדי ונחתך, והטלפון לא זיהה אותו
        <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/50 p-4" data-testid="phone-link"
          onClick={(event) => { if (event.target === event.currentTarget) setPhoneOpen(false); }}>
          <div className="w-[360px] max-w-full rounded-2xl bg-white p-5 text-center text-slate-900 shadow-2xl space-y-3" dir="rtl">
            <p className="text-lg font-semibold">הכתבה מהטלפון</p>
            <p className="text-sm text-slate-600">סרוק במצלמה של הטלפון (באותה רשת ביתית), ואז דבר עם המיקרופון של המקלדת של גוגל.</p>
            {phoneLink?.qr
              ? <div className="mx-auto w-fit [&_svg]:h-[300px] [&_svg]:w-[300px] [&_svg]:max-w-full" dangerouslySetInnerHTML={{ __html: phoneLink.qr }} />
              : <p className="text-sm text-slate-500">טוען קוד…</p>}
            {phoneLink && <p className="break-all select-all text-[11px] text-slate-500" dir="ltr">{phoneLink.url}</p>}
            <div className="flex justify-center gap-2">
              <Button size="sm" onClick={() => setPhoneOpen(false)}>סגור</Button>
              <Button size="sm" variant="outline" onClick={() => void togglePhone(true)}>קוד חדש</Button>
            </div>
            {window.location.port && (
              <div className="space-y-1 border-t pt-3">
                <Button size="sm" variant="secondary" onClick={() => void openOnPhone()}>פתח בטלפון — מיקרופון בלחיצה אחת</Button>
                <p className="text-[11px] text-slate-500">לטלפון שמחובר למחשב בחיבור הפיתוח. שם כפתור המיקרופון עובד בלי מקלדת.</p>
                {phoneOpenNote && <p className="text-xs text-slate-700">{phoneOpenNote}</p>}
              </div>
            )}
            <p className="text-[11px] text-slate-500">"קוד חדש" מבטל את הקישור הקודם.</p>
          </div>
        </div>
      )}
      {phoneDraft && mic === 'idle' && (
        <div className="border-t px-3 py-1.5 text-sm text-muted-foreground italic" aria-live="polite" data-testid="phone-draft">
          <span className="not-italic text-xs">מהטלפון: </span>{phoneDraft}
        </div>
      )}
      {mic !== 'idle' && (
        <div className="border-t px-3 py-1.5 text-sm text-muted-foreground italic min-h-[2rem]" aria-live="polite" data-testid="live-words">
          {mic === 'transcribing'
            ? <span className="not-italic">{livePartial || '…'} <span className="text-xs">(מתמלל בדיוק…)</span></span>
            : (livePartial || <span className="text-xs not-italic">מקשיב… המילים יופיעו כאן תוך כדי דיבור</span>)}
        </div>
      )}
      {error && <div className="px-3 text-xs text-destructive">{error}</div>}
      <div className="flex items-end gap-2 border-t p-2">
        <textarea value={draft} onChange={(event) => setDraft(event.target.value)} rows={2}
          onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); void send(); } }}
          placeholder="כתוב לקלוד…" aria-label="הודעה לקלוד"
          className="flex-1 resize-none rounded-md border bg-background px-2 py-1.5 text-sm focus:outline-none focus:ring-1 focus:ring-primary" />
        <Button size="sm" variant={mic === 'recording' ? 'destructive' : 'outline'} className="relative h-9 w-9 p-0"
          onClick={() => void toggleMic()} disabled={!online || mic === 'transcribing'}
          aria-label={mic === 'recording' ? 'עצור הקלטה ותמלל' : 'דבר במקום להקליד'}
          title={mic === 'recording' ? 'עצור ותמלל' : 'דבר במקום להקליד: המיקרופון של המחשב, תמלול במנוע שלנו (חינם)'}>
          {mic === 'transcribing' ? <Loader2 className="h-4 w-4 animate-spin" /> : mic === 'recording' ? <Square className="h-3.5 w-3.5" /> : <Mic className="h-4 w-4" />}
          {mic === 'recording' && (
            <span className="pointer-events-none absolute inset-0 rounded-md ring-2 ring-red-500"
              style={{ boxShadow: `0 0 0 ${Math.round(micLevel * 8)}px rgba(239,68,68,.35)` }} />
          )}
        </Button>
        <Button size="sm" className="h-9 w-9 p-0" onClick={() => void send()} disabled={!draft.trim() || !online} aria-label="שלח">
          <Send className="h-4 w-4" />
        </Button>
      </div>
    </div>
    </>
  );
}
