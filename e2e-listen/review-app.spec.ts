/**
 * דף "בדיקת תמלולים" — הדף שממנו בנויה האפליקציה לטלפון (com.chai.review).
 * נבדק בגודל מסך של טלפון, במצב ניסיון (‎?mock=1‎): המקומות מגיעים מהשרת שבמחשב, ושום תשובה לא נשמרת.
 * צריך את שרת האתר (פתחה 8080) ואת שרת התמלול (3000); בלעדיהם הבדיקות מדולגות.
 * הרשימה המלאה של הדרישות: docs/דף-עבודה-בדיקות.md.
 */
import { expect, test, type Page } from '@playwright/test';

const SITE = 'http://localhost:8080';
test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

test.beforeEach(async ({ page, request }) => {
  const up = await request.get(SITE + '/', { timeout: 5000 }).then(r => r.ok()).catch(() => false);
  test.skip(!up, 'שרת האתר (פתחה 8080) לא פועל');
  await page.addInitScript(() => {
    const play = HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play = function () { this.muted = true; (window as any).__audio = this; (window as any).__plays = ((window as any).__plays || 0) + 1; return play.call(this); };
  });
});

// ------------------------------------------------------------------ 09.12.2026: תיקון כל מילה, כללי החלפה, ומילה במילה בתוך נוסח
async function fakeQueue(page: Page, items: object[]) {
  await page.route('**/lab/api/queue/**', r => r.fulfill({ json: { set: 'fake', item: 'one', title: 'מבחן מלאכותי', item_title: 'הקלטה מלאכותית', items } }));
  const wav = Buffer.alloc(44 + 8000); wav.write('RIFF', 0); wav.writeUInt32LE(36 + 8000, 4); wav.write('WAVEfmt ', 8);
  wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22); wav.writeUInt32LE(8000, 24); wav.writeUInt32LE(8000, 28);
  wav.writeUInt16LE(1, 32); wav.writeUInt16LE(8, 34); wav.write('data', 36); wav.writeUInt32LE(8000, 40); wav.fill(128, 44);
  await page.route('**/lab/audio/**', r => r.fulfill({ body: wav, contentType: 'audio/wav' }));
}
const BIG = { level: 2, label: 'מהותי', why: 'מילה אחרת', rank: 3 };
const two = (a: string, b: string) => [
  { text: a, key: a, count: 3, families: ['שלנו'], names: ['א'], is_ref: true, is_main: true },
  { text: b, key: b, count: 2, families: ['אחר'], names: ['ב'], is_ref: false, is_main: false }];
const place = (id: string, t0: number, a: string, b: string, before: string, after: string, kind = 'ref') => ({
  id, kind, tier: 'b', why: '', old_key: a, t0, t1: t0 + 1, before: before.split(' '), place: a, after: after.split(' '), readings: two(a, b), severity: BIG });
const KEDERA = [
  place('r:10-11', 10, 'גדרה', 'קדירה', 'שמו את המכסה על', 'של בשר והזיה עלתה'),
  place('r:20-21', 20, 'בגדירה', 'בקדירה', 'ואחר כך בישלו', 'חלבית שאינה בת יומה'),
  place('r:30-31', 30, 'אמר', 'אומר', 'על הגדרה הזאת הוא', 'שזה מותר לכתחילה'),
  place('s:5', 40, 'שלישי', 'שלישית', 'אחת שתיים שלוש ארבע חמש', 'שש שבע שמונה תשע עשר', 'listen'),
];

/** תור מלאכותי רגיל: 14 מקומות, שישה בעשר הדקות הראשונות, ארבעה בעשר הבאות, וארבעה אחריהן. שני נוסחים לכל מקום. */
const STANDARD = [30, 95, 150, 260, 410, 580, 640, 700, 900, 1100, 1250, 1300, 1400, 1500].map((t, i) =>
  place(`r:${100 + i * 10}-${101 + i * 10}`, t, `מילה${i}`, `מלה${i}`, 'אחת שתיים שלוש ארבע', 'חמש שש שבע שמונה'));

async function openRecording(page: Page) {
  await page.goto(SITE + '/review?mock=1');
  await page.locator('.rv-rec').first().click({ timeout: 40_000 });
  await expect(page.getByTestId('rv-count')).toBeVisible();
}
const count = async (page: Page) => Number((await page.getByTestId('rv-count').innerText()).match(/^(\d+)/)?.[1] ?? 0);

