/* ======================================================================
   נגן ההשמעה המשותף של מרכז הבדיקות (08.12.2026) — אותן אפשרויות כמו בדף השמיעה
   (scripts/listen_compare_page.html), באותן שיטות בדיוק:
     פס נגן צף: השמע/עצור, עצירה וחזרה לתחילת הקטע, פס לבחירת מקום (לחיצה וגרירה, מימין לשמאל), זמן;
     מהירות (0.5 עד 1.5, ועוד כוונון עדין); הגברת עוצמה (רגיל, ×2, ×3, ×4, ×6) ו"הבהרת דיבור"
     (מסנן רחש נמוך ודוחס, ומגביל בסוף השרשרת); הקשר — מילים לפני ואחרי בטקסט, ושניות לפני ואחרי בהשמעה,
     עם "ביחד"; חזרה — 1, 2, 3 או בלי סוף, עם הפסקה קצרה.
   כל הבחירות נשמרות בדפדפן במפתח אחד ("lab-player").

   LabPlayer.create({ src, mount }) → נגן:
     .playWindow(t0, t1, { key, perWord })  משמיע את המקום, עם ההקשר והחזרות שנבחרו
     .toggle() .stop() .ctx() .setCtx(patch) .setRate(r) .cycleRepeat() .loopKey(k) .isLooping(k)
     .onChange(fn)  — נקרא כשמשתנה הקשר הטקסט (כדי לצייר מחדש את הכרטיסים)
   ====================================================================== */
