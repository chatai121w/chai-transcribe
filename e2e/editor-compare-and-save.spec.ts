import { test, expect, injectAuthSession, mockLocalServer, mockSupabase, MOCK_TRANSCRIPTS, MOCK_USER } from './helpers';
import type { Page } from '@playwright/test';

/*
  בדיקות ליכולות ולתיקונים שנוספו לעורך ב-01.12.2026:
  מצב ההשוואה לגרסה אחרת בתוך העורך, שמירה בקיצור המקלדת, כפתור השמירה הראשי,
  ייצוא לקובץ להדפסה, לשונית "לשון הקודש", והאישור לפני מחיקת כל המילים הכפולות.

  כל הפניות לענן מדומות כאן. התמלול הפעיל הוא tr-002 (החדש ביותר ברשימה), ולכן
  העורך טוען אותו לבד כשאין טיוטה שמורה בדפדפן.
*/

/**
 * המתנה לטעינה הראשונה של העורך. בהרצה שבה שרת הפיתוח עוד לא בנה את הדף, הבדיקה
 * הראשונה בכל תהליך חיכתה יותר מדקה (נמדד: 1.3 דקות), ונכשלה על המתנה של חצי דקה.
 */
const FIRST_LOAD_TIMEOUT = 120_000;
const TRANSCRIPT_ID = 'tr-002';
const EDITED_TEXT = 'זהו תמלול שני לבדיקת המערכת החדשה היום';
const EDITED_WORDS = EDITED_TEXT.split(' ');

/** גרסה בענן שנבדלת בשלוש מילים: שני→שלישי, המערכת→המערכות, היום→הערב. */
const VERSION_THREE_DIFFS = {
  id: 'ver-three-diffs',
  text: 'זהו תמלול שלישי לבדיקת המערכות החדשה הערב',
  action_label: 'גרסה מתוקנת',
};
/** גרסה נוספת, כדי שתהיה באמת בחירה בבורר (גרסה יחידה נבחרת לבד). */
const VERSION_ONE_DIFF = {
  id: 'ver-one-diff',
  text: 'זהו תמלול שני לבדיקת המערכת הישנה היום',
  action_label: 'גרסה ישנה',
};

type PatchRecord = Record<string, unknown>;

interface EditorSetup {
  /** טקסט התמלול בענן. ברירת המחדל: הטקסט עם שבע המילים. */
  text?: string;
  /** האם עדכון התמלול בענן נכשל. */
  failTranscriptUpdate?: boolean;
  /** גרסאות שמוחזרות מטבלת הגרסאות. */
  versions?: Array<{ id: string; text: string; action_label: string }>;
}

/**
 * מכין את העורך: משתמש מחובר, תמלול עם תזמונים, גרסאות בענן, ורישום של כל בקשות
 * העדכון לתמלול. מחזיר את רשימת גופי הבקשות לעדכון.
 */
async function prepareEditor(page: Page, setup: EditorSetup = {}) {
  const text = setup.text ?? EDITED_TEXT;
  const words = text.split(/\s+/).filter(Boolean);
  const timings = words.map((word, index) => ({ word, start: index * 0.5, end: index * 0.5 + 0.45, probability: 0.95 }));
  const transcripts = MOCK_TRANSCRIPTS.map((item) => item.id === TRANSCRIPT_ID
    ? { ...item, text, edited_text: null, word_timings: timings, updated_at: item.created_at }
    : item);

  await mockSupabase(page, { transcripts: transcripts as typeof MOCK_TRANSCRIPTS });
  await injectAuthSession(page);
  await mockLocalServer(page);

  const patches: PatchRecord[] = [];
  // נרשם אחרי ההדמיה הכללית ולכן קודם לה
  await page.route('**/rest/v1/transcripts**', async (route) => {
    const method = route.request().method();
    if (method === 'GET') return route.fulfill({ status: 200, json: transcripts });
    if (method === 'PATCH') {
      patches.push((route.request().postDataJSON() || {}) as PatchRecord);
      if (setup.failTranscriptUpdate) {
        return route.fulfill({ status: 500, json: { message: 'שגיאה מדומה בענן', code: 'XX000', details: null, hint: null } });
      }
      return route.fulfill({ status: 204, body: '' });
    }
    return route.fallback();
  });

  const versions = (setup.versions ?? [VERSION_THREE_DIFFS, VERSION_ONE_DIFF]).map((version, index) => ({
    id: version.id,
    transcript_id: TRANSCRIPT_ID,
    user_id: MOCK_USER.id,
    text: version.text,
    source: 'manual',
    engine_label: null,
    action_label: version.action_label,
    version_number: index + 1,
    word_count: version.text.split(/\s+/).length,
    created_at: new Date(Date.now() - (index + 1) * 60_000).toISOString(),
  }));
  let insertedVersions = 0;
  const savedVersions: PatchRecord[] = [];
  await page.route('**/rest/v1/transcript_versions**', async (route) => {
    const method = route.request().method();
    if (method === 'GET') return route.fulfill({ status: 200, json: versions });
    if (method === 'POST') {
      insertedVersions += 1;
      const body = (route.request().postDataJSON() || {}) as Record<string, unknown>;
      savedVersions.push(body);
      return route.fulfill({
        status: 201,
        json: { ...body, id: `ver-saved-${insertedVersions}`, word_count: null, created_at: new Date().toISOString() },
      });
    }
    return route.fulfill({ status: 200, json: [] });
  });

  return { patches, savedVersions };
}

