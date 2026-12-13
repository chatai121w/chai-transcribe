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
/** המתגים "אחרי תשובה" ו"תיקון מילה במילה" יושבים בחלונית שנפתחת מהסמל שבפס העליון (בקשת המשתמש, 09.12 16:40). */
const openQuick = async (page: Page) => { await page.getByTestId('rv-quick').tap(); await expect(page.locator('.rv-sheet')).toBeVisible(); };
const closeQuick = async (page: Page) => { await page.locator('.rv-sheet').getByRole('button', { name: 'סגור' }).click(); await expect(page.locator('.rv-sheet')).toHaveCount(0); };
const toggle = async (page: Page, id: 'rv-advance' | 'rv-editwords') => { await openQuick(page); await page.getByTestId(id).tap(); await closeQuick(page); };
const switchIs = async (page: Page, id: 'rv-advance' | 'rv-editwords', on: boolean) => {
  await openQuick(page); await expect(page.getByTestId(id)).toHaveAttribute('aria-checked', String(on)); await closeQuick(page); };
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
    const when = await page.locator('.rv-when .rv-time').first().innerText();  // "2:26–2:27"
    const minute = Number(when.trim().match(/(\d+):/)?.[1]);
    expect(minute).toBeLessThan(10);
    await page.locator('.rv-ans').first().click();                         // מצב ניסיון: לא נשמר
    await page.waitForTimeout(350);
  }
  await expect(page.locator('.rv-done .rv-h1')).toHaveText('סיימת את דקות 0–10');
  await page.getByTestId('rv-next-range').click();
  await expect(page.getByTestId('rv-range-chip')).toHaveText('דקות 10–20');
  const m = Number((await page.locator('.rv-when .rv-time').first().innerText()).trim().match(/(\d+):/)?.[1]);
  expect(m).toBeGreaterThanOrEqual(10);
  expect(m).toBeLessThan(20);
});

test('הנגן ליד השאלה: מצב, קפיצה, חלונית מהירות וחלונית עוצמה (גם הנמכה)', async ({ page }) => {
  await fakeQueue(page, STANDARD);                                            // תור מלאכותי: הבדיקה לא תלויה בתור של השיעור האמיתי
  // שמע שקט של דקה (ולא של שנייה), כדי שיהיה לאן לקפוץ במחוון
  const len = 8000 * 60, wav = Buffer.alloc(44 + len); wav.write('RIFF', 0); wav.writeUInt32LE(36 + len, 4); wav.write('WAVEfmt ', 8);
  wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22); wav.writeUInt32LE(8000, 24); wav.writeUInt32LE(8000, 28);
  wav.writeUInt16LE(1, 32); wav.writeUInt16LE(8, 34); wav.write('data', 36); wav.writeUInt32LE(len, 40); wav.fill(128, 44);
  // עם תמיכה בבקשת חלק מהקובץ, כמו השרת האמיתי — בלי זה הדפדפן לא מאפשר לקפוץ בתוך השמע
  await page.route('**/lab/audio/**', r => {
    const m = /bytes=(\d+)-(\d*)/.exec(r.request().headers()['range'] || '');
    if (!m) return r.fulfill({ body: wav, contentType: 'audio/wav', headers: { 'Accept-Ranges': 'bytes' } });
    const a = Number(m[1]), b = m[2] ? Math.min(Number(m[2]), wav.length - 1) : wav.length - 1;
    return r.fulfill({ status: 206, body: wav.subarray(a, b + 1), contentType: 'audio/wav',
      headers: { 'Accept-Ranges': 'bytes', 'Content-Range': `bytes ${a}-${b}/${wav.length}` } });
  });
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
  await fakeQueue(page, STANDARD);                                            // תור מלאכותי: הבדיקה לא תלויה בכמה מקומות נשארו בשיעור האמיתי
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
  await fakeQueue(page, STANDARD);                                            // תור מלאכותי: הבדיקה לא תלויה בכמה מקומות נשארו בשיעור האמיתי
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
  const prog = page.locator('.rv-prog b'), held = page.getByTestId('rv-held');
  await switchIs(page, 'rv-advance', true);                  // ברירת המחדל: פועל
  await expect(prog).toContainText('1 מתוך');
  const plays = await page.evaluate(() => (window as any).__plays || 0);
  await page.locator('.rv-ans').first().tap();
  await expect(prog).toContainText('2 מתוך');                                // עברנו לבד
  await expect.poll(() => page.evaluate(() => (window as any).__plays || 0)).toBeGreaterThan(plays);   // והשאלה הבאה הושמעה
  await toggle(page, 'rv-advance');
  await switchIs(page, 'rv-advance', false);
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
  await switchIs(page, 'rv-advance', false);
  await expect(page.getByTestId('rv-advance')).toHaveCount(0);                // המתגים כבר לא תופסים מקום במסך השאלה
});

