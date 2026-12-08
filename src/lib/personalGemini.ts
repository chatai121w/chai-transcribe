/**
 * Personal Gemini API helper.
 * When user enables "use personal Gemini" toggle and provides their own key,
 * we call Google Generative Language API directly instead of Lovable AI Gateway.
 *
 * Key formats supported:
 *  - Google AI Studio keys: "AIza..." (classic) or "AQ.Ab8..." (new format)
 *
 * Features:
 *  - Global toggle: routes ALL client-side AI text calls through personal key.
 *  - Model selector: choose which Gemini variant to use (Flash / Pro / etc.).
 *  - Auto-fallback: if the personal key errors (quota, 429, 401/403), the caller
 *    can catch PersonalGeminiExhaustedError and fall back to Lovable Gateway.
 */

import { estimateGeminiCostUsd } from "./geminiPricing";

const LS_KEY = "gemini_api_key";
const LS_ENABLED = "use_personal_gemini";
const LS_MODEL = "personal_gemini_model";
const LS_FALLBACK = "personal_gemini_fallback"; // "1" = fall back to Lovable on error
const LS_EXHAUSTED_UNTIL = "personal_gemini_exhausted_until"; // epoch ms
const LS_USAGE = "personal_gemini_usage"; // JSON usage counters (personal key path only)
const LS_LOVABLE_USAGE = "lovable_gemini_usage"; // JSON usage counters (Lovable AI Gateway path)

// ── Usage tracking ───────────────────────────────────────────────
export type UsageSurface = "transcription" | "editing" | "summary" | "other";

export const SURFACE_LABELS: Record<UsageSurface, string> = {
  transcription: "תמלול",
  editing: "עריכה עם AI",
  summary: "סיכום",
  other: "אחר",
};

interface UsageBucket {
  calls: number;
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
}

export interface NormalizedGeminiUsage {
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
}

export function normalizeGeminiUsage(usage?: Record<string, unknown> | null): NormalizedGeminiUsage {
  const number = (...values: unknown[]) => {
    for (const value of values) {
      const parsed = Number(value);
      if (Number.isFinite(parsed) && parsed >= 0) return parsed;
    }
    return 0;
  };
  const promptTokens = number(usage?.prompt_tokens, usage?.promptTokenCount, usage?.input_tokens);
  const reportedCompletion = number(
    usage?.completion_tokens,
    usage?.candidatesTokenCount,
    usage?.output_tokens,
  );
  const reportedTotal = number(usage?.total_tokens, usage?.totalTokenCount);
  // Google bills thinking tokens as output. totalTokenCount includes them,
  // while candidatesTokenCount does not always do so.
  const completionTokens = Math.max(reportedCompletion, reportedTotal - promptTokens, 0);
  return {
    promptTokens,
    completionTokens,
    totalTokens: Math.max(reportedTotal, promptTokens + completionTokens),
  };
}

export interface PersonalGeminiUsage extends UsageBucket {
  byModel: Record<string, UsageBucket>;
  bySurface: Partial<Record<UsageSurface, UsageBucket>>;
  bySurfaceModel: Partial<Record<UsageSurface, Record<string, UsageBucket>>>;
  lastUsedAt: number | null;
  since: number;
}

const EMPTY_USAGE: PersonalGeminiUsage = {
  calls: 0, promptTokens: 0, completionTokens: 0, totalTokens: 0,
  byModel: {}, bySurface: {}, bySurfaceModel: {},
  lastUsedAt: null, since: Date.now(),
};

const emptyBucket = (): UsageBucket => ({ calls: 0, promptTokens: 0, completionTokens: 0, totalTokens: 0 });

function readUsage(lsKey: string): PersonalGeminiUsage {
  try {
    const raw = localStorage.getItem(lsKey);
    if (!raw) return { ...EMPTY_USAGE, byModel: {}, bySurface: {}, bySurfaceModel: {} };
    const parsed = JSON.parse(raw);
    return {
      ...EMPTY_USAGE,
      ...parsed,
      byModel: parsed.byModel || {},
      bySurface: parsed.bySurface || {},
      bySurfaceModel: parsed.bySurfaceModel || {},
    };
  } catch { return { ...EMPTY_USAGE, byModel: {}, bySurface: {}, bySurfaceModel: {} }; }
}

