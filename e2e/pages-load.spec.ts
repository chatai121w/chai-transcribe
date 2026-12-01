import type { Locator, Page } from '@playwright/test';
import { test, expect, mockSupabase, injectAuthSession, mockLocalServer } from './helpers';

/**
 * בדיקת עלייה של כל הדפים הראשיים.
 *
 * ב-1.12.2026 דף העורך קרס אצל המשתמש למסך "שגיאה קריטית", כי קובץ מקור
 * נשמר באמצע עריכה. אף בדיקה לא תפסה את זה. כאן כל דף ראשי נפתח פעם אחת,
 * ונבדק שהוא עולה עם תוכן אמיתי, בלי מסך הקריסה של האפליקציה, בלי שכבת
 * השגיאה של כלי הפיתוח ובלי שגיאה שלא נתפסה בדף.
 *
 * בסוף הקובץ יש בדיקה עצמית: היא שוברת דף אחד בכוונה (רק בתוך הדפדפן של
 * הבדיקה, בלי לגעת בקבצים) ומוודאת שהגלאי אכן מזהה את הקריסה.
 */

type PageCase = {
  /** שם הדף, לשם הבדיקה */
  name: string;
  path: string;
  /** התוכן שמעיד שהדף עצמו עלה (ולא רק המסגרת או דף ריק) */
  content: (page: Page) => Locator;
  /** דף שנפתח בלי משתמש מחובר */
  guest?: boolean;
};

const heading = (name: RegExp | string) => (page: Page) => page.getByRole('heading', { name }).first();
const text = (value: RegExp | string) => (page: Page) => page.getByText(value).first();

const PAGES: PageCase[] = [
  { name: 'לוח הבית', path: '/', content: text('תמלול חדש') },
  { name: 'לוח הבית בכתובת המלאה', path: '/dashboard', content: text('תמלול חדש') },
  { name: 'תמלול', path: '/transcribe', content: heading(/מערכת תמלול מתקדמת/) },
  { name: 'יוטיוב', path: '/youtube', content: text('בדוק קישור') },
  { name: 'התחברות', path: '/login', content: text('התחבר'), guest: true },
  { name: 'הגדרות', path: '/settings', content: text('הגדרות API') },
  { name: 'התקנת השרת המקומי', path: '/setup', content: text('התקנת שרת CUDA מקומי') },
  { name: 'עריכת טקסט', path: '/text-editor', content: heading('עריכת טקסט') },
  { name: 'תיקיות', path: '/folders', content: heading(/ניהול תיקיות/) },
  { name: 'סטודיו קול', path: '/voice-studio', content: text(/סביבת עבודה מתקדמת לשיפור איכות תמלול/) },
  { name: 'מעבדת אודסיטי', path: '/audacity-lab', content: heading(/אודסיטי לאב/) },
  { name: 'סטודיו יצירה', path: '/creation-studio', content: heading('סטודיו יצירה') },
  { name: 'זיהוי דוברים', path: '/diarization', content: heading('זיהוי דוברים') },
  { name: 'השוואות', path: '/compare', content: heading('השוואות') },
  // כתובות ישנות שמפנות ללשונית מסוימת בדף ההשוואות — כל לשונית טוענת רכיב אחר
  { name: 'השוואות – לשונית שיפור', path: '/benchmark', content: heading('השוואות') },
  { name: 'השוואות – לשונית דוברים', path: '/diarization/compare', content: heading('השוואות') },
  { name: 'השוואות – לשונית תמלולים', path: '/compare-report', content: heading('השוואות') },
  { name: 'ממיר וידאו ואודיו', path: '/video-to-mp3', content: heading(/מרכז אודיו/) },
  { name: 'מעבדת ניקוי קול', path: '/audio-clean', content: heading('מעבדת ניקוי קול') },
  { name: 'הרמוניקיה', path: '/harmonika', content: heading(/הרמוניקיה/) },
  { name: 'מקליט פגישות', path: '/meeting-recorder', content: heading('מקליט פגישות') },
  { name: 'לוח בקרת המערכת', path: '/system-dashboard', content: heading('לוח בקרה') },
  { name: 'מעבדת תמלול', path: '/transcription-lab', content: heading(/מעבדת תמלול מתקדמת/) },
  { name: 'מעבדת תמלול – לשון הקודש', path: '/lashon-kodesh', content: heading(/מעבדת תמלול מתקדמת/) },
  { name: 'מעבדת תמלול – כתובת האימון הישנה', path: '/asr-training', content: heading(/מעבדת תמלול מתקדמת/) },
  { name: 'מילון ולמידה אישית', path: '/personal-learning', content: heading(/מילון ולמידה אישית/) },
  { name: 'מילון – לשונית כללי לשון הקודש', path: '/loshon-kodesh-rules', content: heading(/מילון ולמידה אישית/) },
  { name: 'מרכז תרגום', path: '/translation', content: heading(/מרכז תרגום/) },
];

