/**
 * בדיקת תמלולים (08.12.2026) — בדיקת הטקסט הנכון של הקלטות המבחן מהטלפון, גם כשהמחשב כבוי.
 *
 * שאלה אחת במסך, מהחשודה ביותר: קטע השמע מתחיל לבד, המשפט עם המקום מודגש, וכפתורים גדולים לכל נוסח
 * ("כתבו כך: 5"), ועוד "אחר — הקלד", "לא ברור", "דלג", "ודאי", ו"בטל" לתשובה האחרונה.
 * הנתונים בענן של האתר (review_items / review_answers / review-clips). המחשב מעלה מקומות ומחיל תשובות
 * (scripts/lab/cloud_review_sync.py). בלי חיבור: 30 המקומות הבאים והקטעים שלהם כבר בטלפון, והתשובות
 * נשמרות בטלפון ונשלחות לבד כשהחיבור חוזר.
 * ?dry=1 — ניסיון: קוראים מהענן ולא שומרים. ?mock=1 — ניסיון מהשרת שבמחשב (רשת פרטית בלבד), בלי שמירה.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowLeft, ArrowRight, Ban, Check, MessageCircle, Mic, Send, Square, X, CheckCircle2, ChevronRight, Clock, CloudOff, Cloud, Headphones, List, LogIn, Pause, Pencil, Play,
  Plus, Repeat, RotateCcw, ListChecks, FileText, SkipForward, SlidersHorizontal, Palette, Undo2, Volume2, AlertTriangle, Loader2, Gauge,
} from "lucide-react";
import { supabase } from "@/integrations/supabase/client";
import { playWindow, marginsInClip } from "@/lib/review/clipWindow";
import { makeAnswer, newId, Outbox } from "@/lib/review/outbox";
import { ReviewPlayer } from "@/lib/review/player";
import {
  answerCurrent, answerItem, backTo, reopenItem, currentItem, emptyQueue, mergeItems, next, passCurrent, progress, readingLine, recordingKey, recordings, selectItems,
  checkedLine, checkedRanges, flagsOf, severityOf, type Group, skipCurrent, undoLast, visibleReadings, type MinuteRange, type QueueState,
} from "@/lib/review/queue";
import {
  clipBlob, fetchChat, fetchMockChat, uploadVoice, fetchConflicts, fetchDoneMarks, fetchFullText, fetchMockText, fetchMyAnswers, fetchMockItems, fetchMockRecording, fetchOpenItems, fetchOps, mockAllowed, NotReady, prefetchClips, sendAnswer,
  type ChatMsg, type DoneMark, type OpsRow,
} from "@/lib/review/source";
import { contextFixesInPlace, mergeFixes, moveFixes, piecesText, type Piece } from "@/lib/review/wordfix";
import { addedWords, audioPiece, baseKey, canConfirm, counts as textCounts, expand as expandText, fixKeyOf, fixRuns, isLooseWord, isSuggestion, looseRun, settled, staleSpots, type LocalFixes, type RawChunk, type TextAudio, type TextUnit } from "@/lib/review/fulltext";
import { answerText, buildMinutes, liveAnswers, statusText, type AnswerRow, type HistoryAnswer } from "@/lib/review/history";
import { activeRules, appliesTo, applyText, applyToItems, autoPrefix, hasCondition, isSure, core, coversRule, edges, isRealWord, normalizePair, opNames, resolvedBy, ruleLine, sharedPrefix, staleEdits, type Rule } from "@/lib/review/rules";
import { clipPrune, kvGet, kvSet } from "@/lib/review/storage";
import { reviewPlatform, type MediaAction } from "@/lib/review/platform";
import { canRecord, clock, describeFrom, markOf, snapshotTargets, stampShot, startVoice, type ShotMark, type ShotTarget, type VoiceRec } from "@/lib/review/chatmedia";
import type { AnswerOp, ConflictNote, Reading, ReviewItem, Tier } from "@/lib/review/types";
import "./review/review.css";

const PREF_KEY = "review-prefs";
const SNAP_KEY = "items-snapshot";
const NOTES_KEY = "conflict-notes";
const DONE_KEY = "done-marks";
const OPS_ROWS_KEY = "ops-rows";
const LOCAL_RULES_KEY = "review-rules-local";
const WORD_FIXES_KEY = "review-word-fixes";
const ANSWERS_KEY = "my-answers";
/** בשאלה של דף השמיעה: רק שלוש המילים הקרובות לכל צד אפשר לתקן אחת-אחת (אחריהן אולי מתחיל מקום אחר). */
const LISTEN_NEAR = 3;

function readLocalRules(): { rules: Record<string, Rule[]>; removed: string[] } {
  try {
    const v = JSON.parse(localStorage.getItem(LOCAL_RULES_KEY) || "{}");
    return { rules: v && typeof v.rules === "object" && v.rules ? v.rules : {}, removed: Array.isArray(v?.removed) ? v.removed : [] };
  } catch { return { rules: {}, removed: [] }; }
}
type WordFixes = Record<string, { text: string; opId: string }>;
function readWordFixes(): WordFixes {
  try { const v = JSON.parse(localStorage.getItem(WORD_FIXES_KEY) || "{}"); return v && typeof v === "object" ? v : {}; } catch { return {}; }
}
const SPEEDS = [0.5, 0.6, 0.7, 0.8, 0.9, 1, 1.1, 1.25, 1.5];
const BOOSTS = [0.5, 1, 2, 3, 4, 6];
const REPEATS: [number, string][] = [[1, "פעם אחת"], [2, "פעמיים"], [3, "שלוש"], [0, "בלי סוף"]];
const THEMES: [string, string, string][] = [["paper", "שמנת", "#f7f3ea"], ["white", "לבן", "#ffffff"], ["navy", "כחול כהה", "#0d1526"], ["night", "לילה", "#17150f"]];
/** צבע הפס העליון בכל ערכה (כדי שפסי המערכת של הטלפון יהיו באותו צבע), והאם היא כהה. */
const THEME_BAR: Record<string, [string, boolean]> = { paper: ["#fffdf7", false], white: ["#ffffff", false], navy: ["#142038", true], night: ["#211e17", true] };
const TIER_NAME: Record<Tier, string> = { a: "חשד חזק", b: "עוד לא הוכרע", c: "חשד חלש" };
const TIER_LETTER: Record<Tier, string> = { a: "א", b: "ב", c: "ג" };

interface Prefs {
  theme: string; size: number; rate: number; boost: number; clarity: boolean; repeat: number; auto: boolean;
  certain: boolean; textB: number; textA: number; audioB: number; audioA: number; tier: Tier | "";
  /** רק מקומות שההבדל בהם משמעותי (בינוני ומעלה) — 09.12.2026. */
  onlySig: boolean;
  /** קבוצה מיוחדת: "" הכול, "alone" הטקסט שלנו לבד, "sample" המדגם האקראי. */
  pick: Group;
  /** אחרי תשובה: לעבור לבד לשאלה הבאה (ולהשמיע אותה). כבוי — התשובה נשמרת ונשארים בשאלה (09.12.2026). */
  advance: boolean;
  /** תיקון מילה במילה בתוך נוסח: נגיעה במילה מתקנת רק אותה. נשמר בין פתיחות (09.12.2026). */
  editWords: boolean;
  /** קטע לפי דקות, לכל הקלטה בנפרד (09.12.2026): [מדקה, עד דקה]. נשמר בטלפון יחד עם שאר ההגדרות. */
  ranges: Record<string, [number, number]>;
}
const DEF: Prefs = { theme: "paper", size: 18, rate: 1, boost: 1, clarity: false, repeat: 1, auto: true, certain: false,
  textB: 6, textA: 6, audioB: 0.8, audioA: 0.6, tier: "", onlySig: false, pick: "", advance: true, editWords: false, ranges: {} };

function loadPrefs(): Prefs {
  const base = { ...DEF, theme: reviewPlatform().defaultTheme ?? DEF.theme };
  try { return { ...base, ...(JSON.parse(localStorage.getItem(PREF_KEY) || "{}") as Partial<Prefs>) }; } catch { return base; }
}
const mmss = (t: number | null | undefined) => (t == null ? "—" : `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`);
const clamp = (x: number, a: number, b: number) => Math.max(a, Math.min(b, x));

type Screen = "home" | "start" | "question" | "done";
type Auth = "checking" | "in" | "out";