function writeUsage(lsKey: string, evt: string, usage: PersonalGeminiUsage) {
  try {
    localStorage.setItem(lsKey, JSON.stringify(usage));
    window.dispatchEvent(new CustomEvent(evt));
  } catch { /* noop */ }
}

function addToBucket(b: UsageBucket, prompt: number, completion: number) {
  b.calls += 1;
  b.promptTokens += prompt;
  b.completionTokens += completion;
  b.totalTokens += prompt + completion;
}

function bumpUsage(lsKey: string, evt: string, model: string, prompt: number, completion: number, surface: UsageSurface) {
  const u = readUsage(lsKey);
  addToBucket(u, prompt, completion);
  u.lastUsedAt = Date.now();

  const m = u.byModel[model] || emptyBucket();
  addToBucket(m, prompt, completion);
  u.byModel[model] = m;

  const s = u.bySurface[surface] || emptyBucket();
  addToBucket(s, prompt, completion);
  u.bySurface[surface] = s;

  const smMap = u.bySurfaceModel[surface] || {};
  const sm = smMap[model] || emptyBucket();
  addToBucket(sm, prompt, completion);
  smMap[model] = sm;
  u.bySurfaceModel[surface] = smMap;

  if (!u.since) u.since = Date.now();
  writeUsage(lsKey, evt, u);
}

// Personal-key path (billed by Google, USD)
export function getPersonalGeminiUsage(): PersonalGeminiUsage { return readUsage(LS_USAGE); }
export function resetPersonalGeminiUsage() {
  writeUsage(LS_USAGE, "personal-gemini-usage", { ...EMPTY_USAGE, byModel: {}, bySurface: {}, bySurfaceModel: {}, since: Date.now() });
}
export function recordPersonalGeminiUsage(model: string, prompt: number, completion: number, surface: UsageSurface = "other") {
  bumpUsage(LS_USAGE, "personal-gemini-usage", model, prompt, completion, surface);
}

// Lovable AI Gateway path (billed in Lovable credits, no direct USD)
export function getLovableGatewayUsage(): PersonalGeminiUsage { return readUsage(LS_LOVABLE_USAGE); }
export function resetLovableGatewayUsage() {
  writeUsage(LS_LOVABLE_USAGE, "lovable-gemini-usage", { ...EMPTY_USAGE, byModel: {}, bySurface: {}, bySurfaceModel: {}, since: Date.now() });
}
export function recordLovableGatewayUsage(model: string, prompt = 0, completion = 0, surface: UsageSurface = "other") {
  bumpUsage(LS_LOVABLE_USAGE, "lovable-gemini-usage", model, prompt, completion, surface);
}


/** True for any Gemini model identifier (google/gemini-…, gemini-…). */
export function isGeminiModel(model?: string | null): boolean {
  if (!model) return false;
  return /gemini/i.test(model);
}


// Google's personal Generative Language API uses alias names.
// gemini-2.5-flash/pro are blocked for NEW users ("no longer available to new users")
// so we default to the "-latest" aliases which always route to the current stable model.
export const PERSONAL_GEMINI_MODELS: Array<{ id: string; label: string; note?: string }> = [
  { id: "gemini-flash-latest", label: "Gemini Flash (Latest)", note: "מהיר וזול, נתמך תמיד (מומלץ)" },
  { id: "gemini-pro-latest", label: "Gemini Pro (Latest)", note: "איכות גבוהה, נתמך תמיד" },
  { id: "gemini-2.5-flash", label: "Gemini 2.5 Flash", note: "רק למשתמשים ותיקים - עלול להחזיר 404" },
  { id: "gemini-2.5-pro", label: "Gemini 2.5 Pro", note: "רק למשתמשים ותיקים - עלול להחזיר 404" },
  { id: "gemini-2.5-flash-lite", label: "Gemini 2.5 Flash Lite", note: "הכי זול, לפעולות פשוטות" },
  { id: "gemini-2.0-flash", label: "Gemini 2.0 Flash", note: "יציב, זמין לכולם" },
];

