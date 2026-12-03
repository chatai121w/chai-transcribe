/**
 * הנוסחים של תיקון שיעור תורה שבאתר חייבים להיות זהים לנוסחים שנמדדו.
 *
 * הנוסח שנמדד נשמר בקובץ בתיקיית הכלים, והאתר מחזיק העתק שלו בתוך הקוד. בלי הבדיקה
 * הזאת, שינוי קטן באחד מהם היה גורם לאתר לשלוח נוסח שאף אחד לא מדד.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { ACTION_PROMPTS } from './prompts';

// סימני סוף השורה תלויים במערכת ההפעלה ובגיט, ואינם חלק מהנוסח
const measured = (name: string) => readFileSync(resolve(process.cwd(), 'scripts', 'prompts', name), 'utf-8').replace(/\r\n/g, '\n').trim();

describe('הנוסחים שבאתר זהים לנוסחים שנמדדו', () => {
  it('תיקון שיעור תורה', () => {
    expect(ACTION_PROMPTS.fix_torah_lesson.trim()).toBe(measured('_נוסח_לאתר.txt'));
  });

  it('תיקון שיעור תורה עם שני תמלולים נוספים', () => {
    expect(ACTION_PROMPTS.fix_torah_lesson_witness3.trim()).toBe(measured('_נוסח_לאתר_שלושה_עדים.txt'));
  });

  it('תיקון שיעור תורה עם תמלול שני', () => {
    expect(ACTION_PROMPTS.fix_torah_lesson_witness.trim()).toBe(measured('_נוסח_לאתר_שני_עדים.txt'));
  });
});
