/**
 * צילום של מה שרואים עכשיו באתר (04.12.2026) — בשביל לוח הציור בטלפון. בלי חלון העוזר ובלי
 * שכבות הסימון. בקנה מידה 1, כך שנקודה בתמונה = נקודה במסך (בפיקסלים של הדף).
 */
import { domToCanvas } from 'modern-screenshot';

export interface ScreenShot {
  image: string;
  width: number;
  height: number;
  page: string;
  scroll: { x: number; y: number };
}

const OWN = '[data-live-assistant],[data-annotation],[data-phone-drawing]';

export async function captureViewport(): Promise<ScreenShot> {
  const width = window.innerWidth;
  const height = window.innerHeight;
  const scroll = { x: Math.round(window.scrollX), y: Math.round(window.scrollY) };
  const full = await domToCanvas(document.body, {
    scale: 1,
    backgroundColor: getComputedStyle(document.body).backgroundColor || '#ffffff',
    // בלי חלון העוזר ושכבות הסימון, ובלי טקסט "צריך להפעיל קוד בדפדפן" (noscript) שהופיע בצילום
    filter: (node) => !(node instanceof Element && (node.matches(OWN) || node.tagName === 'NOSCRIPT')),
  });
  // רק החלק שרואים עכשיו
  const view = document.createElement('canvas');
  view.width = width;
  view.height = height;
  const context = view.getContext('2d');
  if (!context) throw new Error('לא ניתן לצלם');
  context.fillStyle = '#ffffff';
  context.fillRect(0, 0, width, height);
  context.drawImage(full, scroll.x, scroll.y, width, height, 0, 0, width, height);
  return { image: view.toDataURL('image/jpeg', 0.78), width, height, page: window.location.pathname, scroll };
}
