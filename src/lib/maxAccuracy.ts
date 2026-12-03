/** "דיוק מרבי": בחירת שני המנועים הנוספים לעדים (03.12.2026). */
const PRECISE = 'ivrit-ai/whisper-large-v3-ct2';
const FAST = 'ivrit-ai/whisper-large-v3-turbo-ct2';

/** שני מנועים לעדים, שונים מהמנוע שתמלל את הטקסט הנוכחי. */
export function pickWitnessModels(currentEngine: string | null | undefined, trained: string[]): string[] {
  const current = currentEngine || '';
  const pool = [PRECISE, ...trained, FAST];
  const chosen: string[] = [];
  for (const model of pool) {
    if (chosen.length === 2) break;
    if (current.includes(model) || chosen.includes(model)) continue;
    chosen.push(model);
  }
  return chosen;
}
