/**
 * דף זיהוי הדוברים — התצוגה שאחרי הזיהוי.
 *
 * בודק מקצה לקצה, מול שרת מדומה:
 *   • הדף מבקש מהשרת לטעון את מנוע הדוברים מראש, ושולח את הגדרות התמלול של המערכת
 *   • תצוגת קריאה: פסקה לכל רצף דיבור
 *   • מתג "צבע לפי דובר"
 *   • סינון בבחירה מרובה, וסינון לפי סיווג
 *   • תצוגת עריכה מימין לשמאל, עם זמנים בסדר הנכון
 *   • העיגול של מתג דולק נשאר בתוך המתג (נשבר בעבר בדפים מימין לשמאל)
 *
 * הרצה:  npx playwright test speaker-view
 */
import { test, expect, mockSupabase, injectAuthSession, createTestAudioBuffer } from './helpers';

const SEGMENTS = [
  { text: 'אנחנו בדף כ״ח עמוד ב׳.', start: 0.0, end: 3.0, speaker: 'SPEAKER_00', speaker_label: 'דובר 1' },
  { text: 'ומה הדין בבניין?', start: 3.2, end: 5.0, speaker: 'SPEAKER_01', speaker_label: 'דובר 2' },
  { text: 'בבניין זה תלוי בדלת.', start: 5.3, end: 8.0, speaker: 'SPEAKER_00', speaker_label: 'דובר 1' },
  { text: 'ואם הדלת פתוחה?', start: 8.4, end: 10.0, speaker: 'SPEAKER_02', speaker_label: 'דובר 3' },
  { text: 'אז זה אוהל אחד.', start: 10.3, end: 12.5, speaker: 'SPEAKER_00', speaker_label: 'דובר 1' },
  { text: 'הבנתי, תודה.', start: 12.8, end: 14.0, speaker: 'SPEAKER_01', speaker_label: 'דובר 2' },
];

const DONE_EVENT = {
  type: 'done',
  text: SEGMENTS.map((s) => s.text).join(' '),
  segments: SEGMENTS,
  speakers: ['דובר 1', 'דובר 2', 'דובר 3'],
  speaker_count: 3,
  duration: 14.0,
  language: 'he',
  model: 'ivrit-ai/whisper-large-v3-ct2',
  processing_time: 4.2,
  diarization_method: 'diarizen',
  // השרת השלים שני קטעים שהתמלול הראשון דילג עליהם
  repair: { regions: 2, repaired_regions: 2, words_before: 12, words_after: 86, loops_fixed: 0 },
  run_report: { status: 'affected', reasons: ['speakers-fallback'] },
};

const sse = (events: unknown[]) => events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('');

test.use({ viewport: { width: 1400, height: 900 }, locale: 'he-IL' });

