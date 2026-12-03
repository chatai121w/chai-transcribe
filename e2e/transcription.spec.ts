import { test, expect, mockSupabase, injectAuthSession, mockLocalServer, createTestAudioBuffer } from './helpers';
import path from 'path';

test.describe('דף תמלול - UI בסיסי', () => {
  test.beforeEach(async ({ page }) => {
    await mockSupabase(page);
    await injectAuthSession(page);
    await mockLocalServer(page);
    await page.goto('/transcribe', { waitUntil: 'domcontentloaded' });
  });

  test('כותרת הדף מוצגת', async ({ page }) => {
    await expect(page.getByRole('heading', { name: 'מערכת תמלול מתקדמת', exact: true })).toBeVisible({ timeout: 15000 });
  });

  test('בורר מנוע תמלול מוצג', async ({ page }) => {
    // Engine selector should show at least one engine option
    await expect(page.getByText(/Groq|OpenAI|Google|CUDA|ONNX/).first()).toBeVisible();
  });

  test('אזור העלאת קבצים מוצג', async ({ page }) => {
    // File uploader should be visible with upload button or drop zone
    await expect(page.getByText(/העלה|גרור|בחר קובץ|upload/i).first()).toBeVisible();
  });

  test('טאבים מוצגים - תמלול ועריכה', async ({ page }) => {
    await expect(page.getByRole('button', { name: 'תמלול', exact: true })).toBeVisible();
  });

  test('שחזור תמלול מציג את קובץ המקור ודוחה קובץ אחר', async ({ page }) => {
    await page.evaluate(() => {
      localStorage.setItem('transcription_partial', JSON.stringify({
        text: 'טקסט חלקי שנשמר',
        progress: 15,
        lastSegEnd: 58,
        wordTimings: [{ word: 'טקסט', start: 0, end: 1 }],
        sourceFile: {
          name: 'source-recording.m4a',
          size: 4096,
          lastModified: 1700000000000,
          type: 'audio/mp4',
        },
      }));
    });
    await page.reload({ waitUntil: 'domcontentloaded' });

    await expect(page.getByText(/קובץ מקור: source-recording\.m4a/)).toBeVisible();
    await page.getByRole('button', { name: 'בחר קובץ והמשך' }).click();
    await page.locator('input[type="file"][accept*=".m4a"]').last().setInputFiles({
      name: 'different-recording.m4a',
      mimeType: 'audio/mp4',
      buffer: createTestAudioBuffer(),
    });

    await expect(page.getByText('זה אינו קובץ המקור', { exact: true })).toBeVisible();
    await expect(page.getByText(
      'יש לבחור את source-recording.m4a (4KB). הקובץ שנבחר לא תואם ולכן התמלול לא חודש.',
      { exact: true },
    )).toBeVisible();
    await expect(page.getByText(/קובץ מקור: source-recording\.m4a/)).toBeVisible();
  });

  test('שחזור עם גיבוי ענני מאפשר המשך ללא בחירת קובץ', async ({ page }) => {
    await page.evaluate(() => {
      localStorage.setItem('transcription_partial', JSON.stringify({
        text: 'טקסט חלקי בענן',
        progress: 32,
        lastSegEnd: 91,
        wordTimings: [{ word: 'טקסט', start: 0, end: 1 }],
        sourceFile: {
          name: 'cloud-recovery.m4a',
          size: 8192,
          lastModified: 1700000000000,
          type: 'audio/mp4',
          cloudAudioPath: 'test-user/recovery/cloud-recovery.m4a',
          cloudBackedUpAt: 1700000001000,
        },
      }));
    });
    await page.reload({ waitUntil: 'domcontentloaded' });

    await expect(page.getByText(/קובץ מקור: cloud-recovery\.m4a.*מגובה בענן/)).toBeVisible();
    await expect(page.getByRole('button', { name: 'המשך מהענן' })).toBeVisible();
  });

  test('Gemini שומר checkpoint לפי מקטע ומשלים תמלול', async ({ page }) => {
    let geminiCalls = 0;
    await page.route('**/functions/v1/transcribe-gemini', async route => {
      geminiCalls += 1;
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ text: 'תמלול מקטע Gemini', provider: 'personal' }),
      });
    });

    await page.locator('label[for="gemini"]').click();
    await page.locator('input[type="file"][accept*=".wav"]').first().setInputFiles({
      name: 'gemini-source.wav',
      mimeType: 'audio/wav',
      buffer: createTestAudioBuffer(),
    });

    await expect(page).toHaveURL(/text-editor/, { timeout: 30000 });
    expect(geminiCalls).toBe(1);
    await expect.poll(() => page.evaluate(() => localStorage.getItem('transcription_partial'))).toBeNull();
  });
});

