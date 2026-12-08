import { test, expect, mockSupabase, injectAuthSession, mockLocalServer } from './helpers';

const RUN_REAL_FFMPEG_E2E = process.env.RUN_REAL_FFMPEG_E2E === '1';

test.describe.configure({ mode: 'serial' });

// ─── Generate a real WAV buffer (sine tone) that FFmpeg can actually convert ─
function createToneWavBuffer(durationSec = 2, freq = 440, sampleRate = 16000): Buffer {
  const numSamples = sampleRate * durationSec;
  const dataSize = numSamples * 2;
  const fileSize = 44 + dataSize;
  const buf = Buffer.alloc(fileSize);

  buf.write('RIFF', 0);
  buf.writeUInt32LE(fileSize - 8, 4);
  buf.write('WAVE', 8);
  buf.write('fmt ', 12);
  buf.writeUInt32LE(16, 16);   // PCM chunk size
  buf.writeUInt16LE(1, 20);    // PCM format
  buf.writeUInt16LE(1, 22);    // mono
  buf.writeUInt32LE(sampleRate, 24);
  buf.writeUInt32LE(sampleRate * 2, 28);
  buf.writeUInt16LE(2, 32);
  buf.writeUInt16LE(16, 34);   // 16-bit
  buf.write('data', 36);
  buf.writeUInt32LE(dataSize, 40);

  for (let i = 0; i < numSamples; i++) {
    const sample = Math.round(16000 * Math.sin(2 * Math.PI * freq * i / sampleRate));
    buf.writeInt16LE(sample, 44 + i * 2);
  }
  return buf;
}