/** Map stored model IDs blocked for new users to a supported alias. */
export function resolvePersonalGeminiModel(id: string): string {
  const s = (id || "").replace(/^google\//, "").trim();
  if (s === "gemini-2.5-flash") return "gemini-flash-latest";
  if (s === "gemini-2.5-pro") return "gemini-pro-latest";
  if (s === "gemini-1.5-pro" || s === "gemini-1.5-flash") return "gemini-pro-latest";
  return s || "gemini-flash-latest";
}

export class PersonalGeminiExhaustedError extends Error {
  status?: number;
  constructor(message: string, status?: number) {
    super(message);
    this.name = "PersonalGeminiExhaustedError";
    this.status = status;
  }
}

export class PersonalGeminiTransientError extends Error {
  status?: number;
  constructor(message: string, status?: number) {
    super(message);
    this.name = "PersonalGeminiTransientError";
    this.status = status;
  }
}

function waitForGeminiRetry(delayMs: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException("הבקשה בוטלה", "AbortError"));
      return;
    }
    const onAbort = () => {
      clearTimeout(timer);
      reject(new DOMException("הבקשה בוטלה", "AbortError"));
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, delayMs);
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

// ── כמה מפתחות: חינמי, בתשלום ועוד; תקרה חודשית ומעבר אוטומטי (08.12.2026) ──────────
// כל מפתח ברשימה הוא חינמי או בתשלום. משתמשים במפתח הראשון ברשימה שאינו "נגמר" (מכסה / חסימה)
// ושלא הגיע לתקרה החודשית שלו. כשמפתח נגמר — עוברים לבא אחריו בלי לעצור את העבודה.
// התקרה היא הערכה לפי מוני היחידות שגוגל מחזירה ולפי המחירון (geminiPricing): היא סופרת רק שימוש
// שעבר דרך האתר הזה, בדפדפן הזה. כשמפתח בתשלום מגיע לתקרה הוא מושבת עד שהמשתמש מאשר עוד.
const LS_KEYS = "gemini_keys_v2";
const LS_KEY_STATE = "gemini_keys_state_v2";
const LS_PAID_KEY = "gemini_api_key_paid"; // השדה של אתמול — להעברה בלבד
const LS_MODEL_CACHE = "personal_gemini_model_list"; // רשימת המנועים שהמפתח רואה, מגוגל
export const DEFAULT_PAID_CAP_USD = 10;

export type GeminiKeyKind = "free" | "paid";
export interface GeminiKeyEntry {
  id: string;
  label: string;
  key: string;
  kind: GeminiKeyKind;
  /** תקרה חודשית בדולרים. null = בלי תקרה (מפתח חינמי). */
  monthlyCapUsd: number | null;
}
interface GeminiKeyState { until?: number; month?: string; usd?: number; extraUsd?: number; notified?: string }

const monthNow = () => new Date().toISOString().slice(0, 7);
const newKeyId = () => Math.random().toString(36).slice(2, 10);

function readJson<T>(name: string, fallback: T): T {
  try { const raw = localStorage.getItem(name); return raw ? JSON.parse(raw) as T : fallback; } catch { return fallback; }
}
function writeJson(name: string, value: unknown) {
  try { localStorage.setItem(name, JSON.stringify(value)); } catch { /* noop */ }
}
function announceKeysChanged() {
  try { window.dispatchEvent(new CustomEvent("personal-gemini-keys")); } catch { /* noop */ }
}

/** כל המפתחות לפי סדר השימוש. המפתח הראשי (שנשמר גם בענן) מצטרף לבד אם הוא חדש. */
export function getGeminiKeys(): GeminiKeyEntry[] {
  let list = readJson<GeminiKeyEntry[] | null>(LS_KEYS, null);
  let changed = false;
  if (!Array.isArray(list)) {
    list = [];
    const paid = (readRaw(LS_PAID_KEY)).trim();
    if (paid) list.push({ id: newKeyId(), label: "בתשלום", key: paid, kind: "paid", monthlyCapUsd: DEFAULT_PAID_CAP_USD });
    changed = true;
  }
  list = list.filter((e) => e && typeof e.key === "string" && e.key.trim());
  const main = readRaw(LS_KEY).trim();
  if (main && !list.some((e) => e.key === main)) {
    // מפתח שהגיע מהענן או מהשדה הראשי: נכנס כחינמי, בראש הרשימה
    list.unshift({ id: newKeyId(), label: "חינמי", key: main, kind: "free", monthlyCapUsd: null });
    changed = true;
  }
  if (changed) writeJson(LS_KEYS, list);
  return list;
}