test('קטע לפי דקות: נקבע בהקלדה, מצמצם את התור, ונשמר אחרי סגירה ופתיחה', async ({ page }) => {
  await fakeQueue(page, STANDARD);
  await openRecording(page);
  const all = await count(page);
  expect(all).toBeGreaterThan(5);
  await page.getByTestId('rv-range-a').fill('0');
  await expect(page.getByTestId('rv-range-b')).toHaveValue('');            // רק התחלה: עוד אין קטע, והסוף לא מתמלא לבד
  expect(await count(page)).toBe(all);
  await page.getByTestId('rv-range-b').fill('10');
  await expect(page.getByTestId('rv-count')).toContainText('בדקות 0–10');
  const part = await count(page);
  expect(part).toBeGreaterThan(0);
  expect(part).toBeLessThan(all);
  expect(await page.evaluate('JSON.parse(localStorage.getItem("review-prefs")).ranges')).toEqual({ 'fake/one': [0, 10] });
  await page.reload();                                                     // כמו סגירה ופתיחה של האפליקציה
  await page.locator('.rv-rec').first().click({ timeout: 40_000 });
  await expect(page.getByTestId('rv-range-a')).toHaveValue('0');
  await expect(page.getByTestId('rv-range-b')).toHaveValue('10');
  expect(await count(page)).toBe(part);
  await page.getByTestId('rv-range-all').click();                          // חזרה לכל ההקלטה
  expect(await count(page)).toBe(all);
  await expect(page.getByTestId('rv-range-a')).toHaveValue('');
  await page.getByTestId('rv-range-a').fill('3');                          // רק התחלה ואנטר: חמש דקות מההתחלה
  await page.getByTestId('rv-range-a').press('Enter');
  await expect(page.getByTestId('rv-range-b')).toHaveValue('8');
  await expect(page.getByTestId('rv-count')).toContainText('דקות 3–8');
});

test('בתוך הקטע: כל השאלות מהדקות שנבחרו, ובסוף "לקטע הבא"', async ({ page }) => {
  await fakeQueue(page, STANDARD);
  await openRecording(page);
  await page.getByTestId('rv-range-a').fill('0');
  await page.getByTestId('rv-range-b').fill('10');
  const part = await count(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(page.getByTestId('rv-range-chip')).toHaveText('דקות 0–10');
  for (let i = 0; i < part; i++) {
    const when = await page.locator('.rv-when span').first().innerText();  // "2:26–2:27"
    const minute = Number(when.trim().match(/(\d+):/)?.[1]);
    expect(minute).toBeLessThan(10);
    await page.locator('.rv-ans').first().click();                         // מצב ניסיון: לא נשמר
    await page.waitForTimeout(350);
  }
  await expect(page.locator('.rv-done .rv-h1')).toHaveText('סיימת את דקות 0–10');
  await page.getByTestId('rv-next-range').click();
  await expect(page.getByTestId('rv-range-chip')).toHaveText('דקות 10–20');
  const m = Number((await page.locator('.rv-when span').first().innerText()).trim().match(/(\d+):/)?.[1]);
  expect(m).toBeGreaterThanOrEqual(10);
  expect(m).toBeLessThan(20);
});

test('הנגן ליד השאלה: מצב, קפיצה, חלונית מהירות וחלונית עוצמה (גם הנמכה)', async ({ page }) => {
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(page.getByTestId('rv-times')).toBeVisible();
  await expect(page.getByTestId('rv-spd')).toContainText('×1');
  await page.getByTestId('rv-spd').click();
  const drop = page.getByTestId('rv-drop');
  await expect(drop).toBeVisible();
  await expect(drop.locator('.rv-chips button')).toHaveCount(9);            // לא רק 0.8
  await drop.locator('input[type=range]').fill('0.65');                     // המחוון
  await expect(page.getByTestId('rv-drop-value')).toHaveText('×0.65');
  await expect(page.getByTestId('rv-spd')).toContainText('×0.65');
  await drop.getByRole('button', { name: 'מהר יותר' }).click();
  await expect(page.getByTestId('rv-drop-value')).toHaveText('×0.70');
  await page.getByTestId('rv-vol').click();
  await expect(drop.locator('input[type=range]')).toHaveAttribute('aria-label', 'עוצמה');
  await drop.locator('input[type=range]').fill('0.5');                      // הנמכה
  await expect(page.getByTestId('rv-drop-value')).toHaveText('×0.5');
  await drop.getByRole('button', { name: 'להגביר' }).click();
  await drop.getByRole('button', { name: 'להגביר' }).click();
  await drop.getByRole('button', { name: 'להגביר' }).click();
  await expect(page.getByTestId('rv-drop-value')).toHaveText('×1.5');
  expect(await page.evaluate('(({rate, boost}) => [rate, boost])(JSON.parse(localStorage.getItem("review-prefs")))')).toEqual([0.7, 1.5]);
  await page.getByTestId('rv-vol').click();                                // לחיצה שנייה סוגרת
  await expect(drop).toBeHidden();
  // קפיצה בפס ההשמעה
  await page.locator('.rv-ib.big').click();
  await page.waitForFunction(() => !!(window as any).__audio);
  const box = (await page.locator('.rv-seek').boundingBox())!;
  await page.mouse.click(box.x + box.width * 0.5, box.y + box.height / 2);
  const pct = Number(await page.locator('.rv-seek').getAttribute('aria-valuenow'));
  expect(pct).toBeGreaterThan(25);
  expect(pct).toBeLessThan(90);
});

test('Ctrl+Z מבטל את התשובה האחרונה, גם במקלדת עברית', async ({ page }) => {
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(page.locator('.rv-prog b')).toContainText('1 מתוך');
  await page.locator('.rv-ans').first().click();
  await expect(page.locator('.rv-prog b')).toContainText('2 מתוך');
  await page.evaluate(() => document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'ז', code: 'KeyZ', ctrlKey: true, bubbles: true, cancelable: true })));
  await expect(page.locator('.rv-prog b')).toContainText('1 מתוך');
});

