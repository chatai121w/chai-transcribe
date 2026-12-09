/**
 * הנגן של בדיקת התמלולים (08.12.2026) — כמו נגן הבדיקה המקומית (scripts/lab/static/lab-player.js):
 * משמיע חלון [התחלה, סוף] מתוך מקור (קטע מהענן או ההקלטה המלאה), עם מהירות 0.6–1.5, הגברה (עד פי 6),
 * "הבהרת דיבור" (מסנן רחש נמוך ומגביר חלקים שקטים, דרך עיבוד השמע של הדפדפן), חזרה מספר פעמים או בלי סוף.
 */
export interface PlayerSettings {
  rate: number;
  boost: number;
  clarity: boolean;
  /** כמה פעמים להשמיע כל מקום (0 = בלי סוף). */
  repeat: number;
}

type AC = typeof AudioContext;

export class ReviewPlayer {
  readonly audio: HTMLAudioElement;
  private ctx: AudioContext | null = null;
  private nodes: { src: MediaElementAudioSourceNode; hp: BiquadFilterNode; lift: DynamicsCompressorNode; gain: GainNode; limit: DynamicsCompressorNode } | null = null;
  private win: [number, number] | null = null;
  private left = 0;
  private looping = false;
  private raf = 0;
  private listeners = new Set<() => void>();
  private src = "";
  settings: PlayerSettings;

  constructor(settings: PlayerSettings) {
    this.audio = new Audio();
    this.audio.preload = "auto";
    this.settings = { ...settings };
    ["play", "pause", "ended", "seeked", "loadedmetadata"].forEach(ev => this.audio.addEventListener(ev, () => this.emit()));
  }

  onChange(fn: () => void): () => void { this.listeners.add(fn); return () => this.listeners.delete(fn); }
  private emit() { this.listeners.forEach(fn => fn()); }

  /** חובה לקרוא מתוך נגיעה של המשתמש (טלפונים לא מתירים השמעה לפני נגיעה ראשונה). */
  unlock() {
    const a = this.audio;
    if (!a.src) return;
    a.muted = true;
    a.play().then(() => { a.pause(); a.muted = false; }).catch(() => { a.muted = false; });
  }

  setSource(url: string) {
    if (url === this.src) return;
    this.stop();
    this.src = url;
    this.audio.src = url;
    this.audio.load();
  }

  get source() { return this.src; }
  get window(): [number, number] | null { return this.win; }
  get playing() { return !this.audio.paused; }
  get isLooping() { return this.looping; }

  async playWindow(a: number, b: number) {
    this.win = [a, Math.max(a + 0.2, b)];
    this.left = this.settings.repeat === 0 ? Infinity : Math.max(1, this.settings.repeat);
    this.applyRate();
    if (this.settings.boost !== 1 || this.settings.clarity) this.graph();
    if (this.ctx?.state === "suspended") await this.ctx.resume().catch(() => undefined);
    await this.seek(a);
    try { await this.audio.play(); } catch { /* הטלפון חסם — הכפתור "השמע" יעבוד */ }
    this.watch();
    this.emit();
  }

  private seek(t: number): Promise<void> {
    const a = this.audio;
    return new Promise(resolve => {
      const go = () => { try { a.currentTime = t; } catch { /* */ } resolve(); };
      if (a.readyState >= 1) go(); else a.addEventListener("loadedmetadata", go, { once: true });
    });
  }

  private watch() {
    cancelAnimationFrame(this.raf);
    const tick = () => {
      const w = this.win;
      if (!w || this.audio.paused) return;
      if (this.audio.currentTime >= w[1] - 0.02 || this.audio.ended) {
        this.left -= 1;
        if (this.looping || this.left > 0) {
          this.audio.currentTime = w[0];
          if (this.audio.ended) this.audio.play().catch(() => undefined);
        } else {
          this.audio.pause();
          this.audio.currentTime = w[1];
          this.emit();
          return;
        }
      }
      this.emit();
      this.raf = requestAnimationFrame(tick);
    };
    this.raf = requestAnimationFrame(tick);
  }

  toggle() {
    if (this.playing) { this.audio.pause(); return; }
    const w = this.win;
    if (w && this.audio.currentTime >= w[1] - 0.05) { void this.playWindow(w[0], w[1]); return; }
    this.audio.play().then(() => this.watch()).catch(() => undefined);
  }

  seekInWindow(t: number) {
    const w = this.win;
    if (!w) return;
    this.audio.currentTime = Math.min(w[1], Math.max(w[0], t));
    if (!this.playing) this.audio.play().then(() => this.watch()).catch(() => undefined);
    this.emit();
  }

  stop() {
    cancelAnimationFrame(this.raf);
    this.audio.pause();
    this.win = null;
    this.emit();
  }

  setLoop(on: boolean) { this.looping = on; this.emit(); }

  setRate(rate: number) { this.settings.rate = Math.round(Math.max(0.4, Math.min(2, rate)) * 100) / 100; this.applyRate(); this.emit(); }
  private applyRate() {
    this.audio.playbackRate = this.settings.rate;
    this.audio.defaultPlaybackRate = this.settings.rate;
    (this.audio as HTMLAudioElement & { preservesPitch?: boolean }).preservesPitch = true;
  }

  setBoost(boost: number) {
    // 09.12.2026: אפשר גם להנמיך (עד רבע), לא רק להגביר. מתחת לרגיל בקפיצות של רבע, מעליו של חצי
    const v = Math.max(0.25, Math.min(8, boost));
    this.settings.boost = v < 1 ? Math.round(v * 4) / 4 : Math.round(v * 2) / 2;
    if (this.settings.boost !== 1 || this.ctx) this.graph();
    this.emit();
  }

  setClarity(on: boolean) {
    this.settings.clarity = on;
    if (on || this.ctx) this.graph();
    this.emit();
  }

  setRepeat(n: number) { this.settings.repeat = n; this.emit(); }

  /** שרשרת עיבוד השמע — נבנית רק כשצריך (הגברה או הבהרה), ואז נשארת. */
  private graph() {
    try {
      if (!this.ctx) {
        const Ctor = (window.AudioContext || (window as unknown as { webkitAudioContext: AC }).webkitAudioContext) as AC;
        const ctx = new Ctor();
        const src = ctx.createMediaElementSource(this.audio);
        const hp = ctx.createBiquadFilter(); hp.type = "highpass"; hp.frequency.value = 140;
        const lift = ctx.createDynamicsCompressor();
        lift.threshold.value = -45; lift.knee.value = 18; lift.ratio.value = 6; lift.attack.value = 0.004; lift.release.value = 0.3;
        const gain = ctx.createGain();
        const limit = ctx.createDynamicsCompressor();
        limit.threshold.value = -2; limit.knee.value = 0; limit.ratio.value = 20; limit.attack.value = 0.001; limit.release.value = 0.1;
        this.ctx = ctx;
        this.nodes = { src, hp, lift, gain, limit };
      }
      const { src, hp, lift, gain, limit } = this.nodes!;
      [src, hp, lift, gain, limit].forEach(n => { try { n.disconnect(); } catch { /* */ } });
      if (this.settings.clarity) { src.connect(hp); hp.connect(lift); lift.connect(gain); } else src.connect(gain);
      gain.connect(limit);
      limit.connect(this.ctx!.destination);
      gain.gain.value = this.settings.boost;
    } catch { /* דפדפן בלי עיבוד שמע — משמיעים רגיל */ }
  }

  destroy() {
    this.stop();
    this.audio.removeAttribute("src");
    this.ctx?.close().catch(() => undefined);
    this.listeners.clear();
  }
}