test('דרגת המשמעות מוצגת ליד השאלה, ויש מתג "רק משמעותיים" שנשמר', async ({ page }) => {
  await fakeQueue(page, STANDARD);                                            // תור מלאכותי: הבדיקה לא תלויה בתור של השיעור האמיתי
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
  // מקום של דף השמיעה: גם מילה רחוקה (יותר משלוש מהמקום) מתקנים לבדה — עם שתי המילים שלידה, שלפיהן המחשב מוצא אותה
  // (10.12.2026, המשתמש עם צילום: "למה????" — קודם: "רק ככלל לכל השיעור")
  for (let i = 0; i < 3; i++) { await page.locator('.rv-ans').first().click(); await page.waitForTimeout(350); }
  await expect(page.getByTestId('rv-place')).toHaveText('שלישי');
  await page.getByTestId('rv-ctx').nth(1).tap();                             // "שתיים": ארבע מילים לפני
  await expect(page.getByTestId('rv-cpop')).not.toContainText('רק ככלל לכל השיעור');
  await page.getByTestId('rv-cinput').fill('שתים');
  await page.getByTestId('rv-csave').tap();
  await expect(page.getByTestId('rv-cpop')).toHaveCount(0);
  expect(await opOf(page)).toMatchObject({ op: 'word', place: 's:5', side: 'before', d: 4, old: 'שתיים', new: 'שתים', near: ['אחת', 'שלוש'] });
  await expect(page.getByTestId('rv-ctx').nth(1)).toHaveClass(/fixed/);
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
  // ה' הידיעה המשותפת יורדת לבד (המתג מופיע דלוק), כדי שהכלל יתפוס גם "גדרה" ו"בגדרה"; אפשר לכבות ולשמור כפי שנכתב
  await expect(page.getByTestId('rv-cstrip')).toHaveAttribute('aria-checked', 'true');
  await expect(page.getByTestId('rv-chint')).toContainText('בכל השיעור: גדרה ← קדירה');
  await page.getByTestId('rv-cstrip').tap();
  await expect(page.getByTestId('rv-chint')).toContainText('בכל השיעור: הגדרה ← הקדירה');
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
  await toggle(page, 'rv-advance');                                // המתג כבוי: תשובה נשמרת ונשארים בשאלה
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

test('המתג "תיקון מילה במילה" נשמר אחרי סגירה ופתיחה', async ({ page }) => {
  await fakeQueue(page, STANDARD);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await toggle(page, 'rv-editwords');
  await switchIs(page, 'rv-editwords', true);
  await page.reload();
  await page.locator('.rv-rec').first().click({ timeout: 40_000 });
  await page.getByRole('button', { name: 'התחל' }).click();
  await switchIs(page, 'rv-editwords', true);
  await page.getByTestId('rv-pw').first().tap();                        // נגיעה במילה שלמעלה פותחת תיקון, לא שומרת תשובה
  await expect(page.getByTestId('rv-cpop')).toBeVisible();
});

test('מילים שנקבעו למעלה גוברות על נוסח של מתמלל אחר שנבחר מלמטה; שאר המילים שלו נשארות', async ({ page }) => {
  // בקשת המשתמש מ-09.12, 16:10: משנים רק בטקסט שלמעלה; מה שסומן קובע; נוסח שנבחר מלמטה מקבל את המילים שנקבעו
  const long = { id: 'r:50-55', kind: 'ref', tier: 'b', why: '', old_key: 'x', t0: 50, t1: 55, before: ['לפני'], place: 'ויש מחמירים בכיסוי דאפילו בשביל', after: ['אחרי'],
    readings: two('ויש מחמירים בכיסוי דאפילו בשביל', 'ויש מחמירים בכסוי דאף על פי'), severity: BIG };
  await fakeQueue(page, [long, place('r:60-61', 60, 'אמר', 'אומר', 'הוא', 'כך')]);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  const second = page.locator('.rv-ans').nth(1);
  await second.getByTestId('rv-ow').nth(1).tap();                            // נגיעה בנוסח שלמטה תמיד בוחרת אותו — שם לא מתקנים מילים
  expect(await lastAnswer(page)).toEqual({ kind: 'pick', chosen: 'ויש מחמירים בכסוי דאף על פי', typed: null, certain: false });
  await page.getByRole('button', { name: 'בטל' }).click();
  await toggle(page, 'rv-editwords');                              // מפעילים "תיקון מילה במילה"
  await second.getByTestId('rv-ow').nth(1).tap();                            // גם כשהמתג פועל: למטה רק בוחרים
  await expect(page.getByTestId('rv-cpop')).toHaveCount(0);
  await page.getByRole('button', { name: 'בטל' }).click();
  await page.getByTestId('rv-pw').nth(2).tap();                              // למעלה: "בכיסוי"
  await expect(page.getByTestId('rv-cpop')).toContainText('גוברות על כל נוסח');
  await page.getByTestId('rv-cinput').fill('בבישול');
  await page.getByTestId('rv-csave').tap();
  await page.getByTestId('rv-pw').nth(1).tap();                              // "מחמירים": נכונה כמו שהיא — נקבעת בלי שינוי
  await page.getByTestId('rv-csave').tap();
  await expect(page.getByTestId('rv-pw').nth(1)).toHaveClass(/fixed/);
  await expect(page.getByTestId('rv-pfix')).toContainText('ויש מחמירים בבישול דאפילו בשביל');
  // הנוסח של המתמלל האחר מוצג כפי שיישמר: המילים שקבעתי בירוק, והשאר שלו
  await expect(second).toContainText('ויש מחמירים בבישול דאף על פי');
  await expect(second.locator('.ow.fixed')).toHaveCount(2);
  await second.locator('.n').tap();                                          // בוחרים את הנוסח שלו
  expect(await lastAnswer(page)).toEqual({ kind: 'typed', chosen: null, typed: 'ויש מחמירים בבישול דאף על פי', certain: false });
});

test('המתג "תיקון מילה במילה": גם במקום המודגש שלמעלה נוגעים במילה אחת ומתקנים רק אותה, ואז מאשרים', async ({ page }) => {
  // בקשת המשתמש מ-09.12, 16:05: "תיקון מילה זה רק בחלק העליון" — בלי לרדת לרשימת הנוסחים
  const long = { id: 's:7', kind: 'listen', tier: 'b', why: '', old_key: 'x', t0: 50, t1: 60, before: ['שזה', 'נקרא'], after: ['אם', 'בישלו'],
    place: 'נת ברנת צדיקי סילביית הרמוא', readings: two('נת ברנת צדיקי סילביית הרמוא', 'נותן טעם בר נותן טעם'), severity: BIG };
  await fakeQueue(page, [long, ...STANDARD.slice(0, 2)]);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(page.getByTestId('rv-pw')).toHaveCount(0);                     // המתג כבוי: המקום המודגש הוא יחידה אחת
  await toggle(page, 'rv-editwords');
  await expect(page.getByTestId('rv-pw')).toHaveCount(5);                     // חמש מילים, כל אחת לבדה
  await page.getByTestId('rv-pw').nth(3).tap();                               // "סילביית"
  await expect(page.getByTestId('rv-cpop')).toContainText('סילביית');
  await expect(page.getByTestId('rv-wpop')).toHaveCount(0);                   // לא נפתחה החלונית של כל המקום
  await page.getByTestId('rv-cinput').fill('שולחן');
  await page.getByTestId('rv-csave').tap();
  await expect(page.getByTestId('rv-pw').nth(3)).toHaveText(/שולחן/);         // המילה מוצגת מתוקנת, במקום עצמו
  await expect(page.getByTestId('rv-pw').nth(3)).toHaveClass(/fixed/);
  await expect(page.getByTestId('rv-pfix')).toContainText('נת ברנת צדיקי שולחן הרמוא');
  await expect(page.locator('.rv-ans').nth(1)).toContainText('שולחן');        // גם הנוסח האחר שלמטה מוצג עם המילה שנקבעה
  await page.getByTestId('rv-pw').nth(2).tap();                               // "צדיקי": לא נאמרה
  await page.getByTestId('rv-cdel').tap();
  await expect(page.getByTestId('rv-pfix')).toContainText('נת ברנת שולחן הרמוא');
  await page.getByTestId('rv-pfix-ok').tap();                                 // מאשרים מלמעלה
  expect(await lastAnswer(page)).toEqual({ kind: 'typed', chosen: null, typed: 'נת ברנת שולחן הרמוא', certain: false });
});

test('מילת הקשר שכבר תוקנה במחשב מוצגת מתוקנת גם בשאלה אחרת, ואפשר לבטל אותה', async ({ page }) => {
  const first = { ...place('r:10-11', 10, 'אמר', 'אומר', 'על הגדרה הזאת הוא', 'שזה מותר לכתחילה') } as any;
  first.fixed = [{ side: 'before', d: 3, old: 'הגדרה', new: 'הקדירה', id: 'e-77' }];
  await fakeQueue(page, [first, ...STANDARD.slice(0, 2)]);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  const word = page.locator('[data-testid="rv-ctx"][data-d="3"]');
  await expect(word).toHaveText(/הקדירה/);                                    // מוצג התיקון, לא המילה הישנה
  await expect(word).toHaveClass(/fixed/);
  await word.tap();
  await expect(page.getByTestId('rv-cpop')).toContainText('כבר תוקנה');
  await page.getByTestId('rv-cundo').tap();
  await expect(page.locator('.rv-toast')).toContainText('התיקון בוטל');
  await expect(word).toHaveText(/הגדרה/);                                     // חזרה המילה המקורית
  await expect(word).not.toHaveClass(/fixed/);
});

test('החרגה מכלל: במקום אחד המילה נשארת כמו שהיא, למרות כלל ההחלפה של השיעור', async ({ page }) => {
  await fakeQueue(page, KEDERA);
  await openRecording(page);
  await page.getByTestId('rv-rules-open').tap();
  await page.getByTestId('rv-rule-from').fill('הגדרה');
  await page.getByTestId('rv-rule-to').fill('הקדירה');
  await expect(page.getByTestId('rv-rule-strip')).toHaveAttribute('aria-checked', 'true');
  await page.getByTestId('rv-rule-strip').tap();                             // כאן רוצים את הכלל בדיוק כפי שנכתב
  await expect(page.getByTestId('rv-rule-hint')).toContainText('הגדרה');
  await page.getByTestId('rv-rule-add').tap();
  await expect(page.getByTestId('rv-rule')).toHaveCount(1);
  await page.getByTestId('rv-rules').getByRole('button', { name: 'סגור' }).click();
  await page.getByRole('button', { name: 'התחל' }).click();
  for (let i = 0; i < 2; i++) { await page.locator('.rv-ans').first().click(); await page.waitForTimeout(350); }
  await expect(page.getByTestId('rv-place')).toHaveText('אמר');
  const word = page.getByTestId('rv-ctx').nth(1);
  await expect(word).toHaveText(/הקדירה/);                                    // הכלל מציג את המילה מוחלפת
  await word.tap();
  await page.getByTestId('rv-cinput').fill('הגדרה');                          // כאן נאמר באמת "הגדרה"
  await page.getByTestId('rv-csave').tap();
  await expect(page.locator('.rv-toast')).toContainText('כאן נשארת "הגדרה"');
  await expect(word).toHaveText(/הגדרה/);
  await expect(word).toHaveClass(/fixed/);
  await word.tap();                                                          // פתיחה חוזרת: המילה רשומה כקבועה, ואפשר לבטל
  await expect(page.getByTestId('rv-cundo')).toBeVisible();
});

// ------------------------------------------------------------------ 09.12.2026, 16:20: גודל טקסט, סמלים קטנים, ולשונית "נבדקו"
test('פלוס ומינוס קטנים לגודל הטקסט בשורה שמתחת למשפט; הסמלים שלמעלה קטנים; התיבה "עם מה שקבעת" היא שורה קטנה', async ({ page }) => {
  const long = { id: 's:7', kind: 'listen', tier: 'b', why: '', old_key: 'x', t0: 50, t1: 60, before: ['שזה', 'נקרא'], after: ['אם', 'בישלו'],
    place: 'שמא הוא בן יומו אז אבל פיתוח אם מביאים מהיעבץ מביאים אנשים בכיסוי', readings: two('שמא הוא בן יומו אז אבל פיתוח אם מביאים מהיעבץ מביאים אנשים בכיסוי', 'שמא הוא בן יומו'), severity: BIG };
  await fakeQueue(page, [long, ...STANDARD.slice(0, 2)]);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  const size = () => page.evaluate('JSON.parse(localStorage.getItem("review-prefs") || "{}").size ?? 18');
  const sent = page.locator('.rv-sent');
  const px = async () => parseFloat(await sent.evaluate(el => getComputedStyle(el).fontSize));
  const before = await size(), font = await px();
  await expect(page.locator('.rv-when [data-testid="rv-zoom-in"]')).toBeVisible();       // בתוך השורה הקיימת, לא בשורה חדשה
  await page.getByTestId('rv-zoom-in').tap();
  expect(await size()).toBe(before + 2);
  expect(await px()).toBeGreaterThan(font);
  await page.getByTestId('rv-zoom-out').tap();
  await page.getByTestId('rv-zoom-out').tap();
  expect(await size()).toBe(before - 2);
  expect(await px()).toBeLessThan(font);
  // הסמלים שלמעלה: קטנים יותר ממה שהיו (46 בפס העליון, 62 לכפתור ההשמעה)
  const w = (sel: string) => page.locator(sel).first().evaluate(el => el.getBoundingClientRect().width);
  expect(await w('.rv-top .rv-ib')).toBeLessThanOrEqual(40);
  expect(await w('.rv-ctrl .rv-ib.big')).toBeLessThanOrEqual(50);
  expect(await w('.rv-ctrl .rv-ib:not(.big)')).toBeLessThanOrEqual(42);
  // "עם מה שקבעת": שורה קטנה עם סימן אישור קטן, גם כשהמקום ארוך
  await toggle(page, 'rv-editwords');
  await page.getByTestId('rv-pw').nth(0).tap();
  await page.getByTestId('rv-csave').tap();
  const box = await page.getByTestId('rv-pfix').boundingBox();
  expect(box!.height).toBeLessThan(90);
  const ok = await page.getByTestId('rv-pfix-ok').boundingBox();
  expect(ok!.width).toBeLessThanOrEqual(34);
  expect(parseFloat(await page.getByTestId('rv-pfix').evaluate(el => getComputedStyle(el).fontSize))).toBeLessThanOrEqual(14);
});

test('הלשונית "נבדקו": לפי דקות ההקלטה — מה בוצע ומה נשאר; לחיצה על דקה מציגה את התשובות, ואפשר לשמוע שוב, לשנות ולמחוק', async ({ page }) => {
  // בקשת המשתמש מ-09.12, 17:45: "לפי זמנים, שתראה לי איזה זמנים נסגרו ואיזה נשארו... בסימון בוצע, עם אפשרות לחזור"
  await fakeQueue(page, STANDARD);                                            // מקומות בדקות 0, 1, 2, 4, 6, 9, 10, 11, 15, 18, ...
  await openRecording(page);
  const tabDone = page.getByTestId('rv-tab-done'), tabTodo = page.getByTestId('rv-tab-todo');
  await expect(tabDone).toContainText('נבדקו (0)');
  await tabDone.tap();
  await tabTodo.tap();
  const answerIn = async (a: string, b: string, answers: number[]) => {      // עונים על כמה מקומות בקטע דקות (0 = הנוסח הראשון, 1 = השני)
    await page.getByTestId('rv-range-a').fill(a);
    await page.getByTestId('rv-range-b').fill(b);
    await expect(page.getByTestId('rv-count')).toContainText(`בדקות ${a}–${b}`);
    await page.getByRole('button', { name: 'התחל' }).click();
    for (const k of answers) { await page.locator('.rv-ans').nth(k).tap(); await page.waitForTimeout(350); }
    await page.getByRole('button', { name: 'לכל ההקלטות' }).click();
    await page.locator('.rv-rec').first().click();
  };
  await answerIn('0', '10', [0, 0]);                                          // דקה 0 (מילה0) ודקה 1 (מילה1)
  await answerIn('10', '20', [1]);                                            // דקה 10 (מילה6, הנוסח השני)
  await expect(tabDone).toContainText('נבדקו (3)');
  await tabDone.tap();
  const min = (n: number) => page.locator(`[data-testid="rv-min"][data-min="${n}"]`);
  await expect(min(0)).toHaveAttribute('data-state', 'done');                 // בוצע
  await expect(min(1)).toHaveAttribute('data-state', 'done');
  await expect(min(0)).toContainText('✓');
  await expect(min(2)).toHaveAttribute('data-state', 'open');                 // נשאר מקום אחד
  await expect(min(2)).toContainText('1');
  await expect(min(3)).toHaveAttribute('data-state', 'empty');                // אין מקומות בדקה הזאת
  await expect(min(10)).toHaveAttribute('data-state', 'done');
  await expect(page.getByTestId('rv-hsum')).toContainText('נענו 3');
  await expect(page.getByTestId('rv-hsum')).toContainText('דקות שבוצעו 3');
  // לחיצה על דקה: התשובות שלה
  await min(1).tap();
  const rows = page.getByTestId('rv-hrow');
  await expect(rows).toHaveCount(1);
  await expect(rows.nth(0)).toContainText('מילה1');
  // לחיצה על תשובה: המקום נפתח שוב. התשובה מוצגת על המקום המודגש עצמו (ירוק, מסגרת צהובה), בלי תיבה נוספת
  const plays = await page.evaluate(() => (window as any).__plays || 0);
  const undoBtn = page.getByRole('button', { name: 'בטל', exact: true }), place = page.getByTestId('rv-place');
  await rows.nth(0).tap();
  await expect(page.getByTestId('rv-editbar')).toContainText('דקה 1');
  await expect(place).toHaveText('מילה1');
  await expect(place).toHaveAttribute('data-answered', '1');
  expect(await place.evaluate(el => getComputedStyle(el).borderTopWidth)).toBe('3px');
  await expect(page.getByTestId('rv-prior')).toHaveCount(0);                  // התיבה הירוקה הגדולה ירדה
  await expect(page.getByTestId('rv-held')).toHaveCount(0);
  await expect(undoBtn).toBeDisabled();                                       // "בטל" לא יכול לגעת בתשובה שרק עוברים עליה
  await page.locator('.rv-ib.big').tap();                                     // שומעים שוב
  await expect.poll(() => page.evaluate(() => (window as any).__plays || 0)).toBeGreaterThan(plays);
  await page.locator('.rv-ans').nth(1).tap();                                 // משנים את התשובה
  expect((await lastAnswer(page)).chosen).toBe('מלה1');
  await expect(page.getByTestId('rv-editdone')).toBeVisible();
  await page.getByTestId('rv-editdone').getByRole('button', { name: 'חזרה לרשימת הנבדקו' }).click();
  await expect(tabDone).toContainText('נבדקו (3)');                           // אותה כמות: התשובה הוחלפה, לא נוספה
  await expect(min(1)).toHaveAttribute('data-state', 'done');
  await expect(rows.nth(0)).toContainText('מלה1');                            // הדקה נשארה פתוחה ברשימה, עם התשובה החדשה
  // "הבא" משאיר את התשובה כמו שהיא
  await min(0).tap();
  await rows.nth(0).tap();
  await expect(place).toHaveText('מילה0');
  await page.getByRole('button', { name: 'הבא', exact: true }).tap();
  await expect(page.getByTestId('rv-editdone')).toBeVisible();
  await page.getByTestId('rv-editdone').getByRole('button', { name: 'חזרה לרשימת הנבדקו' }).click();
  await expect(tabDone).toContainText('נבדקו (3)');
  // שינוי ואז "בטל": מתבטל רק השינוי שנעשה עכשיו
  await min(1).tap();
  await rows.nth(0).tap();
  await toggle(page, 'rv-advance');                                           // נשארים בשאלה אחרי תשובה
  await page.locator('.rv-ans').nth(0).tap();
  await expect(page.getByTestId('rv-held')).toContainText('מילה1');
  await undoBtn.tap();
  await expect(page.getByTestId('rv-held')).toBeHidden();
  await page.getByTestId('rv-editbar').getByRole('button', { name: 'חזרה לרשימה' }).tap();
  await expect(tabDone).toContainText('נבדקו (2)');
  await expect(min(1)).toHaveAttribute('data-state', 'open');                 // הדקה חזרה ל"נשאר"
  // מחיקה מפורשת של תשובה: בחלונית שנפתחת בנגיעה במקום המודגש (מ-10.12.2026 זו החלונית של המילה שנגעו בה)
  await min(0).tap();
  await rows.nth(0).tap();
  await place.tap();
  await page.getByTestId('rv-delete').tap();
  await expect(page.locator('.rv-toast')).toContainText('התשובה נמחקה');
  await expect(place).not.toHaveAttribute('data-answered', '1');
  await page.getByTestId('rv-editbar').getByRole('button', { name: 'חזרה לרשימה' }).tap();
  await expect(tabDone).toContainText('נבדקו (1)');
  // דקה שנשאר בה מקום: "לענות" מחזיר ללשונית הבדיקה עם הדקה הזאת
  await min(2).tap();
  await page.getByTestId('rv-min-rest').tap();
  await expect(page.getByTestId('rv-count')).toContainText('בדקות 2–3');
});

test('כמה שפחות הסברים: במקום משפט ההסבר רק "23/25", המתגים מאחורי סמל בפס העליון, ומתחת למשפט רק זמן וגודל טקסט', async ({ page }) => {
  const q = { ...place('s:9', 30, 'מילה', 'מלה', 'אחת שתיים', 'שלוש ארבע', 'listen'), why: 'עוד לא הוכרע בשמיעה · 23 מתוך 25 נוסחים כתבו אחרת מהנפוץ' };
  await fakeQueue(page, [q, ...STANDARD.slice(0, 2)]);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(page.getByTestId('rv-ratio')).toHaveText('23/25');
  await expect(page.locator('.rv-why')).not.toContainText('נוסחים כתבו');       // ההסבר הארוך לא מוצג
  await expect(page.locator('.rv-when')).not.toContainText('מודגש');            // גם לא ההסבר שמתחת למשפט
  await expect(page.locator('.rv-pick .rv-auto')).toHaveCount(0);               // שני המתגים ירדו ממסך השאלה
  await page.getByTestId('rv-ratio').tap();                                     // מי שרוצה את ההסבר: נגיעה
  await expect(page.locator('.rv-toast')).toContainText('23 מתוך 25');
  await openQuick(page);                                                        // הסמל החדש בפס העליון
  await expect(page.getByTestId('rv-advance')).toBeVisible();
  await expect(page.getByTestId('rv-editwords')).toBeVisible();
  await closeQuick(page);
  const top = await page.locator('.rv-top-row').boundingBox();
  expect(top!.height).toBeLessThan(50);                                         // בלי שורה נוספת בפס העליון
});

test('כשהסינון מסתיר את כל מה שנשאר: "התחל" כבוי, וכפתור אחד מציג את כל המקומות שנשארו', async ({ page }) => {
  const LIGHT = { level: 0, label: 'קל', why: 'אות אחת', rank: 1 };
  const light = STANDARD.slice(0, 3).map(q => ({ ...q, severity: LIGHT }));       // נשארו רק מקומות קלים
  await fakeQueue(page, light);
  await openRecording(page);
  await page.getByTestId('rv-onlysig').tap();                                  // "רק משמעותיים": לא נשאר כלום
  await expect(page.getByRole('button', { name: 'התחל' })).toBeDisabled();
  await expect(page.getByTestId('rv-show-all')).toContainText('הצג את כל 3 המקומות שנשארו');
  await page.getByTestId('rv-show-all').tap();
  await expect(page.getByTestId('rv-onlysig')).toHaveAttribute('aria-checked', 'false');
  await expect(page.getByRole('button', { name: 'התחל' })).toBeEnabled();
  expect(await count(page)).toBe(3);
  await expect(page.getByTestId('rv-show-all')).toHaveCount(0);
});

// ------------------------------------------------------------------ 09.12.2026, 17:50: התמלול המלא
const FULL_TEXT = { chunks: [
  { key: '0', t0: 0.5, u: ['שמו', 'את', ['הקדירה', 'הגדירה', 'h', '', 1], 'על', ['האש הגדולה', 'אש', 'f', 'c1', 1], 'ואז'] },
  { key: '6', t0: 69, u: ['רגיל', ['עוד לא', 'עוד לא', 'o', '', 2], 'סוף'] },
  { key: '9', t0: 130, u: ['קטע', 'בלי', 'תיקונים'] },
] };
/** לחיצה ארוכה במגע (כמו בטלפון): אצבע יורדת, נשארת, ועולה. */
const longPress = async (page: Page, sel: string) => {
  const el = page.locator(sel).first();
  await el.dispatchEvent('pointerdown', { pointerType: 'touch', bubbles: true });
  await page.waitForTimeout(950);                                           // הרבה מעל 450 מילישניות: כשהמחשב עמוס השעון של הדף מתעכב
  await el.dispatchEvent('pointerup', { pointerType: 'touch', bubbles: true });
};

test('התמלול המלא: כל הטקסט עם כל התיקונים; לחיצה ארוכה על מילה מתקנת אותה, גם מילה שכבר תוקנה וגם מילה חדשה', async ({ page }) => {
  await fakeQueue(page, STANDARD);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: FULL_TEXT }));
  await openRecording(page);
  await page.getByTestId('rv-tab-text').tap();
  const w = (s: number) => page.locator(`[data-testid="rv-ftw"][data-s="${s}"]`);
  await expect(page.getByTestId('rv-ftw')).toHaveCount(12);                  // כל הטקסט, מההתחלה עד הסוף
  await expect(page.getByTestId('rv-ft')).toContainText('שמו את הקדירה על האש הגדולה ואז');
  await expect(page.getByTestId('rv-ft-sum')).toContainText('2 תיקונים');
  await expect(page.getByTestId('rv-ft-open')).toHaveText('1 פתוחים');
  await expect(w(2)).toHaveAttribute('data-kind', 'h');                       // השתנה בהכרעה בשמיעה
  await expect(w(4)).toHaveAttribute('data-kind', 'f');                       // תוקן ביד
  await expect(w(7)).toHaveAttribute('data-kind', 'o');                       // עוד לא הוכרע
  // נגיעה קצרה לא פותחת (כדי שאפשר יהיה לגלול); לחיצה ארוכה פותחת
  await w(0).tap();
  await expect(page.getByTestId('rv-tpop')).toHaveCount(0);
  // מילה חדשה, שלא תוקנה אף פעם
  await longPress(page, '[data-testid="rv-ftw"][data-s="3"]');
  await expect(page.getByTestId('rv-tpop')).toBeVisible();
  await expect(page.getByTestId('rv-tinput')).toHaveValue('על');
  await page.getByTestId('rv-tinput').fill('מעל');
  await page.getByTestId('rv-tsave').tap();
  await expect(w(3)).toHaveText(/מעל/);
  await expect(w(3)).toHaveAttribute('data-kind', 'p');                       // מוצג מיד, מסומן כמחכה למחשב
  await expect(page.getByTestId('rv-ft-sum')).toContainText('3 תיקונים');
  // מילה שכבר תוקנה: רואים מה היה, ואפשר לתקן שוב
  await longPress(page, '[data-testid="rv-ftw"][data-s="4"]');
  await expect(page.getByTestId('rv-twas')).toContainText('היה: אש');
  await page.getByTestId('rv-tinput').fill('האש');
  await page.getByTestId('rv-tsave').tap();
  await expect(w(4)).toHaveText(/^האש\s*$/);
  // החזרה למה שהיה
  await longPress(page, '[data-testid="rv-ftw"][data-s="3"]');
  await page.getByTestId('rv-trestore').tap();
  await expect(w(3)).toHaveText(/^על\s*$/);
  await expect(w(3)).not.toHaveAttribute('data-kind', 'p');
  // "לא נאמרה"
  await longPress(page, '[data-testid="rv-ftw"][data-s="5"]');
  await page.getByTestId('rv-tdrop').tap();
  await expect(w(5)).toHaveText(/∅/);
  // מקום שעוד לא הוכרע: לא מתקנים מכאן
  await longPress(page, '[data-testid="rv-ftw"][data-s="7"]');
  await expect(page.getByTestId('rv-tpop')).toHaveCount(0);
  await expect(page.locator('.rv-toast')).toContainText('עוד לא הוכרע');
  // "רק תיקונים" — בבדיקה הנפרדת שלו (ההתנהגות הישנה שנבדקה כאן הוחלפה ביז22; הוסר 10.12.2026)
});

test('התמלול המלא במחשב: לחיצה רגילה בעכבר על מילה פותחת את התיקון', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 1200, height: 800 }, hasTouch: false });
  const page = await ctx.newPage();
  await fakeQueue(page, STANDARD);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: FULL_TEXT }));
  await page.goto(SITE + '/review?mock=1');
  await page.locator('.rv-rec').first().click({ timeout: 40_000 });
  await page.getByTestId('rv-tab-text').click();
  await page.locator('[data-testid="rv-ftw"][data-s="1"]').click();
  await expect(page.getByTestId('rv-tpop')).toBeVisible();
  await expect(page.getByTestId('rv-tinput')).toHaveValue('את');
  await ctx.close();
});

test('כלל עם תנאי: "רק אחרי יד" — צוללת הופכת לסולדת רק כשלפניה יד; במקום אחר היא נשארת', async ({ page }) => {
  // בקשת המשתמש מ-09.12, 18:25: "יד סולדת, זה המושג. כשיש יד, ואחרי זה צודדת — זה סולדת"
  const YAD = [
    place('r:10-11', 10, 'אמר', 'אומר', 'שאין היד צוללת', 'בו ועוד'),            // "צוללת" אחרי "היד", בהקשר
    place('r:20-21', 20, 'צוללת', 'סולדת', 'כשאין היד', 'בו כלל'),               // המקום עצמו אחרי "היד": הכלל יפתור אותו
    place('r:30-31', 30, 'צוללת', 'צולדת', 'ראו שם', 'גדולה בים'),               // "צוללת" בלי "יד" לפניה: נשאר
  ];
  await fakeQueue(page, YAD);
  await openRecording(page);
  expect(await count(page)).toBe(3);
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(page.getByTestId('rv-place')).toHaveText('אמר');
  await page.getByTestId('rv-ctx').nth(2).tap();                             // "צוללת", אחרי "היד"
  await page.getByTestId('rv-cinput').fill('סולדת');
  await page.getByTestId('rv-call').tap();
  await expect(page.getByTestId('rv-cafter')).toContainText('רק אחרי "היד"');
  await page.getByTestId('rv-cafter').tap();
  await expect(page.getByTestId('rv-chint')).toContainText('רק אחרי "היד": צוללת ← סולדת');
  await page.getByTestId('rv-csave').tap();
  await expect(page.locator('.rv-toast')).toContainText('אחרי היד: צוללת ← סולדת');
  await page.getByRole('button', { name: 'לכל ההקלטות' }).click();
  await page.locator('.rv-rec').first().click();
  expect(await count(page)).toBe(2);                                         // המקום שאחרי "היד" נפתר; זה שבלי "יד" נשאר
  await page.getByTestId('rv-rules-open').tap();
  await expect(page.getByTestId('rv-rule')).toContainText('אחרי היד: צוללת ← סולדת');
  // כלל עם תנאי גם ממסך הכללים
  await page.getByTestId('rv-rule-from').fill('צודדת');
  await page.getByTestId('rv-rule-to').fill('סולדת');
  await page.getByTestId('rv-rule-after').fill('היד');
  await page.getByTestId('rv-rule-add').tap();
  await expect(page.getByTestId('rv-rule')).toHaveCount(2);
});