const lastAnswer = async (page: Page) => JSON.parse((await page.getByTestId('review-app').getAttribute('data-rv-last')) || 'null');

test('נגיעה במילה המודגשת פותחת את האפשרויות: ודאי, לא, נוסחים אחרים, כתיבה', async ({ page }) => {
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  const place = page.getByTestId('rv-place'), pop = page.getByTestId('rv-wpop');
  const word = (await place.innerText()).trim();
  await place.tap();                                                         // נגיעה, כמו בטלפון
  await expect(pop).toBeVisible();
  await expect(pop.locator('.rv-yn button')).toHaveCount(4);                 // כן, ודאי, לא, השמע
  expect(await page.getByTestId('rv-sugg').count()).toBeGreaterThan(1);      // האפשרויות של שאר המנועים
  await page.getByTestId('rv-sure').tap();                                   // ודאי = כן + ודאי, בנגיעה אחת
  await expect(pop).toBeHidden();
  expect(await lastAnswer(page)).toEqual({ kind: 'pick', chosen: word, typed: null, certain: true });
  await expect(page.locator('.rv-prog b')).toContainText('2 מתוך');
  // "כן" רגיל
  await place.tap();
  const word2 = (await place.innerText()).trim();
  await page.getByTestId('rv-yes').tap();
  expect(await lastAnswer(page)).toEqual({ kind: 'pick', chosen: word2, typed: null, certain: false });
  await expect(page.locator('.rv-prog b')).toContainText('3 מתוך');
  // "לא": החלונית נשארת; בוחרים אפשרות אחרת, ו"שמור" שומר אותה
  const word3 = (await place.innerText()).trim();
  await place.tap();
  await page.getByTestId('rv-no').tap();
  await expect(pop).toBeVisible();
  // האפשרות האחרת יכולה להיות גם "(כלום)" — המילים לא נאמרו; אז נשמר נוסח ריק
  const texts = (await page.getByTestId('rv-sugg').evaluateAll(els => els.map(e => (e.childNodes[0].textContent || '').trim()))).map(t => (t === '(כלום)' ? '' : t));
  const other = texts.findIndex(t => t !== word3);
  expect(other).toBeGreaterThanOrEqual(0);
  await page.getByTestId('rv-sugg').nth(other).tap();
  await expect(page.getByTestId('rv-winput')).toHaveValue(texts[other]);
  await page.getByTestId('rv-winput').press('Enter');                        // אנטר שומר
  await expect(pop).toBeHidden();
  expect(await lastAnswer(page)).toEqual({ kind: 'pick', chosen: texts[other], typed: null, certain: false });
  await expect(page.locator('.rv-prog b')).toContainText('4 מתוך');          // מחכים שהמסך עבר לשאלה הבאה
  // כתיבה חופשית
  await place.tap();
  await page.getByTestId('rv-winput').fill('מילהשכתבתי');
  await page.getByTestId('rv-wsave').tap();
  expect(await lastAnswer(page)).toEqual({ kind: 'typed', chosen: null, typed: 'מילהשכתבתי', certain: false });
  await expect(page.locator('.rv-prog b')).toContainText('5 מתוך');
  // 09.12.2026: מילה שמחוץ למקום המודגש נפתחת עכשיו לתיקון (לא רק הסבר)
  await page.getByTestId('rv-ctx').first().tap();
  await expect(page.getByTestId('rv-cpop')).toBeVisible();
});

