/**
 * העוזר החי (03.12.2026): הכלי שקלוד מפעיל בתוך הדף כשהוא מדגים משהו לבעל האתר.
 *
 * כל פעולה (לחיצה, הקלדה, הצבעה) עוברת כאן, ולכן:
 *  - כשבעל האתר לחץ "עצור" — שום דבר לא נלחץ; הפעולה חוזרת עם paused=true וקלוד מחכה ל"המשך".
 *  - כש"הראה לחיצות" דלוק — לפני כל פעולה מופיעים מסגרת צבעונית, סמן עכבר מצויר וכיתוב,
 *    כדי שיהיה ברור מה עומד לקרות ולמה.
 *  - כל צעד נרשם ביומן השיחה, וכך מופיע גם בחלון העוזר.
 *
 * קלוד קורא לזה מהדפדפן: window.__assistant.click('דיוק מרבי', 'עכשיו לוחץ על דיוק מרבי').
 */
import { fetchLocalServer, getServerUrl } from '@/lib/serverConfig';

export interface AssistantState {
  paused: boolean;
  showClicks: boolean;
  caption: string;
}

type Listener = () => void;
const SHOW_CLICKS_KEY = 'assistant-show-clicks';
/** כמה זמן הסימון מוצג לפני הלחיצה, כדי שאפשר יהיה לראות. */
export const HIGHLIGHT_MS = 1100;

let state: AssistantState = {
  paused: false,
  showClicks: (() => { try { return localStorage.getItem(SHOW_CLICKS_KEY) !== '0'; } catch { return true; } })(),
  caption: '',
};
const listeners = new Set<Listener>();

export function getAssistantState(): AssistantState {
  return state;
}

export function subscribeAssistant(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function update(patch: Partial<AssistantState>) {
  state = { ...state, ...patch };
  listeners.forEach((listener) => listener());
}

export function setPaused(paused: boolean) {
  update({ paused });
}

export function setShowClicks(showClicks: boolean) {
  try { localStorage.setItem(SHOW_CLICKS_KEY, showClicks ? '1' : '0'); } catch { /* בלי אחסון */ }
  update({ showClicks });
}

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

function visible(element: Element): boolean {
  const rect = element.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0 && getComputedStyle(element).visibility !== 'hidden';
}

function labelOf(element: Element): string {
  return [element.textContent, element.getAttribute('aria-label'), element.getAttribute('title'),
    element.getAttribute('placeholder')].filter(Boolean).join(' ').replace(/\s+/g, ' ').trim();
}

/**
 * מוצא רכיב בדף: לפי בורר (מתחיל ב-# . [ או css:), או לפי הטקסט שעליו / התווית / הכותרת שלו.
 * התאמה מדויקת קודמת להתאמה חלקית; רכיב שבתוך חלון העוזר עצמו לא נבחר.
 */
export function findTarget(target: string, root: ParentNode = document): HTMLElement | null {
  const query = target.trim();
  if (!query) return null;
  if (/^(css:|[#.[])/.test(query)) {
    try {
      const found = root.querySelector(query.replace(/^css:/, ''));
      return found instanceof HTMLElement ? found : null;
    } catch { return null; }
  }
  const candidates = Array.from(root.querySelectorAll<HTMLElement>(
    'button, a, [role="button"], [role="tab"], [role="option"], [role="menuitem"], [role="checkbox"], [role="switch"], label, input, textarea, select, summary',
  )).filter((element) => visible(element) && !element.closest('[data-live-assistant]'));
  const exact = candidates.find((element) => (element.textContent || '').replace(/\s+/g, ' ').trim() === query
    || element.getAttribute('aria-label') === query);
  return exact || candidates.find((element) => labelOf(element).includes(query)) || null;
}

// ── הסימון על המסך: מסגרת, סמן עכבר וכיתוב ──
let overlay: { frame: HTMLDivElement; cursor: HTMLDivElement; bubble: HTMLDivElement } | null = null;

function ensureOverlay() {
  if (overlay && document.body.contains(overlay.frame)) return overlay;
  const layer = (style: string) => {
    const element = document.createElement('div');
    element.setAttribute('data-live-assistant', 'overlay');
    element.style.cssText = `position:fixed;pointer-events:none;z-index:2147483646;${style}`;
    document.body.appendChild(element);
    return element;
  };
  const frame = layer('border:3px solid #f59e0b;border-radius:10px;box-shadow:0 0 0 4px rgba(245,158,11,.25);transition:all .35s ease;opacity:0');
  const cursor = layer('width:26px;height:26px;transition:left .6s ease, top .6s ease, transform .15s;left:50vw;top:50vh;opacity:0');
  cursor.innerHTML = '<svg viewBox="0 0 24 24" width="26" height="26"><path d="M3 2l7 19 2.6-7.4L20 11z" fill="#111827" stroke="#fff" stroke-width="1.5"/></svg>';
  const bubble = layer('max-width:320px;padding:6px 10px;border-radius:8px;background:#111827;color:#fff;font-size:13px;direction:rtl;transition:opacity .25s;opacity:0');
  overlay = { frame, cursor, bubble };
  return overlay;
}

/** אירוע לחלון העוזר: איפה הרכיב המסומן, כדי שיזוז הצידה אם הוא מסתיר אותו. */
export const TARGET_EVENT = 'live-assistant-target';

let following = 0;

/** הסימון עוקב אחרי הרכיב בזמן שהדף גולל, עד שמבטלים אותו. */
function follow(element: HTMLElement, caption: string) {
  const id = ++following;
  const tick = () => {
    if (id !== following || !element.isConnected) return;
    placeMark(element, caption);
    setTimeout(tick, 90);
  };
  tick();
}

function showMark(element: HTMLElement | null, caption: string) {
  following += 1;
  if (element) {
    window.dispatchEvent(new CustomEvent(TARGET_EVENT, { detail: element.getBoundingClientRect() }));
    follow(element, caption);
    return;
  }
  placeMark(null, caption);
}

function placeMark(element: HTMLElement | null, caption: string) {
  const { frame, cursor, bubble } = ensureOverlay();
  bubble.textContent = caption;
  bubble.style.opacity = caption ? '1' : '0';
  if (!element) {
    frame.style.opacity = '0';
    bubble.style.left = '50%';
    bubble.style.top = 'auto';
    bubble.style.bottom = '24px';
    bubble.style.transform = 'translateX(-50%)';
    return;
  }
  const rect = element.getBoundingClientRect();
  Object.assign(frame.style, { left: `${rect.left - 6}px`, top: `${rect.top - 6}px`, width: `${rect.width + 12}px`, height: `${rect.height + 12}px`, opacity: '1' });
  Object.assign(cursor.style, { left: `${rect.left + rect.width / 2}px`, top: `${rect.top + rect.height / 2}px`, opacity: '1' });
  const above = rect.top > 60;
  Object.assign(bubble.style, {
    left: `${Math.max(8, Math.min(window.innerWidth - 330, rect.left))}px`,
    top: above ? `${rect.top - 44}px` : `${rect.bottom + 12}px`, bottom: 'auto', transform: 'none',
  });
}

export function clearMark() {
  following += 1;
  if (!overlay) return;
  overlay.frame.style.opacity = '0';
  overlay.bubble.style.opacity = '0';
}

function logStep(text: string) {
  void fetchLocalServer(`${getServerUrl()}/assistant/reply`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text, step: true }),
  }).catch(() => { /* היומן לא זמין — ההדגמה ממשיכה */ });
}