test.describe('ממיר וידאו ואודיו', () => {
  test.beforeEach(async ({ page }) => {
    await mockSupabase(page, { authenticated: true });
    await injectAuthSession(page);
    await mockLocalServer(page);
    await page.goto('/video-to-mp3', { waitUntil: 'domcontentloaded' });
  });

  test('הדף נטען עם כותרת ואזור גרירה', async ({ page }) => {
    await expect(page.getByText(/ממיר וידאו ל-MP3|ממיר וידאו ואודיו/)).toBeVisible({ timeout: 15000 });
    await expect(page.getByText('גרור קבצים לכאן או לחץ לבחירה')).toBeVisible();
    await expect(page.getByText(/מקבילים/)).toBeVisible();
  });

  test('תצוגת פורמטים נתמכים במצב ריק', async ({ page }) => {
    await expect(page.getByText('אין קבצים בתור')).toBeVisible({ timeout: 15000 });
    for (const fmt of ['MP4', 'MKV', 'AVI', 'MOV', 'WebM']) {
      await expect(page.getByText(fmt, { exact: true })).toBeVisible();
    }
  });

  test('העלאת קובץ מציגה כרטיס עבודה', async ({ page }) => {
    await expect(page.getByText(/ממיר וידאו ל-MP3|ממיר וידאו ואודיו/)).toBeVisible({ timeout: 15000 });

    // Create a minimal valid file and upload via the hidden input
    const fileInput = page.locator('input[type="file"]');
    const buffer = Buffer.alloc(1024, 0);
    await fileInput.setInputFiles({
      name: 'test-video.mp4',
      mimeType: 'video/mp4',
      buffer,
    });

    // A job card should appear with the file name
    await expect(page.getByText('test-video.mp4')).toBeVisible({ timeout: 10000 });
  });

  test('קובץ לא נתמך מציג הודעת שגיאה', async ({ page }) => {
    await expect(page.getByText(/ממיר וידאו ל-MP3|ממיר וידאו ואודיו/)).toBeVisible({ timeout: 15000 });

    const fileInput = page.locator('input[type="file"]');
    const buffer = Buffer.alloc(64, 0);
    await fileInput.setInputFiles({
      name: 'readme.txt',
      mimeType: 'text/plain',
      buffer,
    });

    // Should show toast about unsupported format
    // ההודעה מופיעה גם בהקראה לקורא מסך; כאן בודקים את זו שעל המסך
    await expect(page.getByText('פורמט לא נתמך', { exact: true })).toBeVisible({ timeout: 5000 });
    // No job card should appear
    await expect(page.getByText('אין קבצים בתור')).toBeVisible();
  });

  test('מספר קבצים מועלים במקביל', async ({ page }) => {
    await expect(page.getByText(/ממיר וידאו ל-MP3|ממיר וידאו ואודיו/)).toBeVisible({ timeout: 15000 });

    const fileInput = page.locator('input[type="file"]');
    const buffer = Buffer.alloc(512, 0);
    await fileInput.setInputFiles([
      { name: 'video1.mp4', mimeType: 'video/mp4', buffer },
      { name: 'video2.mkv', mimeType: 'video/x-matroska', buffer },
      { name: 'audio1.wav', mimeType: 'audio/wav', buffer },
    ]);

    // All three job cards should appear
    await expect(page.getByText('video1.mp4')).toBeVisible({ timeout: 10000 });
    await expect(page.getByText('video2.mkv')).toBeVisible();
    await expect(page.getByText('audio1.wav')).toBeVisible();

    // Stats line should show count
    await expect(page.getByText(/0\/3 הושלמו/)).toBeVisible();
  });

  test('כפתור ניווט בסרגל הצד', async ({ page }) => {
    // Verify we arrived at the page via sidebar
    await expect(page.getByText(/ממיר וידאו ל-MP3|ממיר וידאו ואודיו/)).toBeVisible({ timeout: 15000 });
    // Check the sidebar has the nav item (text or link)
    const sidebarItem = page.getByText(/מרכז אודיו וחיתוך|ממיר ל-MP3/);
    await expect(sidebarItem.first()).toBeVisible({ timeout: 10000 });
  });

  test('קישור ישיר פותח את מערכת החיתוך המאוחדת', async ({ page }) => {
    await page.goto('/video-to-mp3?tab=cut', { waitUntil: 'domcontentloaded' });
    await expect(page.getByText('מערכת חיתוך מתקדמת')).toBeVisible({ timeout: 15000 });
    await expect(page.getByRole('tab', { name: 'חיתוך קבצים' })).toHaveAttribute('data-state', 'active');
  });

  test('מערכת החיתוך המאוחדת חותכת WAV אמיתי לשני קטעים', async ({ page }) => {
    await page.goto('/video-to-mp3?tab=cut', { waitUntil: 'domcontentloaded' });
    await expect(page.getByText('מערכת חיתוך מתקדמת')).toBeVisible({ timeout: 15000 });

    await page.locator('input[type="file"][accept="audio/*,video/*"]').setInputFiles({
      name: 'unified-cut.wav',
      mimeType: 'audio/wav',
      buffer: createToneWavBuffer(2),
    });
    await expect(page.getByText('unified-cut.wav')).toBeVisible();
    await page.getByRole('button', { name: '2 חלקים', exact: true }).click();
    await page.getByRole('button', { name: /חתוך 2 קטעים/ }).click();

    await expect(page.getByText('WAV ישיר').first()).toBeVisible({ timeout: 15000 });
    await expect(page.getByText('2/2 קטעים')).toBeVisible();
  });

  test('דיאלוג שמירת קטעים מציג עץ מלא ותומך ביצירה, קינון וגרירת תיקיות', async ({ page }) => {
    await page.setViewportSize({ width: 1100, height: 620 });
    const now = new Date().toISOString();
    const folders = [
      {
        id: 'cut-folder-source', user_id: 'test-user-00000000-0000-0000-0000-000000000001', parent_id: null,
        name: 'תיקיית מקור', color: null, emoji: null, pinned: false, position: 0,
        drive_folder_id: null, drive_folder_name: null, drive_synced_at: null, created_at: now, updated_at: now,
      },
      {
        id: 'cut-folder-target', user_id: 'test-user-00000000-0000-0000-0000-000000000001', parent_id: null,
        name: 'תיקיית יעד', color: null, emoji: null, pinned: false, position: 1,
        drive_folder_id: null, drive_folder_name: null, drive_synced_at: null, created_at: now, updated_at: now,
      },
      {
        id: 'cut-folder-existing-child', user_id: 'test-user-00000000-0000-0000-0000-000000000001', parent_id: 'cut-folder-target',
        name: 'תת תיקייה קיימת', color: null, emoji: null, pinned: false, position: 0,
        drive_folder_id: null, drive_folder_name: null, drive_synced_at: null, created_at: now, updated_at: now,
      },
    ];
    const writes: Array<{ method: string; body: string | null }> = [];
    await page.route('**/rest/v1/folders**', async route => {
      const method = route.request().method();
      if (method === 'GET') return route.fulfill({ status: 200, json: folders });
      writes.push({ method, body: route.request().postData() });
      return route.fulfill({
        status: 200,
        json: method === 'POST'
          ? { ...folders[0], id: `cut-created-${writes.length}`, name: 'תיקייה שנוצרה' }
          : {},
      });
    });

    await page.goto('/video-to-mp3?tab=cut', { waitUntil: 'domcontentloaded' });
    await page.locator('input[type="file"][accept="audio/*,video/*"]').setInputFiles({
      name: 'folder-dialog-cut.wav',
      mimeType: 'audio/wav',
      buffer: createToneWavBuffer(2),
    });
    await page.getByRole('button', { name: '2 חלקים', exact: true }).click();
    await page.getByRole('button', { name: /חתוך 2 קטעים/ }).click();
    await expect(page.getByText('2/2 קטעים')).toBeVisible({ timeout: 15000 });
    const completedPanel = page.getByRole('dialog', { name: 'קבצים שהושלמו' });
    if (await completedPanel.isVisible()) {
      await completedPanel.getByRole('button', { name: 'מזער' }).click();
    }
    await page.getByTitle('שמור את כל הקטעים בתיקייה').click();

    const dialog = page.getByTestId('cut-folder-dialog');
    await expect(dialog).toBeVisible();
    await expect(page.locator('[data-radix-dialog-overlay]')).toHaveCount(0);
    await expect(dialog.getByRole('button', { name: /שמור 2 קטעים/ })).toBeVisible();
    const dialogBox = await dialog.boundingBox();
    const viewport = page.viewportSize();
    expect(dialogBox).not.toBeNull();
    expect(viewport).not.toBeNull();
    expect(dialogBox!.y).toBeGreaterThanOrEqual(8);
    expect(dialogBox!.y + dialogBox!.height).toBeLessThanOrEqual(viewport!.height - 8);
    const folderTree = dialog.getByRole('tree', { name: 'עץ תיקיות יעד' });
    await expect(folderTree).toHaveCount(1);
    const destinationSetup = dialog.getByTestId('cut-folder-destination-setup');
    const folderNameInput = dialog.getByLabel(/שם תיקיית קטעים חדשה/);
    await expect(folderNameInput).toBeVisible();
    const setupBox = await destinationSetup.boundingBox();
    const treeBox = await folderTree.boundingBox();
    expect(setupBox).not.toBeNull();
    expect(treeBox).not.toBeNull();
    expect(setupBox!.y + setupBox!.height).toBeLessThanOrEqual(treeBox!.y);
    const dialogScroll = dialog.getByTestId('cut-folder-dialog-scroll');
    const scrollMetrics = await dialogScroll.evaluate((element) => ({
      clientHeight: element.clientHeight,
      scrollHeight: element.scrollHeight,
    }));
    expect(scrollMetrics.scrollHeight).toBeGreaterThan(scrollMetrics.clientHeight);
    await dialogScroll.evaluate((element) => { element.scrollTop = element.scrollHeight; });
    await expect.poll(() => dialogScroll.evaluate((element) => element.scrollTop)).toBeGreaterThan(0);
    await expect(dialog.getByRole('button', { name: /שמור 2 קטעים/ })).toBeVisible();

    await dialog.getByRole('button', { name: 'בחר תיקייה קיימת' }).click();
    await expect(dialog.getByRole('tree', { name: 'עץ תיקיות יעד' })).toHaveCount(1);
    await expect(dialog.getByLabel(/שם תיקיית קטעים חדשה/)).toHaveCount(0);
    await dialog.getByRole('button', { name: 'צור תיקיית קטעים' }).click();
    await expect(dialog.getByRole('tree', { name: 'עץ תיקיות יעד' })).toHaveCount(1);
    await expect(dialog.getByLabel(/שם תיקיית קטעים חדשה/)).toBeVisible();
    const targetRow = dialog.getByTestId('cut-folder-cut-folder-target');
    await expect(dialog.getByTestId('cut-folder-cut-folder-existing-child')).toBeHidden();
    await dialog.getByRole('button', { name: 'הרחב את תיקיית יעד' }).click();
    await expect(dialog.getByTestId('cut-folder-cut-folder-existing-child')).toBeVisible();
    await dialog.getByRole('button', { name: 'מזער את תיקיית יעד' }).click();
    await expect(dialog.getByTestId('cut-folder-cut-folder-existing-child')).toBeHidden();
    await targetRow.getByText('תיקיית יעד', { exact: true }).click();
    await expect(dialog.getByText(/הקטעים יישמרו ישירות בתוך/)).toBeVisible();
    await expect(dialog.getByRole('button', { name: /שמור 2 קטעים/ })).toBeEnabled();

    await dialog.getByRole('button', { name: 'צור תיקייה ראשית' }).click();
    await dialog.getByRole('textbox', { name: 'שם תיקייה ראשית חדשה' }).fill('תיקייה ראשית חדשה');
    await dialog.getByRole('button', { name: 'שמור תיקייה חדשה' }).click();

    await targetRow.hover();
    await dialog.getByRole('button', { name: 'צור תת-תיקייה בתוך תיקיית יעד' }).click();
    await dialog.getByRole('textbox', { name: 'שם תת-תיקייה חדשה' }).fill('תת תיקייה חדשה');
    await dialog.getByRole('textbox', { name: 'שם תת-תיקייה חדשה' }).press('Enter');

    await expect.poll(() => writes.some(({ body }) => body?.includes('תיקייה ראשית חדשה') && body.includes('"parent_id":null'))).toBe(true);
    await expect.poll(() => writes.some(({ body }) => body?.includes('תת תיקייה חדשה') && body.includes('cut-folder-target'))).toBe(true);

    // הבקשות נרשמות ברגע שהן נשלחות, אבל העץ מתעדכן רק אחרי שהתשובה מטופלת (שורת השם
    // החדשה נעלמת והתיקייה שנוצרה נכנסת). מיקום שנקרא באמצע המעבר הזה זז בשורה (40 פיקסלים)
    // עד הגרירה, והגרירה מתחילה מהמקום הלא נכון. נמדד 07.12.2026: נכשל 9 מתוך 15. לכן
    // מחכים שתיבת השם תיעלם ושהמיקומים יפסיקו לזוז, ורק אז קוראים אותם.
    await expect(dialog.getByRole('textbox', { name: 'שם תת-תיקייה חדשה' })).toHaveCount(0);
    const dragHandle = dialog.getByRole('button', { name: 'גרור את תיקיית מקור' });
    const settledBox = async (locator: typeof dragHandle) => {
      let previous = await locator.boundingBox();
      await expect.poll(async () => {
        const current = await locator.boundingBox();
        const unchanged = JSON.stringify(current) === JSON.stringify(previous);
        previous = current;
        return unchanged;
      }, { intervals: [250] }).toBe(true);
      return previous;
    };
    const dragBox = await settledBox(dragHandle);
    const dropBox = await settledBox(targetRow);
    expect(dragBox).not.toBeNull();
    expect(dropBox).not.toBeNull();
    await page.mouse.move(dragBox!.x + dragBox!.width / 2, dragBox!.y + dragBox!.height / 2);
    await page.mouse.down();
    await page.mouse.move(dragBox!.x + dragBox!.width / 2 + 12, dragBox!.y + dragBox!.height / 2, { steps: 3 });
    await page.mouse.move(dropBox!.x + dropBox!.width / 2, dropBox!.y + dropBox!.height / 2, { steps: 12 });
    await page.mouse.up();
    await expect.poll(() => writes.some(({ method, body }) => method === 'PATCH' && body?.includes('cut-folder-target'))).toBe(true);
  });

  test('העורך החזותי מנגן, מסמן כמה אזורים ומחליף את מדיניות הפלט', async ({ page }) => {
    await page.goto('/video-to-mp3?tab=cut', { waitUntil: 'domcontentloaded' });
    await page.locator('input[type="file"][accept="audio/*,video/*"]').setInputFiles({
      name: 'visual-cut.wav',
      mimeType: 'audio/wav',
      buffer: createToneWavBuffer(8),
    });

    const editor = page.getByTestId('visual-audio-editor');
    await expect(editor).toBeVisible({ timeout: 15000 });
    await expect(editor.getByText('חיתוך חזותי על צורת הגל')).toBeVisible();
    const completedPanel = page.getByRole('dialog', { name: 'קבצים שהושלמו' });
    if (await completedPanel.isVisible()) {
      await completedPanel.getByRole('button', { name: 'מזער' }).click();
    }

    const waveform = page.getByTestId('waveform-selection-area');
    await expect(waveform.locator('canvas').first()).toBeVisible({ timeout: 15000 });
    const box = await waveform.boundingBox();
    expect(box).not.toBeNull();
    if (!box) return;

    const addAtCursor = editor.getByRole('button', { name: 'הוסף באזור הסמן' });
    await page.mouse.click(box.x + box.width * 0.12, box.y + box.height * 0.45);
    await addAtCursor.click();
    await page.mouse.click(box.x + box.width * 0.62, box.y + box.height * 0.45);
    await addAtCursor.click();

    await expect(editor.getByText('2 אזורים מסומנים')).toBeVisible();
    await expect(editor.locator('.visual-cut-waveform')).toHaveAttribute('data-selection-mode', 'keep');
    const firstRegion = waveform.locator('[part~="region"]').first();
    await expect(firstRegion).toHaveCSS('background-color', 'rgba(34, 197, 94, 0.3)');
    const leftHandle = waveform.locator('[part~="region-handle-left"]').first();
    await expect(leftHandle).toBeVisible();
    expect(await leftHandle.evaluate((element) => getComputedStyle(element, '::after').width)).toBe('16px');
    await editor.getByRole('radio', { name: /הסר את המסומן/ }).click();
    await expect(editor.getByRole('radio', { name: /הסר את המסומן/ })).toHaveAttribute('aria-checked', 'true');
    await expect(editor.locator('.visual-cut-waveform')).toHaveAttribute('data-selection-mode', 'remove');
    await expect(firstRegion).toHaveCSS('background-color', 'rgba(239, 68, 68, 0.28)');
    await expect(editor.getByText(/3 קטעים יופקו/)).toBeVisible();

    await editor.getByRole('radio', { name: /פצל ושמור את הכול/ }).click();
    await expect(editor.locator('.visual-cut-waveform')).toHaveAttribute('data-selection-mode', 'split');
    await expect(firstRegion).toHaveCSS('background-color', 'rgba(249, 115, 22, 0.3)');
    await expect(editor.getByText(/5 קטעים יופקו/)).toBeVisible();
    const orderPanel = editor.getByTestId('split-output-order');
    await expect(orderPanel.getByText('סדר החלקים בפלט')).toBeVisible();
    await expect(orderPanel.locator('[data-testid^="output-segment-"]')).toHaveCount(5);
    await expect(orderPanel.getByText('קטע מסומן').first()).toHaveCSS('color', 'rgb(67, 20, 7)');

    const outputRows = orderPanel.locator('[data-testid^="output-segment-"]');
    const firstOutputId = await outputRows.first().getAttribute('data-testid');
    const firstDragHandle = orderPanel.getByRole('button', { name: 'גרור קטע פלט 1' });
    const lastOutput = outputRows.last();
    const sourceBox = await firstDragHandle.boundingBox();
    const targetBox = await lastOutput.boundingBox();
    expect(sourceBox).not.toBeNull();
    expect(targetBox).not.toBeNull();
    await page.mouse.move(sourceBox!.x + sourceBox!.width / 2, sourceBox!.y + sourceBox!.height / 2);
    await page.mouse.down();
    await page.mouse.move(sourceBox!.x + 12, sourceBox!.y + sourceBox!.height / 2, { steps: 3 });
    await page.mouse.move(targetBox!.x + targetBox!.width / 2, targetBox!.y + targetBox!.height / 2, { steps: 12 });
    await page.mouse.up();
    await expect.poll(async () => outputRows.last().getAttribute('data-testid')).toBe(firstOutputId);
    await expect(page.getByRole('button', { name: /חתוך 5 קטעים/ })).toBeEnabled();
  });

  test('תגית מנוע מוכן/טוען מוצגת', async ({ page }) => {
    // Should show either "מוכן" or "טוען מנוע" badge
    const readyOrLoading = page.getByText(/מוכן|טוען מנוע/);
    await expect(readyOrLoading.first()).toBeVisible({ timeout: 15000 });
  });
});

