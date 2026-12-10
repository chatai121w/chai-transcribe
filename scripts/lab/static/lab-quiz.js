/* ======================================================================
   הבדיקה בטלפון (09.12.2026): שאלה אחת במסך, מהחשודה ביותר.

   כל שאלה: ההשמעה של המקום מתחילה לבד, המשפט עם המקום מודגש, וכפתורים גדולים — הנוסחים השונים שנכתבו שם
   (מכל המנועים והשירותים, ועם מה שבסרגל עכשיו), ולכל אחד "כמה כתבו כך". ועוד: "אחר — הקלד", "לא ברור",
   "דלג", ו"ודאי". אחרי תשובה — לשאלה הבאה לבד. "בטל" מחזיר את התשובה האחרונה.

   שמירה: כל תשובה נשלחת מיד למחשב (אותם קבצים שמרכז הבדיקות קורא). אם אין חיבור — התשובה נשמרת בטלפון
   (localStorage, "lab-quiz-pending") ונשלחת שוב לבד כשהחיבור חוזר. מקום שהוכרע בינתיים במכשיר אחר —
   השרת מחזיר "כבר הוכרע" (הראשון קובע), והדף מראה הערה ועובר הלאה.

   הכתובות יחסיות לתיקיית /lab/ של הדף, כך שהדף עובד גם בכתובת /whisper/lab/quiz/ ברשת הפרטית.
   ?dry=1 — מצב ניסיון: שום דבר לא נכתב.
   ====================================================================== */