test('המתג "אחרי תשובה": פועל — לשאלה הבאה עם השמעה; כבוי — נשארים, אפשר לשנות ולבטל; נשמר', async ({ page }) => {
  await fakeQueue(page, STANDARD);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  const sw = page.getByTestId('rv-advance'), prog = page.locator('.rv-prog b'), held = page.getByTestId('rv-held');
  await expect(sw).toHaveAttribute('aria-checked', 'true');                  // ברירת המחדל: פועל
  await expect(prog).toContainText('1 מתוך');
  const plays = await page.evaluate(() => (window as any).__plays || 0);
  await page.locator('.rv-ans').first().tap();
  await expect(prog).toContainText('2 מתוך');                                // עברנו לבד
  await expect.poll(() => page.evaluate(() => (window as any).__plays || 0)).toBeGreaterThan(plays);   // והשאלה הבאה הושמעה
  await sw.tap();
  await expect(sw).toHaveAttribute('aria-checked', 'false');
  await page.locator('.rv-ans').first().tap();
  await expect(held).toBeVisible();                                          // נשמר, ונשארים
  await page.waitForTimeout(500);
  await expect(prog).toContainText('2 מתוך');
  const first = await lastAnswer(page);
  await page.locator('.rv-ans').nth(1).tap();                                // תשובה אחרת מחליפה
  await expect.poll(async () => (await lastAnswer(page)).chosen).not.toBe(first.chosen);
  await expect(prog).toContainText('2 מתוך');
  await page.getByRole('button', { name: 'בטל' }).tap();                     // ביטול
  await expect(held).toBeHidden();
  await expect(prog).toContainText('2 מתוך');
  await page.locator('.rv-ans').first().tap();
  await page.getByTestId('rv-next').tap();                                   // "לשאלה הבאה" מעביר
  await expect(prog).toContainText('3 מתוך');
  await page.reload();                                                       // המתג נשמר
  await page.locator('.rv-rec').first().click({ timeout: 40_000 });
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(page.getByTestId('rv-advance')).toHaveAttribute('aria-checked', 'false');
});

test('דרגת המשמעות מוצגת ליד השאלה, ויש מתג "רק משמעותיים" שנשמר', async ({ page }) => {
  await openRecording(page);
  const sw = page.getByTestId('rv-onlysig');
  await expect(sw).toHaveAttribute('aria-checked', 'false');
  await sw.tap();
  await expect(sw).toHaveAttribute('aria-checked', 'true');
  expect(await page.evaluate('JSON.parse(localStorage.getItem("review-prefs")).onlySig')).toBe(true);
  await page.getByRole('button', { name: 'התחל' }).click();
  const sev = page.getByTestId('rv-sev');
  await expect(sev).toBeVisible();
  expect(['הכי חמור', 'מהותי', 'בינוני']).toContain((await sev.innerText()).trim());   // התור מתחיל במשמעותיים
  await expect(sev).toHaveAttribute('title', /.+/);                                    // עם הסבר למה
});

test('בכניסה להקלטה כתוב אילו דקות כבר נבדקו, כולל מקום קל שנשאר', async ({ page }) => {
  // נתונים מלאכותיים בלבד: התור מוחלף בחמישה מקומות ידועים, והשמע בקובץ שקט — שום דבר אמיתי לא נקרא ולא נשמר
  const rd = (a: string, b: string, sev: object) => [
    { text: a, key: a, count: 3, families: ['שלנו'], names: ['א'], is_ref: true, is_main: true, sev },
    { text: b, key: b, count: 1, families: ['אחר'], names: ['ב'], is_ref: false, is_main: false },
  ];
  const big = { level: 2, label: 'מהותי', why: 'מילה אחרת', rank: 3 }, small = { level: 4, label: 'קל', why: 'אות אחת שונה', rank: 1 };
  const it = (id: string, t0: number, a: string, b: string, severity: object) => ({
    id, kind: 'listen', tier: 'b', why: '', old_key: null, t0, t1: t0 + 1, before: ['לפני'], place: a, after: ['אחרי'],
    readings: rd(a, b, severity).map(r => ({ ...r, sev: undefined })), severity,
  });
  const queue = { set: 'fake', item: 'one', title: 'מבחן מלאכותי', item_title: 'הקלטה מלאכותית', items: [
    it('p0', 30, 'ראשון', 'ראשונה', big), it('p1', 70, 'שני', 'שנייה', big), it('p2', 79, 'בן', 'בין', small),
    it('p3', 130, 'שלישי', 'שלישית', big), it('p4', 250, 'רביעי', 'רביעית', big)] };
  await page.route('**/lab/api/queue/**', r => r.fulfill({ json: queue }));
  const wav = Buffer.alloc(44 + 8000); wav.write('RIFF', 0); wav.writeUInt32LE(36 + 8000, 4); wav.write('WAVEfmt ', 8);
  wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22); wav.writeUInt32LE(8000, 24); wav.writeUInt32LE(8000, 28);
  wav.writeUInt16LE(1, 32); wav.writeUInt16LE(8, 34); wav.write('data', 36); wav.writeUInt32LE(8000, 40); wav.fill(128, 44);
  await page.route('**/lab/audio/**', r => r.fulfill({ body: wav, contentType: 'audio/wav' }));

  await openRecording(page);
  await expect(page.getByTestId('rv-checked')).toHaveCount(0);             // עוד לא נבדק כלום — אין שורה
  await page.getByTestId('rv-range-a').fill('1');
  await page.getByTestId('rv-range-b').fill('3');
  expect(await count(page)).toBe(3);
  await page.getByTestId('rv-onlysig').tap();                              // בלי המקום הקל
  expect(await count(page)).toBe(2);
  await page.getByRole('button', { name: 'התחל' }).click();
  for (let i = 0; i < 2; i++) { await page.locator('.rv-ans').first().click(); await page.waitForTimeout(350); }
  await expect(page.locator('.rv-done .rv-h1')).toHaveText('סיימת את דקות 1–3');
  await page.getByRole('button', { name: 'הקלטה אחרת' }).click();          // יוצאים ונכנסים שוב להקלטה
  await page.locator('.rv-rec').first().click();
  await expect(page.getByTestId('rv-checked')).toHaveText('כבר נבדקו: דקות 1–3 (נשאר מקום קל אחד)');
  await page.getByTestId('rv-onlysig').tap();                              // עונים גם על הקל: ההערה נעלמת
  await page.getByRole('button', { name: 'התחל' }).click();
  // במצב ניסיון התשובות לא נשמרות, ולכן שתי השאלות הקודמות חוזרות יחד עם המקום הקל
  for (let i = 0; i < 3; i++) { await page.locator('.rv-ans').first().click(); await page.waitForTimeout(350); }
  await expect(page.locator('.rv-done .rv-h1')).toHaveText('סיימת את דקות 1–3');
  await page.getByRole('button', { name: 'הקלטה אחרת' }).click();
  await page.locator('.rv-rec').first().click();
  await expect(page.getByTestId('rv-checked')).toHaveText('כבר נבדקו: דקות 1–3');
});