test.describe('זיהוי דוברים — תצוגה, צבעים וסינון', () => {
  test('קריאה, צבע לפי דובר, בחירה מרובה, סיווג ועריכה', async ({ page }) => {
    test.setTimeout(300_000);

    await mockSupabase(page);
    await injectAuthSession(page);
    await page.addInitScript(() => {
      localStorage.setItem('diarization_preferred_mode', 'local');
      localStorage.removeItem('diarization_transcript_view');
      localStorage.removeItem('diarization_color_by_speaker');
    });

    let warmCalls = 0;
    let sentForm = '';
    await page.route('**/whisper/health', (route) => route.fulfill({
      status: 200,
      json: { status: 'ok', device: 'cuda', ffmpeg_available: true, diarizen_available: true,
              current_model: 'ivrit-ai/whisper-large-v3-ct2', downloaded_models: ['ivrit-ai/whisper-large-v3-ct2'] },
    }));
    await page.route('**/whisper/diarizen/warm', (route) => {
      warmCalls += 1;
      return route.fulfill({ status: 200, json: { ok: true, device: 'cuda' } });
    });
    await page.route('**/whisper/diarize-stream', (route) => {
      sentForm = route.request().postData() ?? '';
      return route.fulfill({
        status: 200,
        headers: { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache' },
        body: sse([
          { type: 'progress', stage: 'מתמלל אודיו...', percent: 15 },
          { type: 'progress', stage: 'מזהה מי דיבר מתי במנוע החדש...', percent: 60 },
          DONE_EVENT,
        ]),
      });
    });

    await page.goto('/diarization');
    await expect(page.getByTestId('speaker-model-picker')).toBeVisible({ timeout: 120_000 });

    // הדף מבקש לטעון את המנוע מראש — לפני שנבחר קובץ
    await expect.poll(() => warmCalls, { timeout: 15_000 }).toBeGreaterThan(0);

    await page.locator('input[type="file"]').first().setInputFiles({
      name: 'lesson.wav', mimeType: 'audio/wav', buffer: createTestAudioBuffer(),
    });
    const transcriptTab = page.getByRole('tab', { name: 'תמלול' });
    try {
      await expect(transcriptTab).toBeVisible({ timeout: 8_000 });
    } catch {
      await page.getByRole('button', { name: 'זיהוי דוברים' }).first().click();
      await expect(transcriptTab).toBeVisible({ timeout: 30_000 });
    }

    // הבקשה נשלחה עם המנוע החדש ועם הגדרות התמלול של המערכת
    expect(sentForm).toContain('name="diarization_engine"');
    expect(sentForm).toMatch(/name="diarization_engine"\r?\n\r?\ndiarizen/);
    expect(sentForm).toMatch(/name="fast_mode"\r?\n\r?\n0/);
    expect(sentForm).toMatch(/name="no_condition_on_previous"\r?\n\r?\n1/);
    expect(sentForm).toContain('name="preset"');
    // המנוע נשלח במפורש — בלעדיו השרת בוחר לפי מה שהיה טעון אצלו, והתוצאה משתנה
    expect(sentForm).toMatch(/name="model"\r?\n\r?\nivrit-ai\/whisper-large-v3-turbo-ct2/);
    await expect(page.getByTestId('system-transcribe-summary')).toContainText('Ivrit.ai Turbo V3');

    // ההערה על דיבור שהושלם מופיעה ליד שיטת הזיהוי
    await page.getByRole('tab', { name: 'סטטיסטיקות' }).click();
    await expect(page.getByTestId('repair-note')).toContainText('הושלמו 2 קטעים');
    await expect(page.getByTestId('repair-note')).toContainText('74 מילים');
    await expect(page.getByTestId('run-report-badge')).toHaveText('התמלול רץ מוחלש');
    await expect(page.getByTestId('run-report-badge')).toHaveAttribute('title', /מנוע הדוברים נכשל/);

    await transcriptTab.click();

    // ── תצוגת קריאה: פסקה לכל רצף דיבור ──
    const paragraphs = page.getByTestId('reading-paragraph');
    await expect(paragraphs).toHaveCount(6);
    await expect(page.getByTestId('speaker-filter-chip')).toHaveCount(3);
    await expect(page.getByTestId('speaker-filter-all')).toContainText('6');

    // ── צבע לפי דובר ──
    const colorToggle = page.getByTestId('color-by-speaker-toggle');
    await expect(colorToggle).toHaveAttribute('data-state', 'checked');
    await expect(paragraphs.first()).toHaveAttribute('data-colored', 'true');
    const firstText = page.getByTestId('reading-text').first();
    const coloredClass = await firstText.getAttribute('class');
    expect(coloredClass).toContain('text-blue-700');

    // העיגול של מתג דולק נשאר בתוך המתג, גם בדף מימין לשמאל
    const thumbInside = await colorToggle.evaluate((el) => {
      const outer = el.getBoundingClientRect();
      const thumb = (el.firstElementChild as HTMLElement).getBoundingClientRect();
      return thumb.left >= outer.left - 1 && thumb.right <= outer.right + 1;
    });
    expect(thumbInside).toBe(true);

    await colorToggle.click();
    await expect(paragraphs.first()).toHaveAttribute('data-colored', 'false');
    expect(await firstText.getAttribute('class')).not.toContain('text-blue-700');
    await colorToggle.click();
    await expect(paragraphs.first()).toHaveAttribute('data-colored', 'true');

    // ── בחירה מרובה ──
    const chips = page.getByTestId('speaker-filter-chip');
    await chips.nth(0).click();
    await expect(paragraphs).toHaveCount(3);
    await expect(page.getByTestId('speaker-filter-summary')).toContainText('1 מתוך 3');
    await chips.nth(2).click();
    await expect(paragraphs).toHaveCount(4);
    await expect(page.getByTestId('speaker-filter-summary')).toContainText('2 מתוך 3');
    const shown = await paragraphs.evaluateAll((els) => [...new Set(els.map((e) => (e as HTMLElement).dataset.speaker))]);
    expect(shown.sort()).toEqual(['דובר 1', 'דובר 3']);
    await page.getByTestId('speaker-filter-clear').click();
    await expect(paragraphs).toHaveCount(6);

    // ── סיווג, וסינון לפי סיווג ──
    await page.getByTestId('speaker-classify-open').click();
    await page.getByTestId('speaker-classify-select').nth(1).click();
    await page.getByRole('option', { name: /תלמיד/ }).click();
    await page.keyboard.press('Escape');
    const roleChip = page.getByTestId('role-filter-chip');
    await expect(roleChip).toHaveCount(1);
    await expect(roleChip).toContainText('תלמיד');
    await roleChip.click();
    await expect(paragraphs).toHaveCount(2);
    const students = await paragraphs.evaluateAll((els) => [...new Set(els.map((e) => (e as HTMLElement).dataset.speaker))]);
    expect(students).toEqual(['דובר 2']);
    // סיווג ועוד דובר מסוים — האיחוד של שניהם
    await chips.nth(2).click();
    await expect(paragraphs).toHaveCount(3);
    await page.getByTestId('speaker-filter-clear').click();
    await expect(paragraphs).toHaveCount(6);

    // ── תצוגת עריכה ──
    await page.getByTestId('transcript-view-edit').click();
    const editView = page.getByTestId('speaker-edit-view');
    await expect(editView).toBeVisible();
    await expect(page.getByTestId('speaker-reading-view')).toHaveCount(0);
    await expect(editView).toHaveAttribute('dir', 'rtl');
    // טווח הזמנים נכתב משמאל לימין, כדי שלא יתהפך בתוך טקסט עברי
    await expect(editView.locator('span[dir="ltr"]').first()).toHaveText('0:00 – 0:03');

    // "ערוך זמן" נפתח מתחת לקטע שבו לחצו (עד 02.12.2026 נפתח בלשונית אחרת, ונראה שלא קרה דבר)
    await editView.getByRole('button', { name: 'ערוך זמן' }).nth(1).click();
    await expect(editView.getByText('עריכת גבולות — קטע #2')).toBeVisible();
    await editView.locator('input[type="number"]').fill('3.1');
    await editView.getByRole('button', { name: 'שמור', exact: true }).click();
    await expect(editView.getByText('עריכת גבולות')).toHaveCount(0);

    // הבחירה נשמרת
    expect(await page.evaluate(() => localStorage.getItem('diarization_transcript_view'))).toBe('edit');
    await page.getByTestId('transcript-view-read').click();
    await expect(page.getByTestId('speaker-reading-view')).toBeVisible();
  });
});