(function () {
  "use strict";
  const U = window.LabUI;
  const I = n => U.icon(n);
  const esc = U.esc;
  const enc = encodeURIComponent;
  const $ = id => document.getElementById(id);
  const P = location.pathname;
  const LAB = P.slice(0, P.indexOf("/lab/") + 5);                 // "/lab/" או "/whisper/lab/"
  const REST = P.slice(LAB.length).split("/").filter(Boolean).map(decodeURIComponent);   // ["quiz", מבחן, הקלטה]
  const SID = REST[1] || null, IID = REST[2] || null;
  const DRY = new URLSearchParams(location.search).get("dry") === "1";
  const QS = DRY ? "?dry=1" : "";
  const SESSION = "quiz-" + Date.now().toString(36);
  const PREF_KEY = "lab-quiz", PENDING_KEY = "lab-quiz-pending";
  const TIER_LETTER = { a: "א", b: "ב", c: "ג" };
  const SHOW_FIRST = 6;                         // כמה נוסחים מוצגים מיד; השאר בלחיצה על "עוד"
  const TIER_NAME = { a: "חשד חזק", b: "עוד לא הוכרע", c: "חשד חלש" };
  const SPEEDS = [0.5, 0.6, 0.7, 0.8, 0.9, 1, 1.1, 1.25, 1.5];
  const BOOSTS = [0.5, 1, 2, 3, 4, 6];
  const REPEATS = [[1, "פעם אחת"], [2, "פעמיים"], [3, "שלוש"], [0, "בלי סוף"]];
  const THEMES = [["paper", "שמנת", "#f7f3ea"], ["white", "לבן", "#ffffff"], ["navy", "כחול כהה", "#0d1526"], ["night", "לילה", "#17150f"]];
  const mmss = t => t == null ? "—" : Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");

  let pref = {};
  try { pref = JSON.parse(localStorage.getItem(PREF_KEY) || "{}") || {}; } catch (e) { pref = {}; }
  pref = { auto: true, certain: false, tier: "", ...pref };
  const savePref = () => { try { localStorage.setItem(PREF_KEY, JSON.stringify(pref)); } catch (e) { /* */ } };

  /* ---------------------------------------------------------------- פנייה לשרת */
  async function api(path, body) {
    const r = await fetch(LAB + path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { cache: "no-store" });
    const j = await r.json().catch(() => ({ error: "תשובה לא תקינה מהשרת" }));
    if (!r.ok) { const e = new Error(j.error || ("שגיאה " + r.status)); e.status = r.status; e.data = j; throw e; }
    return j;
  }

  /* ---------------------------------------------------------------- הודעה קצרה */
  let toastTimer = null;
  function toast(text, warn, ms) {
    const el = $("toast");
    el.textContent = text; el.className = "qz-toast" + (warn ? " warn" : ""); el.hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(() => { el.hidden = true; }, ms || 2600);
  }

  /* ================================================================ רשימת ההקלטות */
  async function home() {
    $("top").innerHTML = `<div class="qz-top-row"><span class="qz-ib" aria-hidden="true">${I("ear")}</span>
      <div class="qz-title"><b>בדיקה בטלפון</b><span>שאלה אחת בכל פעם · מהחשודה ביותר</span></div>
      <button class="qz-ib" type="button" id="lookbtn" aria-label="מראה">${I("sliders")}</button></div>`;
    $("lookbtn").onclick = () => openSheet("look");
    const main = $("main");
    async function paint() {
      const list = await api("api/quiz/overview");
      const building = list.some(x => x.building);
      main.innerHTML = `${DRY ? `<div class="qz-dry">מצב ניסיון: התשובות לא יישמרו.</div>` : ""}
        <h1 class="qz-h1">מה לבדוק?</h1>
        <p class="qz-lead">בכל הקלטה — המקומות שבהם הכי סביר שהטקסט הנכון טועה, לפי הסדר. כל תשובה נשמרת במחשב מיד.</p>
        <div class="qz-list">${list.map(x => `<a class="qz-rec" href="${LAB}quiz/${enc(x.set)}/${enc(x.item)}/${QS}">
          <h3>${esc(x.title)}</h3><div class="qz-muted qz-small">${esc(x.set_title)}</div>
          <div class="qz-counts">${x.building ? `<span>סופר…</span>` : x.error ? `<span>${esc(x.error)}</span>`
            : `<span>חשד חזק <b>${x.counts.a}</b></span><span>לא הוכרע <b>${x.counts.b}</b></span><span>חשד חלש <b>${x.counts.c}</b></span>`}</div></a>`).join("")}</div>`;
      if (building) setTimeout(() => paint().catch(() => {}), 4000);
    }
    await paint();
  }

  /* ================================================================ שאלות של הקלטה */
  let PLAYER = null, DATA = null, ORDER = [], BYID = {}, CUR = null, ANSWERED = new Set(), DONE = 0, HISTORY = [];
  let unlocked = false, extra = { b: 0, a: 0 }, typing = false, lastSync = null, started = false;

  function topBar() {
    const total = DONE + ORDER.length + (CUR ? 1 : 0);
    const pos = CUR ? DONE + 1 : DONE;
    const pend = pending().length;
    $("top").innerHTML = `<div class="qz-top-row">
        <a class="qz-ib" href="${LAB}quiz/${QS}" aria-label="לכל ההקלטות">${I("prev")}</a>
        <div class="qz-title"><b>${esc(DATA ? DATA.item_title || "" : "")}</b><span>${esc(DATA ? DATA.set_title || "" : "")}${DRY ? " · מצב ניסיון" : ""}</span></div>
        <button class="qz-ib" type="button" id="setbtn" aria-label="הגדרות השמעה ומראה">${I("sliders")}</button></div>
      <div class="qz-prog"><b>${pos} מתוך ${total}</b><span class="qz-track" role="progressbar" aria-valuemin="0" aria-valuemax="${total}" aria-valuenow="${DONE}"
        aria-label="התקדמות"><i style="width:${total ? (100 * DONE / total).toFixed(1) : 0}%"></i></span>
        ${pend ? `<span class="qz-pend" title="תשובות שעוד לא הגיעו למחשב — יישלחו לבד">${pend} ממתינות</span>` : ""}</div>`;
    $("setbtn").onclick = () => openSheet("audio");
  }

  async function loadQueue() {
    const q = await api(`api/queue/${enc(SID)}/${enc(IID)}?limit=0${pref.tier ? "&tier=" + pref.tier : ""}`);
    lastSync = q.sync;
    return q;
  }

  function applyQueue(q) {
    const prevCur = CUR;
    DATA = { ...q, set_title: q.title, item_title: q.item_title || "" };
    BYID = {};
    q.items.forEach(x => { BYID[x.id] = x; });
    const skipped = ORDER.filter(id => id !== (prevCur && prevCur.id) && BYID[id] && SKIPPED.has(id));
    const fresh = q.items.map(x => x.id).filter(id => !ANSWERED.has(id) && !SKIPPED.has(id) && id !== (prevCur && prevCur.id));
    ORDER = fresh.concat(skipped);
    if (prevCur && !ANSWERED.has(prevCur.id)) {
      if (BYID[prevCur.id]) { CUR = BYID[prevCur.id]; }
      else if (started && !typing) { toast("המקום הזה הוכרע בינתיים במכשיר אחר — עוברים הלאה", true, 3500); CUR = null; }
    }
  }
  const SKIPPED = new Set();

  async function item() {
    applyQueue(await loadQueue());
    PLAYER = LabPlayer.create({ src: `${LAB}audio/${enc(SID)}/${enc(IID)}`, mount: $("playerhost") });
    PLAYER.onChange(() => { if (CUR) paintSentence(); });
    ["play", "pause", "ended", "timeupdate", "seeked", "loadedmetadata"].forEach(ev => PLAYER.audio.addEventListener(ev, paintDock));
    buildDock();
    startScreen();
    flush();
    setInterval(sync, 20000);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) { sync(); flush(); } });
    window.addEventListener("online", flush);
    document.addEventListener("keydown", onKey);
  }

  function startScreen() {
    topBar();
    const c = DATA.counts || { a: 0, b: 0, c: 0 };
    const chip = (v, t) => `<button type="button" data-tier="${v}" aria-pressed="${pref.tier === v}">${t}</button>`;
    $("main").innerHTML = `<div class="qz-q">${DRY ? `<div class="qz-dry">מצב ניסיון: התשובות לא יישמרו ולא יירשמו.</div>` : ""}
      <div class="qz-card"><h1 class="qz-h1" style="margin-top:0">${esc(DATA.item_title || "")}</h1>
        <p class="qz-lead" style="margin:0">${ORDER.length ? `${ORDER.length} מקומות לבדיקה, מהחשוד ביותר. בכל אחד שומעים ובוחרים מה נאמר.`
          : "אין כרגע מקומות לבדיקה בהקלטה הזאת."}</p>
        <div class="qz-counts" style="margin-top:12px"><span>חשד חזק (שירותים חיצוניים מסכימים נגד הסרגל) <b>${c.a}</b></span>
          <span>עוד לא הוכרע בשמיעה <b>${c.b}</b></span><span>חשד חלש <b>${c.c}</b></span></div>
        <h3 class="qz-small qz-muted" style="margin:16px 0 8px">אילו מקומות</h3>
        <div class="qz-chips">${chip("", "הכול")}${chip("a", "חשד חזק")}${chip("b", "לא הוכרע")}${chip("c", "חשד חלש")}</div>
        ${DATA.timed ? "" : `<div class="qz-note">אין זמנים להקלטה הזאת, ולכן אי אפשר להשמיע כל מקום לבד.</div>`}
        <button class="qz-btn primary qz-big-start" type="button" id="go" ${ORDER.length ? "" : "disabled"}>${I("play")}התחל</button></div></div>`;
    $("main").querySelectorAll("[data-tier]").forEach(b => b.onclick = async () => {
      pref.tier = b.dataset.tier; savePref();
      ORDER = []; applyQueue(await loadQueue()); startScreen();
    });
    $("go").onclick = () => { unlockAudio(); started = true; next(); };
    $("dock").hidden = true;
  }

  function unlockAudio() {
    if (unlocked) return;
    unlocked = true;
    try { const a = PLAYER.audio; a.muted = true; a.play().then(() => { a.pause(); a.muted = false; }).catch(() => { a.muted = false; }); } catch (e) { /* */ }
  }

  function next() {
    typing = false; extra = { b: 0, a: 0 };
    if (CUR && !ANSWERED.has(CUR.id) && !ORDER.includes(CUR.id) && BYID[CUR.id] && SKIPPED.has(CUR.id)) ORDER.push(CUR.id);
    CUR = null;
    while (ORDER.length && !CUR) { const id = ORDER.shift(); if (BYID[id] && !ANSWERED.has(id)) CUR = BYID[id]; }
    if (PLAYER) PLAYER.loopKey(null);
    if (!CUR) return finished();
    show(true);
  }

  function finished() {
    topBar(); $("dock").hidden = true;
    if (PLAYER) PLAYER.pause();
    $("main").innerHTML = `<div class="qz-q qz-card qz-done">${I("checkc")}<h1 class="qz-h1">סיימת את התור</h1>
      <p class="qz-lead">ענית על ${DONE} מקומות${pending().length ? ` · ${pending().length} עוד ממתינות לשליחה` : ""}.</p>
      <div class="qz-row"><button class="qz-btn" type="button" id="again">${I("reset")}לבדוק שוב את התור</button>
        <a class="qz-btn" href="${LAB}quiz/${QS}" style="text-decoration:none;color:inherit">${I("list")}הקלטה אחרת</a></div>
      ${HISTORY.length ? `<button class="qz-btn ghost" type="button" id="undo2" style="margin-top:10px;width:100%">${I("undo")}בטל את התשובה האחרונה</button>` : ""}</div>`;
    $("again").onclick = async () => { SKIPPED.clear(); applyQueue(await loadQueue()); next(); };
    const u = $("undo2"); if (u) u.onclick = undoLast;
  }

  /* ---------------------------------------------------------------- שאלה */
  function sentenceHtml(q) {
    const ctx = PLAYER ? PLAYER.ctx() : { textB: 6, textA: 6 };
    const b = (q.before || []).slice(Math.max(0, (q.before || []).length - ctx.textB)).join(" ");
    const a = (q.after || []).slice(0, ctx.textA).join(" ");
    return `${b ? `<span class="ctx">${esc(b)}</span> ` : ""}<mark class="${q.place ? "" : "empty"}">${esc(q.place || " ")}</mark>${a ? ` <span class="ctx">${esc(a)}</span>` : ""}`;
  }
  function paintSentence() {
    const el = $("sent"); if (el && CUR) el.innerHTML = sentenceHtml(CUR) + whenHtml(CUR);
  }
  function whenHtml(q) {
    return `<div class="qz-when"><span>${I("clock")} ${mmss(q.t0)}${q.t1 != null ? "–" + mmss(q.t1) : ""}</span>
      <span>${q.kind === "listen" ? "מודגש: הנוסח הראשי" : "מודגש: מה שבסרגל עכשיו"}</span></div>`;
  }
  function readingLine(r) {
    if (!r.count) return r.is_ref ? "כך בסרגל עכשיו · אף נוסח לא כתב כך" : "";
    const who = r.families.length ? " · " + r.families.join(", ") : "";
    return `כתבו כך: ${r.count}${who}`;
  }
  function show(animate) {
    const q = CUR;
    topBar();
    const readings = q.readings || [];
    $("main").innerHTML = `<div class="qz-q" id="qbox">
      <div class="qz-why"><span class="qz-tier ${q.tier}" title="${esc(TIER_NAME[q.tier])}">${TIER_LETTER[q.tier]} · ${esc(TIER_NAME[q.tier])}</span><span>${esc(q.why || "")}</span></div>
      <div class="qz-card qz-sent" id="sent">${sentenceHtml(q)}${whenHtml(q)}</div>
      <div class="qz-row" style="margin-top:10px">
        <button class="qz-btn ghost" type="button" id="xb">${I("plus")}2 שניות לפני</button>
        <button class="qz-btn ghost" type="button" id="xa">${I("plus")}2 שניות אחרי</button></div>
      <div class="qz-answers" role="group" aria-label="מה נאמר?">${readings.map((r, i) => `<button class="qz-ans ${r.text ? "" : "empty"}" type="button" data-r="${i}" ${i >= SHOW_FIRST && readings.length > SHOW_FIRST + 1 ? "hidden" : ""}>
          <span class="n" aria-hidden="true">${i + 1}</span><span class="t"><b>${esc(r.text || "(כלום — המילים לא נאמרו)")}</b><small>${esc(readingLine(r))}</small></span>
          ${r.is_ref ? `<span class="tag ref">בסרגל</span>` : r.is_main ? `<span class="tag ref">בנוסח הראשי</span>` : ""}</button>`).join("")}
        ${readings.length > SHOW_FIRST + 1 ? `<button class="qz-btn ghost" type="button" id="more">${I("plus")}עוד ${readings.length - SHOW_FIRST} נוסחים</button>` : ""}</div>
      <button class="qz-cert" type="button" id="cert" aria-pressed="${!!pref.certain}"><span><b>ודאי</b> <span class="qz-muted qz-small">— שמעתי ואין ספק</span></span><span class="sw" aria-hidden="true"></span></button>
      <div class="qz-row"><button class="qz-btn" type="button" id="typed">${I("edit")}אחר — הקלד</button>
        <button class="qz-btn" type="button" id="unclear">${I("ban")}לא ברור</button>
        <button class="qz-btn" type="button" id="skip">${I("next")}דלג</button></div>
      <div id="typebox"></div></div>`;
    $("main").querySelectorAll("[data-r]").forEach(b => b.onclick = () => answer({ text: readings[+b.dataset.r].text }, b, readings[+b.dataset.r]));
    const more = $("more");
    if (more) more.onclick = () => { $("main").querySelectorAll("[data-r][hidden]").forEach(b => { b.hidden = false; }); more.remove(); };
    $("cert").onclick = e => { pref.certain = !pref.certain; savePref(); e.currentTarget.setAttribute("aria-pressed", String(pref.certain)); };
    $("unclear").onclick = e => answer({ unclear: true }, e.currentTarget);
    $("skip").onclick = () => { SKIPPED.add(q.id); transition(next); };
    $("typed").onclick = openTyping;
    $("xb").onclick = () => { extra.b += 2; play(); };
    $("xa").onclick = () => { extra.a += 2; play(); };
    $("dock").hidden = false;
    paintDock();
    if (!animate) $("qbox").style.animation = "none";
    window.scrollTo({ top: 0 });
    if (pref.auto && unlocked && q.t0 != null) setTimeout(play, 120);
  }
  function openTyping() {
    typing = true;
    const box = $("typebox");
    box.innerHTML = `<div class="qz-type"><label for="typein" class="qz-small qz-muted">מה נאמר במקום המודגש? (רק המקום עצמו)</label>
      <input id="typein" type="text" dir="rtl" autocomplete="off" value="${esc(CUR.place || "")}">
      <div class="qz-row" style="margin-top:0"><button class="qz-btn primary" type="button" id="typesave">${I("check")}שמור</button>
        <button class="qz-btn" type="button" id="typecancel">ביטול</button></div></div>`;
    const inp = $("typein");
    inp.focus(); inp.select();
    $("typesave").onclick = e => { const v = inp.value.trim(); if (!v) { inp.focus(); return; } answer({ typed: v }, e.currentTarget); };
    $("typecancel").onclick = () => { typing = false; box.innerHTML = ""; };
    inp.onkeydown = e => { if (e.key === "Enter") $("typesave").click(); if (e.key === "Escape") $("typecancel").click(); };
  }
  function transition(fn) {
    const box = $("qbox");
    if (!box || matchMedia("(prefers-reduced-motion: reduce)").matches) { fn(); return; }
    box.classList.add("out");
    setTimeout(fn, 170);
  }

  /* ---------------------------------------------------------------- תשובה, שמירה, ביטול */
  function pending() { try { return JSON.parse(localStorage.getItem(PENDING_KEY) || "[]") || []; } catch (e) { return []; } }
  function setPending(list) { try { localStorage.setItem(PENDING_KEY, JSON.stringify(list)); } catch (e) { /* */ } }

  function answer(ans, btn, reading) {
    if (!CUR) return;
    const q = CUR;
    if (btn) { btn.classList.add("hit"); }
    const touched = !navigator.userActivation || navigator.userActivation.hasBeenActive;
    if (navigator.vibrate && touched) { try { navigator.vibrate(12); } catch (e) { /* */ } }
    if (PLAYER) PLAYER.pause();
    const body = { set: SID, item: IID, id: q.id, answer: ans, certain: !!pref.certain && !ans.unclear, session: SESSION,
      dry_run: DRY, old_key: q.old_key || "", names: reading ? reading.names.slice(0, 8) : [],
      ctx: { before: (q.before || []).slice(-2), after: (q.after || []).slice(0, 2) } };   // טז42: ההקשר שהוצג
    const op = { op: "decide", key: "p" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6), body, label: q.place || "", qid: q.id, at: Date.now() };
    setPending(pending().concat([op]));
    ANSWERED.add(q.id); DONE++;
    HISTORY.push({ q, key: op.key, token: null });
    typing = false;
    setTimeout(() => transition(next), 140);
    flush();
  }

  let flushing = false, retryTimer = null;
  async function flush() {
    if (flushing) return;
    flushing = true;
    try {
      for (;;) {
        const list = pending();
        const op = list[0];
        if (!op) break;
        try {
          const res = await api("api/quiz/" + op.op, op.body);
          const h = HISTORY.find(x => x.key === op.key);
          if (h) h.token = res.undo || (res.dry_run ? { dry: true } : null);
          setPending(pending().filter(x => x.key !== op.key));
          if (op.op === "decide" && res.dry_run) toast("מצב ניסיון — לא נשמר", false, 1200);
        } catch (e) {
          if (e.status === 409) {
            setPending(pending().filter(x => x.key !== op.key));
            const h = HISTORY.find(x => x.key === op.key);
            if (h) h.conflict = true;
            const cur = (e.data || {}).current || {};
            toast(`${e.message}${cur.new ? `: "${cur.new}"` : ""}. התשובה שלך לא נשמרה.`, true, 5000);
          } else if (e.status && e.status >= 400 && e.status < 500) {
            setPending(pending().filter(x => x.key !== op.key));
            toast("התשובה לא נשמרה: " + e.message, true, 5000);
          } else {
            clearTimeout(retryTimer); retryTimer = setTimeout(flush, 6000);
            break;                                 // אין חיבור — ננסה שוב לבד
          }
        }
      }
    } finally {
      flushing = false;
      if (DATA) refreshTopCount();
    }
  }
  function refreshTopCount() {
    const el = document.querySelector(".qz-pend"), n = pending().length;
    if (!el && n && CUR) topBar(); else if (el && !n) el.remove(); else if (el) el.textContent = n + " ממתינות";
  }

  async function undoLast() {
    const h = HISTORY.pop();
    if (!h) { toast("אין מה לבטל"); return; }
    const list = pending();
    if (list.some(x => x.key === h.key)) {                 // עוד לא נשלחה — פשוט לא שולחים
      setPending(list.filter(x => x.key !== h.key));
    } else if (h.conflict) {
      /* לא נשמרה ממילא */
    } else if (h.token && !h.token.dry) {
      try { await api("api/quiz/undo", { set: SID, item: IID, undo: h.token, session: SESSION, dry_run: DRY }); }
      catch (e) { HISTORY.push(h); toast(e.status ? e.message : "אין חיבור — אי אפשר לבטל עכשיו", true, 4000); return; }
    } else if (!h.token && !DRY) { HISTORY.push(h); toast("התשובה עוד בדרך — נסה שוב בעוד רגע", true); return; }
    ANSWERED.delete(h.q.id); DONE = Math.max(0, DONE - 1);
    if (CUR && CUR.id !== h.q.id) ORDER.unshift(CUR.id);
    BYID[h.q.id] = BYID[h.q.id] || h.q;
    CUR = h.q;
    toast("התשובה בוטלה");
    show(true);
  }

  async function sync() {
    if (document.hidden || !SID) return;
    try {
      const s = await api(`api/quiz/sync/${enc(SID)}/${enc(IID)}`);
      if (s.sync !== lastSync && !pending().length) { applyQueue(await loadQueue()); if (started && CUR) topBar(); if (started && !CUR) next(); }
    } catch (e) { /* בלי חיבור — ננסה שוב */ }
  }

  /* ---------------------------------------------------------------- השמעה */
  function play() {
    if (!CUR || CUR.t0 == null || !PLAYER) { if (CUR && CUR.t0 == null) toast("אין זמן למקום הזה", true); return; }
    unlockAudio();
    PLAYER.playWindow(Math.max(0, CUR.t0 - extra.b), (CUR.t1 == null ? CUR.t0 + 2 : CUR.t1) + extra.a, { key: CUR.id });
  }
  function buildDock() {
    $("dock").innerHTML = `<div class="qz-dock-in">
      <div class="qz-seek" id="seek" role="slider" aria-label="המקום בהשמעה" tabindex="0"><div class="bar"><i id="fill"></i></div><b id="knob"></b></div>
      <div class="qz-times"><span id="tcur">0:00</span><span id="tend">0:00</span></div>
      <div class="qz-ctrl">
        <button class="qz-ib" type="button" id="undo" aria-label="בטל את התשובה האחרונה">${I("undo")}</button>
        <button class="qz-chip" type="button" id="spd" aria-label="מהירות ההשמעה: להאט או להאיץ" aria-haspopup="dialog">${I("gauge")}<span id="spdl"></span></button>
        <div class="mid"><button class="qz-ib" type="button" id="again" aria-label="השמע שוב מההתחלה">${I("reset")}</button>
          <button class="qz-ib big" type="button" id="pp" aria-label="השמע או עצור">${I("play")}</button>
          <button class="qz-ib" type="button" id="loop" aria-label="חזרה בלי סוף על המקום" aria-pressed="false">${I("undo")}</button></div>
        <button class="qz-ib" type="button" id="aset" aria-label="עוצמת הקול: להגביר או להנמיך" aria-haspopup="dialog">${I("volume")}</button></div></div>`;
    $("undo").onclick = undoLast;
    $("again").onclick = play;
    $("pp").onclick = () => { unlockAudio(); if (!PLAYER.win()) play(); else PLAYER.toggle(); };
    $("loop").onclick = () => { if (!CUR) return; const on = !PLAYER.isLooping(CUR.id); PLAYER.loopKey(on ? CUR.id : null); paintDock(); if (on && !PLAYER.playing()) play(); };
    /* 09.12.2026: כל סמל פותח חלונית קטנה מעל הפקדים — מחוון, כפתורי פחות ויותר, וערכים מוכנים.
       קודם כפתור המהירות רק החליף בין 0.8 לרגיל, והעוצמה הייתה רק בתוך חלון ההגדרות הגדול. */
    $("aset").onclick = () => openDrop("vol");
    $("spd").onclick = () => openDrop("spd");
    const seek = $("seek");
    let drag = false;
    const frac = e => { const r = seek.getBoundingClientRect(); return Math.max(0, Math.min(1, (r.right - e.clientX) / r.width)); };   // מימין לשמאל
    const tAt = f => { const w = PLAYER.win(); return w ? w[0] + f * (w[1] - w[0]) : 0; };
    seek.addEventListener("pointerdown", e => { if (!PLAYER.win()) return; drag = true; seek.setPointerCapture(e.pointerId); paintDock(tAt(frac(e))); });
    seek.addEventListener("pointermove", e => { if (drag) paintDock(tAt(frac(e))); });
    seek.addEventListener("pointerup", e => { if (!drag) return; drag = false; PLAYER.seekInWindow(tAt(frac(e))); if (!PLAYER.playing()) PLAYER.toggle(); });
    seek.addEventListener("pointercancel", () => { drag = false; paintDock(); });
    seek.addEventListener("keydown", e => {
      const w = PLAYER.win(); if (!w) return;
      const d = e.key === "ArrowLeft" ? 1 : e.key === "ArrowRight" ? -1 : 0;
      if (d) { e.preventDefault(); PLAYER.seekInWindow(Math.min(w[1], Math.max(w[0], PLAYER.audio.currentTime + d))); }
    });
  }
  function paintDock(t) {
    if (!PLAYER || !$("pp")) return;
    const a = PLAYER.audio, w = PLAYER.win();
    const now = typeof t === "number" ? t : a.currentTime;
    const f = w ? Math.max(0, Math.min(1, (now - w[0]) / Math.max(0.01, w[1] - w[0]))) : 0;
    $("fill").style.width = (f * 100) + "%";
    $("knob").style.insetInlineStart = (f * 100) + "%";
    $("tcur").textContent = mmss(now);
    $("tend").textContent = w ? mmss(w[1]) : (CUR ? mmss(CUR.t1) : "0:00");
    $("pp").innerHTML = I(PLAYER.playing() ? "pause" : "play");
    $("spdl").textContent = "×" + (Math.round(PLAYER.rate() * 100) / 100);
    $("spd").classList.toggle("on", PLAYER.rate() !== 1);
    const pst = PLAYER.ctx();
    $("aset").classList.toggle("on", pst.boost !== 1 || !!pst.clarity);
    const looping = CUR && PLAYER.isLooping(CUR.id);
    $("loop").setAttribute("aria-pressed", String(!!looping));
    $("undo").disabled = !HISTORY.length;
  }

  /* ---------------------------------------------------------------- חלונית מהירות וחלונית עוצמה (מעל הפקדים) */
  let dropKind = null;
  function closeDrop() { const d = $("qzdrop"); if (d) d.hidden = true; dropKind = null; }
  function paintDrop(keepSlider) {
    const d = $("qzdrop"); if (!d || !dropKind) return;
    const st = PLAYER.ctx(), spd = dropKind === "spd";
    const label = spd ? "×" + st.rate.toFixed(2) : (st.boost === 1 ? "רגיל" : "×" + st.boost);
    if (keepSlider && d.querySelector("input[type=range]")) {            // בזמן גרירה: רק המספר והכפתורים, בלי לבנות מחדש
      d.querySelector(".qz-slide b").textContent = label;
      d.querySelectorAll("[data-v]").forEach(b => b.setAttribute("aria-pressed", String(+b.dataset.v === (spd ? st.rate : st.boost))));
      return;
    }
    const list = spd ? SPEEDS : BOOSTS, cur = spd ? st.rate : st.boost;
    d.innerHTML = `<h2>${I(spd ? "gauge" : "volume")}${spd ? "מהירות ההשמעה" : "עוצמת הקול"}</h2>
      <div class="qz-slide"><button type="button" data-d="-1" aria-label="${spd ? "לאט יותר" : "להנמיך"}">−</button>
        <input type="range" aria-label="${spd ? "מהירות" : "עוצמה"}" min="${spd ? 0.4 : 0.25}" max="${spd ? 1.6 : 8}" step="${spd ? 0.05 : 0.25}" value="${cur}">
        <button type="button" data-d="1" aria-label="${spd ? "מהר יותר" : "להגביר"}">+</button><b>${label}</b></div>
      <div class="qz-chips">${list.map(v => `<button type="button" data-v="${v}" aria-pressed="${v === cur}">${v === 1 ? "רגיל" : "×" + v}</button>`).join("")}</div>
      ${spd ? "" : `<div class="qz-chips" style="margin-top:8px"><button type="button" data-clarity aria-pressed="${!!st.clarity}">הבהרת דיבור</button></div>`}`;
  }
  function openDrop(kind) {
    if (!PLAYER) return;
    let d = $("qzdrop");
    if (!d) {
      d = document.createElement("section"); d.id = "qzdrop"; d.className = "qz-drop"; d.setAttribute("role", "dialog"); d.hidden = true;
      document.body.appendChild(d);
      const set = (v, sliding) => { if (dropKind === "spd") PLAYER.setRate(v); else PLAYER.setBoost(v); paintDrop(sliding); paintDock(); };
      d.addEventListener("input", e => { if (e.target.type === "range") set(+e.target.value, true); });
      d.addEventListener("click", e => {
        const t = e.target.closest("button"); if (!t) return;
        const st = PLAYER.ctx();
        if (t.dataset.v) set(+t.dataset.v);
        else if (t.hasAttribute("data-clarity")) { PLAYER.setClarity(!st.clarity); paintDrop(); paintDock(); }
        else if (t.dataset.d) {
          const up = +t.dataset.d > 0;
          if (dropKind === "spd") set(st.rate + (up ? 0.05 : -0.05));
          else set(st.boost + (up ? (st.boost < 1 ? 0.25 : 0.5) : -(st.boost <= 1 ? 0.25 : 0.5)));
        }
      });
      document.addEventListener("pointerdown", e => { if (dropKind && !e.target.closest("#qzdrop") && !e.target.closest("#spd") && !e.target.closest("#aset")) closeDrop(); }, true);
      document.addEventListener("keydown", e => { if (e.key === "Escape" && dropKind) closeDrop(); });
    }
    if (dropKind === kind) { closeDrop(); return; }
    dropKind = kind; paintDrop();
    d.hidden = false;
    d.style.bottom = (window.innerHeight - $("dock").getBoundingClientRect().top + 8) + "px";
  }

  /* ---------------------------------------------------------------- חלונית תחתונה */
  function openSheet(kind) {
    const sheet = $("sheet"), back = $("sheetback");
    function paint() {
      const st = PLAYER ? PLAYER.ctx() : null, look = U.getLook(), pal = U.resolvedPalette();
      const chips = (list, cur, attr) => `<div class="qz-chips">${list.map(([v, t]) => `<button type="button" ${attr}="${v}" aria-pressed="${v === cur}">${t}</button>`).join("")}</div>`;
      const step = (id, label, val) => `<div class="qz-step"><span>${label}</span><button type="button" data-step="${id}" data-d="-1" aria-label="פחות">−</button><b>${val}</b><button type="button" data-step="${id}" data-d="1" aria-label="יותר">+</button></div>`;
      const audio = st ? `<h2 id="sheettitle">${I("volume")}השמעה</h2>
        <h3>מהירות</h3>${chips(SPEEDS.map(r => [r, r === 1 ? "רגיל" : "×" + r]), st.rate, "data-rate")}
        <h3>עוצמה</h3>${chips(BOOSTS.map(b => [b, b === 1 ? "רגיל" : "×" + b]), st.boost, "data-boost")}
        <div class="qz-chips" style="margin-top:8px"><button type="button" data-clarity aria-pressed="${!!st.clarity}">הבהרת דיבור</button></div>
        <p class="qz-muted qz-small" style="margin:6px 0 0">מסנן רחש נמוך ומגביר את החלקים השקטים.</p>
        <h3>כמה להשמיע מסביב למקום</h3>${step("audioB", "שניות לפני", st.audioB.toFixed(1))}${step("audioA", "שניות אחרי", st.audioA.toFixed(1))}
        <h3>חזרה על כל מקום</h3>${chips(REPEATS, st.repeat, "data-repeat")}
        <h3>הקשר בטקסט</h3>${step("textB", "מילים לפני", st.textB)}${step("textA", "מילים אחרי", st.textA)}
        <h3>כל שאלה</h3><div class="qz-chips"><button type="button" data-auto aria-pressed="${!!pref.auto}">השמעה אוטומטית</button></div>` : "";
      const lookHtml = `<h2 ${st ? "" : 'id="sheettitle"'}>${I("theme")}מראה</h2>
        <div class="qz-chips">${THEMES.map(([k, n, c]) => `<button type="button" data-theme="${k}" aria-pressed="${pal === k}"><span class="qz-swatch" style="background:${c}"></span>${n}</button>`).join("")}</div>
        ${step("size", "גודל הטקסט", look.size)}`;
      sheet.innerHTML = `<div class="qz-sheet-in"><div class="grab" aria-hidden="true"></div>${kind === "audio" ? audio + lookHtml : lookHtml}
        <button class="qz-btn primary" type="button" id="sheetclose" style="width:100%;margin-top:18px">סגור</button></div>`;
      $("sheetclose").onclick = close;
    }
    function close() { sheet.hidden = true; back.hidden = true; const b = $("setbtn") || $("lookbtn"); if (b) b.focus(); }
    sheet.onclick = e => {
      const t = e.target.closest("button"); if (!t) return;
      if (t.dataset.rate) PLAYER.setRate(+t.dataset.rate);
      else if (t.dataset.boost) PLAYER.setBoost(+t.dataset.boost);
      else if (t.hasAttribute("data-clarity")) PLAYER.setClarity(!PLAYER.ctx().clarity);
      else if (t.dataset.repeat != null && t.hasAttribute("data-repeat")) PLAYER.setRepeat(+t.dataset.repeat);
      else if (t.hasAttribute("data-auto")) { pref.auto = !pref.auto; savePref(); }
      else if (t.dataset.theme) U.setLook({ palette: t.dataset.theme });
      else if (t.dataset.step) {
        const k = t.dataset.step, d = +t.dataset.d;
        if (k === "size") U.setLook({ size: Math.max(14, Math.min(34, U.getLook().size + d * 2)) });
        else { const st = PLAYER.ctx(); PLAYER.setCtx({ linked: false, [k]: k.startsWith("audio") ? Math.round((st[k] + d * 0.5) * 10) / 10 : st[k] + d }); }
      } else return;
      paint(); paintDock();
    };
    back.onclick = close;
    sheet.onkeydown = e => { if (e.key === "Escape") close(); };
    paint();
    sheet.hidden = false; back.hidden = false;
    sheet.tabIndex = -1; sheet.scrollTop = 0;
    sheet.focus({ preventScroll: true });            // מתחילים מראש החלונית (לא קופצים לכפתור "סגור" שבסוף)
  }

  /* ---------------------------------------------------------------- מקלדת (כשפותחים במחשב) */
  function onKey(e) {
    if (e.target.closest("input,textarea") || !$("sheet").hidden || !CUR) return;
    if ((e.ctrlKey || e.metaKey) && !e.altKey) {                 // Ctrl+Z מבטל את התשובה האחרונה — לפי המקש הפיזי, גם במקלדת עברית
      if (e.code === "KeyZ" && !e.shiftKey) { e.preventDefault(); undoLast(); }
      return;
    }
    if (e.key === " ") { e.preventDefault(); $("pp").click(); }
    else if (/^[1-9]$/.test(e.key)) { const b = document.querySelector(`[data-r="${+e.key - 1}"]`); if (b) b.click(); }
    else if (e.key === "u" || e.key === "ו") undoLast();
    else if (e.key === "r" || e.key === "ר") play();
  }

  (SID ? item() : home()).catch(e => {
    $("main").innerHTML = `<div class="qz-card"><b>${I("warn")} ${esc(e.message || e)}</b>
      <p class="qz-muted qz-small">אם זה מהטלפון: המחשב צריך להיות דלוק, והטלפון מחובר לרשת הפרטית.</p></div>`;
  });
})();