/**
 * רושם כל הודעה קופצת שמופיעה. בעורך מוצגת רק הודעה אחת בכל רגע, והודעה מאוחרת
 * מחליפה את הקודמת — לכן בלי הרישום אי אפשר לדעת אם הופיעה הודעה שגויה ונעלמה.
 */
async function recordToasts(page: Page) {
  await page.addInitScript(() => {
    const seen: string[] = [];
    (window as unknown as { __seenToasts: string[] }).__seenToasts = seen;
    const observer = new MutationObserver((mutations) => {
      for (const mutation of mutations) {
        mutation.addedNodes.forEach((node) => {
          if (!(node instanceof HTMLElement)) return;
          const items = node.matches('li') ? [node] : Array.from(node.querySelectorAll('li'));
          for (const item of items) {
            if (item.closest('[role="region"]')) seen.push((item.textContent || '').trim());
          }
        });
      }
    });
    const start = () => observer.observe(document.documentElement, { childList: true, subtree: true });
    if (document.documentElement) start();
    else document.addEventListener('DOMContentLoaded', start);
  });
}

async function seenToasts(page: Page): Promise<string[]> {
  return page.evaluate(() => (window as unknown as { __seenToasts?: string[] }).__seenToasts ?? []);
}

/** המילים שמוצגות בעמודת הטקסט הנערך (העמודה הימנית) בזמן מצב ההשוואה. */
async function editedColumnWords(page: Page): Promise<string[]> {
  return page.locator('[data-word-index]').evaluateAll((elements) =>
    elements.map((element) => (element.textContent || '').trim()));
}

/** פותח את מצב ההשוואה ובוחר בגרסה עם שלושת ההבדלים. */
async function openCompareWithVersion(page: Page) {
  const openButton = page.getByTestId('open-version-compare');
  await expect(openButton).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT });
  await openButton.click();
  const compare = page.getByTestId('editor-version-compare');
  await expect(compare).toBeVisible();
  await compare.getByRole('combobox', { name: 'גרסה להשוואה' }).selectOption(VERSION_THREE_DIFFS.id);
  await expect(compare.getByTestId('compare-difference-count')).toHaveText('הבדל 1 מתוך 3');
  return compare;
}

