/**
 * מצב סימון לקלוד (04.12.2026): זיהוי הרכיב שסומן, תיאורו, והסיכום שנשלח לקלוד.
 * ראה src/components/AnnotationLayer.tsx.
 */
export interface ElementInfo {
  tag: string;
  role: string;
  label: string;
  selector: string;
}

export interface Mark extends ElementInfo {
  n: number;
  note: string;
  element: Element;
}

export interface Stroke { points: Array<[number, number]>; near: string }

const OWN = '[data-annotation],[data-live-assistant]';
const MEANINGFUL = 'button,a,input,textarea,select,label,[role],h1,h2,h3,h4,h5,h6,p,li,td,th,img,summary,[data-testid]';

/** הרכיב שמתחת לנקודה — לא השכבה שלנו ולא חלון העוזר; עולה לרכיב בעל משמעות (כפתור, כותרת…). */
export function elementAt(x: number, y: number, root: Document = document): Element | null {
  const hit = root.elementsFromPoint(x, y).find((element) => !element.closest(OWN));
  if (!hit) return null;
  return hit.closest(MEANINGFUL) || hit;
}

/** בורר קצר שמזהה את הרכיב בדף (מזהה, או שרשרת של עד 4 רמות). */
export function cssPath(element: Element): string {
  const parts: string[] = [];
  let current: Element | null = element;
  while (current && current !== document.body && parts.length < 4) {
    if (current.id) { parts.unshift(`#${CSS.escape(current.id)}`); break; }
    const testid = current.getAttribute('data-testid');
    if (testid) { parts.unshift(`[data-testid="${testid}"]`); break; }
    const tag = current.tagName.toLowerCase();
    const siblings = current.parentElement ? Array.from(current.parentElement.children).filter((c) => c.tagName === current!.tagName) : [];
    parts.unshift(siblings.length > 1 ? `${tag}:nth-of-type(${siblings.indexOf(current) + 1})` : tag);
    current = current.parentElement;
  }
  return parts.join(' > ');
}

export function describe(element: Element): ElementInfo {
  const text = ((element as HTMLElement).innerText || element.textContent || '').replace(/\s+/g, ' ').trim();
  const label = [element.getAttribute('aria-label'), text, element.getAttribute('title'), element.getAttribute('placeholder')]
    .find((value) => value && value.trim()) || '';
  return {
    tag: element.tagName.toLowerCase(),
    role: element.getAttribute('role') || '',
    label: label.slice(0, 90),
    selector: cssPath(element),
  };
}

const TAG_NAMES: Record<string, string> = {
  button: 'כפתור', a: 'קישור', input: 'תיבה', textarea: 'תיבת טקסט', select: 'בחירה', label: 'תווית',
  h1: 'כותרת', h2: 'כותרת', h3: 'כותרת', h4: 'כותרת', p: 'פסקה', li: 'שורה ברשימה', td: 'תא', img: 'תמונה',
};

export function summarize(page: string, marks: Array<Pick<Mark, 'n' | 'tag' | 'label' | 'note'>>, strokes: Stroke[], note: string): string {
  const lines = [`סימון מהמסך — עמוד ${page}`];
  for (const mark of marks) {
    lines.push(`${mark.n}. ${TAG_NAMES[mark.tag] || 'רכיב'} "${mark.label || '(בלי טקסט)'}"${mark.note ? ` — ${mark.note}` : ''}`);
  }
  if (strokes.length) {
    const near = Array.from(new Set(strokes.map((stroke) => stroke.near).filter(Boolean))).slice(0, 6);
    lines.push(`ציור: ${strokes.length} ${strokes.length === 1 ? 'קו' : 'קווים'}${near.length ? ` — ליד: ${near.map((n) => `"${n}"`).join(', ')}` : ''}`);
  }
  if (note.trim()) lines.push(`הערה: ${note.trim()}`);
  return lines.join('\n');
}