test('קבוצות מיוחדות: "אנחנו לבד" ו"מדגם אקראי" מצמצמות את התור, והסימון מוצג ליד השאלה', async ({ page }) => {
  // נתונים מלאכותיים בלבד
  const rd = (a: string, b: string) => [
    { text: a, key: a, count: 3, families: ['שלנו'], names: ['א'], is_ref: true, is_main: true },
    { text: b, key: b, count: 2, families: ['אחר'], names: ['ב'], is_ref: false, is_main: false },
  ];
  const big = { level: 2, label: 'מהותי', why: 'מילה אחרת', rank: 3 };
  const it = (id: string, t0: number, a: string, b: string, extra: object = {}) => ({
    id, kind: 'listen', tier: 'b', why: '', old_key: null, t0, t1: t0 + 1, before: ['לפני'], place: a, after: ['אחרי'],
    readings: rd(a, b), severity: big, ...extra });
  const queue = { set: 'fake', item: 'one', title: 'מבחן מלאכותי', item_title: 'הקלטה מלאכותית', items: [
    it('p0', 10, 'ראשון', 'ראשונה', { alone: true }), it('p1', 20, 'שני', 'שנייה', { alone: true, sample: true }),
    it('p2', 30, 'שלישי', 'שלישית', { sample: true }), it('p3', 40, 'רביעי', 'רביעית'), it('p4', 50, 'חמישי', 'חמישית')] };
  await page.route('**/lab/api/queue/**', r => r.fulfill({ json: queue }));
  const wav = Buffer.alloc(44 + 8000); wav.write('RIFF', 0); wav.writeUInt32LE(36 + 8000, 4); wav.write('WAVEfmt ', 8);
  wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22); wav.writeUInt32LE(8000, 24); wav.writeUInt32LE(8000, 28);
  wav.writeUInt16LE(1, 32); wav.writeUInt16LE(8, 34); wav.write('data', 36); wav.writeUInt32LE(8000, 40); wav.fill(128, 44);
  await page.route('**/lab/audio/**', r => r.fulfill({ body: wav, contentType: 'audio/wav' }));

  await openRecording(page);
  expect(await count(page)).toBe(5);
  const alone = page.getByTestId('rv-pick-alone'), sample = page.getByTestId('rv-pick-sample');
  await expect(alone).toHaveText('אנחנו לבד (2)');
  await expect(sample).toHaveText('מדגם אקראי (2)');
  await sample.tap();
  expect(await count(page)).toBe(2);
  await alone.tap();                                                         // בחירה בקבוצה אחת מבטלת את השנייה
  await expect(sample).toHaveAttribute('aria-checked', 'false');
  expect(await count(page)).toBe(2);
  expect(await page.evaluate('JSON.parse(localStorage.getItem("review-prefs")).pick')).toBe('alone');
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(page.getByTestId('rv-alone')).toHaveText('אנחנו לבד');         // הסימון ליד השאלה
  for (let i = 0; i < 2; i++) { await page.locator('.rv-ans').first().click(); await page.waitForTimeout(350); }
  await expect(page.locator('.rv-done .rv-h1')).toBeVisible();               // רק שני המקומות של הקבוצה נשאלו
  await page.getByRole('button', { name: 'הקלטה אחרת' }).click();
  await page.locator('.rv-rec').first().click();
  await page.getByTestId('rv-pick-alone').tap();                             // לחיצה נוספת מחזירה לכל התור
  expect(await count(page)).toBe(5);
});

