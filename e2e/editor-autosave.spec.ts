import type { Page } from '@playwright/test';
import { test, expect, injectAuthSession, mockLocalServer, mockSupabase } from './helpers';

/*
  השמירה האוטומטית של העורך לענן.

  עד 29.11.2026 העורך שמר "גרסה ערוכה" שלוש שניות אחרי כל טעינה, גם כשלא נגעו
  בטקסט: כל פתיחה של תמלול סימנה אותו כנערך ושינתה את זמן העדכון שלו. ובכיוון
  ההפוך — עריכה שנעשתה פחות משלוש שניות לפני מעבר למסך אחר לא נשמרה בענן כלל.
*/

const LATEST_TEXT = 'תמלול שני לבדיקת המערכת';

/** אוסף את כל הכתיבות של תמלולים לענן המדומה. */
async function captureTranscriptWrites(page: Page): Promise<string[]> {
  const writes: string[] = [];
  page.on('request', (request) => {
    if (request.method() !== 'GET' && request.url().includes('/rest/v1/transcripts')) {
      writes.push(request.postData() || '');
    }
  });
  return writes;
}

const savedEditedText = (writes: string[]) => writes.filter((body) => body.includes('"edited_text"'));

test.describe('עורך טקסט - שמירה אוטומטית לענן', () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => {
      // עריכה חופשית: העורך הוא משטח כתיבה רגיל
      localStorage.setItem('sync_mirror_precise_align', '0');
      // בלי סנכרון רקע, כדי שכל כתיבה לענן בבדיקה תהיה של העורך בלבד
      sessionStorage.setItem('__sync_last_at__', String(Date.now() + 3_600_000));
    });
    await mockSupabase(page);
    await injectAuthSession(page);
    await mockLocalServer(page);
  });

  test('פתיחת תמלול בלי לגעת בו אינה שומרת כלום לענן', async ({ page }) => {
    const writes = await captureTranscriptWrites(page);
    await page.goto('/text-editor');
    const editor = page.locator('[contenteditable="true"]').first();
    await expect(editor).toContainText(LATEST_TEXT, { timeout: 30_000 });

    // השמירה האוטומטית מחכה שלוש שניות; מחכים כפול
    await page.waitForTimeout(6500);
    expect(savedEditedText(writes), 'התמלול נשמר כ"נערך" אף שלא נגעו בו').toEqual([]);
  });

  test('אחרי הקלדה, הטקסט נשמר לענן פעם אחת', async ({ page }) => {
    const writes = await captureTranscriptWrites(page);
    await page.goto('/text-editor');
    const editor = page.locator('[contenteditable="true"]').first();
    await expect(editor).toContainText(LATEST_TEXT, { timeout: 30_000 });

    await editor.click();
    await page.keyboard.press('Control+End');
    await page.keyboard.insertText(' תוספת שהוקלדה');
    await expect.poll(() => savedEditedText(writes).some((body) => body.includes('תוספת שהוקלדה')), { timeout: 15_000 }).toBe(true);

    // אחרי שהשינוי נשמר, אין שמירות חוזרות של אותו טקסט
    const saved = savedEditedText(writes).length;
    await page.waitForTimeout(5000);
    expect(savedEditedText(writes).length).toBe(saved);
  });

  test('עריכה ואחריה מעבר מיידי למסך אחר — העריכה נשמרת לענן', async ({ page }) => {
    const writes = await captureTranscriptWrites(page);
    await page.goto('/text-editor');
    const editor = page.locator('[contenteditable="true"]').first();
    await expect(editor).toContainText(LATEST_TEXT, { timeout: 30_000 });
    await page.waitForTimeout(4000); // נותנים לשמירה של הטעינה (אם יש) לעבור

    await editor.click();
    await page.keyboard.press('Control+End');
    await page.keyboard.insertText(' עריכה רגע לפני יציאה');
    await expect(editor).toContainText('עריכה רגע לפני יציאה');

    // מעבר למסך אחר בתוך האתר, פחות משנייה אחרי ההקלדה
    await page.evaluate(() => {
      window.history.pushState({}, '', '/settings');
      window.dispatchEvent(new PopStateEvent('popstate'));
    });
    await expect(page).toHaveURL(/\/settings/);

    await expect.poll(
      () => savedEditedText(writes).some((body) => body.includes('עריכה רגע לפני יציאה')),
      { timeout: 10_000, message: 'העריכה האחרונה לא נשמרה לענן לפני המעבר' },
    ).toBe(true);
  });
});
