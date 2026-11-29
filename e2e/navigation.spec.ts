import { test, expect, mockSupabase, injectAuthSession, mockLocalServer } from './helpers';

test.describe('ניווט וראוטינג', () => {
  test.beforeEach(async ({ page }) => {
    await mockSupabase(page);
    await mockLocalServer(page);
  });

  test('עמוד הבית נטען עם כותרת נכונה', async ({ page }) => {
    await page.goto('/');
    await expect(page).toHaveTitle(/מערכת תמלול מתקדמת/);
  });

  test('ניווט לדף תמלול', async ({ page }) => {
    await injectAuthSession(page);
    await page.goto('/transcribe');
    await expect(page).toHaveURL(/\/transcribe/, { timeout: 30000 });
    await expect(page.getByText(/מערכת תמלול מתקדמת|העלה קובץ|תמלול/i).first()).toBeVisible({ timeout: 30000 });
  });

  test('ניווט לדף הגדרות', async ({ page }) => {
    await injectAuthSession(page);
    await page.goto('/settings');
    await expect(page.getByText('הגדרות').first()).toBeVisible();
  });

  test('ניווט לדף עריכת טקסט', async ({ page }) => {
    await injectAuthSession(page);
    await page.goto('/text-editor');
    await expect(page).toHaveURL(/\/text-editor/, { timeout: 30000 });
    await expect(page.getByText(/עריכת טקסט|עורך טקסט|טקסט/i).first()).toBeVisible({ timeout: 30000 });
  });

  test('דף 404 מוצג עבור נתיב לא קיים', async ({ page }) => {
    await page.goto('/nonexistent-page');
    await expect(page).toHaveURL(/\/nonexistent-page/, { timeout: 30000 });
    await expect(page.getByText(/404|לא נמצא|not found/i).first()).toBeVisible({ timeout: 30000 });
  });

  test('ניווט לדף התחברות', async ({ page }) => {
    await page.goto('/login');
    await expect(page.getByText('התחבר').first()).toBeVisible();
  });

  test('RTL מופעל', async ({ page }) => {
    await page.goto('/');
    const html = page.locator('html');
    await expect(html).toHaveAttribute('dir', 'rtl');
  });

  test('ניווט דרך סיידבר', async ({ page }) => {
    await injectAuthSession(page);
    await page.goto('/');
    // Wait for sidebar to appear
    const sidebar = page.locator('aside, nav');
    if (await sidebar.count() > 0) {
      // Look for transcription link text
      const transcribeLink = page.getByRole('link', { name: /תמלול/ });
      if (await transcribeLink.count() > 0) {
        await transcribeLink.first().click();
        await expect(page).toHaveURL(/transcribe/);
      }
    }
  });
});

test.describe('דשבורד', () => {
  test('בחירה מרובה ובחר הכל עובדים בכל רשימות הדשבורד', async ({ page }) => {
    await mockSupabase(page);
    await injectAuthSession(page);
    await mockLocalServer(page);
    await page.addInitScript(() => {
      localStorage.setItem('recent_files_history', JSON.stringify([
        { id: 'recent-1', fileName: 'קובץ ראשון.wav', engine: 'groq', wordCount: 12, charCount: 50, createdAt: Date.now(), preview: 'טקסט ראשון' },
        { id: 'recent-2', fileName: 'קובץ שני.wav', engine: 'openai', wordCount: 10, charCount: 44, createdAt: Date.now() - 1000, preview: 'טקסט שני' },
      ]));
    });
    await page.goto('/');

    await page.getByRole('button', { name: 'בחירה מרובה בתמלולים אחרונים', exact: true }).click();
    await page.getByRole('button', { name: 'בחר הכל', exact: true }).click();
    await expect(page.getByText('2 נבחרו', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'סגור בחירה מרובה בתמלולים אחרונים', exact: true }).click();

    await page.getByRole('button', { name: 'בחירה מרובה בניהול תמלולים', exact: true }).click();
    await page.getByRole('button', { name: 'בחר הכל', exact: true }).click();
    await expect(page.getByText('2 נבחרו', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'סגור בחירה מרובה בניהול תמלולים', exact: true }).click();

    await page.getByRole('button', { name: 'בחירה מרובה בקבצים אחרונים', exact: true }).click();
    await page.getByRole('button', { name: 'בחר הכל', exact: true }).click();
    await expect(page.getByText('2 נבחרו', { exact: true })).toBeVisible();
  });

  test('מציג ברכה למשתמש מחובר', async ({ page }) => {
    await mockSupabase(page);
    await injectAuthSession(page);
    await mockLocalServer(page);
    await page.goto('/');
    await expect(page.getByText(/Test User|שלום/).first()).toBeVisible({ timeout: 10000 });
  });

  test('מציג כרטיסי פעולה מהירה', async ({ page }) => {
    await mockSupabase(page);
    await injectAuthSession(page);
    await mockLocalServer(page);
    await page.goto('/');
    // 30 שניות כמו בשאר הבדיקות: בהרצה מלאה ועמוסה 10 שניות לא הספיקו לטעינת הדף
    await expect(page.getByText('תמלול חדש')).toBeVisible({ timeout: 30000 });
    await expect(page.getByText('עריכת טקסט').first()).toBeVisible();
    await expect(page.getByText('הגדרות').first()).toBeVisible();
  });

  test('כפתור תמלול חדש מנווט לדף תמלול', async ({ page }) => {
    await mockSupabase(page);
    await injectAuthSession(page);
    await mockLocalServer(page);
    await page.goto('/');
    await page.getByText('תמלול חדש').first().click();
    await expect(page).toHaveURL(/transcribe/);
  });

  test('מציג סטטיסטיקות כשיש תמלולים', async ({ page }) => {
    await mockSupabase(page);
    await injectAuthSession(page);
    await mockLocalServer(page);
    await page.goto('/');
    // Stats section should show some numbers
    await expect(page.getByText(/תמלולים|סה"כ/).first()).toBeVisible({ timeout: 10000 });
  });
});