export default function Review() {
  const navigate = useNavigate();
  const plat = useMemo(reviewPlatform, []);
  const params = useMemo(() => new URLSearchParams(window.location.search), []);
  const MOCK = params.get("mock") === "1" && mockAllowed();
  const DRY = MOCK || params.get("dry") === "1";

  const [auth, setAuth] = useState<Auth>(MOCK ? "in" : "checking");
  const [prefs, setPrefsState] = useState<Prefs>(loadPrefs);
  const [items, setItems] = useState<ReviewItem[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [notes, setNotes] = useState<ConflictNote[]>([]);
  /** התכתבות מתוך האפליקציה (10.12.2026): השיחה שהמחשב שלח, ההודעות שנשלחו מכאן ועוד לא חזרו, והטיוטה */
  const [chat, setChat] = useState<ChatMsg[]>([]);
  const [chatSent, setChatSent] = useState<ChatMsg[]>([]);
  const [chatOpen, setChatOpen] = useState(false);
  const [chatDraft, setChatDraft] = useState("");
  // 10.12.2026: עם ההודעה נוסעים גם צילום של המסך (נלקח ברגע שפותחים את הבועה), נקודה שסומנה עליו, והקלטה קולית
  const [chatShot, setChatShot] = useState<string | null>(null);
  const [chatMark, setChatMark] = useState<ShotMark | null>(null);
  // id: המזהה של ההודעה שההקלטה שייכת לה — אותו מזהה גם בניסיון שליחה חוזר, כדי שלא יישאר קובץ כפול בענן
  const [voice, setVoice] = useState<{ blob: Blob; secs: number; id: string } | null>(null);
  // "starting" / "stopping": המיקרופון נפתח או נסגר עכשיו — הכפתור לא מגיב, כדי שנגיעה כפולה לא תפתח שתי הקלטות או תמחק הקלטה
  const [recPhase, setRecPhase] = useState<null | "starting" | "stopping">(null);
  const recPhaseRef = useRef<null | "starting" | "stopping">(null);
  const chatOpenRef = useRef(false);
  const shotTargets = useRef<ShotTarget[]>([]);
  const chatInputRef = useRef<HTMLTextAreaElement | null>(null);
  const [recSecs, setRecSecs] = useState<number | null>(null);      // null = לא מקליטים עכשיו
  const [chatBusy, setChatBusy] = useState(false);
  const recRef = useRef<{ rec: VoiceRec; started: number; timer: number } | null>(null);
  const [chatSeen, setChatSeen] = useState<string>(() => { try { return localStorage.getItem("review-chat-seen") || ""; } catch { return ""; } });
  const [cloudState, setCloudState] = useState<"ok" | "notready" | "error">("ok");
  const [online, setOnline] = useState(navigator.onLine);
  const [pending, setPending] = useState(0);
  /** גובה הפס העליון (09.12.2026): השאלה והנגן נצמדים מתחתיו כשגוללים אל הבחירות. */
  const topRef = useRef<HTMLElement>(null);
  useEffect(() => {
    const el = topRef.current;
    if (!el || !el.parentElement) return;
    const host = el.parentElement;
    const set = () => host.style.setProperty("--rv-top-h", `${Math.round(el.getBoundingClientRect().height)}px`);
    set();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(set);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const [pendingIds, setPendingIds] = useState<string[]>([]);
  /** מקומות שכבר נענו או נסגרו בענן (רק הקלטה וזמן), ומה שנענה כאן מאז שהדף נפתח — להצגת "כבר נבדקו: דקות…". */
  const [doneMarks, setDoneMarks] = useState<DoneMark[]>([]);
  const [sessionDone, setSessionDone] = useState<Record<string, DoneMark>>({});
  const [screen, setScreen] = useState<Screen>("home");
  const [recording, setRecording] = useState<string | null>(null);
  const [q, setQ] = useState<QueueState>(emptyQueue);
  const [typing, setTyping] = useState(false);
  const [typed, setTyped] = useState("");
  const [expanded, setExpanded] = useState(false);
  const [hit, setHit] = useState<number | null>(null);
  const [extra, setExtra] = useState({ b: 0, a: 0 });
  const [sheet, setSheet] = useState<null | "audio" | "look" | "quick">(null);
  /** החלונית שנפתחת מתחת לסמל המהירות או לסמל העוצמה (09.12.2026) */
  const [drop, setDrop] = useState<null | "spd" | "vol">(null);
  const [rangeDraft, setRangeDraft] = useState({ a: "", b: "" });
  /** חלונית האפשרויות שנפתחת בנגיעה במילה המודגשת: כן, ודאי, לא, אפשרויות, כתיבה (09.12.2026) */
  const [wordPop, setWordPop] = useState<null | { no: boolean; text: string; all?: boolean; after?: boolean; perm?: boolean; byTopic?: boolean;
    /** הכלל יחול רק לפני המילה הבאה; ורמת הכלל: true — "אחוזים גבוהים" (שואל), false — "ודאי". לא נקבע = ברירת המחדל. */
    nextOn?: boolean; ask?: boolean }>(null);
  /** 09.12.2026 — תיקון של מילה מההקשר (לא המקום המודגש), וכללי החלפה לכל ההקלטה ("כל X הוא Y"). */
  const [ctxPop, setCtxPop] = useState<null | { side: "before" | "after"; d: number; word: string; shown: string; text: string; all: boolean;
    /** כשהמילה היא מתוך אחד הנוסחים שבבחירות: מספר הנוסח ומספר המילה בו. */
    opt?: { wi: number };
    /** בכלל לכל השיעור: האות הראשונה, המשותפת לשגויה ולנכונה, אינה חלק מהמילה (רק כשהמשתמש סימן). */
    strip?: boolean;
    /** המילה שלפני המילה הזאת בטקסט, והאם הכלל יחול רק אחריה ("יד" ← רק "יד סולדת"). */
    prev?: string; afterOn?: boolean;
    /** המילה שאחרי המילה הזאת בטקסט, והאם הכלל יחול רק לפניה ("אתה" ← "תתאה" רק לפני "טועה"). */
    next?: string; nextOn?: boolean;
    /** רמת הכלל: true — "אחוזים גבוהים" (שואל), false — "ודאי". לא נקבע = ברירת המחדל לפי המילה. */
    ask?: boolean;
    /** כלל קבוע: יחול בכל השיעורים, ולא רק בזה. */
    perm?: boolean; byTopic?: boolean }>(null);
  /** 09.12.2026 — תיקון מילה במילה בתוך נוסח: המילים שתוקנו ביד גוברות כשמאשרים את הנוסח, ושאר המילים מאושרות כמו שהן. */
  const editWords = prefs.editWords;
  const [optFixes, setOptFixes] = useState<Record<string, string>>({});
  // מילים שנקבעו בתוך תשובה קיימת (10.12.2026): התשובה שעליה הן נקבעו, המילים שלה לפני התיקון, ומספר המילה ← מה שנקבע.
  // נשמר בנפרד מהמילים שנקבעו על השאלה הפתוחה (optFixes), כדי ש"בטל" יחזיר את השאלה בדיוק למה שהייתה.
  const [ansFix, setAnsFix] = useState<Record<string, { opId: string; base: string[]; fixes: Record<number, string> }>>(() => {
    if (DRY) return {};
    try { const v = JSON.parse(localStorage.getItem("review-ans-fix") || "{}"); return v && typeof v === "object" ? v : {}; } catch { return {}; }
  });
  // נשמר בטלפון (נמצא בביקורת): גם אחרי שהאפליקציה נסגרת, המילים שנקבעו בתשובה נשארות קבועות כשבוחרים נוסח אחר
  useEffect(() => {
    if (DRY) return;
    try { localStorage.setItem("review-ans-fix", JSON.stringify(Object.fromEntries(Object.entries(ansFix).slice(-300)))); } catch { /* */ }
  }, [ansFix, DRY]);
  const [rulesOpen, setRulesOpen] = useState(false);
  const [ruleDraft, setRuleDraft] = useState<{ from: string; to: string; prefixes: boolean; strip?: boolean; after?: string; perm?: boolean; byTopic?: boolean;
    /** "רק לפני המילה"; רמת הכלל (true — שואל); ומזהה הכלל שעורכים עכשיו. */
    next?: string; ask?: boolean; edit?: string }>({ from: "", to: "", prefixes: true });
  const [ops, setOps] = useState<OpsRow[]>([]);
  // מצב ניסיון לא קורא ולא כותב את הכללים השמורים בטלפון — כלל של ניסיון לא יגיע לתור האמיתי
  const [localRules, setLocalRules] = useState(() => (DRY ? { rules: {}, removed: [] } : readLocalRules()));
  /** תיקוני מילה שנעשו מאז שהדף נפתח: "מקום|צד|מרחק" ← הטקסט החדש ומזהה הפעולה (לביטול). */
  const [wordFixes, setWordFixes] = useState<WordFixes>(() => (DRY ? {} : readWordFixes()));
  // ---- 09.12.2026: "נבדקו" — מה כבר נענה בהקלטה, לפי השלבים שבוצעו, עם אפשרות לשמוע שוב ולשנות
  /** התשובות מהענן, והתשובות (והביטולים) של הסבב הנוכחי שעוד לא חזרו מהענן. */
  const [histRows, setHistRows] = useState<AnswerRow[]>([]);
  const [sessionLog, setSessionLog] = useState<AnswerRow[]>([]);
  const [startTab, setStartTab] = useState<"todo" | "done" | "text">("todo");
  // ---- 09.12.2026: "התמלול המלא" — כל הטקסט מההתחלה עד הסוף, עם סימון של מה שתוקן, ותיקון של כל מילה מתוכו
  const [textChunks, setTextChunks] = useState<RawChunk[] | null>(null);
  const [textState, setTextState] = useState<"idle" | "loading" | "error">("idle");
  /** מצב ניסיון: ההקלטה שהשרת מגיש, גם כשלא נשאר בה מקום לבדיקה. */
  const [mockRec, setMockRec] = useState<null | { key: string; title: string; setTitle: string }>(null);
  /** השמע המלא של ההקלטה (לנגן של התמלול המלא), והמילה שמושמעת עכשיו: מקום מלאכותי שהנגן הרגיל יודע לנגן. */
  const [textAudio, setTextAudio] = useState<TextAudio | null>(null);
  const [txtItem, setTxtItem] = useState<ReviewItem | null>(null);
  const [onlyFixes, setOnlyFixes] = useState(false);
  /**
   * תצוגה נקייה של התמלול המלא (09.12.2026, בקשת המשתמש): כל הטקסט בלי שום סימון, ורק התיקון האחרון שנעשה מסומן.
   * כשמתקנים במקום הבא, הסימון של הקודם נעלם. הבחירה נשמרת בטלפון.
   */
  const [cleanView, setCleanView] = useState<boolean>(() => { try { return localStorage.getItem("review-ft-clean") === "1"; } catch { return false; } });
  useEffect(() => { try { localStorage.setItem("review-ft-clean", cleanView ? "1" : "0"); } catch { /* */ } }, [cleanView]);
  /** המקום (מספר המילה) של התיקון האחרון שנעשה מהתמלול המלא. */
  const [lastFix, setLastFix] = useState<number | null>(null);
  /** תשובות שניתנו עכשיו בתור הבדיקה, לפי מקום: כדי שהתמלול המלא לא ימשיך להציג את המקום כפתוח (נמצא בביקורת 09.12). */
  const [queueAnswers, setQueueAnswers] = useState<Record<string, { key: string; text: string; rec: string }>>({});
  /** תצוגה של המקומות שעוד לא הוכרעו בלבד (09.12.2026, המשתמש: "איפה הקשים, למה לא רואה אותם"). */
  const [openOnly, setOpenOnly] = useState(false);
  useEffect(() => { setLastFix(null); }, [recording]);
  const [txtPop, setTxtPop] = useState<null | { unit: TextUnit; text: string;
    /** מקום שעוד לא הוכרע: המקום בתור הבדיקה שהתשובה נשמרת עליו. */
    item?: ReviewItem;
    /** "להחליף כך בכל השיעור" (כלל), והמתגים שלו: רק אחרי / רק לפני המילה הצמודה, אחוזים גבוהים, קבוע. */
    all?: boolean; afterOn?: boolean; nextOn?: boolean; ask?: boolean; perm?: boolean; byTopic?: boolean;
    /** הוספת מילים שחסרות בטקסט (09.12.2026, בקשת המשתמש): לפני המילה או אחריה, והמילים עצמן.
        dupOk: המשתמש כבר הוזהר שהמילה כתובה שם, ובחר להוסיף בכל זאת. */
    add?: "before" | "after"; extra?: string; dupOk?: boolean }>(null);
  const [textFixes, setTextFixes] = useState<LocalFixes>(() => {
    if (DRY) return {};
    try { const v = JSON.parse(localStorage.getItem("review-text-fixes") || "{}"); return v && typeof v === "object" ? v : {}; } catch { return {}; }
  });
  useEffect(() => { if (DRY) return; try { localStorage.setItem("review-text-fixes", JSON.stringify(textFixes)); } catch { /* */ } }, [textFixes, DRY]);
  /** לחיצה ארוכה במגע, לחיצה רגילה בעכבר. */
  // eat: הלחיצה הארוכה כבר פתחה חלונית — הנגיעה שנוצרת כשהאצבע עולה לא פותחת עוד אחת (רק היא; נגיעה חדשה מאפסת)
  const lp = useRef<{ timer: number | null; touch: boolean; fired: number; eat: boolean }>({ timer: null, touch: false, fired: 0, eat: false });
  /** פעולות שמחכות בתיבת היציאה (גם אחרי סגירה ופתיחה) — נכנסות ל"נבדקו" כדי ששינוי שעוד לא נשלח לא ייעלם. */
  const [pendingOps, setPendingOps] = useState<AnswerOp[]>([]);
  const histRef = useRef<AnswerRow[]>([]);
  useEffect(() => { histRef.current = histRows; }, [histRows]);
  /** המקומות והתשובות שמחכות, לקריאה מתוך פעולות ארוכות (בלי להפעיל אותן מחדש בכל שינוי). */
  const itemsRef = useRef<ReviewItem[]>([]);
  const pendingRef = useRef<string[]>([]);
  useEffect(() => { itemsRef.current = items; }, [items]);
  useEffect(() => { pendingRef.current = pendingIds; }, [pendingIds]);
  /** נעילה קצרה: נגיעה שנייה בזמן שתשובה נרשמת לא יוצרת תשובה כפולה. */
  const busy = useRef(false);
  /** הדקה הפתוחה בלשונית "נבדקו" (או "moved": תשובות שהמקום שלהן זז). */
  const [openMin, setOpenMin] = useState<number | "moved" | null>(null);
  /** מצב עריכה: עוברים שוב על תשובות של שלב אחד. answers: מקום ← התשובה שבתוקף עליו. */
  const [editMode, setEditMode] = useState<null | { title: string; range: [number, number]; answers: Record<string, { answerId: string; shown: string; certain?: boolean }> }>(null);
  /** תיקונים מהמחשב שבוטלו כאן ועוד לא ירדו מהרשימה שבענן (לפי מזהה התיקון). */
  const [undone, setUndone] = useState<string[]>([]);
  useEffect(() => { if (DRY) return; try { localStorage.setItem(LOCAL_RULES_KEY, JSON.stringify(localRules)); } catch { /* */ } }, [localRules, DRY]);
  useEffect(() => {
    if (DRY) return;
    try { localStorage.setItem(WORD_FIXES_KEY, JSON.stringify(Object.fromEntries(Object.entries(wordFixes).slice(-300)))); } catch { /* */ }
  }, [wordFixes, DRY]);
  // כלל שנוצר כאן וכבר הגיע מהמחשב: העותק המקומי יורד, כדי שלא יחזור אחרי שהכלל יבוטל
  useEffect(() => {
    setLocalRules(v => {
      let changed = false;
      const rules: Record<string, Rule[]> = {};
      for (const [rec, list] of Object.entries(v.rules)) {
        const row = ops.find(o => o.recording === rec);
        const cloud = row?.rules ?? [];
        // עריכה שלא נקלטה במחשב (הכלל בוטל שם, או שעברה חצי שעה ושום דבר לא מחכה לשליחה): העותק המקומי יורד
        const dead = staleEdits(list, row ? cloud : null, pendingRef.current.length > 0, Date.now());
        const left = list.filter(l => !cloud.some(c => coversRule(c, l)) && !dead.includes(l.id));
        if (left.length !== list.length) changed = true;
        if (left.length) rules[rec] = left;
      }
      return changed ? { ...v, rules } : v;
    });
  }, [ops]);
  /** הנושאים של שיעור (גמרא, הלכה...): מה שנקבע כאן ועוד לא חזר מהמחשב, או מה שהמחשב שלח. */
  const [localTopics, setLocalTopics] = useState<Record<string, string[]>>({});
  const topicsOf = useCallback((rec: string | null) => (rec ? localTopics[rec] ?? ops.find(o => o.recording === rec)?.topics ?? [] : []), [localTopics, ops]);
  const rulesOf = useCallback((rec: string) => {
    const cloud = ops.find(o => o.recording === rec)?.rules ?? [];
    // כלל קבוע שנוצר או נערך מתוך שיעור אחר ועוד לא חזר מהמחשב: העותק המקומי שלו חל גם כאן (כלל "לפי נושא" — רק בנושא שלו)
    const mineTopics = topicsOf(rec);
    const elsewhere = Object.entries(localRules.rules).filter(([k]) => k !== rec).flatMap(([, l]) => l.filter(r => r.scope === "global" && appliesTo(r, mineTopics)));
    const mine = localRules.rules[rec] ?? [];
    return activeRules(cloud, [...mine, ...elsewhere.filter(g => !mine.some(m => m.id === g.id))], localRules.removed);
  }, [ops, localRules, topicsOf]);
  /** התור אחרי כללי ההחלפה: מקום שכלל פתר לא נשאל, והנוסחים מוצגים אחרי הכלל. */
  const shown = useMemo(() => applyToItems(items, rulesOf), [items, rulesOf]);
  /** המתג כבוי: התשובה כבר נשמרה, והמעבר לשאלה הבאה מחכה ללחיצה. */
  // certain: התשובה סומנה "ודאי". replaced: התשובה שהייתה כאן לפני שתוקנה בה מילה — "בטל" מחזיר אותה (ולא מוחק את המקום)
  type Prev = { shown: string; certain?: boolean; anchor?: { base: string[]; fixes: Record<number, string> } };
  const [held, setHeld] = useState<null | { state: QueueState; opId: string; itemId: string; shown: string; certain?: boolean; replaced?: Prev }>(null);
  /** השאלות שעברת עליהן בסבב הזה, לפי הסדר — ל"הקודם" (10.12.2026) */
  const [trail, setTrail] = useState<string[]>([]);
  /** התשובה האחרונה, לבדיקות אוטומטיות בלבד (מוצג כתכונה על הדף, לא למשתמש). */
  const [lastOp, setLastOp] = useState("");
  const [lastNames, setLastNames] = useState("");                  // השמות שנשלחו עם התשובה האחרונה (לבדיקות: ההקשר שהוצג)
  const [toast, setToast] = useState<{ text: string; warn?: boolean } | null>(null);
  const [, setTick] = useState(0);
  const [clipState, setClipState] = useState<"none" | "loading" | "ready" | "missing">("none");

  const outbox = useMemo(() => new Outbox(plat.outboxStore, sendAnswer), [plat]);
  const playerRef = useRef<ReviewPlayer | null>(null);
  const clipUrl = useRef<string | null>(null);
  const unlocked = useRef(false);
  const toastTimer = useRef<number>();
  const rootRef = useRef<HTMLDivElement>(null);

  const setPrefs = useCallback((patch: Partial<Prefs>) => {
    setPrefsState(p => {
      const n = { ...p, ...patch };
      try { localStorage.setItem(PREF_KEY, JSON.stringify(n)); } catch { /* */ }
      return n;
    });
  }, []);

  const say = useCallback((text: string, warn = false, ms = 2600) => {
    setToast({ text, warn });
    window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), ms);
  }, []);

  // ------------------------------------------------------------ קובץ ההתקנה למסך הבית: "בדיקת תמלולים" נפתח ישר לכאן
  useEffect(() => {
    const link = document.querySelector<HTMLLinkElement>('link[rel="manifest"]');
    const theme = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
    const appTitle = document.querySelector<HTMLMetaElement>('meta[name="apple-mobile-web-app-title"]');
    const old = { link: link?.getAttribute("href"), theme: theme?.content, title: document.title, appTitle: appTitle?.content };
    link?.setAttribute("href", "/review.webmanifest");
    if (theme) theme.content = "#1f2a44";
    if (appTitle) appTitle.content = "בדיקת תמלולים";
    document.title = "בדיקת תמלולים";
    const touch = document.createElement("link");
    touch.rel = "apple-touch-icon"; touch.href = "/review-192.png"; touch.dataset.review = "1";
    document.head.appendChild(touch);
    return () => {
      if (link && old.link) link.setAttribute("href", old.link);
      if (theme && old.theme) theme.content = old.theme;
      if (appTitle && old.appTitle) appTitle.content = old.appTitle;
      document.title = old.title;
      touch.remove();
    };
  }, []);

  // ------------------------------------------------------------ התחברות (בלי חיבור — לפי ההתחברות השמורה בטלפון)
  useEffect(() => {
    if (MOCK) return;
    let alive = true;
    supabase.auth.getSession().then(({ data }) => { if (alive) setAuth(data.session ? "in" : "out"); })
      .catch(() => { if (alive) setAuth("out"); });
    const { data: sub } = supabase.auth.onAuthStateChange((_e, s) => setAuth(s ? "in" : "out"));
    return () => { alive = false; sub.subscription.unsubscribe(); };
  }, [MOCK]);

  // ------------------------------------------------------------ הנגן
  useEffect(() => {
    const p = new ReviewPlayer({ rate: prefs.rate, boost: prefs.boost, clarity: prefs.clarity, repeat: prefs.repeat });
    playerRef.current = p;
    const off = p.onChange(() => setTick(t => (t + 1) % 1e9));
    return () => { off(); p.destroy(); if (clipUrl.current) URL.revokeObjectURL(clipUrl.current); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ------------------------------------------------------------ חיבור, תיבת היציאה
  const refreshPending = useCallback(async () => {
    const list = await outbox.pending();
    setPending(list.length);
    setPendingOps(list);
    setPendingIds(list.filter(o => o.kind !== "undo").map(o => o.item_id));
    plat.onPending?.(list.length);
  }, [outbox, plat]);

  const flush = useCallback(async () => {
    if (DRY) return;
    const r = await outbox.flush();
    if (r.dropped.length) say(`תשובה לא נשמרה: ${r.dropped[0].reason}`, true, 5000);
    await refreshPending();
  }, [DRY, outbox, refreshPending, say]);

  useEffect(() => {
    void refreshPending();
    const off = outbox.onChange(() => { void refreshPending(); });
    const on = () => { setOnline(true); void flush(); };
    const offl = () => setOnline(false);
    window.addEventListener("online", on);
    window.addEventListener("offline", offl);
    return () => { off(); window.removeEventListener("online", on); window.removeEventListener("offline", offl); };
  }, [outbox, flush, refreshPending]);

  // ------------------------------------------------------------ טעינת המקומות: קודם מהטלפון, אחר כך מהענן
  const load = useCallback(async (quiet = false) => {
    if (MOCK) {
      void fetchMockRecording().then(setMockRec).catch(() => undefined);
      try { setItems(await fetchMockItems()); setCloudState("ok"); } catch (e) { setCloudState("error"); if (!quiet) say((e as Error).message, true, 6000); }
      setLoaded(true);
      return;
    }
    if (!navigator.onLine) { setLoaded(true); return; }
    try {
      const fresh = await fetchOpenItems();
      setItems(fresh);
      setCloudState("ok");
      await kvSet(SNAP_KEY, fresh);
      fetchConflicts().then(n => { setNotes(n); void kvSet(NOTES_KEY, n); }).catch(() => undefined);
      fetchDoneMarks().then(d => { setDoneMarks(d); void kvSet(DONE_KEY, d); }).catch(() => undefined);
      fetchOps().then(o => { setOps(o); void kvSet(OPS_ROWS_KEY, o); }).catch(() => undefined);
      fetchChat().then(setChat).catch(() => undefined);
      fetchMyAnswers().then(a => { setHistRows(a); void kvSet(ANSWERS_KEY, a); }).catch(() => undefined);
      // קטעים של מקומות שכבר לא בתור — נמחקים מהטלפון
      // נשארים גם הקטעים של מקומות שכבר נענו ("נבדקו"), כדי שאפשר יהיה לשמוע אותם שוב גם בלי חיבור
      void clipPrune(new Set([...fresh.map(i => i.clip_path), ...histRef.current.map(r => r.item?.clip_path)].filter(Boolean) as string[]))
        // הקטעים של המקומות הראשונים בתור — כבר עכשיו, כדי שהבדיקה תעבוד גם אם החיבור ייפול
        .then(() => prefetchClips(fresh.slice(0, plat.prefetch).map(i => i.clip_path).filter(Boolean) as string[]));
    } catch (e) {
      if (e instanceof NotReady) setCloudState("notready");
      else { setCloudState("error"); if (!quiet) say("אין חיבור לענן — עובדים עם מה שכבר בטלפון", true, 4000); }
    } finally {
      setLoaded(true);
    }
  }, [MOCK, say, plat]);

  useEffect(() => {
    if (auth !== "in") return;
    let alive = true;
    (async () => {
      if (!MOCK) {
        const snap = await kvGet<ReviewItem[]>(SNAP_KEY);
        if (alive && snap?.length) { setItems(snap); setLoaded(true); }
        const n = await kvGet<ConflictNote[]>(NOTES_KEY);
        if (alive && n) setNotes(n);
        const d = await kvGet<DoneMark[]>(DONE_KEY);
        if (alive && d) setDoneMarks(d);
        const o = await kvGet<OpsRow[]>(OPS_ROWS_KEY);
        if (alive && o) setOps(o);
        const h = await kvGet<AnswerRow[]>(ANSWERS_KEY);
        if (alive && h) setHistRows(h);
      }
      await load(true);
      void flush();
    })();
    const iv = window.setInterval(() => { if (!document.hidden) { void flush(); void load(true); } }, 60000);
    const vis = () => { if (!document.hidden) { void flush(); void load(true); } };
    document.addEventListener("visibilitychange", vis);
    return () => { alive = false; window.clearInterval(iv); document.removeEventListener("visibilitychange", vis); };
  }, [auth, MOCK, load, flush]);

  // קטע לפי דקות של ההקלטה שנבחרה (null = כל ההקלטה)
  const rangeOf = useCallback((key: string | null): MinuteRange => (key && prefs.ranges?.[key]) || null, [prefs.ranges]);
  const range = rangeOf(recording);
  // רשימה חדשה → התור מתעדכן (בלי להקפיץ את השאלה הנוכחית)
  const selected = useMemo(() => selectItems(shown, recording, prefs.tier, range, prefs.onlySig, prefs.pick), [shown, recording, prefs.tier, range, prefs.onlySig, prefs.pick]);
  useEffect(() => {
    if (!recording || editMode) return;                               // במצב עריכה התור הוא התשובות של השלב, לא המקומות הפתוחים
    setQ(s => mergeItems(s, selected, pendingIds));
  }, [selected, recording, pendingIds, editMode]);

  const cur = currentItem(q);
  useEffect(() => {
    if (screen !== "question" || cur) return;
    // השאלה ירדה מהתור (כלל פתר אותה, או שהמחשב סגר אותה): מנקים את המצב שלה, כדי ש"נשמר" שלה לא יישאר על השאלה הבאה
    resetQuestion();
    const s = next(q);
    if (s.current) setQ(s); else { playerRef.current?.stop(); setScreen("done"); }
  }, [screen, cur, q]);   // eslint-disable-line react-hooks/exhaustive-deps
  // תשובה שמחכה שייכת תמיד לשאלה שמוצגת. אם השאלה התחלפה בלי לחיצה — התשובה נשארת שמורה, ורק השורה יורדת
  useEffect(() => { if (held && cur && held.itemId !== cur.id) setHeld(null); }, [held, cur]);
  // מצב עריכה (תוקן 09.12 אחרי ביקורת): התשובה הישנה מוצגת בשורה משלה, עם "השאר" ו"מחק תשובה". היא לא נכנסת
  // ל"נשמר" ולא לרשימת הביטולים, ולכן "בטל" מבטל רק תשובה שניתנה עכשיו, ולעולם לא תשובה שרק עברו עליה.
  useEffect(() => { if (editMode && screen === "home") setEditMode(null); }, [editMode, screen]);

  // ------------------------------------------------------------ הורדה מראש של הקטעים הבאים (באתר 30, באפליקציה 50)
  useEffect(() => {
    if (MOCK || !online || screen !== "question") return;
    const ids = [q.current, ...q.order].filter(Boolean).slice(0, plat.prefetch) as string[];
    const paths = ids.map(id => q.byId[id]?.clip_path).filter(Boolean) as string[];
    let stop = false;
    void prefetchClips(paths, () => stop);
    return () => { stop = true; };
  }, [MOCK, online, screen, q.current, q.order, q.byId, plat]);

  // ------------------------------------------------------------ השמעה
  /** לאיזה מקום שייך הקטע שטעון עכשיו בנגן, ומאיזה קובץ. */
  const clipFor = useRef<string | null>(null);
  const clipFile = useRef<string | null>(null);
  /** "עוד לפני / אחרי": הערך העדכני, האם מחזיקים עכשיו לחיצה ארוכה, והשעונים שלה. */
  const extraRef = useRef(extra);
  const holding = useRef(false);
  const holdState = useRef<{ wait: number | null; rep: number | null; did: boolean }>({ wait: null, rep: null, did: false });
  const windowFor = useCallback((it: ReviewItem) => playWindow(
    { t0: it.t0, t1: it.t1, clip_t0: it.clip_t0, clip_t1: it.clip_t1, hasClip: !it.audio_url },
    prefs.audioB + extra.b, prefs.audioA + extra.a), [prefs.audioB, prefs.audioA, extra]);

  const loadClip = useCallback(async (it: ReviewItem): Promise<boolean> => {
    const p = playerRef.current!;
    clipFor.current = null; clipFile.current = null;
    if (it.audio_url) { p.setSource(it.audio_url); setClipState("ready"); clipFor.current = it.id; clipFile.current = it.audio_url; return true; }
    if (!it.clip_path) { setClipState("missing"); return false; }
    setClipState("loading");
    const blob = await clipBlob(it.clip_path, navigator.onLine);
    if (!blob) { setClipState("missing"); return false; }
    if (clipUrl.current) URL.revokeObjectURL(clipUrl.current);
    clipUrl.current = URL.createObjectURL(blob);
    p.setSource(clipUrl.current);
    setClipState("ready");
    clipFor.current = it.id; clipFile.current = it.clip_path;
    return true;
  }, []);

  const playCur = useCallback(async () => {
    const it = currentItem(q);
    const p = playerRef.current;
    if (!it || !p) return;
    const w = windowFor(it);
    if (!w) { say("אין זמן למקום הזה", true); return; }
    if ((clipState !== "ready" || clipFor.current !== it.id) && !(await loadClip(it))) { say("קטע השמע עוד לא הורד", true); return; }
    await p.playWindow(w[0], w[1]);
  }, [q, windowFor, clipState, loadClip, say]);
  const play = playCur;
  /** השמעה של מקום שאינו השאלה המוצגת (מתוך הטקסט המלא). */
  const playItem = async (it: ReviewItem) => {
    const p = playerRef.current;
    if (!p) return;
    unlocked.current = true;
    p.unlock();
    const w = windowFor(it);
    if (!w) { say("אין זמן למקום הזה", true); return; }
    // מילים סמוכות בתמלול המלא יושבות באותו קובץ שמע: לא טוענים אותו שוב בכל נגיעה
    const file = it.clip_path ?? it.audio_url ?? it.id;
    if (clipFile.current !== file && !(await loadClip(it))) { say("קטע השמע עוד לא הורד. צריך חיבור בפעם הראשונה", true, 4200); return; }
    clipFor.current = it.id;
    await p.playWindow(w[0], w[1]);
  };

  // שאלה חדשה → טוענים את הקטע, ומשמיעים לבד
  useEffect(() => {
    if (screen !== "question" || !cur) return;
    let alive = true;
    playerRef.current?.stop();
    playerRef.current?.setLoop(false);
    setClipState("none");
    rootRef.current?.scrollTo({ top: 0 });
    (async () => {
      const ok = await loadClip(cur);
      if (!alive || !ok || !prefs.auto || !unlocked.current) return;
      const w = windowFor(cur);
      if (w) await playerRef.current!.playWindow(w[0], w[1]);
    })();
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [screen, cur?.id]);

  // "עוד לפני / אחרי" — משמיעים מחדש עם החלון הרחב
  useEffect(() => {
    extraRef.current = extra;
    if (!(extra.b || extra.a) || holding.current) return;            // בזמן לחיצה ארוכה לא משמיעים מחדש בכל שנייה שנוספת
    if (txtItem && screen === "start" && startTab === "text") void playItem(txtItem); else void play();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [extra]);
  // יוצאים מהתמלול המלא (לשונית אחרת, מסך אחר, הקלטה אחרת): הנגן שלו נסגר
  useEffect(() => {
    if (txtItem && !(screen === "start" && startTab === "text")) { playerRef.current?.stop(); setTxtItem(null); setExtra({ b: 0, a: 0 }); }
  }, [screen, startTab, txtItem]);
  useEffect(() => { setTxtItem(null); setTextAudio(null); }, [recording]);

  // ------------------------------------------------------------ מעבר בין מסכים
  const openRecording = (key: string) => {
    const r = rangeOf(key);
    setRecording(key);
    setRangeDraft(r ? { a: String(r[0]), b: String(r[1]) } : { a: "", b: "" });
    setQ(mergeItems(emptyQueue(), selectItems(shown, key, prefs.tier, r, prefs.onlySig, prefs.pick), pendingIds));
    setEditMode(null);
    setStartTab("todo");
    setOpenMin(null);
    setScreen("start");
  };
  // הקלטה אחרת: הטקסט של הקודמת יורד, ומה ששמור בטלפון להקלטה הזאת נטען (בלי רשת) — לפיו מסמנים מראש את רמת הכלל
  useEffect(() => {
    setTextChunks(null);
    if (!recording || MOCK) return;
    let alive = true;
    void kvGet<RawChunk[]>(`text:${recording}`).then(hit => { if (alive && hit?.length) setTextChunks(c => c ?? hit); }).catch(() => undefined);
    return () => { alive = false; };
  }, [recording, MOCK]);
  // הטקסט המלא נטען כשפותחים את הלשונית: קודם מה ששמור בטלפון, ואחר כך מהענן (או מהמחשב, במצב ניסיון)
  useEffect(() => {
    if (!recording) return;                                          // נטען בכניסה להקלטה ובכל מעבר לשונית: לפיו סופרים מילים שעוד לא הוכרעו
    let alive = true;
    const [setId, itemId] = recording.split("/");
    setTextState("loading");
    (async () => {
      const cacheKey = `text:${recording}`;
      if (!MOCK) {
        const hit = await kvGet<RawChunk[]>(cacheKey); if (alive && hit?.length) setTextChunks(hit);
        const snd = await kvGet<TextAudio>(`textaudio:${recording}`); if (alive && snd) setTextAudio(a => a ?? snd);
      }
      try {
        const got = MOCK ? await fetchMockText(recording) : await fetchFullText(setId, itemId);
        if (!alive) return;
        const fresh = got.chunks;
        setTextAudio(got.audio);
        if (!MOCK && got.audio) void kvSet(`textaudio:${recording}`, got.audio);
        setTextChunks(fresh);
        setTextState("idle");
        if (!MOCK) void kvSet(cacheKey, fresh);
        // תיקון מקומי שהמחשב כבר החיל — יורד מהרשימה המקומית
        setTextFixes(f => { const gone = settled(fresh, recording, f); if (!gone.length) return f; const c = { ...f }; gone.forEach(k => delete c[k]); return c; });
        // תשובה על מקום פתוח שלא נקלטה במחשב (המקום עדיין פתוח אחרי חצי שעה, ואין מה שמחכה לשליחה): הסימון יורד
        setTextFixes(f => { const gone = staleSpots(f, new Set(itemsRef.current.filter(i => i.status === "open").map(i => i.id)), new Set(pendingRef.current), Date.now());
          if (!gone.length) return f; const c = { ...f }; gone.forEach(k => delete c[k]); return c; });
      } catch { if (alive) setTextState("error"); }
    })();
    return () => { alive = false; };
  }, [startTab, recording, MOCK]);
  /** במגע: לחיצה ארוכה פותחת את התיקון (open), ונגיעה קצרה משמיעה את המילה (tap). גלילה אינה נגיעה. בעכבר: לחיצה פותחת. */
  const pressProps = (open: () => void, tap?: () => void) => ({
    onPointerDown: (e: { pointerType: string }) => {
      lp.current.touch = e.pointerType !== "mouse";
      if (lp.current.timer) window.clearTimeout(lp.current.timer);
      if (lp.current.touch) lp.current.timer = window.setTimeout(() => { lp.current.timer = null; try { if (navigator.vibrate) navigator.vibrate(15); } catch { /* */ } open(); }, 450);
    },
    onPointerUp: () => { if (lp.current.timer) { window.clearTimeout(lp.current.timer); lp.current.timer = null; if (lp.current.touch && tap) tap(); } },
    onPointerLeave: () => { if (lp.current.timer) { window.clearTimeout(lp.current.timer); lp.current.timer = null; } },
    onPointerCancel: () => { if (lp.current.timer) { window.clearTimeout(lp.current.timer); lp.current.timer = null; } },
    onClick: () => { if (!lp.current.touch) open(); },
    onContextMenu: (e: { preventDefault: () => void }) => e.preventDefault(),
  });
  /** מילה במקום המודגש (10.12.2026, בקשת המשתמש): לחיצה ארוכה פותחת את העריכה של המילה; נגיעה קצרה עוברת הלאה ופותחת את החלונית של כל המקום. */
  const holdStart = useRef({ x: 0, y: 0 });
  const wordHold = (open: () => void) => {
    const start = holdStart;
    const clear = () => { if (lp.current.timer) { window.clearTimeout(lp.current.timer); lp.current.timer = null; } };
    return {
      onPointerDown: (e: { pointerType: string; clientX: number; clientY: number }) => {
        clear();
        lp.current.eat = false;
        lp.current.touch = e.pointerType !== "mouse";
        if (!lp.current.touch) return;                                // עכבר: לחיצה רגילה = כל המקום; לחיצה ימנית = המילה
        start.current = { x: e.clientX, y: e.clientY };
        lp.current.timer = window.setTimeout(() => { lp.current.timer = null; lp.current.fired = Date.now(); lp.current.eat = true; try { if (navigator.vibrate) navigator.vibrate(15); } catch { /* */ } open(); }, 450);
      },
      // גלילה שמתחילה על מילה אינה לחיצה ארוכה: תזוזה של יותר מ-10 פיקסלים מבטלת
      onPointerMove: (e: { clientX: number; clientY: number }) => { if (lp.current.timer && Math.hypot(e.clientX - start.current.x, e.clientY - start.current.y) > 10) clear(); },
      onPointerUp: clear, onPointerLeave: clear, onPointerCancel: clear,
      onContextMenu: (e: { preventDefault: () => void; stopPropagation: () => void }) => { e.preventDefault(); if (!lp.current.touch) { e.stopPropagation(); open(); } },
    };
  };
  /** הטקסט המלא כפי שהוא מוצג: מה שהמחשב שלח, ומעליו מה שתוקן או אושר בטלפון ועוד מחכה. */
  const shownText = useMemo(() => {
    const chunks = textChunks && recording ? expandText(textChunks, recording, textFixes) : [];
    // מקום שנענה עכשיו בתור הבדיקה: גם בתמלול המלא הוא כבר לא "פתוח" (עד שהמחשב שולח את הטקסט המעודכן)
    const done = new Map(Object.values(queueAnswers).filter(a => a.rec === recording).map(a => [a.key, a.text]));
    if (!done.size) return chunks;
    return chunks.map(c => ({ ...c, units: c.units.map(u => (u.kind === "o" && done.has(u.id) ? { ...u, kind: "p" as const, was: u.text, text: done.get(u.id) ?? u.text } : u)) }));
  }, [textChunks, recording, textFixes, queueAnswers]);
  /** נגיעה במילה בתמלול המלא (09.12.2026, בקשת המשתמש): הנגן קופץ למעלה ומשמיע את המקום, עם כל האפשרויות של הנגן הרגיל. */
  const listenUnit = (u: TextUnit) => {
    if (!recording) return;
    if (!textAudio || u.t === undefined) { say("השמע של ההקלטה עוד לא הגיע לטלפון. נסה שוב בעוד כמה דקות", true, 4200); return; }
    const piece = audioPiece(textAudio, u.t);
    const [set_id, item_id] = recording.split("/");
    const it: ReviewItem = { id: `text:${recording}:${u.s}`, set_id, item_id, set_title: null, item_title: null, place_key: "", kind: "ref", tier: "c", priority: 0, why: null,
      context_before: [], place: u.text, context_after: [], readings: [], old_key: null, t0: u.t, t1: u.t1 ?? u.t + 1.5,
      clip_path: piece.path ?? null, clip_t0: piece.path ? piece.start : null, clip_t1: piece.path ? piece.end : null, status: "closed", conflict_note: null,
      ...(piece.url ? { audio_url: piece.url } : {}) };
    setExtra({ b: 0, a: 0 });
    setTxtItem(it);
    void playItem(it);
  };
  const openTxt = (u: TextUnit) => {
    const mine = recording ? textFixes[fixKeyOf(recording, u.s)] : undefined;
    if (isLooseWord(u)) { setTxtPop({ unit: u, text: u.text }); return; }        // מילה של מקום פתוח שאינו בתור: מתקנים או מאשרים אותה
    if (isSuggestion(u)) { setTxtPop({ unit: u, text: u.id }); return; }         // כלל של "אחוזים גבוהים" מציע כאן מילה: התיבה מתמלאת בהצעה
    if (u.kind === "o" || mine?.spot) {
      // 09.12.2026 — מקום שעוד לא הוכרע: עונים עליו מכאן, והתשובה נשמרת כתשובה רגילה על המקום בבדיקה
      const item = mine?.spot ? items.find(i => i.id === mine.spot!.itemId)
        : u.id ? items.find(i => recordingKey(i) === recording && i.status === "open" && baseKey(i.place_key) === u.id) : undefined;
      if (item && !mine?.spot && (pendingIds.includes(item.id) || sessionDone[item.id])) {
        say("כבר ענית על המקום הזה. לשינוי: הלשונית \"נבדקו\"", true, 4200); return; }
      if (!item && (mine?.spot || Object.values(queueAnswers).some(a => a.rec === recording && a.key === u.id))) {
        say("כבר ענית על המקום הזה. הטקסט יתעדכן בסנכרון הבא; לשינוי: הלשונית \"נבדקו\"", true, 4600); return; }
      if (!item) { say("המקום הזה עוד לא הוכרע, ועוד לא הגיע לטלפון. נסה שוב בעוד כמה דקות, או ענה עליו בלשונית \"לבדיקה\"", true, 4600); return; }
      setTxtPop({ unit: u, text: u.text, item });
      return;
    }
    setTxtPop({ unit: u, text: u.text });
  };
  /** תשובה על מקום פתוח מתוך הטקסט המלא: save — מה שנכתב (גם בלי שינוי: "כך נכון"); drop — המילים לא נאמרו; restore — ביטול התשובה. */
  const saveSpot = async (mode: "save" | "drop" | "restore", certain?: boolean) => {
    if (!txtPop?.item || !recording || busy.current) return;
    const u = txtPop.unit, it = txtPop.item, key = fixKeyOf(recording, u.s), prev = textFixes[key];
    const text = mode === "save" ? txtPop.text.trim().replace(/\s+/g, " ") : "";
    if (mode === "save" && !text) { say("כתוב את המילים הנכונות, או לחץ \"לא נאמרו\"", true); return; }
    busy.current = true;
    try {
      // תשובה קודמת שלי על המקום הזה: נמשכת מהתיבה, ואם כבר נשלחה — נשלח ביטול לפני התשובה החדשה
      if (prev?.spot) {
        logUndo(prev.opId, it.id);
        if (!DRY && !(await outbox.withdraw(prev.opId))) {
          await outbox.add(makeAnswer({ item_id: it.id, kind: "undo", undo_of: prev.opId, label: it.place }));
          await new Promise(r => window.setTimeout(r, 3));
        }
      }
      if (mode === "restore") {
        setTextFixes(f => { const c = { ...f }; delete c[key]; return c; });
        setSessionDone(m => { const c = { ...m }; delete c[it.id]; return c; });
        setQ(s => mergeItems(reopenItem(s, it.id), selected, pendingIds.filter(x => x !== it.id)));
        setTxtPop(null);
        say("התשובה בוטלה. המקום חזר לבדיקה" + (DRY ? " (מצב ניסיון)" : ""));
        if (!DRY) void flush();
        return;
      }
      const reading = it.readings.find(r => r.text === text);                 // אחד הנוסחים: נשמר כבחירה שלו
      const kind = mode === "drop" || reading ? "pick" : "typed";
      const op = makeAnswer({ item_id: it.id, kind, chosen_text: kind === "pick" ? text : null, typed_text: kind === "typed" ? text : null,
        certain: certain ?? prefs.certain, names: reading?.names ?? [], old_key: it.old_key, label: it.place });
      rootRef.current?.setAttribute("data-rv-lastspot", JSON.stringify({ item: it.place_key, kind: op.kind, chosen: op.chosen_text, typed: op.typed_text, ...(certain ? { certain: true } : {}) }));
      if (!DRY) await outbox.add(op);
      setSessionDone(m => ({ ...m, [it.id]: { set_id: it.set_id, item_id: it.item_id, t0: it.t0 } }));
      setSessionLog(l => [...l, { id: op.id, item_id: it.id, kind, chosen_text: op.chosen_text, typed_text: op.typed_text, certain: op.certain, undo_of: null,
        answered_at: op.answered_at, status: "local", item: it }]);
      setQ(s => answerItem(s, it.id));
      setTextFixes(f => ({ ...f, [key]: { text, opId: op.id, spot: { itemId: it.id, at: Date.now() } } }));
      setLastFix(u.s);
      setTxtPop(null);
      say(`נשמר כתשובה: ${text || "(המילים לא נאמרו)"}` + (DRY ? " (מצב ניסיון)" : ""));
      if (!DRY) void flush();
    } finally { busy.current = false; }
  };
  /** שמירת תיקון מתוך הטקסט המלא: save — הטקסט שנכתב; drop — המילה לא נאמרה; restore — חזרה למה שהיה לפני התיקון. */
  /** "נכון": המילה (או כל הרצף הפתוח שסביבה) נכונה כמו שהיא. נשמר כאישור ביד, והמילים נעשות ידועות. */
  /** המילה שלפני היחידה והמילה שאחריה בטקסט המלא (כפי שהן כתובות במחשב) — לתנאים של כלל. */
  const txtNeighbors = (u: TextUnit): { prev?: string; next?: string } => {
    const all = shownText.flatMap(c => c.units), at = all.findIndex(x => x.s === u.s);
    const word = (x: TextUnit | undefined, last: boolean) => { const w = (x?.base || x?.text || "").split(/\s+/).filter(Boolean); return core((last ? w[w.length - 1] : w[0]) || "") || undefined; };
    return at < 0 ? {} : { prev: word(all[at - 1], true), next: word(all[at + 1], false) };
  };
  /** המילים שכבר כתובות ליד היחידה (עד n מכל צד), כפי שהן מוצגות — כדי שלא יוסיפו מילה שכבר שם. */
  const txtAround = (u: TextUnit, n = 3): { before: string[]; after: string[] } => {
    const all = shownText.flatMap(c => c.units), at = all.findIndex(x => x.s === u.s);
    if (at < 0) return { before: [], after: [] };
    const words = (list: TextUnit[]) => list.flatMap(x => (x.text || "").split(/\s+/).filter(Boolean));
    return { before: words(all.slice(Math.max(0, at - n), at)).slice(-n), after: words(all.slice(at + 1, at + 1 + n)).slice(0, n) };
  };
  /** האם אפשר ליצור מהיחידה כלל לכל השיעור: מילה אחת, שאינה מקום פתוח שבתור. */
  const txtRuleOk = (p: NonNullable<typeof txtPop>) => !p.item && p.unit.e - p.unit.s === 1 && !!core(p.unit.base) && !/\s/.test(p.unit.base.trim());
  /** התנאים והרמה של הכלל שנוצר מהחלונית של הטקסט המלא. */
  const txtRule = (p: NonNullable<typeof txtPop>) => {
    const n = txtNeighbors(p.unit);
    const after = p.afterOn && n.prev ? [n.prev] : [], next = p.nextOn && n.next ? [n.next] : [];
    return { after, next, ask: p.ask ?? askByDefault(p.unit.base, after.length + next.length > 0, p.text.trim()), prev: n.prev, nextWord: n.next };
  };
  /** "ודאי": מה שכתוב בתיבה נכון בוודאות. טקסט חדש — נשמר כתיקון ודאי; בלי שינוי — המילה מאושרת, או שהתיקון הקיים מסומן ודאי. */
  const sureTxt = () => {
    if (!txtPop) return;
    if (txtPop.item) { void saveSpot("save", true); return; }
    const text = txtPop.text.trim();
    if (text && text !== txtPop.unit.text) { void saveTxt("save"); return; }
    void confirmTxt(false, true);
  };
  const confirmTxt = async (whole: boolean, certain = false) => {
    if (!txtPop || !recording || busy.current) return;
    const u = txtPop.unit;
    const parts = whole ? looseRun(shownText, u) : [[u]];
    if (!parts.length) return;
    busy.current = true;
    try {
      let n = 0;
      for (const part of parts) {
        const s = part[0].s, e = part[part.length - 1].e, old = part.map(x => x.base).join(" ");
        // מה שמוצג על המסך (אחרי כללי ההחלפה) הוא מה ש"נכון" מאשר. כשהכלל שינה את המילה ("המרשל" מוצגת "המהרש"ל"),
        // נשמר תיקון למה שמוצג — ולא אישור של המילה הגולמית (תקלה מ-10.12: "המרשל" אושרה ונשארה למרות הכלל).
        const shown = part.map(x => x.text).join(" ");
        // רק למילה שעוד לא הוכרעה: מילה שכבר תוקנה ביד מוצגת בתיקון שלה, ו"ודאי" עליה מסמן את התיקון הקיים כוודאי
        const changed = part.every(x => x.kind === "o") && shown.split(/\s+/).map(core).join(" ") !== old.split(/\s+/).map(core).join(" ");
        const sent = await sendOp(changed ? { op: "word-at", s, e, old, new: shown, ...(certain ? { certain: true } : {}) } : { op: "word-at", s, e, old, new: old, confirm: true, ...(certain ? { certain: true } : {}) },
          changed ? `תיקון בטקסט: ${old} ← ${shown}` : `${certain ? "ודאי" : "אישור"}: ${old}`);
        if (!sent) break;
        setLastFix(part[0].s);
        setTextFixes(f => { const c = { ...f }; part.forEach(x => { c[fixKeyOf(recording, x.s)] = changed ? { text: x.text, opId: sent } : { text: x.text, opId: sent, confirm: true }; }); return c; });
        n += part.length;
      }
      setTxtPop(null);
      if (n) say((certain ? "סומן ודאי" : n === 1 ? "אושר" : `אושרו ${n} מילים`) + (DRY ? " (מצב ניסיון)" : ""));
    } finally { busy.current = false; }
  };
  const saveTxt = async (mode: "save" | "drop" | "restore", more = false) => {
    if (!txtPop || !recording || busy.current) return;
    const u = txtPop.unit, key = fixKeyOf(recording, u.s), prev = textFixes[key];
    const typed = mode === "save" ? txtPop.text.trim() : "", extra = (txtPop.extra || "").trim().replace(/\s+/g, " ");
    if (mode === "save" && txtPop.add && !extra) { say("כתוב את המילים החסרות", true); return; }
    // תקלה מ-09.12: במצב "רק תיקונים" המילים הסמוכות היו מוסתרות, והמשתמש הוסיף מילה שכבר הייתה כתובה ("כן. אנחנו אנחנו").
    // לכן לפני הוספה בודקים מול מה שכבר כתוב ליד המילה, ומזהירים פעם אחת.
    if (mode === "save" && txtPop.add && !txtPop.dupOk) {
      const near = txtAround(u), mine = extra.split(" ");
      const there = txtPop.add === "after" ? near.after[0] : near.before[near.before.length - 1];
      const edge = txtPop.add === "after" ? mine[0] : mine[mine.length - 1];
      if (there && core(there) && core(there) === core(edge)) {
        setTxtPop(p => (p ? { ...p, dupOk: true } : p));
        say(`המילה "${edge}" כבר כתובה שם. אם בכל זאת להוסיף, לחץ שוב`, true, 5000);
        return;
      }
    }
    // מילים חסרות: נשמרות יחד עם המילה שלידן, כתיקון אחד ("כן." ← "כן. והמילים שחסרו")
    const text = mode === "save" && txtPop.add && typed ? (txtPop.add === "before" ? `${extra} ${typed}` : `${typed} ${extra}`) : typed;
    if (mode === "save" && !text) { say("כתוב את המילה הנכונה, או לחץ \"לא נאמרה\"", true); return; }
    if (mode === "save" && text === u.text && canConfirm(u)) { void confirmTxt(false); return; }       // בלי שינוי במילה פתוחה או מוצעת = "נכון"
    if (mode === "save" && text === u.text) { say("לא שינית את המילה"); return; }
    if (mode === "restore" && prev?.confirm) {                         // ביטול של אישור: כל המילים שאושרו באותה פעולה
      busy.current = true;
      try {
        if (!DRY && !(await outbox.withdraw(prev.opId)) && !(await sendOp({ op: "undo", of: prev.opId }, `ביטול אישור: ${u.text}`))) return;
        setTextFixes(f => Object.fromEntries(Object.entries(f).filter(([, v]) => v.opId !== prev.opId)));
        setTxtPop(null);
        say("האישור בוטל");
      } finally { busy.current = false; }
      return;
    }
    busy.current = true;
    try {
      const bare = textChunks ? expandText(textChunks, recording).flatMap(c => c.units).find(x => x.s === u.s) : undefined;
      const fixedOnComputer = bare?.kind === "f" || bare?.kind === "u";
      const back = mode === "restore" || (mode === "save" && text === u.base && !fixedOnComputer);
      // תיקון קודם שעוד לא נשלח — נמשך מהתיבה. אם זה כל מה שהיה, אין מה לשלוח
      const notSent = !!prev && (DRY || (await outbox.withdraw(prev.opId)));
      if (back && !fixedOnComputer && (!prev || notSent)) {
        setTextFixes(f => { const c = { ...f }; delete c[key]; return c; });
        setTxtPop(null);
        say("הוחזר למה שהיה");
        return;
      }
      const sent = await sendOp({ op: "word-at", s: u.s, e: u.e, old: u.base, new: back ? u.base : text },
        back ? `החזרה למקור: ${u.base}` : `תיקון בטקסט: ${u.base} ← ${text || "(לא נאמרה)"}`);
      if (!sent) return;
      setTextFixes(f => ({ ...f, [key]: back ? { text: "", opId: sent, restore: true } : { text, opId: sent } }));
      setLastFix(back ? null : u.s);
      // "להחליף כך בכל השיעור": אותה החלפה נשמרת גם ככלל (מילה אחת במילה אחת)
      if (mode === "save" && !back && txtPop.all && txtRuleOk(txtPop) && !/\s/.test(text) && core(text) !== core(u.base)) {
        const r = txtRule(txtPop);
        await createRule([u.base], text, true, undefined, r.after, !!txtPop.perm, { next: r.next, ask: r.ask, topics: txtPop.byTopic ? topicsOf(recording) : undefined });
      }
      // "הוסף עוד": החלונית נשארת פתוחה על אותה מילה, עם מה שכבר נוסף, והתיבה ריקה למילה הבאה
      if (more && mode === "save" && txtPop.add && !back) {
        setTxtPop({ unit: { ...u, text, kind: "p", was: u.kind === "p" || u.kind === "f" ? u.was : u.text }, text, add: txtPop.add, extra: "", dupOk: false });
        say(`נוסף: ${(txtPop.extra || "").trim()}` + (DRY ? " (מצב ניסיון)" : ""), false, 1600);
        return;
      }
      setTxtPop(null);
      say((back ? "הוחזר למה שהיה" : `נשמר: ${u.text} ← ${text || "(לא נאמרה)"}`) + (DRY ? " (מצב ניסיון)" : ""));
    } finally { busy.current = false; }
  };
  /** התשובות שבתוקף בהקלטה, מחולקות לשלבים. */
  const pendingRows = useMemo<AnswerRow[]>(() => {
    const byId = new Map<string, ReviewItem>();
    histRows.forEach(r => { if (r.item) byId.set(r.item.id, r.item); });
    items.forEach(i => byId.set(i.id, i));
    return pendingOps.map(o => ({ id: o.id, item_id: o.item_id, kind: o.kind, chosen_text: o.chosen_text, typed_text: o.typed_text, certain: o.certain,
      undo_of: o.undo_of, answered_at: o.answered_at, status: "local", item: byId.get(o.item_id) ?? null }));
  }, [pendingOps, histRows, items]);
  const history = useMemo(() => (recording ? liveAnswers([...histRows, ...pendingRows, ...sessionLog], recording) : []), [histRows, pendingRows, sessionLog, recording]);
  /** פותח דקה לעריכה: עוברים על התשובות שלה לפי סדר ההקלטה, מהתשובה שנבחרה. */
  const startEdit = (all: HistoryAnswer[], minute: number, from = 0) => {
    const list = all.slice(from).filter(a => !a.moved);               // מקום שזז בענן אי אפשר לשנות מהטלפון
    if (!list.length) return;
    unlocked.current = true;
    playerRef.current?.unlock();
    const answers: Record<string, { answerId: string; shown: string; certain?: boolean }> = {};
    list.forEach(a => { answers[a.item.id] = { answerId: a.id, shown: answerText(a), certain: a.certain }; });
    const s = next(mergeItems(emptyQueue(), list.map((a, i) => ({ ...a.item, status: "open" as const, priority: i }))));
    setEditMode({ title: `דקה ${minute}`, range: [minute, minute + 1], answers });
    resetQuestion();
    setQ(s);
    setScreen(s.current ? "question" : "done");
  };
  const leaveEdit = () => {
    setEditMode(null);
    resetQuestion();
    setQ(mergeItems(emptyQueue(), selected, pendingIds));
    setStartTab("done");
    setScreen("start");
  };
  /** קובע את הקטע של ההקלטה הנוכחית (או מבטל אותו), שומר, ובונה את התור מחדש. */
  const applyRange = (r: MinuteRange, keepDraft?: { a: string; b: string }) => {
    if (!recording) return;
    const ranges = { ...(prefs.ranges || {}) };
    if (r) ranges[recording] = r; else delete ranges[recording];
    setPrefs({ ranges });
    setRangeDraft(keepDraft ?? (r ? { a: String(r[0]), b: String(r[1]) } : { a: "", b: "" }));   // תוך כדי הקלדה לא נוגעים במה שכתוב
    setQ(mergeItems(emptyQueue(), selectItems(shown, recording, prefs.tier, r, prefs.onlySig, prefs.pick), pendingIds));
  };
  /** קורא את שני השדות. הקטע נקבע מיד כשיש התחלה וסוף תקינים (גם תוך כדי הקלדה — בלי לחכות ליציאה מהשדה),
      או באנטר על ההתחלה לבדה (אז: חמש דקות). תוך כדי הקלדה לא מציגים הודעת שגיאה. */
  const readRange = (draft: { a: string; b: string }, byEnter = false, typingNow = false) => {
    const a = draft.a.trim() === "" ? null : Number(draft.a), b = draft.b.trim() === "" ? null : Number(draft.b);
    if (a === null && b === null) { if (range) applyRange(null, draft); return; }
    if (b === null && !byEnter) return;                              // עוד לא נכתב סוף — מחכים
    const from = a === null || !Number.isFinite(a) ? 0 : Math.max(0, a), to = b === null || !Number.isFinite(b) ? from + 5 : b;
    if (!(to > from)) { if (!typingNow) say("הסוף צריך להיות אחרי ההתחלה", true); return; }
    if (range && range[0] === from && range[1] === to) return;
    applyRange([from, to], typingNow ? draft : undefined);
  };
  const typeRange = (patch: Partial<{ a: string; b: string }>) => {
    const draft = { ...rangeDraft, ...patch };
    setRangeDraft(draft);
    readRange(draft, false, true);
  };
  const begin = () => {
    unlocked.current = true;
    playerRef.current?.unlock();
    const s = next(q);
    setQ(s);
    resetQuestion();
    setScreen(s.current ? "question" : "done");
  };
  const resetQuestion = () => {
    if (lp.current.timer) { window.clearTimeout(lp.current.timer); lp.current.timer = null; }   // לחיצה ארוכה שהתחילה בשאלה הקודמת לא נפתחת בחדשה
    setTyping(false); setTyped(""); setExpanded(false); setHit(null); setExtra({ b: 0, a: 0 }); setWordPop(null); setCtxPop(null); setHeld(null);
  };
  /** הקטע הבא, באותו אורך — ומתחילים אותו מיד. */
  const nextRange = () => {
    if (!range || !recording) return;
    const len = range[1] - range[0], r: [number, number] = [range[1], range[1] + len];
    const ranges = { ...(prefs.ranges || {}), [recording]: r };
    setPrefs({ ranges });
    setRangeDraft({ a: String(r[0]), b: String(r[1]) });
    const s = next(mergeItems(emptyQueue(), selectItems(shown, recording, prefs.tier, r, prefs.onlySig, prefs.pick), pendingIds));
    goNext(s);
    setScreen(s.current ? "question" : "done");
  };
  const goNext = (s: QueueState) => {
    if (cur && s.current !== cur.id) setTrail(t => (t.includes(cur.id) ? t : [...t, cur.id].slice(-200)));   // לפי סדר הביקור הראשון
    resetQuestion();
    setQ(s);
    if (!s.current) { playerRef.current?.stop(); setScreen("done"); }
  };

  // ------------------------------------------------------------ תשובה, דילוג, ביטול
  /** מושך חזרה תשובה שמחכה במקום (המתג כבוי): אם עוד לא נשלחה — מוחקים אותה; אם נשלחה — שולחים "ביטול". */
  /** רושם ביטול ברשימת "נבדקו" של הסבב, ומוריד את התשובה ממצב העריכה. */
  const logUndo = (answerId: string, itemId: string) => {
    setQueueAnswers(m => { if (!m[itemId]) return m; const c = { ...m }; delete c[itemId]; return c; });
    setSessionLog(l => [...l, { id: newId(), item_id: itemId, kind: "undo", chosen_text: null, typed_text: null, certain: false, undo_of: answerId,
      answered_at: new Date().toISOString(), status: "local", item: null }]);
    setEditMode(m => { if (!m || !m.answers[itemId]) return m; const answers = { ...m.answers }; delete answers[itemId]; return { ...m, answers }; });
  };
  const withdrawHeld = async () => {
    if (!held) return;
    if (held.itemId !== cur?.id) { setHeld(null); return; }           // תשובה של שאלה אחרת לא מתבטלת מכאן לעולם
    logUndo(held.opId, held.itemId);
    if (!DRY && !(await outbox.withdraw(held.opId))) {
      await outbox.add(makeAnswer({ item_id: held.itemId, kind: "undo", undo_of: held.opId, label: cur?.place }));
      void flush();
    }
    setSessionDone(m => { const c = { ...m }; delete c[held.itemId]; return c; });
    setHeld(null);
  };

  /** ההקשר שהוצג בשאלה (שתי מילים לכל צד, כפי שהן בטקסט הנכון — לפני כללי ההחלפה) נשלח עם התשובה (10.12.2026, יט6):
   *  המחשב מזהה לפיו את המקום, גם אם השורה בענן קיבלה בינתיים מקום אחר. נוסע ברשימת השמות עם הסימון "@ctx:". */
  const ctxTag = (it: ReviewItem): string[] => {
    if (!/^r:/.test(it.place_key)) return [];
    const before = (it.orig?.before ?? it.context_before).slice(-2), after = (it.orig?.after ?? it.context_after).slice(0, 2);
    return [`@ctx:${JSON.stringify({ b: before, a: after })}`];
  };
  /** `certain`: "ודאי" מהחלונית של המילה — תשובה אחת ודאית, בלי לשנות את המתג "ודאי" שבתחתית. */
  /** stay: נשארים בשאלה גם כשהמעבר האוטומטי פועל (תיקון של מילה אחת בתשובה קיימת).
      anchor: המילים של התשובה לפני התיקון, והמילים שנקבעו בה — כדי שיישארו קבועות גם על נוסח אחר שייבחר אחר כך. */
  // next: עוברים לשאלה הבאה גם כשהמעבר האוטומטי כבוי ("הבא" ששומר את המילים שתוקנו)
  type AnswerMore = { stay?: boolean; next?: boolean; anchor?: { base: string[]; fixes: Record<number, string> } };
  const answer = async (kind: "pick" | "typed" | "unclear", text: string | null, reading?: Reading, idx?: number, certain?: boolean, more?: AnswerMore) => {
    if (!cur || busy.current) return;
    busy.current = true;
    try { await answerNow(kind, text, reading, idx, certain, more); } finally { busy.current = false; }
  };
  const answerNow = async (kind: "pick" | "typed" | "unclear", text: string | null, reading?: Reading, idx?: number, certain?: boolean, more?: AnswerMore) => {
    if (!cur) return;
    setWordPop(null);                                                // תגובה מיד בנגיעה, לפני כל המתנה
    setHit(idx ?? null);
    try { if (navigator.vibrate) navigator.vibrate(12); } catch { /* */ }
    playerRef.current?.stop();
    // תיקון מילה בתשובה קיימת (stay): זוכרים את התשובה שהייתה כאן לפני כל תיקוני המילים — "בטל" מחזיר אותה
    const was = more?.stay ? curPrior() : undefined;
    const wasFix = was ? ansFix[cur.id] : undefined;
    const replaced: Prev | undefined = !was ? undefined : (held && held.itemId === cur.id && held.replaced) ? held.replaced
      : { shown: was.shown, certain: was.certain, anchor: wasFix && wasFix.opId === was.answerId ? { base: wasFix.base, fixes: wasFix.fixes } : undefined };
    // מצב עריכה: תשובה חדשה מחליפה את התשובה הישנה של המקום הזה — הביטול והתשובה החדשה נכנסים לתיבה יחד, לפי הסדר
    const prior = editMode && !held ? editMode.answers[cur.id] : undefined;
    await withdrawHeld();                                            // עונים שוב על אותה שאלה: התשובה הקודמת מוחלפת
    if (prior) {
      logUndo(prior.answerId, cur.id);
      if (!DRY && !(await outbox.withdraw(prior.answerId))) {
        await outbox.add(makeAnswer({ item_id: cur.id, kind: "undo", undo_of: prior.answerId, label: cur.place }));
        await new Promise(r => window.setTimeout(r, 3));              // כדי שהתשובה החדשה תיווצר אחרי הביטול
      }
    }
    const op = makeAnswer({
      item_id: cur.id, kind, chosen_text: kind === "pick" ? text : null, typed_text: kind === "typed" ? text : null,
      certain: certain ?? prefs.certain, names: [...(reading?.names ?? []).slice(0, 7), ...ctxTag(cur)], old_key: cur.old_key, label: cur.place,
    });
    setLastOp(JSON.stringify({ kind: op.kind, chosen: op.chosen_text, typed: op.typed_text, certain: op.certain }));
    setLastNames(JSON.stringify(op.names ?? []));
    if (DRY) say("מצב ניסיון — התשובה לא נשמרה", false, 1200);
    else await outbox.add(op);
    setSessionDone(m => ({ ...m, [cur.id]: { set_id: cur.set_id, item_id: cur.item_id, t0: cur.t0 } }));
    if (kind !== "unclear") setQueueAnswers(m => ({ ...m, [cur.id]: { key: baseKey(cur.place_key), text: text || "", rec: recordingKey(cur) } }));
    // ללשונית "נבדקו": התשובה, המקום שלה, והשלב (קטע הדקות שבחור עכשיו, או השלב שעורכים)
    const shownText = kind === "unclear" ? "לא ברור" : (text || "(כלום — המילים לא נאמרו)");
    setSessionLog(l => [...l, { id: op.id, item_id: cur.id, kind, chosen_text: op.chosen_text, typed_text: op.typed_text, certain: op.certain, undo_of: null,
      answered_at: op.answered_at, status: "local", item: cur }]);
    if (editMode) setEditMode(m => (m ? { ...m, answers: { ...m.answers, [cur.id]: { answerId: op.id, shown: shownText, certain: op.certain } } } : m));
    {
      const itemId = cur.id, anchor = kind !== "unclear" && more?.anchor && Object.keys(more.anchor.fixes).length ? more.anchor : null;
      setAnsFix(m => { const c = { ...m }; if (anchor) c[itemId] = { opId: op.id, ...anchor }; else delete c[itemId]; return c; });
    }
    const after = answerCurrent(q, op.id);
    if ((prefs.advance || more?.next) && !more?.stay) window.setTimeout(() => goNext(after), 140);
    else {
      // המתג כבוי: נשמר, ונשארים בשאלה. "לשאלה הבאה" מעביר; תשובה אחרת מחליפה; "בטל" מבטל
      setTyping(false);
      setHeld({ state: after, opId: op.id, itemId: cur.id, shown: kind === "unclear" ? "לא ברור" : (text || "(כלום — המילים לא נאמרו)"), certain: op.certain, replaced });
    }
    if (!DRY) void flush();
  };
  const goHeld = () => { if (held) goNext(held.state); };
  /** מצב עריכה: מחיקה מפורשת של התשובה הישנה של המקום שמוצג (כפתור נפרד, עם שם ברור). */
  const deletePrior = async () => {
    if (!cur || !editMode || busy.current) return;
    const a = editMode.answers[cur.id];
    if (!a) return;
    busy.current = true;
    try {
      logUndo(a.answerId, cur.id);
      if (!DRY && !(await outbox.withdraw(a.answerId))) {
        await outbox.add(makeAnswer({ item_id: cur.id, kind: "undo", undo_of: a.answerId, label: cur.place }));
        void flush();
      }
      setSessionDone(m => { const c = { ...m }; delete c[cur.id]; return c; });
      say("התשובה נמחקה. המקום חוזר לתור הבדיקה" + (DRY ? " (מצב ניסיון)" : ""), false, 3600);
    } finally { busy.current = false; }
  };

  // ---- החלונית של המילה המודגשת
  const placeReading = () => cur?.readings.find(r => r.text === cur.place) ?? cur?.readings.find(r => r.is_ref || r.is_main);
  const openWordPop = () => { if (cur) setWordPop({ no: false, text: cur.place || "" }); };
  const popYes = (certain: boolean, next?: boolean) => {
    if (!cur) return;
    // מקום שכבר נענה (נמצא בביקורת): "אישור" / "כן" / "ודאי" = מה שמוצג במקום המודגש נכון — ולא הטקסט של המנוע
    const p = curPrior();
    if (p) {
      const at = answeredText(), b = placeBase(), has = Object.keys(b.fixes).length > 0;
      const text = at === null ? null : has ? piecesText(mergeFixes(b.words, b.fixes, b.words)) : at;
      if (text === null && (!certain || p.shown === "לא ברור")) { skip(); return; }     // "לא ברור": אישור משאיר אותה ועובר הלאה
      if (text !== null && text === p.shown && (!certain || p.certain)) { skip(); return; }   // אין מה לשנות: משאירים ועוברים הלאה
      const t = text ?? "";
      void answer(t ? "typed" : "pick", t, undefined, undefined, certain || p.certain || undefined, has ? { anchor: { base: b.words, fixes: b.fixes } } : undefined);
      return;
    }
    const r = placeReading();
    if ((!r || r.text !== cur.place) && Object.keys(placeFixes()).length) {       // המקום אינו אחד הנוסחים: שומרים אותו עם המילים שנקבעו
      const base = placeWords(), fixes = placeFixes(), text = piecesText(mergeFixes(base, fixes, base));
      void answer(text ? "typed" : "pick", text, undefined, undefined, certain || undefined, { anchor: { base, fixes }, next });
      return;
    }
    if (r) chooseReading(r, cur.readings.indexOf(r), certain || undefined, next);
    else void answer("pick", cur.place, undefined, undefined, certain || undefined, { next });
  };
  const popNo = () => {
    if (!cur) return;
    const others = cur.readings.filter(r => r.text !== cur.place);
    setWordPop({ no: true, text: others.length === 1 ? others[0].text : "" });
  };
  // ------------------------------------------------------------ 09.12.2026: פעולות מיוחדות — תיקון מילה בהקשר, וכלל החלפה
  /** שולח פעולה מיוחדת אל השורה המיוחדת של ההקלטה. מחזיר את מזהה הפעולה, או null אם אי אפשר לשלוח עכשיו. */
  const sendOp = async (payload: Record<string, unknown>, label: string, opId?: string): Promise<string | null> => {
    const id = opId ?? newId();
    rootRef.current?.setAttribute("data-rv-lastop", JSON.stringify(payload));      // לבדיקות האוטומטיות: מה הפעולה האחרונה שנשלחה
    if (DRY) return id;                                               // מצב ניסיון: רק במסך, לא נשלח
    const row = ops.find(o => o.recording === recording);
    if (!row) { say("עוד אי אפשר לשמור את זה: המחשב צריך להתעדכן קודם. נסה שוב בעוד כמה דקות", true, 5000); return null; }
    await outbox.add(makeAnswer({ id, item_id: row.id, kind: "typed", names: opNames(payload), label }));
    void flush();
    return id;
  };
  // ------------------------------------------------------------ התכתבות מתוך האפליקציה (10.12.2026)
  /** כל השיחה: מה שהמחשב שלח, ואחריו מה שנשלח מכאן ועוד לא חזר ממנו. */
  const chatAll = useMemo(() => [...chat, ...chatSent.filter(m => !chat.some(c => c.id === m.id))], [chat, chatSent]);
  const lastReply = [...chat].reverse().find(m => m.from === "claude");
  const chatNew = !!lastReply && lastReply.id !== chatSeen;
  /** פותח את הבועה. קודם מצלם את המסך כמו שהוא עכשיו (לפני שהחלונית מכסה אותו), כדי שאפשר יהיה לסמן עליו נקודה. */
  const openChat = async () => {
    shotTargets.current = snapshotTargets();                         // מה נמצא איפה על המסך — באותו רגע של הצילום
    let shot: string | null = null;
    try {
      const cap = plat.capture ?? (MOCK ? (window as unknown as { __rvTestCapture?: () => Promise<string | null> }).__rvTestCapture : undefined);
      shot = cap ? await cap() : null;
    } catch { shot = null; }
    setChatShot(shot);
    setChatMark(null);
    chatOpenRef.current = true;
    setChatOpen(true);
    if (lastReply) { setChatSeen(lastReply.id); try { localStorage.setItem("review-chat-seen", lastReply.id); } catch { /* */ } }
  };
  const setPhase = (p: null | "starting" | "stopping") => { recPhaseRef.current = p; setRecPhase(p); };
  const stopTimer = () => { const r = recRef.current; if (r) window.clearInterval(r.timer); recRef.current = null; setRecSecs(null); };
  /** מסיים הקלטה ושומר אותה ליד ההודעה (עוד לא נשלחת). */
  const stopVoice = async () => {
    const r = recRef.current;
    if (!r || recPhaseRef.current) return;
    setPhase("stopping");
    const secs = Math.max(1, Math.round((Date.now() - r.started) / 1000));
    stopTimer();
    try {
      const blob = await r.rec.stop();
      if (blob && blob.size) setVoice({ blob, secs, id: newId() }); else say("ההקלטה יצאה ריקה", true, 3000);
    } finally { setPhase(null); }
  };
  const VOICE_MAX = 180;
  const startRec = async () => {
    if (recRef.current || recPhaseRef.current) return;               // כבר מקליטים, או שהמיקרופון באמצע להיפתח / להיסגר
    if (voice) { say("יש כבר הקלטה. כדי להקליט מחדש — מחק אותה קודם (בסמל ✕)", false, 3500); return; }
    if (!canRecord()) { say("אי אפשר להקליט במכשיר הזה", true, 3500); return; }
    playerRef.current?.stop();                                      // שהשיעור לא ייכנס להקלטה
    setPhase("starting");
    try {
      const rec = await startVoice();
      if (!chatOpenRef.current || recRef.current) { rec.cancel(); return; }   // החלונית נסגרה בזמן שהמיקרופון נפתח
      const started = Date.now();
      setRecSecs(0);
      const timer = window.setInterval(() => {
        if (recRef.current?.timer !== timer) { window.clearInterval(timer); return; }
        const n = Math.round((Date.now() - started) / 1000);
        setRecSecs(n);
        if (n >= VOICE_MAX) void stopVoice();
      }, 500);
      recRef.current = { rec, started, timer };
    } catch { say("אין גישה למיקרופון. צריך לאשר אותה בהגדרות הטלפון", true, 4500); }
    finally { setPhase(null); }
  };
  const closeChat = () => {
    const r = recRef.current;
    if (r) { r.rec.cancel(); stopTimer(); }
    chatOpenRef.current = false;
    setChatOpen(false);
  };
  // האפליקציה ירדה לרקע באמצע הקלטה: עוצרים, ומה שהוקלט נשמר ליד ההודעה (לא נשאר מיקרופון פתוח ברקע)
  useEffect(() => {
    const onVis = () => { if (document.visibilityState === "hidden" && recRef.current) void stopVoice(); };
    document.addEventListener("visibilitychange", onVis);
    return () => document.removeEventListener("visibilitychange", onVis);
  });
  // טיוטה (הטקסט וההקלטה) נשמרת בטלפון עד שנשלחה — כדי ששליחה שנכשלה בלי חיבור לא תאבד אם האפליקציה נסגרת
  const draftLoaded = useRef(false);
  useEffect(() => {
    if (DRY) { draftLoaded.current = true; return; }
    void kvGet<{ text?: string; voice?: { blob: Blob; secs: number; id: string } | null }>("review-chat-draft").then(d => {
      if (d && !draftLoaded.current) { if (d.text) setChatDraft(t => t || d.text || ""); if (d.voice?.blob) setVoice(v => v ?? d.voice ?? null); }
      draftLoaded.current = true;
    });
  }, [DRY]);
  useEffect(() => {
    if (DRY || !draftLoaded.current) return;
    const t = window.setTimeout(() => void kvSet("review-chat-draft", { text: chatDraft, voice }), 400);
    return () => window.clearTimeout(t);
  }, [chatDraft, voice, DRY]);
  // במחשב: המיקוד עובר לתיבת הכתיבה כשהחלונית נפתחת (בטלפון לא — כדי לא להקפיץ מקלדת על הצילום)
  useEffect(() => {
    if (!chatOpen) return;
    try { if (matchMedia("(pointer: fine)").matches) chatInputRef.current?.focus(); } catch { /* */ }
  }, [chatOpen]);
  useEffect(() => () => { const r = recRef.current; if (r) { window.clearInterval(r.timer); r.rec.cancel(); } }, []);
  /** שולח הודעה, יחד עם ההקשר: איזה מסך, איזו שאלה, מה מוצג, ומה הפעולה האחרונה — כדי שלא צריך להסביר איפה נמצאים.
      עם ההודעה נוסעים גם הצילום (עם הנקודה שסומנה) וההקלטה הקולית, אם יש. */
  const CHAT_MAX = 500;
  const sendChat = async () => {
    const text = chatDraft.trim();
    if ((!text && !voice && !chatMark) || chatBusy || recPhaseRef.current || recRef.current) return;
    if (text.length > CHAT_MAX) { say(`ההודעה ארוכה מדי (${text.length} תווים). אפשר עד ${CHAT_MAX} — קצר, או שלח בשתי הודעות`, true, 4500); return; }
    // מה שנשלח עכשיו: נלקח ברגע הלחיצה. מה שייכתב או יוקלט בזמן השליחה לא נמחק בסופה
    const sentVoice = voice, sentMark = chatMark, sentShot = chatShot;
    setChatBusy(true);
    try {
      const id = sentVoice?.id ?? newId(), at = new Date().toISOString();
      const ctx = { screen, rec: recording, q: cur?.place_key ?? null, place: cur?.place ?? null, tab: screen === "start" ? startTab : null,
        edit: !!editMode, last: lastOp || null, held: held?.shown ?? null, pos: screen === "question" ? `${prog.pos}/${prog.total}` : null };
      const img = sentShot ? await stampShot(sentShot, sentMark) : null;
      const row = ops.find(o => o.recording === recording) ?? ops[0];
      if (!DRY && !row) { say("עוד אי אפשר לשלוח: המחשב צריך להתעדכן קודם", true, 4000); return; }
      let voiceInfo: { path: string | null; secs: number; bytes: number } | null = null;
      if (sentVoice) {
        let path: string | null = null;
        if (!DRY) {
          try { path = await uploadVoice(id, sentVoice.blob); }
          catch (e) {
            const why = typeof navigator !== "undefined" && navigator.onLine === false ? "אין חיבור" : ((e as Error)?.message || "שגיאה");
            say(`ההקלטה לא נשלחה (${why}). ההודעה וההקלטה שמורות כאן — נסה שוב`, true, 6000);
            return;
          }
        }
        voiceInfo = { path, secs: sentVoice.secs, bytes: sentVoice.blob.size };
      }
      const payload = { op: "note", id, text, at, ctx, ...(sentMark ? { mark: sentMark } : {}), ...(voiceInfo ? { voice: voiceInfo } : {}), ...(img ? { img } : {}) };
      rootRef.current?.setAttribute("data-rv-lastop", JSON.stringify({ ...payload, ...(img ? { img: img.slice(0, 40), imgLen: img.length } : {}) }));
      if (!DRY && row) {
        await outbox.add(makeAnswer({ id, item_id: row.id, kind: "typed", names: opNames(payload), label: "הודעה" }));
        void flush();
      }
      setChatSent(l => [...l, { id, from: "user", text: text || (sentVoice ? "הודעה קולית" : "סימון על התמונה"), at, voice: sentVoice?.secs, img: !!img, mark: !!sentMark }]);
      setChatDraft(d => (d.trim() === text ? "" : d));
      setVoice(v => (v === sentVoice ? null : v));
      setChatMark(m => (m === sentMark ? null : m));
    } finally { setChatBusy(false); }
  };
  // כשהחלונית פתוחה: בודקים כל כמה שניות אם הגיעה תשובה
  useEffect(() => {
    if (!chatOpen) return;
    const pull = () => { if (document.visibilityState === "hidden") return; (MOCK ? fetchMockChat() : fetchChat()).then(setChat).catch(() => undefined); };
    pull();
    const t = window.setInterval(pull, 8000);
    return () => window.clearInterval(t);
  }, [chatOpen, MOCK]);
  useEffect(() => {                                                 // תשובה שהגיעה כשהחלונית פתוחה נחשבת שנקראה
    if (chatOpen && lastReply && lastReply.id !== chatSeen) { setChatSeen(lastReply.id); try { localStorage.setItem("review-chat-seen", lastReply.id); } catch { /* */ } }
  }, [chatOpen, lastReply, chatSeen]);
  const chatView = () => !chatOpen ? null : <>
    <div className="rv-sheet-back" onClick={closeChat} />
    <section className="rv-sheet rv-chat" role="dialog" aria-modal="true" aria-label="הודעה למחשב" data-testid="rv-chat">
      <div className="rv-sheet-in">
        <div className="grab" aria-hidden="true" />
        <div className="rv-chatlist" data-testid="rv-chat-list">
          {chatAll.length === 0 && <p className="rv-note">כתוב או הקלט מה לא בסדר. המסך והשאלה נשלחים יחד עם ההודעה.</p>}
          {chatAll.slice(-12).map(m => <p key={m.id} className={`rv-msg ${m.from === "claude" ? "in" : "out"}`} data-testid={m.from === "claude" ? "rv-msg-in" : "rv-msg-out"}>{m.text}
            {(m.voice || m.img) && <span className="rv-msg-tags">{m.voice ? ` · הקלטה ${clock(m.voice)}` : ""}{m.img ? (m.mark ? " · תמונה עם סימון" : " · תמונה") : ""}</span>}</p>)}
        </div>
        {chatShot && <div className="rv-shot" data-testid="rv-shot">
          <div className="rv-shot-box">
            <img src={chatShot} alt="צילום המסך. נגיעה מסמנת נקודה" data-testid="rv-shot-img" draggable={false}
              onClick={e => { if (chatBusy) return; const m = markOf(e.clientX, e.clientY, e.currentTarget.getBoundingClientRect()); setChatMark({ ...m, el: describeFrom(shotTargets.current, m.x, m.y) }); }} />
            {chatMark && <span className="rv-shot-mark" data-testid="rv-shot-mark" style={{ left: `${chatMark.x * 100}%`, top: `${chatMark.y * 100}%` }} aria-hidden="true" />}
          </div>
          <div className="rv-shot-side">
            <span className="rv-note" data-testid="rv-shot-note">{chatMark ? "הנקודה סומנה. נגיעה אחרת מזיזה אותה." : "געו בתמונה כדי לסמן את הנקודה."}</span>
            {chatMark && <button className="rv-btn small" type="button" data-testid="rv-shot-clear" disabled={chatBusy} onClick={() => setChatMark(null)}>בלי סימון</button>}
            <button className="rv-btn small" type="button" data-testid="rv-shot-drop" disabled={chatBusy} onClick={() => { setChatShot(null); setChatMark(null); }}>בלי תמונה</button>
          </div>
        </div>}
        {voice && <div className="rv-voice" data-testid="rv-voice">
          <Mic className="i" aria-hidden="true" /><span>הקלטה {clock(voice.secs)}</span>
          <button className="rv-ib" type="button" aria-label="מחק את ההקלטה" data-testid="rv-voice-drop" disabled={chatBusy} onClick={() => setVoice(null)}><X className="i" /></button>
        </div>}
        <div className="rv-chatrow">
          <textarea ref={chatInputRef} dir="rtl" rows={2} placeholder="מה לא בסדר?" aria-label="הודעה" data-testid="rv-chat-input" value={chatDraft}
            maxLength={CHAT_MAX} readOnly={chatBusy} onChange={e => setChatDraft(e.target.value)} />
          <button className={`rv-btn ${recSecs !== null ? "rec" : ""}`} type="button" data-testid="rv-chat-mic" data-rec={recSecs !== null ? "1" : undefined}
            data-phase={recPhase ?? undefined} disabled={!!recPhase || chatBusy || (!!voice && recSecs === null)}
            aria-label={recPhase === "starting" ? "המיקרופון נפתח" : recSecs !== null ? "סיים הקלטה" : voice ? "יש כבר הקלטה — מחק אותה כדי להקליט מחדש" : "הקלט הודעה קולית"}
            onClick={() => void (recSecs !== null ? stopVoice() : startRec())}>
            {recPhase === "starting" ? <Loader2 className="i spin" /> : recSecs !== null ? <><Square className="i" /><span data-testid="rv-chat-rectime">{clock(recSecs)}</span></> : <Mic className="i" />}</button>
          <button className="rv-btn primary" type="button" aria-label="שלח" data-testid="rv-chat-send"
            disabled={(!chatDraft.trim() && !voice && !chatMark) || chatBusy || recSecs !== null || !!recPhase} onClick={() => void sendChat()}>
            {chatBusy ? <Loader2 className="i spin" /> : <Send className="i" />}</button>
        </div>
        {chatDraft.length > CHAT_MAX - 100 && <p className="rv-note" data-testid="rv-chat-count">{chatDraft.length}/{CHAT_MAX}</p>}
        <button className="rv-btn" type="button" onClick={closeChat}>סגור</button>
      </div>
    </section>
  </>;

  const recRules = recording ? rulesOf(recording) : [];
  const recItems = useMemo(() => items.filter(i => recording && recordingKey(i) === recording && i.status === "open"), [items, recording]);
  /** כלל חדש: כל אחת מהצורות השגויות היא תמיד המילה הנכונה, בהקלטה הזאת בלבד. */
  /** המילים הידועות של השיעור (מהתמלול המלא, אם הוא שמור בטלפון): לפיהן מסמנים מראש "אחוזים גבוהים" למילה אמיתית. */
  const knownWords = useMemo(() => {
    const out = new Set<string>();
    if (textChunks && recording) for (const c of expandText(textChunks, recording)) for (const u of c.units)
      if (u.kind === "" || u.kind === "c" || u.kind === "h") u.text.split(/\s+/).forEach(w => { const k = core(w); if (k) out.add(k); });
    return out;
  }, [textChunks, recording]);
  /** ברירת המחדל לרמת הכלל: "אחוזים גבוהים" כשהמילה השגויה היא מילה אמיתית בשיעור ואין תנאי; אחרת "ודאי". */
  /** כלל קיים בלי תנאי על אותה צורה שגויה (10.12.2026: כלל חדש "לוקח" את הצורה מהכלל הקיים — הכלל הוודאי "מרשל"
   *  ירד כך בלי כוונה ל"אחוזים גבוהים"). */
  const existingRuleFor = (word: string, target = "", strip?: boolean) => {
    const forms = target ? normalizePair([word], target, strip).from : [core(word)];
    return recRules.find(r => !hasCondition(r) && (r.from || []).some(f => forms.includes(core(f))));
  };
  const askByDefault = (word: string, conditioned: boolean, target = "", strip?: boolean) => {
    if (conditioned) return false;
    const ex = existingRuleFor(word, target, strip);
    if (ex) return !isSure(ex);                                     // כמו הכלל הקיים על המילה הזאת
    // בודקים את הצורה שהכלל באמת שומר: "הגדרה ← הקדירה" נשמר כ"גדרה ← קדירה"
    const forms = target ? normalizePair([word], target, strip).from : [core(word)];
    return forms.some(f => isRealWord(f, knownWords));
  };
  /** שורה קטנה ליד הבחירה ברמה: יש כבר כלל על המילה — ומה הרמה שלו. */
  const existingNote = (word: string, target = "", strip?: boolean) => {
    const ex = existingRuleFor(word, target, strip);
    return ex ? <p className="rv-note" data-testid="rv-rule-exists">כבר יש כלל: {ruleLine(ex)} · {isSure(ex) ? "ודאי" : "אחוזים גבוהים"}</p> : null;
  };
  const createRule = async (sources: string[], target: string, prefixes = true, strip?: boolean, afterWords?: string[], perm = false,
    extra: { next?: string[]; ask?: boolean; topics?: string[] } = {}): Promise<boolean> => {
    if (!recording) return false;
    const { from, to } = normalizePair(sources, target, prefixes ? strip : false);
    if (!from.length || !to) { say("כלל החלפה צריך מילה שגויה ומילה נכונה, שונות זו מזו", true, 4000); return false; }
    if ([...sources, target].some(w => /\s/.test(w.trim()))) { say("כלל החלפה הוא של מילה אחת במילה אחת", true, 4000); return false; }
    // תנאי "רק אחרי המילה...": למשל "צוללת ← סולדת" רק כשלפניה "יד"
    const after = (afterWords ?? []).map(core).filter(Boolean);
    const nextWords = (extra.next ?? []).map(core).filter(Boolean);
    const rule: Rule = { id: newId(), from, to, prefixes, ...(after.length ? { after } : {}), ...(nextWords.length ? { next: nextWords } : {}),
      ...(extra.ask ? { sure: false } : {}), ...(perm ? { scope: "global" as const } : {}), ...(perm && extra.topics?.length ? { topics: extra.topics } : {}) };
    const solved = resolvedBy(applyToItems(recItems, () => recRules), rule);
    // מזהה אחד לכלל ולפעולה: כך ביטול של הכלל מוצא אותו גם בתור השליחה וגם במחשב
    const sent = await sendOp({ op: "rule", id: rule.id, from, to, prefixes, asis: true, sure: !extra.ask, ...(after.length ? { after } : {}),
      ...(nextWords.length ? { next: nextWords } : {}), ...(perm ? { scope: "global" } : {}), ...(rule.topics ? { topics: rule.topics } : {}) }, `כלל: ${ruleLine(rule)}`, rule.id);
    if (!sent) return false;
    setLocalRules(v => ({ ...v, rules: { ...v.rules, [recording]: [...(v.rules[recording] ?? []), rule] } }));
    const where = rule.topics ? `לשיעורי ${rule.topics.join(", ")}` : perm ? "לכל השיעורים" : "לשיעור הזה";
    if (extra.ask) { say(`נשמר, ${where}: ${ruleLine(rule)} · אחוזים גבוהים: אשאל אותך בכל מקום`, false, 4200); return true; }
    say(`${rule.topics ? `נשמר ${where}` : perm ? "נשמר לכל השיעורים" : "נשמר לכל השיעור"}: ${nextWords.length ? `לפני ${nextWords.join(", ")}: ` : ""}${after.length ? `אחרי ${after.join(", ")}: ` : ""}${from.join(", ")} ← ${to}` + (solved ? ` · ${solved} מקומות ירדו מהתור` : "") + (DRY ? " (מצב ניסיון)" : ""), false, 4200);
    return true;
  };
  /** עריכת נושאי השיעור (null = לא עורכים). */
  const [topicsEdit, setTopicsEdit] = useState<string | null>(null);
  const saveTopics = async () => {
    if (!recording || topicsEdit === null) return;
    const topics = [...new Set(topicsEdit.split(/[,،\n]+/).map(t => t.replace(/\s+/g, " ").trim()).filter(Boolean))].slice(0, 8);
    if (!(await sendOp({ op: "topics", topics }, `נושאי השיעור: ${topics.join(", ") || "אין"}`))) return;
    setLocalTopics(v => ({ ...v, [recording]: topics }));
    setTopicsEdit(null);
    say(`נושאי השיעור: ${topics.join(", ") || "אין"}` + (DRY ? " (מצב ניסיון)" : ""));
  };
  const removeRule = async (rule: Rule) => {
    if (!recording) return;
    if (!rule.pending || DRY || !(await outbox.withdraw(rule.id))) {
      if (!(await sendOp({ op: "rule-off", id: rule.id }, `ביטול כלל: ${rule.to}`))) return;
    }
    // יורדים גם עותקים מקומיים שהכלל הזה מכסה (המחשב מאחד כללים עם אותה צורה נכונה), כדי שלא יחזרו אחרי הביטול
    setLocalRules(v => {
      const mine = v.rules[recording] ?? [];
      const gone = mine.filter(r => coversRule(rule, r)).map(r => r.id);
      const ids = [...new Set([rule.id, ...gone])];
      return { rules: { ...v.rules, [recording]: mine.filter(r => !ids.includes(r.id)) }, removed: [...v.removed.filter(i => !ids.includes(i)), ...ids].slice(-200) };
    });
    say(`הכלל בוטל: ${rule.from.join(", ")} ← ${rule.to}`);
  };
  const addDraftRule = async () => {
    const sources = ruleDraft.from.split(/[,،\n]+/).map(w => w.trim()).filter(Boolean);
    const list = (t?: string) => (t || "").split(/[\s,،]+/).map(w => w.trim()).filter(Boolean);
    const after = list(ruleDraft.after), next = list(ruleDraft.next);
    const ask = ruleDraft.ask ?? sources.some(w => askByDefault(w, after.length + next.length > 0, ruleDraft.to.trim(), ruleDraft.edit || !ruleDraft.prefixes ? false : ruleDraft.strip));
    if (ruleDraft.edit) {
      if (await editRule(ruleDraft.edit, sources, ruleDraft.to.trim(), ruleDraft.prefixes, after, next, ask, !!ruleDraft.perm, draftTopics())) setRuleDraft({ from: "", to: "", prefixes: true });
      return;
    }
    if (await createRule(sources, ruleDraft.to.trim(), ruleDraft.prefixes, ruleDraft.strip, after, !!ruleDraft.perm, { next, ask, topics: draftTopics() })) setRuleDraft({ from: "", to: "", prefixes: true });
  };
  /** הנושאים של כלל מהטופס: כשהמתג "רק בשיעורי..." דלוק — הנושאים של הכלל שעורכים, או של השיעור הזה. */
  const draftTopics = (): string[] | undefined => {
    if (!ruleDraft.perm || !ruleDraft.byTopic) return undefined;
    const old = ruleDraft.edit ? recRules.find(r => r.id === ruleDraft.edit) : undefined;
    return old?.topics?.length ? old.topics : topicsOf(recording);
  };
  /** עריכה של כלל קיים (09.12.2026): נשמר כפי שהוא בטופס, באותו מזהה. העותק המקומי גובר עד שהמחשב מתעדכן. */
  const editRule = async (id: string, sources: string[], target: string, prefixes: boolean, afterWords: string[], nextWords: string[], ask: boolean, perm: boolean, topics?: string[]): Promise<boolean> => {
    if (!recording) return false;
    const old = recRules.find(r => r.id === id);
    if (!old) { say("הכלל כבר לא קיים", true); return false; }
    const to = edges(target);
    const from = [...new Set(sources.map(core).filter(w => w && w !== core(to)))];
    if (!from.length || !to) { say("כלל החלפה צריך מילה שגויה ומילה נכונה, שונות זו מזו", true, 4000); return false; }
    if ([...sources, target].some(w => /\s/.test(w.trim()))) { say("כלל החלפה הוא של מילה אחת במילה אחת", true, 4000); return false; }
    const after = [...new Set(afterWords.map(core).filter(Boolean))], next = [...new Set(nextWords.map(core).filter(Boolean))];
    const rule: Rule = { id, from, to, prefixes, edits: (old.edits ?? 0) + 1, ...(after.length ? { after } : {}), ...(next.length ? { next } : {}),
      ...(ask ? { sure: false } : {}), ...(perm ? { scope: "global" as const } : {}), ...(perm && topics?.length ? { topics } : {}) };
    const rule2: Rule = { ...rule, at: Date.now() };
    const sent = await sendOp({ op: "rule-edit", id, from, to, prefixes, after, next, sure: !ask, scope: perm ? "global" : "lesson", seen: old.from, topics: perm && topics?.length ? topics : [] },
      `עריכת כלל: ${ruleLine(rule)}`);
    if (!sent) return false;
    setLocalRules(v => ({ ...v, rules: { ...v.rules, [recording]: [...(v.rules[recording] ?? []).filter(r => r.id !== id), rule2] } }));
    say(`הכלל עודכן: ${ruleLine(rule)}` + (ask ? " · אחוזים גבוהים" : "") + (DRY ? " (מצב ניסיון)" : ""), false, 3800);
    return true;
  };
  /** מה כלל של "אחוזים גבוהים" מציע לכתוב במקום הזה (או null): מחושב כאן, כדי שיעבוד גם לכלל שעוד לא חזר מהמחשב. */
  const ruleHint = (it: ReviewItem): string | null => {
    const rules = rulesOf(recordingKey(it));
    const fromComputer = flagsOf(it).rule && flagsOf(it).rule !== it.place ? flagsOf(it).rule! : null;
    if (rules.every(isSure)) return fromComputer;
    const place = it.orig?.place ?? it.place, last = (it.orig?.before ?? it.context_before).slice(-1)[0], first = (it.orig?.after ?? it.context_after)[0];
    const now = applyText(place, rules, last, first).text, then = applyText(place, rules, last, first, "all").text;
    return then !== now ? then : fromComputer;
  };
  const fixKey = (side: string, d: number) => `${cur?.id}|${side}|${d}`;
  /** 09.12.2026 (16:10) — מילים נקבעות רק במקום המודגש שלמעלה. המפתח: השאלה ומספר המילה במקום. */
  const optKey = (wi: number) => `${cur?.id}|p|${wi}`;
  const readingWords = (r: Reading) => (r.text || "").split(/\s+/).filter(Boolean);
  const wordsOf = (t: string) => t.split(/\s+/).filter(Boolean);
  /** התשובה שבתוקף על השאלה שמוצגת: זו שנשמרה עכשיו ומחכה במקום, או זו שעורכים. */
  const curPrior = (): { answerId: string; shown: string; certain?: boolean } | undefined => !cur ? undefined
    : held && held.itemId === cur.id ? { answerId: held.opId, shown: held.shown, certain: held.certain } : editMode ? editMode.answers[cur.id] : undefined;
  /** הטקסט של התשובה שבתוקף, אם היא טקסט ("לא ברור" ו"המילים לא נאמרו" אינם טקסט שאפשר לתקן בו מילה). */
  const answeredText = (): string | null => { const p = curPrior(); return p && p.shown !== "לא ברור" && !p.shown.startsWith("(") ? p.shown : null; };
  /**
   * המקום המודגש כפי שהוא מוצג, והמילים שנקבעו בו (מספר המילה ← מה שנקבע; "" = לא נאמרה; אותה מילה = אושרה).
   * שאלה פתוחה: המילים של השאלה. תשובה קיימת: המילים של התשובה לפני התיקון (אם נקבעו בה מילים), אחרת הטקסט שנשמר.
   */
  const placeBase = (): { words: string[]; fixes: Record<number, string>; answered: boolean } => {
    const p = curPrior(), at = answeredText();
    if (cur && p && at !== null) {
      const a = ansFix[cur.id];
      if (a && a.opId === p.answerId) return { words: a.base, fixes: a.fixes, answered: true };
      return { words: wordsOf(at), fixes: {}, answered: true };
    }
    // מילה שתוקנה מתוך ההקשר של שאלה אחרת באותה הקלטה, ושייכת למקום הזה — מוצגת כאן מתוקנת מיד (10.12.2026)
    const others = cur ? Object.entries(wordFixes).flatMap(([k, f]) => {
      const [itemId, side, d] = k.split("|"), it = q.byId[itemId];
      return it && itemId !== cur.id && recordingKey(it) === recordingKey(cur) && (side === "before" || side === "after")
        ? [{ placeKey: it.place_key, side, d: Number(d), text: f.text }] : [];
    }) : [];
    const words = wordsOf(cur?.place ?? "");
    const fixes: Record<number, string> = cur ? contextFixesInPlace(cur.place_key, others) : {};
    words.forEach((_, wi) => { const f = optFixes[optKey(wi)]; if (f !== undefined) fixes[wi] = f; });
    return { words, fixes, answered: false };
  };
  const placeWords = () => placeBase().words;
  const placeFixes = () => placeBase().fixes;
  /** הנוסח כפי שיישמר: המילים שנקבעו למעלה גוברות, ושאר המילים הן של הנוסח שנבחר (גם של מתמלל אחר). */
  const fixedReading = (r: Reading): { text: string; changed: boolean; pieces: Piece[] } => {
    const words = readingWords(r), pieces = mergeFixes(placeWords(), placeFixes(), words);
    const text = piecesText(pieces);
    return { text, changed: text !== words.join(" "), pieces };
  };
  /** אישור של נוסח: אם נקבעו מילים למעלה, נשמר הנוסח עם המילים שנקבעו. */
  const chooseReading = (r: Reading, ri: number, certain?: boolean, next?: boolean) => {
    const f = fixedReading(r), b = placeBase();
    // המילים שנקבעו עוברות לנוסח שנבחר, ונשארות קבועות עליו
    const anchor = Object.keys(b.fixes).length ? moveFixes(b.words, b.fixes, readingWords(r)) : undefined;
    if (f.changed && f.text) void answer("typed", f.text, r, ri, certain, { anchor, next });
    else if (f.changed) void answer("pick", "", undefined, undefined, certain, { next });      // כל המילים נמחקו: "המילים לא נאמרו"
    else void answer("pick", r.text, r, ri, certain, { anchor, next });
  };
  /** שומר מיד את התשובה הקיימת עם המילים שנקבעו בה, ונשאר בשאלה. */
  const saveFixed = (base: string[], fixes: Record<number, string>) => {
    const text = piecesText(mergeFixes(base, fixes, base));
    void answer(text ? "typed" : "pick", text, undefined, undefined, curPrior()?.certain, { stay: true, anchor: { base, fixes } });
  };
  const openOpt = (wi: number, word: string) => {
    const fixed = placeFixes()[wi];
    setCtxPop({ side: "before", d: 0, word, shown: word, text: fixed !== undefined && fixed !== "" ? fixed : word, all: false, opt: { wi } });
  };
  /** התנאי "רק לפני" והרמה של כלל שנוצר מהחלונית של מילת הקשר. */
  const ctxRuleExtra = () => {
    if (!ctxPop) return {};
    const next = ctxPop.nextOn && ctxPop.next ? [ctxPop.next] : [];
    const conditioned = !!(ctxPop.afterOn && ctxPop.prev) || next.length > 0;
    return { next, ask: ctxPop.ask ?? askByDefault(ctxPop.word, conditioned, ctxPop.text.trim(), ctxPop.strip), topics: ctxPop.byTopic ? topicsOf(recording) : undefined };
  };
  const openCtx = (side: "before" | "after", d: number, word: string, shownWord: string, prev?: string, next?: string) => {
    const fixed = fixOf(side, d);
    setCtxPop({ side, d, word, shown: shownWord, text: fixed ? fixed.text : shownWord, all: false, prev: prev && core(prev) ? prev : undefined,
      next: next && core(next) ? next : undefined });
  };
  /** התיקון של מילת הקשר: מה שנעשה כאן, או מה שהמחשב כבר שמר (גם משאלה סמוכה, וגם אחרי סגירה ופתיחה). */
  const fixOf = (side: string, d: number): { text: string; opId: string; entry?: string; keep?: boolean } | undefined => {
    const local = wordFixes[fixKey(side, d)];
    if (local) return local;
    const c = cur ? (flagsOf(cur).fixed ?? []).find(f => f.side === side && f.d === d && !undone.includes(f.id)) : undefined;
    return c ? { text: c.new, opId: "", entry: c.id, keep: c.keep } : undefined;
  };
  /** מבטל תיקון קיים: מושך אותו מתור השליחה, או שולח ביטול (לפי הפעולה שנשלחה מכאן, או לפי מזהה התיקון במחשב). */
  const cancelFix = async (f: { opId: string; entry?: string }, word: string): Promise<boolean> => {
    if (f.opId) {
      if (!DRY && !(await outbox.withdraw(f.opId)) && !(await sendOp({ op: "undo", of: f.opId }, `ביטול תיקון: ${word}`))) return false;
      return true;
    }
    if (f.entry) {
      if (!(await sendOp({ op: "undo", entry: f.entry }, `ביטול תיקון: ${word}`))) return false;
      setUndone(u => [...u, f.entry as string].slice(-100));
    }
    return true;
  };
  /** האם אפשר לתקן את המילה הזאת לבדה (ולא רק בכלל לכל השיעור). */
  // 10.12.2026 (המשתמש: "למה????"): כל מילה שמוצגת אפשר לתקן לבד. עם התיקון נשלחות שתי המילים שלידה, והמחשב מוצא לפיהן
  // את המילה גם כשהיא רחוקה ממקום שמיעה (קודם: רק שלוש הקרובות, והשאר "רק ככלל לכל השיעור")
  const canFixAlone = (_d: number) => !!cur;
  const saveCtx = async (remove = false, given?: string) => {
    if (!cur || !ctxPop) return;
    const text = remove ? "" : (given ?? ctxPop.text).trim();
    if (ctxPop.opt) {                                                  // מילה מהמקום המודגש: נקבעת כאן, ונכנסת לכל נוסח שייבחר
      if (!remove && !text) { say("כתוב את המילה הנכונה, או לחץ \"המילה לא נאמרה\"", true); return; }
      const wi = ctxPop.opt.wi, k = optKey(wi), b = placeBase();
      if (b.answered && busy.current) { say("עוד שומר את התיקון הקודם. נסה שוב בעוד רגע", true, 3000); return; }
      const base = b.words, fixes = { ...b.fixes, [wi]: text }, answered = b.answered;
      if (!answered) setOptFixes(m => ({ ...m, [k]: text }));         // שאלה פתוחה: גם מילה שנשמרה כמו שהיא נקבעת (אושרה)
      if (ctxPop.all && text && text !== ctxPop.word) await createRule([ctxPop.word], text, true, ctxPop.strip, ctxPop.afterOn && ctxPop.prev ? [ctxPop.prev] : undefined, !!ctxPop.perm, ctxRuleExtra());
      else say(answered ? `נשמר: ${ctxPop.word} ← ${text || "(לא נאמרה)"}. המילה תישאר גם אם תבחר נוסח אחר מלמטה`
        : text === ctxPop.word ? `נקבע: "${text}" נכונה כמו שהיא. היא תגבר על כל נוסח שתבחר`
        : `נקבע: ${ctxPop.word} ← ${text || "(לא נאמרה)"}. עכשיו אשר למעלה, או בחר נוסח מלמטה`, false, 3800);
      setCtxPop(null);
      // 10.12.2026 (המשתמש: "ברגע שאני משנה ידנית כל מילה בטקסט הזה, הוא מקבל את זה... והשאלה לא עוברת"):
      // על תשובה קיימת התיקון נשמר מיד, ונשארים בשאלה. המילה נשארת קבועה גם על נוסח אחר שייבחר אחר כך.
      if (answered) saveFixed(base, fixes);
      return;
    }
    const key = fixKey(ctxPop.side, ctxPop.d);
    if (!remove && !text) { say("כתוב את המילה הנכונה, או לחץ \"המילה לא נאמרה\"", true); return; }
    const prev = fixOf(ctxPop.side, ctxPop.d);
    if (!remove && !prev && text === ctxPop.shown && !ctxPop.all) { say("לא שינית את המילה"); return; }
    if (prev && text === prev.text) { say("לא שינית את המילה"); return; }
    // כלל של השיעור מציג את המילה אחרת, והמשתמש כתב את מה שכתוב באמת: זו החרגה — "כאן המילה נכונה כמו שהיא"
    if (!remove && !prev && text === ctxPop.word && ctxPop.word !== ctxPop.shown) {
      if (!canFixAlone(ctxPop.d)) { say("המילה הזאת רחוקה מהמקום המודגש, ולכן אי אפשר להחריג אותה מהכלל מכאן", true, 5000); return; }
      const kept = await sendOp({ op: "word", place: cur.place_key, side: ctxPop.side, d: ctxPop.d, old: ctxPop.word, new: ctxPop.word, old_key: cur.old_key, near: [ctxPop.prev ?? null, ctxPop.next ?? null] },
        `נשארת כמו שהיא: ${ctxPop.word}`);
      if (!kept) return;
      setWordFixes(m => ({ ...m, [key]: { text: ctxPop.word, opId: kept } }));
      say(`נשמר: כאן נשארת "${ctxPop.word}", למרות הכלל של השיעור` + (DRY ? " (מצב ניסיון)" : ""), false, 4200);
      setCtxPop(null);
      return;
    }
    if (prev && !prev.keep && !remove && text === ctxPop.word) { await undoCtx(); return; }      // חזרה למילה המקורית = ביטול התיקון
    let did = false;
    if (canFixAlone(ctxPop.d) && (prev || text !== ctxPop.shown)) {
      if (prev) {                                                     // תיקון שני לאותה מילה: קודם מבטלים את הראשון, ורק אז שולחים חדש
        if (!(await cancelFix(prev, ctxPop.word))) return;
        await new Promise(r => window.setTimeout(r, 8));              // כדי שהביטול ייווצר לפני התיקון החדש
      }
      const sent = await sendOp({ op: "word", place: cur.place_key, side: ctxPop.side, d: ctxPop.d, old: ctxPop.word, new: text, old_key: cur.old_key, near: [ctxPop.prev ?? null, ctxPop.next ?? null] },
        `תיקון מילה: ${ctxPop.word} ← ${text || "(לא נאמרה)"}`);
      if (!sent) return;
      setWordFixes(m => ({ ...m, [key]: { text, opId: sent } }));
      did = true;
    }
    if (ctxPop.all && text && text !== ctxPop.word) did = (await createRule([ctxPop.word], text, true, ctxPop.strip, ctxPop.afterOn && ctxPop.prev ? [ctxPop.prev] : undefined, !!ctxPop.perm, ctxRuleExtra())) || did;
    else if (did) say(`נשמר: ${ctxPop.word} ← ${text || "(לא נאמרה)"}` + (DRY ? " (מצב ניסיון)" : ""));
    else if (!canFixAlone(ctxPop.d)) say("את המילה הזאת אפשר לתקן רק ככלל לכל השיעור. סמן \"להחליף כך בכל השיעור\"", true, 5000);
    if (did) setCtxPop(null);
  };
  const undoCtx = async () => {
    if (!ctxPop) return;
    if (ctxPop.opt) {
      const wi = ctxPop.opt.wi, k = optKey(wi), b = placeBase();
      if (b.answered && busy.current) { say("עוד שומר את התיקון הקודם. נסה שוב בעוד רגע", true, 3000); return; }
      const base = b.words, fixes = { ...b.fixes }, answered = b.answered;
      delete fixes[wi];
      if (!answered) setOptFixes(m => { const c = { ...m }; delete c[k]; return c; });
      setCtxPop(null);
      say("המילה כבר לא קבועה");
      if (answered) saveFixed(base, fixes);
      return;
    }
    const key = fixKey(ctxPop.side, ctxPop.d);
    const fixed = fixOf(ctxPop.side, ctxPop.d);
    if (!fixed) return;
    if (!(await cancelFix(fixed, ctxPop.word))) return;
    setWordFixes(m => { const c = { ...m }; delete c[key]; return c; });
    setCtxPop(null);
    say("התיקון בוטל");
  };

  const popSave = () => {
    if (!cur || !wordPop) return;
    const text = wordPop.text.trim();
    // "להחליף כך בכל השיעור" גם מהמקום המודגש: רק כשזו מילה אחת מול מילה אחת
    const from = (cur.orig?.place ?? cur.place).trim();
    const before = (cur.orig?.before ?? cur.context_before);
    if (wordPop.all && text && from && !/\s/.test(text) && !/\s/.test(from))
    {
      const behind = (cur.orig?.after ?? cur.context_after)[0];
      const next = wordPop.nextOn && behind ? [behind] : [];
      const conditioned = !!(wordPop.after && before.length) || next.length > 0;
      void createRule([from], text, true, undefined, wordPop.after && before.length ? [before[before.length - 1]] : undefined, !!wordPop.perm,
        { next, ask: wordPop.ask ?? askByDefault(from, conditioned, text), topics: wordPop.byTopic ? topicsOf(recording) : undefined });
    }
    const r = cur.readings.find(x => x.text === text);
    if (r) { chooseReading(r, cur.readings.indexOf(r)); return; }
    if (!text) { say("כתוב מה נאמר, או בחר אחת מהאפשרויות", true); return; }
    void answer("typed", text);
  };

  const skip = () => {
    if (held) { goNext(held.state); return; }
    // 11.12.2026 (המשתמש: "כן, לשמור עם המילה שתיקנתי"): בשאלה פתוחה שתוקנה בה מילה, "הבא" שומר את המקום עם המילים שתוקנו ועובר הלאה
    if (cur && !curPrior() && Object.keys(placeFixes()).length) { popYes(false, true); return; }
    goNext(editMode ? passCurrent(q) : skipCurrent(q));
  };
  /** "הקודם" (10.12.2026): חזרה לשאלה שעברת עליה. אם ענית עליה — התשובה מוצגת כמו תשובה שמחכה במקום:
   *  "הבא" משאיר אותה, תשובה אחרת מחליפה אותה, "בטל" מבטל אותה. */
  /** לאן "הקודם" יכול לחזור. base: התור כולל התשובה שנשמרה עכשיו על השאלה הנוכחית ומחכה במקום (נמצא בביקורת: בלי זה
   *  השאלה חזרה כפתוחה). רק לשאלה פתוחה, או לשאלה שנענתה ורשומה בהיסטוריה (או בעריכת התשובות) — לא לשאלה שנענתה בתור קודם. */
  const backIds = () => {
    const base = held && cur && held.itemId === cur.id ? held.state : q;
    const ok = (id: string) => !!base.byId[id] && (!base.answered.includes(id) || base.history.some(h => h.itemId === id) || !!editMode?.answers[id]);
    // הקודם = השאלה שלפני הנוכחית בסדר הביקור (ואם הנוכחית חדשה — האחרונה שביקרו בה)
    const at = cur ? trail.indexOf(cur.id) : -1;
    const ids = (at >= 0 ? trail.slice(0, at) : trail).filter(id => id !== cur?.id && ok(id));
    return { base, ids };
  };
  /** בשאלה הראשונה של הסבב (13.12.2026, המשתמש: "למה הקודם לא עובד"): התשובה האחרונה שנתת בהקלטה הזאת, גם מסבב קודם. */
  const lastAnswered = () => {
    const done = history.filter(a => !a.moved && a.item && a.item.id !== cur?.id).sort((x, y) => (x.at < y.at ? -1 : x.at > y.at ? 1 : 0));
    return done[done.length - 1];
  };
  const goBack = () => {
    if (busy.current) return;
    const { base, ids } = backIds();
    const id = ids[ids.length - 1];
    if (!id) {
      const last = lastAnswered();
      if (!last) { say("עוד לא ענית על שום שאלה בהקלטה הזאת"); return; }
      const minuteOf = (a: HistoryAnswer) => Math.floor((a.item.t0 ?? 0) / 60), minute = minuteOf(last);
      const list = history.filter(a => !a.moved && a.item && minuteOf(a) === minute).sort((x, y) => (x.item.t0 ?? 0) - (y.item.t0 ?? 0));
      playerRef.current?.stop();
      startEdit(list, minute, Math.max(0, list.indexOf(last)));
      say("חזרה לתשובה האחרונה שנתת בהקלטה הזאת", false, 2600);
      return;
    }
    const { state, resume, answerId } = backTo(base, id);
    if (cur) { const leaving = cur.id; setTrail(t => (t.includes(leaving) ? t : [...t, leaving].slice(-200))); }
    playerRef.current?.stop();
    resetQuestion();
    setQ(state);
    setScreen("question");
    if (resume && answerId) {
      const log = [...sessionLog].reverse().find(e => e.id === answerId);
      const shownText = !log ? "" : log.kind === "unclear" ? "לא ברור" : (log.typed_text || log.chosen_text || "(כלום — המילים לא נאמרו)");
      setHeld({ state: resume, opId: answerId, itemId: id, shown: shownText, certain: !!log?.certain });
    }
  };
  // הקלטה אחרת: אין "הקודם" לשאלות של ההקלטה הקודמת
  useEffect(() => { setTrail([]); }, [recording]);

  const undo = async () => {
    if (held && held.itemId === cur?.id && held.replaced) {            // ביטול של תיקון מילה: חוזרת התשובה שהייתה לפניו
      const r = held.replaced;
      await withdrawHeld();
      if (r.shown === "לא ברור") void answer("unclear", null, undefined, undefined, r.certain, { stay: true });
      else { const t = r.shown.startsWith("(") ? "" : r.shown; void answer(t ? "typed" : "pick", t, undefined, undefined, r.certain, { stay: true, anchor: r.anchor }); }
      setHit(null); say("התיקון בוטל. חזרה התשובה הקודמת"); return;
    }
    if (held) { await withdrawHeld(); setHit(null); say("התשובה בוטלה"); return; }      // התשובה שמחכה במקום
    const { state, undone } = undoLast(q);
    if (!undone) { say("אין מה לבטל"); return; }
    if (!DRY && !(await outbox.withdraw(undone.answerId))) {
      // התשובה כבר נשלחה: שולחים "ביטול" — המחשב יבטל את ההחלה (או שלא החיל עדיין, ואז אין מה לבטל)
      await outbox.add(makeAnswer({ item_id: undone.itemId, kind: "undo", undo_of: undone.answerId, label: state.byId[undone.itemId]?.place }));
      void flush();
    }
    setSessionDone(m => { const c = { ...m }; delete c[undone.itemId]; return c; });
    logUndo(undone.answerId, undone.itemId);
    resetQuestion();
    setQ(state);
    setScreen("question");
    say("התשובה בוטלה");
  };

  // ------------------------------------------------------------ באפליקציה לטלפון: פסי המערכת, מסך דולק, מסך הנעילה, כפתור החזרה
  useEffect(() => {
    const [bar, dark] = THEME_BAR[prefs.theme] ?? THEME_BAR.paper;
    plat.onTheme?.(prefs.theme, bar, dark);
  }, [plat, prefs.theme]);

  const answering = auth === "in" && screen === "question";
  useEffect(() => {
    plat.onAnswering?.(answering);
  }, [plat, answering]);
  useEffect(() => () => { plat.onAnswering?.(false); plat.media?.clear(); }, [plat]);

  // פקדי ההשמעה במסך הנעילה: מתעדכנים רק כשמשהו באמת השתנה (הדף מצטייר הרבה בזמן השמעה)
  const mediaKey = useRef("");
  const playingNow = !!playerRef.current?.playing;
  useEffect(() => {
    const m = plat.media;
    if (!m) return;
    if (!answering || !cur) {
      if (mediaKey.current) { mediaKey.current = ""; m.clear(); }
      return;
    }
    const info = { title: cur.item_title || "בדיקת תמלולים", text: cur.place ? `"${cur.place}"` : "מקום לבדיקה", playing: playingNow };
    const key = JSON.stringify(info);
    if (key === mediaKey.current) return;
    mediaKey.current = key;
    m.update(info);
  }, [plat, answering, cur, playingNow]);

  const onMedia = useRef<(a: MediaAction) => void>(() => undefined);
  onMedia.current = (a) => {
    const pl = playerRef.current;
    if (!pl || !answering) return;
    unlocked.current = true;
    if (a === "replay" || !pl.window) void play();
    else if (a === "pause") { if (pl.playing) pl.toggle(); }
    else if (a === "play") { if (!pl.playing) pl.toggle(); }
    else pl.toggle();
  };
  useEffect(() => plat.media?.onAction(a => onMedia.current(a)), [plat]);

  const onBack = useRef<() => boolean>(() => false);
  onBack.current = () => {
    if (chatOpen) { closeChat(); return true; }                        // חלונית ההודעות נסגרת, והמסך שמתחת נשאר כמו שהוא
    if (sheet) { setSheet(null); return true; }
    if (ctxPop) { setCtxPop(null); return true; }
    if (rulesOpen) { setRulesOpen(false); return true; }
    if (wordPop) { setWordPop(null); return true; }
    if (drop) { setDrop(null); return true; }
    if (typing) { setTyping(false); return true; }
    if (expanded) { setExpanded(false); return true; }
    if (auth === "in" && screen !== "home") { playerRef.current?.stop(); setScreen("home"); setRecording(null); return true; }
    return false;
  };
  useEffect(() => plat.onBack?.(() => onBack.current()), [plat]);

  // ------------------------------------------------------------ מקלדת (כשפותחים במחשב)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (chatOpen) { if (e.key === "Escape") closeChat(); return; }   // חלונית ההודעות פתוחה: הקלדה הולכת להודעה, לא לשאלה שמאחוריה
      if (e.key === "Escape" && (ctxPop || rulesOpen)) { setCtxPop(null); setRulesOpen(false); return; }
      if (ctxPop || rulesOpen) return;                                // חלונית פתוחה: קיצורי המקלדת של השאלה לא פועלים
      if (e.key === "Escape" && wordPop) { setWordPop(null); return; }
      if ((e.target as HTMLElement)?.closest("input,textarea") || sheet || wordPop || screen !== "question" || !cur) return;
      if (e.key === "Enter" && held) { e.preventDefault(); goHeld(); return; }
      if ((e.ctrlKey || e.metaKey) && !e.altKey) {                  // Ctrl+Z מבטל את התשובה האחרונה — לפי המקש הפיזי, גם במקלדת עברית
        if (e.code === "KeyZ" && !e.shiftKey) { e.preventDefault(); void undo(); }
        return;
      }
      if (e.key === "Escape" && drop) { setDrop(null); return; }
      if (e.key === " ") { e.preventDefault(); playerRef.current?.toggle(); }
      else if (/^[1-9]$/.test(e.key)) { const r = cur.readings[+e.key - 1]; if (r) chooseReading(r, +e.key - 1); }
      else if (e.key === "u" || e.key === "ו") void undo();
      else if (e.key === "r" || e.key === "ר") void play();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  // ================================================================ תצוגה
  const prog = progress(q);
  const syncChip = () => {
    if (auth !== "in") return null;
    if (DRY) return <span className="rv-sync wait">{MOCK ? "ניסיון מהמחשב" : "ניסיון"}</span>;
    if (pending) return <span className="rv-sync wait" title="תשובות שעוד לא הגיעו לענן — יישלחו לבד"><CloudOff className="i" />{pending} ממתינות לשליחה</span>;
    if (!online) return <span className="rv-sync wait"><CloudOff className="i" />בלי חיבור</span>;
    if (cloudState === "error") return <span className="rv-sync wait"><CloudOff className="i" />אין חיבור לענן</span>;
    return <span className="rv-sync"><Cloud className="i" />מסונכרן</span>;
  };

  const top = (
    <header className="rv-top" ref={topRef}>
      <div className="rv-top-row">
        {screen === "home"
          ? <span className="rv-ib" aria-hidden="true"><Headphones className="i" /></span>
          : <button className="rv-ib" type="button" aria-label={editMode ? "חזרה לרשימת הנבדקו" : "לכל ההקלטות"} onClick={() => { playerRef.current?.stop(); if (editMode) { leaveEdit(); return; } setScreen("home"); setRecording(null); }}><ChevronRight className="i" /></button>}
        <div className="rv-title">
          <b>{screen === "home" ? "בדיקת תמלולים" : (cur?.item_title || q.byId[q.order[0]]?.item_title || "בדיקת תמלולים")}</b>
          <span>{screen === "home" ? "שאלה אחת בכל פעם · מהחשודה ביותר" : (cur?.set_title || "")}</span>
        </div>
        <button className={`rv-ib ${chatNew ? "rv-ib-new" : ""}`} type="button" data-testid="rv-report" data-new={chatNew ? "1" : undefined}
          aria-label={chatNew ? "הודעה למחשב — יש תשובה חדשה" : "הודעה למחשב"} onClick={() => void openChat()}><MessageCircle className="i" /></button>
        {screen === "question" && <button className="rv-ib" type="button" data-testid="rv-quick" aria-pressed={editWords}
          aria-label="מצב העבודה: מעבר לשאלה הבאה, ותיקון מילה במילה" onClick={() => setSheet("quick")}><ListChecks className="i" /></button>}
        <button className="rv-ib" type="button" aria-label="הגדרות השמעה ומראה" onClick={() => setSheet(screen === "question" ? "audio" : "look")}>
          <SlidersHorizontal className="i" />
        </button>
      </div>
      <div className="rv-prog">
        {screen === "question" || screen === "done" ? <>
          <b>{prog.pos} מתוך {prog.total}</b>
          <span className="rv-track" role="progressbar" aria-valuemin={0} aria-valuemax={prog.total} aria-valuenow={prog.done} aria-label="התקדמות">
            <i style={{ width: `${prog.total ? (100 * prog.done / prog.total).toFixed(1) : 0}%` }} />
          </span>
        </> : <span style={{ flex: 1 }} />}
        {syncChip()}
      </div>
    </header>
  );

  const body = () => {
    if (auth === "checking") return <div className="rv-card rv-muted"><Loader2 className="i" /> בודק התחברות…</div>;
    if (auth === "out" && plat.LoginView) return <plat.LoginView />;
    if (auth === "out") return (
      <div className="rv-card">
        <h1 className="rv-h1" style={{ marginTop: 0 }}>צריך להתחבר</h1>
        <p className="rv-lead">הבדיקה שמורה בחשבון שלך באתר. התחבר פעם אחת, ואחר כך היא תיפתח ישר גם בלי חיבור.</p>
        <button className="rv-btn primary rv-big" type="button" onClick={() => navigate("/login")}><LogIn className="i" />כניסה לאתר</button>
      </div>
    );
    if (screen === "home") return home();
    if (screen === "start") return start();
    if (screen === "done") return done();
    return question();
  };

  const home = () => {
    // 09.12.2026 (תקלה שהמשתמש דיווח: "לא רואים את השיעור, הכול ריק") — הקלטה שכל המקומות שלה נענו נעלמה מהרשימה,
    // ואיתה הדרך ל"נבדקו" ולתמלול המלא. עכשיו כל הקלטה שהמחשב העלה מוצגת, גם כשלא נשאר בה מה לבדוק.
    const open = recordings(shown);
    const known = [...ops.map(o => ({ key: o.recording, title: o.title || o.recording, setTitle: o.setTitle || "" })), ...(mockRec ? [mockRec] : [])];
    const recs = [...open, ...known.filter((r, i) => !open.some(x => x.key === r.key) && known.findIndex(x => x.key === r.key) === i)
      .map(r => ({ ...r, counts: { a: 0, b: 0, c: 0 }, total: 0 }))];
    return (
      <div className="rv-q">
        {DRY && <div className="rv-dry">{MOCK ? "מצב ניסיון מהשרת שבמחשב: התשובות לא יישמרו." : "מצב ניסיון: התשובות לא יישמרו."}</div>}
        <h1 className="rv-h1">מה לבדוק?</h1>
        <p className="rv-lead">בכל הקלטה — המקומות שבהם הכי סביר שהטקסט הנכון טועה, לפי הסדר. כל תשובה נשמרת בענן, והמחשב מחיל אותה כשהוא דלוק.</p>
        {cloudState === "notready" && !items.length && <div className="rv-card">
          <b>הבדיקה עוד לא הופעלה בענן.</b>
          <p className="rv-muted rv-small" style={{ margin: "6px 0 0" }}>אחרי ההפעלה, המחשב יעלה לכאן את המקומות לבדיקה לבד.</p></div>}
        {loaded && cloudState === "error" && !recs.length && <div className="rv-card">
          <b>{MOCK ? "השרת שבמחשב לא עונה כרגע." : "אין חיבור לענן כרגע."}</b>
          <p className="rv-muted rv-small" style={{ margin: "6px 0 10px" }}>{MOCK ? "מצב ניסיון עובד רק כשהמחשב דלוק והשרת שלו פועל." : "התשובות נשמרות בטלפון ויישלחו לבד כשהחיבור יחזור."}</p>
          <button className="rv-btn" type="button" onClick={() => void load()}><RotateCcw className="i" />נסה שוב</button></div>}
        {loaded && cloudState === "ok" && !recs.length && <div className="rv-card rv-muted">
          {online ? "אין כרגע מקומות לבדיקה. המחשב מעלה מקומות חדשים כשהוא דלוק." : "אין חיבור, ואין עדיין מקומות שמורים בטלפון."}</div>}
        {!loaded && <div className="rv-card rv-muted">טוען…</div>}
        <div className="rv-list">
          {recs.map(r => (
            <button key={r.key} type="button" className="rv-rec" onClick={() => openRecording(r.key)}>
              <h3>{r.title}</h3>
              <div className="rv-muted rv-small">{r.setTitle}</div>
              {r.total ? <div className="rv-counts">
                <span>חשד חזק <b>{r.counts.a}</b></span><span>לא הוכרע <b>{r.counts.b}</b></span><span>חשד חלש <b>{r.counts.c}</b></span>
              </div> : <div className="rv-counts" data-testid="rv-rec-done"><span><CheckCircle2 className="i" /> התור ריק · נבדקו והתמלול המלא בפנים</span></div>}
            </button>
          ))}
        </div>
        {!plat.inApp && <button className="rv-btn ghost" type="button" style={{ marginTop: 16, width: "100%" }} onClick={() => navigate("/")}>
          <ChevronRight className="i" />חזרה לאתר</button>}
        {notes.length > 0 && <div className="rv-notes">
          <h3 className="rv-small rv-muted" style={{ margin: "10px 2px 0" }}>הערות מהמחשב</h3>
          {notes.slice(0, 8).map(n => <div key={n.answer_id} className="rv-note"><AlertTriangle className="i" style={{ width: 16, height: 16, verticalAlign: -3 }} />{" "}
            <b>{n.place || "מקום"}</b> — {n.note}</div>)}
        </div>}
        {plat.HomeExtra && <plat.HomeExtra items={items.length} loaded={loaded} cloudState={cloudState} online={online} />}
      </div>
    );
  };

  const start = () => {
    const whole = selectItems(shown, recording, "");
    const all = selectItems(shown, recording, "", range, prefs.onlySig, prefs.pick);
    const inRange = selectItems(shown, recording, "", range);
    const aloneCount = inRange.filter(i => flagsOf(i).alone).length, sampleCount = inRange.filter(i => flagsOf(i).sample).length;
    const lightCount = selectItems(shown, recording, prefs.tier, range).length - selectItems(shown, recording, prefs.tier, range, true).length;
    const c = { a: 0, b: 0, c: 0 } as Record<Tier, number>;
    all.forEach(i => { c[i.tier] += 1; });
    const n = selected.filter(i => !pendingIds.includes(i.id) && !q.answered.includes(i.id)).length;     // גם מה שנענה עכשיו מתוך הטקסט המלא
    const lastMinute = Math.ceil(Math.max(0, ...whole.map(i => i.t0 ?? 0)) / 60);
    // אילו דקות כבר נבדקו: מה שנסגר בענן (גם מהמחשב), מה שמחכה בטלפון לשליחה, ומה שנענה מאז שהדף נפתח
    const answeredHere = new Set([...pendingIds, ...Object.keys(sessionDone)]);
    // 09.12.2026 (המשתמש: "זה נראה שהכול נענה. מה הולך פה?") — מילים שעוד לא הוכרעו ואינן בתור (מקום שתוקנה בו מילה ביד)
    // נספרות גם הן: הדקה שלהן אינה "בוצעה", ויש כפתור שמוביל אליהן בתמלול המלא.
    const looseTimes = shownText.flatMap(c => c.units).filter(isLooseWord).map(u => u.t ?? null);
    const goOpenWords = () => { setOpenOnly(true); setOnlyFixes(false); setCleanView(false); setStartTab("text"); };
    const checked = checkedLine(checkedRanges([...whole.filter(i => !answeredHere.has(i.id)), ...looseTimes.map(t0 => ({ t0, readings: [] }))], [
      ...doneMarks.filter(d => `${d.set_id}/${d.item_id}` === recording),
      ...whole.filter(i => pendingIds.includes(i.id) && !sessionDone[i.id]),
      ...Object.values(sessionDone).filter(d => `${d.set_id}/${d.item_id}` === recording),
    ]));
    const chip = (v: Tier | "", t: string) => (
      <button type="button" aria-pressed={prefs.tier === v} onClick={() => { setPrefs({ tier: v }); setQ(mergeItems(emptyQueue(), selectItems(shown, recording, v, range, prefs.onlySig, prefs.pick), pendingIds)); }}>{t}</button>
    );
    // 09.12.2026 — שתי לשוניות: מה שנשאר לבדוק, ומה שכבר נבדק (לפי השלבים שבוצעו, עם אפשרות לשמוע שוב ולשנות)
    const recTitle = whole[0]?.item_title || history[0]?.item.item_title || ops.find(o => o.recording === recording)?.title || (mockRec?.key === recording ? mockRec.title : "") || "";
    const tabs = (
      <div className="rv-tabs" role="tablist">
        <button type="button" role="tab" aria-selected={startTab === "todo"} data-testid="rv-tab-todo" onClick={() => setStartTab("todo")}>לבדיקה ({n})</button>
        <button type="button" role="tab" aria-selected={startTab === "done"} data-testid="rv-tab-done" onClick={() => setStartTab("done")}>נבדקו ({history.length})</button>
        <button type="button" role="tab" aria-selected={startTab === "text"} data-testid="rv-tab-text" aria-label="התמלול המלא" title="התמלול המלא" onClick={() => setStartTab("text")}><FileText className="i" /></button>
      </div>
    );
    if (startTab === "text") {
      // 09.12.2026 (בקשת המשתמש): כל התמלול מתחילתו עד סופו, עם כל התיקונים; לחיצה על מילה (בטלפון: לחיצה ארוכה) מתקנת אותה
      const chunks = shownText;                                      // כולל מה שתוקן או נענה בטלפון ועוד מחכה למחשב
      const tc = textCounts(chunks);
      return (
        <div className="rv-q">
          {DRY && <div className="rv-dry">מצב ניסיון: התשובות לא יישמרו ולא יירשמו.</div>}
          <div className="rv-card">
            <h1 className="rv-h1" style={{ marginTop: 0 }}>{recTitle}</h1>
            {tabs}
            {!chunks.length ? <p className="rv-lead" data-testid="rv-ft-empty">{textState === "loading" ? "טוען את הטקסט..." : textState === "error" ? "הטקסט לא נטען. צריך חיבור." : "המחשב עוד לא העלה את הטקסט של ההקלטה הזאת."}</p> : <>
              <div className="rv-ftbar">
                <span className="rv-small rv-muted" data-testid="rv-ft-sum">{tc.fixed} תיקונים{tc.hints ? ` · ${tc.hints} הצעות של כללים` : ""}</span>
                {/* המקומות שעוד לא הוכרעו: כפתור שמציג רק אותם, כדי שיהיה קל למצוא ולסיים אותם */}
                {(tc.open > 0 || openOnly) && <button type="button" className="rv-ftonly rv-ftopen" role="switch" aria-checked={openOnly} data-testid="rv-ft-open"
                  title="להציג רק את המקומות שעוד לא הוכרעו" onClick={() => { setOpenOnly(v => !v); setOnlyFixes(false); setCleanView(false); }}>{tc.open} פתוחים</button>}
                <button type="button" className="rv-zoombtn" aria-label="הקטן את הטקסט" disabled={prefs.size <= 14} onClick={() => setPrefs({ size: clamp(prefs.size - 2, 14, 34) })}>א−</button>
                <button type="button" className="rv-zoombtn" aria-label="הגדל את הטקסט" disabled={prefs.size >= 34} onClick={() => setPrefs({ size: clamp(prefs.size + 2, 14, 34) })}>א+</button>
                <button type="button" className="rv-ftonly" role="switch" aria-checked={onlyFixes} data-testid="rv-ft-only" onClick={() => { setOnlyFixes(v => !v); setCleanView(false); setOpenOnly(false); }}>רק תיקונים</button>
                <button type="button" className="rv-ftonly" role="switch" aria-checked={cleanView} data-testid="rv-ft-clean" title="כל הטקסט בלי סימונים; מסומן רק התיקון האחרון"
                  onClick={() => { setCleanView(v => !v); setOnlyFixes(false); setOpenOnly(false); }}>נקי</button>
              </div>
              {/* נגיעה במילה: הנגן קופץ לכאן, נשאר למעלה בזמן הגלילה, ומשמיע את המקום. לחיצה ארוכה: תיקון */}
              {txtItem && <div className="rv-ftplayer" data-testid="rv-ftplayer">
                <div className="rv-ftplayer-top"><b data-testid="rv-ftplaying">{mmss(txtItem.t0)} · {txtItem.place}</b>
                  <button type="button" className="rv-zoombtn" aria-label="סגור את הנגן" data-testid="rv-ftplayer-x" onClick={() => { playerRef.current?.stop(); setTxtItem(null); setExtra({ b: 0, a: 0 }); }}>✕</button></div>
                {audioCard(marginsInClip({ t0: txtItem.t0, t1: txtItem.t1, clip_t0: txtItem.clip_t0, clip_t1: txtItem.clip_t1, hasClip: !txtItem.audio_url }), txtItem)}
              </div>}
              <div className="rv-ft" data-testid="rv-ft">
                {(() => {
                  // תצוגה נקייה: שום סימון, חוץ מהתיקון האחרון. מילה שנמחקה ("לא נאמרה") פשוט לא מוצגת
                  const word = (u: TextUnit) => { const last = cleanView && u.s === lastFix, mark = !cleanView || last;
                    if (cleanView && !last && !u.text) return null;
                    return (
                    <span key={u.s} className={`ftw ${mark && u.kind ? "k" + u.kind : ""} ${mark && u.sure ? "sure" : ""} ${last ? "last" : ""} ${txtItem?.id === `text:${recording}:${u.s}` ? "now" : ""}`} data-testid="rv-ftw" data-s={u.s} data-kind={u.kind || undefined} data-sure={u.sure ? "1" : undefined}
                      data-marked={mark && (u.kind || last) ? "1" : undefined}
                      title={mark && u.was && u.was !== u.text ? `היה: ${u.was}` : undefined} {...pressProps(() => openTxt(u), () => listenUnit(u))}>{(() => {
                        const add = mark ? addedWords(u) : null;      // מילים שנוספו: מסומנות בנפרד, כדי שיראו מה התווסף
                        if (!add) return u.text || "∅";
                        return <>{add.before && <b className="add" data-testid="rv-ftadd">{add.before} </b>}{add.same}{add.after && <b className="add" data-testid="rv-ftadd"> {add.after}</b>}</>;
                      })()}{" "}</span>); };
                  // "רק תיקונים": רק התיקונים עצמם, כל אחד עם שלוש מילים מכל צד (ולא קטעים שלמים)
                  if (openOnly && !tc.open) return <p className="rv-lead" data-testid="rv-ft-noopen">לא נשארו מקומות פתוחים. כל המילים הוכרעו.</p>;
                  if (onlyFixes || openOnly) return chunks.map(c => ({ c, runs: fixRuns(c.units, 3, openOnly ? (u => u.kind === "o") : undefined) })).filter(x => x.runs.length).map(({ c, runs }) => (
                    <div key={c.key} className="rv-ftp"><small className="t">{mmss(c.t0)}</small>
                      {runs.map(run => { const first = c.units[0].s, last = c.units[c.units.length - 1].s;
                        // שלוש נקודות: יש כאן מילים שלא מוצגות (הן לא חסרות). נגיעה מציגה את כל הטקסט
                        const gap = (k: string) => <button key={k} type="button" className="rv-ftgap" data-testid="rv-ftgap" aria-label="יש כאן מילים שלא מוצגות. הצג את כל הטקסט"
                          onClick={() => { setOnlyFixes(false); setOpenOnly(false); say("מוצג כל הטקסט"); }}>…</button>;
                        return <p key={run[0].s} className="rv-ftrun" data-testid="rv-ftrun">{run[0].s !== first && gap("a")}{run.map(word)}{run[run.length - 1].s !== last && gap("b")}</p>; })}
                    </div>));
                  return chunks.map(c => <p key={c.key} className="rv-ftp"><small className="t">{mmss(c.t0)}</small>{c.units.map(word)}</p>);
                })()}
              </div>
            </>}
          </div>
        </div>
      );
    }
    if (startTab === "done") {
      // 09.12.2026 (בקשת המשתמש): לפי הדקות של ההקלטה — אילו דקות נסגרו ואילו נשארו. לחיצה על דקה מציגה את התשובות שלה
      const stillOpen = whole.filter(i => !answeredHere.has(i.id));
      const openIds = new Set(stillOpen.map(i => i.id));
      const mins = buildMinutes(history, [...stillOpen.map(i => i.t0), ...looseTimes]);
      const inQueue = (minute: number) => stillOpen.filter(i => i.t0 != null && Math.floor(i.t0 / 60) === minute).length;
      const movedList = history.filter(a => a.moved);
      const cell = typeof openMin === "number" ? mins.find(m => m.minute === openMin) : undefined;
      const list = openMin === "moved" ? movedList : (cell?.answers ?? []);
      const doneCount = mins.filter(m => m.state === "done").length, leftCount = mins.filter(m => m.open > 0).length;
      return (
        <div className="rv-q">
          {DRY && <div className="rv-dry">מצב ניסיון: התשובות לא יישמרו ולא יירשמו.</div>}
          <div className="rv-card">
            <h1 className="rv-h1" style={{ marginTop: 0 }}>{recTitle}</h1>
            {tabs}
            {!mins.length && !movedList.length ? <p className="rv-lead" data-testid="rv-nostages">עוד לא ענית על מקומות בהקלטה הזאת.</p> : <>
              <p className="rv-small rv-muted" style={{ margin: "0 0 8px" }} data-testid="rv-hsum">נענו {history.length} · נשארו {stillOpen.length}{looseTimes.length ? ` · מילים שעוד לא הוכרעו ${looseTimes.length}` : ""} · דקות שבוצעו {doneCount} · דקות שנשארו {leftCount}</p>
              {looseTimes.length > 0 && <button className="rv-btn" type="button" style={{ margin: "0 0 10px" }} data-testid="rv-open-words" onClick={goOpenWords}>
                <FileText className="i" />{looseTimes.length} מילים שעוד לא הוכרעו · הצג בתמלול המלא</button>}
              <div className="rv-mins" data-testid="rv-mins">
                {mins.map(m => (
                  <button key={m.minute} type="button" className={`rv-min ${m.state}`} data-testid="rv-min" data-min={m.minute} data-state={m.state}
                    aria-pressed={openMin === m.minute} disabled={m.state === "empty"}
                    aria-label={`דקה ${m.minute}: ${m.state === "done" ? "בוצע" : m.state === "empty" ? "אין מקומות" : `נשארו ${m.open}`}`}
                    onClick={() => setOpenMin(openMin === m.minute ? null : m.minute)}>
                    <b>{m.minute}</b><small>{m.state === "done" ? "✓" : m.open ? m.open : ""}</small></button>))}
                {movedList.length > 0 && <button type="button" className="rv-min moved" data-testid="rv-min-moved" aria-pressed={openMin === "moved"}
                  onClick={() => setOpenMin(openMin === "moved" ? null : "moved")}><b>זזו</b><small>{movedList.length}</small></button>}
              </div>
              {(cell || openMin === "moved") && <div className="rv-stage-body" data-testid="rv-min-body">
                <div className="rv-row">
                  <b style={{ flex: 1 }}>{openMin === "moved" ? "מקומות שזזו" : `דקה ${cell!.minute}`} · נענו {list.length}{cell?.open ? ` · נשארו ${cell.open}` : ""}</b>
                  {cell && cell.open > 0 && (inQueue(cell.minute) > 0
                    ? <button className="rv-btn primary" type="button" data-testid="rv-min-rest"
                      onClick={() => { applyRange([cell.minute, cell.minute + 1]); setStartTab("todo"); }}>לענות על {inQueue(cell.minute)}</button>
                    : <button className="rv-btn primary" type="button" data-testid="rv-min-words" onClick={goOpenWords}>לתמלול המלא</button>)}
                </div>
                {list.map((a, i) => { const txt = answerText(a), same = a.kind !== "unclear" && txt === a.item.place; return (
                  <button key={a.id} type="button" className="rv-hrow" data-testid="rv-hrow"
                    onClick={() => (a.moved ? say("המקום הזה זז בטקסט אחרי שענית. התשובה שלך שמורה ונספרת; לשנות אותה אפשר רק במחשב", true, 6000) : startEdit(list, cell!.minute, i))}>
                    <span className="t">{a.moved ? "—" : mmss(a.item.t0)}</span>
                    <span className="x">{a.moved ? <><s>{a.was}</s> ← <b>{txt}</b></> : same ? <><Check className="i" /> <b>{txt}</b></> : <><s>{a.item.place || "(כלום)"}</s> ← <b>{txt}</b></>}
                      {(a.status !== "applied" || a.moved || openIds.has(a.item.id)) && <small>{statusText(a)}{!a.moved && openIds.has(a.item.id) ? " · המקום חזר לתור" : ""}</small>}</span>
                    <Pencil className="i" />
                  </button>); })}
              </div>}
            </>}
          </div>
        </div>
      );
    }
    return (
      <div className="rv-q">
        {DRY && <div className="rv-dry">מצב ניסיון: התשובות לא יישמרו ולא יירשמו.</div>}
        <div className="rv-card">
          <h1 className="rv-h1" style={{ marginTop: 0 }}>{recTitle}</h1>
          {tabs}
          <p className="rv-lead" style={{ margin: 0 }} data-testid="rv-count">{n ? `${n} מקומות לבדיקה${range ? ` בדקות ${range[0]}–${range[1]}` : ""}, מהחשוד ביותר. בכל אחד שומעים ובוחרים מה נאמר.`
            : range ? `אין מקומות לבדיקה בדקות ${range[0]}–${range[1]}.` : "אין כרגע מקומות לבדיקה בהקלטה הזאת."}</p>
          {/* התור ריק, אבל זה לא אומר שהכול הוכרע: מילים של מקומות שיצאו מהתור מחכות בתמלול המלא */}
          {looseTimes.length > 0 && <button className="rv-btn primary" type="button" style={{ marginTop: 10, width: "100%" }} data-testid="rv-open-words-todo" onClick={goOpenWords}>
            <FileText className="i" />נשארו {looseTimes.length} מילים שעוד לא הוכרעו · הצג אותן</button>}
          <div className="rv-counts" style={{ marginTop: 12 }}>
            <span>חשד חזק (שירותים חיצוניים מסכימים נגד הטקסט הנכון) <b>{c.a}</b></span>
            <span>עוד לא הוכרע בשמיעה <b>{c.b}</b></span><span>חשד חלש <b>{c.c}</b></span>
          </div>
          <h3 className="rv-small rv-muted" style={{ margin: "16px 0 8px" }}>אילו מקומות</h3>
          <div className="rv-chips">{chip("", "הכול")}{chip("a", "חשד חזק")}{chip("b", "לא הוכרע")}{chip("c", "חשד חלש")}</div>
          {/* 09.12.2026 — קבוצות מיוחדות: מקומות שבהם הטקסט שלנו לבד מול המקורות החזקים (ראשונים בתור), ומדגם אקראי קבוע */}
          {(aloneCount > 0 || sampleCount > 0 || prefs.pick) && <div className="rv-chips" style={{ marginTop: 8 }}>
            {([["alone", `אנחנו לבד (${aloneCount})`], ["sample", `מדגם אקראי (${sampleCount})`]] as [Group, string][]).map(([v, t]) => (
              <button key={v} type="button" role="switch" aria-checked={prefs.pick === v} aria-pressed={prefs.pick === v} data-testid={`rv-pick-${v}`}
                onClick={() => { const p: Group = prefs.pick === v ? "" : v; setPrefs({ pick: p }); setQ(mergeItems(emptyQueue(), selectItems(shown, recording, prefs.tier, range, prefs.onlySig, p), pendingIds)); }}>{t}</button>))}
          </div>}
          {/* 09.12.2026 — רק משמעותיים: בלי הבדלים של אות אחת, מילה קטנה, תחילית או כתיב */}
          <div className="rv-chips" style={{ marginTop: 8 }}>
            <button type="button" role="switch" aria-checked={prefs.onlySig} aria-pressed={prefs.onlySig} data-testid="rv-onlysig"
              onClick={() => { const on = !prefs.onlySig; setPrefs({ onlySig: on }); setQ(mergeItems(emptyQueue(), selectItems(shown, recording, prefs.tier, range, on, prefs.pick), pendingIds)); }}>
              רק משמעותיים{lightCount ? ` (בלי ${lightCount} קלים)` : ""}</button>
          </div>
          {/* 09.12.2026 — כללי החלפה לכל השיעור ("גדרה היא תמיד קדירה") */}
          <div className="rv-chips" style={{ marginTop: 8 }}>
            <button type="button" data-testid="rv-rules-open" onClick={() => setRulesOpen(true)}><Repeat className="i" style={{ width: 16, height: 16, verticalAlign: -3 }} /> כללי החלפה לכל השיעור ({recRules.length})</button>
          </div>
          {/* עבודה בשלבים (09.12.2026): רק קטע אחד של ההקלטה בכל פעם. נשמר לכל הקלטה, גם אחרי סגירת האפליקציה */}
          <h3 className="rv-small rv-muted" style={{ margin: "16px 0 8px" }}>אילו דקות{lastMinute ? ` (ההקלטה: עד דקה ${lastMinute})` : ""}</h3>
          {checked && <p className="rv-checked" data-testid="rv-checked"><Check className="i" />{checked}</p>}
          <div className={`rv-range ${range ? "on" : ""}`}>
            <label>מדקה<input type="number" inputMode="numeric" min={0} step={1} aria-label="מדקה" data-testid="rv-range-a" value={rangeDraft.a}
              onFocus={e => e.currentTarget.select()} onChange={e => typeRange({ a: e.target.value })}
              onBlur={() => readRange(rangeDraft)} onKeyDown={e => { if (e.key === "Enter") { readRange(rangeDraft, true); e.currentTarget.blur(); } }} /></label>
            <label>עד דקה<input type="number" inputMode="numeric" min={0} step={1} aria-label="עד דקה" data-testid="rv-range-b" value={rangeDraft.b}
              onFocus={e => e.currentTarget.select()} onChange={e => typeRange({ b: e.target.value })}
              onBlur={() => readRange(rangeDraft)} onKeyDown={e => { if (e.key === "Enter") { readRange(rangeDraft, true); e.currentTarget.blur(); } }} /></label>
            <button type="button" aria-pressed={!range} data-testid="rv-range-all" onClick={() => applyRange(null)}>כל ההקלטה</button>
          </div>
          <button className="rv-btn primary rv-big" type="button" disabled={!n} onClick={begin}><Play className="i" />התחל</button>
          {/* 09.12.2026 — המשתמש: "מסמן ולא נותן התחלה, למה, אם נשארו 12 קלים". כשהסינון מסתיר את כל מה שנשאר: כפתור אחד שמציג הכול */}
          {!n && whole.filter(i => !answeredHere.has(i.id)).length > 0 && <button className="rv-btn rv-big" type="button" data-testid="rv-show-all"
            onClick={() => {
              const ranges = { ...(prefs.ranges || {}) }; if (recording) delete ranges[recording];
              setPrefs({ tier: "", onlySig: false, pick: "", ranges });
              setRangeDraft({ a: "", b: "" });
              setQ(mergeItems(emptyQueue(), selectItems(shown, recording, "", null, false, ""), pendingIds));
            }}>הצג את כל {whole.filter(i => !answeredHere.has(i.id)).length} המקומות שנשארו</button>}
        </div>
      </div>
    );
  };

  const done = () => editMode ? (
    <div className="rv-q rv-card rv-done" data-testid="rv-editdone">
      <CheckCircle2 className="i" />
      <h1 className="rv-h1">עברת על התשובות של {editMode.title}</h1>
      <p className="rv-lead">מה ששינית נשמר{pending ? ` · ${pending} עוד ממתינות לשליחה` : ""}.</p>
      <button className="rv-btn primary rv-big" type="button" onClick={leaveEdit}><List className="i" />חזרה לרשימת הנבדקו</button>
    </div>
  ) : (
    <div className="rv-q rv-card rv-done">
      <CheckCircle2 className="i" />
      <h1 className="rv-h1">{range ? `סיימת את דקות ${range[0]}–${range[1]}` : "סיימת את התור"}</h1>
      <p className="rv-lead">ענית על {q.done} מקומות{pending ? ` · ${pending} עוד ממתינות לשליחה` : ""}.</p>
      {range && <button className="rv-btn primary rv-big" type="button" data-testid="rv-next-range" onClick={nextRange}><SkipForward className="i" />לקטע הבא: דקות {range[1]}–{range[1] + (range[1] - range[0])}</button>}
      <div className="rv-row">
        <button className="rv-btn" type="button" onClick={() => { void load(); const s = next(mergeItems({ ...q, skipped: [] }, selected, pendingIds)); goNext(s); if (s.current) setScreen("question"); }}>
          <RotateCcw className="i" />לבדוק שוב את התור</button>
        <button className="rv-btn" type="button" onClick={() => { setScreen("home"); setRecording(null); }}><List className="i" />הקלטה אחרת</button>
      </div>
      {q.history.length > 0 && <button className="rv-btn ghost" type="button" style={{ marginTop: 10, width: "100%" }} onClick={() => void undo()}>
        <Undo2 className="i" />בטל את התשובה האחרונה</button>}
    </div>
  );

  /*
    מסך השאלה מתוכנן קודם כול לטלפון (08.12.2026): מלמעלה למטה — ההתקדמות (בפס העליון), כרטיס ההשמעה,
    המשפט, ובתחתית, ליד האגודל — הנוסחים לבחירה ופס הפעולות (הקלד / לא ברור / דלג / בטל).
    בטלפון שוכב: ההשמעה והמשפט מימין, הנוסחים משמאל.
  */
  const question = () => {
    if (!cur) return null;
    // 09.12.2026: כל מילת הקשר מצוירת לבדה, כדי שאפשר יהיה לגעת בה ולתקן אותה (או להחליף אותה בכל השיעור)
    const cut = Math.max(0, cur.context_before.length - prefs.textB);
    const bWords = cur.context_before.slice(cut), aWords = cur.context_after.slice(0, prefs.textA);
    const bOrig = (cur.orig?.before ?? cur.context_before).slice(cut), aOrig = (cur.orig?.after ?? cur.context_after).slice(0, prefs.textA);
    const { shown, hidden } = visibleReadings(cur.readings, expanded);
    // 09.12.2026: כשהמתג "תיקון מילה במילה" פועל, גם במקום המודגש שלמעלה כל מילה נוגעים בה לבדה ומתקנים רק אותה
    const pWords = placeWords(), pFixes = placeFixes(), hasFixes = Object.keys(pFixes).length > 0;
    // מצב עריכה ("נבדקו"): המקום המודגש מציג את התשובה שכבר ניתנה, בירוק עם מסגרת צהובה. "הבא" משאיר אותה; נוסח אחר מחליף
    // 10.12.2026 (המשתמש: "אני בוחר משהו, הוא עושה משהו אחר"): גם תשובה שנשמרה עכשיו ומחכה במקום מוצגת על המקום המודגש.
    // קודם, מיד אחרי הבחירה, המקום חזר להציג את הטקסט הגולמי של המנוע — ונראה כאילו נשמר משהו אחר.
    const prior = curPrior();
    // כל מילה במקום המודגש עומדת לבדה (10.12.2026): לחיצה ארוכה מתקנת רק אותה — גם בתשובה קיימת ("למה הוא לא נותן?", 18:16) —
    // ונגיעה קצרה פותחת את החלונית של כל המקום ("אם לוחץ לחיצה ארוכה נפתח האפשרות עריכה, ואם קצרה... החלונות של כל מקום").
    // כשהמתג "תיקון מילה במילה" פועל, או כשכבר נקבעו מילים בשאלה פתוחה — גם נגיעה קצרה מתקנת את המילה.
    const placeEdit = pWords.length > 0 && (!prior || answeredText() !== null);
    const tapEdits = editWords;
    const pFixedText = hasFixes ? piecesText(mergeFixes(pWords, pFixes, pWords)) : "";
    const room = marginsInClip({ t0: cur.t0, t1: cur.t1, clip_t0: cur.clip_t0, clip_t1: cur.clip_t1, hasClip: !cur.audio_url });
    return (
      <div className="rv-q rv-qs" key={cur.id}>
        <div className="rv-qa">
          {editMode && <div className="rv-editbar" data-testid="rv-editbar">
            <span><Pencil className="i" /> עריכת תשובות · {editMode.title}</span>
            <button type="button" onClick={leaveEdit}>חזרה לרשימה</button>
          </div>}
          {audioCard(room)}
          <div className="rv-why">
            {range && <span className="rv-tier" data-testid="rv-range-chip">דקות {range[0]}–{range[1]}</span>}
            {flagsOf(cur).alone && <span className="rv-tier rv-alone" title="אף מקור חזק לא כתב כמו הטקסט שלנו" data-testid="rv-alone">אנחנו לבד</span>}
            {(() => { const sev = severityOf(cur); return sev ? <span className={`rv-tier rv-sev r${sev.rank}`} title={sev.why} data-testid="rv-sev">{sev.label}</span> : null; })()}
            <span className={`rv-tier ${cur.tier}`}>{TIER_LETTER[cur.tier]} · {TIER_NAME[cur.tier]}</span>
            {(() => { const m = /(\d+) מתוך (\d+)/.exec(cur.why || ""); return (m || cur.why) ? <button type="button" className="rv-whyb" data-testid="rv-ratio"
              aria-label={cur.why || ""} onClick={() => say(cur.why || "", false, 5000)}>{m ? `${m[1]}/${m[2]}` : "?"}</button> : null; })()}
            {/* 13.12.2026 (המשתמש: "רוצה שהחלק הזה יעבור לשורה שסימנתי, זה פשוט תופס שורה... אפילו תקטין"): הזמן וגודל הטקסט
                עברו לשורת הסימונים, קטנים, ולא תופסים שורה משלהם */}
            <span className="rv-when" data-testid="rv-when">
              <span className="rv-time"><Clock className="i" style={{ width: 12, height: 12, verticalAlign: -2 }} /> {mmss(cur.t0)}{cur.t1 != null ? "–" + mmss(cur.t1) : ""}</span>
              <span className="rv-zoom">
                <button type="button" aria-label="הקטן את הטקסט" data-testid="rv-zoom-out" disabled={prefs.size <= 14} onClick={() => setPrefs({ size: clamp(prefs.size - 2, 14, 34) })}>א−</button>
                <button type="button" aria-label="הגדל את הטקסט" data-testid="rv-zoom-in" disabled={prefs.size >= 34} onClick={() => setPrefs({ size: clamp(prefs.size + 2, 14, 34) })}>א+</button>
              </span>
            </span>
          </div>
          <div className="rv-card rv-sent">
            {/* 09.12.2026: נגיעה במילה המודגשת פותחת את האפשרויות (כן, ודאי, לא, נוסחים, כתיבה) — כמו לחיצה על מילה במחשב.
                נגיעה בכל מילה אחרת פותחת חלונית תיקון: לתקן את המילה, לסמן שלא נאמרה, או להחליף אותה בכל השיעור. */}
            {bWords.map((w, k) => { const d = bWords.length - k; const fx = fixOf("before", d); return (
              <span key={`b${k}`} className={`ctx w ${fx ? "fixed" : ""}`} role="button" tabIndex={0} data-testid="rv-ctx" data-d={d}
                onClick={() => openCtx("before", d, bOrig[k] ?? w, w, k ? bOrig[k - 1] : undefined, bOrig[k + 1] ?? (cur.orig?.place ?? cur.place).split(/\s+/).filter(Boolean)[0])}>{fx ? (fx.text || "∅") : w}{" "}</span>); })}
            <mark className={`${cur.place || prior ? "" : "empty"} tap ${prior ? "answered" : ""}`} role="button" tabIndex={0} data-testid="rv-place" data-answered={prior ? "1" : undefined}
              aria-label={`המקום המודגש: ${cur.place || "כלום"}. נגיעה פותחת אפשרויות`} title="נגיעה פותחת אפשרויות: כן, ודאי, לא, או תיקון"
              onClick={openWordPop} onKeyDown={e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); openWordPop(); } }}>{placeEdit
                ? pWords.map((w, wi) => { const f = pFixes[wi]; const fx = f !== undefined; return (
                  <span key={wi} className={`${tapEdits ? "pw" : "lw"} ${fx ? "fixed" : ""}`} data-testid={tapEdits ? "rv-pw" : "rv-lw"}
                    title={fx ? "המילה הזאת נקבעה" : tapEdits ? "נגיעה קובעת את המילה הזאת" : "לחיצה ארוכה מתקנת את המילה הזאת"}
                    {...(tapEdits ? {} : wordHold(() => openOpt(wi, w)))}
                    onClick={e => { if (tapEdits) { e.stopPropagation(); openOpt(wi, w); } else if (lp.current.eat) { lp.current.eat = false; e.stopPropagation(); } }}>{fx ? (f || "∅") : w}{wi < pWords.length - 1 ? " " : ""}</span>); })
                : prior ? prior.shown : (cur.place || " ")}</mark>
            {aWords.map((w, k) => { const d = k + 1; const fx = fixOf("after", d); return (
              <span key={`a${k}`} className={`ctx w ${fx ? "fixed" : ""}`} role="button" tabIndex={0} data-testid="rv-ctx-after" data-d={d}
                onClick={() => openCtx("after", d, aOrig[k] ?? w, w, k ? aOrig[k - 1] : (cur.orig?.place ?? cur.place).split(/\s+/).filter(Boolean).pop(), aOrig[k + 1])}>{" "}{fx ? (fx.text || "∅") : w}</span>); })}
            {hasFixes && (!prior || prior.shown !== pFixedText) && <div className="rv-pfix" data-testid="rv-pfix">
              <span className="txt">עם מה שקבעת: <b>{pFixedText || "(כלום — המילים לא נאמרו)"}</b></span>
              <button type="button" className="ok" data-testid="rv-pfix-ok" aria-label="אשר את המקום עם מה שקבעת" title="אשר" onClick={() => popYes(false)}><Check className="i" /></button>
            </div>}
          </div>
          {clipState === "missing" && <div className="rv-note">{cur.t0 == null ? "אין זמן למקום הזה, ולכן אין קטע שמע." : "קטע השמע לא הורד עדיין (צריך חיבור פעם אחת)."}</div>}
        </div>
        <div className="rv-pick">
          {held && <div className="rv-held" data-testid="rv-held">
            <span><CheckCircle2 className="i" /> נשמר: <b>{held.shown}</b></span>
            <button className="rv-btn primary" type="button" data-testid="rv-next" onClick={goHeld}><SkipForward className="i" />לשאלה הבאה</button>
          </div>}
          {/* כלל של "אחוזים גבוהים" מציע כאן מילה: נגיעה אחת מאשרת את ההצעה */}
          {(() => { const t = ruleHint(cur); if (!t) return null;
            return <button type="button" className="rv-hintrule" data-testid="rv-hint" onClick={() => {
              const r = cur.readings.find(x => x.text === t);
              if (r) chooseReading(r, cur.readings.indexOf(r)); else void answer("typed", t);
            }}><Repeat className="i" /><span>לפי כלל:</span><b>{t}</b><Check className="i" /></button>; })()}
          <div className="rv-answers" role="group" aria-label="מה נאמר?">
            {shown.map((r, i) => (
              <button key={i} type="button" className={`rv-ans ${r.text ? "" : "empty"} ${hit === i ? "hit" : ""}`} onClick={() => chooseReading(r, i)}>
                <span className="n" aria-hidden="true">{i + 1}</span>
                {/* הנוסח מוצג כפי שיישמר: המילים שנקבעו למעלה (בירוק) ושאר המילים של הנוסח הזה */}
                <span className="t"><b>{(() => { const f = hasFixes ? fixedReading(r) : null;
                  if (f) return f.pieces.length ? f.pieces.map((p, wi) => <span key={wi} className={`ow ${p.fixed ? "fixed" : ""}`} data-testid="rv-ow">{p.text}{" "}</span>) : "(כלום — המילים לא נאמרו)";
                  return r.text ? readingWords(r).map((w, wi) => <span key={wi} className="ow" data-testid="rv-ow">{w}{" "}</span>) : "(כלום — המילים לא נאמרו)"; })()}</b>
                  <small>{readingLine(r)}{hasFixes ? " · עם המילים שקבעת למעלה" : ""}</small></span>
                {r.is_ref ? <span className="tag">בטקסט הנכון</span> : r.is_main ? <span className="tag">בנוסח הראשי</span> : null}
              </button>
            ))}
            {hidden > 0 && <button className="rv-btn ghost" type="button" onClick={() => setExpanded(true)}><Plus className="i" />עוד {hidden} נוסחים</button>}
          </div>
          {typing && <div className="rv-type">
            <label htmlFor="rv-typein" className="rv-small rv-muted">מה נאמר במקום המודגש? (רק המקום עצמו)</label>
            <input id="rv-typein" type="text" dir="rtl" autoComplete="off" autoFocus value={typed} onChange={e => setTyped(e.target.value)}
              onKeyDown={e => { if (e.key === "Enter" && typed.trim()) void answer("typed", typed.trim()); if (e.key === "Escape") setTyping(false); }} />
            <div className="rv-row" style={{ marginTop: 0 }}>
              <button className="rv-btn primary" type="button" disabled={!typed.trim()} onClick={() => void answer("typed", typed.trim())}><Check className="i" />שמור</button>
              <button className="rv-btn" type="button" onClick={() => setTyping(false)}>ביטול</button>
            </div>
          </div>}
        </div>
      </div>
    );
  };

  // ------------------------------------------------------------ כרטיס ההשמעה (למעלה, מעל המשפט)
  const p = playerRef.current;
  /**
   * "עוד לפני" / "עוד אחרי" (09.12.2026, בקשת המשתמש): נגיעה מוסיפה שנייה; לחיצה ארוכה ממשיכה להוסיף כל עוד מחזיקים,
   * וההשמעה מתחילה פעם אחת כשמרפים, עם כל מה שנוסף.
   */
  const holdMore = (side: "b" | "a", limit: number) => {
    const base = side === "b" ? prefs.audioB : prefs.audioA;
    const room = () => base + extraRef.current[side] < limit;
    const step = () => setExtra(x => { const n = base + x[side] >= limit ? x : { ...x, [side]: x[side] + 1 }; extraRef.current = n; return n; });
    const stop = () => {
      const h = holdState.current;
      if (h.wait) { window.clearTimeout(h.wait); h.wait = null; }
      if (h.rep) { window.clearInterval(h.rep); h.rep = null; }
      if (holding.current) { holding.current = false; setExtra(x => ({ ...x })); }       // משמיעים פעם אחת, עם החלון הסופי
    };
    return {
      onPointerDown: () => {
        stop();
        holdState.current.did = false;
        holdState.current.wait = window.setTimeout(() => {
          const h = holdState.current;
          h.wait = null; h.did = true; holding.current = true;
          try { if (navigator.vibrate) navigator.vibrate(12); } catch { /* */ }
          step();
          h.rep = window.setInterval(() => { if (room()) step(); else stop(); }, 140);
        }, 380);
      },
      onPointerUp: stop, onPointerLeave: stop, onPointerCancel: stop,
      onClick: () => { if (holdState.current.did) { holdState.current.did = false; return; } step(); },
      onContextMenu: (e: { preventDefault: () => void }) => e.preventDefault(),
    };
  };
  const audioCard = (room: { before: number; after: number }, target: ReviewItem | null = cur) => {
    if (!target || !p) return null;
    // הנגן של התמלול המלא משמיע מקום שאינו השאלה המוצגת: "השמע" מנגן אותו, ולא את השאלה
    const play = () => (target === cur ? playCur() : playItem(target));
    const w = p.window ?? (windowFor(target) as [number, number] | null);
    const now = p.audio.currentTime;
    const f = w ? clamp((now - w[0]) / Math.max(0.01, w[1] - w[0]), 0, 1) : 0;
    const base = target.audio_url ? 0 : (target.clip_t0 ?? 0);
    const seekAt = (e: React.PointerEvent<HTMLDivElement>) => {
      const r = e.currentTarget.getBoundingClientRect();
      const fr = clamp((r.right - e.clientX) / r.width, 0, 1);            // מימין לשמאל
      if (w) p.seekInWindow(w[0] + fr * (w[1] - w[0]));
    };
    const st = p.settings;
    const setRate = (v: number) => { p.setRate(v); setPrefs({ rate: p.settings.rate }); };
    const setBoost = (v: number) => { p.setBoost(v); setPrefs({ boost: p.settings.boost }); };
    const boostStep = (up: boolean) => setBoost(st.boost + (up ? (st.boost < 1 ? 0.25 : 0.5) : -(st.boost <= 1 ? 0.25 : 0.5)));
    return (
      <section className="rv-card rv-audio" aria-label="השמעה" data-extra={`${extra.b},${extra.a}`}>
        <div className="rv-ctrl">
          <button className={`rv-chip ${st.rate !== 1 ? "on" : ""} ${drop === "spd" ? "open" : ""}`} type="button" data-testid="rv-spd"
            aria-label="מהירות ההשמעה: להאט או להאיץ" aria-expanded={drop === "spd"}
            onClick={() => setDrop(d => (d === "spd" ? null : "spd"))}><Gauge className="i" />×{Math.round(st.rate * 100) / 100}</button>
          <button className="rv-ib" type="button" aria-label="השמע שוב מההתחלה" onClick={() => void play()}><RotateCcw className="i" /></button>
          <button className="rv-ib big" type="button" aria-label="השמע או עצור" onClick={() => { unlocked.current = true; if (!p.window) void play(); else p.toggle(); }}>
            {clipState === "loading" ? <Loader2 className="i" /> : p.playing ? <Pause className="i" /> : <Play className="i" />}</button>
          <button className="rv-ib" type="button" aria-label="חזרה בלי סוף על המקום" aria-pressed={p.isLooping}
            onClick={() => { const on = !p.isLooping; p.setLoop(on); if (on && !p.playing) void play(); }}><Repeat className="i" /></button>
          <button className={`rv-ib ${st.boost !== 1 || st.clarity ? "on" : ""} ${drop === "vol" ? "open" : ""}`} type="button" data-testid="rv-vol"
            aria-label="עוצמת הקול: להגביר או להנמיך" aria-expanded={drop === "vol"}
            onClick={() => setDrop(d => (d === "vol" ? null : "vol"))}><Volume2 className="i" /></button>
        </div>
        {/* 09.12.2026: כל סמל פותח חלונית מתחתיו — מחוון, פחות ויותר, וערכים מוכנים. קודם כפתור המהירות רק החליף
            בין 0.8 לרגיל, והעוצמה הייתה רק בתוך חלון ההגדרות הגדול. */}
        {drop && <div className="rv-drop" role="group" aria-label={drop === "spd" ? "מהירות ההשמעה" : "עוצמת הקול"} data-testid="rv-drop">
          <div className="rv-slide">
            <button type="button" aria-label={drop === "spd" ? "לאט יותר" : "להנמיך"} onClick={() => (drop === "spd" ? setRate(st.rate - 0.05) : boostStep(false))}>−</button>
            {drop === "spd"
              ? <input type="range" aria-label="מהירות" min={0.4} max={1.6} step={0.05} value={st.rate} onChange={e => setRate(Number(e.target.value))} />
              : <input type="range" aria-label="עוצמה" min={0.25} max={8} step={0.25} value={st.boost} onChange={e => setBoost(Number(e.target.value))} />}
            <button type="button" aria-label={drop === "spd" ? "מהר יותר" : "להגביר"} onClick={() => (drop === "spd" ? setRate(st.rate + 0.05) : boostStep(true))}>+</button>
            <b data-testid="rv-drop-value">{drop === "spd" ? `×${st.rate.toFixed(2)}` : st.boost === 1 ? "רגיל" : `×${st.boost}`}</b>
          </div>
          <div className="rv-chips">
            {(drop === "spd" ? SPEEDS : BOOSTS).map(v => (
              <button key={v} type="button" aria-pressed={v === (drop === "spd" ? st.rate : st.boost)} onClick={() => (drop === "spd" ? setRate(v) : setBoost(v))}>{v === 1 ? "רגיל" : "×" + v}</button>
            ))}
            {drop === "vol" && <button type="button" aria-pressed={st.clarity} onClick={() => { p.setClarity(!st.clarity); setPrefs({ clarity: !st.clarity }); }}>הבהרת דיבור</button>}
          </div>
        </div>}
        <div className="rv-seekrow">
          <button type="button" className="rv-more" disabled={prefs.audioB + extra.b >= room.before} data-testid="rv-more-before"
            title="נגיעה מוסיפה שנייה; לחיצה ארוכה ממשיכה להוסיף" {...holdMore("b", room.before)}><Plus className="i" />עוד לפני</button>
          <div className="rv-seek" role="slider" aria-label="המקום בהשמעה" aria-valuenow={Math.round(f * 100)}
            aria-valuetext={`${mmss(base + now)} מתוך ${w ? mmss(base + w[1]) : "0:00"}`} tabIndex={0}
            onPointerDown={e => { if (!p.window) return; e.currentTarget.setPointerCapture(e.pointerId); seekAt(e); }}
            onPointerMove={e => { if (p.window && e.currentTarget.hasPointerCapture(e.pointerId)) seekAt(e); }}>
            <div className="bar"><i style={{ width: `${f * 100}%` }} /></div>
            <span className="knob" style={{ insetInlineStart: `${f * 100}%` }} />
          </div>
          <button type="button" className="rv-more" disabled={prefs.audioA + extra.a >= room.after} data-testid="rv-more-after"
            title="נגיעה מוסיפה שנייה; לחיצה ארוכה ממשיכה להוסיף" {...holdMore("a", room.after)}><Plus className="i" />עוד אחרי</button>
        </div>
        {/* מצב הנגן: איפה ההשמעה עכשיו, ועד איפה הקטע */}
        <div className="rv-times" data-testid="rv-times"><span>{mmss(base + now)}</span><span>{w ? mmss(base + w[1]) : "—"}</span></div>
      </section>
    );
  };

  // ------------------------------------------------------------ פס הפעולות למטה, ליד האגודל
  const dock = () => {
    if (screen !== "question" || !cur || auth !== "in") return null;
    return (
      <footer className="rv-dock">
        {/* 10.12.2026 (המשתמש): סמלים קטנים, הכול בשורה אחת; "אישור" שומר את מה שמוצג במקום המודגש; חצים לקודם ולבא; בלי "דלג" */}
        <div className="rv-dock-in rv-bar" data-testid="rv-bar">
          <button type="button" data-testid="rv-undo" disabled={!q.history.length && !held} onClick={() => void undo()}><Undo2 className="i" /><span>בטל</span></button>
          <button type="button" className="cert" aria-pressed={prefs.certain} aria-label="ודאי — שמעתי ואין ספק"
            onClick={() => { setPrefs({ certain: !prefs.certain }); say(prefs.certain ? "ודאי כבוי" : "ודאי: התשובות יסומנו \"שמעתי ואין ספק\"", false, 1800); }}>
            <CheckCircle2 className="i" /><span>ודאי</span></button>
          <button type="button" onClick={() => { setTyping(true); setTyped(answeredText() ?? cur.place ?? ""); }}><Pencil className="i" /><span>הקלד</span></button>
          <button type="button" data-testid="rv-approve" aria-label="אישור" title="אישור: מה שמוצג במקום המודגש נכון" onClick={() => popYes(false)}>
            <Check className="i" /><span>אישור</span></button>
          <button type="button" onClick={() => void answer("unclear", null)}><Ban className="i" /><span>לא ברור</span></button>
          <button type="button" data-testid="rv-prev" aria-label="הקודם" disabled={!backIds().ids.length && !lastAnswered()}
            onClick={goBack}><ArrowRight className="i" /><span>הקודם</span></button>
          <button type="button" data-testid="rv-bar-next" aria-label="הבא" onClick={skip}><ArrowLeft className="i" /><span>הבא</span></button>
        </div>
      </footer>
    );
  };

  // ------------------------------------------------------------ חלונית תחתונה
  const sheetView = () => {
    if (!sheet) return null;
    const chips = <T extends number | string>(list: [T, string][], cur: T, set: (v: T) => void) => (
      <div className="rv-chips">{list.map(([v, t]) => <button key={String(v)} type="button" aria-pressed={v === cur} onClick={() => set(v)}>{t}</button>)}</div>
    );
    const step = (label: string, val: string, dec: () => void, inc: () => void) => (
      <div className="rv-step"><span>{label}</span><button type="button" aria-label="פחות" onClick={dec}>−</button><b>{val}</b><button type="button" aria-label="יותר" onClick={inc}>+</button></div>
    );
    const pl = playerRef.current!;
    return <>
      <div className="rv-sheet-back" onClick={() => setSheet(null)} />
      <section className="rv-sheet" role="dialog" aria-modal="true" aria-label="הגדרות" onKeyDown={e => { if (e.key === "Escape") setSheet(null); }}>
        <div className="rv-sheet-in">
          <div className="grab" aria-hidden="true" />
          {/* 09.12.2026 — בקשת המשתמש: שני המתגים יושבים כאן, מאחורי סמל בפס העליון, ולא תופסים מקום במסך השאלה */}
          {sheet === "quick" && <>
            <h2><ListChecks className="i" />מצב העבודה</h2>
          {/* המתג: אחרי תשובה לעבור לבד לשאלה הבאה ולהשמיע אותה. נשמר בטלפון. */}
          <button type="button" className="rv-auto" role="switch" aria-checked={prefs.advance} data-testid="rv-advance"
            onClick={() => { const on = !prefs.advance; setPrefs(on ? { advance: true, auto: true } : { advance: false }); if (on && held) goHeld();
              say(on ? "אחרי תשובה: עוברים לבד לשאלה הבאה ומשמיעים אותה" : "אחרי תשובה: נשארים בשאלה, עד שלוחצים \"לשאלה הבאה\"", false, 2600); }}>
            <span className="knob" aria-hidden="true" /><SkipForward className="i" />
            <span>אחרי תשובה: לשאלה הבאה, עם השמעה</span><b>{prefs.advance ? "פועל" : "כבוי"}</b></button>
          {/* 09.12.2026 — תיקון מילה במילה: כשהמתג פועל, נגיעה במילה במקום המודגש שלמעלה קובעת אותה (תיקון, אישור או
              "לא נאמרה"). המילים שנקבעו גוברות על כל נוסח שנבחר; שאר המילים הן של הנוסח שנבחר. */}
          <button type="button" className="rv-auto" role="switch" aria-checked={editWords} data-testid="rv-editwords"
            onClick={() => { const on = !editWords; setPrefs({ editWords: on }); say(on ? "נגיעה במילה במקום המודגש שלמעלה קובעת אותה. המילים שקבעת יגברו על כל נוסח שתבחר" : "נגיעה במקום המודגש פותחת את האפשרויות", false, 3600); }}>
            <span className="knob" aria-hidden="true" /><Pencil className="i" /><span>תיקון מילה במילה במקום המודגש</span><b>{editWords ? "פועל" : "כבוי"}</b></button>
          </>}
          {sheet === "audio" && <>
            <h2><Volume2 className="i" />השמעה</h2>
            <h3>מהירות</h3>
            {chips(SPEEDS.map(r => [r, r === 1 ? "רגיל" : "×" + r] as [number, string]), pl.settings.rate, v => { pl.setRate(v); setPrefs({ rate: v }); })}
            <h3>עוצמה</h3>
            {chips(BOOSTS.map(b => [b, b === 1 ? "רגיל" : "×" + b] as [number, string]), pl.settings.boost, v => { pl.setBoost(v); setPrefs({ boost: v }); })}
            <div className="rv-chips" style={{ marginTop: 8 }}>
              <button type="button" aria-pressed={pl.settings.clarity} onClick={() => { pl.setClarity(!pl.settings.clarity); setPrefs({ clarity: !prefs.clarity }); }}>הבהרת דיבור</button>
            </div>
            <p className="rv-muted rv-small" style={{ margin: "6px 0 0" }}>מסנן רחש נמוך ומגביר את החלקים השקטים.</p>
            <h3>כמה להשמיע מסביב למקום</h3>
            {step("שניות לפני", prefs.audioB.toFixed(1), () => setPrefs({ audioB: clamp(prefs.audioB - 0.5, 0, 1.5) }), () => setPrefs({ audioB: clamp(prefs.audioB + 0.5, 0, 1.5) }))}
            {step("שניות אחרי", prefs.audioA.toFixed(1), () => setPrefs({ audioA: clamp(prefs.audioA - 0.5, 0, 1.5) }), () => setPrefs({ audioA: clamp(prefs.audioA + 0.5, 0, 1.5) }))}
            <h3>חזרה על כל מקום</h3>
            {chips(REPEATS, pl.settings.repeat, v => { pl.setRepeat(v); setPrefs({ repeat: v }); })}
            <h3>הקשר בטקסט</h3>
            {step("מילים לפני", String(prefs.textB), () => setPrefs({ textB: clamp(prefs.textB - 1, 0, 12) }), () => setPrefs({ textB: clamp(prefs.textB + 1, 0, 12) }))}
            {step("מילים אחרי", String(prefs.textA), () => setPrefs({ textA: clamp(prefs.textA - 1, 0, 12) }), () => setPrefs({ textA: clamp(prefs.textA + 1, 0, 12) }))}
            <h3>כל שאלה</h3>
            <div className="rv-chips"><button type="button" aria-pressed={prefs.auto} onClick={() => setPrefs({ auto: !prefs.auto })}>השמעה אוטומטית</button></div>
          </>}
          {sheet !== "quick" && <>
          <h2><Palette className="i" />מראה</h2>
          <div className="rv-chips">{THEMES.map(([k, n, c]) => (
            <button key={k} type="button" aria-pressed={prefs.theme === k} onClick={() => setPrefs({ theme: k })}><span className="rv-swatch" style={{ background: c }} />{n}</button>
          ))}</div>
          {step("גודל הטקסט", String(prefs.size), () => setPrefs({ size: clamp(prefs.size - 2, 14, 34) }), () => setPrefs({ size: clamp(prefs.size + 2, 14, 34) }))}
          </>}
          <button className="rv-btn primary" type="button" style={{ width: "100%", marginTop: 18 }} onClick={() => setSheet(null)}>סגור</button>
        </div>
      </section>
    </>;
  };

  // ------------------------------------------------------------ החלונית של המילה המודגשת
  const wordPopView = () => {
    if (!wordPop || !cur || screen !== "question") return null;
    const shownPrior = curPrior();
    const place = shownPrior ? shownPrior.shown : cur.place;          // מקום שכבר נענה: מה שמוצג (התשובה), ולא הטקסט של המנוע
    const pl = playerRef.current;
    return <>
      <div className="rv-sheet-back" onClick={() => setWordPop(null)} />
      <section className="rv-sheet rv-wpop" role="dialog" aria-modal="true" aria-label="המילה המודגשת" data-testid="rv-wpop">
        <div className="rv-sheet-in">
          <div className="grab" aria-hidden="true" />
          <h2 className="rv-wpop-word">"{place || "(כלום — המילים לא נאמרו)"}"</h2>
          <p className="rv-muted rv-small" style={{ margin: "0 0 10px" }}>{wordPop.no ? "לא זה. מה נאמר? בחר אפשרות או כתוב." : "זה מה שנאמר?"}</p>
          <div className="rv-yn">
            <button type="button" className="yes" data-testid="rv-yes" onClick={() => popYes(false)}><Check className="i" />כן</button>
            <button type="button" className="sure" data-testid="rv-sure" title="כן, ואני בטוח — אין צורך ללחוץ גם על כן" onClick={() => popYes(true)}><CheckCircle2 className="i" />ודאי</button>
            <button type="button" className={`no ${wordPop.no ? "on" : ""}`} data-testid="rv-no" onClick={popNo}><Ban className="i" />לא</button>
            <button type="button" className="play" aria-label="השמע" onClick={() => { unlocked.current = true; if (pl?.playing) pl.toggle(); else void play(); }}>{pl?.playing ? <Pause className="i" /> : <Play className="i" />}</button>
          </div>
          <h3>האפשרויות</h3>
          <div className="rv-chips rv-sugg">
            {cur.readings.map((r, i) => (
              <button key={i} type="button" data-testid="rv-sugg" className={wordPop.no && r.text === place ? "rej" : ""} aria-pressed={wordPop.text === r.text}
                onClick={() => setWordPop(w => (w ? { ...w, text: r.text } : w))}>{r.text || "(כלום)"}<small>{r.count}</small></button>
            ))}
          </div>
          <div className="rv-wtype">
            <input type="text" dir="rtl" autoComplete="off" aria-label="מה נאמר באמת" placeholder="מה נאמר באמת" data-testid="rv-winput" value={wordPop.text}
              onChange={e => setWordPop(w => (w ? { ...w, text: e.target.value } : w))}
              onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); popSave(); } }} />
            <button className="rv-btn primary" type="button" data-testid="rv-wsave" onClick={popSave}><Check className="i" />שמור</button>
          </div>
          {!/\s/.test((cur.orig?.place ?? cur.place).trim()) && !!cur.place && <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={!!wordPop.all} data-testid="rv-wall"
            onClick={() => setWordPop(w => (w ? { ...w, all: !w.all } : w))}>
            <span className="knob" aria-hidden="true" /><Repeat className="i" /><span>להחליף כך בכל השיעור</span><b>{wordPop.all ? "כן" : "לא"}</b></button>}
          {wordPop.all && (cur.orig?.before ?? cur.context_before).length > 0 && !/\s/.test((cur.orig?.place ?? cur.place).trim()) && <button type="button" className="rv-auto rv-allsw"
            role="switch" aria-checked={!!wordPop.perm} data-testid="rv-wperm" onClick={() => setWordPop(w => (w ? { ...w, perm: !w.perm } : w))}>
            <span className="knob" aria-hidden="true" /><span>קבוע: גם בשיעורים אחרים</span><b>{wordPop.perm ? "כן" : "לא"}</b></button>}
          {wordPop && wordPop.perm && topicsOf(recording).length > 0 && <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={!!wordPop.byTopic} data-testid="rv-wtopic"
            onClick={() => setWordPop(x => (x ? { ...x, byTopic: !x.byTopic } : x))}>
            <span className="knob" aria-hidden="true" /><span>רק בשיעורי {topicsOf(recording).join(", ")}</span><b>{wordPop.byTopic ? "כן" : "לא"}</b></button>}
          {wordPop.all && (cur.orig?.before ?? cur.context_before).length > 0 && !/\s/.test((cur.orig?.place ?? cur.place).trim()) && <button type="button" className="rv-auto rv-allsw"
            role="switch" aria-checked={!!wordPop.after} data-testid="rv-wafter" onClick={() => setWordPop(w => (w ? { ...w, after: !w.after } : w))}>
            <span className="knob" aria-hidden="true" /><span>רק אחרי "{core((cur.orig?.before ?? cur.context_before).slice(-1)[0])}"</span><b>{wordPop.after ? "כן" : "לא"}</b></button>}
          {wordPop.all && !!core((cur.orig?.after ?? cur.context_after)[0] || "") && !/\s/.test((cur.orig?.place ?? cur.place).trim()) && <button type="button" className="rv-auto rv-allsw"
            role="switch" aria-checked={!!wordPop.nextOn} data-testid="rv-wnext" onClick={() => setWordPop(w => (w ? { ...w, nextOn: !w.nextOn } : w))}>
            <span className="knob" aria-hidden="true" /><span>רק לפני "{core((cur.orig?.after ?? cur.context_after)[0])}"</span><b>{wordPop.nextOn ? "כן" : "לא"}</b></button>}
          {wordPop.all && !/\s/.test((cur.orig?.place ?? cur.place).trim()) && (() => {
            const on = wordPop.ask ?? askByDefault((cur.orig?.place ?? cur.place).trim(), !!wordPop.after || !!wordPop.nextOn, wordPop.text.trim());
            return <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={on} data-testid="rv-wask" onClick={() => setWordPop(w => (w ? { ...w, ask: !on } : w))}>
              <span className="knob" aria-hidden="true" /><span>אחוזים גבוהים: לשאול אותי בכל מקום</span><b>{on ? "כן" : "לא"}</b></button>; })()}
          {wordPop.all && existingNote((cur.orig?.place ?? cur.place).trim(), wordPop.text.trim())}
          <div className="rv-row" style={{ marginTop: 10 }}>
            <button className="rv-btn" type="button" onClick={() => void answer("unclear", null)}><Ban className="i" />לא ברור</button>
            {editMode && !held && editMode.answers[cur.id] && <button className="rv-btn" type="button" data-testid="rv-delete"
              onClick={() => { setWordPop(null); void deletePrior(); }}><Undo2 className="i" />מחק את התשובה</button>}
            <button className="rv-btn" type="button" onClick={() => setWordPop(null)}>סגור</button>
          </div>
        </div>
      </section>
    </>;
  };

  /** החלונית של מילה מההקשר: לתקן, לסמן שלא נאמרה, או להחליף בכל השיעור. */
  /** מה המנועים כתבו במקום המילה שבחלונית (13.12.2026): [טקסט, כמה מנועים], הנפוץ ראשון. "" = המנוע לא כתב שם כלום.
   *  מילה במקום המודגש — מתוך הנוסחים של השאלה; מילת הקשר — מה שהמחשב שלח (flags.ctx). */
  const wordAlts = (): [string, number][] => {
    if (!cur || !ctxPop) return [];
    if (ctxPop.opt) {
      if (placeBase().answered) return [];                            // תשובה קיימת: המילים שלה אינן המילים של הנוסחים
      const words = placeWords(), wi = ctxPop.opt.wi, mark = "\u0001";
      const by = new Map<string, number>();
      for (const r of cur.readings) {
        if (!r.text && !r.count) continue;
        const m = moveFixes(words, { [wi]: mark }, readingWords(r));
        const at = Object.keys(m.fixes).map(Number)[0];
        const got = at === undefined ? "" : m.base[at] ?? "";
        by.set(got, (by.get(got) ?? 0) + Math.max(1, r.count || 0));
      }
      const list = [...by.entries()].sort((x, y) => y[1] - x[1]);
      return list.length > 1 ? list : [];
    }
    const side = ctxPop.side === "before" ? "b" : "a";
    return (flagsOf(cur).ctx?.[side]?.[String(ctxPop.d)] ?? []) as [string, number][];
  };
  const ctxPopView = () => {
    if (!ctxPop || !cur || screen !== "question") return null;
    const optFixed = ctxPop.opt ? placeFixes()[ctxPop.opt.wi] : undefined;
    // מילה שתוקנה מתוך ההקשר של שאלה אחרת: מבטלים אותה שם, לא כאן (נמצא בביקורת: "בטל" כאן לא ביטל כלום)
    const fromOther = !!ctxPop.opt && optFixed !== undefined && !placeBase().answered && optFixes[optKey(ctxPop.opt.wi)] === undefined;
    const fixed = ctxPop.opt ? (optFixed !== undefined ? { text: optFixed, opId: "" } : undefined) : fixOf(ctxPop.side, ctxPop.d);
    const alone = ctxPop.opt ? true : canFixAlone(ctxPop.d);
    const text = ctxPop.text.trim();
    const cut = text && text !== ctxPop.word ? sharedPrefix(ctxPop.word, text) : "";
    // ה' הידיעה המשותפת יורדת לבד (המתג מופיע דלוק); אות אחרת יורדת רק כשמסמנים
    const stripOn = ctxPop.strip ?? (!!text && !!autoPrefix([ctxPop.word], text));
    const trial = text && text !== ctxPop.word ? normalizePair([ctxPop.word], text, ctxPop.strip) : null;
    // הספירה לפי הכלל כפי שיישמר: עם התנאים שלו, ורק כשהוא "ודאי" (כלל של "אחוזים גבוהים" לא מוריד מקומות)
    const cAfter = ctxPop.afterOn && ctxPop.prev ? [core(ctxPop.prev)] : [], cNext = (ctxRuleExtra().next ?? []).map(core).filter(Boolean);
    const solved = trial && trial.from.length && trial.to && !ctxRuleExtra().ask
      ? resolvedBy(applyToItems(recItems, () => recRules), { id: "trial", from: trial.from, to: trial.to, prefixes: true,
        ...(cAfter.length ? { after: cAfter } : {}), ...(cNext.length ? { next: cNext } : {}) }) : 0;
    return <>
      <div className="rv-sheet-back" onClick={() => setCtxPop(null)} />
      <section className="rv-sheet rv-wpop" role="dialog" aria-modal="true" aria-label={`תיקון המילה ${ctxPop.shown}`} data-testid="rv-cpop">
        <div className="rv-sheet-in">
          <h2 className="rv-wpop-word">"{ctxPop.shown}"</h2>
          <p className="rv-muted rv-small" style={{ margin: "0 0 10px" }}>{fromOther ? "המילה הזאת תוקנה מתוך שאלה אחרת. אפשר לשנות אותה כאן; כדי לבטל — בשאלה ההיא."
            : fixed ? "המילה הזאת כבר תוקנה כאן. אפשר לשנות או לבטל."
            : ctxPop.opt ? "תקן את המילה, או שמור אותה כמו שהיא כדי לקבוע אותה. המילים שקבעת גוברות על כל נוסח שתבחר; שאר המילים נלקחות מהנוסח שבחרת."
            : alone ? "כתוב מה נאמר. אפשר כמה מילים — למשל כדי להוסיף מילה שחסרה לפני המילה או אחריה." : "המילה הזאת רחוקה מהמקום המודגש, ולכן אפשר לתקן אותה רק ככלל לכל השיעור."}</p>
          {/* 13.12.2026 (המשתמש: "יפתח מיד דיאלוג עם מילים שכך תומללו במנועים, רק המילה הזאת"): נגיעה שומרת מיד */}
          {(() => { const alts = wordAlts(); return alts.length ? <div className="rv-alts" data-testid="rv-calts">
            <span className="rv-muted rv-small">המנועים כתבו:</span>
            {alts.map(([t, n]) => <button key={t || "∅"} type="button" className={`rv-alt ${t === ctxPop.shown || t === ctxPop.word ? "same" : ""}`} data-testid="rv-calt"
              onClick={() => void (t ? saveCtx(false, t) : saveCtx(true))}>{t || "(לא כתבו כלום)"}<small>{n}</small></button>)}
          </div> : null; })()}
          <div className="rv-wtype">
            {/* בלי סימון של כל המילה (13.12.2026, "שלא יתפוס את כל המילה"): הסמן עומד איפה שנוגעים; "נקה" לכתיבה מחדש */}
            <span className="rv-cfield">
              <input type="text" dir="rtl" autoComplete="off" aria-label="מה נאמר" placeholder="מה נאמר" data-testid="rv-cinput" value={ctxPop.text}
                onChange={e => setCtxPop(c => (c ? { ...c, text: e.target.value } : c))}
                onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); void saveCtx(); } }} />
              {ctxPop.text && <button type="button" className="rv-cclear" aria-label="נקה" data-testid="rv-cclear"
                onClick={e => { setCtxPop(c => (c ? { ...c, text: "" } : c)); (e.currentTarget.previousElementSibling as HTMLInputElement | null)?.focus(); }}><X className="i" /></button>}
            </span>
            <button className="rv-btn primary" type="button" data-testid="rv-csave" onClick={() => void saveCtx()}><Check className="i" />שמור</button>
          </div>
          <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={ctxPop.all} data-testid="rv-call"
            onClick={() => setCtxPop(c => (c ? { ...c, all: !c.all } : c))}>
            <span className="knob" aria-hidden="true" /><Repeat className="i" /><span>להחליף כך בכל השיעור</span><b>{ctxPop.all ? "כן" : "לא"}</b></button>
          {ctxPop.all && ctxPop.prev && <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={!!ctxPop.afterOn} data-testid="rv-cafter"
            onClick={() => setCtxPop(c => (c ? { ...c, afterOn: !c.afterOn } : c))}>
            <span className="knob" aria-hidden="true" /><span>רק אחרי "{core(ctxPop.prev)}"</span><b>{ctxPop.afterOn ? "כן" : "לא"}</b></button>}
          {ctxPop.all && ctxPop.next && <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={!!ctxPop.nextOn} data-testid="rv-cnext"
            onClick={() => setCtxPop(c => (c ? { ...c, nextOn: !c.nextOn } : c))}>
            <span className="knob" aria-hidden="true" /><span>רק לפני "{core(ctxPop.next)}"</span><b>{ctxPop.nextOn ? "כן" : "לא"}</b></button>}
          {ctxPop.all && (() => { const on = !!ctxRuleExtra().ask;
            return <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={on} data-testid="rv-cask" onClick={() => setCtxPop(c => (c ? { ...c, ask: !on } : c))}>
              <span className="knob" aria-hidden="true" /><span>אחוזים גבוהים: לשאול אותי בכל מקום</span><b>{on ? "כן" : "לא"}</b></button>; })()}
          {ctxPop.all && existingNote(ctxPop.word, ctxPop.text.trim(), ctxPop.strip)}
          {ctxPop.all && <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={!!ctxPop.perm} data-testid="rv-cperm"
            onClick={() => setCtxPop(c => (c ? { ...c, perm: !c.perm } : c))}>
            <span className="knob" aria-hidden="true" /><span>קבוע: גם בשיעורים אחרים</span><b>{ctxPop.perm ? "כן" : "לא"}</b></button>}
          {ctxPop && ctxPop.perm && topicsOf(recording).length > 0 && <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={!!ctxPop.byTopic} data-testid="rv-ctopic"
            onClick={() => setCtxPop(x => (x ? { ...x, byTopic: !x.byTopic } : x))}>
            <span className="knob" aria-hidden="true" /><span>רק בשיעורי {topicsOf(recording).join(", ")}</span><b>{ctxPop.byTopic ? "כן" : "לא"}</b></button>}
          {ctxPop.all && cut && <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={stripOn} data-testid="rv-cstrip"
            onClick={() => setCtxPop(c => (c ? { ...c, strip: !stripOn } : c))}>
            <span className="knob" aria-hidden="true" /><span>האות "{cut}" בתחילת המילה אינה חלק ממנה ({core(ctxPop.word).slice(1)} ← {core(text).slice(1)})</span><b>{stripOn ? "כן" : "לא"}</b></button>}
          {ctxPop.all && trial && !!trial.from.length && <p className="rv-small rv-rulehint" data-testid="rv-chint">
            {ctxPop.afterOn && ctxPop.prev ? `רק אחרי "${core(ctxPop.prev)}": ` : ""}{ctxPop.nextOn && ctxPop.next ? `רק לפני "${core(ctxPop.next)}": ` : ""}{!(ctxPop.afterOn && ctxPop.prev) && !(ctxPop.nextOn && ctxPop.next) ? "בכל השיעור: " : ""}<b>{trial.from.join(", ")}</b> ← <b>{trial.to}</b>{(ctxPop.afterOn && ctxPop.prev) || (ctxPop.nextOn && ctxPop.next) ? "." : <>, גם עם אות בתחילת המילה (למשל ה{trial.from[0]} ← ה{trial.to}).</>}
            {ctxRuleExtra().ask ? " לא יוחלף לבד: אשאל אותך בכל מקום." : ""}
            {solved ? ` ${solved} מקומות ירדו מהתור.` : ""}</p>}
          <div className="rv-row" style={{ marginTop: 10 }}>
            {alone && <button className="rv-btn" type="button" data-testid="rv-cdel" onClick={() => void saveCtx(true)}><Ban className="i" />המילה לא נאמרה</button>}
            {fixed && !fromOther && <button className="rv-btn" type="button" data-testid="rv-cundo" onClick={() => void undoCtx()}><Undo2 className="i" />בטל את התיקון</button>}
            {/* על תשובה קיימת נגיעה במקום המודגש פותחת את החלונית הזאת (ולא את החלונית של כל המקום), ולכן המחיקה של התשובה נמצאת גם כאן */}
            {ctxPop.opt && editMode && !held && editMode.answers[cur.id] && <button className="rv-btn" type="button" data-testid="rv-delete"
              onClick={() => { setCtxPop(null); void deletePrior(); }}><Undo2 className="i" />מחק את התשובה</button>}
            <button className="rv-btn" type="button" onClick={() => setCtxPop(null)}>סגור</button>
          </div>
        </div>
      </section>
    </>;
  };

  /** מסך הכללים של ההקלטה: רשימה, מחיקה, וכלל חדש עם כמה צורות שגויות. */
  const rulesView = () => {
    if (!rulesOpen || !recording) return null;
    const sources = ruleDraft.from.split(/[,،\n]+/).map(w => w.trim()).filter(Boolean);
    const dcut = sources.length === 1 && ruleDraft.to.trim() && ruleDraft.prefixes ? sharedPrefix(sources[0], ruleDraft.to.trim()) : "";
    const dOn = ruleDraft.strip ?? (!!dcut && !!autoPrefix(sources, ruleDraft.to.trim()));
    const draft = sources.length && ruleDraft.to.trim() ? normalizePair(sources, ruleDraft.to.trim(), ruleDraft.edit ? false : ruleDraft.prefixes ? ruleDraft.strip : false) : null;
    const condList = (t?: string) => (t || "").split(/[\s,،]+/).map(core).filter(Boolean);
    const dAfter = condList(ruleDraft.after), dNext = condList(ruleDraft.next);
    const dAsk = ruleDraft.ask ?? sources.some(w => askByDefault(w, dAfter.length + dNext.length > 0, ruleDraft.to.trim(), ruleDraft.edit || !ruleDraft.prefixes ? false : ruleDraft.strip));
    const others = recRules.filter(r => r.id !== ruleDraft.edit);                  // בעריכה: בלי הכלל כפי שהיה
    const solved = draft && draft.from.length && draft.to
      ? resolvedBy(applyToItems(recItems, () => others), { id: "trial", from: draft.from, to: draft.to, prefixes: ruleDraft.prefixes,
        ...(dAfter.length ? { after: dAfter } : {}), ...(dNext.length ? { next: dNext } : {}) }) : 0;
    return <>
      <div className="rv-sheet-back" onClick={() => setRulesOpen(false)} />
      <section className="rv-sheet rv-wpop" role="dialog" aria-modal="true" aria-label="כללי החלפה לכל השיעור" data-testid="rv-rules">
        <div className="rv-sheet-in">
          <h2 className="rv-wpop-word" style={{ fontSize: 20 }}>כללי החלפה לכל השיעור</h2>
          <p className="rv-muted rv-small" style={{ margin: "0 0 10px" }}>מילה שהמנוע טועה בה שוב ושוב: קובעים פעם אחת מה היא באמת, והיא מוחלפת בכל השיעור הזה. מקומות שהכלל פותר לא נשאלים יותר.</p>
          {/* הנושאים של השיעור: לפיהם חלים עליו כללים "לפי נושא" */}
          <div className="rv-row" style={{ margin: "0 0 10px", alignItems: "center" }} data-testid="rv-topics">
            {topicsEdit === null
              ? <><span className="rv-small" style={{ flex: 1 }}>נושאי השיעור: <b data-testid="rv-topics-list">{topicsOf(recording).join(", ") || "אין"}</b></span>
                <button className="rv-btn" type="button" aria-label="ערוך את נושאי השיעור" data-testid="rv-topics-edit" onClick={() => setTopicsEdit(topicsOf(recording).join(", "))}><Pencil className="i" /></button></>
              : <><input type="text" dir="rtl" autoComplete="off" placeholder="גמרא, הלכה" data-testid="rv-topics-input" value={topicsEdit} style={{ flex: 1 }}
                  onChange={e => setTopicsEdit(e.target.value)} onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); void saveTopics(); } }} />
                <button className="rv-btn primary" type="button" data-testid="rv-topics-save" onClick={() => void saveTopics()}><Check className="i" /></button></>}
          </div>
          {!recRules.length && <p className="rv-small rv-muted" data-testid="rv-norules">עדיין אין כללים בשיעור הזה.</p>}
          {recRules.map(r => <div key={r.id} className="rv-rule" data-testid="rv-rule">
            <span>{r.after?.length ? <small>אחרי {r.after.join(", ")}: </small> : null}{r.next?.length ? <small>לפני {r.next.join(", ")}: </small> : null}<b>{r.from.join(", ")}</b> ← <b>{r.to}</b>{r.sure === false ? <small data-testid="rv-rule-asks"> · שואל</small> : null}{r.scope === "global" ? <small data-testid="rv-rule-perm"> · {r.topics?.length ? `שיעורי ${r.topics.join(", ")}` : "קבוע"}</small> : null}{r.pending ? <small> · מחכה למחשב</small> : null}{!r.prefixes ? <small> · בלי אות בתחילת המילה</small> : null}</span>
            {/* כלל שעוד מחכה למחשב לא עורכים (המחשב עוד לא מכיר אותו); במצב ניסיון שום דבר לא נשלח, ולכן אפשר */}
            {(!r.pending || DRY) && <button className="rv-btn" type="button" aria-label={`ערוך את הכלל ${r.to}`} data-testid="rv-rule-edit" aria-pressed={ruleDraft.edit === r.id}
              onClick={() => setRuleDraft({ from: r.from.join(", "), to: r.to, prefixes: r.prefixes, after: (r.after ?? []).join(", "), next: (r.next ?? []).join(", "),
                ask: r.sure === false, perm: r.scope === "global", byTopic: !!r.topics?.length, edit: r.id })}><Pencil className="i" /></button>}
            <button className="rv-btn" type="button" aria-label={`בטל את הכלל ${r.to}`} data-testid="rv-rule-del" onClick={() => void removeRule(r)}><Ban className="i" />בטל</button>
          </div>)}
          <h3 data-testid="rv-rule-title">{ruleDraft.edit ? "עריכת כלל" : "כלל חדש"}</h3>
          <div className="rv-ruleform">
            <label>מה כתוב בטעות (אפשר כמה צורות, עם פסיק ביניהן)
              <input type="text" dir="rtl" autoComplete="off" placeholder="גדרה, גדירה" data-testid="rv-rule-from" value={ruleDraft.from}
                onChange={e => setRuleDraft(d => ({ ...d, from: e.target.value }))} /></label>
            <label>מה צריך להיות
              <input type="text" dir="rtl" autoComplete="off" placeholder="קדירה" data-testid="rv-rule-to" value={ruleDraft.to}
                onChange={e => setRuleDraft(d => ({ ...d, to: e.target.value }))}
                onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); void addDraftRule(); } }} /></label>
            <label>רק אחרי המילה (לא חובה)
              <input type="text" dir="rtl" autoComplete="off" placeholder="יד" data-testid="rv-rule-after" value={ruleDraft.after || ""}
                onChange={e => setRuleDraft(d => ({ ...d, after: e.target.value }))} /></label>
            <label>רק לפני המילה (לא חובה)
              <input type="text" dir="rtl" autoComplete="off" placeholder="טועה, גבר" data-testid="rv-rule-next" value={ruleDraft.next || ""}
                onChange={e => setRuleDraft(d => ({ ...d, next: e.target.value }))} /></label>
            <div className="rv-chips" role="group" aria-label="רמת הכלל" style={{ margin: "4px 0" }}>
              <button type="button" aria-pressed={!dAsk} data-testid="rv-rule-sure" onClick={() => setRuleDraft(d => ({ ...d, ask: false }))}>ודאי · מחליף לבד</button>
              <button type="button" aria-pressed={dAsk} data-testid="rv-rule-ask" onClick={() => setRuleDraft(d => ({ ...d, ask: true }))}>אחוזים גבוהים · שואל אותי</button>
            </div>
            <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={!!ruleDraft.perm} data-testid="rv-rule-perm-sw"
              onClick={() => setRuleDraft(d => ({ ...d, perm: !d.perm }))}>
              <span className="knob" aria-hidden="true" /><span>קבוע: גם בשיעורים אחרים</span><b>{ruleDraft.perm ? "כן" : "לא"}</b></button>
            {ruleDraft.perm && (topicsOf(recording).length > 0 || ruleDraft.byTopic) && <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={!!ruleDraft.byTopic} data-testid="rv-rule-topic-sw"
              onClick={() => setRuleDraft(d => ({ ...d, byTopic: !d.byTopic }))}>
              <span className="knob" aria-hidden="true" /><span>רק בשיעורי {(recRules.find(r => r.id === ruleDraft.edit)?.topics ?? topicsOf(recording)).join(", ")}</span><b>{ruleDraft.byTopic ? "כן" : "לא"}</b></button>}
            <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={ruleDraft.prefixes} data-testid="rv-rule-prefix"
              onClick={() => setRuleDraft(d => ({ ...d, prefixes: !d.prefixes }))}>
              <span className="knob" aria-hidden="true" /><span>גם כשיש אות בתחילת המילה (הגדרה ← הקדירה)</span><b>{ruleDraft.prefixes ? "כן" : "לא"}</b></button>
            {dcut && !ruleDraft.edit && <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={dOn} data-testid="rv-rule-strip"
              onClick={() => setRuleDraft(d => ({ ...d, strip: !dOn }))}>
              <span className="knob" aria-hidden="true" /><span>האות "{dcut}" בתחילת המילה אינה חלק ממנה ({core(sources[0]).slice(1)} ← {core(ruleDraft.to).slice(1)})</span><b>{dOn ? "כן" : "לא"}</b></button>}
            {!ruleDraft.edit && sources[0] && existingNote(sources[0], ruleDraft.to.trim())}
            {draft && !!draft.from.length && <p className="rv-small rv-rulehint" data-testid="rv-rule-hint"><b>{ruleLine({ ...draft, after: dAfter, next: dNext })}</b>
              {dAsk ? " · לא יוחלף לבד: אשאל אותך בכל מקום" : solved ? ` · ${solved} מקומות ירדו מהתור` : " · אין כרגע מקומות בתור שהכלל פותר"}</p>}
            <button className="rv-btn primary" type="button" data-testid="rv-rule-add" onClick={() => void addDraftRule()}>{ruleDraft.edit ? <Check className="i" /> : <Plus className="i" />}{ruleDraft.edit ? "שמור" : "הוסף כלל"}</button>
            {ruleDraft.edit && <button className="rv-btn" type="button" data-testid="rv-rule-editoff" onClick={() => setRuleDraft({ from: "", to: "", prefixes: true })}>בטל עריכה</button>}
          </div>
          <div className="rv-row" style={{ marginTop: 10 }}>
            <button className="rv-btn" type="button" onClick={() => setRulesOpen(false)}>סגור</button>
          </div>
        </div>
      </section>
    </>;
  };

  return (
    <div ref={rootRef} className="rv" dir="rtl" lang="he" data-rv-theme={prefs.theme} data-rv-last={lastOp} data-rv-lastnames={lastNames} data-rv-screen={auth === "in" ? screen : "login"} style={{ ["--rv-size" as string]: `${prefs.size}px` }} data-testid="review-app"
      data-review-recording={recording ? recordingKey({ set_id: recording.split("/")[0], item_id: recording.split("/")[1] }) : ""}>
      {top}
      <main className="rv-main" aria-live="polite">{body()}</main>
      {dock()}
      {sheetView()}
      {chatView()}
      {wordPopView()}
      {ctxPopView()}
      {rulesView()}
      {txtPop && <>
        <div className="rv-sheet-back" onClick={() => setTxtPop(null)} />
        <section className="rv-sheet rv-wpop" role="dialog" aria-modal="true" aria-label={`תיקון: ${txtPop.unit.text}`} data-testid="rv-tpop" data-spot={txtPop.item ? "1" : undefined}>
          <div className="rv-sheet-in">
            <h2 className="rv-wpop-word">"{txtPop.unit.text || "∅"}"</h2>
            {isSuggestion(txtPop.unit) && <p className="rv-muted rv-small" style={{ margin: "0 0 8px" }} data-testid="rv-thint">לפי כלל: {txtPop.unit.id}</p>}
            {/* מקום שעוד לא הוכרע: הנוסחים של שאר המנועים (נגיעה ממלאת את התיבה), והשמעה */}
            {txtPop.item && <div className="rv-chips" style={{ margin: "0 0 8px" }}>
              <button type="button" data-testid="rv-tplay" aria-label="השמע את המקום" onClick={() => void playItem(txtPop.item!)}><Play className="i" /></button>
              {[...new Set(txtPop.item.readings.map(r => r.text).filter(t => t && t !== txtPop.text))].slice(0, 6).map(t => (
                <button type="button" key={t} data-testid="rv-topt" onClick={() => setTxtPop(p => (p ? { ...p, text: t } : p))}>{t}</button>))}
            </div>}
            {txtPop.unit.was && txtPop.unit.was !== txtPop.unit.text && <p className="rv-muted rv-small" style={{ margin: "0 0 8px" }} data-testid="rv-twas">היה: {txtPop.unit.was}</p>}
            <div className="rv-wtype">
              <input type="text" dir="rtl" autoComplete="off" aria-label="הטקסט הנכון" data-testid="rv-tinput" value={txtPop.text}
                onChange={e => setTxtPop(p => (p ? { ...p, text: e.target.value } : p))} onFocus={e => e.currentTarget.select()}
                onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); void (txtPop.item ? saveSpot("save") : saveTxt("save")); } }} />
              <button className="rv-btn primary" type="button" data-testid="rv-tsave" onClick={() => void (txtPop.item ? saveSpot("save") : saveTxt("save"))}><Check className="i" />שמור</button>
            </div>
            {/* מילים שחסרות בטקסט: תיבה נפרדת רק להן, לפני המילה או אחריה */}
            {!txtPop.item && txtPop.add && <div className="rv-wtype" style={{ marginTop: 8 }}>
              <input type="text" dir="rtl" autoComplete="off" autoFocus data-testid="rv-textra" value={txtPop.extra || ""}
                aria-label={txtPop.add === "before" ? "המילים החסרות לפני המילה" : "המילים החסרות אחרי המילה"}
                placeholder={txtPop.add === "before" ? `מה חסר לפני "${txtPop.text.trim()}"` : `מה חסר אחרי "${txtPop.text.trim()}"`}
                onChange={e => setTxtPop(p => (p ? { ...p, extra: e.target.value, dupOk: false } : p))}
                onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); void saveTxt("save", true); } }} />
              <button className="rv-btn" type="button" data-testid="rv-tadd-more" aria-label="שמור את המילה והוסף עוד אחת" onClick={() => void saveTxt("save", true)}><Plus className="i" />עוד</button>
            </div>}
            {/* מה כבר כתוב ליד המילה, כדי שלא יוסיפו מילה שכבר שם */}
            {!txtPop.item && txtPop.add && (() => { const near = txtAround(txtPop.unit); const list = txtPop.add === "after" ? near.after : near.before;
              return list.length ? <p className="rv-muted rv-small" style={{ margin: "6px 0 0" }} data-testid="rv-tadd-hint">
                {txtPop.add === "after" ? "אחריה כבר כתוב: " : "לפניה כבר כתוב: "}<b>{list.join(" ")}</b></p> : null; })()}
            {!txtPop.item && <div className="rv-chips" style={{ marginTop: 8 }}>
              <button type="button" aria-pressed={txtPop.add === "before"} data-testid="rv-tadd-before"
                onClick={() => setTxtPop(p => (p ? { ...p, add: p.add === "before" ? undefined : "before" } : p))}><Plus className="i" />לפני</button>
              <button type="button" aria-pressed={txtPop.add === "after"} data-testid="rv-tadd-after"
                onClick={() => setTxtPop(p => (p ? { ...p, add: p.add === "after" ? undefined : "after" } : p))}><Plus className="i" />אחרי</button>
            </div>}
            {/* 09.12.2026, 20:42 — "להחליף כך בכל השיעור" גם מכאן, עם אותם מתגים כמו בחלונית של מילה בשאלה */}
            {txtRuleOk(txtPop) && (() => { const r = txtRule(txtPop); return <>
              <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={!!txtPop.all} data-testid="rv-tall"
                onClick={() => setTxtPop(p => (p ? { ...p, all: !p.all } : p))}>
                <span className="knob" aria-hidden="true" /><Repeat className="i" /><span>להחליף כך בכל השיעור</span><b>{txtPop.all ? "כן" : "לא"}</b></button>
              {txtPop.all && r.prev && <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={!!txtPop.afterOn} data-testid="rv-tafter"
                onClick={() => setTxtPop(p => (p ? { ...p, afterOn: !p.afterOn } : p))}>
                <span className="knob" aria-hidden="true" /><span>רק אחרי "{r.prev}"</span><b>{txtPop.afterOn ? "כן" : "לא"}</b></button>}
              {txtPop.all && r.nextWord && <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={!!txtPop.nextOn} data-testid="rv-tnext"
                onClick={() => setTxtPop(p => (p ? { ...p, nextOn: !p.nextOn } : p))}>
                <span className="knob" aria-hidden="true" /><span>רק לפני "{r.nextWord}"</span><b>{txtPop.nextOn ? "כן" : "לא"}</b></button>}
              {txtPop.all && <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={r.ask} data-testid="rv-task"
                onClick={() => setTxtPop(p => (p ? { ...p, ask: !r.ask } : p))}>
                <span className="knob" aria-hidden="true" /><span>אחוזים גבוהים: לשאול אותי בכל מקום</span><b>{r.ask ? "כן" : "לא"}</b></button>}
              {txtPop.all && <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={!!txtPop.perm} data-testid="rv-tperm"
                onClick={() => setTxtPop(p => (p ? { ...p, perm: !p.perm } : p))}>
                <span className="knob" aria-hidden="true" /><span>קבוע: גם בשיעורים אחרים</span><b>{txtPop.perm ? "כן" : "לא"}</b></button>}
              {txtPop && txtPop.perm && topicsOf(recording).length > 0 && <button type="button" className="rv-auto rv-allsw" role="switch" aria-checked={!!txtPop.byTopic} data-testid="rv-ttopic"
            onClick={() => setTxtPop(x => (x ? { ...x, byTopic: !x.byTopic } : x))}>
            <span className="knob" aria-hidden="true" /><span>רק בשיעורי {topicsOf(recording).join(", ")}</span><b>{txtPop.byTopic ? "כן" : "לא"}</b></button>}
            </>; })()}
            <div className="rv-row" style={{ marginTop: 10 }}>
              {!txtPop.item && txtPop.unit.t !== undefined && <button className="rv-btn" type="button" aria-label="השמע את המילה" data-testid="rv-tlisten" onClick={() => listenUnit(txtPop.unit)}><Play className="i" /></button>}
              {txtPop.unit.kind !== "u" && txtPop.unit.kind !== "p" && <button className="rv-btn" type="button" data-testid="rv-tsure" onClick={sureTxt}><CheckCircle2 className="i" />ודאי</button>}
              {/* סמל פלוס: פותח את מסך הכללים, עם המילה הזאת כבר בפנים */}
              <button className="rv-btn" type="button" aria-label="כלל החלפה חדש מהמילה הזאת" data-testid="rv-tplus" onClick={() => {
                const one = txtPop.unit.e - txtPop.unit.s === 1 && !/\s/.test(txtPop.unit.base.trim()), typed = txtPop.text.trim();
                setRuleDraft({ from: one ? core(txtPop.unit.base) : "", to: one && typed && !/\s/.test(typed) && core(typed) !== core(txtPop.unit.base) ? typed : "", prefixes: true });
                setTxtPop(null);
                setRulesOpen(true);
              }}><Plus className="i" /></button>
              {canConfirm(txtPop.unit) && <button className="rv-btn" type="button" data-testid="rv-tok" onClick={() => void confirmTxt(false)}><Check className="i" />{isSuggestion(txtPop.unit) ? "נכון כמו שכתוב" : "נכון"}</button>}
              {isLooseWord(txtPop.unit) && looseRun(shownText, txtPop.unit).flat().length > 1 && <button className="rv-btn" type="button" data-testid="rv-tokall"
                onClick={() => void confirmTxt(true)}><CheckCircle2 className="i" />הכול נכון ({looseRun(shownText, txtPop.unit).flat().length})</button>}
              <button className="rv-btn" type="button" data-testid="rv-tdrop" onClick={() => void (txtPop.item ? saveSpot("drop") : saveTxt("drop"))}><Ban className="i" />{txtPop.item ? "לא נאמרו" : "לא נאמרה"}</button>
              {txtPop.item ? (txtPop.unit.kind === "p" && <button className="rv-btn" type="button" data-testid="rv-trestore" onClick={() => void saveSpot("restore")}><Undo2 className="i" />בטל תשובה</button>)
                : (txtPop.unit.kind === "f" || txtPop.unit.kind === "p" || txtPop.unit.kind === "u") && <button className="rv-btn" type="button" data-testid="rv-trestore"
                  onClick={() => void saveTxt("restore")}><Undo2 className="i" />החזר למה שהיה</button>}
              <button className="rv-btn" type="button" onClick={() => setTxtPop(null)}>סגור</button>
            </div>
          </div>
        </section>
      </>}
      {toast && <div className={`rv-toast ${toast.warn ? "warn" : ""}`} role="status">{toast.text}</div>}
    </div>
  );
}