test('כשגוללים אל הבחירות, השאלה והנגן נשארים למעלה ונראים', async ({ page }) => {
  // נתונים מלאכותיים: מקום אחד עם שישה נוסחים ארוכים, כדי שיהיה לאן לגלול
  const names = ['א', 'ב', 'ג', 'ד', 'ה', 'ו'];
  const readings = names.map((n, i) => ({ text: `נוסח מספר ${i + 1} שהוא ארוך מספיק כדי לתפוס שתי שורות במסך של טלפון קטן`, key: 'k' + i, count: 6 - i,
    families: ['שלנו'], names: [n], is_ref: i === 0, is_main: i === 0 }));
  const queue = { set: 'fake', item: 'one', title: 'מבחן מלאכותי', item_title: 'הקלטה מלאכותית', items: [{
    id: 'p0', kind: 'listen', tier: 'b', why: 'בדיקה', old_key: null, t0: 12, t1: 14,
    before: 'אחת שתיים שלוש ארבע חמש שש שבע שמונה'.split(' '), place: 'המילה', after: 'תשע עשר אחת עשרה שתים עשרה'.split(' '),
    readings, severity: { level: 2, label: 'מהותי', why: 'מילה אחרת', rank: 3 } }] };
  await page.route('**/lab/api/queue/**', r => r.fulfill({ json: queue }));
  const wav = Buffer.alloc(44 + 8000); wav.write('RIFF', 0); wav.writeUInt32LE(36 + 8000, 4); wav.write('WAVEfmt ', 8);
  wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22); wav.writeUInt32LE(8000, 24); wav.writeUInt32LE(8000, 28);
  wav.writeUInt16LE(1, 32); wav.writeUInt16LE(8, 34); wav.write('data', 36); wav.writeUInt32LE(8000, 40); wav.fill(128, 44);
  await page.route('**/lab/audio/**', r => r.fulfill({ body: wav, contentType: 'audio/wav' }));
  await page.setViewportSize({ width: 360, height: 640 });                    // טלפון קטן
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(page.getByTestId('rv-place')).toBeVisible();
  const canScroll = await page.evaluate(() => { const r = document.querySelector('.rv')!; return r.scrollHeight - r.clientHeight; });
  expect(canScroll).toBeGreaterThan(80);                                      // באמת יש לאן לגלול
  await page.evaluate(() => { const r = document.querySelector('.rv')!; r.scrollTop = r.scrollHeight; });
  await page.waitForTimeout(200);
  const seen = await page.evaluate(() => {
    const inView = (el: Element | null) => { if (!el) return false; const b = el.getBoundingClientRect(); return b.top >= 0 && b.bottom <= window.innerHeight && b.height > 0; };
    const top = document.querySelector('.rv-top')!.getBoundingClientRect().bottom;
    const qa = document.querySelector('.rv-qs > .rv-qa')!.getBoundingClientRect();
    return { place: inView(document.querySelector('[data-testid="rv-place"]')), player: inView(document.querySelector('.rv-audio')),
      underTop: Math.abs(qa.top - top) <= 2, scrolled: document.querySelector('.rv')!.scrollTop > 50,
      lastAnswer: inView(document.querySelectorAll('.rv-ans')[5]) };
  });
  expect(seen).toEqual({ place: true, player: true, underTop: true, scrolled: true, lastAnswer: true });
});


test('נגיעה בכל מילה בשאלה פותחת תיקון: נשמר, מסומן, ואפשר לבטל; מילה רחוקה במקום שמיעה רק ככלל', async ({ page }) => {
  await fakeQueue(page, KEDERA);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(page.getByTestId('rv-place')).toHaveText('גדרה');
  const before = page.getByTestId('rv-ctx');
  await expect(before).toHaveCount(4);                                       // כל מילה לבדה
  await before.nth(2).tap();                                                 // "המכסה": שתי מילים לפני המקום
  await expect(page.getByTestId('rv-cpop')).toBeVisible();
  await expect(page.getByTestId('rv-cinput')).toHaveValue('המכסה');
  await page.getByTestId('rv-cinput').fill('הכיסוי');
  await page.getByTestId('rv-csave').tap();
  await expect(page.getByTestId('rv-cpop')).toHaveCount(0);
  await expect(before.nth(2)).toHaveText(/הכיסוי/);
  await expect(before.nth(2)).toHaveClass(/fixed/);
  await expect(page.getByTestId('rv-place')).toHaveText('גדרה');             // נשארים באותה שאלה: המקום עצמו עוד לא נענה
  await before.nth(2).tap();                                                 // נגיעה שנייה: אפשר לבטל
  await page.getByTestId('rv-cundo').tap();
  await expect(before.nth(2)).toHaveText(/המכסה/);
  await expect(before.nth(2)).not.toHaveClass(/fixed/);
  await page.getByTestId('rv-ctx-after').nth(0).tap();                       // "המילה לא נאמרה"
  await page.getByTestId('rv-cdel').tap();
  await expect(page.getByTestId('rv-ctx-after').nth(0)).toHaveText(/∅/);
  // מקום של דף השמיעה: מילה רחוקה (יותר משלוש מהמקום) אי אפשר לתקן לבדה
  for (let i = 0; i < 3; i++) { await page.locator('.rv-ans').first().click(); await page.waitForTimeout(350); }
  await expect(page.getByTestId('rv-place')).toHaveText('שלישי');
  await page.getByTestId('rv-ctx').first().tap();                            // "אחת": חמש מילים לפני
  await expect(page.getByTestId('rv-cpop')).toContainText('רק ככלל לכל השיעור');
  await expect(page.getByTestId('rv-cdel')).toHaveCount(0);
});