test('כלל קבוע: המתג "גם בשיעורים אחרים" שולח כלל לכל השיעורים, והוא מסומן "קבוע"; כלל של השיעור אפשר להפוך לקבוע', async ({ page }) => {
  // בקשת המשתמש מ-09.12, 19:00: "צריך שזה יהיה פר שיעור — יהיו מילים פר שיעור, ויהיו מילים באופן קבוע"
  await fakeQueue(page, KEDERA);
  await openRecording(page);
  await page.getByTestId('rv-rules-open').tap();
  await page.getByTestId('rv-rule-from').fill('מרשל');
  await page.getByTestId('rv-rule-to').fill('מהרש"ל');
  await expect(page.getByTestId('rv-rule-perm-sw')).toHaveAttribute('aria-checked', 'false');       // ברירת המחדל: רק השיעור הזה
  await page.getByTestId('rv-rule-perm-sw').tap();
  await page.getByTestId('rv-rule-add').tap();
  await expect(page.locator('.rv-toast')).toContainText('נשמר לכל השיעורים');
  const lastOp = async () => JSON.parse((await page.getByTestId('review-app').getAttribute('data-rv-lastop')) || 'null');
  expect(await lastOp()).toMatchObject({ op: 'rule', to: 'מהרש"ל', scope: 'global' });
  await expect(page.getByTestId('rv-rule')).toHaveCount(1);
  await expect(page.getByTestId('rv-rule-perm')).toHaveCount(1);
  await expect(page.getByTestId('rv-rule-toperm')).toHaveCount(0);                                 // כלל קבוע: אין מה להפוך
  // כלל רגיל של השיעור: בלי הסימון, ועם כפתור "קבוע"
  await page.getByTestId('rv-rule-from').fill('גובה');
  await page.getByTestId('rv-rule-to').fill('גובר');
  await expect(page.getByTestId('rv-rule-perm-sw')).toHaveAttribute('aria-checked', 'false');       // המתג לא נשאר דלוק
  await page.getByTestId('rv-rule-add').tap();
  await expect(page.locator('.rv-toast')).toContainText('נשמר לכל השיעור:');
  expect((await lastOp()).scope).toBeUndefined();
  await expect(page.getByTestId('rv-rule')).toHaveCount(2);
  await expect(page.getByTestId('rv-rule-perm')).toHaveCount(1);
});

test('התמלול המלא: גם על מקום שעוד לא הוכרע כותבים את המילה הנכונה, וזה נשמר כתשובה על המקום בבדיקה', async ({ page }) => {
  // בקשת המשתמש מ-09.12, 19:35: "שאוכל להכניס את המילה הנכונה גם במצב של בדיקה, וזה יעדכן את הבדיקה בתשובה שעניתי"
  const TEXT = { chunks: [{ key: '0', t0: 38, u: ['אחת', 'שתיים', ['שלישי', 'שלישי', 'o', 's:5', 1], 'שש', ['בלי מזהה', 'בלי מזהה', 'o', '', 2]] }] };
  await fakeQueue(page, KEDERA);                                              // בתור: 4 מקומות, אחד מהם s:5 (שלישי / שלישית)
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TEXT }));
  await openRecording(page);
  expect(await count(page)).toBe(4);
  await page.getByTestId('rv-tab-text').tap();
  const w = (s: number) => page.locator(`[data-testid="rv-ftw"][data-s="${s}"]`);
  const spot = async () => JSON.parse((await page.getByTestId('review-app').getAttribute('data-rv-lastspot')) || 'null');
  await expect(w(2)).toHaveAttribute('data-kind', 'o');
  await longPress(page, '[data-testid="rv-ftw"][data-s="2"]');
  const pop = page.getByTestId('rv-tpop');
  await expect(pop).toBeVisible();
  await expect(pop).toHaveAttribute('data-spot', '1');
  await expect(page.getByTestId('rv-tinput')).toHaveValue('שלישי');
  await expect(page.getByTestId('rv-tplay')).toBeVisible();                   // אפשר לשמוע את המקום לפני שעונים
  await expect(page.getByTestId('rv-topt')).toHaveText(['שלישית']);           // הנוסח של המנוע האחר: נגיעה ממלאת
  await page.getByTestId('rv-topt').tap();
  await expect(page.getByTestId('rv-tinput')).toHaveValue('שלישית');
  await page.getByTestId('rv-tsave').tap();
  await expect(page.locator('.rv-toast')).toContainText('נשמר כתשובה: שלישית');
  expect(await spot()).toEqual({ item: 's:5', kind: 'pick', chosen: 'שלישית', typed: null });      // נוסח קיים = בחירה שלו
  await expect(w(2)).toHaveText(/שלישית/);
  await expect(w(2)).toHaveAttribute('data-kind', 'p');
  // הבדיקה התעדכנה: המקום ירד מהתור, והתשובה מופיעה ב"נבדקו"
  await page.getByTestId('rv-tab-todo').tap();
  expect(await count(page)).toBe(3);
  await page.getByTestId('rv-tab-done').tap();
  await expect(page.getByTestId('rv-hsum')).toContainText('נענו 1');
  await page.locator('[data-testid="rv-min"][data-min="0"]').tap();
  await expect(page.getByTestId('rv-hrow')).toContainText('שלישית');
  // תשובה אחרת, בכתיבה: מחליפה את הקודמת
  await page.getByTestId('rv-tab-text').tap();
  await longPress(page, '[data-testid="rv-ftw"][data-s="2"]');
  await page.getByTestId('rv-tinput').fill('השלישי שבהם');
  await page.getByTestId('rv-tsave').tap();
  expect(await spot()).toEqual({ item: 's:5', kind: 'typed', chosen: null, typed: 'השלישי שבהם' });
  await expect(w(2)).toHaveText(/השלישי שבהם/);
  // ביטול התשובה: המקום חוזר להיות פתוח, וחוזר לתור
  await longPress(page, '[data-testid="rv-ftw"][data-s="2"]');
  await page.getByTestId('rv-trestore').tap();
  await expect(w(2)).toHaveAttribute('data-kind', 'o');
  await expect(w(2)).toHaveText(/^שלישי\s*$/);
  await page.getByTestId('rv-tab-todo').tap();
  expect(await count(page)).toBe(4);
  // מקום פתוח שעוד לא הגיע לטלפון (בלי מזהה): הודעה, בלי חלונית
  await page.getByTestId('rv-tab-text').tap();
  await longPress(page, '[data-testid="rv-ftw"][data-s="4"]');
  await expect(pop).toHaveCount(0);
  await expect(page.locator('.rv-toast')).toContainText('עוד לא הגיע לטלפון');
});

test('התמלול המלא: מקום פתוח שכבר אינו בתור — מתקנים מילה, מאשרים מילה ב"נכון", ומאשרים רצף ב"הכול נכון"', async ({ page }) => {
  // נמצא בשיעור האמיתי (09.12): 21 מקומות שתוקנה בהם מילה אחת ירדו מהתור, ושאר המילים שלהם נשארו "לא הוכרעו" בלי דרך לסיים
  const TEXT = { chunks: [{ key: '0', t0: 38, u: ['אמר', ['מובהר', 'מובהר', 'o', 'w:22', 1], ['להלן', 'להלום', 'f', 'c9', 1],
    ['ברמו', 'ברמו', 'o', 'w:22', 1], ['וכן', 'וכן', 'o', 'w:22', 1], ['נוהגים', 'נוהגים', 'o', 'w:22', 1], 'סוף'] }] };
  await fakeQueue(page, STANDARD);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TEXT }));
  await openRecording(page);
  await page.getByTestId('rv-tab-text').tap();
  const w = (s: number) => page.locator(`[data-testid="rv-ftw"][data-s="${s}"]`);
  const lastOp = async () => JSON.parse((await page.getByTestId('review-app').getAttribute('data-rv-lastop')) || 'null');
  await expect(page.getByTestId('rv-ft-open')).toHaveText('4 פתוחים');
  // תיקון של מילה פתוחה
  await longPress(page, '[data-testid="rv-ftw"][data-s="1"]');
  await expect(page.getByTestId('rv-tpop')).toBeVisible();
  await expect(page.getByTestId('rv-tokall')).toHaveCount(0);                 // מילה בודדת (התיקון שאחריה עוצר את הרצף)
  await page.getByTestId('rv-tinput').fill('מבואר');
  await page.getByTestId('rv-tsave').tap();
  expect(await lastOp()).toEqual({ op: 'word-at', s: 1, e: 2, old: 'מובהר', new: 'מבואר' });
  await expect(w(1)).toHaveText(/מבואר/);
  // "נכון" למילה אחת
  await longPress(page, '[data-testid="rv-ftw"][data-s="3"]');
  await expect(page.getByTestId('rv-tokall')).toContainText('הכול נכון (3)');
  await page.getByTestId('rv-tok').tap();
  expect(await lastOp()).toEqual({ op: 'word-at', s: 3, e: 4, old: 'ברמו', new: 'ברמו', confirm: true });
  await expect(w(3)).toHaveAttribute('data-kind', 'p');
  await expect(page.locator('.rv-toast')).toContainText('אושר');
  // "הכול נכון": שתי המילים שנשארו ברצף, בפעולה אחת
  await longPress(page, '[data-testid="rv-ftw"][data-s="5"]');
  await page.getByTestId('rv-tokall').tap();
  expect(await lastOp()).toEqual({ op: 'word-at', s: 4, e: 6, old: 'וכן נוהגים', new: 'וכן נוהגים', confirm: true });
  await expect(w(4)).toHaveAttribute('data-kind', 'p');
  await expect(w(5)).toHaveAttribute('data-kind', 'p');
  await expect(page.getByTestId('rv-ft-open')).toHaveCount(0);      // לא נשאר מקום פתוח
  // ביטול אישור: שתי המילים של אותה פעולה חוזרות להיות פתוחות
  await longPress(page, '[data-testid="rv-ftw"][data-s="4"]');
  await page.getByTestId('rv-trestore').tap();
  await expect(w(4)).toHaveAttribute('data-kind', 'o');
  await expect(w(5)).toHaveAttribute('data-kind', 'o');
  await expect(w(3)).toHaveAttribute('data-kind', 'p');                       // האישור הראשון נשאר
});

// ------------------------------------------------------------------ 09.12.2026, 20:15: עריכת כלל, "רק לפני", ו"אחוזים גבוהים"
const opOf = async (page: Page) => JSON.parse((await page.getByTestId('review-app').getAttribute('data-rv-lastop')) || 'null');

test('עריכת כלל: נגיעה בעיפרון ממלאת את הטופס, "שמור" מעדכן את אותו כלל, ו"בטל עריכה" מנקה', async ({ page }) => {
  // בקשת המשתמש: "שאני יכול לערוך גם את המילים שמתאימות... יהיה גם עריכה, הוספה, מחיקה"
  await fakeQueue(page, KEDERA);
  await openRecording(page);
  expect(await count(page)).toBe(4);
  await page.getByTestId('rv-rules-open').tap();
  await page.getByTestId('rv-rule-from').fill('גדרה');
  await page.getByTestId('rv-rule-to').fill('קדרה');                             // נשמר בטעות בכתיב לא נכון
  await page.getByTestId('rv-rule-add').tap();
  await expect(page.getByTestId('rv-rule')).toHaveCount(1);
  const id = (await opOf(page)).id;
  // עריכה: הטופס מתמלא בכלל; מתקנים את המילה הנכונה, מוסיפים צורה שגויה ותנאי
  await page.getByTestId('rv-rule-edit').tap();
  await expect(page.getByTestId('rv-rule-title')).toHaveText('עריכת כלל');
  await expect(page.getByTestId('rv-rule-from')).toHaveValue('גדרה');
  await expect(page.getByTestId('rv-rule-to')).toHaveValue('קדרה');
  await page.getByTestId('rv-rule-from').fill('גדרה, גדירה');
  await page.getByTestId('rv-rule-to').fill('קדירה');
  await expect(page.getByTestId('rv-rule-hint')).toContainText('2 מקומות ירדו מהתור');
  await page.getByTestId('rv-rule-add').tap();
  // seen: הצורות שהטופס הציג כשהעריכה התחילה — כדי שצורה שנוספה לכלל בינתיים במחשב לא תימחק
  expect(await opOf(page)).toEqual({ op: 'rule-edit', id, from: ['גדרה', 'גדירה'], to: 'קדירה', prefixes: true, after: [], next: [], sure: true, scope: 'lesson', seen: ['גדרה'], topics: [] });
  await expect(page.getByTestId('rv-rule')).toHaveCount(1);                    // אותו כלל, לא כלל נוסף
  await expect(page.getByTestId('rv-rule')).toContainText('גדרה, גדירה ← קדירה');
  await expect(page.getByTestId('rv-rule-title')).toHaveText('כלל חדש');
  // עריכה שנייה: הופכים לקבוע ול"אחוזים גבוהים"; ו"בטל עריכה" מנקה את הטופס בלי לשמור
  await page.getByTestId('rv-rule-edit').tap();
  await page.getByTestId('rv-rule-editoff').tap();
  await expect(page.getByTestId('rv-rule-from')).toHaveValue('');
  await page.getByTestId('rv-rule-edit').tap();
  await page.getByTestId('rv-rule-ask').tap();
  await page.getByTestId('rv-rule-perm-sw').tap();
  await page.getByTestId('rv-rule-add').tap();
  expect(await opOf(page)).toMatchObject({ op: 'rule-edit', id, sure: false, scope: 'global' });
  await expect(page.getByTestId('rv-rule-asks')).toHaveCount(1);
  await expect(page.getByTestId('rv-rule-perm')).toHaveCount(1);
  await page.locator('.rv-sheet').getByRole('button', { name: 'סגור' }).click();
  expect(await count(page)).toBe(4);                                          // "אחוזים גבוהים" לא סוגר מקומות
});

test('כלל של "אחוזים גבוהים" לא סוגר את המקום: הוא מציע, ונגיעה אחת מאשרת', async ({ page }) => {
  // בקשת המשתמש: "אני בא ואומר: בוודאי, או אחוזים גבוהים". ודאי מחליף לבד; אחוזים גבוהים שואל
  await fakeQueue(page, KEDERA);
  await openRecording(page);
  await page.getByTestId('rv-rules-open').tap();
  await page.getByTestId('rv-rule-from').fill('אמר');
  await page.getByTestId('rv-rule-to').fill('אומר');
  await expect(page.getByTestId('rv-rule-sure')).toHaveAttribute('aria-pressed', 'true');           // ברירת המחדל: ודאי
  await page.getByTestId('rv-rule-ask').tap();
  await expect(page.getByTestId('rv-rule-hint')).toContainText('לא יוחלף לבד');
  await page.getByTestId('rv-rule-add').tap();
  expect(await opOf(page)).toMatchObject({ op: 'rule', from: ['אמר'], to: 'אומר', sure: false });
  await expect(page.getByTestId('rv-rule-asks')).toHaveCount(1);
  await page.locator('.rv-sheet').getByRole('button', { name: 'סגור' }).click();
  expect(await count(page)).toBe(4);                                          // המקום "אמר / אומר" לא נסגר
  // בשאלה עצמה: ההצעה של הכלל מוצגת, ונגיעה בה היא התשובה
  await page.getByRole('button', { name: 'התחל' }).click();
  const place = page.getByTestId('rv-place');
  for (let i = 0; i < 4 && (await place.innerText()).trim() !== 'אמר'; i++) await page.getByTestId('rv-bar-next').click();
  await expect(place).toHaveText('אמר');
  await expect(page.getByTestId('rv-hint')).toContainText('לפי כלל:');
  await expect(page.getByTestId('rv-hint')).toContainText('אומר');
  await page.getByTestId('rv-hint').tap();
  expect(await lastAnswer(page)).toMatchObject({ kind: 'pick', chosen: 'אומר' });
});

test('כלל עם תנאי "רק לפני": חל רק כשהמילה הבאה מתאימה; ומילה אמיתית מסומנת מראש "אחוזים גבוהים"', async ({ page }) => {
  // בקשת המשתמש: "תתאה גבר... אם יש רק גובר או רק תתאה, ולא כתוב אחרי זה, אז לא"
  const TEXT = { chunks: [{ key: '0', t0: 5, u: ['שמו', 'את', 'המכסה', 'על', 'גדרה', 'של', 'בשר', 'אתה', 'צודק'] }] };
  await fakeQueue(page, KEDERA);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TEXT }));
  await openRecording(page);
  expect(await count(page)).toBe(4);
  await page.getByTestId('rv-tab-text').tap();                                // הטקסט נטען: ממנו יודעים אילו מילים אמיתיות
  await expect(page.getByTestId('rv-ftw')).toHaveCount(9);
  await page.getByTestId('rv-tab-todo').tap();
  await page.getByTestId('rv-rules-open').tap();
  // "אתה" היא מילה אמיתית בשיעור: בלי תנאי מסומן "אחוזים גבוהים"; עם תנאי — "ודאי"
  await page.getByTestId('rv-rule-from').fill('אתה');
  await page.getByTestId('rv-rule-to').fill('תתאה');
  await expect(page.getByTestId('rv-rule-ask')).toHaveAttribute('aria-pressed', 'true');
  await page.getByTestId('rv-rule-next').fill('טועה, גבר');
  await expect(page.getByTestId('rv-rule-sure')).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByTestId('rv-rule-hint')).toContainText('לפני טועה, גבר: אתה ← תתאה');
  await page.getByTestId('rv-rule-add').tap();
  expect(await opOf(page)).toMatchObject({ op: 'rule', from: ['אתה'], to: 'תתאה', next: ['טועה', 'גבר'], sure: true });
  await expect(page.getByTestId('rv-rule')).toContainText('לפני טועה, גבר:');
  // "גדרה ← קדירה" רק לפני "של": סוגר את המקום שאחריו כתוב "של", ולא את "בגדירה" שאחריה "חלבית"
  await page.getByTestId('rv-rule-from').fill('גדרה, גדירה');
  await page.getByTestId('rv-rule-to').fill('קדירה');
  await page.getByTestId('rv-rule-next').fill('של');
  await expect(page.getByTestId('rv-rule-hint')).toContainText('1 מקומות ירדו מהתור');
  await page.getByTestId('rv-rule-add').tap();
  await page.locator('.rv-sheet').getByRole('button', { name: 'סגור' }).click();
  expect(await count(page)).toBe(3);
});