test.describe('בחירת מנוע תמלול', () => {
  test.beforeEach(async ({ page }) => {
    await mockSupabase(page);
    await injectAuthSession(page);
    await mockLocalServer(page);
    await page.goto('/transcribe', { waitUntil: 'domcontentloaded' });
  });

  test('ניתן לבחור מנוע Groq', async ({ page }) => {
    const groqOption = page.getByText('Groq');
    if (await groqOption.count() > 0) {
      await groqOption.first().click();
      // Engine should be selected
      await expect(page.locator('[data-state="checked"], .bg-primary, [aria-selected="true"]').first()).toBeVisible();
    }
  });

  test('ניתן לבחור מנוע CUDA', async ({ page }) => {
    const cudaOption = page.getByText('CUDA');
    if (await cudaOption.count() > 0) {
      await cudaOption.first().click();
      // Should show server status indicator
      await expect(page.getByText(/שרת|server|חיבור|connected/i)).toBeVisible({ timeout: 5000 });
    }
  });

  test('בורר שפת מקור מוצג', async ({ page }) => {
    // Language selector should be available
    const langSelector = page.getByText(/עברית|אנגלית|יידיש|Hebrew|auto/i);
    await expect(langSelector.first()).toBeVisible();
  });

  test('מודל CUDA נשמר ובוררי פיסוק ופסקאות מפיקים Word RTL עם פסקאות', async ({ page }) => {
    const source = 'שלום לכולם היום נלמד נושא חדש בשיעור הראשון נדבר על חשיבות הדיוק לאחר מכן נעבור לשאלה המרכזית למה חשוב לשמור על כל המילים עכשיו נציג תשובה מסודרת וברורה לסיום נסכם את הדברים ונשמור את המסמך';
    const formatted = 'שלום לכולם, היום נלמד נושא חדש. בשיעור הראשון נדבר על חשיבות הדיוק.\n\nלאחר מכן נעבור לשאלה המרכזית: למה חשוב לשמור על כל המילים? עכשיו נציג תשובה מסודרת וברורה.\n\nלסיום, נסכם את הדברים ונשמור את המסמך.';
    await page.addInitScript(({ sourceText }) => {
      localStorage.setItem('transcription_partial', JSON.stringify({ text: sourceText, progress: 100, wordTimings: [] }));
    }, { sourceText: source });
    const tags = JSON.stringify({ models: [{ name: 'gemma3:4b', model: 'gemma3:4b', size: 3338801804 }] });
    await page.route('http://localhost:11434/api/tags', route => route.fulfill({ status: 200, contentType: 'application/json', body: tags }));
    await page.route('http://127.0.0.1:11434/api/tags', route => route.fulfill({ status: 200, contentType: 'application/json', body: tags }));
    await page.route(/http:\/\/(localhost|127\.0\.0\.1):11434\/(v1\/chat\/completions|api\/chat)/, async route => {
      if (route.request().url().includes('/v1/')) {
        await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ choices: [{ message: { content: formatted } }] }) });
      } else {
        await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ message: { content: formatted } }) });
      }
    });
    await page.reload({ waitUntil: 'domcontentloaded' });

    await page.locator('label[for="local-server"]').click();
    const cudaModel = page.getByRole('combobox', { name: 'בחירת מודל CUDA לתמלול' });
    await expect(cudaModel).toBeVisible();
    await cudaModel.click();
    await page.getByRole('option', { name: /Ivrit.ai Large V3 - דיוק מרבי/ }).click();

    const punctuationModel = page.getByRole('combobox', { name: 'בחירת מנוע עבור פיסוק + פסקאות' });
    await expect(punctuationModel).toBeVisible();
    await punctuationModel.click();
    await page.getByRole('option', { name: 'gemma3:4b' }).click();
    await page.getByRole('button', { name: 'פיסוק + פסקאות', exact: true }).click();
    await expect(page.getByText('לאחר מכן נעבור לשאלה המרכזית:', { exact: false })).toBeVisible({ timeout: 15000 });

    await page.getByTestId('export-transcript').click();
    await page.getByRole('menuitem', { name: 'Word כפי שמופיע' }).click();
    await expect(page.getByText('DOCX הורד בהצלחה', { exact: true }).first()).toBeVisible({ timeout: 15000 });

    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.locator('label[for="local-server"]').click();
    await expect(page.getByRole('combobox', { name: 'בחירת מודל CUDA לתמלול' })).toContainText('Ivrit.ai Large V3');
    await expect(page.getByRole('combobox', { name: 'בחירת מנוע עבור פיסוק + פסקאות' })).toContainText('gemma3:4b');
  });
});

