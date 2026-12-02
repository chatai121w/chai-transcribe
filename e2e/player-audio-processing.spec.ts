import { test, expect, injectAuthSession, mockLocalServer, mockSupabase, MOCK_TRANSCRIPTS } from './helpers';
import type { Page } from '@playwright/test';

/*
  עיבוד הצליל בנגן, בניגון אמיתי: הערכים השמורים מופעלים, והזיהוי האוטומטי של הזמזום רץ.
  עד 02.12.2026 המתגים נראו דלוקים אחרי ריענון אבל הרכיבים עבדו עם ברירת המחדל שלהם.
*/

/** הקלטה של 20 שניות: זמזום חשמל של 50 מחזורים עם הצלילים העיליים שלו, וצליל חזק ברמת דיבור. */
function humWav(): Buffer {
  const rate = 44100;
  const samples = rate * 20;
  const buf = Buffer.alloc(44 + samples * 2);
  buf.write('RIFF', 0); buf.writeUInt32LE(36 + samples * 2, 4); buf.write('WAVEfmt ', 8);
  buf.writeUInt32LE(16, 16); buf.writeUInt16LE(1, 20); buf.writeUInt16LE(1, 22);
  buf.writeUInt32LE(rate, 24); buf.writeUInt32LE(rate * 2, 28); buf.writeUInt16LE(2, 32); buf.writeUInt16LE(16, 34);
  buf.write('data', 36); buf.writeUInt32LE(samples * 2, 40);
  for (let i = 0; i < samples; i += 1) {
    const tone = (freq: number, level: number) => Math.sin((2 * Math.PI * freq * i) / rate) * level;
    buf.writeInt16LE(Math.round(tone(50, 5000) + tone(100, 5000) + tone(150, 5000) + tone(440, 14000)), 44 + i * 2);
  }
  return buf;
}

async function openPlayer(page: Page, prefs: Record<string, unknown>) {
  const transcript = {
    ...MOCK_TRANSCRIPTS[1],
    audio_file_path: 'hum.wav',
    word_timings: [{ word: 'בדיקה', start: 0, end: 1 }],
  };
  await mockSupabase(page, { transcripts: [transcript] as typeof MOCK_TRANSCRIPTS });
  await injectAuthSession(page);
  await mockLocalServer(page);
  const wav = humWav();
  await page.route('**/storage/v1/object/public/permanent-audio/**', (route) => route.fulfill({
    status: 200, contentType: 'audio/wav', headers: { 'Access-Control-Allow-Origin': '*' }, body: wav,
  }));
  await page.addInitScript((saved) => {
    localStorage.setItem('sap_audio_prefs_v1', JSON.stringify(saved));
    // רושם את כל שינויי העוצמה ההדרגתיים, כדי לראות שיישור העוצמה באמת פועל
    const ramps: number[] = [];
    (window as unknown as { __ramps: number[] }).__ramps = ramps;
    const filters: BiquadFilterNode[] = [];
    (window as unknown as { __filters: BiquadFilterNode[] }).__filters = filters;
    const createFilter = BaseAudioContext.prototype.createBiquadFilter;
    BaseAudioContext.prototype.createBiquadFilter = function () { const node = createFilter.call(this); filters.push(node); return node; };
    const original = AudioParam.prototype.linearRampToValueAtTime;
    AudioParam.prototype.linearRampToValueAtTime = function (value, time) { ramps.push(value); return original.call(this, value, time); };
  }, prefs);
  await page.goto('/text-editor');
  const play = page.getByRole('button', { name: 'הפעל אודיו' }).first();
  await expect(play).toBeVisible({ timeout: 120_000 });
  return play;
}