export interface StepResult { ok: boolean; paused?: boolean; error?: string; label?: string }

/** הצעד המשותף: בודק עצירה, מוצא, גולל, מסמן וממתין — ואז מבצע. */
async function step(target: string, caption: string, act: (element: HTMLElement) => void | Promise<void>): Promise<StepResult> {
  if (state.paused) return { ok: false, paused: true };
  const element = findTarget(target);
  if (!element) return { ok: false, error: `לא נמצא בדף: ${target}` };
  element.scrollIntoView({ block: 'center', behavior: 'smooth' });
  await wait(450);
  const text = caption || `לוחץ על "${labelOf(element).slice(0, 40)}"`;
  update({ caption: text });
  logStep(text);
  if (state.showClicks) {
    showMark(element, text);
    await wait(HIGHLIGHT_MS);
  }
  if (state.paused) {           // נלחץ "עצור" בזמן הסימון: לא מבצעים
    clearMark();
    return { ok: false, paused: true };
  }
  if (state.showClicks && overlay) overlay.cursor.style.transform = 'scale(.8)';
  await act(element);
  await wait(150);
  if (overlay) overlay.cursor.style.transform = 'none';
  setTimeout(clearMark, 700);
  return { ok: true, label: labelOf(element).slice(0, 80) };
}

export const liveAssistant = {
  /** לחיצה על כפתור, לשונית, קישור וכדומה. */
  click: (target: string, caption = '') => step(target, caption, (element) => { element.click(); }),
  /** הקלדה לתיבת טקסט (גם כזו שהאתר מנהל בעצמו). */
  type: (target: string, text: string, caption = '') => step(target, caption || `מקליד: ${text.slice(0, 30)}`, (element) => {
    const input = element as HTMLInputElement | HTMLTextAreaElement;
    input.focus();
    const proto = element instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value')?.set?.call(input, text);
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
  }),
  /** רק להצביע ולהסביר, בלי ללחוץ. */
  show: async (target: string, caption: string): Promise<StepResult> => {
    if (state.paused) return { ok: false, paused: true };
    const element = findTarget(target);
    if (!element) return { ok: false, error: `לא נמצא בדף: ${target}` };
    element.scrollIntoView({ block: 'center', behavior: 'smooth' });
    await wait(350);
    update({ caption });
    logStep(caption);
    showMark(element, caption);
    return { ok: true, label: labelOf(element).slice(0, 80) };
  },
  /** כיתוב בתחתית המסך, בלי רכיב. */
  say: (caption: string) => { update({ caption }); showMark(null, caption); },
  clear: () => { update({ caption: '' }); clearMark(); },
  state: () => ({ paused: state.paused, showClicks: state.showClicks }),
};

declare global {
  interface Window { __assistant?: typeof liveAssistant }
}

/** חושף את הכלי לקלוד — רק באתר שרץ במחשב הזה. */
export function installLiveAssistant() {
  if (typeof window !== 'undefined') window.__assistant = liveAssistant;
}

export function isLocalSite(hostname = typeof window !== 'undefined' ? window.location.hostname : ''): boolean {
  return hostname === 'localhost' || hostname === '127.0.0.1' || hostname === '[::1]';
}