(function () {
  "use strict";
  const KEY = "lab-player";
  const SPEEDS = [0.5, 0.6, 0.7, 0.75, 0.8, 0.9, 1, 1.1, 1.25, 1.5];
  const BOOSTS = [0.5, 1, 2, 3, 4, 6];            // 09.12.2026: אפשר גם להנמיך
  const REPEATS = [[1, "פעם אחת"], [2, "פעמיים"], [3, "שלוש פעמים"], [0, "בלי סוף"]];
  const GAP = 0.6;                                     // הפסקה בין חזרות, בשניות
  const DEF = { rate: 1, boost: 1, clarity: false, textB: 4, textA: 4, audioB: 1.0, audioA: 0.8, linked: false, repeat: 1 };
  const mmss = t => Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");
  const icon = n => window.LabUI.icon(n);

  function load() {
    let s = {};
    try { s = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch (e) { s = {}; }
    return { ...DEF, ...s };
  }

  function create(opts) {
    const st = load();
    const save = () => { try { localStorage.setItem(KEY, JSON.stringify(st)); } catch (e) { /* בלי זיכרון */ } };
    const audio = new Audio(opts.src);
    audio.preload = "metadata";
    let win = null, stopAt = null, left = 0, gapTimer = null, loopKey = null, curKey = null, actx = null, nodes = null, dragging = false;
    const listeners = [];

    /* ---------- פס הנגן ---------- */
    const bar = document.createElement("div");
    bar.className = "lab-pbar";
    bar.innerHTML = `<button class="lab-ibtn lg" type="button" data-p="play" title="השמע / עצור (רווח)" aria-label="השמע או עצור">${icon("play")}</button>
      <button class="lab-ibtn" type="button" data-p="stop" title="עצירה, וחזרה לתחילת הקטע" aria-label="עצירה וחזרה לתחילת הקטע">${icon("stop")}</button>
      <span class="lab-ptime" data-p="cur">0:00</span>
      <div class="lab-pseek" data-p="seek" title="לחיצה או גרירה — בחירת המקום שממנו להשמיע"><div class="lab-ptrack"><em data-p="win"></em><i data-p="fill"></i><b data-p="knob"></b></div></div>
      <span class="lab-ptime" data-p="dur">0:00</span>
      <span class="lab-sep" aria-hidden="true"></span>
      <button class="lab-pill sm" type="button" data-pop="ctx" title="הקשר: כמה מילים לפני ואחרי בטקסט, וכמה שניות בהשמעה (מקשים + ו-−)">${icon("text")}<span data-p="ctxl"></span></button>
      <button class="lab-pill sm" type="button" data-pop="rep" title="חזרה: כמה פעמים להשמיע כל מקום (מקש R — לולאה על המקום הנוכחי)">${icon("undo")}<span data-p="repl"></span></button>
      <button class="lab-pill sm" type="button" data-pop="spd" title="מהירות ההשמעה (מקשים [ ו-])">${icon("gauge")}<span data-p="spdl"></span></button>
      <button class="lab-pill sm" type="button" data-pop="vol" title="הגברת עוצמה והבהרת דיבור">${icon("volume")}<span data-p="voll"></span></button>`;
    (opts.mount || document.body).appendChild(bar);
    const $ = k => bar.querySelector(`[data-p="${k}"]`);

    const pop = document.createElement("div");
    pop.className = "lab-pop lab-ppop"; pop.hidden = true; pop.setAttribute("role", "dialog");
    document.body.appendChild(pop);
    let popKind = null;

    function chips(list, cur, attr) {
      return `<div class="lab-chips">${list.map(([v, t]) => `<button type="button" ${attr}="${v}" aria-pressed="${v === cur}">${t}</button>`).join("")}</div>`;
    }
    function stepper(id, label, value, unit) {
      return `<div class="lab-slide"><span style="min-width:120px">${label}</span><button class="lab-step" type="button" data-step="${id}" data-d="-">−</button>
        <b>${value}${unit}</b><button class="lab-step" type="button" data-step="${id}" data-d="+">+</button></div>`;
    }
    function paintPop(keepSlider) {
      if (!popKind) return;
      /* בזמן גרירת המחוון לא בונים את החלונית מחדש (זה היה קוטע את הגרירה אחרי צעד אחד) — רק מעדכנים את המספר והכפתורים */
      const slider = keepSlider && pop.querySelector("input[type=range]");
      if (slider) {
        const b = pop.querySelector(".lab-slide b");
        if (popKind === "spd") { if (b) b.textContent = "×" + st.rate.toFixed(2); pop.querySelectorAll("[data-rate]").forEach(x => x.setAttribute("aria-pressed", String(+x.dataset.rate === st.rate))); }
        if (popKind === "vol") { if (b) b.textContent = st.boost === 1 ? "רגיל" : "×" + st.boost; pop.querySelectorAll("[data-boost]").forEach(x => x.setAttribute("aria-pressed", String(+x.dataset.boost === st.boost))); }
        return;
      }
      if (popKind === "spd") pop.innerHTML = `<h2>${icon("gauge")}מהירות ההשמעה</h2>${chips(SPEEDS.map(r => [r, r === 1 ? "רגיל" : "×" + r]), st.rate, "data-rate")}
        <div class="lab-slide" style="margin-top:8px"><button class="lab-step" type="button" data-sp="-">−</button><input type="range" min="0.4" max="1.6" step="0.05" value="${st.rate}" data-srange>
        <button class="lab-step" type="button" data-sp="+">+</button><b>×${st.rate.toFixed(2)}</b></div>`;
      if (popKind === "vol") pop.innerHTML = `<h2>${icon("volume")}עוצמת הקול — הגברה או הנמכה</h2>${chips(BOOSTS.map(b => [b, b === 1 ? "רגיל" : "×" + b]), st.boost, "data-boost")}
        <div class="lab-slide" style="margin-top:8px"><button class="lab-step" type="button" data-bo="-" title="להנמיך">−</button><input type="range" min="0.25" max="8" step="0.25" value="${st.boost}" data-brange>
        <button class="lab-step" type="button" data-bo="+" title="להגביר">+</button><b>${st.boost === 1 ? "רגיל" : "×" + st.boost}</b></div>
        <label class="lab-check" style="margin-top:10px"><input type="checkbox" data-clarity ${st.clarity ? "checked" : ""}><span><b>הבהרת דיבור</b><br>
        <span class="lab-muted lab-small">מסנן רחש נמוך ומגביר את החלקים השקטים, כך שמילה שנאמרה בשקט נשמעת ברורה</span></span></label>`;
      if (popKind === "rep") pop.innerHTML = `<h2>${icon("undo")}חזרה</h2><p class="lab-muted lab-small">כמה פעמים להשמיע כל מקום, עם הפסקה קצרה ביניהן.
        בכל כרטיס יש גם כפתור לולאה (ומקש R) — המקום הזה חוזר בלי סוף עד שעוצרים.</p>${chips(REPEATS, st.repeat, "data-repeat")}`;
      if (popKind === "ctx") pop.innerHTML = `<h2>${icon("text")}הקשר</h2>
        <h4>בטקסט שבכרטיס (מילים)</h4>${stepper("textB", "לפני המקום", st.textB, "")}${stepper("textA", "אחרי המקום", st.textA, "")}
        <h4>בהשמעה</h4>${st.linked ? `<p class="lab-muted lab-small">ביחד עם הטקסט: ההשמעה מתחילה ונגמרת באותן מילים (בערך, לפי קצב הדיבור במקום).</p>`
          : `${stepper("audioB", "שניות לפני", st.audioB.toFixed(1), "")}${stepper("audioA", "שניות אחרי", st.audioA.toFixed(1), "")}`}
        <label class="lab-check" style="margin-top:10px"><input type="checkbox" data-linked ${st.linked ? "checked" : ""}><span><b>ביחד</b> — ההשמעה לפי מספר המילים של הטקסט</span></label>`;
    }
    function openPop(kind, btn) {
      if (popKind === kind && !pop.hidden) { closePop(); return; }
      popKind = kind; paintPop(); pop.hidden = false;
      bar.querySelectorAll("[data-pop]").forEach(b => b.setAttribute("aria-expanded", b === btn ? "true" : "false"));
      const r = btn.getBoundingClientRect(), w = pop.offsetWidth, h = pop.offsetHeight;
      pop.style.left = Math.max(8, Math.min(window.innerWidth - w - 8, r.right - w)) + "px";
      pop.style.top = (r.bottom + 8 + h < window.innerHeight ? r.bottom + 8 : Math.max(8, r.top - h - 8)) + "px";   // אין מקום למטה — נפתח מעל הכפתור
    }
    function closePop() { pop.hidden = true; popKind = null; bar.querySelectorAll("[data-pop]").forEach(b => b.setAttribute("aria-expanded", "false")); }
    bar.querySelectorAll("[data-pop]").forEach(b => b.addEventListener("click", e => { e.stopPropagation(); openPop(b.dataset.pop, b); }));
    document.addEventListener("pointerdown", e => { if (!pop.hidden && !e.target.closest(".lab-ppop") && !e.target.closest("[data-pop]")) closePop(); }, true);
    document.addEventListener("keydown", e => { if (e.key === "Escape" && !pop.hidden) closePop(); });
    window.addEventListener("resize", closePop);
    pop.addEventListener("click", e => {
      const t = e.target;
      if (t.dataset.rate) setRate(+t.dataset.rate);
      else if (t.dataset.boost) setBoost(+t.dataset.boost);
      else if (t.dataset.repeat != null && t.closest("[data-repeat]")) setRepeat(+t.closest("[data-repeat]").dataset.repeat);
      else if (t.dataset.sp) setRate(st.rate + (t.dataset.sp === "+" ? 0.05 : -0.05));
      else if (t.dataset.bo) setBoost(st.boost + (t.dataset.bo === "+" ? (st.boost < 1 ? 0.25 : 0.5) : -(st.boost <= 1 ? 0.25 : 0.5)));
      else if (t.dataset.step) {
        const k = t.dataset.step, d = t.dataset.d === "+" ? 1 : -1;
        setCtx({ [k]: k.startsWith("audio") ? Math.round((st[k] + d * 0.5) * 10) / 10 : st[k] + d });
      }
    });
    pop.addEventListener("input", e => {
      if (e.target.dataset.srange != null) setRate(+e.target.value, true);
      if (e.target.dataset.brange != null) setBoost(+e.target.value, true);
    });
    pop.addEventListener("change", e => {
      if (e.target.dataset.clarity != null) { st.clarity = e.target.checked; setBoost(st.boost); }
      if (e.target.dataset.linked != null) setCtx({ linked: e.target.checked });
    });

    /* ---------- הגדרות ---------- */
    function labels() {
      $("spdl").textContent = "×" + st.rate.toFixed(2);
      $("voll").textContent = (st.boost === 1 ? "עוצמה רגילה" : "עוצמה ×" + st.boost) + (st.clarity ? " · הבהרה" : "");
      bar.querySelector('[data-pop="spd"]').classList.toggle("on", st.rate !== 1);
      $("repl").textContent = loopKey ? "לולאה" : (REPEATS.find(r => r[0] === st.repeat) || REPEATS[0])[1];
      $("ctxl").textContent = `הקשר ${st.textB}–${st.textA}` + (st.linked ? " · ביחד" : "");
      bar.querySelector('[data-pop="vol"]').classList.toggle("on", st.boost !== 1 || st.clarity);
      bar.querySelector('[data-pop="rep"]').classList.toggle("on", !!loopKey || st.repeat !== 1);
    }
    function setRate(r, sliding) {
      st.rate = Math.round(Math.max(0.4, Math.min(1.6, r)) * 100) / 100;
      audio.playbackRate = st.rate; audio.defaultPlaybackRate = st.rate;
      save(); labels(); paintPop(sliding);
    }
    function audioGraph() {
      if (actx) return true;
      try {
        actx = new (window.AudioContext || window.webkitAudioContext)();
        const src = actx.createMediaElementSource(audio);
        const hp = actx.createBiquadFilter(); hp.type = "highpass"; hp.frequency.value = 140;
        const lift = actx.createDynamicsCompressor();
        lift.threshold.value = -45; lift.knee.value = 18; lift.ratio.value = 6; lift.attack.value = 0.004; lift.release.value = 0.3;
        const gain = actx.createGain();
        const limit = actx.createDynamicsCompressor();
        limit.threshold.value = -2; limit.knee.value = 0; limit.ratio.value = 20; limit.attack.value = 0.001; limit.release.value = 0.1;
        nodes = { src, hp, lift, gain, limit };
        wire(); return true;
      } catch (e) { actx = null; return false; }
    }
    function wire() {
      const { src, hp, lift, gain, limit } = nodes;
      [src, hp, lift, gain, limit].forEach(n => { try { n.disconnect(); } catch (e) { /* */ } });
      if (st.clarity) { src.connect(hp); hp.connect(lift); lift.connect(gain); } else src.connect(gain);
      gain.connect(limit); limit.connect(actx.destination);
      gain.gain.value = st.boost;
    }
    function setBoost(b, sliding) {
      const v = Math.max(0.25, Math.min(8, b));              // מתחת לרגיל בקפיצות של רבע, מעליו של חצי
      st.boost = v < 1 ? Math.round(v * 4) / 4 : Math.round(v * 2) / 2;
      if ((st.boost !== 1 || st.clarity || actx) && audioGraph()) wire();
      save(); labels(); paintPop(sliding);
    }
    function setRepeat(n) { st.repeat = n; save(); labels(); paintPop(); }
    function cycleRepeat() { const i = REPEATS.findIndex(r => r[0] === st.repeat); setRepeat(REPEATS[(i + 1) % REPEATS.length][0]); }
    function setCtx(patch) {
      Object.assign(st, patch);
      st.textB = Math.max(0, Math.min(12, st.textB)); st.textA = Math.max(0, Math.min(12, st.textA));
      st.audioB = Math.max(0, Math.min(10, st.audioB)); st.audioA = Math.max(0, Math.min(10, st.audioA));
      save(); labels(); paintPop();
      listeners.forEach(fn => { try { fn({ ...st }); } catch (e) { /* */ } });
    }

    /* ---------- השמעה ---------- */
    function clearGap() { if (gapTimer) { clearTimeout(gapTimer); gapTimer = null; } }
    function range(t0, t1, perWord) {
      if (st.linked) {
        const w = Math.max(0.25, Math.min(0.6, perWord || 0.4));
        return [Math.max(0, t0 - 0.2 - st.textB * w), (t1 == null ? t0 + 1 : t1) + 0.25 + st.textA * w];
      }
      return [Math.max(0, t0 - st.audioB), (t1 == null ? t0 + 3 : t1) + st.audioA];
    }
    function startAt(t) {
      const go = () => { audio.currentTime = t; audio.play().catch(() => {}); if (actx && actx.state === "suspended") actx.resume(); };
      if (audio.readyState >= 1) go(); else { audio.addEventListener("loadedmetadata", go, { once: true }); audio.load(); }
    }
    function playWindow(t0, t1, o) {
      if (t0 == null) return;
      o = o || {};
      clearGap();
      curKey = o.key || null;
      win = range(t0, t1, o.perWord);
      stopAt = win[1];
      left = loopKey && loopKey === curKey ? Infinity : (st.repeat === 0 ? Infinity : st.repeat) - 1;
      startAt(win[0]); paint();
    }
    audio.addEventListener("timeupdate", () => {
      if (stopAt != null && audio.currentTime >= stopAt) {
        audio.pause();
        if (left > 0 && win) {
          left -= 1; clearGap();
          gapTimer = setTimeout(() => { gapTimer = null; stopAt = win[1]; startAt(win[0]); }, GAP * 1000);
        } else stopAt = null;
      }
      if (!dragging) paint();
    });
    function toggle() {
      if (gapTimer) { clearGap(); left = 0; return; }
      if (!audio.paused) { audio.pause(); left = 0; return; }
      if (win && audio.currentTime >= win[0] && audio.currentTime < win[1] - 0.1) { stopAt = win[1]; audio.play().catch(() => {}); return; }
      if (win) { stopAt = win[1]; startAt(win[0]); return; }
      audio.play().catch(() => {});
    }
    function stop() { clearGap(); left = 0; audio.pause(); if (win) { audio.currentTime = win[0]; stopAt = win[1]; } paint(); }
    function setLoop(k) { loopKey = k; if (k && k === curKey) left = Infinity; else if (!k) left = 0; labels(); }

    /* ---------- הפס ---------- */
    function paint(t) {
      const d = audio.duration || 0, now = t != null ? t : audio.currentTime, f = d ? Math.max(0, Math.min(1, now / d)) : 0;
      $("fill").style.width = f * 100 + "%"; $("knob").style.insetInlineStart = f * 100 + "%";
      $("cur").textContent = mmss(now); $("dur").textContent = d ? mmss(d) : "0:00";
      const w = $("win");
      if (win && d) { w.style.display = "block"; w.style.insetInlineStart = (win[0] / d * 100) + "%"; w.style.width = Math.max(0.3, (win[1] - win[0]) / d * 100) + "%"; }
      else w.style.display = "none";
      $("play").innerHTML = icon(audio.paused && !gapTimer ? "play" : "pause");
    }
    const seek = $("seek");
    const frac = e => { const b = seek.getBoundingClientRect(); return Math.max(0, Math.min(1, (b.right - e.clientX) / b.width)); };   // מימין לשמאל
    seek.addEventListener("pointerdown", e => { if (!audio.duration) return; dragging = true; seek.setPointerCapture(e.pointerId); paint(frac(e) * audio.duration); });
    seek.addEventListener("pointermove", e => { if (dragging && audio.duration) paint(frac(e) * audio.duration); });
    seek.addEventListener("pointerup", e => {
      if (!dragging) return; dragging = false; clearGap(); left = 0;
      stopAt = null; audio.currentTime = frac(e) * audio.duration; paint();      // בחירה ידנית: משמיעים משם ברצף
    });
    seek.addEventListener("pointercancel", () => { dragging = false; paint(); });
    $("play").onclick = toggle;
    bar.querySelector('[data-p="stop"]').onclick = stop;
    ["play", "pause", "ended", "loadedmetadata", "seeked"].forEach(ev => audio.addEventListener(ev, () => paint()));
    audio.playbackRate = st.rate;
    audio.addEventListener("loadedmetadata", () => { audio.playbackRate = st.rate; });
    if (st.boost !== 1 || st.clarity) audio.addEventListener("play", () => { if (!actx && audioGraph()) wire(); }, { once: true });
    labels(); paint();

    /* לדף הבדיקה בטלפון (09.12.2026): אותו מנגנון השמעה, עם פקדים משלו */
    function seekInWindow(t) {
      clearGap();
      audio.currentTime = Math.max(0, t);
      if (win && t < win[1]) stopAt = win[1];
      paint();
    }
    return {
      setBoost, setRepeat, setClarity: on => { st.clarity = !!on; setBoost(st.boost); }, seekInWindow,
      win: () => (win ? win.slice() : null), playing: () => !audio.paused || !!gapTimer,
      /* 09.12.2026 — נגן קטן ליד כל שאלה: איזה מקום מתנגן עכשיו, ופתיחת חלונית המהירות או העוצמה מכפתור שבכרטיס
         (הכפתור צריך data-pop, כדי שלחיצה עליו לא תיחשב "לחיצה בחוץ") */
      key: () => curKey, openPop: (kind, btn) => openPop(kind, btn),
      audio, bar, playWindow, toggle, stop, setRate, setCtx, cycleRepeat,
      ctx: () => ({ ...st }), rate: () => st.rate,
      loopKey: setLoop, isLooping: k => !!k && loopKey === k, looping: () => loopKey,
      pause: () => { clearGap(); left = 0; audio.pause(); },
      onChange: fn => listeners.push(fn),
    };
  }

  window.LabPlayer = { create, SPEEDS, BOOSTS, REPEATS };
})();