test('התמלול המלא: מילה שכלל של "אחוזים גבוהים" מציע להחליף — מאשרים את ההצעה, או "נכון כמו שכתוב"', async ({ page }) => {
  const TEXT = { chunks: [{ key: '0', t0: 5, u: ['אמר', ['צוללת', 'צוללת', 's', 'סולדת', 1], 'בו', ['צוללת', 'צוללת', 's', 'סולדת', 1], 'סוף'] }] };
  await fakeQueue(page, STANDARD);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TEXT }));
  await openRecording(page);
  await page.getByTestId('rv-tab-text').tap();
  const w = (s: number) => page.locator(`[data-testid="rv-ftw"][data-s="${s}"]`);
  await expect(page.getByTestId('rv-ft-sum')).toContainText('2 הצעות של כללים');
  await expect(w(1)).toHaveAttribute('data-kind', 's');
  // מאשרים את ההצעה: התיבה כבר מלאה בה
  await longPress(page, '[data-testid="rv-ftw"][data-s="1"]');
  await expect(page.getByTestId('rv-thint')).toContainText('לפי כלל: סולדת');
  await expect(page.getByTestId('rv-tinput')).toHaveValue('סולדת');
  await page.getByTestId('rv-tsave').tap();
  expect(await opOf(page)).toEqual({ op: 'word-at', s: 1, e: 2, old: 'צוללת', new: 'סולדת' });
  await expect(w(1)).toHaveText(/סולדת/);
  // "נכון כמו שכתוב": המילה מאושרת, והכלל לא יציע שם שוב
  await longPress(page, '[data-testid="rv-ftw"][data-s="3"]');
  await page.getByTestId('rv-tok').tap();
  expect(await opOf(page)).toEqual({ op: 'word-at', s: 3, e: 4, old: 'צוללת', new: 'צוללת', confirm: true });
  await expect(w(3)).toHaveAttribute('data-kind', 'p');
  await expect(w(3)).toHaveText(/צוללת/);
});

// ------------------------------------------------------------------ 09.12.2026, 20:42–20:50: אפשרויות בחלונית, נגן, ו"רק תיקונים"
const TIMED_TEXT = { chunks: [
  { key: '0', t0: 2, u: ['שמו', 'את', ['הקדירה', 'גדירה', 'f', 'c1', 1], 'על', 'האש', 'ואז', 'בא', 'אחד', 'ואמר', 'דבר', 'אחר', 'לגמרי', 'בלי', 'קשר', 'למה', 'שהיה', 'קודם', ['סולדת', 'צולדת', 'h', '', 1], 'בו'],
    t: [2, 2.4, 2.9, 3.6, 4, 4.5, 5, 5.5, 6, 6.5, 7, 7.5, 8, 8.5, 9, 9.5, 10, 10.5, 11] },
] };
/** נגיעה קצרה במגע (כמו בטלפון): אצבע יורדת ועולה מיד. */
const shortTap = async (page: Page, sel: string) => {
  const el = page.locator(sel).first();
  await el.dispatchEvent('pointerdown', { pointerType: 'touch', bubbles: true });
  await el.dispatchEvent('pointerup', { pointerType: 'touch', bubbles: true });
};

test('התמלול המלא: נגיעה במילה מקפיצה למעלה נגן עם כל האפשרויות, ומשמיעה את המקום', async ({ page }) => {
  // בקשת המשתמש: "שלוחץ על מילה יקפוץ למעלה נגן עם כל האפשרויות, שאוכל לשמוע את אותו קטע"
  await fakeQueue(page, STANDARD);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TIMED_TEXT }));
  await openRecording(page);
  await page.getByTestId('rv-tab-text').tap();
  await expect(page.getByTestId('rv-ftplayer')).toHaveCount(0);
  const plays = await page.evaluate(() => (window as any).__plays || 0);
  await shortTap(page, '[data-testid="rv-ftw"][data-s="4"]');
  const bar = page.getByTestId('rv-ftplayer');
  await expect(bar).toBeVisible();
  await expect(page.getByTestId('rv-ftplaying')).toContainText('0:04 · האש');
  await expect.poll(() => page.evaluate(() => (window as any).__plays || 0)).toBeGreaterThan(plays);
  await expect(page.getByTestId('rv-tpop')).toHaveCount(0);                    // נגיעה קצרה לא פותחת את התיקון
  await expect(page.locator('[data-testid="rv-ftw"][data-s="4"]')).toHaveClass(/now/);
  // כל האפשרויות של הנגן הרגיל: מהירות, עוצמה, חזרה, מחוון, "עוד לפני / אחרי"
  await expect(bar.getByTestId('rv-spd')).toBeVisible();
  await expect(bar.getByTestId('rv-vol')).toBeVisible();
  await expect(bar.getByRole('button', { name: 'חזרה בלי סוף על המקום' })).toBeVisible();
  await expect(bar.locator('.rv-seek')).toBeVisible();
  await expect(bar.getByRole('button', { name: 'עוד אחרי' })).toBeVisible();
  // הנגן נשאר למעלה (נדבק) גם אחרי גלילה
  expect(await bar.evaluate(el => getComputedStyle(el).position)).toBe('sticky');
  // מילה אחרת: הנגן עובר אליה
  await shortTap(page, '[data-testid="rv-ftw"][data-s="17"]');
  await expect(page.getByTestId('rv-ftplaying')).toContainText('0:10 · סולדת');
  // לחיצה ארוכה עדיין פותחת את התיקון, ובו יש כפתור השמעה
  await longPress(page, '[data-testid="rv-ftw"][data-s="0"]');
  await expect(page.getByTestId('rv-tpop')).toBeVisible();
  await expect(page.getByTestId('rv-tlisten')).toBeVisible();
  await page.locator('.rv-sheet').getByRole('button', { name: 'סגור' }).click();
  // סגירת הנגן, ומעבר ללשונית אחרת
  await page.getByTestId('rv-ftplayer-x').tap();
  await expect(bar).toHaveCount(0);
  await shortTap(page, '[data-testid="rv-ftw"][data-s="1"]');
  await expect(bar).toBeVisible();
  await page.getByTestId('rv-tab-todo').tap();
  await page.getByTestId('rv-tab-text').tap();
  await expect(bar).toHaveCount(0);
});

test('התמלול המלא: "רק תיקונים" מציג רק את התיקונים עצמם עם כמה מילים סביבם', async ({ page }) => {
  // המשתמש: "איקון תיקונים לא עובד". בשיעור אמיתי יש תיקון בכל קטע, ולכן הצגת קטעים שלמים לא שינתה כלום
  await fakeQueue(page, STANDARD);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TIMED_TEXT }));
  await openRecording(page);
  await page.getByTestId('rv-tab-text').tap();
  await expect(page.getByTestId('rv-ftw')).toHaveCount(19);
  await page.getByTestId('rv-ft-only').tap();
  await expect(page.getByTestId('rv-ft-only')).toHaveAttribute('aria-checked', 'true');
  await expect(page.getByTestId('rv-ftrun')).toHaveCount(2);                   // שני תיקונים רחוקים: שני קטעים קצרים
  await expect(page.getByTestId('rv-ftw')).toHaveCount(6 + 5);                 // שלוש מילים מכל צד (עד קצה הטקסט)
  await expect(page.getByTestId('rv-ft')).toContainText('הקדירה');
  await expect(page.getByTestId('rv-ft')).toContainText('סולדת');
  await expect(page.getByTestId('rv-ft')).not.toContainText('לגמרי');          // מילה רחוקה מכל תיקון
  await page.getByTestId('rv-ft-only').tap();
  await expect(page.getByTestId('rv-ftw')).toHaveCount(19);
});

test('התמלול המלא: בחלונית של מילה יש "ודאי", "להחליף כך בכל השיעור", ופלוס לכלל חדש', async ({ page }) => {
  // בקשת המשתמש (20:42): "רוצה שיהיה באופציות: ודאי, וגם החלפה לכל השיעור, ואיקון פלוס להוספת כללים"
  await fakeQueue(page, STANDARD);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TIMED_TEXT }));
  await openRecording(page);
  await page.getByTestId('rv-tab-text').tap();
  const w = (s: number) => page.locator(`[data-testid="rv-ftw"][data-s="${s}"]`);
  // "ודאי" על מילה רגילה: מאושרת כמו שהיא, בוודאות
  await longPress(page, '[data-testid="rv-ftw"][data-s="3"]');
  await page.getByTestId('rv-tsure').tap();
  expect(await opOf(page)).toEqual({ op: 'word-at', s: 3, e: 4, old: 'על', new: 'על', confirm: true, certain: true });
  await expect(page.locator('.rv-toast')).toContainText('סומן ודאי');
  // "ודאי" על מילה שכבר תוקנה: התיקון נשאר, ומסומן ודאי
  await longPress(page, '[data-testid="rv-ftw"][data-s="2"]');
  await page.getByTestId('rv-tsure').tap();
  expect(await opOf(page)).toEqual({ op: 'word-at', s: 2, e: 3, old: 'גדירה', new: 'גדירה', confirm: true, certain: true });
  // "להחליף כך בכל השיעור": התיקון נשמר במקום הזה, ונוצר גם כלל; עם "רק אחרי" המילה שלפני
  await longPress(page, '[data-testid="rv-ftw"][data-s="7"]');
  await page.getByTestId('rv-tinput').fill('אחת');
  await expect(page.getByTestId('rv-tafter')).toHaveCount(0);                  // המתגים של הכלל מופיעים רק כשהמתג דלוק
  await page.getByTestId('rv-tall').tap();
  await expect(page.getByTestId('rv-tafter')).toContainText('רק אחרי "בא"');
  await expect(page.getByTestId('rv-tnext')).toContainText('רק לפני "ואמר"');
  await page.getByTestId('rv-tafter').tap();
  await page.getByTestId('rv-tsave').tap();
  expect(await opOf(page)).toMatchObject({ op: 'rule', from: ['אחד'], to: 'אחת', after: ['בא'], sure: true });
  await expect(w(7)).toHaveText(/אחת/);
  // פלוס: מסך הכללים נפתח, והמילה כבר בפנים
  await longPress(page, '[data-testid="rv-ftw"][data-s="9"]');
  await page.getByTestId('rv-tinput').fill('דברים');
  await page.getByTestId('rv-tplus').tap();
  await expect(page.getByTestId('rv-rules')).toBeVisible();
  await expect(page.getByTestId('rv-rule-from')).toHaveValue('דבר');
  await expect(page.getByTestId('rv-rule-to')).toHaveValue('דברים');
  await expect(page.getByTestId('rv-rule')).toHaveCount(1);                    // הכלל שנוצר קודם מופיע ברשימה
});

test('הקלטה שכל המקומות שלה נענו ממשיכה להופיע ברשימה, ואפשר להיכנס ל"נבדקו" ולתמלול המלא', async ({ page }) => {
  // תקלה שהמשתמש דיווח (09.12, 21:40): "כעת לא רואים את השיעור והבדיקות, הכול ריק" — אחרי שענה על המקום האחרון
  await fakeQueue(page, []);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TIMED_TEXT }));
  await page.goto(SITE + '/review?mock=1');
  const rec = page.locator('.rv-rec');
  await expect(rec).toHaveCount(1, { timeout: 40_000 });
  await expect(rec).toContainText('הקלטה מלאכותית');
  await expect(page.getByTestId('rv-rec-done')).toContainText('התור ריק');
  await rec.click();
  await expect(page.getByTestId('rv-count')).toContainText('אין כרגע מקומות לבדיקה');
  await expect(page.locator('.rv-h1')).toContainText('הקלטה מלאכותית');
  await page.getByTestId('rv-tab-done').tap();
  await expect(page.getByTestId('rv-tab-done')).toHaveAttribute('aria-selected', 'true');
  await page.getByTestId('rv-tab-text').tap();
  await expect(page.getByTestId('rv-ftw')).toHaveCount(19);                    // כל התמלול, גם כשאין מה לבדוק
});

test('התמלול המלא: מילים שחסרות בטקסט מוסיפים ב"+ לפני" או "+ אחרי" המילה שלידן', async ({ page }) => {
  // בקשת המשתמש (09.12, 21:40): "אם חסר מילים ואני רוצה להוסיף מילים שבכלל לא נכנסו"
  await fakeQueue(page, STANDARD);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TIMED_TEXT }));
  await openRecording(page);
  await page.getByTestId('rv-tab-text').tap();
  const w = (s: number) => page.locator(`[data-testid="rv-ftw"][data-s="${s}"]`);
  // אחרי המילה
  await longPress(page, '[data-testid="rv-ftw"][data-s="5"]');
  await expect(page.getByTestId('rv-textra')).toHaveCount(0);                  // התיבה מופיעה רק כשבוחרים לפני / אחרי
  await page.getByTestId('rv-tadd-after').tap();
  await expect(page.getByTestId('rv-textra')).toHaveAttribute('placeholder', 'מה חסר אחרי "ואז"');
  await page.getByTestId('rv-tsave').tap();
  await expect(page.locator('.rv-toast')).toContainText('כתוב את המילים החסרות');      // בלי מילים: לא נשמר
  await page.getByTestId('rv-textra').fill('  שמענו   היטב ');
  await page.getByTestId('rv-tsave').tap();
  expect(await opOf(page)).toEqual({ op: 'word-at', s: 5, e: 6, old: 'ואז', new: 'ואז שמענו היטב' });
  await expect(w(5)).toHaveText(/ואז שמענו היטב/);
  await expect(w(5)).toHaveAttribute('data-kind', 'p');
  // לפני המילה, יחד עם תיקון של המילה עצמה
  await longPress(page, '[data-testid="rv-ftw"][data-s="8"]');
  await page.getByTestId('rv-tadd-before').tap();
  await page.getByTestId('rv-textra').fill('קם');
  await page.getByTestId('rv-tinput').fill('ואמר,');
  await page.getByTestId('rv-tsave').tap();
  expect(await opOf(page)).toEqual({ op: 'word-at', s: 8, e: 9, old: 'ואמר', new: 'קם ואמר,' });
  // לחיצה שנייה על אותו כפתור מבטלת את ההוספה
  await longPress(page, '[data-testid="rv-ftw"][data-s="10"]');
  await page.getByTestId('rv-tadd-after').tap();
  await page.getByTestId('rv-tadd-after').tap();
  await expect(page.getByTestId('rv-textra')).toHaveCount(0);
});

test('הנגן: לחיצה ארוכה על "עוד לפני" / "עוד אחרי" ממשיכה להוסיף; נגיעה מוסיפה שנייה אחת', async ({ page }) => {
  // בקשת המשתמש (09.12, 21:54): "שלוחץ עם לחיצה ארוכה בפלוס... זה עושה הרבה, מוסיף, לא צריך לחיצה [חוזרת]"
  await fakeQueue(page, STANDARD);
  const len = 8000 * 120, wav = Buffer.alloc(44 + len); wav.write('RIFF', 0); wav.writeUInt32LE(36 + len, 4); wav.write('WAVEfmt ', 8);
  wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22); wav.writeUInt32LE(8000, 24); wav.writeUInt32LE(8000, 28);
  wav.writeUInt16LE(1, 32); wav.writeUInt16LE(8, 34); wav.write('data', 36); wav.writeUInt32LE(len, 40); wav.fill(128, 44);
  await page.route('**/lab/audio/**', r => r.fulfill({ body: wav, contentType: 'audio/wav', headers: { 'Accept-Ranges': 'bytes' } }));
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: { chunks: [{ key: '0', t0: 60, u: ['אחת', 'שתיים', 'שלוש'], t: [60, 61, 62] }] } }));
  await openRecording(page);
  await page.getByTestId('rv-tab-text').tap();
  await shortTap(page, '[data-testid="rv-ftw"][data-s="1"]');
  const card = page.getByTestId('rv-ftplayer').locator('.rv-audio');
  const extra = async () => (await card.getAttribute('data-extra'))!.split(',').map(Number);
  expect(await extra()).toEqual([0, 0]);
  // נגיעה רגילה: שנייה אחת
  await page.getByTestId('rv-more-before').click();
  expect(await extra()).toEqual([1, 0]);
  // לחיצה ארוכה: ממשיך להוסיף כל עוד מחזיקים, ונעצר כשמרפים
  const hold = async (id: string, ms: number) => {
    const el = page.getByTestId(id);
    await el.dispatchEvent('pointerdown', { pointerType: 'touch', bubbles: true });
    await page.waitForTimeout(ms);
    await el.dispatchEvent('pointerup', { pointerType: 'touch', bubbles: true });
  };
  const plays = await page.evaluate(() => (window as any).__plays || 0);
  await hold('rv-more-after', 1300);
  const [, a] = await extra();
  expect(a).toBeGreaterThanOrEqual(5);                                         // הרבה יותר משנייה אחת
  await page.waitForTimeout(500);
  expect((await extra())[1]).toBe(a);                                          // אחרי שמרפים: לא ממשיך
  // ההשמעה מתחילה מחדש פעם אחת בסוף, ולא בכל שנייה שנוספה
  const after = await page.evaluate(() => (window as any).__plays || 0);
  expect(after - plays).toBeGreaterThanOrEqual(1);
  expect(after - plays).toBeLessThanOrEqual(2);
});