function readRaw(name: string): string {
  try { return localStorage.getItem(name) || ""; } catch { return ""; }
}

export function saveGeminiKeys(list: GeminiKeyEntry[]) {
  const before = JSON.stringify(getGeminiKeys().map((e) => e.key));
  const clean = list
    .filter((e) => e.key.trim())
    .map((e) => ({ ...e, key: e.key.trim(), label: e.label.trim() || (e.kind === "paid" ? "בתשלום" : "חינמי") }));
  writeJson(LS_KEYS, clean);
  if (JSON.stringify(clean.map((e) => e.key)) !== before) {
    try { localStorage.removeItem(LS_MODEL_CACHE); } catch { /* noop */ }
  }
  announceKeysChanged();
}

export function addGeminiKey(entry: { key: string; label?: string; kind: GeminiKeyKind; monthlyCapUsd?: number | null }): GeminiKeyEntry | null {
  const key = entry.key.trim();
  if (!key) return null;
  const list = getGeminiKeys();
  if (list.some((e) => e.key === key)) return null;
  const added: GeminiKeyEntry = {
    id: newKeyId(),
    key,
    kind: entry.kind,
    label: (entry.label || "").trim() || (entry.kind === "paid" ? "בתשלום" : "חינמי"),
    monthlyCapUsd: entry.kind === "paid" ? (entry.monthlyCapUsd ?? DEFAULT_PAID_CAP_USD) : null,
  };
  saveGeminiKeys([...list, added]);
  return added;
}

export function removeGeminiKey(id: string) {
  const list = getGeminiKeys();
  const gone = list.find((e) => e.id === id);
  if (gone && gone.key === readRaw(LS_KEY).trim()) {
    try { localStorage.removeItem(LS_KEY); } catch { /* noop */ }
  }
  saveGeminiKeys(list.filter((e) => e.id !== id));
}

export function moveGeminiKey(id: string, delta: -1 | 1) {
  const list = getGeminiKeys();
  const i = list.findIndex((e) => e.id === id);
  const j = i + delta;
  if (i < 0 || j < 0 || j >= list.length) return;
  [list[i], list[j]] = [list[j], list[i]];
  saveGeminiKeys(list);
}

export function updateGeminiKey(id: string, patch: Partial<Pick<GeminiKeyEntry, "label" | "kind" | "monthlyCapUsd">>) {
  saveGeminiKeys(getGeminiKeys().map((e) => (e.id === id ? { ...e, ...patch } : e)));
}

function readKeyState(): Record<string, GeminiKeyState> { return readJson(LS_KEY_STATE, {} as Record<string, GeminiKeyState>); }
function stateOf(id: string): GeminiKeyState {
  const st = readKeyState()[id] || {};
  if (st.month !== monthNow()) return { until: st.until, month: monthNow(), usd: 0, extraUsd: 0 };
  return st;
}
function writeStateOf(id: string, st: GeminiKeyState) {
  const all = readKeyState();
  all[id] = st;
  writeJson(LS_KEY_STATE, all);
}

export interface GeminiKeyStatus {
  usable: boolean;
  reason: "ok" | "exhausted" | "capped";
  until: number | null;
  spentUsd: number;
  capUsd: number | null;
}

export function getGeminiKeyStatus(entry: GeminiKeyEntry): GeminiKeyStatus {
  const st = stateOf(entry.id);
  const spentUsd = st.usd || 0;
  const capUsd = entry.kind === "paid" && entry.monthlyCapUsd != null ? entry.monthlyCapUsd + (st.extraUsd || 0) : null;
  if (st.until && Date.now() < st.until) return { usable: false, reason: "exhausted", until: st.until, spentUsd, capUsd };
  if (capUsd != null && spentUsd >= capUsd) return { usable: false, reason: "capped", until: null, spentUsd, capUsd };
  return { usable: true, reason: "ok", until: null, spentUsd, capUsd };
}