test.describe('נגן — עיבוד צליל', () => {
  test('יישור העוצמה השמור פועל מיד בניגון, לפי היעד השמור', async ({ page }) => {
    const play = await openPlayer(page, { lufsEnabled: true, lufsNormalize: true, lufsTarget: -18 });
    await play.click();
    // הצליל חזק מהיעד, ולכן העוצמה חייבת לרדת מתחת ל-1
    await expect.poll(() => page.evaluate(() => {
      const ramps = (window as unknown as { __ramps: number[] }).__ramps;
      return ramps.some((value) => value > 0.2 && value < 0.95);
    })).toBe(true);
  });

  test('זיהוי הזמזום רץ לבד בהפעלה הראשונה', async ({ page }) => {
    const play = await openPlayer(page, { deHumEnabled: true });
    await play.click();
    await page.getByRole('button', { name: /מתקדם/ }).first().click();
    await expect(page.getByText('זוהה: 50 הרץ')).toBeVisible();
  });

  test('הפחתת הרעש השמורה פועלת כבר בניגון הראשון', async ({ page }) => {
    const highpass = () => page.evaluate(() => (window as unknown as { __filters: BiquadFilterNode[] }).__filters
      .filter((node) => node.type === 'highpass').map((node) => Math.round(node.frequency.value)));
    const play = await openPlayer(page, { presetId: 'medium', enhancementStrength: 100 });
    await play.click();
    // בינונית במלוא העוצמה: חיתוך נמוכים ב-150
    await expect.poll(highpass).toContain(150);
  });

  test('מצב הפחתת רעש שמור שאינו קיים מוחלף בבינונית', async ({ page }) => {
    await openPlayer(page, { presetId: 'balanced' });
    await expect.poll(() => page.evaluate(() => JSON.parse(localStorage.getItem('sap_audio_prefs_v1') || '{}').presetId)).toBe('medium');
  });

  test('ציור הצלילים החי: כל שמונה הסגנונות מציירים', async ({ page }) => {
    const play = await openPlayer(page, { showEqualizer: true });
    await play.click();
    const box = page.getByTestId('live-spectrum');
    await expect(box).toBeVisible();
    const colors = () => box.locator('canvas').evaluate((canvas: HTMLCanvasElement) => {
      const data = canvas.getContext('2d')!.getImageData(0, 0, canvas.width, canvas.height).data;
      const seen = new Set<string>();
      for (let i = 0; i < data.length; i += 4 * 37) seen.add(`${data[i] >> 4},${data[i + 1] >> 4},${data[i + 2] >> 4}`);
      return seen.size;
    });
    for (const style of ['bars', 'mirror', 'wave', 'circle', 'spectrum', 'flame', 'radar', 'dots']) {
      await box.getByLabel('סגנון ציור הצלילים').selectOption(style);
      await expect.poll(colors, { message: style }).toBeGreaterThan(2);
    }
  });

  test('ציור הצלילים אינו מוצג למי שלא הדליק אותו', async ({ page }) => {
    await openPlayer(page, {});
    await expect(page.getByTestId('live-spectrum')).toHaveCount(0);
  });
});