test('התמלול המלא: המילים שנוספו מסומנות, ו"עוד" מוסיף מילה אחרי מילה בלי לסגור את החלונית', async ({ page }) => {
  // בקשת המשתמש (09.12, 21:54): "כשאני מוסיף מילה, שיראו את המילה שהתווספה, וגם... לעשות אחרי זה עוד מילה"
  await fakeQueue(page, STANDARD);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TIMED_TEXT }));
  await openRecording(page);
  await page.getByTestId('rv-tab-text').tap();
  const w = (s: number) => page.locator(`[data-testid="rv-ftw"][data-s="${s}"]`);
  await expect(page.getByTestId('rv-ftadd')).toHaveCount(0);
  await longPress(page, '[data-testid="rv-ftw"][data-s="5"]');
  await page.getByTestId('rv-tadd-after').tap();
  await page.getByTestId('rv-textra').fill('שמענו');
  await page.getByTestId('rv-tadd-more').tap();                                // "עוד": נשמר, והחלונית נשארת
  expect(await opOf(page)).toEqual({ op: 'word-at', s: 5, e: 6, old: 'ואז', new: 'ואז שמענו' });
  await expect(page.getByTestId('rv-tpop')).toBeVisible();
  await expect(page.getByTestId('rv-textra')).toHaveValue('');
  await expect(page.getByTestId('rv-tinput')).toHaveValue('ואז שמענו');
  await page.getByTestId('rv-textra').fill('היטב');
  await page.getByTestId('rv-textra').press('Enter');                          // גם "אנטר" מוסיף וממשיך
  expect(await opOf(page)).toEqual({ op: 'word-at', s: 5, e: 6, old: 'ואז', new: 'ואז שמענו היטב' });
  await page.getByTestId('rv-textra').fill('מאוד');
  await page.getByTestId('rv-tsave').tap();                                    // "שמור": נשמר ונסגר
  expect(await opOf(page)).toEqual({ op: 'word-at', s: 5, e: 6, old: 'ואז', new: 'ואז שמענו היטב מאוד' });
  await expect(page.getByTestId('rv-tpop')).toHaveCount(0);
  // בטקסט: המילה המקורית רגילה, ומה שנוסף מסומן בנפרד
  await expect(w(5)).toHaveText(/ואז שמענו היטב מאוד/);
  await expect(w(5).getByTestId('rv-ftadd')).toHaveText(/שמענו היטב מאוד/);
  expect(await w(5).getByTestId('rv-ftadd').evaluate(el => getComputedStyle(el).fontWeight)).toBe('700');
  // הוספה לפני מילה: מסומן רק מה שנוסף
  await longPress(page, '[data-testid="rv-ftw"][data-s="8"]');
  await page.getByTestId('rv-tadd-before').tap();
  await page.getByTestId('rv-textra').fill('קם');
  await page.getByTestId('rv-tsave').tap();
  await expect(w(8).getByTestId('rv-ftadd')).toHaveText(/קם/);
  // תיקון רגיל (בלי הוספה) אינו מסומן כהוספה
  await expect(w(2).getByTestId('rv-ftadd')).toHaveCount(0);
});

test('"רק תיקונים" מסמן איפה יש מילים מוסתרות, והוספת מילה שכבר כתובה שם מקבלת אזהרה', async ({ page }) => {
  // תקלה שהמשתמש דיווח (09.12, 22:10): במצב "רק תיקונים" המילים שאחרי "כן." היו מוסתרות, זה נראה כמו מילים חסרות,
  // והוא הוסיף "אנחנו" — שכבר הייתה כתובה שם. התוצאה: "כן. אנחנו אנחנו למדנו"
  await fakeQueue(page, STANDARD);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TIMED_TEXT }));
  await openRecording(page);
  await page.getByTestId('rv-tab-text').tap();
  const w = (s: number) => page.locator(`[data-testid="rv-ftw"][data-s="${s}"]`);
  await page.getByTestId('rv-ft-only').tap();
  // שני קטעים קצרים, ובכל מקום שהטקסט ממשיך בלי להיות מוצג יש שלוש נקודות
  await expect(page.getByTestId('rv-ftrun')).toHaveCount(2);
  await expect(page.getByTestId('rv-ftgap')).toHaveCount(2);                   // אחרי הקטע הראשון ולפני השני
  await expect(page.getByTestId('rv-ftrun').first()).toHaveText(/…\s*$/);
  // נגיעה בנקודות מציגה את כל הטקסט
  await page.getByTestId('rv-ftgap').first().tap();
  await expect(page.getByTestId('rv-ftw')).toHaveCount(19);
  await expect(page.getByTestId('rv-ft-only')).toHaveAttribute('aria-checked', 'false');
  // תיבת ההוספה מראה מה כבר כתוב ליד המילה
  await longPress(page, '[data-testid="rv-ftw"][data-s="5"]');
  await page.getByTestId('rv-tadd-after').tap();
  await expect(page.getByTestId('rv-tadd-hint')).toHaveText('אחריה כבר כתוב: בא אחד ואמר');
  // מילה שכבר כתובה שם: אזהרה, ושום דבר לא נשמר
  const before = await opOf(page);
  await page.getByTestId('rv-textra').fill('בא');
  await page.getByTestId('rv-tsave').tap();
  await expect(page.locator('.rv-toast')).toContainText('המילה "בא" כבר כתובה שם');
  expect(await opOf(page)).toEqual(before);
  await expect(page.getByTestId('rv-tpop')).toBeVisible();
  // לחיצה שנייה: בכל זאת (יש מקרים של מילה שחוזרת פעמיים)
  await page.getByTestId('rv-tsave').tap();
  expect(await opOf(page)).toEqual({ op: 'word-at', s: 5, e: 6, old: 'ואז', new: 'ואז בא' });
  // מילה אחרת: בלי אזהרה. וגם "לפני" נבדק מול המילה שלפני
  await longPress(page, '[data-testid="rv-ftw"][data-s="10"]');
  await page.getByTestId('rv-tadd-before').tap();
  await expect(page.getByTestId('rv-tadd-hint')).toHaveText('לפניה כבר כתוב: אחד ואמר דבר');
  await page.getByTestId('rv-textra').fill('עוד דבר');
  await page.getByTestId('rv-tsave').tap();
  await expect(page.locator('.rv-toast')).toContainText('המילה "דבר" כבר כתובה שם');
  await page.getByTestId('rv-textra').fill('משהו');
  await page.getByTestId('rv-tsave').tap();
  expect(await opOf(page)).toEqual({ op: 'word-at', s: 10, e: 11, old: 'אחר', new: 'משהו אחר' });
  await expect(w(10).getByTestId('rv-ftadd')).toHaveText(/משהו/);
});

test('התמלול המלא, תצוגה "נקי": בלי שום סימון, ומסומן רק התיקון האחרון; בתיקון הבא הקודם מתנקה', async ({ page }) => {
  // בקשת המשתמש (09.12, 22:40): "הכול נקי, מוסיף מילה, רק זה מסומן, עובר לבא, אז הקודם כמובן תוקן, אבל הוא מתנקה ורואה רק את הבא"
  await fakeQueue(page, STANDARD);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TIMED_TEXT }));
  await openRecording(page);
  await page.getByTestId('rv-tab-text').tap();
  const w = (s: number) => page.locator(`[data-testid="rv-ftw"][data-s="${s}"]`);
  const marked = page.locator('[data-testid="rv-ftw"][data-marked="1"]');
  await expect(marked).toHaveCount(2);                                         // התצוגה הרגילה: שני התיקונים מסומנים
  // שלוש תצוגות: הכול, רק תיקונים, נקי. בחירה באחת מכבה את האחרת
  await page.getByTestId('rv-ft-only').tap();
  await page.getByTestId('rv-ft-clean').tap();
  await expect(page.getByTestId('rv-ft-clean')).toHaveAttribute('aria-checked', 'true');
  await expect(page.getByTestId('rv-ft-only')).toHaveAttribute('aria-checked', 'false');
  await expect(page.getByTestId('rv-ftw')).toHaveCount(19);                    // כל הטקסט
  await expect(marked).toHaveCount(0);                                         // בלי שום סימון
  expect(await w(2).evaluate(el => getComputedStyle(el).backgroundColor)).toBe('rgba(0, 0, 0, 0)');
  // מוסיפים מילה: רק היא מסומנת
  await longPress(page, '[data-testid="rv-ftw"][data-s="5"]');
  await page.getByTestId('rv-tadd-after').tap();
  await page.getByTestId('rv-textra').fill('שמענו');
  await page.getByTestId('rv-tsave').tap();
  await expect(marked).toHaveCount(1);
  await expect(w(5)).toHaveClass(/last/);
  await expect(w(5).getByTestId('rv-ftadd')).toHaveText(/שמענו/);
  // התיקון הבא: הקודם מתנקה (הוא נשאר מתוקן), ורק החדש מסומן
  await longPress(page, '[data-testid="rv-ftw"][data-s="9"]');
  await page.getByTestId('rv-tinput').fill('דברים');
  await page.getByTestId('rv-tsave').tap();
  await expect(marked).toHaveCount(1);
  await expect(w(9)).toHaveClass(/last/);
  await expect(w(5)).not.toHaveClass(/last/);
  await expect(w(5)).toHaveText(/ואז שמענו/);                                  // התיקון הקודם נשאר בטקסט
  await expect(w(5).getByTestId('rv-ftadd')).toHaveCount(0);
  // מילה שסומנה "לא נאמרה" נעלמת מהתצוגה הנקייה כשעוברים הלאה
  await longPress(page, '[data-testid="rv-ftw"][data-s="12"]');
  await page.getByTestId('rv-tdrop').tap();
  await expect(w(12)).toHaveText(/∅/);
  await longPress(page, '[data-testid="rv-ftw"][data-s="14"]');
  await page.getByTestId('rv-tinput').fill('מדוע');
  await page.getByTestId('rv-tsave').tap();
  await expect(w(12)).toHaveCount(0);
  // הבחירה נשמרת, ובחזרה לתצוגה הרגילה כל התיקונים מסומנים שוב
  expect(await page.evaluate(() => localStorage.getItem('review-ft-clean'))).toBe('1');
  await page.getByTestId('rv-ft-clean').tap();
  await expect(marked).toHaveCount(6);                                         // שניים מהמחשב, וארבעה שנעשו עכשיו
});

test('התמלול המלא: הכפתור "N פתוחים" מציג רק את המקומות שעוד לא הוכרעו, וכל אחד שנסגר יורד מהרשימה', async ({ page }) => {
  // המשתמש (09.12, 23:05): "איפה 75 הקשים, למה לא רואה אותם" — הם היו מפוזרים בטקסט, ובתצוגה הנקייה בלי שום סימון
  const TEXT = { chunks: [
    { key: '0', t0: 5, u: ['אחת', 'שתיים', 'שלוש', 'ארבע', 'חמש', ['מובהר', 'מובהר', 'o', 'w:22', 1], ['להלן', 'להלום', 'f', 'c9', 1], ['ברמו', 'ברמו', 'o', 'w:22', 1],
      'שש', 'שבע', 'שמונה', 'תשע', 'עשר', 'אחת-עשרה', 'שתים-עשרה'], t: [5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19] },
    { key: '15', t0: 70, u: ['קטע', 'בלי', 'מקומות', 'פתוחים'], t: [70, 71, 72, 73] },
    { key: '19', t0: 130, u: ['עוד', ['נוהגים', 'נוהגים', 'o', 'w:40', 1], 'כך'], t: [130, 131, 132] },
  ] };
  await fakeQueue(page, STANDARD);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TEXT }));
  await openRecording(page);
  await page.getByTestId('rv-tab-text').tap();
  const btn = page.getByTestId('rv-ft-open');
  await expect(btn).toHaveText('3 פתוחים');
  await expect(page.getByTestId('rv-ftw')).toHaveCount(22);
  await page.getByTestId('rv-ft-clean').tap();                                 // גם מהתצוגה הנקייה, שבה אין סימונים
  await btn.tap();
  await expect(btn).toHaveAttribute('aria-checked', 'true');
  await expect(page.getByTestId('rv-ft-clean')).toHaveAttribute('aria-checked', 'false');
  // רק שני הקטעים שיש בהם מקום פתוח, עם שלוש מילים מכל צד; הקטע האמצעי לא מוצג
  await expect(page.getByTestId('rv-ftrun')).toHaveCount(2);
  await expect(page.locator('[data-testid="rv-ftw"][data-kind="o"]')).toHaveCount(3);
  await expect(page.getByTestId('rv-ft')).not.toContainText('בלי');
  await expect(page.getByTestId('rv-ft')).not.toContainText('אחת-עשרה');
  await expect(page.getByTestId('rv-ft')).toContainText('שלוש');
  // סוגרים מקום אחד: הוא יורד מהרשימה, והמספר יורד
  await longPress(page, '[data-testid="rv-ftw"][data-s="20"]');
  await page.getByTestId('rv-tok').tap();
  await expect(btn).toHaveText('2 פתוחים');
  await expect(page.getByTestId('rv-ftrun')).toHaveCount(1);
  // "הכול נכון" על השאר: לא נשאר כלום
  await longPress(page, '[data-testid="rv-ftw"][data-s="5"]');
  await page.getByTestId('rv-tok').tap();
  await longPress(page, '[data-testid="rv-ftw"][data-s="7"]');
  await page.getByTestId('rv-tok').tap();
  await expect(page.getByTestId('rv-ft-noopen')).toContainText('לא נשארו מקומות פתוחים');
  await btn.tap();                                                             // חזרה לכל הטקסט
  await expect(page.getByTestId('rv-ftw')).toHaveCount(22);
});

test('תור ריק אינו "הכול נבדק": מילים שעוד לא הוכרעו נספרות בלוח הדקות, ויש כפתור שמוביל אליהן', async ({ page }) => {
  // המשתמש (09.12, 23:00): "כתוב שנבדקו הכול... זה אפילו אם יש כאלה שדילגתי או לא עניתי? זה נראה שהכול נענה. מה הולך פה?"
  // 73 מילים של מקומות שיצאו מהתור לא נספרו, והלוח סימן ✓ על כל הדקות
  const TEXT = { chunks: [
    { key: '0', t0: 5, u: ['אחת', 'שתיים', ['מובהר', 'מובהר', 'o', 'w:22', 1], ['להלן', 'להלום', 'f', 'c9', 1], ['ברמו', 'ברמו', 'o', 'w:22', 1], 'שש'], t: [5, 6, 10, 11, 12, 13] },
    { key: '6', t0: 70, u: ['קטע', 'בלי', 'מקומות', 'פתוחים'], t: [70, 71, 72, 73] },
    { key: '10', t0: 130, u: ['עוד', ['נוהגים', 'נוהגים', 'o', 'w:40', 1], 'כך'], t: [130, 131, 132] },
  ] };
  await fakeQueue(page, []);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TEXT }));
  await page.goto(SITE + '/review?mock=1');
  await expect(page.locator('.rv-rec')).toHaveCount(1, { timeout: 40_000 });
  await expect(page.getByTestId('rv-rec-done')).toContainText('התור ריק');      // לא "הכול נבדק"
  await page.locator('.rv-rec').click();
  // לשונית "לבדיקה": התור ריק, אבל כתוב כמה מילים עוד לא הוכרעו
  await expect(page.getByTestId('rv-count')).toContainText('אין כרגע מקומות לבדיקה');
  await expect(page.getByTestId('rv-open-words-todo')).toContainText('נשארו 3 מילים שעוד לא הוכרעו');
  await expect(page.locator('.rv-card')).not.toContainText('כבר נבדקו');
  // לשונית "נבדקו": הדקות שיש בהן מילים פתוחות אינן מסומנות כבוצעו
  await page.getByTestId('rv-tab-done').tap();
  await expect(page.getByTestId('rv-hsum')).toContainText('מילים שעוד לא הוכרעו 3');
  await expect(page.getByTestId('rv-hsum')).toContainText('דקות שנשארו 2');
  const min = (m: number) => page.locator(`[data-testid="rv-min"][data-min="${m}"]`);
  await expect(min(0)).toHaveAttribute('data-state', 'open');
  await expect(min(0)).toContainText('2');
  await expect(min(1)).toHaveAttribute('data-state', 'empty');
  await expect(min(2)).toHaveAttribute('data-state', 'open');
  // מהדקה: כפתור שמוביל לתמלול המלא, בתצוגה של המקומות הפתוחים בלבד
  await min(0).tap();
  await page.getByTestId('rv-min-words').tap();
  await expect(page.getByTestId('rv-tab-text')).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByTestId('rv-ft-open')).toHaveAttribute('aria-checked', 'true');
  await expect(page.locator('[data-testid="rv-ftw"][data-kind="o"]')).toHaveCount(3);
  // סוגרים את כולן: הלוח מתעדכן
  for (const s of [2, 4, 11]) { await longPress(page, `[data-testid="rv-ftw"][data-s="${s}"]`); await page.getByTestId('rv-tok').tap(); }
  await page.getByTestId('rv-tab-done').tap();
  await expect(page.getByTestId('rv-open-words')).toHaveCount(0);
  await page.getByTestId('rv-tab-todo').tap();
  await expect(page.getByTestId('rv-open-words-todo')).toHaveCount(0);
});