test('"להחליף כך בכל השיעור": הכלל נוצר מהמילה, פותר מקומות, שומר על אות השימוש, ומבוטל ממסך הכללים', async ({ page }) => {
  await fakeQueue(page, KEDERA);
  await openRecording(page);
  expect(await count(page)).toBe(4);
  await expect(page.getByTestId('rv-rules-open')).toContainText('(0)');
  await page.getByRole('button', { name: 'התחל' }).click();
  for (let i = 0; i < 2; i++) { await page.locator('.rv-ans').first().click(); await page.waitForTimeout(350); }   // עד השאלה השלישית
  await expect(page.getByTestId('rv-place')).toHaveText('אמר');
  await page.getByTestId('rv-ctx').nth(1).tap();                             // "הגדרה" בהקשר
  await page.getByTestId('rv-cinput').fill('הקדירה');
  await page.getByTestId('rv-call').tap();
  // הכלל נשמר כפי שנכתב. האות המשותפת נחתכת רק כשהמשתמש מסמן שהיא אינה חלק מהמילה
  await expect(page.getByTestId('rv-chint')).toContainText('הגדרה');
  await expect(page.getByTestId('rv-cstrip')).toContainText('גדרה ← קדירה');
  await page.getByTestId('rv-cstrip').tap();
  await expect(page.getByTestId('rv-chint')).toContainText('בכל השיעור: גדרה ← קדירה');
  await expect(page.getByTestId('rv-chint')).toContainText('קדירה');
  await page.getByTestId('rv-csave').tap();
  await expect(page.locator('.rv-toast')).toContainText('נשמר לכל השיעור: גדרה ← קדירה');
  await expect(page.getByTestId('rv-ctx').nth(1)).toHaveText(/הקדירה/);      // ההקשר מוצג אחרי הכלל
  await page.getByRole('button', { name: 'לכל ההקלטות' }).click();
  await page.locator('.rv-rec').first().click();
  expect(await count(page)).toBe(3);                                         // "גדרה / קדירה" נפתר ולא נשאל (גם "בגדירה" עוד לא: צורה אחרת)
  await page.getByTestId('rv-rules-open').tap();
  await expect(page.getByTestId('rv-rule')).toHaveCount(1);
  await expect(page.getByTestId('rv-rule')).toContainText('גדרה');
  // מוסיפים צורה שנייה לאותה מילה ממסך הכללים
  await page.getByTestId('rv-rule-from').fill('גדירה, גדירא');
  await page.getByTestId('rv-rule-to').fill('קדירה');
  await expect(page.getByTestId('rv-rule-hint')).toContainText('1 מקומות ירדו מהתור');
  await page.getByTestId('rv-rule-add').tap();
  await expect(page.getByTestId('rv-rule')).toHaveCount(2);
  await page.getByTestId('rv-rules').getByRole('button', { name: 'סגור' }).click();
  expect(await count(page)).toBe(2);                                         // גם "בגדירה / בקדירה" נפתר, עם אות השימוש
  // מצב ניסיון לא כותב את הכללים לזיכרון של הטלפון — כלל של ניסיון לא יגיע לתור האמיתי
  expect(await page.evaluate('localStorage.getItem("review-rules-local")')).toBeNull();
  // ביטול הכלל השני (זה שכולל את "גדירה") מחזיר את המקום שלו לתור; הכלל הראשון נשאר
  await page.getByTestId('rv-rules-open').tap();
  await page.getByTestId('rv-rule-del').nth(1).tap();
  await expect(page.getByTestId('rv-rule')).toHaveCount(1);
  await page.getByTestId('rv-rules').getByRole('button', { name: 'סגור' }).click();
  expect(await count(page)).toBe(3);
});