/** המפתח הראשון ברשימה שאפשר להשתמש בו עכשיו. null = כולם נגמרו או הגיעו לתקרה. */
// "חינם בלבד" (08.12.2026, בקשת המשתמש): כברירת מחדל לא משתמשים במפתח בתשלום בכלל — גם לא כשהחינמי
// נגמר. רק המשתמש עצמו מכבה את זה בהגדרות.
const LS_FREE_ONLY = "gemini_free_only_v1";

export function isGeminiFreeOnly(): boolean {
  return readRaw(LS_FREE_ONLY) !== "0";
}

export function setGeminiFreeOnly(on: boolean): void {
  try { localStorage.setItem(LS_FREE_ONLY, on ? "1" : "0"); } catch { /* noop */ }
  announceKeysChanged();
}

export function pickGeminiKey(): GeminiKeyEntry | null {
  const list = getGeminiKeys().filter((e) => !(isGeminiFreeOnly() && e.kind === "paid"));
  for (const entry of list) {
    const status = getGeminiKeyStatus(entry);
    if (status.usable) return entry;
    if (status.reason === "capped") notifyCapReached(entry, status);
  }
  return null;
}

/**
 * המפתח החינמי הראשון שאפשר להשתמש בו עכשיו, בלי קשר להגדרת "חינם בלבד" (08.12.2026).
 * משמש את מנוע התמלול "גמיני 3 המהיר", שרץ רק במסלול החינמי: מפתח בתשלום לא נבחר כאן לעולם,
 * גם כשהמשתמש כיבה את "חינם בלבד" לשאר השימושים. null = אין מפתח חינמי, או שכולם נגמרו.
 */
export function pickFreeGeminiKey(): GeminiKeyEntry | null {
  for (const entry of getGeminiKeys()) {
    if (entry.kind !== "free") continue;
    if (getGeminiKeyStatus(entry).usable) return entry;
  }
  return null;
}

/** האם הוגדר מפתח חינמי כלשהו (גם אם המכסה שלו נגמרה להיום). */
export function hasFreeGeminiKey(): boolean {
  return getGeminiKeys().some((e) => e.kind === "free");
}

function notifyCapReached(entry: GeminiKeyEntry, status: GeminiKeyStatus) {
  const st = stateOf(entry.id);
  if (st.notified === monthNow()) return;
  writeStateOf(entry.id, { ...st, notified: monthNow() });
  try {
    window.dispatchEvent(new CustomEvent("personal-gemini-cap", { detail: { id: entry.id, label: entry.label } }));
  } catch { /* noop */ }
  import("sonner").then(({ toast }) => {
    toast.warning(`המפתח "${entry.label}" הגיע לתקרה החודשית (${(status.capUsd ?? 0).toFixed(2)}$) ונעצר`, {
      description: "השימוש בו ממשיך רק באישור שלך. אפשר גם לשנות את התקרה בהגדרות.",
      duration: 30_000,
      action: { label: "אשר עוד 5$ החודש", onClick: () => approveExtraGeminiSpend(entry.id, 5) },
    });
  }).catch(() => { /* בלי הודעה — ההגדרות עדיין מראות את המצב */ });
}

/** אישור הוצאה נוספת למפתח החודש (מעל התקרה). */
export function approveExtraGeminiSpend(id: string, usd: number) {
  const st = stateOf(id);
  writeStateOf(id, { ...st, extraUsd: (st.extraUsd || 0) + Math.max(0, usd), notified: undefined });
  announceKeysChanged();
}

/** סימון מפתח כ"נגמר" לזמן מה. מכסה יומית — עד חצות לפי שעון גוגל (קליפורניה), בערך 08:00 אצלנו בחורף. */
export function markGeminiKeyExhausted(id: string, minutes = 60, perDay = false) {
  let until = Date.now() + minutes * 60_000;
  if (perDay) {
    const d = new Date();
    const reset = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate(), 8, 0, 0);
    until = reset > Date.now() ? reset : reset + 24 * 3600_000;
  }
  writeStateOf(id, { ...stateOf(id), until });
  announceKeysChanged();
}