test('מקום שתוקן בחלקו: המילים שנשארו הן שאלה בתור, עונים עליה מהתור או מהתמלול המלא, והיא נסגרת בשניהם', async ({ page }) => {
  // המשתמש (09.12, 23:10): "איך קרה שלא ראיתי אותם?" — מקום שתוקנה בו מילה אחת יצא מהתור כולו. עכשיו כל רצף שנשאר הוא שאלה
  const part = (id: string, t0: number, a: string, b: string, before: string, after: string) => ({ ...place(id, t0, a, b, before, after), tier: 'b', partial: 22 });
  const ITEMS = [part('r:2-3', 10, 'מובהר', 'מבואר', 'אחת שתיים', 'להלן ברמו'), part('r:4-5', 12, 'ברמו', 'ברמ"א', 'מובהר להלן', 'שש')];
  const TEXT = { chunks: [{ key: '0', t0: 5, u: ['אחת', 'שתיים', ['מובהר', 'מובהר', 'o', 'r:2-3', 1], ['להלן', 'להלום', 'f', 'c9', 1], ['ברמו', 'ברמו', 'o', 'r:4-5', 1], 'שש'], t: [5, 6, 10, 11, 12, 13] }] };
  await fakeQueue(page, ITEMS);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TEXT }));
  await openRecording(page);
  expect(await count(page)).toBe(2);                                          // שתי השאלות בתור, ולא "מילים שעוד לא הוכרעו" בנפרד
  await expect(page.getByTestId('rv-open-words-todo')).toHaveCount(0);
  const w = (s: number) => page.locator(`[data-testid="rv-ftw"][data-s="${s}"]`);
  // בתמלול המלא: כל רצף הוא יחידה פתוחה אחת, ולחיצה ארוכה פותחת את השאלה עם הנוסחים
  await page.getByTestId('rv-tab-text').tap();
  await expect(page.getByTestId('rv-ft-open')).toHaveText('2 פתוחים');
  await longPress(page, '[data-testid="rv-ftw"][data-s="2"]');
  await expect(page.getByTestId('rv-tpop')).toHaveAttribute('data-spot', '1');
  await expect(page.getByTestId('rv-topt')).toHaveText(['מבואר']);
  await page.getByTestId('rv-topt').tap();
  await page.getByTestId('rv-tsave').tap();
  expect(JSON.parse((await page.getByTestId('review-app').getAttribute('data-rv-lastspot')) || 'null')).toMatchObject({ item: 'r:2-3', kind: 'pick', chosen: 'מבואר' });
  await expect(w(2)).toHaveAttribute('data-kind', 'p');
  await expect(page.getByTestId('rv-ft-open')).toHaveText('1 פתוחים');
  // השאלה השנייה: עונים מהתור. גם בתמלול המלא היא כבר לא פתוחה
  await page.getByTestId('rv-tab-todo').tap();
  expect(await count(page)).toBe(1);
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(page.getByTestId('rv-place')).toHaveText('ברמו');
  await page.locator('.rv-ans').nth(1).click();                               // הנוסח האחר: ברמ"א
  expect(await lastAnswer(page)).toMatchObject({ kind: 'pick', chosen: 'ברמ"א' });
  // אחרי התשובה האחרונה מוצג "סיימת את התור" (עם השהיה קצרה של מעבר לשאלה הבאה). מחכים לו, ואז חוזרים לרשימה
  await expect(page.getByTestId('review-app')).toHaveAttribute('data-rv-screen', 'done');
  await page.getByRole('button', { name: 'לכל ההקלטות' }).first().click();
  await expect(page.getByTestId('review-app')).toHaveAttribute('data-rv-screen', 'home');
  await page.locator('.rv-rec').first().click();
  await page.getByTestId('rv-tab-text').tap();
  await expect(w(4)).toHaveAttribute('data-kind', 'p');
  await expect(w(4)).toHaveText(/ברמ"א/);
  await expect(page.getByTestId('rv-ft-open')).toHaveCount(0);
});

test('כללים לפי נושא: נושאי השיעור, והמתג "רק בשיעורי..." ליד "קבוע"', async ({ page }) => {
  // בקשת המשתמש (10.12, 11:40): "כלל קבוע בשיעורי גמרא והלכה... שיהיה גם אפשרות לכללים לשיעורים בנושאי..."
  await fakeQueue(page, KEDERA);
  await openRecording(page);
  await page.getByTestId('rv-rules-open').tap();
  await expect(page.getByTestId('rv-topics-list')).toHaveText('אין');
  // בלי נושאים לשיעור: אין מתג "רק בשיעורי..."
  await page.getByTestId('rv-rule-perm-sw').tap();
  await expect(page.getByTestId('rv-rule-topic-sw')).toHaveCount(0);
  await page.getByTestId('rv-rule-perm-sw').tap();
  // קובעים נושאים לשיעור
  await page.getByTestId('rv-topics-edit').tap();
  await page.getByTestId('rv-topics-input').fill('גמרא, הלכה ,גמרא');
  await page.getByTestId('rv-topics-save').tap();
  expect(await opOf(page)).toEqual({ op: 'topics', topics: ['גמרא', 'הלכה'] });
  await expect(page.getByTestId('rv-topics-list')).toHaveText('גמרא, הלכה');
  // כלל קבוע לפי נושא
  await page.getByTestId('rv-rule-from').fill('חומרה');
  await page.getByTestId('rv-rule-to').fill('חומרא');
  await page.getByTestId('rv-rule-perm-sw').tap();
  await expect(page.getByTestId('rv-rule-topic-sw')).toContainText('רק בשיעורי גמרא, הלכה');
  await page.getByTestId('rv-rule-topic-sw').tap();
  await page.getByTestId('rv-rule-add').tap();
  expect(await opOf(page)).toMatchObject({ op: 'rule', from: ['חומרה'], to: 'חומרא', scope: 'global', topics: ['גמרא', 'הלכה'] });
  await expect(page.locator('.rv-toast')).toContainText('נשמר לשיעורי גמרא, הלכה');
  await expect(page.getByTestId('rv-rule-perm')).toHaveText(/שיעורי גמרא, הלכה/);
  // עריכה: המתג מתמלא, וכיבוי שלו הופך את הכלל לקבוע לכל השיעורים
  await page.getByTestId('rv-rule-edit').tap();
  await expect(page.getByTestId('rv-rule-topic-sw')).toHaveAttribute('aria-checked', 'true');
  await page.getByTestId('rv-rule-topic-sw').tap();
  await page.getByTestId('rv-rule-add').tap();
  expect(await opOf(page)).toMatchObject({ op: 'rule-edit', scope: 'global', topics: [] });
  await expect(page.getByTestId('rv-rule-perm')).toHaveText(/קבוע/);
  // גם בחלונית של מילה: "להחליף כך בכל השיעור" ← "קבוע" ← "רק בשיעורי..."
  await page.locator('.rv-sheet').getByRole('button', { name: 'סגור' }).click();
  await page.getByRole('button', { name: 'התחל' }).click();
  await page.getByTestId('rv-ctx').first().tap();
  await page.getByTestId('rv-cinput').fill('מילהאחרת');
  await page.getByTestId('rv-call').tap();
  await expect(page.getByTestId('rv-ctopic')).toHaveCount(0);
  await page.getByTestId('rv-cperm').tap();
  await expect(page.getByTestId('rv-ctopic')).toContainText('רק בשיעורי גמרא, הלכה');
});

test('"נכון" על מילה פתוחה שהכלל מציג אחרת שומר את מה שמוצג, ולא את המילה הגולמית', async ({ page }) => {
  // תקלה מ-10.12: "המרשל" הוצגה "המהרש"ל" (כלל של השיעור), המשתמש לחץ "נכון", ונשמרה "המרשל" כמאושרת
  const TEXT = { chunks: [{ key: '0', t0: 5, u: ['מביאים', ['את', 'את', 'o', 'w:9', 1], ['המהרש"ל', 'המרשל', 'o', 'w:9', 1], ['אומר', 'אומר', 'o', 'w:9', 1], 'סוף'] }] };
  await fakeQueue(page, STANDARD);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TEXT }));
  await openRecording(page);
  await page.getByTestId('rv-tab-text').tap();
  await longPress(page, '[data-testid="rv-ftw"][data-s="2"]');
  await page.getByTestId('rv-tok').tap();
  expect(await opOf(page)).toEqual({ op: 'word-at', s: 2, e: 3, old: 'המרשל', new: 'המהרש"ל' });
  // מילה שהכלל לא שינה: אישור רגיל
  await longPress(page, '[data-testid="rv-ftw"][data-s="1"]');
  await page.getByTestId('rv-tok').tap();
  expect(await opOf(page)).toEqual({ op: 'word-at', s: 1, e: 2, old: 'את', new: 'את', confirm: true });
});

// ------------------------------------------------------------------ 10.12.2026, 15:50: השורה התחתונה (כ1–כ6)
test('השורה התחתונה: שבעה כפתורים קטנים בשורה אחת, בלי "דלג"; אישור, הבא, והקודם שמחזיר לשאלה שנענתה', async ({ page }) => {
  await fakeQueue(page, STANDARD);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  const bar = page.getByTestId('rv-bar'), place = page.getByTestId('rv-place');
  const buttons = bar.locator('button');
  await expect(buttons).toHaveCount(7);
  expect(await buttons.evaluateAll(bs => bs.map(b => b.getAttribute('aria-label') || (b.textContent || '').trim())))
    .toEqual(['בטל', 'ודאי — שמעתי ואין ספק', 'הקלד', 'אישור', 'לא ברור', 'הקודם', 'הבא']);   // 13.12: "הקודם" צמוד ל"הבא"
  await expect(bar.getByText('דלג')).toHaveCount(0);
  // שורה אחת: כל הכפתורים באותו גובה, ואף אחד לא חורג מהרוחב שלו (גם במסך של 390)
  const boxes = await buttons.evaluateAll(bs => bs.map(b => { const r = b.getBoundingClientRect(); return { top: Math.round(r.top), over: b.scrollWidth > b.clientWidth + 1 }; }));
  expect(new Set(boxes.map(b => b.top)).size).toBe(1);
  expect(boxes.some(b => b.over)).toBe(false);
  await expect(page.getByTestId('rv-prev')).toBeDisabled();                 // עוד לא עברנו על שום שאלה
  // ✓ אישור: שומר את מה שמוצג במקום המודגש
  const w0 = (await place.innerText()).trim();
  await page.getByTestId('rv-approve').tap();
  expect(await lastAnswer(page)).toEqual({ kind: 'pick', chosen: w0, typed: null, certain: false });
  await expect(place).not.toHaveText(w0);                                   // מעבר אוטומטי אחרי תשובה (ברירת המחדל)
  // ← הבא: לשאלה הבאה בלי לענות
  const w1 = (await place.innerText()).trim();
  await page.getByTestId('rv-bar-next').tap();
  await expect(place).not.toHaveText(w1);
  // → הקודם: לשאלה שדילגנו עליה, ושוב — לשאלה שנענתה: התשובה מוצגת, "הבא" משאיר אותה
  await page.getByTestId('rv-prev').tap();
  await expect(place).toHaveText(w1);
  await expect(page.getByTestId('rv-held')).toHaveCount(0);
  await page.getByTestId('rv-prev').tap();
  await expect(place).toHaveText(w0);
  await expect(page.getByTestId('rv-held')).toContainText(w0);
  await page.getByTestId('rv-bar-next').tap();
  await expect(place).toHaveText(w1);                                      // חזרה לאן שהיינו, והתשובה נשארה
  expect(await lastAnswer(page)).toEqual({ kind: 'pick', chosen: w0, typed: null, certain: false });
  // שוב אחורה, ותשובה אחרת מחליפה את הקודמת
  await page.getByTestId('rv-prev').tap();
  await expect(place).toHaveText(w0);
  const other = w0.replace('מילה', 'מלה');
  await page.locator('.rv-ans', { hasText: other }).first().tap();
  expect(await lastAnswer(page)).toEqual({ kind: 'pick', chosen: other, typed: null, certain: false });
});

test('מילה שתוקנה מההקשר של שאלה אחת, ושייכת לשאלה אחרת: מוצגת שם מתוקנת מיד, והאישור שומר אותה עם שאר המילים', async ({ page }) => {
  // שאלה א על מילה 10; שאלה ב על מילים 11–12. המילה השנייה אחרי א ("גימל", מילה 12) היא המילה השנייה של ב
  await fakeQueue(page, [
    place('r:10-11', 10, 'אלף', 'אלפא', 'אחת שתיים שלוש ארבע', 'בית גימל דלת הא'),
    place('r:11-13', 20, 'בית גימל', 'בית גמל', 'שלוש ארבע אלף', 'דלת הא וו זין'),
  ]);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  const placeEl = page.getByTestId('rv-place');
  await expect(placeEl).toHaveText('אלף');
  await page.locator('[data-testid="rv-ctx-after"][data-d="2"]').tap();
  await expect(page.getByTestId('rv-cinput')).toHaveValue('גימל');
  await page.getByTestId('rv-cinput').fill('גמליאל');
  await page.getByTestId('rv-csave').tap();
  await expect(page.getByTestId('rv-cpop')).toHaveCount(0);
  await page.getByTestId('rv-bar-next').tap();                              // לשאלה ב, בלי לענות על א
  await expect(placeEl).toContainText('בית');
  await expect(placeEl).toContainText('גמליאל');                            // התיקון מוצג מיד בשאלה שהמילה שייכת לה
  await expect(placeEl).not.toContainText('גימל');
  await page.getByTestId('rv-approve').tap();
  expect(await lastAnswer(page)).toEqual({ kind: 'typed', chosen: null, typed: 'בית גמליאל', certain: false });
});

test('כלל חדש על מילה שכבר יש לה כלל: מתחיל באותה רמה של הכלל הקיים, ומראה אותו (10.12.2026, יט5)', async ({ page }) => {
  // מה שקרה: הכלל הוודאי "מרשל" ירד ל"אחוזים גבוהים" — הטלפון סימן מראש "אחוזים גבוהים" כי המילה אמיתית בשיעור
  const TEXT = { chunks: [{ key: '0', t0: 5, u: ['שמו', 'את', 'המכסה', 'על', 'גדרה', 'של', 'בשר', 'אתה', 'צודק'] }] };
  await fakeQueue(page, KEDERA);
  await page.route('**/lab/api/text/**', r => r.fulfill({ json: TEXT }));
  await openRecording(page);
  await page.getByTestId('rv-tab-text').tap();
  await expect(page.getByTestId('rv-ftw')).toHaveCount(9);
  await page.getByTestId('rv-tab-todo').tap();
  await page.getByTestId('rv-rules-open').tap();
  // "אתה" — מילה אמיתית: בלי כלל קיים מסומן "אחוזים גבוהים"; בוחרים "ודאי" ושומרים
  await page.getByTestId('rv-rule-from').fill('אתה');
  await page.getByTestId('rv-rule-to').fill('תתאה');
  await expect(page.getByTestId('rv-rule-ask')).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByTestId('rv-rule-exists')).toHaveCount(0);
  await page.getByTestId('rv-rule-sure').tap();
  await page.getByTestId('rv-rule-add').tap();
  expect(await opOf(page)).toMatchObject({ op: 'rule', from: ['אתה'], to: 'תתאה', sure: true });
  // שוב על אותה מילה: מתחיל ב"ודאי", כמו הכלל הקיים, ומראה אותו
  await page.getByTestId('rv-rule-from').fill('אתה');
  await page.getByTestId('rv-rule-to').fill('תתאה');
  await expect(page.getByTestId('rv-rule-sure')).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByTestId('rv-rule-exists')).toContainText('אתה ← תתאה');
  await expect(page.getByTestId('rv-rule-exists')).toContainText('ודאי');
});

test('הטלפון שולח עם התשובה את ההקשר שהציג — שתי מילים לכל צד, לפני כללי ההחלפה (10.12.2026, יט6)', async ({ page }) => {
  await fakeQueue(page, KEDERA);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(page.getByTestId('rv-place')).toHaveText('גדרה');
  await page.getByTestId('rv-approve').tap();
  const names = JSON.parse((await page.getByTestId('review-app').getAttribute('data-rv-lastnames')) || '[]') as string[];
  const tag = names.find(n => n.startsWith('@ctx:'));
  expect(tag).toBeTruthy();
  expect(JSON.parse(tag!.slice(5))).toEqual({ b: ['המכסה', 'על'], a: ['של', 'בשר'] });
  expect(names.length).toBeLessThanOrEqual(8);
});

// ------------------------------------------------------------------ 10.12.2026, 17:35: התכתבות מתוך האפליקציה (כג1)
test('הודעה למחשב מתוך האפליקציה: נשלחת עם המסך והשאלה, מוצגת בשיחה, והתשובה מהמחשב מופיעה באותה חלונית', async ({ page }) => {
  await fakeQueue(page, KEDERA);
  let replies: object[] = [];
  await page.route('**/lab/api/chat', r => r.fulfill({ json: { messages: replies } }));
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(page.getByTestId('rv-place')).toHaveText('גדרה');
  await page.getByTestId('rv-report').tap();
  const sheet = page.getByTestId('rv-chat');
  await expect(sheet).toBeVisible();
  await expect(page.getByTestId('rv-chat-send')).toBeDisabled();             // הודעה ריקה לא נשלחת
  await page.getByTestId('rv-chat-input').fill('הקודם לא חזר לשאלה');
  await page.getByTestId('rv-chat-send').tap();
  const op = await opOf(page);
  expect(op).toMatchObject({ op: 'note', text: 'הקודם לא חזר לשאלה', ctx: { screen: 'question', q: 'r:10-11', place: 'גדרה', pos: '1/4' } });
  await expect(page.getByTestId('rv-msg-out')).toHaveText('הקודם לא חזר לשאלה');
  await expect(page.getByTestId('rv-chat-input')).toHaveValue('');
  // התשובה מהמחשב מגיעה לאותה חלונית (נבדקת כל כמה שניות כשהיא פתוחה)
  replies = [{ id: op.id, from: 'user', text: 'הקודם לא חזר לשאלה', at: op.at }, { id: 'c-1', from: 'claude', text: 'בודק את זה עכשיו', at: '2026-12-10T18:00:00' }];
  await expect(page.getByTestId('rv-msg-in')).toHaveText('בודק את זה עכשיו', { timeout: 15_000 });
  await expect(page.getByTestId('rv-msg-out')).toHaveCount(1);               // ההודעה שלי לא מוכפלת כשהיא חוזרת מהמחשב
  await sheet.getByRole('button', { name: 'סגור' }).click();
  await expect(sheet).toHaveCount(0);
  await expect(page.getByTestId('rv-place')).toHaveText('גדרה');             // נשארים באותה שאלה
});

