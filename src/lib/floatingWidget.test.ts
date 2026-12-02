/**
 * בדיקות לחישובי החלונית הצפה: מצבים, מיקום בתוך המסך, וההבחנה בין לחיצה לגרירה.
 */
import { describe, expect, it } from 'vitest';
import {
  CIRCLE_SIZE, EDGE_MARGIN, avoidOverlap, clampToViewport, defaultCirclePosition, isDrag,
  normalizeFloatingState, parseSavedPosition,
} from './floatingWidget';

const SCREEN = { width: 1200, height: 800 };
const CIRCLE = { width: CIRCLE_SIZE, height: CIRCLE_SIZE };

describe('מצבי החלונית', () => {
  it('מי שלא שמר דבר רואה אותה פתוחה', () => {
    expect(normalizeFloatingState(null)).toBe('expanded');
  });

  it('שני המצבים הישנים, "שורה" ו"מוסתר", הופכים לעיגול ולא נעלמים', () => {
    expect(normalizeFloatingState('collapsed')).toBe('minimized');
    expect(normalizeFloatingState('hidden')).toBe('minimized');
    expect(normalizeFloatingState('minimized')).toBe('minimized');
    expect(normalizeFloatingState('expanded')).toBe('expanded');
  });
});

describe('מיקום בתוך המסך', () => {
  it('מיקום תקין נשאר כמו שהוא', () => {
    expect(clampToViewport({ x: 300, y: 200 }, CIRCLE, SCREEN)).toEqual({ x: 300, y: 200 });
  });

  it('גרירה אל מחוץ למסך נעצרת בקצה, מכל צד', () => {
    expect(clampToViewport({ x: -500, y: -500 }, CIRCLE, SCREEN)).toEqual({ x: EDGE_MARGIN, y: EDGE_MARGIN });
    expect(clampToViewport({ x: 5000, y: 5000 }, CIRCLE, SCREEN)).toEqual({
      x: SCREEN.width - CIRCLE_SIZE - EDGE_MARGIN,
      y: SCREEN.height - CIRCLE_SIZE - EDGE_MARGIN,
    });
  });

  it('חלונית פתוחה שנפתחת מעיגול בתחתית המסך זזה מעלה כדי להיכנס כולה', () => {
    const panel = { width: 360, height: 420 };
    const opened = clampToViewport({ x: 16, y: 740 }, panel, SCREEN);
    expect(opened.y + panel.height).toBeLessThanOrEqual(SCREEN.height - EDGE_MARGIN);
  });

  it('מסך קטן מהחלונית אינו נותן מיקום שלילי', () => {
    const placed = clampToViewport({ x: 100, y: 100 }, { width: 900, height: 900 }, { width: 400, height: 300 });
    expect(placed).toEqual({ x: EDGE_MARGIN, y: EDGE_MARGIN });
  });

  it('המיקום ההתחלתי של העיגול בתוך המסך ומעל הכפתורים שבפינה', () => {
    const start = defaultCirclePosition(SCREEN);
    expect(start.x).toBeGreaterThanOrEqual(EDGE_MARGIN);
    expect(start.y + CIRCLE_SIZE).toBeLessThan(SCREEN.height - 150);     // שלושת הכפתורים שבפינה תופסים כ-190 נקודות
    expect(defaultCirclePosition({ width: 320, height: 200 }).y).toBeGreaterThanOrEqual(EDGE_MARGIN);
  });
});

describe('לחיצה מול גרירה', () => {
  it('רעד קטן של העכבר הוא לחיצה', () => {
    expect(isDrag({ x: 100, y: 100 }, { x: 103, y: 98 })).toBe(false);
  });

  it('תזוזה ממשית לכל כיוון היא גרירה', () => {
    expect(isDrag({ x: 100, y: 100 }, { x: 110, y: 100 })).toBe(true);
    expect(isDrag({ x: 100, y: 100 }, { x: 100, y: 90 })).toBe(true);
  });
});

describe('מיקום שמור', () => {
  it('מיקום תקין נקרא', () => {
    expect(parseSavedPosition('{"x":40,"y":60}')).toEqual({ x: 40, y: 60 });
  });

  it('ערך חסר, פגום או לא מספרי מוחזר כ"אין", והחלונית חוזרת למיקום ההתחלתי', () => {
    for (const bad of [null, '', 'לא מספר', '{"x":"a","y":1}', '{"x":1}', '{"x":null,"y":2}']) {
      expect(parseSavedPosition(bad)).toBeNull();
    }
  });
});

describe('שני כפתורים צפים אינם מכסים זה את זה', () => {
  const other = { x: 21, y: 102, width: 40, height: 40 };
  it('עיגול שנגרר על הכפתור יורד אל מתחתיו, ומי שרחוק נשאר במקומו', () => {
    expect(avoidOverlap({ x: 18, y: 95 }, CIRCLE, other, SCREEN)).toEqual({ x: 18, y: 142 + EDGE_MARGIN });
    expect(avoidOverlap({ x: 300, y: 95 }, CIRCLE, other, SCREEN)).toEqual({ x: 300, y: 95 });
    expect(avoidOverlap({ x: 18, y: 95 }, CIRCLE, null, SCREEN)).toEqual({ x: 18, y: 95 });
  });
  it('כשאין מקום למטה הוא עולה אל מעליו', () => {
    const low = { ...other, y: SCREEN.height - 48 };
    const placed = avoidOverlap({ x: 18, y: SCREEN.height - 60 }, CIRCLE, low, SCREEN);
    expect(placed.y + CIRCLE_SIZE).toBeLessThanOrEqual(low.y);
  });
});