/** רישום עלות של קריאה על המפתח שבוצעה בו (לפי המחרוזת שלו). */
export function recordGeminiKeySpend(key: string, model: string, promptTokens: number, completionTokens: number, modality: "text" | "audio" = "text") {
  const entry = getGeminiKeys().find((e) => e.key === key);
  if (!entry) return;
  const usd = estimateGeminiCostUsd(model, promptTokens, completionTokens, modality);
  const st = stateOf(entry.id);
  writeStateOf(entry.id, { ...st, usd: (st.usd || 0) + (entry.kind === "paid" ? usd : 0) });
  announceKeysChanged();
}

/** אחרי מקטע תמלול דרך הפונקציה בענן: רישום עלות, וסימון המפתח כ"נגמר" אם הפונקציה עברה לגיבוי בגללו. */
export function noteGeminiTranscriptionResult(
  key: string,
  data: { provider?: string; model?: string; usage?: Record<string, unknown> | null; fallbackReason?: string | null } | null | undefined,
) {
  if (!key || !data) return;
  if (data.provider === "personal") {
    const usage = normalizeGeminiUsage(data.usage || null);
    recordGeminiKeySpend(key, String(data.model || ""), usage.promptTokens, usage.completionTokens, "audio");
    return;
  }
  if (/personal_exhausted/.test(String(data.fallbackReason || ""))) {
    const entry = getGeminiKeys().find((e) => e.key === key);
    if (entry) markGeminiKeyExhausted(entry.id, 60);
  }
}

export function getFreeGeminiKey(): string {
  return getGeminiKeys().find((e) => e.kind === "free")?.key || "";
}

export function getPaidGeminiKey(): string {
  if (isGeminiFreeOnly()) return "";
  return getGeminiKeys().find((e) => e.kind === "paid")?.key || "";
}

/** המפתח שישמש עכשיו (הראשון ברשימה שלא נגמר ולא הגיע לתקרה). ריק = אין מפתח זמין. */
export function getPersonalGeminiKey(): string {
  return pickGeminiKey()?.key || "";
}

/** האם הוגדר מפתח כלשהו (גם אם כולם נגמרו כרגע). */
export function hasAnyGeminiKey(): boolean {
  return getGeminiKeys().length > 0;
}

/** שומר את המפתח הראשי (השדה העליון בהגדרות, שנשמר גם בענן). מפתח שכבר ברשימה לא נוסף שוב. */
export function setPersonalGeminiKey(key: string) {
  const clean = key.trim();
  const before = readRaw(LS_KEY).trim();
  try {
    if (clean) localStorage.setItem(LS_KEY, clean);
    else localStorage.removeItem(LS_KEY);
  } catch { /* noop */ }
  if (clean === before) { getGeminiKeys(); return; }
  const list = getGeminiKeys().filter((e) => !(before && e.key === before && e.kind === "free" && e.key !== clean));
  if (clean && !list.some((e) => e.key === clean)) {
    list.unshift({ id: newKeyId(), label: "חינמי", key: clean, kind: "free", monthlyCapUsd: null });
  }
  saveGeminiKeys(list);
}

// ── כל המנועים שהמפתח רואה ───────────────────────────────────────
const HIDDEN_MODEL = /image|tts|embedding|live|robotics|computer-use|customtools|nano-banana|aqa|learnlm|gemma/i;

export interface ListedGeminiModel { id: string; label: string }

/** הרשימה האחרונה שנטענה מגוגל (בלי בקשה לרשת). */
export function getCachedPersonalGeminiModels(): ListedGeminiModel[] {
  try {
    const raw = localStorage.getItem(LS_MODEL_CACHE);
    const parsed = raw ? JSON.parse(raw) : null;
    return Array.isArray(parsed?.models) ? parsed.models : [];
  } catch { return []; }
}

