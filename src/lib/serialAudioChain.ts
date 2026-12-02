/**
 * חיבור מודולי עיבוד בטור: כל מודול מחליף את הקטע שלו בשרשרת.
 *
 * עד 02.12.2026 כל מודול בנגן התחבר מהצליל ישר אל הרמקול, לצד המסלול הרגיל. לכן הצליל
 * המקורי המשיך להתנגן יחד עם העותק המעובד: הרעש לא הוסר, והעוצמה עלתה.
 */
export interface AudioSlot {
  /** בונה את המודול בין שתי הנקודות, ורק אחרי שהוא מוכן מנתק את המעבר הישיר. */
  fill<T>(create: (input: AudioNode, output: AudioNode) => T | Promise<T>): Promise<T>;
}

export function createSerialSlots(ctx: BaseAudioContext, input: AudioNode, output: AudioNode, count: number): AudioSlot[] {
  let from = input;
  const slots = Array.from({ length: count }, (): AudioSlot => {
    const start = from;
    const bypass = ctx.createGain();
    const end = ctx.createGain();
    start.connect(bypass);
    bypass.connect(end);
    from = end;
    let filled: Promise<unknown> | null = null;
    return {
      // שתי בקשות קרובות (עצירה וניגון מהירים) מקבלות אותו מודול, ולא שניים זה לצד זה
      fill<T>(create: (input: AudioNode, output: AudioNode) => T | Promise<T>) {
        filled ??= (async () => {
          const module = await create(start, end);
          bypass.disconnect();
          return module;
        })();
        return filled as Promise<T>;
      },
    };
  });
  from.connect(output);
  return slots;
}
