/**
 * חלונית צפה שמתמזערת לעיגול: המצבים, המיקום והגרירה.
 *
 * החלונית "תמלולים בתהליך" הייתה נעולה לצד שמאל של המסך, וכשמיזערו אותה נשארה
 * שורה שלמה שכיסתה את התוכן. עכשיו יש לה שני מצבים בלבד — פתוחה, או עיגול — ואת
 * שניהם אפשר לגרור לכל מקום במסך. המיקום נשמר בין ביקורים.
 *
 * כאן נמצא רק החישוב, בלי תצוגה, כדי שאפשר יהיה לבדוק אותו.
 */

export type FloatingState = "expanded" | "minimized";

export interface Point { x: number; y: number }
export interface Size { width: number; height: number }

/** קוטר העיגול הממוזער, בנקודות מסך. */
export const CIRCLE_SIZE = 48;
/** מרווח מינימלי מקצה המסך. */
export const EDGE_MARGIN = 8;
/** תזוזה קטנה מזה נחשבת לחיצה ולא גרירה. */
export const DRAG_THRESHOLD = 5;

/**
 * המצב שנשמר בעבר יכול להיות אחד משלושה: פתוח, "שורה", או "מוסתר". שני האחרונים
 * בוטלו, ושניהם הופכים לעיגול — כך מי ששמר מצב ישן לא יישאר עם חלונית שנעלמה.
 */
export function normalizeFloatingState(saved: string | null | undefined): FloatingState {
  return saved === "expanded" ? "expanded" : saved ? "minimized" : "expanded";
}

/** מחזיר מיקום שבו כל הרכיב נמצא בתוך המסך. */
export function clampToViewport(point: Point, size: Size, viewport: Size): Point {
  const maxX = Math.max(EDGE_MARGIN, viewport.width - size.width - EDGE_MARGIN);
  const maxY = Math.max(EDGE_MARGIN, viewport.height - size.height - EDGE_MARGIN);
  return {
    x: Math.min(maxX, Math.max(EDGE_MARGIN, Math.round(point.x))),
    y: Math.min(maxY, Math.max(EDGE_MARGIN, Math.round(point.y))),
  };
}

/** מזיז את הרכיב אל מתחת לרכיב אחר שהוא מכסה, ואם אין מקום למטה - אל מעליו. */
export function avoidOverlap(point: Point, size: Size, other: (Point & Size) | null, viewport: Size): Point {
  if (!other) return point;
  const apart = (p: Point) => p.x >= other.x + other.width || other.x >= p.x + size.width
    || p.y >= other.y + other.height || other.y >= p.y + size.height;
  if (apart(point)) return point;
  const below = clampToViewport({ x: point.x, y: other.y + other.height + EDGE_MARGIN }, size, viewport);
  return apart(below) ? below : clampToViewport({ x: point.x, y: other.y - size.height - EDGE_MARGIN }, size, viewport);
}

/** האם התזוזה מאז הלחיצה גדולה מספיק כדי להיחשב גרירה. */
export function isDrag(start: Point, current: Point): boolean {
  return Math.abs(current.x - start.x) > DRAG_THRESHOLD || Math.abs(current.y - start.y) > DRAG_THRESHOLD;
}

/**
 * המיקום ההתחלתי של העיגול: בצד שמאל, מעל שאר הכפתורים הצפים שבפינה (מרכז
 * המשימות, חלון הפקודות, התקנה), כדי שלא יכסה אותם ולא יכוסה על ידם.
 */
export function defaultCirclePosition(viewport: Size): Point {
  return clampToViewport({ x: 16, y: viewport.height - CIRCLE_SIZE - 212 }, { width: CIRCLE_SIZE, height: CIRCLE_SIZE }, viewport);
}

/** קורא מיקום שמור. מחזיר null כשאין, או כשהשמור אינו שני מספרים תקינים. */
export function parseSavedPosition(raw: string | null | undefined): Point | null {
  if (!raw) return null;
  try {
    const value = JSON.parse(raw) as Partial<Point>;
    if (typeof value?.x === "number" && typeof value?.y === "number"
        && Number.isFinite(value.x) && Number.isFinite(value.y)) {
      return { x: value.x, y: value.y };
    }
  } catch { /* ערך שמור פגום: מתעלמים */ }
  return null;
}