/*
  עד 02.12.2026 כל מודולי הניקוי התחברו ישר לרמקול, לצד הצליל המקורי: הרעש לא הוסר והעוצמה עלתה.
  כאן נמדד הצליל שיוצא, בעיבוד אמיתי של הדפדפן.
*/
test.describe('נגן — הצליל שנשמע בפועל', () => {
  test('רק חוליה אחת מחוברת לרמקול, גם כשכל המודולים דולקים', async ({ page }) => {
    await page.addInitScript(() => {
      const toSpeaker: string[] = [];
      (window as unknown as { __toSpeaker: string[] }).__toSpeaker = toSpeaker;
      const connect = AudioNode.prototype.connect as (this: AudioNode, ...args: unknown[]) => unknown;
      AudioNode.prototype.connect = function (this: AudioNode, ...args: unknown[]) {
        if (args[0] instanceof AudioDestinationNode && this.context instanceof AudioContext) { toSpeaker.push(this.constructor.name); (window as unknown as { __out: AudioNode }).__out = this; }
        return connect.apply(this, args);
      } as typeof AudioNode.prototype.connect;
    });
    const play = await openPlayer(page, { aiDenoiseEnabled: true, spectralGateEnabled: true, vadEnabled: true, deHumEnabled: true, lufsEnabled: true, lufsNormalize: true, lufsTarget: -18 });
    await play.click();
    await expect.poll(() => page.evaluate(() => (window as unknown as { __ramps: number[] }).__ramps.length)).toBeGreaterThan(0);
    expect(await page.evaluate(() => (window as unknown as { __toSpeaker: string[] }).__toSpeaker)).toEqual(['AnalyserNode']);
    // ועדיין שומעים: הצליל שמגיע לרמקול אינו שקט
    await expect.poll(() => page.evaluate(() => {
      const out = (window as unknown as { __out: AnalyserNode }).__out;
      const samples = new Float32Array(out.fftSize);
      out.getFloatTimeDomainData(samples);
      return Math.sqrt(samples.reduce((sum, value) => sum + value * value, 0) / samples.length);
    })).toBeGreaterThan(0.01);
  });

  test('הזמזום נחתך, הדיבור נשאר, ומודול דולק אינו מכפיל את העוצמה', async ({ page }) => {
    await mockSupabase(page);
    await page.goto('/login');
    const result = await page.evaluate(async () => {
      const load = (path: string) => import(/* @vite-ignore */ path);
      const { createHumNotches, setHumNotches } = await load('/src/lib/humRemoval.ts');
      const { createSerialSlots } = await load('/src/lib/serialAudioChain.ts');
      const { createSpectralGate } = await load('/src/lib/spectralGate.ts');
      const rate = 44100;
      const render = async (build: (ctx: OfflineAudioContext, input: AudioNode) => Promise<void> | void) => {
        const ctx = new OfflineAudioContext(1, rate * 3, rate);
        const mix = ctx.createGain();
        for (const [freq, level] of [[50, 0.1], [100, 0.1], [440, 0.3]]) {
          const osc = ctx.createOscillator(); const gain = ctx.createGain();
          osc.frequency.value = freq; gain.gain.value = level; osc.connect(gain); gain.connect(mix); osc.start();
        }
        await build(ctx, mix);
        const samples = (await ctx.startRendering()).getChannelData(0).slice(rate);
        const level = (freq: number) => {
          let re = 0, im = 0;
          samples.forEach((value, i) => { const a = (2 * Math.PI * freq * i) / rate; re += value * Math.cos(a); im += value * Math.sin(a); });
          return (2 * Math.hypot(re, im)) / samples.length;
        };
        return { hum: level(50), harmonic: level(100), voice: level(440) };
      };
      const withHum = (frequency: number | null, harmonics: number) => render((ctx, input) => {
        const notches = createHumNotches(ctx);
        setHumNotches(notches, frequency, harmonics);
        input.connect(notches[0]); notches[notches.length - 1].connect(ctx.destination);
      });
      return {
        off: await withHum(null, 4), single: await withHum(50, 1), full: await withHum(50, 4),
        gate: await render(async (ctx, input) => {
          const [slot] = createSerialSlots(ctx, input, ctx.destination, 1);
          const gate = await slot.fill((from: AudioNode, to: AudioNode) => createSpectralGate(ctx as unknown as AudioContext, from, to));
          gate.enable();
        }),
      };
    });
    expect(result.off.hum).toBeCloseTo(0.1, 2);
    expect(result.off.voice).toBeCloseTo(0.3, 2);
    expect(result.single.hum).toBeLessThan(0.005);
    expect(result.single.harmonic).toBeGreaterThan(0.09);
    expect(result.full.hum).toBeLessThan(0.005);
    expect(result.full.harmonic).toBeLessThan(0.005);
    expect(result.full.voice).toBeGreaterThan(0.29);
    // שער רעש דולק בלי פרופיל נלמד: אותה עוצמה, לא כפולה
    expect(result.gate.voice).toBeCloseTo(0.3, 2);
  });
});