test('אחרי בחירה, המקום המודגש מציג את מה שבחרת — ולא את הטקסט הגולמי של המנוע (10.12.2026, 18:00)', async ({ page }) => {
  // המשתמש: "אני בוחר משהו, הוא עושה משהו אחר" — התשובה נשמרה נכון, אבל המקום המודגש חזר להציג את הטקסט של המנוע
  await fakeQueue(page, STANDARD);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await toggle(page, 'rv-advance');                                         // נשארים בשאלה אחרי תשובה
  const place = page.getByTestId('rv-place');
  await expect(place).toHaveText('מילה0');
  await page.locator('.rv-ans', { hasText: 'מלה0' }).first().tap();
  await expect(page.getByTestId('rv-held')).toContainText('מלה0');
  await expect(place).toHaveText('מלה0');                                   // המקום מציג את הבחירה
  await expect(place).toHaveAttribute('data-answered', '1');
  await page.getByTestId('rv-bar-next').tap();                              // ובשאלה הבאה — שוב הטקסט שלה
  await expect(place).toHaveText('מילה1');
  await expect(place).not.toHaveAttribute('data-answered', '1');
  await page.getByTestId('rv-prev').tap();                                  // "הקודם": חוזרים, והתשובה מוצגת על המקום
  await expect(place).toHaveText('מלה0');
});

test('מקום שכבר נענה: לחיצה ארוכה על מילה אחת מתקנת רק אותה, נשמר מיד, נשארים בשאלה, והמילה נשארת גם בנוסח אחר שנבחר (10.12.2026, 18:16)', async ({ page }) => {
  // המשתמש (צילום, "לחיים"): "למה הוא לא נותן? ברגע שאני משנה ידנית כל מילה בטקסט הזה, הוא מקבל את זה, ואת אותה מילה הוא משנה
  // גם בתצוגה של התמלולים... והשאלה לא עוברת... כל תמלול שאני רוצה אני יכול לבחור, וחוץ מהמילה הזאת שכבר סימנתי, כל שאר המילים יתקבלו מהתמלול"
  const long = { id: 'r:50-55', kind: 'ref', tier: 'b', why: '', old_key: 'x', t0: 50, t1: 55, before: ['לפני'], place: 'ויש מחמירים בכיסוי דאפילו בשביל', after: ['אחרי'],
    readings: two('ויש מחמירים בכיסוי דאפילו בשביל', 'ויש מחמירים בכסוי דאף על פי'), severity: BIG };
  await fakeQueue(page, [long, place('r:60-61', 60, 'אמר', 'אומר', 'הוא', 'כך')]);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await page.locator('.rv-ans').nth(0).locator('.n').tap();                   // עונים: הנוסח הראשון (המעבר האוטומטי פועל, כמו אצל המשתמש)
  expect(await lastAnswer(page)).toMatchObject({ kind: 'pick', chosen: 'ויש מחמירים בכיסוי דאפילו בשביל' });
  await page.waitForTimeout(350);
  // חוזרים לתשובה דרך "נבדקו" — מצב "עריכת תשובות", כמו בצילום
  await page.getByRole('button', { name: 'לכל ההקלטות' }).click();
  await page.locator('.rv-rec').first().click();
  await page.getByTestId('rv-tab-done').tap();
  await page.locator('[data-testid="rv-min"][data-min="0"]').tap();
  await page.getByTestId('rv-hrow').nth(0).tap();
  await expect(page.getByTestId('rv-editbar')).toBeVisible();
  const mark = page.getByTestId('rv-place'), second = page.locator('.rv-ans').nth(1);
  await expect(mark).toHaveAttribute('data-answered', '1');
  await expect(mark).toHaveText('ויש מחמירים בכיסוי דאפילו בשביל');
  await expect(page.getByTestId('rv-lw')).toHaveCount(5);                      // בלי שום מתג: בתשובה קיימת כל מילה לבדה
  // 19:45, המשתמש: "אם לוחץ לחיצה ארוכה נפתח האפשרות עריכה, ואם קצרה זה פותח את החלונות של כל מקום"
  await page.getByTestId('rv-lw').nth(2).tap();                               // נגיעה קצרה: החלונית של כל המקום
  await expect(page.getByTestId('rv-wpop')).toBeVisible();
  await expect(page.getByTestId('rv-cpop')).toHaveCount(0);
  await expect(page.getByTestId('rv-delete')).toBeVisible();                   // ובה גם "מחק את התשובה"
  await page.getByTestId('rv-wpop').getByRole('button', { name: 'סגור' }).tap();
  await longPress(page, '[data-testid="rv-lw"] >> nth=2');                    // לחיצה ארוכה על "בכיסוי": עריכה של המילה הזאת
  await expect(page.getByTestId('rv-cpop')).toBeVisible();
  await expect(page.getByTestId('rv-wpop')).toHaveCount(0);                    // ורק היא — החלונית של כל המקום לא נפתחת מעליה
  await page.getByTestId('rv-cinput').fill('בבישול');
  await page.getByTestId('rv-csave').tap();
  expect(await lastAnswer(page)).toMatchObject({ kind: 'typed', typed: 'ויש מחמירים בבישול דאפילו בשביל' });   // נשמר מיד
  await page.waitForTimeout(500);
  await expect(page.getByTestId('rv-editdone')).toHaveCount(0);                // השאלה לא עוברת, גם כשהמעבר האוטומטי פועל
  await expect(mark).toHaveText('ויש מחמירים בבישול דאפילו בשביל');           // והמקום מציג את התיקון
  await expect(page.getByTestId('rv-lw').nth(2)).toHaveClass(/fixed/);
  await expect(page.getByTestId('rv-pfix')).toHaveCount(0);                    // כבר נשמר: אין מה לאשר שוב
  await expect(second).toContainText('ויש מחמירים בבישול דאף על פי');          // המילה מוצגת גם בנוסח של המתמלל האחר
  // נמצא במכשיר המדומה (20:29): מוחקים עוד מילה בתשובה — והמילה הקבועה חייבת להישאר על המילה שלה בכל הנוסחים
  const first = page.locator('.rv-ans').nth(0);
  await longPress(page, '[data-testid="rv-lw"] >> nth=1');                    // "מחמירים"
  await page.getByTestId('rv-cpop').getByRole('button', { name: 'המילה לא נאמרה' }).tap();
  expect(await lastAnswer(page)).toMatchObject({ kind: 'typed', typed: 'ויש בבישול דאפילו בשביל' });
  await expect(first).toContainText('ויש בבישול דאפילו בשביל');               // ולא "ויש בבישול בכיסוי דאפילו בשביל"
  await expect(second).toContainText('ויש בבישול דאף על פי');
  await expect(page.getByTestId('rv-editdone')).toHaveCount(0);                // עדיין באותה שאלה
  await second.locator('.n').tap();                                           // בוחרים את הנוסח האחר: המילים שנקבעו נשארות, השאר שלו
  expect(await lastAnswer(page)).toMatchObject({ kind: 'typed', typed: 'ויש בבישול דאף על פי' });
});

test('כפתור ההודעות: פתיחה מצלמת את המסך, נגיעה בתמונה מסמנת את הנקודה, ואפשר להקליט הודעה קולית (10.12.2026)', async ({ page }) => {
  // המשתמש: "דרך הכפתור של הבועה אני אוכל גם להקליט, וגם כשאני פותח את הבועה באותו עמוד, זה אוטומטית מצלם את התמונה
  // ויהיה סימון שאני יכול לסמן מה הנקודה"
  await page.addInitScript(() => {
    const w = window as unknown as { __rvTestCapture: () => Promise<string>; __shots?: number };
    // בטלפון זה צילום אמיתי של המסך (החלק של המכשיר); כאן תמונה מלאכותית באותו יחס כמו המסך
    w.__rvTestCapture = async () => {
      const c = document.createElement('canvas'); c.width = 180; c.height = Math.round(180 * innerHeight / innerWidth);
      const g = c.getContext('2d')!; g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
      w.__shots = (w.__shots || 0) + 1;
      return c.toDataURL('image/jpeg', 0.8);
    };
    // מיקרופון מלאכותי: צליל רציף
    Object.defineProperty(navigator.mediaDevices, 'getUserMedia', { configurable: true, value: async () => {
      const ac = new AudioContext(), osc = ac.createOscillator(), out = ac.createMediaStreamDestination();
      osc.connect(out); osc.start();
      return out.stream;
    } });
  });
  await fakeQueue(page, KEDERA);
  await page.route('**/lab/api/chat', r => r.fulfill({ json: { messages: [] } }));
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  const place = page.getByTestId('rv-place');
  await expect(place).toHaveText('גדרה');
  const box = (await place.boundingBox())!, view = page.viewportSize()!;
  const fx = (box.x + box.width / 2) / view.width, fy = (box.y + box.height / 2) / view.height;      // איפה המקום המודגש על המסך
  await page.getByTestId('rv-report').tap();
  const img = page.getByTestId('rv-shot-img'), send = page.getByTestId('rv-chat-send');
  await expect(img).toBeVisible();                                            // הצילום נלקח לבד, בפתיחה
  expect(await page.evaluate(() => (window as unknown as { __shots?: number }).__shots)).toBe(1);
  await expect(send).toBeDisabled();
  await expect(page.getByTestId('rv-shot-mark')).toHaveCount(0);
  // מסמנים על הצילום את המקום המודגש
  const ib = (await img.boundingBox())!;
  await img.tap({ position: { x: ib.width * fx, y: ib.height * fy } });
  await expect(page.getByTestId('rv-shot-mark')).toBeVisible();
  await expect(page.getByTestId('rv-shot-note')).toContainText('הנקודה סומנה');
  await expect(send).toBeEnabled();                                           // סימון לבדו מספיק כדי לשלוח
  // מקליטים
  const mic = page.getByTestId('rv-chat-mic');
  await mic.tap();
  await expect(mic).toHaveAttribute('data-rec', '1');
  await expect(send).toBeDisabled();                                          // לא שולחים באמצע הקלטה
  await page.waitForTimeout(1300);
  await mic.tap();
  await expect(page.getByTestId('rv-voice')).toContainText('הקלטה 0:0');
  await send.tap();
  const op = await opOf(page);
  expect(op).toMatchObject({ op: 'note', text: '', ctx: { screen: 'question', q: 'r:10-11', place: 'גדרה' }, mark: { el: { id: 'rv-lw', text: 'גדרה' } }, voice: { path: null } });   // המילה עצמה שמתחת לנקודה
  expect(Math.abs(op.mark.x - fx)).toBeLessThan(0.03);
  expect(Math.abs(op.mark.y - fy)).toBeLessThan(0.03);
  expect(op.voice.secs).toBeGreaterThanOrEqual(1);
  expect(op.voice.bytes).toBeGreaterThan(0);
  expect(String(op.img)).toMatch(/^data:image\/jpeg;base64,/);
  expect(op.imgLen).toBeGreaterThan(200);
  await expect(page.getByTestId('rv-msg-out')).toContainText('הודעה קולית');
  await expect(page.getByTestId('rv-msg-out')).toContainText('תמונה עם סימון');
  await expect(page.getByTestId('rv-voice')).toHaveCount(0);                   // נשלח: ההקלטה והסימון התנקו
  await expect(page.getByTestId('rv-shot-mark')).toHaveCount(0);
  // הודעה בלי תמונה: "בלי תמונה" מוריד אותה, והטקסט נשלח לבדו
  await page.getByTestId('rv-shot-drop').tap();
  await expect(page.getByTestId('rv-shot')).toHaveCount(0);
  await page.getByTestId('rv-chat-input').fill('רק טקסט');
  await send.tap();
  const second = await opOf(page);
  expect(second.text).toBe('רק טקסט');
  expect(second.img).toBeUndefined();
  expect(second.mark).toBeUndefined();
  expect(second.voice).toBeUndefined();
});

test('שאלה פתוחה: נגיעה קצרה במקום המודגש פותחת את החלונית של כל המקום, ולחיצה ארוכה על מילה פותחת את העריכה שלה (10.12.2026, 19:45)', async ({ page }) => {
  // המשתמש: "צריך שאם לוחץ לחיצה ארוכה בפלאפון נפתח האפשרות עריכה, ואם קצרה זה פותח את החלונות של כל מקום"
  const long = { id: 'r:50-55', kind: 'ref', tier: 'b', why: '', old_key: 'x', t0: 50, t1: 55, before: ['לפני'], place: 'ויש מחמירים בכיסוי דאפילו בשביל', after: ['אחרי'],
    readings: two('ויש מחמירים בכיסוי דאפילו בשביל', 'ויש מחמירים בכסוי דאף על פי'), severity: BIG };
  await fakeQueue(page, [long, place('r:60-61', 60, 'אמר', 'אומר', 'הוא', 'כך')]);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(page.getByTestId('rv-lw')).toHaveCount(5);
  await expect(page.getByTestId('rv-pw')).toHaveCount(0);                      // המתג "תיקון מילה במילה" כבוי
  await page.getByTestId('rv-lw').nth(1).tap();                               // קצרה
  await expect(page.getByTestId('rv-wpop')).toBeVisible();
  await expect(page.getByTestId('rv-cpop')).toHaveCount(0);
  await page.getByTestId('rv-wpop').getByRole('button', { name: 'סגור' }).tap();
  await longPress(page, '[data-testid="rv-lw"] >> nth=2');                    // ארוכה על "בכיסוי"
  await expect(page.getByTestId('rv-cpop')).toBeVisible();
  await expect(page.getByTestId('rv-wpop')).toHaveCount(0);
  await page.getByTestId('rv-cinput').fill('בבישול');
  await page.getByTestId('rv-csave').tap();
  await expect(page.getByTestId('rv-pfix')).toContainText('ויש מחמירים בבישול דאפילו בשביל');   // שאלה פתוחה: נקבע, ומחכה לאישור או לבחירת נוסח
  await expect(page.locator('.rv-ans').nth(1)).toContainText('ויש מחמירים בבישול דאף על פי');
  await page.getByTestId('rv-pfix-ok').tap();
  expect(await lastAnswer(page)).toMatchObject({ kind: 'typed', typed: 'ויש מחמירים בבישול דאפילו בשביל' });
});

test('כפתור ההודעות — ביקורת 10.12: נגיעה כפולה במיקרופון, כפתור החזרה, מקלדת המחשב, הודעה ארוכה, וסימון לפי מה שצולם', async ({ page }) => {
  await page.addInitScript(() => {
    const w = window as unknown as { __rvTestCapture: () => Promise<string>; __mics?: number; __live?: number };
    w.__rvTestCapture = async () => {
      const c = document.createElement('canvas'); c.width = 180; c.height = Math.round(180 * innerHeight / innerWidth);
      const g = c.getContext('2d')!; g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
      return c.toDataURL('image/jpeg', 0.8);
    };
    // מיקרופון מלאכותי שנפתח לאט (כמו בטלפון), וסופר כמה מיקרופונים פתוחים עכשיו
    Object.defineProperty(navigator.mediaDevices, 'getUserMedia', { configurable: true, value: async () => {
      w.__mics = (w.__mics || 0) + 1;
      await new Promise(r => setTimeout(r, 600));
      const ac = new AudioContext(), osc = ac.createOscillator(), out = ac.createMediaStreamDestination();
      osc.connect(out); osc.start();
      w.__live = (w.__live || 0) + 1;
      out.stream.getTracks().forEach(t => { const stop = t.stop.bind(t); t.stop = () => { w.__live = (w.__live || 1) - 1; stop(); }; });
      return out.stream;
    } });
  });
  await fakeQueue(page, KEDERA);
  await page.route('**/lab/api/chat', r => r.fulfill({ json: { messages: [] } }));
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  const place = page.getByTestId('rv-place');
  await expect(place).toHaveText('גדרה');
  const live = () => page.evaluate(() => (window as unknown as { __live?: number }).__live || 0);
  const mics = () => page.evaluate(() => (window as unknown as { __mics?: number }).__mics || 0);
  // (1) נגיעה כפולה במיקרופון לפני שהוא נפתח: מיקרופון אחד בלבד, ואחרי "סיים" — אף אחד לא נשאר פתוח
  await page.getByTestId('rv-report').tap();
  const mic = page.getByTestId('rv-chat-mic'), send = page.getByTestId('rv-chat-send');
  await mic.tap();
  await mic.dispatchEvent('click');                                           // נגיעה שנייה בזמן שהמיקרופון נפתח
  await expect(mic).toHaveAttribute('data-rec', '1');
  expect(await mics()).toBe(1);
  await page.waitForTimeout(1200);
  // (2) נגיעה כפולה על "סיים": ההקלטה נשמרת ולא נמחקת, ולא מתחילה הקלטה חדשה
  await mic.tap();
  await mic.dispatchEvent('click');
  await expect(page.getByTestId('rv-voice')).toBeVisible();
  await expect(mic).not.toHaveAttribute('data-rec', '1');
  await expect(mic).toBeDisabled();                                           // יש כבר הקלטה: קודם מוחקים אותה
  expect(await mics()).toBe(1);
  await expect.poll(live).toBe(0);
  await expect(send).toBeEnabled();
  // (3) סגירה באמצע פתיחת המיקרופון: ההקלטה לא מתחילה מאחורי החלונית הסגורה
  await page.getByTestId('rv-voice-drop').tap();
  await mic.tap();
  await page.getByTestId('rv-chat').getByRole('button', { name: 'סגור' }).click();
  await page.waitForTimeout(900);
  await expect.poll(live).toBe(0);
  // (4) מקלדת המחשב: כשהחלונית פתוחה, הקלדה לא מבטלת תשובה ולא בוחרת נוסח מאחוריה; Escape סוגר
  await page.getByTestId('rv-report').tap();
  // במחשב (עכבר) המיקוד עובר לתיבה; במסך מגע לא — כדי שהמקלדת לא תקפוץ מעל הצילום
  const fine = await page.evaluate(() => matchMedia('(pointer: fine)').matches);
  if (fine) await expect(page.getByTestId('rv-chat-input')).toBeFocused(); else await expect(page.getByTestId('rv-chat-input')).not.toBeFocused();
  await page.getByTestId('rv-chat-input').evaluate(el => (el as HTMLElement).blur());
  const before = await page.getByTestId('review-app').getAttribute('data-rv-last');
  await page.keyboard.press('1');
  await page.keyboard.press('u');                                            // "u" / "ו" = ביטול התשובה האחרונה
  await page.keyboard.press('Space');
  expect(await page.getByTestId('review-app').getAttribute('data-rv-last')).toBe(before);
  await expect(place).toHaveText('גדרה');
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('rv-chat')).toHaveCount(0);
  // (5) הודעה ארוכה: התיבה לא מקבלת יותר מ-500 תווים, ויש מונה
  await page.getByTestId('rv-report').tap();
  await page.getByTestId('rv-chat-input').fill('א'.repeat(700));
  await expect(page.getByTestId('rv-chat-input')).toHaveValue('א'.repeat(500));
  await expect(page.getByTestId('rv-chat-count')).toHaveText('500/500');
  await page.getByTestId('rv-chat-input').fill('');
  // (6) הסימון מתאר את מה שהיה על המסך ברגע הצילום, גם כשהדף השתנה אחר כך (המקלדת כיווצה את הדף)
  await page.getByTestId('rv-chat').getByRole('button', { name: 'סגור' }).click();
  const size = page.viewportSize()!;
  const pb = (await place.boundingBox())!;
  const fx = (pb.x + pb.width / 2) / size.width, fy = (pb.y + pb.height / 2) / size.height;
  await page.getByTestId('rv-report').tap();
  await page.setViewportSize({ width: size.width, height: Math.round(size.height / 2) });   // "המקלדת נפתחה"
  const img = page.getByTestId('rv-shot-img');
  const ib = (await img.boundingBox())!;
  await img.tap({ position: { x: ib.width * fx, y: ib.height * fy } });
  await page.getByTestId('rv-chat-input').fill('כאן');
  await send.tap();
  expect((await opOf(page)).mark.el).toEqual({ id: 'rv-lw', text: 'גדרה' });
  await page.setViewportSize(size);
});