/** מבקש מגוגל את רשימת המנועים שהמפתח רואה ושומר אותה. מנועים שאינם יוצרים טקסט (תמונה, קול מוקרא) מוסתרים. */
export async function fetchPersonalGeminiModels(key = getPersonalGeminiKey()): Promise<ListedGeminiModel[]> {
  if (!key) return [];
  const all: Array<{ name?: string; displayName?: string; supportedGenerationMethods?: string[] }> = [];
  let token = "";
  for (let page = 0; page < 10; page++) {
    const url = `https://generativelanguage.googleapis.com/v1beta/models?pageSize=200${token ? `&pageToken=${encodeURIComponent(token)}` : ""}`;
    const response = await fetch(url, { headers: { "x-goog-api-key": key } });
    if (!response.ok) throw new Error(`רשימת המנועים נכשלה (${response.status})`);
    const json = await response.json();
    all.push(...(json.models || []));
    token = json.nextPageToken || "";
    if (!token) break;
  }
  const models = all
    .filter((m) => (m.supportedGenerationMethods || []).includes("generateContent"))
    .map((m) => ({ id: String(m.name || "").replace(/^models\//, ""), label: m.displayName || String(m.name || "") }))
    .filter((m) => /^gemini-/i.test(m.id) && !HIDDEN_MODEL.test(m.id));
  try { localStorage.setItem(LS_MODEL_CACHE, JSON.stringify({ at: Date.now(), models })); } catch { /* noop */ }
  return models;
}

/** מוסיף לרשימה קבועה את המנועים שהמפתח רואה ושאינם בה. prefix = "google/" ברשימות של מסלול התמלול. */
export function mergeWithPersonalModels<T extends { value: string; label: string }>(list: T[], prefix = ""): Array<{ value: string; label: string }> {
  if (!getPersonalGeminiKey()) return list;
  const have = new Set(list.map((m) => m.value.replace(/^google\//, "")));
  const extra = getCachedPersonalGeminiModels()
    .filter((m) => !have.has(m.id))
    .map((m) => ({ value: prefix + m.id, label: `${m.label} (מפתח אישי)` }));
  return [...list, ...extra];
}

export function isPersonalGeminiEnabled(): boolean {
  try {
    if (localStorage.getItem(LS_ENABLED) !== "1") return false;
    // יש מפתח זמין: לא נגמר ולא הגיע לתקרה (ההמתנה נשמרת לכל מפתח בנפרד)
    return !!pickGeminiKey();
  } catch { return false; }
}

export function setPersonalGeminiEnabled(enabled: boolean) {
  try {
    localStorage.setItem(LS_ENABLED, enabled ? "1" : "0");
    if (enabled) localStorage.removeItem(LS_EXHAUSTED_UNTIL);
  } catch { /* noop */ }
}

export function getPersonalGeminiModel(): string {
  try {
    const stored = localStorage.getItem(LS_MODEL) || "gemini-flash-latest";
    return resolvePersonalGeminiModel(stored);
  } catch { return "gemini-flash-latest"; }
}

export function setPersonalGeminiModel(model: string) {
  try { localStorage.setItem(LS_MODEL, resolvePersonalGeminiModel(model)); } catch { /* noop */ }
}

export function isPersonalGeminiFallbackEnabled(): boolean {
  try { return localStorage.getItem(LS_FALLBACK) !== "0"; } // default ON
  catch { return true; }
}

export function setPersonalGeminiFallbackEnabled(enabled: boolean) {
  try { localStorage.setItem(LS_FALLBACK, enabled ? "1" : "0"); } catch { /* noop */ }
}

/** Mark the personal key as exhausted (cooldown 1 hour). */
export function markPersonalGeminiExhausted(minutes = 60) {
  // מסמן את המפתח שבשימוש עכשיו; אם יש מפתח נוסף — הוא ישמש מהקריאה הבאה
  const current = pickGeminiKey();
  if (current) markGeminiKeyExhausted(current.id, minutes);
  try { window.dispatchEvent(new CustomEvent("personal-gemini-exhausted")); } catch { /* noop */ }
}

/** Map an internal model id to Google's REST model name (and auto-upgrade blocked names). */
export function normalizeGeminiModel(model?: string): string {
  if (!model) return getPersonalGeminiModel();
  return resolvePersonalGeminiModel(model);
}

/**
 * Call Google's Generative Language API directly with the user's key.
 * Throws PersonalGeminiExhaustedError on quota / auth failures so callers can fall back.
 */
export async function callPersonalGemini(params: {
  systemPrompt?: string;
  userPrompt: string;
  model?: string;
  temperature?: number;
  surface?: UsageSurface;
  signal?: AbortSignal;
}): Promise<string> {

  const entry = pickGeminiKey();
  if (!entry) {
    throw new PersonalGeminiExhaustedError(hasAnyGeminiKey()
      ? "כל מפתחות Gemini נגמרו כרגע או הגיעו לתקרה החודשית"
      : "לא נמצא מפתח Gemini פרטי");
  }
  const key = entry.key;

  const model = normalizeGeminiModel(params.model);
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:generateContent?key=${encodeURIComponent(key)}`;

  const body: Record<string, unknown> = {
    contents: [{ role: "user", parts: [{ text: params.userPrompt }] }],
    generationConfig: { temperature: params.temperature ?? 0.3 },
  };
  if (params.systemPrompt) {
    body.systemInstruction = { role: "system", parts: [{ text: params.systemPrompt }] };
  }

  let res: Response | null = null;
  const transientStatuses = new Set([500, 502, 503, 504]);
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      res = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: params.signal,
      });
    } catch (e) {
      if (params.signal?.aborted) throw new DOMException("הבקשה בוטלה", "AbortError");
      if (attempt === 2) throw new PersonalGeminiTransientError(`Gemini network error: ${(e as Error).message}`);
      await waitForGeminiRetry(750 * (attempt + 1), params.signal);
      continue;
    }
    if (!transientStatuses.has(res.status)) break;
    if (attempt === 2) {
      const errorText = await res.text().catch(() => "");
      throw new PersonalGeminiTransientError(`Gemini אינו זמין זמנית (${res.status}): ${errorText.slice(0, 200)}`, res.status);
    }
    const retryAfterSeconds = Number(res.headers.get("retry-after"));
    const delayMs = Number.isFinite(retryAfterSeconds)
      ? Math.min(5_000, Math.max(0, retryAfterSeconds * 1000))
      : 750 * (attempt + 1);
    await waitForGeminiRetry(delayMs, params.signal);
  }

  if (!res) throw new PersonalGeminiTransientError("Gemini לא החזיר תשובה");

  if (!res.ok) {
    const errText = await res.text().catch(() => "");
    // 404 "no longer available to new users" → retry once with the latest-alias
    if (res.status === 404 && /no longer available|not found/i.test(errText)) {
      const fallbackModel = model.includes("pro") ? "gemini-pro-latest" : "gemini-flash-latest";
      if (fallbackModel !== model) {
        try { setPersonalGeminiModel(fallbackModel); } catch { /* noop */ }
        return callPersonalGemini({ ...params, model: fallbackModel });
      }
    }
    // Quota / auth → mark exhausted so callers fall back and future calls skip us
    if (res.status === 429 || res.status === 403 || res.status === 401 ||
        /quota|exhausted|billing|RESOURCE_EXHAUSTED/i.test(errText)) {
      // המפתח הזה נגמר: מסמנים אותו ומנסים מיד את המפתח הבא ברשימה, אם יש
      markGeminiKeyExhausted(entry.id, 60, /per ?day|PerDay/i.test(errText));
      if (pickGeminiKey()) return callPersonalGemini(params);
      try { window.dispatchEvent(new CustomEvent("personal-gemini-exhausted")); } catch { /* noop */ }
      throw new PersonalGeminiExhaustedError(
        `Gemini האישי מוצה (${res.status}). עוברים ל-Lovable AI.`,
        res.status,
      );
    }
    throw new Error(`Gemini API שגיאה (${res.status}): ${errText.slice(0, 200)}`);
  }

  const data = await res.json();
  const text =
    data?.candidates?.[0]?.content?.parts?.map((p: { text?: string }) => p.text || "").join("") || "";
  if (!text) throw new Error("לא התקבל טקסט מ-Gemini");

  // Record usage (best-effort — Google returns usageMetadata on success)
  const usage = data?.usageMetadata as
    | { promptTokenCount?: number; candidatesTokenCount?: number; totalTokenCount?: number }
    | undefined;
  const promptTok = usage?.promptTokenCount ?? 0;
  const completionTok = usage?.candidatesTokenCount ?? Math.max(0, (usage?.totalTokenCount ?? 0) - promptTok);
  recordPersonalGeminiUsage(model, promptTok, completionTok, params.surface ?? "other");
  recordGeminiKeySpend(key, model, promptTok, Math.max(completionTok, (usage?.totalTokenCount ?? 0) - promptTok));

  return text.trim();
}

