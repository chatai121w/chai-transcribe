import { defineConfig } from '@playwright/test';

/**
 * בדיקות דפדפן של דף השמיעה ("בדיקה בשמיעה"), מול שרת התמלול שבמחשב (פתחה 3000).
 * נפרד מהבדיקות של האתר: לא מפעיל את שרת האתר, ועובד רק על תיקיית בדיקה מלאכותית
 * (benchmark_private/auto-test-listen) — אף פעם לא על שיעור אמיתי.
 *
 *   npx playwright test -c playwright.listen.config.ts
 */
export default defineConfig({
  testDir: './e2e-listen',
  outputDir: 'test-results-listen',
  workers: 1,                       // כל הבדיקות כותבות לאותה תיקיית בדיקה
  timeout: 120_000,                 // השרת עסוק לפעמים בחישוב ברקע; שמירה לקובץ יכולה להתעכב
  expect: { timeout: 8_000 },
  reporter: [['list']],
  // הדפדפן שכבר מותקן במחשב (אדג'), כדי לא להוריד דפדפן נוסף לכונן
  use: { baseURL: 'http://127.0.0.1:3000', locale: 'he-IL', viewport: { width: 1400, height: 900 }, channel: 'msedge' },
});