/*
  דפים שלא נבדקים כאן, ולמה:
  - /reset-password: נפתח רק מקישור במייל, עם אסימון שחזור אמיתי. בלעדיו הדף
    מפנה מיד הלאה, כך שאין מה לבדוק בו.
  - /voice-command-admin: פתוח רק למנהל, והוא מתחבר בזרם חי לשרת הפקודות
    הקוליות שרץ במחשב. בלי שניהם הדף מפנה מיד ללוח הבית.
  - דף "לא נמצא" (כל כתובת שאינה קיימת): כבר נבדק בבדיקות הניווט.
*/

const CRASH_TEXT = 'שגיאה קריטית';

type LoadResult = {
  contentVisible: boolean;
  crashScreen: boolean;
  devOverlay: boolean;
  pageErrors: string[];
};

/** מתחיל להאזין לשגיאות שלא נתפסו בדף. חייב לרוץ לפני הניווט. */
function collectPageErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.stack || error.message));
  return errors;
}

/**
 * פותח דף ומחכה שיגיע לאחד משלושה מצבים: התוכן שלו הופיע, מסך הקריסה
 * הופיע, או ששכבת השגיאה של כלי הפיתוח הופיעה. אין כאן המתנה קבועה —
 * ממתינים לתנאי, ומחזירים תמונת מצב שהבדיקה מחליטה לפיה.
 */
async function openAndInspect(page: Page, path: string, content: (page: Page) => Locator, errors: string[]): Promise<LoadResult> {
  const crash = page.getByText(CRASH_TEXT);
  const overlay = page.locator('vite-error-overlay');
  const pageContent = content(page);

  await page.goto(path);
  await expect(pageContent.or(crash).or(overlay).first()).toBeVisible({ timeout: 45_000 });

  // שתי תמונות מסך נוספות של הדפדפן: נותן לקריסה שקורית מיד אחרי ההצגה
  // הראשונה (למשל בתוך אפקט) הזדמנות להופיע, בלי המתנה קבועה בשניות.
  await page.evaluate(() => new Promise<void>((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));

  return {
    contentVisible: await pageContent.isVisible(),
    crashScreen: (await crash.count()) > 0,
    devOverlay: (await overlay.count()) > 0,
    pageErrors: [...errors],
  };
}

async function prepare(page: Page, guest = false) {
  await mockSupabase(page);
  await mockLocalServer(page);
  if (!guest) await injectAuthSession(page);
}

test.describe('כל הדפים הראשיים עולים בלי קריסה', () => {
  for (const pageCase of PAGES) {
    test(`הדף "${pageCase.name}" (${pageCase.path}) עולה`, async ({ page }) => {
      const errors = collectPageErrors(page);
      await prepare(page, pageCase.guest);

      const result = await openAndInspect(page, pageCase.path, pageCase.content, errors);

      expect(result.crashScreen, `מסך "${CRASH_TEXT}" הופיע בדף ${pageCase.path}`).toBe(false);
      expect(result.devOverlay, `שכבת השגיאה של כלי הפיתוח הופיעה בדף ${pageCase.path}`).toBe(false);
      expect(result.pageErrors, `שגיאה שלא נתפסה בדף ${pageCase.path}`).toEqual([]);
      expect(result.contentVisible, `התוכן של הדף ${pageCase.path} לא הופיע`).toBe(true);
    });
  }
});

test.describe('בדיקה עצמית של גלאי הקריסות', () => {
  test('דף שקובץ המקור שלו שבור מזוהה כקריסה', async ({ page }) => {
    const errors = collectPageErrors(page);
    await prepare(page);

    // מחליפים, בתוך הדפדפן של הבדיקה בלבד, את קובץ המקור של דף התיקיות
    // בקוד שזורק שגיאה — כמו קובץ שנשמר באמצע עריכה. שום קובץ אינו משתנה.
    let intercepted = false;
    await page.route(/\/src\/pages\/Folders\.tsx(\?.*)?$/, (route) => {
      intercepted = true;
      return route.fulfill({
        status: 200,
        contentType: 'application/javascript; charset=utf-8',
        body: 'export default function BrokenFolders() { throw new Error("קריסה מכוונת של בדיקה עצמית"); }\n',
      });
    });

    const result = await openAndInspect(page, '/folders', heading(/ניהול תיקיות/), errors);

    expect(intercepted, 'קובץ המקור של הדף לא יורט — הבדיקה העצמית לא בדקה כלום').toBe(true);
    expect(result.contentVisible, 'הדף השבור הציג תוכן רגיל').toBe(false);
    expect(
      result.crashScreen || result.pageErrors.some((e) => e.includes('קריסה מכוונת')),
      'הגלאי לא זיהה את הקריסה המכוונת',
    ).toBe(true);
    // הגלאי חייב להכשיל את הבדיקה הרגילה במצב כזה
    expect(result.crashScreen).toBe(true);
  });
});