test.describe('ממיר וידאו - ללא חיבור', () => {
  test('הפניה לדף התחברות כשלא מחובר', async ({ page }) => {
    await page.addInitScript(() => {
      localStorage.clear();
      sessionStorage.clear();
    });
    await mockSupabase(page, { authenticated: false });
    await mockLocalServer(page);
    await page.goto('/video-to-mp3', { waitUntil: 'domcontentloaded' });

    // Should redirect to auth page
    await page.waitForURL(/\/(auth|login)/, { timeout: 15000 });
  });
});

// ─── Real conversion test ────────────────────────────────────────────────────
test.describe('המרה אמיתית WAV → MP3', () => {
  test.skip(!RUN_REAL_FFMPEG_E2E, 'Requires real FFmpeg WASM runtime and network access for core assets');

  test.beforeEach(async ({ page }) => {
    await mockSupabase(page, { authenticated: true });
    await injectAuthSession(page);
    await mockLocalServer(page);
    await page.goto('/video-to-mp3', { waitUntil: 'domcontentloaded' });
    await page.waitForLoadState('networkidle');
    await expect(page.getByText('גרור קבצים לכאן או לחץ לבחירה')).toBeVisible({ timeout: 30000 });
  });

  test('המרת קובץ WAV אמיתי ל-MP3 מצליחה', async ({ page }) => {
    // Give this test extra time — FFmpeg WASM core download + conversion
    test.setTimeout(180_000);

    // Generate a real 2-second 440 Hz WAV file
    const wavBuffer = createToneWavBuffer(2, 440, 16000);

    // Upload it
    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles({
      name: 'test-tone.wav',
      mimeType: 'audio/wav',
      buffer: wavBuffer,
    });

    // Job card should appear
    await expect(page.getByText('test-tone.wav')).toBeVisible({ timeout: 10000 });

    // Wait for FFmpeg to load WASM core (can take ~30-60s on first load)
    // The status badge on the job card transitions: queued → loading → converting → done/error
    // We wait for the card to reach "done" status via data-status attribute
    const jobCard = page.locator('[data-testid="job-card"]').first();
    await expect(jobCard).toBeVisible({ timeout: 10000 });

    // Wait for conversion to complete (up to 120s for WASM download + transcode)
    await expect(jobCard).toHaveAttribute('data-status', 'done', { timeout: 120_000 });

    // Stats should show 1/1 completed
    await expect(page.getByText(/1\/1 הושלמו/)).toBeVisible({ timeout: 5000 });

    // חלון "ההמרה הושלמה!" הוסר מהאתר ביוני 2026. מאז הדרך לתמלל קובץ שהומר היא כפתור
    // התמלול בכרטיס. עד 02.12.2026 הכפתור הזה פנה לחלון שכבר לא קיים, ולחיצה עליו לא
    // עשתה כלום; עכשיו הוא מעביר את הקובץ המומר ישר למסך התמלול.
    await jobCard.getByRole('button', { name: 'תמלול', exact: true }).click();
    await expect(page).toHaveURL(/\/transcribe/, { timeout: 15_000 });
  });

  test('המרת מספר קבצים במקביל מצליחה', async ({ page }) => {
    test.setTimeout(240_000);

    // Generate two different WAV files
    const wav1 = createToneWavBuffer(1, 440, 16000);
    const wav2 = createToneWavBuffer(1, 880, 16000);

    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles([
      { name: 'tone-440hz.wav', mimeType: 'audio/wav', buffer: wav1 },
      { name: 'tone-880hz.wav', mimeType: 'audio/wav', buffer: wav2 },
    ]);

    // Both cards should appear
    await expect(page.getByText('tone-440hz.wav')).toBeVisible({ timeout: 10000 });
    await expect(page.getByText('tone-880hz.wav')).toBeVisible();

    // Wait for both to finish
    const allCards = page.locator('[data-testid="job-card"]');
    await expect(allCards).toHaveCount(2, { timeout: 10000 });

    // Wait for all cards to reach "done"
    for (let i = 0; i < 2; i++) {
      await expect(allCards.nth(i)).toHaveAttribute('data-status', 'done', { timeout: 150_000 });
    }

    // Stats: 2/2
    await expect(page.getByText(/2\/2 הושלמו/)).toBeVisible({ timeout: 5000 });
  });

  test('קובץ פגום מציג שגיאה עם אפשרות לנסות שוב', async ({ page }) => {
    test.setTimeout(180_000);

    // Upload a corrupt file (random bytes, not a valid media file)
    const corrupt = Buffer.alloc(512, 0xDE);
    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles({
      name: 'corrupt.mp4',
      mimeType: 'video/mp4',
      buffer: corrupt,
    });

    // Card appears
    await expect(page.getByText('corrupt.mp4')).toBeVisible({ timeout: 10000 });

    // Wait for error status
    const jobCard = page.locator('[data-testid="job-card"]').first();
    await expect(jobCard).toHaveAttribute('data-status', 'error', { timeout: 120_000 });

    // Error message should show
    await expect(page.getByText(/שגיאות/).first()).toBeVisible({ timeout: 5000 });
  });
});

