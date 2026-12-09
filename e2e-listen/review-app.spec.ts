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
    HTMLMediaElement.prototype.play = function () { this.muted = true; (window as any).__audio = this; return play.call(this); };
  });
});

async function openRecording(page: Page) {
  await page.goto(SITE + '/review?mock=1');
  await page.locator('.rv-rec').first().click({ timeout: 40_000 });
  await expect(page.getByTestId('rv-count')).toBeVisible();
}
const count = async (page: Page) => Number((await page.getByTestId('rv-count').innerText()).match(/^(\d+)/)?.[1] ?? 0);

test('קטע לפי דקות: נקבע בהקלדה, מצמצם את התור, ונשמר אחרי סגירה ופתיחה', async ({ page }) => {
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
  expect(await page.evaluate('JSON.parse(localStorage.getItem("review-prefs")).ranges')).toEqual({ 'zilberman/lesson': [0, 10] });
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
