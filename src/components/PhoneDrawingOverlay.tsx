/**
 * ציור שהגיע מהטלפון (לוח הציור, 04.12.2026): מוצג על המסך במחשב מעל האתר, באותו מקום שבו צויר
 * על התמונה. נשאר עד שסוגרים — כדי שקלוד יצלם ויראה אותו.
 */
import { useEffect, useState } from 'react';
import { X } from 'lucide-react';

export interface PhoneStroke { points: Array<[number, number]>; color: string; width: number }
export interface PhoneText { x: number; y: number; text: string; color: string }

export interface PhoneDrawing {
  id: number;
  /** קווים ומילים בנקודות של הדף (כבר כולל את הגלילה שהייתה בזמן הצילום). */
  strokes: PhoneStroke[];
  texts: PhoneText[];
  note: string;
}

export function PhoneDrawingOverlay({ drawing, onClose }: { drawing: PhoneDrawing; onClose: () => void }) {
  const [, setTick] = useState(0);
  useEffect(() => {
    let frame = 0;
    const redraw = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(() => setTick((n) => n + 1)); };
    window.addEventListener('scroll', redraw, true);
    window.addEventListener('resize', redraw);
    return () => { window.removeEventListener('scroll', redraw, true); window.removeEventListener('resize', redraw); cancelAnimationFrame(frame); };
  }, []);

  const path = (points: Array<[number, number]>) =>
    points.map(([x, y], i) => `${i ? 'L' : 'M'}${x - window.scrollX},${y - window.scrollY}`).join(' ');

  return (
    <div data-phone-drawing="overlay">
      <svg className="fixed inset-0 z-[54] h-full w-full" style={{ pointerEvents: 'none' }}>
        {drawing.strokes.map((stroke, i) => (
          <path key={i} d={path(stroke.points)} fill="none" stroke={stroke.color} strokeWidth={stroke.width}
            strokeLinecap="round" strokeLinejoin="round" opacity={0.9} />
        ))}
        {drawing.texts.map((word, i) => (
          <text key={`t${i}`} x={word.x - window.scrollX} y={word.y - window.scrollY} textAnchor="end" direction="rtl"
            fontSize={22} fontWeight={700} fill={word.color} stroke="#fff" strokeWidth={4} paintOrder="stroke">{word.text}</text>
        ))}
      </svg>
      <div dir="rtl" className="fixed bottom-4 left-1/2 z-[61] flex max-w-[calc(100vw-2rem)] -translate-x-1/2 items-center gap-2 rounded-xl bg-violet-700 px-3 py-2 text-sm text-white shadow-2xl">
        <span className="font-semibold">ציור מהטלפון</span>
        {drawing.note && <span className="truncate opacity-90">— {drawing.note}</span>}
        <button type="button" onClick={onClose} aria-label="סגור את הציור מהטלפון" className="rounded p-0.5 hover:bg-white/20">
          <X className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}