test('כלל שפותר את השאלה הנוכחית: עוברים לשאלה הבאה בלי ש"נשמר" של הקודמת נשאר עליה, והתשובה הבאה לא מבטלת אותה', async ({ page }) => {
  await fakeQueue(page, KEDERA);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await page.getByTestId('rv-advance').tap();                                // המתג כבוי: תשובה נשמרת ונשארים בשאלה
  await expect(page.getByTestId('rv-place')).toHaveText('גדרה');
  await page.getByTestId('rv-place').tap();
  await page.getByTestId('rv-winput').fill('קדירה');
  await page.getByTestId('rv-wall').tap();                                   // "להחליף כך בכל השיעור" מהמקום המודגש
  await page.getByTestId('rv-wsave').tap();
  // הכלל פתר את המקום: הוא ירד מהתור, והמסך עבר לבד לשאלה הבאה
  await expect(page.getByTestId('rv-place')).toHaveText('בגדירה');
  await page.waitForTimeout(500);
  await expect(page.getByTestId('rv-held')).toHaveCount(0);                  // אין "נשמר" של השאלה הקודמת
  const before = await lastAnswer(page);
  expect(before.typed ?? before.chosen).toBe('קדירה');                       // התשובה הראשונה נשמרה
  await page.locator('.rv-ans').first().tap();                               // עונים על השאלה החדשה
  await expect(page.getByTestId('rv-held')).toBeVisible();
  await expect(page.getByTestId('rv-place')).toHaveText('בגדירה');           // נשארים בשאלה שנענתה, כמו שהמתג קובע
});

test('המתג "תיקון מילה במילה בתוך נוסח" נשמר אחרי סגירה ופתיחה', async ({ page }) => {
  await fakeQueue(page, STANDARD);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await page.getByTestId('rv-editwords').tap();
  await expect(page.getByTestId('rv-editwords')).toHaveAttribute('aria-checked', 'true');
  await page.reload();
  await page.locator('.rv-rec').first().click({ timeout: 40_000 });
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(page.getByTestId('rv-editwords')).toHaveAttribute('aria-checked', 'true');
  await page.getByTestId('rv-ow').first().tap();                        // נגיעה במילה פותחת תיקון, לא שומרת תשובה
  await expect(page.getByTestId('rv-cpop')).toBeVisible();
});

test('תיקון מילה במילה בתוך נוסח: המילים שתוקנו ביד גוברות, ושאר הנוסח מאושר כמו שהוא', async ({ page }) => {
  const long = { id: 'r:50-55', kind: 'ref', tier: 'b', why: '', old_key: 'x', t0: 50, t1: 55, before: ['לפני'], place: 'ויש מחמירים בכיסוי דאפילו בשביל', after: ['אחרי'],
    readings: two('ויש מחמירים בכיסוי דאפילו בשביל', 'ויש מחמירים בכיסוי דאף על פי'), severity: BIG };
  await fakeQueue(page, [long, place('r:60-61', 60, 'אמר', 'אומר', 'הוא', 'כך')]);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  const second = page.locator('.rv-ans').nth(1);
  await second.getByTestId('rv-ow').nth(1).tap();                            // המתג כבוי: נגיעה במילה מאשרת את כל הנוסח, כמו תמיד
  expect(await lastAnswer(page)).toEqual({ kind: 'pick', chosen: 'ויש מחמירים בכיסוי דאף על פי', typed: null, certain: false });
  await page.getByRole('button', { name: 'בטל' }).click();
  await expect(page.getByTestId('rv-place')).toHaveText('ויש מחמירים בכיסוי דאפילו בשביל');
  await page.getByTestId('rv-editwords').tap();                              // מפעילים "תיקון מילה במילה"
  await expect(page.getByTestId('rv-editwords')).toHaveAttribute('aria-checked', 'true');
  await second.getByTestId('rv-ow').nth(1).tap();                            // "מחמירים" בנוסח השני
  await expect(page.getByTestId('rv-cpop')).toContainText('התיקון שלך יגבר');
  await page.getByTestId('rv-cinput').fill('מקילים');
  await page.getByTestId('rv-csave').tap();
  await expect(second.getByTestId('rv-ow').nth(1)).toHaveText(/מקילים/);
  await expect(second.getByTestId('rv-ow').nth(1)).toHaveClass(/fixed/);
  await expect(page.getByTestId('rv-place')).toHaveText('ויש מחמירים בכיסוי דאפילו בשביל');   // עוד לא נענה
  await second.getByTestId('rv-ow').nth(5).tap();                            // "פי": מוחקים אותה
  await page.getByTestId('rv-cdel').tap();
  await second.locator('.n').tap();                                          // מאשרים את הנוסח (נגיעה במספר)
  expect(await lastAnswer(page)).toEqual({ kind: 'typed', chosen: null, typed: 'ויש מקילים בכיסוי דאף על', certain: false });
});
