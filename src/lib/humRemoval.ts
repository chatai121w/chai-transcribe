/**
 * הסרת זמזום חשמל: חיתוך צר בתדר הרשת ובכפולות שלו, וזיהוי אוטומטי של התדר.
 *
 * עד 02.12.2026 היו בנגן שתי הסרות זמזום. אחת ישבה בשרשרת הצליל אבל חתכה תדר אחד בלבד
 * ונבחרה ביד; השנייה זיהתה לבד וחתכה גם כפולות, אבל התנגנה לצד הצליל המקורי ולא במקומו,
 * ולכן הזמזום נשאר. כאן יש אחת, בתוך השרשרת, גם בהשמעה וגם בקובץ המופק.
 */
import { applyHumNotchOff, HUM_NOTCH_Q } from './audioExport';

export const MAX_HUM_HARMONICS = 6;

/** הפרדה של כ-3 מחזורים. ברזולוציה נמוכה יותר אזור "רעש הרקע" כולל את הזמזום עצמו. */
export const HUM_FFT_SIZE = 16384;

/** שרשרת חוליות חיתוך, כולן כבויות. מחברים אל הראשונה ומהאחרונה. */
export function createHumNotches(ctx: BaseAudioContext): BiquadFilterNode[] {
  const notches = Array.from({ length: MAX_HUM_HARMONICS }, () => {
    const notch = ctx.createBiquadFilter();
    notch.type = 'notch';
    return notch;
  });
  notches.forEach((notch, i) => {
    applyHumNotchOff(notch);
    if (i > 0) notches[i - 1].connect(notch);
  });
  return notches;
}

/** מכוון את החוליות. תדר ריק מכבה את כולן. */
export function setHumNotches(notches: BiquadFilterNode[], frequency: number | null, harmonics: number): void {
  notches.forEach((notch, i) => {
    if (frequency === null || i >= harmonics) {
      applyHumNotchOff(notch);
      return;
    }
    notch.frequency.value = frequency * (i + 1);
    // הכפולות קרובות יותר לדיבור, ולכן החיתוך בהן צר יותר
    notch.Q.value = i === 0 ? HUM_NOTCH_Q : 25 + i * 5;
  });
}

/** מזהה זמזום של 50 או 60 לפי עוצמות (בדציבלים) מהמנתח. מחזיר null כשאין זמזום ברור. */
export function detectHum(levels: Float32Array, sampleRate: number): 50 | 60 | null {
  const binWidth = sampleRate / (levels.length * 2);
  const energyAt = (freq: number) => {
    const bin = Math.round(freq / binWidth);
    let sum = 0;
    for (let i = Math.max(0, bin - 2); i <= Math.min(levels.length - 1, bin + 2); i++) sum += 10 ** (levels[i] / 10);
    return sum;
  };
  const energy50 = energyAt(50) + energyAt(100) + energyAt(150);
  const energy60 = energyAt(60) + energyAt(120) + energyAt(180);
  // בין תדרי הזמזום, בלי לגעת בהם
  const floor = energyAt(75) + energyAt(85) + energyAt(135);
  if (energy50 > floor * 3 && energy50 > energy60) return 50;
  if (energy60 > floor * 3 && energy60 > energy50) return 60;
  return null;
}