// ─── OPUS conversion test ────────────────────────────────────────────────────
test.describe('המרה אמיתית WAV → OPUS', () => {
  test.skip(!RUN_REAL_FFMPEG_E2E, 'Requires real FFmpeg WASM runtime');

  test.beforeEach(async ({ page }) => {
    await mockSupabase(page, { authenticated: true });
    await injectAuthSession(page);
    await mockLocalServer(page);
    await page.goto('/video-to-mp3', { waitUntil: 'domcontentloaded' });
    await page.waitForLoadState('networkidle');
    await expect(page.getByText('גרור קבצים לכאן או לחץ לבחירה')).toBeVisible({ timeout: 30000 });
  });

  // עד 02.12.2026 שתי האיכויות הגבוהות (שני ערוצים) קרסו בדפדפן, והבדיקה כיסתה רק את ברירת המחדל
  for (const quality of ['מומלץ לתמלול', 'איכות גבוהה', 'האיכות המרבית']) {
  test(`המרת קובץ WAV ל-OPUS מצליחה בדפדפן — ${quality}`, async ({ page }) => {
    test.setTimeout(180_000);

    // Capture browser console for FFmpeg diagnostic output
    const consoleLogs: string[] = [];
    page.on('console', (msg) => {
      const text = msg.text();
      if (text.includes('FFmpeg') || text.includes('opus') || text.includes('OPUS') || text.includes('encoder') || text.includes('libopus') || text.includes('Error') || text.includes('error')) {
        consoleLogs.push(`[${msg.type()}] ${text}`);
      }
    });

    // 1. Switch output format to OPUS
    const opusButton = page.getByRole('button', { name: 'OPUS' });
    await opusButton.click();
    await expect(page.getByText(/נבחר:.*OPUS/)).toBeVisible({ timeout: 3000 });

    await page.getByRole('button', { name: quality }).click();

    // 2. Generate and upload a real WAV file
    const wavBuffer = createToneWavBuffer(2, 440, 16000);
    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles({
      name: 'test-opus-tone.wav',
      mimeType: 'audio/wav',
      buffer: wavBuffer,
    });

    // 3. Job card should appear
    await expect(page.getByText('test-opus-tone.wav')).toBeVisible({ timeout: 10000 });

    // 4. Wait for conversion to finish (done OR error)
    const jobCard = page.locator('[data-testid="job-card"]').first();
    await expect(jobCard).toBeVisible({ timeout: 10000 });
    await expect(jobCard).toHaveAttribute('data-status', /done|error/, { timeout: 120_000 });

    // 5. Capture result
    const status = await jobCard.getAttribute('data-status');
    if (status === 'error') {
      // Collect visible error text from the job card
      const errorText = await jobCard.innerText();
      console.log('=== OPUS CONVERSION ERROR ===');
      console.log('Job card text:', errorText);
      console.log('Console logs:', consoleLogs.join('\n'));
      console.log('=== END ===');
    }

    // 6. Assert it succeeded
    await expect(jobCard).toHaveAttribute('data-status', 'done', { timeout: 5000 });
    await expect(page.getByText('test-opus-tone.opus')).toBeVisible({ timeout: 10000 });
    await expect(page.getByText(/1\/1 הושלמו/)).toBeVisible({ timeout: 5000 });
  });
  }
});