// ------------------------------------------------------------------ ביקורת 10.12.2026 (ערב): הקודם, אישור, בטל, ודאי, נגיעה קצרה, עכבר
const LONG = { id: 'r:50-55', kind: 'ref', tier: 'b', why: '', old_key: 'x', t0: 50, t1: 55, before: ['לפני'], place: 'ויש מחמירים בכיסוי דאפילו בשביל', after: ['אחרי'],
  readings: two('ויש מחמירים בכיסוי דאפילו בשביל', 'ויש מחמירים בכסוי דאף על פי'), severity: BIG };

test('"הקודם" פעמיים ואז "הבא": שאלה שכבר נענתה לא חוזרת כשאלה פתוחה, והספירה לא יורדת', async ({ page }) => {
  // המשתמש (18:16): "...או שאני עושה דלג, כל פעם זה חוזר על עצמו"
  await fakeQueue(page, STANDARD);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  const place = page.getByTestId('rv-place'), prog = page.locator('.rv-prog b');
  await page.locator('.rv-ans').nth(1).tap();                                 // שאלה 0 ← "מלה0"
  await expect(place).toHaveText('מילה1');
  await page.locator('.rv-ans').nth(1).tap();                                 // שאלה 1 ← "מלה1"
  await expect(place).toHaveText('מילה2');
  const counted = await prog.innerText();
  await page.getByTestId('rv-prev').tap();
  await expect(place).toHaveText('מלה1');                                     // שאלה 1, עם התשובה
  await page.getByTestId('rv-prev').tap();
  await expect(place).toHaveText('מלה0');                                     // שאלה 0, עם התשובה
  const sent = await page.getByTestId('review-app').getAttribute('data-rv-last');
  await page.getByTestId('rv-bar-next').tap();
  await expect(place).not.toHaveText('מילה1');                                // שאלה 1 לא חוזרת כפתוחה
  await expect(place).toHaveText('מילה2');
  await expect(prog).toHaveText(counted);
  expect(await page.getByTestId('review-app').getAttribute('data-rv-last')).toBe(sent);   // לא נשלחה תשובה נוספת
  // "הקודם" אחרי תשובה שנשמרה ומחכה במקום (המעבר האוטומטי כבוי): אותו דבר
  await toggle(page, 'rv-advance');
  await page.locator('.rv-ans').nth(1).tap();                                 // שאלה 2 ← "מלה2", נשארים בה
  await expect(place).toHaveText('מלה2');
  await page.getByTestId('rv-prev').tap();
  await expect(place).toHaveText('מלה1');
  await page.getByTestId('rv-bar-next').tap();                                // "הבא" — משאיר את "מלה1"
  await expect(place).not.toHaveText('מילה2');                                // שאלה 2 לא חוזרת כפתוחה
});

test('"אישור" על מקום שכבר נענה שומר את מה שמוצג — לא את הטקסט של המנוע; ובלי שינוי רק עובר הלאה', async ({ page }) => {
  await fakeQueue(page, [LONG, ...STANDARD.slice(0, 2)]);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await toggle(page, 'rv-advance');
  const place = page.getByTestId('rv-place');
  await page.locator('.rv-ans').nth(1).locator('.n').tap();                   // הנוסח השני
  expect(await lastAnswer(page)).toMatchObject({ kind: 'pick', chosen: 'ויש מחמירים בכסוי דאף על פי' });
  await longPress(page, '[data-testid="rv-lw"] >> nth=2');                    // "בכסוי" ← "בבישול"
  await page.getByTestId('rv-cinput').fill('בבישול');
  await page.getByTestId('rv-csave').tap();
  expect(await lastAnswer(page)).toMatchObject({ kind: 'typed', typed: 'ויש מחמירים בבישול דאף על פי' });
  const before = await page.getByTestId('review-app').getAttribute('data-rv-last');
  await page.getByTestId('rv-approve').tap();                                 // "מה שמוצג נכון"
  expect(await page.getByTestId('review-app').getAttribute('data-rv-last')).toBe(before);   // לא נשמר נוסח 1 של המנוע
  await expect(place).toHaveText('מילה0');                                    // עבר לשאלה הבאה
});

test('"בטל" אחרי תיקון מילה בתשובה קיימת מחזיר את התשובה שהייתה — לא מוחק את המקום; ו"ודאי" נשאר', async ({ page }) => {
  await fakeQueue(page, [LONG, ...STANDARD.slice(0, 2)]);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await toggle(page, 'rv-advance');
  const place = page.getByTestId('rv-place');
  await page.getByTestId('rv-lw').nth(0).tap();                               // החלונית של כל המקום
  await page.getByTestId('rv-wpop').getByRole('button', { name: 'ודאי' }).tap();
  expect(await lastAnswer(page)).toMatchObject({ kind: 'pick', chosen: 'ויש מחמירים בכיסוי דאפילו בשביל', certain: true });
  await longPress(page, '[data-testid="rv-lw"] >> nth=2');
  await page.getByTestId('rv-cinput').fill('בבישול');
  await page.getByTestId('rv-csave').tap();
  expect(await lastAnswer(page)).toMatchObject({ kind: 'typed', typed: 'ויש מחמירים בבישול דאפילו בשביל', certain: true });   // "ודאי" לא נמחק
  await page.getByRole('button', { name: 'בטל', exact: true }).tap();
  expect(await lastAnswer(page)).toMatchObject({ typed: 'ויש מחמירים בכיסוי דאפילו בשביל', certain: true });   // חזרה התשובה הקודמת
  await expect(place).toHaveText('ויש מחמירים בכיסוי דאפילו בשביל');
  await expect(place).toHaveAttribute('data-answered', '1');                  // המקום עדיין נענה
});

test('נגיעה קצרה פותחת תמיד את החלונית של כל המקום — גם אחרי שנקבעה מילה; בעכבר: לחיצה רגילה = כל המקום, לחיצה ימנית = המילה', async ({ page }) => {
  await fakeQueue(page, [LONG, ...STANDARD.slice(0, 2)]);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await longPress(page, '[data-testid="rv-lw"] >> nth=2');
  await page.getByTestId('rv-cinput').fill('בבישול');
  await page.getByTestId('rv-csave').tap();
  await expect(page.getByTestId('rv-pfix')).toBeVisible();
  await page.getByTestId('rv-lw').nth(1).tap();                               // קצרה — אחרי שנקבעה מילה
  await expect(page.getByTestId('rv-wpop')).toBeVisible();
  await expect(page.getByTestId('rv-cpop')).toHaveCount(0);
  await page.getByTestId('rv-wpop').getByRole('button', { name: 'סגור' }).tap();
  // עכבר (האתר במחשב): לחיצה ארוכה של עכבר לא פותחת עריכת מילה
  const w = (await page.getByTestId('rv-lw').nth(1).boundingBox())!;
  await page.mouse.move(w.x + w.width / 2, w.y + w.height / 2);
  await page.mouse.down();
  await page.waitForTimeout(700);
  await page.mouse.up();
  await expect(page.getByTestId('rv-wpop')).toBeVisible();
  await expect(page.getByTestId('rv-cpop')).toHaveCount(0);
  await page.getByTestId('rv-wpop').getByRole('button', { name: 'סגור' }).tap();
  await page.getByTestId('rv-lw').nth(1).click({ button: 'right' });          // לחיצה ימנית = עריכת המילה
  await expect(page.getByTestId('rv-cpop')).toBeVisible();
  await expect(page.getByTestId('rv-wpop')).toHaveCount(0);
});

test('שאלה פתוחה שתוקנה בה מילה: "הבא" שומר אותה עם המילה שתוקנה ועובר הלאה — גם כשהמעבר האוטומטי כבוי (11.12.2026)', async ({ page }) => {
  // המשתמש: "כן, לשמור עם המילה שתיקנתי"
  await fakeQueue(page, [LONG, ...STANDARD.slice(0, 2)]);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await toggle(page, 'rv-advance');                                           // המעבר האוטומטי כבוי
  const place = page.getByTestId('rv-place');
  await longPress(page, '[data-testid="rv-lw"] >> nth=2');
  await page.getByTestId('rv-cinput').fill('בבישול');
  await page.getByTestId('rv-csave').tap();
  await page.getByTestId('rv-bar-next').tap();
  expect(await lastAnswer(page)).toMatchObject({ kind: 'typed', typed: 'ויש מחמירים בבישול דאפילו בשביל' });
  await expect(place).toHaveText('מילה0');                                    // עבר לשאלה הבאה
  // שאלה בלי תיקון: "הבא" לא שומר כלום — רק עובר
  const before = await page.getByTestId('review-app').getAttribute('data-rv-last');
  await page.getByTestId('rv-bar-next').tap();
  await expect(place).toHaveText('מילה1');
  expect(await page.getByTestId('review-app').getAttribute('data-rv-last')).toBe(before);
});

// ------------------------------------------------------------------ 13.12.2026: חלונית המילה — נוסחי המנועים, סמן, כמה מילים; "הקודם"
test('חלונית המילה: מה המנועים כתבו במקום המילה, נגיעה שומרת מיד; הסמן לא מסמן את כל המילה; "נקה"; אפשר כמה מילים', async ({ page }) => {
  // המשתמש: "שלוחץ יפתח מיד דיאלוג עם מילים שכך תומללו במנועים (רק המילה הזאת)", "שלא יתפוס את כל המילה... יוצג הסמן"
  const withAlts = { ...KEDERA[0], ctx_alts: { b: { '1': [['על', 3], ['אל', 2]] } } };
  await fakeQueue(page, [withAlts, ...KEDERA.slice(1)]);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(page.getByTestId('rv-place')).toHaveText('גדרה');
  // מילת הקשר שהמנועים כתבו אחרת: הנוסחים מוצגים מיד
  await page.locator('[data-testid="rv-ctx"][data-d="1"]').tap();
  const pop = page.getByTestId('rv-cpop');
  await expect(pop).toContainText('אפשר כמה מילים');
  await expect(page.getByTestId('rv-calt')).toHaveText(['על3', 'אל2']);
  // הסמן: נגיעה בשדה לא מסמנת את כל המילה
  const input = page.getByTestId('rv-cinput');
  await input.click();                                                         // באמצע השדה (בצד שמאל יושב "נקה")
  const sel = await input.evaluate((el: HTMLInputElement) => [el.selectionStart, el.selectionEnd]);
  expect(sel[0]).toBe(sel[1]);
  await page.getByTestId('rv-cclear').tap();                                  // "נקה"
  await expect(input).toHaveValue('');
  await page.getByTestId('rv-calt').nth(1).tap();                             // נגיעה בנוסח: נשמר מיד
  expect(await opOf(page)).toMatchObject({ op: 'word', side: 'before', d: 1, old: 'על', new: 'אל' });
  await expect(pop).toHaveCount(0);
  // מילת הקשר שכל המנועים כתבו כמוה: אין שורת נוסחים
  await page.locator('[data-testid="rv-ctx"][data-d="2"]').tap();
  await expect(page.getByTestId('rv-calts')).toHaveCount(0);
  // כמה מילים במקום מילה אחת נשלחות כמו שהן
  await page.getByTestId('rv-cinput').fill('המכסה הגדול');
  await page.getByTestId('rv-csave').tap();
  expect(await opOf(page)).toMatchObject({ op: 'word', d: 2, old: 'המכסה', new: 'המכסה הגדול' });
});

test('חלונית המילה במקום המודגש: מה כל מנוע כתב במקום המילה הזאת בלבד — נגיעה קובעת אותה', async ({ page }) => {
  await fakeQueue(page, [LONG, ...STANDARD.slice(0, 2)]);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  await longPress(page, '[data-testid="rv-lw"] >> nth=2');                    // "בכיסוי"
  await expect(page.getByTestId('rv-calt')).toHaveText(['בכיסוי3', 'בכסוי2']);
  await page.getByTestId('rv-calt').nth(1).tap();
  await expect(page.getByTestId('rv-pfix')).toContainText('ויש מחמירים בכסוי דאפילו בשביל');
  await longPress(page, '[data-testid="rv-lw"] >> nth=3');                    // "דאפילו" מול "דאף על פי" — כמה מילים
  await expect(page.getByTestId('rv-calts')).toBeVisible();
});

test('"הקודם" צמוד ל"הבא", ובשאלה הראשונה של הסבב הוא חוזר לתשובה האחרונה שנתת בהקלטה (13.12.2026)', async ({ page }) => {
  // המשתמש: "למה הקודם לא עובד", "שהקודם יהיה ליד הבא"
  await fakeQueue(page, STANDARD);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  const place = page.getByTestId('rv-place');
  const nextBox = (await page.getByTestId('rv-bar-next').boundingBox())!, prevBox = (await page.getByTestId('rv-prev').boundingBox())!;
  expect(prevBox.x).toBeGreaterThan(nextBox.x);                               // מימין ל"הבא" (בעברית)
  expect(prevBox.x - (nextBox.x + nextBox.width)).toBeLessThan(12);           // צמוד אליו
  await page.locator('.rv-ans').nth(1).tap();                                 // עונים על שאלה 0
  await expect(place).toHaveText('מילה1');
  await page.locator('.rv-ans').nth(1).tap();                                 // ועל שאלה 1
  await expect(place).toHaveText('מילה2');
  await page.getByRole('button', { name: 'לכל ההקלטות' }).click();             // סבב חדש באותה הקלטה
  await page.locator('.rv-rec').first().click();
  await page.getByRole('button', { name: 'התחל' }).click();
  await expect(place).toHaveText('מילה0');                                    // במצב ניסיון התשובות לא נשמרות, והשאלה הראשונה חוזרת
  await expect(page.getByTestId('rv-prev')).toBeEnabled();                    // אין שאלה קודמת בסבב — ובכל זאת "הקודם" פעיל
  await page.getByTestId('rv-prev').tap();
  await expect(page.getByTestId('rv-editbar')).toBeVisible();                 // התשובה האחרונה שנתת בהקלטה, לעריכה
  await expect(place).toHaveText('מלה1');
});

test('הזמן וגודל הטקסט בתוך שורת הסימונים, ולא בשורה משלהם (13.12.2026)', async ({ page }) => {
  // המשתמש: "רוצה שהחלק הזה יעבור לשורה שסימנתי, זה פשוט תופס שורה... אפילו תקטין אותם, העיקר שיכנסו בפנים"
  await fakeQueue(page, [{ ...STANDARD[0], why: 'עוד לא הוכרע בשמיעה · 6 מתוך 7 נוסחים כתבו אחרת' }, ...STANDARD.slice(1, 3)]);
  await openRecording(page);
  await page.getByRole('button', { name: 'התחל' }).click();
  const row = page.locator('.rv-why');
  await expect(row.getByTestId('rv-when')).toBeVisible();
  await expect(row.getByTestId('rv-zoom-in')).toBeVisible();
  await expect(page.locator('.rv-sent .rv-when')).toHaveCount(0);              // כבר לא מתחת למשפט
  const tops = await row.locator(':scope > *').evaluateAll(els => els.map(e => Math.round(e.getBoundingClientRect().top + e.getBoundingClientRect().height / 2)));
  expect(Math.max(...tops) - Math.min(...tops)).toBeLessThan(8);              // הכול בשורה אחת (במסך של 390)
});