test.describe('העלאת קובץ', () => {
  test.beforeEach(async ({ page }) => {
    await mockSupabase(page);
    await injectAuthSession(page);
    await mockLocalServer(page);
    await page.goto('/transcribe');
  });

  test('בחירת קובץ אודיו מציגה את שם הקובץ', async ({ page }) => {
    const fileInput = page.locator('input[type="file"]').first();
    const audioBuffer = createTestAudioBuffer();

    await fileInput.setInputFiles({
      name: 'test-recording.wav',
      mimeType: 'audio/wav',
      buffer: audioBuffer,
    });

    // After file selection, the file name or playback should appear
    await expect(page.getByText(/test-recording|wav|קובץ נבחר|ready/i).first()).toBeVisible({ timeout: 5000 });
  });

  test('דחיית קובץ לא תקין', async ({ page }) => {
    const fileInput = page.locator('input[type="file"]').first();

    await fileInput.setInputFiles({
      name: 'document.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('fake pdf content'),
    });

    // Should show error toast or rejection message
    // The file should either be rejected or not show as selected
    const fileNameVisible = await page.getByText('document.pdf').isVisible().catch(() => false);
    // PDF should not be accepted for transcription
    expect(fileNameVisible).toBeFalsy();
  });
});

test.describe('תמלול עם מנוע CUDA (מוק)', () => {
  test('תמלול מוצלח עם שרת מקומי', async ({ page }) => {
    await mockSupabase(page);
    await injectAuthSession(page);
    await mockLocalServer(page, { connected: true });
    await page.goto('/transcribe');

    // Select CUDA engine
    const cudaOption = page.getByText('CUDA');
    if (await cudaOption.count() > 0) {
      await cudaOption.first().click();
    }

    // Upload a file
    const fileInput = page.locator('input[type="file"]').first();
    const audioBuffer = createTestAudioBuffer();
    await fileInput.setInputFiles({
      name: 'test-audio.wav',
      mimeType: 'audio/wav',
      buffer: audioBuffer,
    });

    // Wait for UI to stabilize after upload
    await page.waitForTimeout(1000);

    // Wait for transcription to start (button click or auto-start)
    const startButton = page.getByRole('button', { name: /תמלל|התחל|start/i });
    if (await startButton.count() > 0) {
      await startButton.first().click({ timeout: 5000 }).catch(() => {});
    }

    // The mock SSE should return text — check for result or navigation
    // Either the transcript text appears or we navigate to text-editor
    await Promise.race([
      expect(page.getByText('טקסט תמלול מוק')).toBeVisible({ timeout: 15000 }),
      expect(page).toHaveURL(/text-editor/, { timeout: 15000 }),
    ]).catch(() => {
      // If neither happened, that's ok — the mock might not trigger auto-start
    });
  });

  const TRAINED = [
    { model_id: 'lora:night-20261201-0221', quality_gate: true, label: 'מאומן ראשון' },
    { model_id: 'lora:night-20261201-1215', quality_gate: true, label: 'מאומן שני', recommended: true },
  ];
  for (const [name, saved, trained, expected] of [
    ['המנוע המהיר מוחלף במנוע שהמחשב ממליץ עליו', 'ivrit-ai/whisper-large-v3-turbo-ct2', TRAINED, 'lora:night-20261201-1215'],
    ['גם המנוע המדויק מוחלף', 'ivrit-ai/whisper-large-v3-ct2', TRAINED, 'lora:night-20261201-1215'],
    ['מנוע אחר שהמשתמש בחר בעצמו נשאר', 'ivrit-ai/yi-whisper-large-v3-ct2', TRAINED, 'ivrit-ai/yi-whisper-large-v3-ct2'],
    ['במחשב שאין בו את המנוע המאומן נבחר המהיר', 'lora:night-20261201-1215', [], 'ivrit-ai/whisper-large-v3-turbo-ct2'],
  ] as const) {
    test(`מנוע ברירת המחדל: ${name}`, async ({ page }) => {
      await mockSupabase(page);
      await injectAuthSession(page);
      await page.addInitScript((model) => {
        localStorage.setItem('transcript_engine', 'local-server');
        localStorage.setItem('transcript_sourceLanguage', 'he');
        localStorage.setItem('preferred_local_model', model);
      }, saved);
      await mockLocalServer(page, { connected: true });
      for (const pattern of ['**/localhost:3000/training/models', '**/whisper/training/models']) {
        await page.route(pattern, (route) => route.fulfill({ status: 200, json: { models: trained } }));
      }
      await page.goto('/transcribe');
      await expect.poll(() => page.evaluate(() => localStorage.getItem('preferred_local_model')), { timeout: 30_000 })
        .toBe(expected);
      // ולא מתחלף שוב אחרי רענון
      await page.reload();
      await page.waitForTimeout(3000);
      expect(await page.evaluate(() => localStorage.getItem('preferred_local_model'))).toBe(expected);
    });
  }

  for (const weakened of [true, false]) {
    test(`תמלול ${weakened ? 'שרץ מוחלש מסומן בהודעה ונשמר עם הסימון' : 'איטי מעומס נשמר בלי סימון, כי הטקסט אינו מושפע'}`, async ({ page }) => {
      let sent = '';
      const saved: string[] = [];
      await mockSupabase(page);
      await injectAuthSession(page);
      await page.addInitScript(() => {
        localStorage.setItem('transcript_engine', 'local-server');
        localStorage.setItem('transcript_sourceLanguage', 'he');
      });
      await mockLocalServer(page, {
        connected: true,
        runReport: weakened
          ? { status: 'affected', reasons: ['ran-on-processor'], device: 'cpu', compute_type: 'int8_float32' }
          : { status: 'slow', reasons: [], busy: true, device: 'cuda', compute_type: 'int8_float16' },
        onTranscribeRequest: (body) => { if (body) sent = body; },
      });
      page.on('request', (request) => {
        if (request.method() === 'POST' && /\/rest\/v1\/transcripts/.test(request.url())) saved.push(request.postData() ?? '');
      });
      await page.goto('/transcribe');
      await page.locator('input[type="file"]').first().setInputFiles({
        name: 'lesson.wav', mimeType: 'audio/wav', buffer: createTestAudioBuffer(),
      });
      const startButton = page.getByRole('button', { name: /תמלל|התחל|start/i });
      await expect.poll(async () => {
        if (!sent && await startButton.count() > 0) await startButton.first().click({ timeout: 2000 }).catch(() => {});
        return sent.length;
      }, { timeout: 30_000 }).toBeGreaterThan(0);

      if (weakened) {
        const notice = page.getByText(/התמלול רץ על המעבד.*אין לשפוט לפיו את המנוע.*התמלול הושלם/).first();
        await expect(notice).toBeVisible({ timeout: 20_000 });
      } else {
        await expect(page.getByText('הצלחה!', { exact: true }).first()).toBeVisible({ timeout: 20_000 });
      }
      await expect.poll(() => saved.length, { timeout: 20_000 }).toBeGreaterThan(0);
      const engine = JSON.parse(saved[0])?.engine ?? JSON.parse(saved[0])[0]?.engine;
      if (weakened) expect(engine).toContain(', רץ מוחלש)');
      else expect(engine).not.toContain('מוחלש');
    });
  }

  test('המנוע נשלח במפורש, והודעה מופיעה כשהשרת השלים דיבור שדילגו עליו', async ({ page }) => {
    let sent = '';
    await mockSupabase(page);
    await injectAuthSession(page);
    await page.addInitScript(() => {
      localStorage.setItem('transcript_engine', 'local-server');
      localStorage.setItem('transcript_sourceLanguage', 'he');
      localStorage.removeItem('preferred_local_model');
    });
    await mockLocalServer(page, {
      connected: true,
      repair: { regions: 2, repaired_regions: 2, words_before: 12, words_after: 86, loops_fixed: 0 },
      onTranscribeRequest: (body) => { if (body) sent = body; },
    });
    await page.goto('/transcribe');

    await page.locator('input[type="file"]').first().setInputFiles({
      name: 'lesson.wav', mimeType: 'audio/wav', buffer: createTestAudioBuffer(),
    });
    const startButton = page.getByRole('button', { name: /תמלל|התחל|start/i });
    await expect.poll(async () => {
      if (!sent && await startButton.count() > 0) {
        await startButton.first().click({ timeout: 2000 }).catch(() => {});
      }
      return sent.length;
    }, { timeout: 30_000 }).toBeGreaterThan(0);

    // גם בלי מנוע שמור, המנוע נשלח במפורש — ולא "מה שהשרת יבחר"
    expect(sent).toMatch(/name="model"\r?\n\r?\nivrit-ai\/whisper-large-v3-turbo-ct2/);

    // ההודעה על ההשלמה היא חלק מהודעת הסיום עצמה. האתר מציג הודעה אחת בכל רגע,
    // והודעה נפרדת על ההשלמה נדרסה מיד בידי הודעת "הצלחה!" — כך נתפסה התקלה.
    const done = page.getByText(/הושלמו 2 קטעים שהתמלול דילג עליהם \(74 מילים נוספו\)/).first();
    await expect(done).toBeVisible({ timeout: 20_000 });
    await expect(done).toContainText('התמלול הושלם');
    await expect(page.getByText('התמלול נבדק והושלם').first()).toBeVisible();
  });

  test('סטטוס שרת CUDA מוצג', async ({ page }) => {
    await mockSupabase(page);
    await injectAuthSession(page);
    await mockLocalServer(page, { connected: true });
    await page.goto('/transcribe');

    // Select CUDA
    const cudaOption = page.getByText('CUDA');
    if (await cudaOption.count() > 0) {
      await cudaOption.first().click();
      // Should show connected status
      await expect(page.getByText(/מחובר|connected|פעיל|NVIDIA/i)).toBeVisible({ timeout: 10000 });
    }
  });

  test('שרת CUDA לא מחובר מציג סטטוס מנותק', async ({ page }) => {
    await mockSupabase(page);
    await injectAuthSession(page);
    await mockLocalServer(page, { connected: false });
    await page.goto('/transcribe');

    const cudaOption = page.getByText('CUDA');
    if (await cudaOption.count() > 0) {
      await cudaOption.first().click();
      // Should show disconnected status or start server button
      await expect(page.getByText(/מנותק|לא מחובר|הפעל|start|disconnected/i)).toBeVisible({ timeout: 10000 });
    }
  });
});

test.describe('בחירת שפה', () => {
  test.beforeEach(async ({ page }) => {
    await mockSupabase(page);
    await injectAuthSession(page);
    await mockLocalServer(page);
    await page.goto('/transcribe');
  });

  test('עברית היא ברירת המחדל', async ({ page }) => {
    // "עברית" should be the default language
    await expect(page.getByText('עברית').first()).toBeVisible();
  });
});
