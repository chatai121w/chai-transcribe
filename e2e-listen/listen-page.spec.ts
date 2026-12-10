/**
 * דף השמיעה — כל דרישה שהמשתמש ביקש ב-09.12.2026, כבדיקה שרצה בדפדפן אמיתי.
 * הרשימה המלאה, עם המצב של כל דרישה: docs/דרישות-דף-השמיעה.md.
 * כל בדיקה מתחילה מתיקיית בדיקה נקייה (scripts/lab/listen_fixture.py) — 6 מקומות חלוקים, 3 בכל דקה.
 */
import { expect, test, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const ROOT = process.cwd();                       // מריצים מתיקיית הפרויקט
const FOLDER = path.join(ROOT, 'benchmark_private', 'auto-test-listen');
const STATE = path.join(FOLDER, 'החלטות-שמורות.json');
const URL = '/listen/auto-test-listen/';
const PY = path.join(ROOT, '.venv', 'Scripts', 'python.exe');

test.beforeAll(async ({ request }) => {
  execFileSync(PY, [path.join(ROOT, 'scripts', 'lab', 'listen_fixture.py')], { cwd: ROOT, env: { ...process.env, PYTHONIOENCODING: 'utf-8' } });
  const res = await request.get(URL);
  expect(res.ok(), 'שרת התמלול (פתחה 3000) צריך לפעול').toBeTruthy();
});

test.beforeEach(async ({ page }) => {
  fs.rmSync(STATE, { force: true });
  fs.rmSync(path.join(FOLDER, 'גיבויי-החלטות'), { recursive: true, force: true });
  fs.rmSync(path.join(FOLDER, 'כללי-החלפה.json'), { force: true });
  fs.rmSync(path.join(FOLDER, 'כללים-קבועים'), { recursive: true, force: true });
  fs.rmSync(path.join(FOLDER, 'נושאים.json'), { force: true });
  await page.addInitScript(() => {                     // בלי קול בזמן הבדיקות
    const play = HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play = function () { this.muted = true; return play.call(this); };
  });
  await open(page);
});

test.afterEach(async ({ page }) => {
  // סוגרים את הדף ומחכים רגע: בסגירה הוא שולח שמירה אחרונה, ואסור שהיא תגיע אחרי שהבדיקה הבאה ניקתה את התיקייה
  await page.close();
  await new Promise(r => setTimeout(r, 500));
});

async function open(page: Page, view = 'focus') {
  await page.goto(URL);
  await page.waitForFunction(() => !!document.getElementById('savechip')?.textContent?.includes('נשמר') && !!document.querySelector('#list > *'));
  await page.selectOption('#order', 'seq');                 // הדף נפתח בסדר אקראי; הבדיקות עובדות לפי הסדר
  await page.click(`#views [data-v="${view}"]`);
  await page.evaluate('fSpot = null; fHistory = []; draw()');  // מתחילים מהמקום הראשון
}
const ev = <T,>(page: Page, code: string) => page.evaluate(code) as Promise<T>;
/** מקש עם Ctrl כמו שמקלדת עברית שולחת אותו: האות בעברית, והמקש הפיזי של האות הלטינית. */
const hebrewCtrl = (page: Page, key: string, code: string, shift = false) => page.evaluate(([k, c, s]) => {
  (document.activeElement || document.body).dispatchEvent(new KeyboardEvent('keydown', { key: k as string, code: c as string, ctrlKey: true, shiftKey: !!s, bubbles: true, cancelable: true }));
}, [key, code, shift]);
const finalWords = (page: Page) => ev<number>(page, 'buildFinal().text.split(" ").length');

test('תיקון בכתב נשמר ונשארים במקום; הטקסט הסופי לא מאבד מילים', async ({ page }) => {
  expect(await finalWords(page)).toBe(240);
  expect(await ev(page, 'fSpot.id')).toBe(0);
  await page.fill('#fcustom', 'תיקוןשלי');
  await page.press('#fcustom', 'Enter');
  await expect(page.locator('#fskip')).toContainText('למקום הבא');
  await expect(page.locator('#fskip')).toBeFocused();
  expect(await ev(page, 'fSpot.id')).toBe(0);                                  // לא עברנו הלאה
  expect(await ev(page, 'saved[0]')).toBe('תיקוןשלי');
  expect(await finalWords(page)).toBe(240);                                    // קודם: מילות ההקשר נמחקו
  expect(await ev(page, 'buildFinal().text.split(" ")[10]')).toBe('תיקוןשלי');
  await page.keyboard.press('Enter');                                          // אנטר נוסף — למקום הבא
  await expect.poll(() => ev(page, 'fSpot.id')).toBe(1);
});

test('בחירת משפט מעבירה למקום הבא', async ({ page }) => {
  await page.keyboard.press('1');
  await expect.poll(() => ev(page, 'fSpot.id')).toBe(1);
  expect(await ev(page, 'saved[0]')).toBe('שגויא');
});

test('ביטול ובצע שוב: מקלדת אנגלית, מקלדת עברית, וגם כשהסמן בשדה הכתיבה', async ({ page }) => {
  await page.fill('#fcustom', 'אאא');
  await page.press('#fcustom', 'Enter');
  await expect(page.locator('#fskip')).toBeFocused();
  await page.keyboard.press('Control+z');                                      // אנגלית
  expect(await ev(page, 'saved[0] === undefined')).toBe(true);
  await page.keyboard.press('Control+y');
  expect(await ev(page, 'saved[0]')).toBe('אאא');
  await hebrewCtrl(page, 'ז', 'KeyZ');                                         // עברית
  expect(await ev(page, 'saved[0] === undefined')).toBe(true);
  await hebrewCtrl(page, 'ט', 'KeyY');
  expect(await ev(page, 'saved[0]')).toBe('אאא');
  await page.focus('#fcustom');                                                // בתוך השדה, בלי הקלדה חדשה
  await hebrewCtrl(page, 'ז', 'KeyZ');
  expect(await ev(page, 'saved[0] === undefined')).toBe(true);
  await hebrewCtrl(page, 'Z', 'KeyZ', true);                                   // Ctrl+Shift+Z = בצע שוב
  expect(await ev(page, 'saved[0]')).toBe('אאא');
  await expect(page.locator('#undobtn')).toBeEnabled();
  await page.click('#undobtn');
  await expect(page.locator('#redobtn')).toBeEnabled();
  await page.click('#redobtn');
  expect(await ev(page, 'saved[0]')).toBe('אאא');
  // הקלדה שעוד לא נשמרה: Ctrl+Z שייך לדפדפן, ולא מבטל הכרעה
  await page.fill('#fcustom', 'באמצע הקלדה');
  await hebrewCtrl(page, 'ז', 'KeyZ');
  expect(await ev(page, 'saved[0]')).toBe('אאא');
});

test('הביטול נשאר גם אחרי טעינה מחדש של הדף', async ({ page }) => {
  await page.keyboard.press('1');
  await expect.poll(() => ev(page, 'fSpot.id')).toBe(1);
  await page.waitForFunction(() => document.getElementById('savechip')!.textContent!.includes('נשמר'));
  await page.reload();
  await page.waitForFunction(() => !!document.querySelector('#list > *'));
  await expect(page.locator('#undobtn')).toBeEnabled();
  await page.keyboard.press('Control+z');
  expect(await ev(page, 'saved[0] === undefined')).toBe(true);
});

test('קטע לפי דקות: רק המקומות שבקטע, ומעבר לקטע הבא', async ({ page }) => {
  await page.click('#r0');                                   // מקלידים כמו משתמש: התחלה, מעבר לשדה הסוף, סוף
  await page.keyboard.type('1');
  await page.click('#r1');
  await expect(page.locator('#r1')).toHaveValue('');         // קודם התמלא כאן "6" לבד, וההקלדה נהייתה "62"
  expect(await ev(page, 'workRange')).toBeNull();
  await page.keyboard.type('2');
  await page.keyboard.press('Enter');
  expect(await ev(page, 'workRange')).toEqual([1, 2]);
  expect(await ev(page, 'order().map(s => s.id)')).toEqual([3, 4, 5]);
  expect(await ev(page, 'fSpot.id')).toBe(3);
  await expect(page.locator('#rinfo')).toHaveText('0 מתוך 3');
  await expect(page.locator('.fmeta .big')).toContainText('דקות 1–2');
  for (const [v, sel] of [['cards', '.spot'], ['cols', '.spot'], ['table', 'tr[data-id]']]) {   // הקטע חל על כל התצוגות
    await page.click(`#views [data-v="${v}"]`);
    await expect(page.locator(sel)).toHaveCount(3);
  }
  await page.click('#views [data-v="lines"]');
  expect(await ev(page, '[...document.querySelectorAll(".ln .lplay span")].every(s => s.textContent.startsWith("1:"))')).toBe(true);
  await page.click('#views [data-v="focus"]');
  await page.click('#rprev');
  expect(await ev(page, 'order().map(s => s.id)')).toEqual([0, 1, 2]);
  for (const _ of [0, 1, 2]) { const at = await ev<number>(page, 'fSpot.id'); await page.keyboard.press('1'); await expect.poll(() => ev(page, `!fSpot || fSpot.id !== ${at}`)).toBe(true); }
  await expect(page.locator('.donecard')).toContainText('סיימת את הקטע');
  await page.click('#fnextrange');
  expect(await ev(page, 'workRange')).toEqual([1, 2]);
  expect(await ev(page, 'fSpot.id')).toBe(3);
  await page.click('#rall');
  expect(await ev(page, 'workRange')).toBeNull();
  await page.click('#r0');                                   // רק התחלה ואנטר: חמש דקות מההתחלה
  await page.keyboard.type('1');
  await page.keyboard.press('Enter');
  expect(await ev(page, 'workRange')).toEqual([1, 6]);
  await expect(page.locator('#r1')).toHaveValue('6');
  await page.reload();                                       // הקטע נזכר
  await page.waitForFunction(() => !!document.querySelector('#list > *'));
  expect(await ev(page, 'workRange')).toEqual([1, 6]);
  await expect(page.locator('#r0')).toHaveValue('1');
});

test('שורה מול שורה: ודאי בלחיצה אחת, "לא" משאיר את החלונית, אנטר שומר', async ({ page }) => {
  await page.click('#views [data-v="lines"]');
  expect(await ev(page, '[lineA, lineB]')).toEqual(['מתוקן', 'מנוע-א']);
  await expect(page.locator('.lrow.a .ls.diff')).toHaveCount(4);               // המקומות שבהם שני הנוסחים המוצגים חלוקים
  // כל הטקסט מוצג, מילה במילה
  expect(await ev(page, 'LINES.flatMap(L => L.items).length')).toBe(240);
  await page.click('.lrow.a .ls[data-id="0"]');
  const pop = page.locator('#wpop');
  await expect(pop).toBeVisible();
  await expect(pop.locator('.yn button')).toHaveCount(4);                      // כן, ודאי, לא, השמע
  await pop.locator('[data-a="sure"]').click();                                // ודאי = כן + ודאי
  await expect(pop).toBeHidden();
  expect(await ev(page, '[saved[0], meta.sure[0]]')).toEqual(['מעמצ', true]);
  await expect(page.locator('.lrow.a .ls[data-id="0"]')).toHaveClass(/picked/);
  await expect(page.locator('.lrow.a .ls[data-id="0"]')).toHaveClass(/sure/);
  await expect(page.locator('.lrow.b .ls[data-id="0"]')).toHaveClass(/rejected/);
  // "לא" על השורה העליונה: ההכרעה יורדת, החלונית נשארת עם האפשרות האחרת, ואנטר שומר אותה
  await page.click('.lrow.a .ls[data-id="0"]');
  await pop.locator('[data-a="no"]').click();
  await expect(pop).toBeVisible();
  expect(await ev(page, 'saved[0] === undefined && !meta.sure[0]')).toBe(true);
  await expect(pop.locator('input')).toHaveValue('שגויא');
  await pop.locator('input').press('Enter');
  await expect(pop).toBeHidden();
  expect(await ev(page, 'saved[0]')).toBe('שגויא');
  // תיקון בכתב, עם האפשרויות של שאר המנועים
  await page.click('.lrow.b .ls[data-id="2"]');
  await expect(pop.locator('.sugg button')).toHaveCount(3);
  await pop.locator('input').fill('נכוןבאמת');
  await pop.locator('input').press('Enter');
  expect(await ev(page, 'decidedMid(byId[2]).mid')).toBe('נכוןבאמת');
  await expect(page.locator('.lrow.a .ls[data-id="2"] + .lfix')).toHaveText('נכוןבאמת');
  // "להבדל הבא שלא הוכרע": קופץ למקום הפתוח הבא ופותח אותו
  await page.click('#lnext');
  await expect(pop).toBeVisible();
  await expect(pop.locator('.where').first()).toContainText('מקום 4');           // 1 ו-3 הוכרעו, 2 לפני המקום האחרון שנגענו בו
  await page.keyboard.press('Escape');
  await expect(pop).toBeHidden();
  // השמעת שורה: ההשמעה קופצת לתחילת השורה, והמילה שנשמעת מסומנת
  await page.locator('.ln').nth(3).locator('[data-lplay]').click();
  const t0 = await ev<number>(page, 'LINES[3].t0');
  await expect.poll(() => ev<number>(page, 'player.currentTime')).toBeGreaterThan(t0 - 0.5);
  expect(await ev<number>(page, 'player.currentTime')).toBeLessThan(t0 + 8);
  await expect(page.locator('.lrow.a .now')).toHaveCount(1);
  await page.evaluate('player.pause()');
});

test('מילה שכל המנועים כתבו זהה: אישור, תיקון ומחיקה נכנסים לטקסט הסופי', async ({ page }) => {
  await page.click('#views [data-v="lines"]');
  const pop = page.locator('#wpop');
  const word = await ev<string>(page, 'DATA.base_words[3]');
  await page.click('.lrow.a .lw[data-bi="3"]');
  await expect(pop.locator('.wh')).toContainText(word);
  await pop.locator('input').fill('מתוקנת');
  await pop.locator('input').press('Enter');
  await page.click('.lrow.a .lw[data-bi="5"]');
  await pop.locator('[data-a="del"]').click();
  await page.click('.lrow.a .lw[data-bi="7"]');
  await pop.locator('[data-a="yes"]').click();
  await expect(page.locator('.lrow.a .lw[data-bi="7"]')).toHaveClass(/yes/);
  const words = await ev<string[]>(page, 'buildFinal().text.split(" ")');
  expect(words.length).toBe(239);
  expect(words[3]).toBe('מתוקנת');
  expect(await ev(page, 'learningAndGold().corrections.some(c => c.corrected === "מתוקנת")')).toBe(true);
  for (let i = 0; i < 3; i++) await page.keyboard.press('Control+z');           // ביטול של שלוש הפעולות
  expect(await finalWords(page)).toBe(240);
  expect(await ev(page, 'Object.keys(meta.words).length')).toBe(0);
});

test('תיקון מילה בתוך נוסח ואז בחירה בנוסח: נשמר הנוסח המתוקן', async ({ page }) => {
  await page.click('#markbtn');
  await page.click('#fcard .fopt[data-i="0"] b .w');
  const pop = page.locator('#wpop');
  await pop.locator('input').fill('תוקןבפנים');
  await pop.locator('input').press('Enter');
  expect(await ev(page, 'fSpot.id')).toBe(0);                                  // תיקון מילה לא מעביר הלאה
  await page.click('#markbtn');
  await page.click('#fcard .fopt[data-i="0"]');
  await expect.poll(() => ev(page, 'saved[0]')).toBe('תוקןבפנים');
  expect(await ev(page, 'buildFinal().text.split(" ")[10]')).toBe('תוקןבפנים');
});

test('נגן ליד השאלה: זמן, קפיצה בלחיצה על הפס, מהירות ועוצמה בחלונית', async ({ page }) => {
  await expect(page.locator('#ftime')).toContainText('/');
  const box = (await page.locator('[data-fseek]').boundingBox())!;
  await page.mouse.click(box.x + box.width * 0.5, box.y + box.height / 2);
  const [w0, w1, t] = await ev<number[]>(page, '[...windowOf(fSpot), player.currentTime]');
  expect(Math.abs(t - (w0 + w1) / 2)).toBeLessThan(1.2);                       // קפצנו לאמצע הקטע
  await page.evaluate('player.pause()');
  await page.click('#fcard [data-popbtn="spdpop"]');
  await expect(page.locator('#spdpop')).toBeVisible();
  await page.locator('#sprange').fill('0.65');
  expect(await ev(page, '[rate, player.playbackRate]')).toEqual([0.65, 0.65]);
  await expect(page.locator('#fcard [data-ratelabel]')).toHaveText('×0.65');
  await page.click('#fcard [data-popbtn="volpop"]');
  await expect(page.locator('#volpop')).toBeVisible();
  await expect(page.locator('#spdpop')).toBeHidden();
  await page.locator('#borange').fill('0.5');                                  // הנמכה
  expect(await ev(page, 'boost')).toBe(0.5);
  await expect(page.locator('#fcard [data-vollabel]')).toContainText('×0.5');
  await page.click('#volpop [data-bo="+"]'); await page.click('#volpop [data-bo="+"]'); await page.click('#volpop [data-bo="+"]');
  expect(await ev(page, 'boost')).toBe(1.5);                                   // הגברה
  await page.keyboard.press('Escape');
  await expect(page.locator('#volpop')).toBeHidden();
  await page.click('#views [data-v="cards"]');                                 // גם בנגן הקטן שבכרטיסים
  await page.locator('.mini .mvol').first().click();
  await expect(page.locator('#volpop')).toBeVisible();
  await page.keyboard.press('Escape');
  // גרירה על הפס שליד השאלה (מימין לשמאל: 70% מהשמאל = 30% מתחילת הקטע)
  await page.click('#views [data-v="focus"]');
  const bar = (await page.locator('[data-fseek]').boundingBox())!;
  await page.mouse.move(bar.x + bar.width * 0.2, bar.y + bar.height / 2);
  await page.mouse.down();
  await page.mouse.move(bar.x + bar.width * 0.5, bar.y + bar.height / 2, { steps: 4 });
  await page.mouse.move(bar.x + bar.width * 0.7, bar.y + bar.height / 2, { steps: 4 });
  await page.mouse.up();
  const [a0, a1, at] = await ev<number[]>(page, '[...windowOf(fSpot), player.currentTime]');
  expect(Math.abs(at - (a0 + 0.3 * (a1 - a0)))).toBeLessThan(1.2);
  await page.evaluate('player.pause()');
  // המהירות והעוצמה נשמרות אחרי טעינה מחדש
  await page.reload();
  await page.waitForFunction(() => !!document.querySelector('#list > *'));
  expect(await ev(page, '[rate, boost]')).toEqual([0.65, 1.5]);
});

test('מתג "מעבר אוטומטי והשמעה": פועל — עוברים ומשמיעים; כבוי — נשארים עד "למקום הבא"; הבחירה במתג נשמרת', async ({ page }) => {
  await expect(page.locator('#fauto')).toContainText('פועל');                  // ברירת המחדל
  await page.keyboard.press('1');
  await expect.poll(() => ev(page, 'fSpot.id')).toBe(1);                       // עברנו לבד
  await expect.poll(() => ev(page, 'lastPlayed && lastPlayed.id')).toBe(1);    // והמקום החדש מושמע
  await expect.poll(() => ev(page, 'player.paused')).toBe(false);
  await page.click('#fauto');
  await expect(page.locator('#fauto')).toContainText('כבוי');
  await page.keyboard.press('1');
  await page.waitForTimeout(900);
  expect(await ev(page, 'fSpot.id')).toBe(1);                                  // נשארנו במקום
  const first = await ev<string>(page, 'saved[1]');
  expect(first).toBeTruthy();                                                  // והבחירה נשמרה
  await expect(page.locator('#fskip')).toBeFocused();
  await expect(page.locator('#fskip')).toContainText('למקום הבא');
  await page.keyboard.press('2');                                              // אפשר לשנות את הבחירה
  await page.waitForTimeout(300);
  expect(await ev(page, 'fSpot.id')).toBe(1);
  expect(await ev(page, 'saved[1]')).not.toBe(first);
  await page.keyboard.press('Control+z');                                      // או לבטל אותה
  expect(await ev(page, 'saved[1]')).toBe(first);
  await page.click('#fskip');                                                  // "למקום הבא" מעביר
  await expect.poll(() => ev(page, 'fSpot.id')).toBe(2);
  await page.reload();
  await page.waitForFunction(() => !!document.querySelector('#fauto'));
  await expect(page.locator('#fauto')).toContainText('כבוי');                  // המתג נשמר
});

test('דרגת המשמעות מוצגת ליד השאלה, ו"רק משמעותיים" מסתיר את הקלים', async ({ page }) => {
  // הדרגה חושבה במחשב (scripts/lab/severity.py) ונמצאת בנתוני הדף
  expect(await ev(page, 'DATA.spots.map(s => s.severity && s.severity.label)')).toEqual(Array(6).fill('מהותי'));
  await expect(page.locator('#fcard .sevb')).toHaveText('מהותי');
  await expect(page.locator('#fcard .sevb')).toHaveAttribute('title', /אותיות שונות|רק בחלק/);
  // מקום אחד נהיה "קל" (לצורך הבדיקה), ואז הסינון מסתיר רק אותו
  await page.evaluate('byId[1].severity = { level: 4, label: "קל", why: "אות אחת שונה", rank: 1 }');
  expect(await ev(page, 'order().map(s => s.id)')).toEqual([0, 1, 2, 3, 4, 5]);
  await page.click('#sigbtn');
  await expect(page.locator('#sigbtn')).toHaveAttribute('aria-pressed', 'true');
  expect(await ev(page, 'order().map(s => s.id)')).toEqual([0, 2, 3, 4, 5]);
  await page.click('#views [data-v="cards"]');
  await expect(page.locator('.spot')).toHaveCount(5);
  await expect(page.locator('.spot .sevb').first()).toHaveText('מהותי');
  await page.click('#sigbtn');
  await expect(page.locator('.spot')).toHaveCount(6);
});

test('סגירת קטע כבדוק: רק כשהכול הוכרע, נשמר במחשב, ונפתח מחדש כשהכרעה מתבטלת', async ({ page }) => {
  await page.click('#r0'); await page.keyboard.type('0');
  await page.click('#r1'); await page.keyboard.type('1'); await page.keyboard.press('Enter');
  const close = page.locator('#rclose'), cov = page.locator('#rcov');
  await expect(close).toContainText('סגור קטע כבדוק');
  await close.click();                                                         // עוד לא הוכרע כלום — אי אפשר לסגור
  await expect(page.locator('.toast')).toContainText('3 מקומות בקטע עוד לא הוכרעו');
  expect(await ev(page, 'Object.keys(meta.closed).length')).toBe(0);
  await expect(cov).toBeHidden();
  for (const _ of [0, 1, 2]) { const at = await ev<number>(page, 'fSpot.id'); await page.keyboard.press('1'); await expect.poll(() => ev(page, `!fSpot || fSpot.id !== ${at}`)).toBe(true); }
  await close.click();                                                         // עכשיו אפשר
  await expect(close).toContainText('נסגר');
  await expect(cov).toContainText('נסגרו 1 מתוך 2 דקות');
  await expect.poll(() => {                                                    // נשמר בקובץ שבמחשב
    if (!fs.existsSync(STATE)) return null;
    const c = JSON.parse(fs.readFileSync(STATE, 'utf-8')).meta?.closed?.['0-1'];
    return c ? [c.from, c.to, c.spots] : null;
  }, { timeout: 40_000 }).toEqual([0, 1, 3]);
  const tool = execFileSync(PY, [path.join(ROOT, 'scripts', 'listen_compare.py'), '--closed', '--dir', FOLDER], { cwd: ROOT, env: { ...process.env, PYTHONIOENCODING: 'utf-8' } }).toString('utf-8');
  expect(tool).toContain('דקות 0–1: סגור');                                    // הכלי במחשב יודע
  await page.click('#views [data-v="lines"]');                                 // בשורה מול שורה הדקה הסגורה מסומנת
  await expect(page.locator('.ln.closedln').first()).toBeVisible();
  await page.click('#views [data-v="focus"]');
  await page.keyboard.press('Control+z');                                      // הכרעה בוטלה → הקטע "נפתח מחדש"
  await expect(cov).toContainText('נפתחו מחדש');
  await expect(cov).toContainText('נסגרו 0 מתוך 2 דקות');
  await expect(close).toContainText('נפתח מחדש');
  await page.keyboard.press('Control+y');
  await expect(cov).toContainText('נסגרו 1 מתוך 2 דקות');
  await page.reload();                                                         // נשאר אחרי טעינה מחדש
  await page.waitForFunction(() => !!document.querySelector('#list > *'));
  await expect(page.locator('#rcov')).toContainText('נסגרו 1 מתוך 2 דקות');
  await page.locator('#rclose').click();                                       // ביטול הסגירה
  await expect(page.locator('#rcov')).toBeHidden();
});

test('הכול נשמר בקובץ שבמחשב: הכרעה, ודאי ותיקון מילה', async ({ page }) => {
  await page.click('#views [data-v="lines"]');
  await page.click('.lrow.a .ls[data-id="1"]');
  await page.locator('#wpop [data-a="sure"]').click();
  await page.click('.lrow.a .lw[data-bi="3"]');
  await page.locator('#wpop input').fill('מתוקנת');
  await page.locator('#wpop input').press('Enter');
  await expect.poll(() => {
    if (!fs.existsSync(STATE)) return null;
    const st = JSON.parse(fs.readFileSync(STATE, 'utf-8'));
    return [st.decisions?.['1'], st.meta?.sure?.['1'], st.meta?.words?.['3']?.fix];
  }, { timeout: 40_000 }).toEqual(['מענצ', true, 'מתוקנת']);
  // דפדפן חדש (בלי זיכרון מקומי) מקבל הכול מהקובץ
  const other = await page.context().browser()!.newContext();
  const p2 = await other.newPage();
  await p2.goto(URL);
  await p2.waitForFunction(() => document.getElementById('savechip')!.textContent!.includes('נשמר'));
  await expect.poll(() => p2.evaluate('[saved[1], meta.sure[1], meta.words[3] && meta.words[3].fix]')).toEqual(['מענצ', true, 'מתוקנת']);
  await other.close();
});

test('כללי החלפה לכל השיעור: נוצרים בדף, מחליפים בטקסט הסופי, פותרים מקום, ומבוטלים', async ({ page }) => {
  const first = await ev<string>(page, 'DATA.base_words[0]');
  const spot0 = await ev<string[]>(page, 'DATA.spots[0].variants.map(v => v.text)');      // "שגויא" מול המילה המקורית
  const right = spot0.find(t => t !== 'שגויא')!;
  expect(await ev(page, 'buildFinal().text.split(" ")[0]')).toBe(first);
  await expect(page.locator('#rulesbtn')).toBeVisible();
  await page.click('#rulesbtn');
  await expect(page.locator('#norules')).toBeVisible();
  // כלל ראשון: מילה שכל המנועים כתבו — מוחלפת בטקסט הסופי
  await page.fill('#rulefrom', first);
  await page.fill('#ruleto', 'מוחלפת');
  await expect(page.locator('#rulehint')).toContainText('1 מילים בטקסט יוחלפו');
  await page.click('#ruleadd');
  await expect(page.locator('.rulerow')).toHaveCount(1, { timeout: 60_000 });   // הכלל הראשון אחרי הפעלת השרת טוען את מרכז הבדיקות
  await expect(page.locator('#rulesn')).toContainText('(1)');
  expect(await ev(page, 'buildFinal().text.split(" ")[0]')).toBe('מוחלפת');
  expect(await ev(page, 'buildFinal().ruled')).toBe(1);
  expect(await finalWords(page)).toBe(240);                                  // מילה במילה: שום מילה לא אבדה
  // כלל שני: הצורה השגויה של מקום חלוק — המקום נפתר ולא נשאל
  await page.fill('#rulefrom', 'שגויא');
  await page.fill('#ruleto', right);
  await expect(page.locator('#rulehint')).toContainText('1 מקומות ירדו מהרשימה');
  await page.click('#ruleadd');
  await expect(page.locator('.rulerow')).toHaveCount(2);
  expect(await ev(page, 'ruleSolved(DATA.spots[0])')).toBe(true);
  await page.click('#sheetBody [data-close]');
  await expect(page.locator('#rulesolved')).toContainText('1 נפתרו בכלל החלפה');
  expect(await ev(page, 'nextFocus() && nextFocus().id')).not.toBe(0);       // המקום שנפתר לא מוצע כמקום הבא
  expect(JSON.parse(fs.readFileSync(path.join(FOLDER, 'כללי-החלפה.json'), 'utf-8')).rules.length).toBe(2);   // נשמר בתיקיית השיעור
  // מה שהמשתמש הכריע ביד גובר על הכלל
  await page.reload();
  await page.waitForFunction('typeof RULES !== "undefined" && RULES.length === 2');
  await expect(page.locator('#rulesn')).toContainText('(2)');                // הכללים חוזרים אחרי טעינה מחדש
  // ביטול הכלל הראשון מחזיר את המילה לטקסט הסופי
  await page.click('#rulesbtn');
  await page.locator('.rulerow [data-del]').first().click();
  await expect(page.locator('.rulerow')).toHaveCount(1);
  expect(await ev(page, 'buildFinal().text.split(" ")[0]')).toBe(first);
  // כלל שגוי נדחה עם הודעה
  await page.fill('#rulefrom', 'שתי מילים');
  await page.fill('#ruleto', 'אחת');
  await page.click('#ruleadd');
  await expect(page.locator('.rulerow')).toHaveCount(1);
});

test('שמיעה קובעת: מילה שכתבת או סימנת ודאי — הכלל לא נוגע בה; נוסח של מנוע שבחרת — הכלל מתקן כתיב (10.12.2026)', async ({ page }) => {
  const sp = await ev<{ id: number; at: number }>(page, '({ id: DATA.spots[0].id, at: DATA.spots[0].base[0] })');
  const wordAt = (i = sp.at) => ev<string>(page, `buildFinal().text.split(" ")[${i}]`);
  // מילה שמנוע כתב במקום אחר בשיעור (לא במקום הזה) — הביקורת מצאה שהגדרה לפי מילון השיעור לא הגנה עליה
  const other = await ev<string>(page, 'DATA.spots.slice(1).flatMap(s => s.variants.map(v => v.text)).find(t => !DATA.spots[0].variants.some(v => normW(v.text) === normW(t)) && !/\s/.test(t))');
  await ev(page, `RULES = [{ id: "t1", from: ["שגויא", "מילהשכתבתי", ${JSON.stringify(other)}], to: "מתוקנת", prefixes: true }]`);
  await ev(page, `saved[${sp.id}] = "שגויא"`);                                  // בחרת נוסח של מנוע: הכלל מתקן
  expect(await wordAt()).toBe('מתוקנת');
  await ev(page, `meta.sure[${sp.id}] = true`);                                 // אותו נוסח, וסימנת "ודאי": נשאר
  expect(await wordAt()).toBe('שגויא');
  await ev(page, `delete meta.sure[${sp.id}]; setDecision(DATA.spots[0], "מילהשכתבתי")`);   // כתבת מילה חדשה: נשארת
  expect(await wordAt()).toBe('מילהשכתבתי');
  await ev(page, `setDecision(DATA.spots[0], ${JSON.stringify(other)})`);       // כתבת מילה שמנוע כתב במקום אחר: נשארת
  expect(await ev(page, `meta.typed[${sp.id}]`)).toEqual([other]);
  expect(await wordAt()).toBe(other);
  await ev(page, `delete meta.typed[${sp.id}]`);                                // הכרעה ישנה בלי רישום: לפי מילון השיעור
  expect(await wordAt()).toBe('מתוקנת');
  await ev(page, `setDecision(DATA.spots[0], "שגויא")`);                        // חזרה לנוסח של מנוע: הרישום יורד
  expect(await ev(page, `meta.typed[${sp.id}] === undefined`)).toBe(true);
  // "ודאי" מתור הבדיקה בטלפון: חל רק כל עוד ההכרעה כאן היא התשובה שניתנה שם
  await ev(page, `quizMarks = { [${sp.id}]: { value: "שגויא", certain: true, typed: null } }`);
  expect(await wordAt()).toBe('שגויא');
  await ev(page, `saved[${sp.id}] = DATA.spots[0].variants.find(v => v.text !== "שגויא").text`);
  expect(await wordAt()).not.toBe('שגויא');
  await ev(page, `saved[${sp.id}] = "שגויא"; quizMarks = {}`);
  expect(await wordAt()).toBe('מתוקנת');
  // "ודאי" על מילה בודדת בתצוגת שורה מול שורה (מילה שכל המנועים כתבו זהה): נשארת גם מול כלל
  const free = await ev<number>(page, 'DATA.base_words.findIndex((w, i) => i > 0 && !DATA.spots.some(s => i >= s.base[0] && i < s.base[1]))');
  const fw = await ev<string>(page, `DATA.base_words[${free}]`);
  await ev(page, `RULES = [{ id: "t2", from: [${JSON.stringify(fw)}], to: "מוחלפת", prefixes: true }]`);
  expect(await wordAt(free)).toBe('מוחלפת');
  await ev(page, `meta.words[${free}] = { v: "sure", word: ${JSON.stringify(fw)} }`);
  expect(await wordAt(free)).toBe(fw);
});

test('כלל החלפה עם תנאי "רק אחרי המילה": מחליף רק את המילה שבאה אחריה', async ({ page }) => {
  const w = await ev<string[]>(page, 'DATA.base_words.slice(0, 6)');
  await page.click('#rulesbtn');
  await page.fill('#rulefrom', w[3]);
  await page.fill('#ruleto', 'מוחלפת');
  await page.fill('#ruleafter', 'מילהאחרת');                                  // המילה שלפני אינה זו: הכלל לא יחול
  await expect(page.locator('#rulehint')).toContainText('0 מילים בטקסט יוחלפו');
  await page.fill('#ruleafter', w[2]);                                         // המילה שבאמת באה לפניה
  await expect(page.locator('#rulehint')).toContainText('1 מילים בטקסט יוחלפו');
  await page.click('#ruleadd');
  await expect(page.locator('.rulerow')).toContainText(`אחרי ${w[2]}:`);
  expect(await ev(page, 'buildFinal().text.split(" ").slice(2, 4).join(" ")')).toBe(`${w[2]} מוחלפת`);
  expect(await ev(page, `ruleWord(${JSON.stringify(w[3])})`)).toBe(w[3]);       // בלי המילה שלפני: לא נוגעים
  expect(JSON.parse(fs.readFileSync(path.join(FOLDER, 'כללי-החלפה.json'), 'utf-8')).rules[0].after).toEqual([w[2]]);
});

test('כלל קבוע (לכל השיעורים): נשמר בנפרד מהכללים של השיעור, מסומן "קבוע", ואפשר לבטל אותו', async ({ page }) => {
  const w = await ev<string[]>(page, 'DATA.base_words.slice(0, 6)');
  await page.click('#rulesbtn');
  await page.fill('#rulefrom', w[3]);
  await page.fill('#ruleto', 'קבועה');
  await page.check('#ruleperm');
  await page.click('#ruleadd');
  await expect(page.locator('.rulerow')).toContainText('קבוע');
  const store = path.join(FOLDER, 'כללים-קבועים', 'כללי-החלפה.json');
  expect(JSON.parse(fs.readFileSync(store, 'utf-8')).rules.map((r: { to: string }) => r.to)).toEqual(['קבועה']);
  expect(fs.existsSync(path.join(FOLDER, 'כללי-החלפה.json'))).toBe(false);            // לא נכנס לכללים של השיעור
  expect(await ev(page, 'buildFinal().text.split(" ")[3]')).toBe('קבועה');
  await page.locator('.rulerow [data-del]').click();                                       // ביטול
  await expect(page.locator('.rulerow')).toHaveCount(0);
  expect(JSON.parse(fs.readFileSync(store, 'utf-8')).rules[0].removed).toBeTruthy();
});

test('מנוע הכללים של הדף נותן בדיוק את אותן תוצאות כמו המחשב והטלפון (קובץ הדוגמאות המשותף)', async ({ page }) => {
  const cases = JSON.parse(fs.readFileSync(path.join(process.cwd(), 'scripts', 'lab', 'rule_cases.json'), 'utf-8')).cases;
  expect(cases.length).toBeGreaterThan(10);
  for (const c of cases) {
    const got = await page.evaluate(([c]) => (window as any).eval('ruleWords')(c.words.split(/\s+/), c.rules, c.prev ?? null, c.next ?? null, c.level ?? 'sure').join(' '), [c]);
    expect(got, c.name).toBe(c.expect);
  }
});

test('עריכת כלל, תנאי "רק לפני", ורמת "אחוזים גבוהים" שלא מחליפה לבד', async ({ page }) => {
  const w = await ev<string[]>(page, 'DATA.base_words.slice(0, 8)');
  const file = () => JSON.parse(fs.readFileSync(path.join(FOLDER, 'כללי-החלפה.json'), 'utf-8')).rules.filter((r: { removed?: string }) => !r.removed);
  await page.click('#rulesbtn');
  // כלל עם תנאי "רק לפני": מחליף רק את המילה שבאה לפני המילה הזאת
  await page.fill('#rulefrom', w[3]);
  await page.fill('#ruleto', 'ראשונה');
  await page.fill('#rulenext', 'מילהאחרת');
  await expect(page.locator('#rulehint')).toContainText('0 מילים בטקסט יוחלפו');
  await page.fill('#rulenext', w[4]);
  await expect(page.locator('#rulehint')).toContainText(`לפני ${w[4]}:`);
  await expect(page.locator('#rulehint')).toContainText('1 מילים בטקסט יוחלפו');
  await page.click('#ruleadd');
  await expect(page.locator('.rulerow')).toContainText(`לפני ${w[4]}:`);
  expect(await ev(page, 'buildFinal().text.split(" ")[3]')).toBe('ראשונה');
  const id = file()[0].id;
  // עריכה: הטופס מתמלא בכלל, משנים את המילה הנכונה, והמזהה נשאר
  await page.click('.rulerow [data-edit]');
  await expect(page.locator('#rulefrom')).toHaveValue(w[3]);
  await expect(page.locator('#rulenext')).toHaveValue(w[4]);
  await expect(page.locator('#ruleadd')).toContainText('שמור שינויים');
  await page.fill('#ruleto', 'שנייה');
  await page.click('#ruleadd');
  await expect(page.locator('.rulerow')).toHaveCount(1);
  await expect(page.locator('.rulerow')).toContainText('שנייה');
  expect(file().map((r: { id: string; to: string; edits: number }) => [r.id, r.to, r.edits])).toEqual([[id, 'שנייה', 1]]);
  expect(await ev(page, 'buildFinal().text.split(" ")[3]')).toBe('שנייה');
  // "אחוזים גבוהים": הכלל נשאר, אבל לא מחליף לבד
  await page.click('.rulerow [data-edit]');
  await page.check('#ruleask');
  await expect(page.locator('#rulehint')).toContainText('אחוזים גבוהים: יוצע ב-1 מילים');
  await page.click('#ruleadd');
  await expect(page.locator('.rulerow')).toContainText('אחוזים גבוהים');
  expect(file()[0].sure).toBe(false);
  expect(await ev(page, 'buildFinal().text.split(" ")[3]')).toBe(w[3]);
  // "בטל עריכה" מחזיר לטופס ריק
  await page.click('.rulerow [data-edit]');
  await page.click('#ruleeditoff');
  await expect(page.locator('#rulefrom')).toHaveValue('');
  await expect(page.locator('#ruleadd')).toContainText('הוסף כלל');
});

test('דף השמיעה: נושאי השיעור, וכלל קבוע "רק בשיעורי..."', async ({ page }) => {
  const w = await ev<string[]>(page, 'DATA.base_words.slice(0, 6)');
  await page.click('#rulesbtn');
  await expect(page.locator('#ruletopicbox')).toBeHidden();
  await page.fill('#lessontopics', 'גמרא, הלכה');
  await page.click('#topicssave');
  const topicsFile = path.join(FOLDER, 'נושאים.json');
  await expect.poll(() => (fs.existsSync(topicsFile) ? JSON.parse(fs.readFileSync(topicsFile, 'utf-8')).topics : null)).toEqual(['גמרא', 'הלכה']);
  await expect(page.locator('#lessontopics')).toHaveValue('גמרא, הלכה');
  await page.fill('#rulefrom', w[3]);
  await page.fill('#ruleto', 'לפינושא');
  await page.check('#ruleperm');
  await expect(page.locator('#ruletopicbox')).toBeVisible();
  await expect(page.locator('#ruletopicnames')).toHaveText('גמרא, הלכה');
  await page.check('#ruletopic');
  await page.click('#ruleadd');
  await expect(page.locator('.rulerow')).toContainText('שיעורי גמרא, הלכה');
  const rules = JSON.parse(fs.readFileSync(path.join(FOLDER, 'כללים-קבועים', 'כללי-החלפה.json'), 'utf-8')).rules;
  expect(rules[0].topics).toEqual(['גמרא', 'הלכה']);
  expect(await ev(page, 'buildFinal().text.split(" ")[3]')).toBe('לפינושא');
  // נושאי השיעור משתנים כך שאין נושא משותף: הכלל כבר לא חל על השיעור
  await page.fill('#lessontopics', 'אגדה');
  await page.click('#topicssave');
  await expect(page.locator('.rulerow')).toHaveCount(0);
  expect(await ev(page, 'buildFinal().text.split(" ")[3]')).toBe(w[3]);
});