test.describe('עורך — השוואה לגרסה ושמירה', () => {
  test('מצב ההשוואה: בחירת גרסה, לקיחת נוסח, ביטול וסיום', async ({ page }) => {
    await prepareEditor(page);
    await page.goto('/text-editor');

    const compare = await openCompareWithVersion(page);
    await expect(page.getByTestId('open-version-compare')).toHaveCount(0);
    // כפתורי הנעילה של שתי העמודות נשארים גם במצב ההשוואה
    await expect(page.getByRole('button', { name: 'פתוח', exact: true })).toHaveCount(2);

    // לפני הלקיחה: עמודת הטקסט הנערך מציגה את הטקסט כמו שהוא
    await expect.poll(() => editedColumnWords(page)).toEqual(EDITED_WORDS);

    // ההבדל הראשון הוא "שני" מול "שלישי"
    const selected = compare.getByTestId('compare-selected-difference');
    await expect(selected).toContainText('שני');
    await expect(selected).toContainText('שלישי');
    await selected.getByRole('button', { name: 'קח את הנוסח מהגרסה' }).click();

    // רק המילה הזאת השתנתה, והמונה ירד באחד
    const afterTake = [...EDITED_WORDS];
    afterTake[2] = 'שלישי';
    await expect.poll(() => editedColumnWords(page)).toEqual(afterTake);
    await expect(compare.getByTestId('compare-difference-count')).toHaveText('הבדל 1 מתוך 2');

    // ביטול מחזיר את המילה ואת המונה
    await compare.getByRole('button', { name: 'בטל את הלקיחה האחרונה' }).click();
    await expect.poll(() => editedColumnWords(page)).toEqual(EDITED_WORDS);
    await expect(compare.getByTestId('compare-difference-count')).toHaveText(/מתוך 3$/);

    // סיום ההשוואה סוגר את הרכיב ומחזיר את הכפתור
    await compare.getByRole('button', { name: 'סיום ההשוואה' }).click();
    await expect(page.getByTestId('editor-version-compare')).toHaveCount(0);
    await expect(page.getByTestId('open-version-compare')).toBeVisible();
    await expect(page.getByRole('button', { name: 'פתוח', exact: true })).toHaveCount(2);
  });

  test('תמלול ארוך: השוואה לגרסה ליד העורך המהיר, לקיחה, ביטול והקלדה', async ({ page }) => {
    const words = Array.from({ length: 3000 }, (_, i) => `מילה${i}`);
    const other = words.map((word, i) => (i === 1500 ? 'נוסחאחר' : i === 2900 ? 'סוףאחר' : word)).join(' ');
    await prepareEditor(page, { text: words.join(' '), versions: [{ id: 'ver-long', text: other, action_label: 'גרסה ארוכה' }] });
    await page.goto('/text-editor');
    const open = page.getByTestId('open-fast-compare');
    await expect(open).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT });
    const box = page.getByLabel('עריכת התמלול');
    const perKey = async (label: string, typed: string) => {
      await box.click();
      await page.keyboard.press('Control+End');
      const started = Date.now();
      await page.keyboard.type(typed, { delay: 0 });
      await expect(box).toHaveValue(new RegExp(`${typed}$`));
      const ms = (Date.now() - started) / typed.length;
      console.log(`[מדידה] ${label}: ${Math.round(ms)} מילישניות לתו`);
      return ms;
    };
    const plain = await perKey('עורך מהיר בלי השוואה', ' קודםבליהשוואה');
    await box.fill(words.join(' '));
    await open.click();
    const compare = page.getByTestId('editor-version-compare');
    await expect(compare.getByTestId('compare-difference-count')).toHaveText('הבדל 1 מתוך 2');

    // התיבה נגללת אל ההבדל שנבחר, והמיקוד נשאר על הכפתור
    await compare.getByRole('button', { name: 'ההבדל הבא' }).click();
    await expect.poll(() => box.evaluate((el) => el.scrollTop / (el.scrollHeight - el.clientHeight))).toBeGreaterThan(0.9);
    expect(await box.evaluate((el) => document.activeElement === el)).toBe(false);
    await compare.getByRole('button', { name: 'ההבדל הקודם' }).click();
    await expect.poll(() => box.evaluate((el) => Math.round(10 * el.scrollTop / (el.scrollHeight - el.clientHeight)))).toBe(5);

    await compare.getByRole('button', { name: 'קח את הנוסח מהגרסה' }).click();
    await expect.poll(() => box.inputValue().then((value) => value.split(' ')[1500])).toBe('נוסחאחר');
    expect((await box.inputValue()).split(' ')).toHaveLength(3000);
    await compare.getByRole('button', { name: 'בטל את הלקיחה האחרונה' }).click();
    await expect.poll(() => box.inputValue()).toBe(words.join(' '));

    // ההקלדה נשארת מהירה גם כשההשוואה פתוחה
    expect(await perKey('עורך מהיר עם השוואה', ' עודמשפטקצר')).toBeLessThan(plain * 2 + 40);

    await compare.getByRole('button', { name: 'סיום ההשוואה' }).click();
    await expect(compare).toHaveCount(0);
    await expect(open).toBeVisible();
  });

  test('עריכה חופשית: הקלדה שומרת על הפסקאות, ועדכון מבחוץ מוצג גם אחרי שינוי עיצוב', async ({ page }) => {
    const text = 'פסקה ראשונה כאן\nפסקה שנייה כאן\n\nפסקה שלישית';
    await prepareEditor(page, { text, versions: [{ id: 'ver-other', text: 'נוסח אחר לגמרי', action_label: 'אחר' }] });
    await page.addInitScript(() => localStorage.setItem('sync_mirror_precise_align', '0'));
    await page.goto('/text-editor');
    const rich = page.locator('[contenteditable="true"]').first();
    await expect(rich).toContainText('פסקה שלישית', { timeout: FIRST_LOAD_TIMEOUT });
    const saved = () => page.evaluate(() => localStorage.getItem('current_editing_text'));
    await rich.click();
    await page.keyboard.press('Control+End');
    await page.keyboard.type('!');
    await expect.poll(saved).toBe(`${text}!`);
    await page.keyboard.press('Enter');
    await page.keyboard.type('שורה חדשה');
    await expect.poll(saved).toBe(`${text}!\nשורה חדשה`);

    // הדגשה אינה משנה את הטקסט. אחריה, טעינת גרסה חייבת להחליף את מה שמוצג
    await page.keyboard.press('Control+a');
    await page.keyboard.press('Control+b');
    await expect.poll(saved).toBe(`${text}!\nשורה חדשה`);
    await page.getByRole('tab', { name: 'היסטוריה' }).click();
    const row = page.locator('[role=tabpanel][data-state=active] .cursor-pointer').filter({ hasText: 'נוסח אחר לגמרי' });
    await row.getByRole('button', { name: 'שחזר' }).click();
    await page.getByRole('tab', { name: 'עורך טקסט' }).click();
    const restored = page.locator('[contenteditable="true"]').first();
    await expect(restored).toHaveText('נוסח אחר לגמרי');
    // גרסת ההקלדה נשמרת שתי שניות אחרי התו האחרון, ואסור לה לדרוס את השחזור
    await page.waitForTimeout(3000);
    await expect(restored).toHaveText('נוסח אחר לגמרי');
  });

  test('עריכה חופשית: שום תו לא אובד ברענון מיידי, בשליטה+S ובמעבר לשונית', async ({ page }) => {
    const { patches } = await prepareEditor(page, { versions: [] });
    await page.addInitScript(() => localStorage.setItem('sync_mirror_precise_align', '0'));
    await page.goto('/text-editor');
    const rich = () => page.locator('[contenteditable="true"]').first();
    await expect(rich()).toContainText('לבדיקת', { timeout: FIRST_LOAD_TIMEOUT });
    const typeAtEnd = async (typed: string) => {
      await rich().click();
      await page.keyboard.press('Control+End');
      await page.keyboard.type(typed, { delay: 0 });
    };
    // שליטה+S מיד אחרי התו האחרון, בלי לחכות
    await typeAtEnd(' ראשון');
    await page.keyboard.press('Control+s');
    await expect.poll(() => patches.map((patch) => patch.edited_text)).toContain(`${EDITED_TEXT} ראשון`);
    // מעבר לשונית
    await typeAtEnd(' שני');
    await page.getByRole('tab', { name: 'סיכום' }).click();
    await page.getByRole('tab', { name: 'עורך טקסט' }).click();
    await expect(rich()).toHaveText(`${EDITED_TEXT} ראשון שני`);
    // רענון מיד אחרי התו האחרון
    await typeAtEnd(' שלישי');
    await page.reload();
    await expect(rich()).toHaveText(`${EDITED_TEXT} ראשון שני שלישי`, { timeout: FIRST_LOAD_TIMEOUT });
  });

  test('עריכה חופשית: תיקון בכל הטקסט, השמעה ממילה, וביטול כל השינויים', async ({ page }) => {
    const text = 'רש"י אמר כך\nואחר כך רש"י, אמר שוב';
    await prepareEditor(page, { text, versions: [] });
    await page.goto('/text-editor');
    // הכפתור מחליף את "עריכה מלאה" הישנה
    const toggle = page.getByRole('button', { name: 'עריכה חופשית', exact: true });
    const words = page.getByRole('button', { name: 'תצוגת מילים', exact: true });
    await expect(toggle.or(words)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT });
    // עורך שנפתח לפני שהתמלול נטען מתחיל בעריכה חופשית; לחיצה אחת מחזירה לתצוגת המילים
    if (await words.isVisible()) await words.click();
    await expect(toggle).toBeVisible();
    await expect(page.getByRole('button', { name: 'עריכה מלאה' })).toHaveCount(0);
    await toggle.click();
    const rich = page.locator('[contenteditable="true"]').first();
    await expect(rich).toContainText('אמר שוב');
    const saved = () => page.evaluate(() => localStorage.getItem('current_editing_text'));
    const rightClick = async (word: string) => {
      const point = await rich.evaluate((el, target) => {
        const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
        while (walker.nextNode()) {
          const at = (walker.currentNode.nodeValue || '').indexOf(target);
          if (at < 0) continue;
          const range = document.createRange();
          range.setStart(walker.currentNode, at); range.setEnd(walker.currentNode, at + target.length);
          range.startContainer.parentElement?.scrollIntoView({ block: 'center' });
          const box = range.getBoundingClientRect();
          return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
        }
        return null;
      }, word);
      await page.mouse.click(point!.x, point!.y, { button: 'right' });
    };

    await rightClick('שוב');
    await expect(page.getByRole('menuitem', { name: 'השמע מהמילה הזו' })).toBeVisible();
    await page.keyboard.press('Escape');
    // התפריט מחזיר את הסמן לעורך רגע אחרי שנסגר; פתיחה לפני כן נסגרת מיד
    await expect(page.getByRole('menu')).toHaveCount(0);
    await expect(rich).toBeFocused();

    await rightClick('רש"י');
    await page.getByRole('menuitem', { name: 'תקן בכל הטקסט' }).click();
    const input = page.getByRole('menu').last().getByRole('textbox');
    await expect(input).toHaveValue('רש"י');
    await input.fill('רבינו');
    await input.press('Enter');
    await expect.poll(saved).toBe('רבינו אמר כך\nואחר כך רבינו, אמר שוב');

    page.once('dialog', (dialog) => dialog.accept());
    await page.getByRole('button', { name: 'בטל את כל השינויים מאז הכניסה' }).click();
    await expect.poll(saved).toBe(text);
    await expect(words).toBeVisible();
  });

  test('שליטה+S בלי שינוי מודיעה שהכול כבר שמור ואינה שולחת עדכון', async ({ page }) => {
    const { patches } = await prepareEditor(page);
    await recordToasts(page);
    await page.goto('/text-editor');
    await expect(page.getByTestId('open-version-compare')).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT });

    await page.keyboard.press('Control+s');
    await expect(page.getByText('הכול כבר שמור', { exact: true })).toBeVisible();
    expect(patches).toHaveLength(0);
    expect((await seenToasts(page)).some((text) => text.includes('העריכה נשמרה'))).toBe(false);
  });

  test('שליטה+S אחרי לקיחת נוסח שומרת את העריכה בלי להחליף את המקור', async ({ page }) => {
    const { patches } = await prepareEditor(page);
    await recordToasts(page);
    await page.goto('/text-editor');

    const compare = await openCompareWithVersion(page);
    await compare.getByTestId('compare-selected-difference').getByRole('button', { name: 'קח את הנוסח מהגרסה' }).click();
    await expect(compare.getByTestId('compare-difference-count')).toHaveText('הבדל 1 מתוך 2');

    await page.keyboard.press('Control+s');
    await expect(page.getByText('העריכה נשמרה', { exact: true })).toBeVisible();

    const expectedText = EDITED_TEXT.replace('שני', 'שלישי');
    expect(patches.length).toBeGreaterThan(0);
    expect(patches.some((body) => body.edited_text === expectedText)).toBe(true);
    // המקור אינו מוחלף: אף בקשת עדכון אינה כוללת את השדה text
    for (const body of patches) expect(body).not.toHaveProperty('text');
    expect((await seenToasts(page)).some((text) => text.includes('השמירה לענן נכשלה'))).toBe(false);
  });

  test('שליטה+S כשהענן מחזיר שגיאה מודיעה שהשמירה לענן נכשלה', async ({ page }) => {
    const { patches } = await prepareEditor(page, { failTranscriptUpdate: true });
    await recordToasts(page);
    await page.goto('/text-editor');

    const compare = await openCompareWithVersion(page);
    await compare.getByTestId('compare-selected-difference').getByRole('button', { name: 'קח את הנוסח מהגרסה' }).click();
    await expect(compare.getByTestId('compare-difference-count')).toHaveText('הבדל 1 מתוך 2');

    await page.keyboard.press('Control+s');
    await expect(page.getByText('השמירה לענן נכשלה', { exact: true })).toBeVisible();
    expect(patches.length).toBeGreaterThan(0);
    expect((await seenToasts(page)).some((text) => text.includes('העריכה נשמרה'))).toBe(false);
  });

  /*
    התקלה שהבדיקה הזאת שומרת עליה (נמצאה בכתיבתה ותוקנה, 01.12.2026): פונקציית עדכון התמלול
    מעדכנת את הרשימה שבזיכרון עוד לפני שהענן ענה. אחרי כישלון העריכה נראתה שמורה, ושליטה+S
    נוספת הודיעה "הכול כבר שמור" בלי לשלוח שום בקשה — אף שהעריכה לא הגיעה לענן.
  */
  test('שליטה+S חוזרת אחרי כישלון מנסה שוב, ואינה מודיעה שהכול כבר שמור', async ({ page }) => {
    const { patches } = await prepareEditor(page, { failTranscriptUpdate: true });
    await recordToasts(page);
    await page.goto('/text-editor');

    const compare = await openCompareWithVersion(page);
    await compare.getByTestId('compare-selected-difference').getByRole('button', { name: 'קח את הנוסח מהגרסה' }).click();
    await expect(compare.getByTestId('compare-difference-count')).toHaveText('הבדל 1 מתוך 2');

    await page.keyboard.press('Control+s');
    await expect(page.getByText('השמירה לענן נכשלה', { exact: true })).toBeVisible();
    await expect.poll(() => patches.length).toBeGreaterThan(0);
    const patchesAfterFirst = patches.length;

    // העריכה לא הגיעה לענן, ולכן לחיצה נוספת חייבת לנסות שוב
    await page.keyboard.press('Control+s');
    await expect.poll(() => patches.length).toBeGreaterThan(patchesAfterFirst);
    expect((await seenToasts(page)).some((text) => text.includes('הכול כבר שמור'))).toBe(false);
  });

  test('כפתור השמירה הראשי: כשהענן נכשל מופיעה הודעת כישלון בלבד', async ({ page }) => {
    const { patches } = await prepareEditor(page, { failTranscriptUpdate: true });
    await recordToasts(page);
    await page.goto('/text-editor');

    const saveButton = page.getByTitle('שמור — מקומי + ענן יחד');
    await expect(saveButton).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT });
    await saveButton.click();

    await expect(page.getByText('השמירה לענן נכשלה', { exact: true })).toBeVisible();
    await expect.poll(() => patches.some((body) => 'text' in body)).toBe(true);
    const toasts = await seenToasts(page);
    expect(toasts.some((text) => text.includes('נשמר ✓'))).toBe(false);
    expect(toasts.some((text) => text.includes('נשמר והוחלף במקור'))).toBe(false);
  });

  test('כפתור השמירה הראשי: כשהעדכון מצליח מופיעה הודעה אחת בלבד', async ({ page }) => {
    const { patches } = await prepareEditor(page);
    await recordToasts(page);
    await page.goto('/text-editor');

    const saveButton = page.getByTitle('שמור — מקומי + ענן יחד');
    await expect(saveButton).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT });
    await saveButton.click();

    // התאמה מדויקת: ספריית ההודעות מוסיפה לרגע עותק נסתר של ההודעה לקוראי מסך
    await expect(page.getByText('נשמר והוחלף במקור ✅', { exact: true })).toBeVisible();
    await expect.poll(() => patches.some((body) => body.text === EDITED_TEXT)).toBe(true);
    // ההודעה "נשמר ✓" הייתה נשלחת מיד אחרי זו, באותו מהלך שמירה; הרשומה כוללת אותה אם הופיעה
    const toasts = await seenToasts(page);
    expect(toasts.filter((text) => text.includes('נשמר והוחלף במקור'))).toHaveLength(1);
    expect(toasts.some((text) => text.includes('נשמר ✓'))).toBe(false);
    expect(toasts.some((text) => text.includes('השמירה לענן נכשלה'))).toBe(false);
  });

  test('ייצוא לקובץ להדפסה פותח חלון עם הטקסט העברי מימין לשמאל', async ({ page }) => {
    await prepareEditor(page);
    // חלון ההדפסה של הדפדפן עוצר את הדף. הפונקציה שפותחת חלונות עטופה כאן, כך שבחלון
    // החדש ההדפסה אינה עושה כלום — ונספרת, כדי לוודא שהיא אכן הופעלה.
    await page.addInitScript(() => {
      const state = window as unknown as { __printCalls: number };
      state.__printCalls = 0;
      const originalOpen = window.open.bind(window);
      window.open = ((...args: Parameters<typeof window.open>) => {
        const opened = originalOpen(...args);
        if (opened) {
          try {
            opened.print = () => { state.__printCalls += 1; };
          } catch { /* חלון ממקור אחר */ }
        }
        return opened;
      }) as typeof window.open;
    });
    await page.goto('/text-editor');

    const exportButton = page.getByTestId('export-transcript').first();
    await expect(exportButton).toBeEnabled({ timeout: FIRST_LOAD_TIMEOUT });
    await exportButton.click();
    const pdfItem = page.getByRole('menuitem', { name: 'ייצוא ל-PDF' });
    await expect(pdfItem).toBeVisible();

    // בחירה במקלדת: בהרצה הראשונה התפריט נפתח כשהפריט מחוץ לתחום התצוגה, ולחיצת עכבר
    // לא הגיעה אליו. בחירה במקלדת היא דרך רגילה של משתמש ואינה תלויה במיקום.
    const popupPromise = page.waitForEvent('popup');
    await pdfItem.focus();
    await page.keyboard.press('Enter');
    const popup = await popupPromise;

    await expect(popup.locator('html')).toHaveAttribute('dir', 'rtl');
    await expect(popup.locator('body')).toHaveCSS('direction', 'rtl');
    await expect(popup.locator('body')).toContainText(EDITED_TEXT);
    await expect.poll(() => page.evaluate(() => (window as unknown as { __printCalls: number }).__printCalls)).toBe(1);
    await popup.close();
  });

  test('לשונית "לשון הקודש" מוצגת בשורה הראשית ונשארת אחרי ריענון', async ({ page }) => {
    await prepareEditor(page);
    await page.goto('/text-editor');

    const loshonTab = page.getByRole('tablist').first().getByRole('tab', { name: 'לשון הקודש' });
    await expect(loshonTab).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT });

    await page.reload();
    await expect(page.getByRole('tablist').first().getByRole('tab', { name: 'לשון הקודש' })).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT });
  });

  test('מחיקת כל המילים הכפולות מבקשת אישור: דחייה משאירה, אישור מוחק', async ({ page }) => {
    const textWithDuplicate = 'זהו תמלול שני שני לבדיקת המערכת';
    await prepareEditor(page, { text: textWithDuplicate, versions: [] });
    // תוצאת בדיקה שמורה בדפדפן לטקסט הזה, כמו שהסימון שומר אחרי בדיקה אמיתית.
    // כך "הפעל סימון" טוען אותה מיד, בלי לפנות לשירותי הניתוח.
    await page.addInitScript((text) => {
      let hash = 5381;
      for (let i = 0; i < text.length; i++) hash = ((hash << 5) + hash + text.charCodeAt(i)) >>> 0;
      const key = `text_analysis_cache_${hash.toString(36)}_${text.length}`;
      const tokens = text.split(/(\s+)/).filter((token) => token.length > 0);
      const wordResults = tokens
        .map((word, index) => ({ word, index }))
        .filter(({ word }) => /\S/.test(word))
        .map(({ word, index }) => ({ word, index, exists: true, grammarOk: true, contextOk: true, issueType: 'none' }));
      // "שני" מופיע במקומות 4 ו-6 ברשימת המילים והרווחים
      const duplicates = [{ word: 'שני', indices: [4, 6] }];
      localStorage.setItem(key, JSON.stringify({ wordResults, duplicates, timestamp: Date.now() }));
    }, textWithDuplicate);
    await page.goto('/text-editor');

    const runMarking = page.getByRole('button', { name: 'הפעל סימון' });
    await expect(runMarking).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT });
    await runMarking.click();
    const duplicatesBadge = page.getByText('1 כפילויות', { exact: true });
    await expect(duplicatesBadge).toBeVisible();

    // דחייה: הטקסט אינו משתנה
    const dismissed = page.waitForEvent('dialog').then(async (dialog) => {
      expect(dialog.type()).toBe('confirm');
      expect(dialog.message()).toContain('למחוק 1 מילים');
      await dialog.dismiss();
    });
    await duplicatesBadge.click();
    await dismissed;
    await expect(duplicatesBadge).toBeVisible();
    expect(await page.evaluate(() => localStorage.getItem('current_editing_text'))).toBe(textWithDuplicate);

    // אישור: המופע הנוסף נמחק
    const accepted = page.waitForEvent('dialog').then((dialog) => dialog.accept());
    await duplicatesBadge.click();
    await accepted;
    await expect.poll(() => page.evaluate(() => localStorage.getItem('current_editing_text')))
      .toBe('זהו תמלול שני לבדיקת המערכת');
  });

  test('בחירת גרסה מהיסטוריית העריכה שומרת קודם את הטקסט שלא נשמר', async ({ page }) => {
    const { savedVersions } = await prepareEditor(page);
    await page.goto('/text-editor');

    // עריכה שעוד אינה שמורה כגרסה: "שני" הופך ל"שלישי"
    const compare = await openCompareWithVersion(page);
    await compare.getByTestId('compare-selected-difference').getByRole('button', { name: 'קח את הנוסח מהגרסה' }).click();
    await expect(compare.getByTestId('compare-difference-count')).toHaveText('הבדל 1 מתוך 2');
    const unsaved = EDITED_TEXT.replace('שני', 'שלישי');

    await page.getByRole('tab', { name: 'היסטוריה', exact: true }).click();
    await page.getByRole('button', { name: 'שחזר' }).first().click();
    await expect(page.getByText('גרסה שוחזרה ✅', { exact: true })).toBeVisible();

    // הנוסח שלא נשמר אינו הולך לאיבוד. מתי בדיוק נשמר — לפני השחזור או בשמירה האוטומטית של
    // העורך שקדמה לו — תלוי בעומס, ולכן לא סופרים שמירות (03.12.2026: הספירה נכשלה תחת עומס;
    // האתר נמנע בצדק משמירה כפולה של אותו נוסח).
    expect(savedVersions.some((body) => body.text === unsaved)).toBe(true);
    // הנוסח הקודם נשמר לפני שהגרסה החדשה נרשמה, ובמספר נפרד
    const numbers = savedVersions.map((body) => body.version_number);
    expect(new Set(numbers).size).toBe(numbers.length);
  });

  test('סגנון "שורה מלאה" צובע יותר ממילה אחת, ו"רק צד עריכה" מצמצם לצד אחד', async ({ page }) => {
    await prepareEditor(page);
    await page.goto('/text-editor');
    await expect(page.getByTestId('open-version-compare')).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT });

    const painted = () => page.locator('[data-word-index]').evaluateAll((elements) => elements
      .filter((el) => (el as HTMLElement).style.backgroundColor.startsWith('rgba(59, 130, 246'))
      .map((el) => (el as HTMLElement).dataset.wordSide));

    await page.getByTitle('סגנון הדגשה').click();
    await page.getByRole('button', { name: 'שורה מלאה' }).click();
    await expect.poll(async () => (await painted()).length).toBeGreaterThan(1);
    const all = await painted();
    await page.getByText('רק צד עריכה').locator('..').getByRole('button').click();
    await expect.poll(async () => (await painted()).every((side) => side === 'left')).toBe(true);
    expect(all.length).toBeGreaterThanOrEqual((await painted()).length);
  });
});
