/* ======================================================================
   דף ההקלטה של מרכז הבדיקות (08.12.2026): /lab/item/<מבחן>/<הקלטה>/

   לשוניות (09.12.2026, לפי סדר התועלת): דירוג (ברירת מחדל) · השוואה לפי בחירה · תור בדיקה · הכרעות על הסרגל ·
   שמיעה והכרעה (דף השמיעה עצמו, בתוך הלשונית) · הוספת נוסח · פרטים. הלשונית בכתובת (#שם), והאחרונה נזכרת לכל הקלטה.
   מהירות: שלוש הבקשות (פרטים, לוח, נתוני ההשוואה) יוצאות יחד כבר בטעינת הקובץ; הכותרת מצוירת מיד מסרגל הצד,
   וכל לשונית מציגה שלד עד שהנתונים שלה מגיעים.
   החלקים של ההשוואה החיצונית ותיקוני הסרגל הועברו מהדף הישן (scripts/external_compare_server.py,
   פתחה 3125) כמעט מילה במילה — אותן פעולות, אותם קיצורי מקשים — ופונים לאותן פונקציות בשרת דרך
   /lab/api/ext/... (scripts/lab/ext_api.py). הלוח: /lab/api/board/... (external_compare.board).
   ?dry=1 בסוף הכתובת: ניסיון בלבד — לא נשמר ולא נרשם ביומן.
   ====================================================================== */
(function () {
  "use strict";
  const { esc, pct, num, enc } = Lab;
  const parts = location.pathname.split("/").filter(Boolean).map(decodeURIComponent);
  const SID = parts[2], IID = parts[3];
  const API = "/lab/api/ext/";
  const AUDIO = `/lab/audio/${enc(SID)}/${enc(IID)}`;
  const ICMAP = { head: "ear", down: "download", up: "upload", back: "next" };
  const I = n => Lab.icon(ICMAP[n] || n);
  const KIND = { "external-now": "השירות שהגשת", "ours": "שלנו", "external-before": "שירות חיצוני שנמדד בעבר", "external-submitted": "הגשה קודמת" };
  const DRY = new URLSearchParams(location.search).get("dry") === "1";
  const main = document.getElementById("main");
  const api = (path, body) => Lab.api(path, body);
  let META = null, SHOW_TAB = null, BOARD_DIRTY = true;

  /* ---------- כל הבקשות יוצאות יחד, מיד ---------- */
  const quiet = p => { p.catch(() => {}); return p; };
  const PRE = {
    meta: quiet(api(`/lab/api/item/${enc(SID)}/${enc(IID)}`)),
    board: quiet(api(`/lab/api/board/${enc(SID)}/${enc(IID)}`)),
    ext: null,
  };

  /* =================================================================== מבנה הדף */
  function crumbsFor(setTitle, title) {
    Lab.setCrumbs([["מבחנים", "/lab/sets/"], [setTitle || "", `/lab/sets/${enc(SID)}/`], [title || ""]]);
  }
  /** כותרת ושלד — מיד, מתוך סרגל הצד (העותק השמור), עוד לפני שהנתונים מגיעים */
  function paintSkeleton() {
    const n = Lab.navItem(SID, IID) || {};
    crumbsFor(n.set_title, n.title);
    main.innerHTML = `<div class="xc"><div class="lab-ihead"><div class="lab-grow"><h1>${n.title ? esc(n.title) : `<span class="lab-skel" style="width:260px;height:22px"></span>`}</h1>
      <div class="lab-ichips"><span class="lab-ichip"><span class="lab-skel"></span></span><span class="lab-ichip"><span class="lab-skel"></span></span></div></div></div>
      <div class="lab-itabs"></div>${Lab.skeleton("table", 6)}</div>`;
  }
  async function start() {
    paintSkeleton();
    META = await PRE.meta;
    if (META.has_page) PRE.ext = quiet(api(`${API}item?set=${enc(SID)}&item=${enc(IID)}`));
    document.title = "מרכז הבדיקות · " + META.title;
    crumbsFor(META.set_title, META.title);
    const tabs = META.has_page
      ? [["rank", "chart", "דירוג"], ["multi", "layers", "השוואה לפי בחירה"],
         ...(QUEUE_SETS.includes(SID) ? [["queue", "list", "תור בדיקה"]] : []),
         ["decide", "scale", "הכרעות על הסרגל"], ...((META.listen || []).length ? [["listen", "ear", "שמיעה והכרעה"]] : []),
         ["add", "upload", "הוספת נוסח"], ["details", "info", "פרטים"]]
      : [["rank", "chart", "דירוג"], ["details", "info", "פרטים"]];
    main.innerHTML = `<div class="xc">
      ${DRY ? `<div class="dry">מצב ניסיון: ההשוואות וההחלטות בדף הזה לא יישמרו ולא יירשמו ביומן.</div>` : ""}
      <div class="lab-ihead"><div class="lab-grow"><h1>${esc(META.title)}</h1>
        <div class="lab-ichips" id="ichips">${chipsHtml()}</div></div></div>
      <nav class="lab-itabs" role="tablist" aria-label="חלקי דף ההקלטה">${tabs.map(([k, ic, t]) =>
        `<button class="lab-tab" role="tab" type="button" id="t-${k}" data-tab="${k}" aria-controls="p-${k}" aria-selected="false">${Lab.icon(ic)}${t}</button>`).join("")}</nav>
      ${META.has_page && META.audio ? `<div class="lab-pbar-host" id="pbarhost"></div>` : ""}
      ${tabs.map(([k]) => `<section role="tabpanel" id="p-${k}" aria-labelledby="t-${k}" hidden></section>`).join("")}</div>`;
    Lab.actions.innerHTML = `${META.has_page ? `<span class="lab-row" id="undoredo"><span id="savestate" class="lab-muted lab-small" aria-live="polite"></span>
        <button class="lab-ibtn" type="button" id="undobtn" title="בטל (Ctrl+Z)" aria-label="בטל את ההכרעה האחרונה (Ctrl+Z)" disabled>${Lab.icon("undo")}</button>
        <button class="lab-ibtn" type="button" id="redobtn" title="בצע שוב (Ctrl+Y)" aria-label="בצע שוב (Ctrl+Y)" disabled><span class="flipx">${Lab.icon("undo")}</span></button></span>` : ""}
      ${META.audio ? `<a class="lab-pill" href="${AUDIO}?download=1">${I("download")}הורדת השמע</a>` : ""}`;
    if (META.has_page) {
      ["decide", "add", "multi"].forEach(k => { const p = document.getElementById("p-" + k); if (p) p.innerHTML = Lab.skeleton("lines", 8); });
      renderListen();
      if (META.audio) {
        PLAYER = LabPlayer.create({ src: AUDIO, mount: document.getElementById("pbarhost") });
        ["play", "pause", "ended", "timeupdate", "seeked"].forEach(evn => PLAYER.audio.addEventListener(evn, () => { if (!miniDrag) paintMini(); }));
        PLAYER.onChange(() => { if (ITEM) rerenderAll(); });
      }
    }
    document.getElementById("p-rank").innerHTML = Lab.skeleton("table", 8);
    renderDetails();
    const xc = main.querySelector(".xc");
    SHOW_TAB = Lab.tabs(main, key => {
      xc.dataset.tab = key;
      if (key === "rank" && BOARD_DIRTY) loadBoard();
      if (key === "queue") loadQueueTab();
      if (key === "listen") showListen(); else pauseListen();
      if (VIEWMODE === "focus") ensureFocus();
    }, { remember: SID + "/" + IID, fallback: "rank", noRestore: ["listen"] });
    if (!BOARD) loadBoard();                         // גם כשנפתחה לשונית אחרת — לתוויות שבראש הדף
    if (META.has_page) {
      itemExt().catch(e => ["decide", "add", "multi"].forEach(k => { const p = document.getElementById("p-" + k);
        if (p) p.innerHTML = `<div class="lab-note warn">${Lab.icon("warn")}<div>${esc(e.message)}</div></div>`; }));
      startSync();
    }
  }

  /* ---------- התוויות בראש הדף: שיא, שמיעה, גרסת הסרגל, חפיפה ---------- */
  function chipsHtml() {
    const out = [];
    const b = BOARD;
    if (b) {
      const h = b.holders["מנוע + תיקון"] || b.holders["מנוע לבדו"];
      const tr = b.holders["מנוע + תיקון"] ? "מנוע + תיקון" : "מנוע לבדו";
      out.push(h ? `<span class="lab-ichip rec" title="${esc(h.name)}">${Lab.icon("trophy")}השיא (${esc(tr)}) <b>${pct(h.percent)}</b></span>`
        : `<span class="lab-ichip">${Lab.icon("trophy")}אין עדיין שיא</span>`);
    } else out.push(`<span class="lab-ichip"><span class="lab-skel"></span></span>`);
    const L = (META.listen || []).reduce((a, p) => [a[0] + p.decided, a[1] + p.total], [0, 0]);
    if (L[1]) out.push(`<span class="lab-ichip">${Lab.icon("ear")}הוכרעו בשמיעה <b>${num(L[0])}/${num(L[1])}</b></span>`);
    if (b && b.source === "live") out.push(`<span class="lab-ichip">${Lab.icon("scale")}גרסת הסרגל <b>${num(b.ruler.version)}</b></span>`);
    else if (b && b.ruler && b.ruler.version) out.push(`<span class="lab-ichip">${Lab.icon("scale")}הטקסט הנכון <b class="lab-ltr">${esc(b.ruler.version)}</b></span>`);
    if (META.overlap) out.push(`<span class="lab-ichip warn" title="${esc(META.overlap_why || "")}">${Lab.icon("warn")}בסיכון לחפיפה</span>`);
    else if (META.overlap === false) out.push(`<span class="lab-ichip" title="${esc(META.overlap_why || "")}">${Lab.icon("shield")}נקי מחפיפה</span>`);
    out.push(`<span class="lab-ichip">${esc(META.set_title)}</span>`);
    return out.join("");
  }
  function paintChips() { const el = document.getElementById("ichips"); if (el) el.innerHTML = chipsHtml(); }

  /* =================================================================== תור בדיקה (09.12.2026)
     המקומות לפי חשד — אותו תור שהבדיקה בטלפון עוברת עליו (/lab/quiz/). ההכרעות נשמרות באותם קבצים. */
  const QUEUE_SETS = ["zilberman", "shapira", "clean-gemara", "daf-yomi"];
  const TIER_HE = { a: "חשד חזק", b: "עוד לא הוכרע בשמיעה", c: "חשד חלש" };
  async function loadQueueTab() {
    const box = document.getElementById("p-queue");
    if (!box) return;
    if (!box.dataset.loaded) box.innerHTML = `<div class="lab-card lab-muted">סופר את התור…</div>`;
    try {
      const q = await api(`/lab/api/queue/${enc(SID)}/${enc(IID)}?limit=40`);
      box.dataset.loaded = "1";
      const c = q.counts || {};
      const quiz = `/lab/quiz/${enc(SID)}/${enc(IID)}/${DRY ? "?dry=1" : ""}`;
      box.innerHTML = `<div class="lab-card"><div class="lab-head"><div class="lab-grow"><h3 style="margin:0">${Lab.icon("list")}תור בדיקה — מהחשוד ביותר</h3>
          <div class="lab-muted lab-small">המקומות שבהם הכי סביר שהסרגל טועה. שאלה אחת בכל פעם, עם השמעה וכפתורים גדולים — גם בטלפון.
          הכרעה על מקום בסרגל נשמרת בקובץ התיקונים; הכרעה על מקום שעוד לא הוכרע בשמיעה — בדף השמיעה עצמו. מקום שכבר הוכרע לא מופיע.</div></div>
          <a class="lab-pill primary" href="${quiz}">${Lab.icon("play")}התחל</a></div>
        <div class="lab-cards" style="grid-template-columns:repeat(auto-fit,minmax(170px,1fr));margin-top:12px">
          ${["a", "b", "c"].map(t => `<div class="lab-card"><div class="lab-muted lab-small">${TIER_HE[t]}</div><div class="lab-stat">${num(c[t] || 0)}</div></div>`).join("")}</div>
        <p class="lab-muted lab-small">חשד חזק: שני שירותים חיצוניים או יותר, ממשפחות שונות (${esc((q.families || []).join(", "))}), כתבו אותו דבר — ושונה מהסרגל.
          ${q.stats ? `לא נכנסו: ${num(q.stats.spelling)} הבדלי כתיב בלבד, ${num(q.stats.excluded)} מקומות שכבר הוכרעו.` : ""}</p></div>
        ${q.items.length ? `<ol class="lab-list" style="margin-top:12px">${q.items.map(x => `<li><div class="lab-head" style="margin:0"><div class="lab-grow">
            ${Lab.badge(x.tier === "a" ? "record" : x.tier === "b" ? "sure" : "noise", TIER_HE[x.tier])}
            <b class="lab-read" style="font-size:calc(var(--optsize) - 1px)"> ${esc(x.place || "")}</b>
            <span class="lab-muted lab-small"> · ${x.t0 != null ? mm(x.t0) : ""}</span>
            <div class="lab-muted lab-small">${esc(x.why || "")}</div>
            <div class="lab-small" style="margin-top:4px">${(x.readings || []).slice(0, 5).map(r => `<span class="lab-badge kind">${esc(r.text || "(כלום)")} · ${num(r.count)}</span>`).join(" ")}</div></div>
            ${x.t0 != null && PLAYER ? `<button class="lab-ibtn" type="button" data-qplay="${x.t0}" data-qend="${x.t1}" aria-label="השמע">${Lab.icon("play")}</button>` : ""}</div></li>`).join("")}</ol>`
          : `<p class="lab-empty">אין כרגע מקומות בתור.</p>`}`;
      box.querySelectorAll("[data-qplay]").forEach(b => b.onclick = () => PLAYER.playWindow(+b.dataset.qplay, +b.dataset.qend, { key: "q" + b.dataset.qplay }));
    } catch (e) { box.innerHTML = `<div class="lab-note warn">${Lab.icon("warn")}<div>${esc(e.message)}</div></div>`; }
  }
  const mm = t => Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");

  /* ---------- סנכרון: תשובות מהטלפון (או מחלון אחר) מופיעות כאן לבד ----------
     כל כמה שניות, וכשחוזרים לחלון: סימן קטן מהשרת (גרסת התיקונים, אורך היומן, שמירת דף השמיעה).
     כשהוא משתנה ואין כאן שמירה באמצע — ההכרעות, היומן והתור נמשכים מחדש. */
  let SYNC = null;
  function startSync() {
    const tick = async () => {
      if (document.hidden) return;
      try {
        const s = await api(`/lab/api/quiz/sync/${enc(SID)}/${enc(IID)}`);
        if (SYNC !== null && s.sync !== SYNC && !PENDING.length) await pullFromServer();
        SYNC = s.sync;
      } catch (e) { /* ננסה שוב */ }
    };
    tick();
    setInterval(tick, 8000);
    window.addEventListener("focus", tick);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) tick(); });
  }
  async function pullFromServer() {
    if (!ITEM) return;
    const r = await api(`${API}ref?set=${enc(ITEM.set)}&item=${enc(ITEM.item)}`);
    SERVER_CORR = r.corrections || [];
    REF = { ...REF, ...r };
    recompute(); rerenderAll(); refreshButtons(); loadLog();
    BOARD_DIRTY = true;
    const rank = document.getElementById("p-rank");
    if (rank && !rank.hidden) loadBoard();
    const qp = document.getElementById("p-queue");
    if (qp && !qp.hidden) loadQueueTab();
    try { META = { ...META, listen: (await api(`/lab/api/item/${enc(SID)}/${enc(IID)}`)).listen }; paintChips(); listenInfo(); } catch (e) { /* לא חיוני */ }
    saveState("עודכן מהבדיקה בטלפון / מחלון אחר");
  }

  /* =================================================================== שמיעה והכרעה
     דף השמיעה עצמו, בתוך הלשונית (מסגרת בגובה המסך). נטען רק בפעם הראשונה שפותחים את הלשונית.
     ההכרעות שם נשמרות במחשב מעצמן, והסנכרון של הדף הזה מושך אותן לכאן תוך כמה שניות. */
  let LISTEN_AT = 0;
  function renderListen() {
    const box = document.getElementById("p-listen");
    if (!box) return;
    const rows = META.listen || [];
    box.innerHTML = `<div class="lab-listen-bar">
        ${rows.length > 1 ? `<span class="lab-seg" role="group" aria-label="דף שמיעה">${rows.map((p, i) =>
          `<button type="button" data-lpage="${i}" aria-pressed="${i === LISTEN_AT}">${esc(p.title)}</button>`).join("")}</span>` : ""}
        <div class="lab-grow" id="listeninfo"></div>
        <a class="lab-pill sm" id="listennew" href="${esc(rows[LISTEN_AT].url)}" target="_blank" rel="noopener">${Lab.icon("external")}פתיחה בלשונית חדשה</a></div>
      <iframe class="lab-listen-frame" id="listenframe" title="דף השמיעה" loading="lazy"></iframe>`;
    box.querySelectorAll("[data-lpage]").forEach(b => b.onclick = () => { LISTEN_AT = +b.dataset.lpage; renderListen(); showListen(); });
    listenInfo();
  }
  function listenInfo() {
    const el = document.getElementById("listeninfo"), p = (META.listen || [])[LISTEN_AT];
    if (!el || !p) return;
    el.innerHTML = `<div class="lab-row" style="gap:12px"><b>${esc(p.title)}</b><span class="lab-muted lab-small">${num(p.decided)} מתוך ${num(p.total)} מקומות הוכרעו${p.unclear ? ` · ${num(p.unclear)} לא ברורים` : ""}</span>
      <span style="width:160px">${Lab.progress(p.decided, p.total, "הכרעות בשמיעה")}</span></div>`;
  }
  /** יוצאים מהלשונית — ההשמעה בדף השמיעה נעצרת (אותו אתר, אז אפשר לגשת לנגן שבתוך המסגרת) */
  function pauseListen() {
    const f = document.getElementById("listenframe");
    try { if (f && f.contentDocument) f.contentDocument.querySelectorAll("audio, video").forEach(a => a.pause()); } catch (e) { /* */ }
  }
  function showListen() {
    const f = document.getElementById("listenframe"), p = (META.listen || [])[LISTEN_AT];
    if (f && p && f.dataset.src !== p.url) { f.dataset.src = p.url; f.src = p.url; }
  }
  /* 09.12.2026: Ctrl+Z / Ctrl+Y כשהסמן מחוץ לדף השמיעה המשובץ (למשל אחרי לחיצה על לשונית) — מעבירים אליו.
     בלי זה המקשים לא הגיעו לדף השמיעה, והביטול "לא עבד". לפי המקש הפיזי, ולכן גם במקלדת עברית. */
  document.addEventListener("keydown", e => {
    const f = document.getElementById("listenframe");
    if (!f || !f.offsetParent || !(e.ctrlKey || e.metaKey) || e.altKey) return;
    if (e.target.closest && e.target.closest("input,textarea,select,[contenteditable]")) return;
    const z = e.code === "KeyZ", y = e.code === "KeyY";
    if (!z && !y) return;
    let w = null; try { w = f.contentWindow; } catch (err) { w = null; }
    if (!w || typeof w.undo !== "function" || typeof w.redo !== "function") return;
    e.preventDefault(); e.stopImmediatePropagation();        // רק דף השמיעה — לא גם הביטול של "הכרעות על הסרגל"
    if (y || e.shiftKey) w.redo(); else w.undo();
  });

  /* =================================================================== דירוג */
  const CAT_ORDER = ["ours", "correction", "prompt-lab", "external-before", "external-submitted"];
  let BOARD = null, BOARD_FILTER = "all", BOARD_OVERLAP = true;
  let BOARD_LOADING = null;
  function loadBoard() {
    if (!BOARD_LOADING) BOARD_LOADING = loadBoardNow().finally(() => { BOARD_LOADING = null; });
    return BOARD_LOADING;
  }
  async function loadBoardNow() {
    const box = document.getElementById("p-rank");
    if (!BOARD) box.innerHTML = Lab.skeleton("table", 8);
    try {
      const first = PRE.board; PRE.board = null;
      BOARD = await (first || api(`/lab/api/board/${enc(SID)}/${enc(IID)}`)); BOARD_DIRTY = false; renderBoard(); paintChips();
    } catch (e) { box.innerHTML = `<div class="lab-note warn">${Lab.icon("warn")}<div>${esc(e.message)}</div></div>`; }
  }
  function recordCard(track, h) {
    return `<div class="lab-card is-record"><h3>${Lab.icon("trophy")}השיא · ${esc(track)}</h3>
      ${h ? `<div class="lab-stat">${pct(h.percent)} <small>${num(h.correct)} מתוך ${num(BOARD.words)}</small></div>
        <div class="lab-sub">${esc(h.name)}</div>` : `<div class="lab-sub">אין עדיין מדידה שנספרת לשיא במסלול הזה.</div>`}</div>`;
  }
  function renderBoard() {
    const b = BOARD, box = document.getElementById("p-rank");
    const cats = CAT_ORDER.filter(c => b.rows.some(r => r.category === c));
    const rows = b.rows.filter(r => (BOARD_FILTER === "all" || r.category === BOARD_FILTER) && (BOARD_OVERLAP || !r.overlap));
    const max = rows.length;
    const ruler = b.source === "live"
      ? `גרסת הסרגל: <b>${num(b.ruler.version)}</b> · ${num((b.ruler.counts || {}).total || 0)} החלטות על הסרגל (${num((b.ruler.counts || {}).certain || 0)} ודאיים, ${num((b.ruler.counts || {}).likely || 0)} סבירים)`
      : `הטקסט הנכון: גרסה <span class="lab-ltr">${esc(b.ruler.version || "")}</span> · הנתונים מהמאגר של מרכז הבדיקות`;
    box.innerHTML = `<div class="lab-cards">${["מנוע לבדו", "מנוע + תיקון"].map(t => recordCard(t, b.holders[t])).join("")}
        <div class="lab-card"><h3>${Lab.icon("scale")}הסרגל</h3><div class="lab-sub">${ruler}</div>
          <div class="lab-sub" style="margin-top:6px">כל הנוסחים נספרים מול אותו סרגל. "שיא" לפי כלל השופט: מדידה שעלתה רק בתוך הרעש אינה מחליפה את השיא.
          נוסח בסיכון לחפיפה מוצג, אבל אינו נכנס לשיא.</div></div></div>
      <h2 class="lab-h2">${Lab.icon("list")}כל הנוסחים, מהטוב לחלש <span class="lab-muted lab-small">(${num(max)} מתוך ${num(b.rows.length)})</span></h2>
      <div class="lab-filters"><div class="lab-chips" role="group" aria-label="סינון לפי מקור">
        <button type="button" data-cat="all" aria-pressed="${BOARD_FILTER === "all"}">הכול</button>
        ${cats.map(c => `<button type="button" data-cat="${c}" aria-pressed="${BOARD_FILTER === c}">${esc(b.rows.find(r => r.category === c).category_he)}</button>`).join("")}</div>
        <label class="lab-check" style="flex-direction:row"><input type="checkbox" id="bov" ${BOARD_OVERLAP ? "checked" : ""}>להציג גם נוסחים בסיכון לחפיפה</label></div>
      <div class="lab-tablewrap"><table class="lab-table"><thead><tr><th>מקום</th><th>נוסח</th><th>מקור</th><th>מסלול</th>
        <th class="num">נכונות</th><th class="num">אחוז הצלחה</th><th>מול השיא</th></tr></thead><tbody>
        ${rows.map((r, i) => `<tr class="${r.is_record ? "is-record" : ""} ${r.overlap ? "is-overlap" : ""}"><td class="rank">${i + 1}</td>
          <td><span class="lab-name">${esc(r.name)}</span> ${r.is_record ? Lab.badge("record") : ""} ${r.overlap ? Lab.badge("overlap") : ""}</td>
          <td>${esc(r.category_he)}</td><td class="lab-muted">${esc(r.track || "")}</td>
          <td class="num">${num(r.correct)} מתוך ${num(r.words)}</td>
          <td class="num"><b>${pct(r.percent)}</b><span class="lab-bar"><i style="width:${Math.max(0, Math.min(100, r.percent || 0))}%"></i></span></td>
          <td>${r.is_record ? "" : Lab.verdictBadge(r.verdict)}${r.delta != null ? ` <span class="lab-muted lab-small"><span class="lab-delta">${r.delta > 0 ? "+" : ""}${num(r.delta)}</span>, רעש ${num(r.noise)}</span>` : ""}</td></tr>`).join("")
        || `<tr><td colspan="7" class="lab-empty">אין נוסחים בסינון הזה.</td></tr>`}</tbody></table></div>
      ${(b.registry || []).length ? `<details class="lab-more" style="margin-top:14px"><summary>הרשומות של ההקלטה במאגר של מרכז הבדיקות (${num(b.registry.length)}) — כל אחת עם הפסיקה מול השיא שהיה בזמן הרישום</summary>
        <div class="lab-tablewrap" style="margin-top:8px"><table class="lab-table"><thead><tr><th>מתי</th><th>מועמד</th><th>מסלול</th><th class="num">נכונות</th><th>פסיקה אז</th><th>גרסת הייחוס</th></tr></thead><tbody>
        ${b.registry.map(e => `<tr><td class="lab-small">${esc(Lab.date(e.created_at))}</td><td>${esc(e.candidate)} ${e.overlap ? Lab.badge("overlap") : ""}${e.not_for_record ? Lab.badge("kind", "לא נספר לשיא") : ""}</td>
          <td class="lab-muted">${esc(e.track)}</td><td class="num">${num(e.score.correct)} מתוך ${num(e.score.total)} (${pct(e.score.percent)})</td>
          <td>${Lab.verdictBadge(e.verdict)}</td><td class="lab-ltr lab-small lab-muted">${esc(e.reference_version)}</td></tr>`).join("")}</tbody></table></div>
        <p class="lab-muted lab-small">רשומה שנספרה מול גרסת ייחוס אחרת מזו של הלוח אינה מושווית אליו. הלוח למעלה נספר עכשיו, מול הסרגל הנוכחי.</p></details>` : ""}`;
    box.querySelectorAll("[data-cat]").forEach(x => x.onclick = () => { BOARD_FILTER = x.dataset.cat; renderBoard(); });
    document.getElementById("bov").onchange = e => { BOARD_OVERLAP = e.target.checked; renderBoard(); };
  }

  /* =================================================================== פרטים */
  function renderDetails() {
    const box = document.getElementById("p-details");
    const eng = META.engines || [];
    const keys = [...new Set(eng.flatMap(e => Object.keys(e)))].filter(k => !["folder", "name"].includes(k));
    const KEY_HE = { model: "מנוע", device: "מכשיר", compute: "חישוב", beam: "רוחב חיפוש", prompt: "הנחיה", date: "תאריך", note: "הערה",
      source: "מקור", server: "שרת", lang: "שפה", seconds: "שניות", kind: "סוג", label: "תווית" };
    box.innerHTML = `<div class="lab-grid2"><div class="lab-card"><h3>${Lab.icon("volume")}השמע</h3>
        ${META.audio ? `<audio controls preload="none" src="${AUDIO}" style="width:100%;margin-top:8px"></audio>
          <p><a class="lab-pill" href="${AUDIO}?download=1">${Lab.icon("download")}הורדת קובץ השמע</a></p>` : `<p class="lab-empty">אין קובץ שמע להקלטה הזאת.</p>`}</div>
      <div class="lab-card"><h3>${Lab.icon("info")}המבחן</h3><dl class="lab-kv">
        <dt>מבחן</dt><dd>${esc(META.set_title)}</dd><dt>יחידת הספירה</dt><dd>${esc(META.unit)}</dd>
        ${META.method ? `<dt>שיטת הספירה</dt><dd>${esc(META.method)}</dd>` : ""}
        ${META.overlap != null ? `<dt>חפיפה</dt><dd>${META.overlap ? "בסיכון לחפיפה כברירת מחדל: " : "נקי: "}${esc(META.overlap_why)}</dd>` : ""}</dl></div></div>
      <h2 class="lab-h2">${Lab.icon("gauge")}פרטי המנועים</h2>
      ${eng.length ? `<div class="lab-tablewrap"><table class="lab-table"><thead><tr><th>נוסח</th>${keys.map(k => `<th>${esc(KEY_HE[k] || "פרט")}</th>`).join("")}</tr></thead><tbody>
        ${eng.map(e => `<tr><td class="lab-name">${esc(e.name)}</td>${keys.map(k => `<td class="lab-small">${esc(e[k] == null ? "" : e[k])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`
        : `<p class="lab-empty">אין פרטי מנועים שמורים להקלטה הזאת.</p>`}`;
  }

  /* =================================================================== הכרעות על הסרגל, הוספת נוסח, השוואה לפי בחירה
     (הועבר מהדף הישן; השינויים: כתובות הנתונים, מקום הכרטיסים בלשוניות, והמראה) */
  let ITEM = null, LAST_TEXT = "", LAST_SOURCE = "";
  function engineTable(rows, unit, limit) {
    let shown = limit ? rows.slice(0, limit) : rows;
    if (limit && !shown.some(r => r.kind === "external-now")) shown = shown.concat(rows.filter(r => r.kind === "external-now"));
    const place = new Map(rows.map((r, i) => [r, i + 1]));
    return `<table><tr><th>מקום</th><th>נוסח</th><th>סוג</th><th>מסלול</th><th>נכונות</th><th>אחוז הצלחה</th><th></th></tr>
     ${shown.map(r => `<tr class="${r.kind === "external-now" ? "ext" : ""}"><td>${place.get(r)}</td>
       <td>${esc(r.name)}${(r.is_record || []).length ? `<span class="badge" title="מחזיק בשיא של כל הזמנים במסלול ${esc(r.is_record.join(", "))}">${I("trophy")}שיא</span>` : ""}
         ${r.overlap ? `<span class="badge" title="ייתכן שהתאמן על ההקלטה — לא נכנס לשיא">בסיכון לחפיפה</span>` : ""}</td>
       <td class="small">${KIND[r.kind] || ""}</td><td class="small muted">${esc(r.track || "")}</td>
       <td>${num(r.correct)} מתוך ${num(r.words)}</td><td><b>${pct(r.percent)}</b></td>
       <td><div class="bar"><i style="width:${Math.max(0, Math.min(100, r.percent || 0))}%"></i></div></td></tr>`).join("")}</table>
     ${limit && rows.length > limit ? `<button class="lite" style="margin-top:8px" data-all>הצג את כל ${rows.length} הנוסחים</button>` : ""}`;
  }
  function wireAll(box, rows, unit) {
    const b = box.querySelector("[data-all]");
    if (b) b.onclick = () => { box.innerHTML = engineTable(rows, unit, 0); };
  }
  function verdictBox(v, words, unit) {
    const cls = v.verdict === "שיא חדש" ? "new" : v.verdict === "מתחת לשיא" ? "below" : v.verdict === "מדידה ראשונה" ? "" : "noise";
    const holder = v.holder ? `השיא: <b>${esc(v.holder)}</b> — ${num(v.holder_correct)} מתוך ${num(words)} (${pct(v.holder_percent)}).
       הפרש ${v.delta > 0 ? "+" : ""}${num(v.delta)} ${esc(unit)}, גבול הרעש ${num(v.noise)}.` : "אין עדיין מדידה קודמת במסלול הזה.";
    return `<div class="verdict ${cls}">${I(cls === "new" ? "trophy" : cls === "below" ? "x" : "scale")}
      <div><b class="v">${esc(v.verdict)}</b> <span class="muted">מול השיא של כל הזמנים בהקלטה — ${esc(v.track)}</span><br>${holder}</div></div>`;
  }
  function showResult(res, fromHistory) {
    const box = document.getElementById("result");
    box.classList.remove("hidden");
    BOARD_DIRTY = true;
    if (res.correct == null) {
      box.innerHTML = `<h2 class="lab-h2">${I("scale")}תוצאה</h2>${(res.notes || []).map(n => `<div class="note">${esc(n)}</div>`).join("")}
        ${res.saved ? `<p class="muted small">נשמר: ${esc(res.saved)}</p>` : ""}`;
      return;
    }
    const engines = res.engines || res.engines_top || [];
    const best = res.best_ours;
    box.innerHTML = `<h2 class="lab-h2" style="margin-top:0">${I("scale")}תוצאה${res.source ? ": " + esc(res.source) : ""}</h2>
      ${res.dry_run ? `<div class="dry">ניסיון בלבד — לא נשמר בהיסטוריה ולא נרשם ביומן.</div>` : ""}
      ${fromHistory ? `<div class="note">הגשה קודמת (${esc(fromHistory)}). המספרים כפי שנמדדו בזמן ההגשה.</div>` : ""}
      <div class="big"><div class="num">${pct(res.percent)}</div><div><div><b>${num(res.correct)} מתוך ${num(res.words)}</b> ${esc(res.unit)} נכונות</div>
        <div class="of small">טווח סמך: ${res.ci ? res.ci[0] + "% עד " + res.ci[1] + "%" : "—"}</div></div></div>
      ${(res.verdicts || []).map(v => verdictBox(v, res.words, res.unit)).join("")}
      ${best ? `<div class="verdict">${I("scale")}<div>מול המנוע הטוב שלנו (<b>${esc(best.name)}</b>, ${num(best.correct)} — ${pct(best.percent)}):
        הפרש <b>${best.delta > 0 ? "+" : ""}${num(best.delta)}</b> ${esc(res.unit)}, גבול הרעש ${num(best.noise)} —
        ${Math.abs(best.delta) <= best.noise ? "בתוך הרעש, אי אפשר להסיק" : best.delta > 0 ? "השירות טוב יותר מעבר לרעש" : "המנוע שלנו טוב יותר מעבר לרעש"}.</div></div>` : ""}
      ${(res.notes || []).map(n => `<div class="note">${esc(n)}</div>`).join("")}
      <h3>${I("list")}כל הנוסחים על ההקלטה הזאת — מהטוב לחלש</h3><div id="restable">${engineTable(engines, res.unit, 15)}</div>
      <p class="muted small">שיטת הספירה: ${esc(res.method || "")} "שיא" לפי כלל השופט של הפרויקט: מדידה שעלתה רק בתוך הרעש אינה מחליפה את השיא.</p>
      <div id="sumbox"></div>
      <div class="row" style="align-items:center"><div style="flex:0 0 auto"><b>הנוסח שלנו להשוואה:</b></div>
        <div><select id="vs" class="flt" style="font-size:15px;max-width:100%">${vsOptions(engines, (res.examples || {}).vs)}</select></div></div>
      <div id="exbox" style="margin-top:12px"></div>
      ${res.saved ? `<p class="muted small">נשמר בהיסטוריה: ${esc(res.saved)} · נרשם ביומן הלקחים.</p>` : ""}`;
    wireAll(document.getElementById("restable"), engines, res.unit);
    drawExamples(res.examples || {});
    const sel = document.getElementById("vs");
    sel.disabled = !LAST_TEXT;
    sel.onchange = () => refreshExamples(EX_ALL);
    wireCards(document.getElementById("exbox"));
    if (fromHistory && LAST_TEXT) refreshExamples(false);      // דוגמאות שנשמרו בעבר — מחושבות מחדש עם מקום בסרגל
  }

  /* ---------- מקומות: החלטות על הסרגל ---------- */
  const SESSION = Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  const SEAL = `<svg class="sealsvg" viewBox="0 0 24 24" aria-hidden="true"><path class="ring" d="M12 2.2l2.3 1.7 2.9-.3 1.1 2.7 2.5 1.5-.7 2.8 1.2 2.6-2.2 1.9-.3 2.9-2.8.7L12 21.8l-2.3-1.7-2.9.3-1.1-2.7-2.5-1.5.7-2.8L2.7 10.8l2.2-1.9.3-2.9 2.8-.7z"/><path class="tick" d="m8.4 12.3 2.5 2.5 4.8-5"/></svg>`;
  const DEC_HE = { theirs: "הם צדקו", ours: "אנחנו צדקנו", both_wrong: "שניהם טועים", unclear: "לא ברור", pick: "נבחר נוסח", typed: "אף אחד — נכתב נכון", ref: "הסרגל צדק", word: "תיקון מילה" };
  let REF = { corrections: [], counts: {}, version: 0, timed: false }, CHANGED = 0, PENDING_CERT = {};
  let EX = null, EX_ALL = false, EX_FILTER = "all";
  let MULTI = null, MULTI_FILTER = "all", MULTI_SHOWN = 20, MULTI_SEV = "sub";
  const LISTS = { they: [], we: [], both: [], multi: [] };
  const FILTERS = [["all", "הכול"], ["open", "לא סומנו"], ["done", "סומנו"], ["certain", "ודאיים"], ["likely", "סבירים"]];
  const keyText = s => String(s || "").replace(/[֑-ׇ"'״׳.,:;?!()\[\]\-–—]/g, "").replace(/[ךםןףץ]/g, c => ({ "ך": "כ", "ם": "מ", "ן": "נ", "ף": "פ", "ץ": "צ" }[c])).replace(/\s+/g, " ").trim();
  function corrFor(p) {
    return REF.corrections.find(c => p.spot_id != null ? c.spot === p.spot_id
      : (c.spot == null && c.ref_start < p.ref_end && p.ref_start < c.ref_end));
  }
  const placeKey = p => p.spot_id != null ? "s" + p.spot_id : p.ref_start + "-" + p.ref_end;
  function passFilter(p, f) {
    const c = corrFor(p);
    if (f === "open") return !c;
    if (f === "done") return !!c;
    if (f === "certain") return !!c && !!c.certain;
    if (f === "likely") return !!c && !c.certain && !c.excluded;
    return true;
  }
  const fmtTime = t => t == null ? "" : Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");
  function filterSelect(id, cur) {
    return `<label class="small">סינון: <select id="${id}" class="flt">${FILTERS.map(([v, t]) => `<option value="${v}" ${v === cur ? "selected" : ""}>${t}</option>`).join("")}</select></label>`;
  }
  function sealBtn(p, c) {
    const on = c ? !!c.certain : !!PENDING_CERT[placeKey(p)];
    return `<button class="seal ${on ? "on" : ""}" data-act="cert" aria-pressed="${on}" ${c && c.excluded ? "disabled" : ""}
      title="סמן כוודאי: שמעתי ואין ספק">${SEAL}<span>${on ? "ודאי" : "ודאי?"}</span></button>`;
  }
  function stateLine(c) {
    if (!c) return "";
    const surf = surfaceOf(c);
    const what = c.excluded ? "המקום יצא מהספירה" : c.confirmed ? (surf ? `אושר, בכתיב: <b>${esc(surf)}</b> <span class="muted small">(אותה מילה לספירה)</span>` : "הסרגל אושר כמו שהוא")
      : `בסרגל עכשיו: <b>${esc(c.new) || "(בלי מילים)"}</b>`;
    return `<div class="state ${c.excluded ? "unc" : c.confirmed ? "conf" : "chg"}">${I("check")}<span><b>${esc(DEC_HE[c.decision] || "הוחלט")}</b> — ${what}
      ${c.certain ? `<span class="badge cert">${SEAL}ודאי</span>` : c.excluded ? "" : `<span class="badge">סביר</span>`}
      ${c.stale ? `<span class="badge bad">לא תואם לסרגל הנוכחי — לא הולבש</span>` : ""}</span>
      <button class="lite mini" data-act="undo">בטל החלטה</button></div>`;
  }
  function placeHead(p) {
    const looping = PLAYER && PLAYER.isLooping(placeKey(p));
    const play = p.t0 != null ? `<button class="play" data-act="play" title="השמע את המקום (רווח)">${I("play")}<span>השמע</span></button>
      <button class="play loopb ${looping ? "on" : ""}" data-act="loop" aria-pressed="${looping ? "true" : "false"}" title="לולאה: המקום חוזר שוב ושוב עד שעוצרים (R)">${I("undo")}<span>לולאה</span></button>` : "";
    /* 09.12.2026 — ליד כל שאלה: פס שמראה איפה ההשמעה (לחיצה או גרירה — קפיצה לשם), הזמן, וסמלים שפותחים
       את חלונית המהירות ואת חלונית העוצמה */
    const mini = p.t0 != null && PLAYER ? `<span class="qbar" data-qbar="${esc(placeKey(p))}" title="לחיצה או גרירה — קפיצה למקום הזה בקטע"><i></i><b></b></span>
      <span class="qtime" data-qtime="${esc(placeKey(p))}">${fmtTime(p.t0)}</span>
      <button class="qic" type="button" data-act="pop" data-pop="spd" title="מהירות ההשמעה: להאט או להאיץ" aria-label="מהירות ההשמעה">${I("gauge")}</button>
      <button class="qic" type="button" data-act="pop" data-pop="vol" title="עוצמת הקול: להגביר או להנמיך" aria-label="עוצמת הקול">${I("volume")}</button>` : "";
    return `<div class="top">${play}${mini}${p.spot ? `<span class="muted small">מקום ${p.spot}</span>` : ""}${p.t0 != null && !mini ? `<span class="muted small">${fmtTime(p.t0)}</span>` : ""}
      ${p.known === false ? `<span class="badge" title="המקום עדיין לא הוכרע בשמיעה, ולכן אינו נספר. החלטה כאן תכניס אותו לספירה.">לא נספר כרגע</span>` : ""}</div>
      <div class="words">${wordsHtml(p)}</div>`;
  }
  const typedBox = () => `<div class="typed hidden"><input type="text" maxlength="300" placeholder="כתוב את המילים הנכונות למקום הזה (רק המקום המודגש)">
    <button class="lite mini" data-act="typed-save">שמור</button><button class="lite mini" data-act="typed-cancel">ביטול</button></div>`;
  function chosenText(p, c) { return c && !c.excluded ? keyText(c.confirmed ? p.truth : c.new) : null; }
  function rwords(text) {
    const ws = String(text || "").split(/\s+/).filter(Boolean);
    return ws.length ? ws.map(w => `<span class="rw" title="לחץ על מילה כדי לתקן אותה">${esc(w)}</span>`).join(" ") : `<span class="muted">(חסר)</span>`;
  }
  function readRow(p, c, side, label, text, ok, can, g) {
    const chosen = chosenText(p, c) != null && chosenText(p, c) === keyText(text);
    const attrs = can ? `data-act="row" data-side="${side}" ${g != null ? `data-g="${g}"` : ""} title="${chosen ? "לחץ שוב — ביטול הבחירה" : "לחץ — זה הנוסח הנכון"}"` : "";
    return `<div class="rrow ${can ? "pickable" : ""} ${chosen ? "chosen" : ""}" ${attrs}>
      <span class="rl ${ok ? "ok" : "no"}">${I(ok ? "check" : "x")}${esc(label)}:</span><span class="rt">${rwords(text)}</span>
      ${chosen ? `<span class="chk">${I("check")}נבחר</span>` : can ? `<span class="pickhint">זה הנכון</span>` : ""}</div>`;
  }
  function exCard(p, list, i) {
    const c = corrFor(p), cur = c ? c.decision : "", they = list === "they", both = list === "both";
    const can = p.ref_start != null;
    return `<li class="pc ${c ? "decided" : ""}" data-list="${list}" data-i="${i}">${placeHead(p)}
      <div class="rows">${readRow(p, c, "theirs", "הם", p.theirs_text, they, can)}${readRow(p, c, "ours", "אנחנו", p.ours_text, !they && !both, can)}</div>
      ${can ? `<div class="acts">
        <button class="dec ${cur === "theirs" ? "cur" : ""}" data-act="theirs">הם צדקו</button>
        <button class="dec ${cur === "ours" ? "cur" : ""}" data-act="ours">אנחנו צדקנו</button>
        ${both ? `<button class="dec ${cur === "ref" ? "cur" : ""}" data-act="ref" title="המילים המודגשות של הסרגל הן הנכונות">הסרגל צדק</button>` : ""}
        <button class="dec ${cur === "both_wrong" || cur === "typed" ? "cur" : ""}" data-act="open-typed">${both ? "אף אחד — כתוב נכון" : "שניהם טועים"}</button>
        <button class="dec ${cur === "unclear" ? "cur" : ""}" data-act="unclear">לא ברור</button>${sealBtn(p, c)}</div>${typedBox()}` : ""}
      ${stateLine(c)}</li>`;
  }
  function multiCard(p, i) {
    const c = corrFor(p), curKey = c && !c.excluded ? keyText(c.confirmed ? p.truth : c.new) : null;
    const refKey = keyText(p.truth);
    const rows = p.readings.map((g, gi) => {
      const chosen = curKey != null && keyText(g.text) === curKey;
      return `<div class="rrow pickable ${chosen ? "chosen" : ""}" data-act="row" data-side="pick" data-g="${gi}"
          title="${chosen ? "לחץ שוב — ביטול הבחירה" : "לחץ — זה הנוסח הנכון"}">
        <span class="rl navy">${gi + 1}.</span><span class="rt">${rwords(g.text)}</span>
        ${keyText(g.text) === refKey ? `<span class="badge navy">כמו בסרגל</span>` : ""}
        <span class="names">${g.names.map(esc).join(" · ")}</span>
        ${chosen ? `<span class="chk">${I("check")}נבחר</span>` : `<span class="pickhint">זה הנכון</span>`}</div>`; }).join("");
    const sv = p.severity, sevBadge = sv ? `<span class="badge sev sev${sv.level}" title="${esc(sv.why)}">${sv.level ? "דרגה " + sv.level + " · " : ""}${esc(sv.label)}</span>
      <span class="small muted">${esc(sv.why)}</span>` : "";
    return `<li class="pc ${c ? "decided" : ""}" data-list="multi" data-i="${i}">${placeHead(p)}
      ${sevBadge ? `<div class="sevline">${sevBadge}</div>` : ""}
      <div class="rows">${rows}</div>
      <div class="acts"><button class="dec ${c && c.decision === "typed" ? "cur" : ""}" data-act="open-typed">אף אחד — כתוב נכון</button>
        <button class="dec ${c && c.decision === "unclear" ? "cur" : ""}" data-act="unclear">לא ברור</button>${sealBtn(p, c)}</div>${typedBox()}
      ${stateLine(c)}</li>`;
  }
  function listBlock(list, kind, filter) {
    const items = LISTS[list].map((p, i) => [p, i]).filter(([p]) => passFilter(p, filter));
    const total = { they: EX.they_right_total, we: EX.we_right_total, both: EX.both_wrong_total }[list] || 0;
    if (!LISTS[list].length) return `<p class="muted">אין מקומות כאלה.</p>`;
    const done = LISTS[list].filter(p => corrFor(p)).length;
    return `<p class="muted small">${num(total)} מקומות בסך הכול; מוצגים ${num(LISTS[list].length)}${EX_ALL ? "" : ", מפוזרים לאורך ההקלטה"}.
       סומנו ${num(done)}. ${filter !== "all" ? `בסינון: ${num(items.length)}.` : ""}</p>
      <ul class="ex">${items.map(([p, i]) => exCard(p, list, i)).join("")}</ul>`;
  }
  function vsOptions(engines, cur) {
    const spots = ITEM && ITEM.set === "clean-gemara";
    let list = (ITEM && ITEM.candidates || []).filter(c => !(c.kind === "external-submitted" && (spots || (LAST_SOURCE && c.name.startsWith(LAST_SOURCE + " (הוגש")))));
    if (!list.length) list = engines.filter(r => r.kind !== "external-now");
    return list.map(r => `<option value="${esc(r.name)}" ${r.name === cur ? "selected" : ""}>${esc(r.name)}${r.percent != null ? " · " + pct(r.percent) : ""}${r.kind === "ours" ? "" : " · " + esc(KIND[r.kind] || "")}</option>`).join("");
  }
  function drawExamples(ex) {
    EX = ex; LISTS.they = ex.they_right || []; LISTS.we = ex.we_right || []; LISTS.both = ex.both_wrong || [];
    renderEx();
  }
  function summaryBox(ex) {
    const s = ex.summary;
    if (!s) return "";
    const spots = s.unit === "spots", u = spots ? "מקומות" : "מילים";
    const nc = spots ? "מקומות שעדיין לא הוכרעו בשמיעה, או שסומנו לא ברור"
      : (ITEM.set === "zilberman" || ITEM.set === "shapira") ? "מקומות שעדיין לא הוכרעו בשמיעה, מקומות שסומנו לא ברור" : "מקומות שסומנו לא ברור";
    const cell = (n, t, cls) => `<div class="sm ${cls}"><b>${num(n)}</b><span>${t}</span></div>`;
    return `<div class="sumbox"><h3>${I("scale")}מה נספר ומה לא</h3>
      <div class="sums">${cell(s.both_right, "שניהם נכונים", "")}${cell(s.only_them, "רק הם נכונים", "ok")}${cell(s.only_us, "רק אנחנו נכונים", "ok")}
        ${cell(s.both_wrong, "שניהם טועים", "no")}${cell(s.not_counted, "לא נספרו", "muted")}</div>
      <div class="small">מתוך ${num(s.total)} ${u} ${spots ? "בדף השמיעה של השיעור" : "בסרגל"}${s.until ? ` (הסרגל מכסה רק את ${Math.round(s.until / 60)} הדקות הראשונות של ההקלטה; מה שאחריהן אינו נספר כלל)` : ""}.
        "לא נספרו": ${nc}. הספירה היא מול הסרגל הנוכחי (גרסה ${num(ex.version || 0)}).</div>
      <div class="small">מושווה מול הנוסח שלנו: <b>${esc(ex.vs || "—")}</b>${ex.vs_percent != null ? ` (${pct(ex.vs_percent)}${ex.vs_track ? ", " + esc(ex.vs_track) : ""})` : ""}
        ${ex.vs_default ? " — זה המנוע הטוב ביותר שלנו במסלול \"מנוע לבדו\", ולא התיקון שמחזיק בשיא. אפשר לבחור נוסח אחר למטה." : " — נבחר ידנית."}</div>
      <div class="small muted">הבדלי כתיב שהנירמול מסיר — פיסוק, ניקוד, מרכאות ואותיות סופיות — אינם נחשבים הבדל ואינם מופיעים כאן.
        ${spots ? "" : "הציון למעלה סופר גם מילים מיותרות, ולכן הוא יכול להיות מעט נמוך מסכום הנכונים כאן."}</div></div>`;
  }
  function renderEx() {
    const box = document.getElementById("exbox");
    if (!box || !EX) return;
    const more = (EX.they_right_total || 0) > LISTS.they.length || (EX.we_right_total || 0) > LISTS.we.length
      || (EX.both_wrong_total || 0) > LISTS.both.length;
    const sb = document.getElementById("sumbox");
    if (sb) sb.innerHTML = summaryBox(EX);
    box.innerHTML = `<div class="tools">${filterSelect("exflt", EX_FILTER)}
        ${more && LAST_TEXT ? `<button class="lite" id="exall">הצג את כל המקומות (${num((EX.they_right_total || 0) + (EX.we_right_total || 0) + (EX.both_wrong_total || 0))})</button>` : ""}
        <span class="muted small">המקומות נמצאו מול הסרגל המקורי, כדי שכל מקום יישאר במקומו אחרי ההחלטה. ההחלטה מוצגת על הכרטיס.</span></div>
      <div class="grid2"><div><h3>${I("check")}כאן הם צדקו ואנחנו טעינו</h3>${listBlock("they", "they", EX_FILTER)}</div>
      <div><h3>${I("x")}כאן אנחנו צדקנו והם טעו</h3>${listBlock("we", "we", EX_FILTER)}</div></div>
      <h3>${I("warn")}כאן שניהם טועים</h3><div class="muted small">גם הם וגם הנוסח שלנו שונים מהסרגל. כאן כדאי במיוחד לבדוק אם הסרגל עצמו טעה.</div>
      ${listBlock("both", "both", EX_FILTER)}`;
    document.getElementById("exflt").onchange = e => { EX_FILTER = e.target.value; renderEx(); };
    const all = document.getElementById("exall");
    if (all) all.onclick = () => refreshExamples(true);
  }
  async function refreshExamples(all) {
    const sel = document.getElementById("vs"), box = document.getElementById("exbox");
    if (!LAST_TEXT || !box) return;
    box.insertAdjacentHTML("afterbegin", `<p class="muted" id="exwait">מחשב…</p>`);
    try {
      const ex = await api(API + "examples", { set: ITEM.set, item: ITEM.item, text: LAST_TEXT, vs: sel ? sel.value : null, source: LAST_SOURCE, all: !!all });
      EX_ALL = !!all; drawExamples(ex);
    } catch (e) { box.innerHTML = `<div class="err">${esc(e.message)}</div>`; }
  }

  /* ---------- מילים בכרטיס: כל מילה לחיצה, תיקון בחלונית ---------- */
  const corrAt = idx => REF.corrections.find(c => c.spot == null && c.ref_start <= idx && idx < c.ref_end);
  /* כתיב לתצוגה: הסרגל אושר, אבל נבחר כתיב אחר (גרשיים, פיסוק) — "צ"ג" במקום "צג". הספירה לא משתנה. */
  function surfaceOf(c) {
    if (!c || !c.confirmed || c.excluded) return null;
    const s = c.surface || c.new;
    return s && s.trim() && s.trim() !== String(c.old || "").trim() && keyText(s) === keyText(c.old) ? s.trim() : null;
  }
  function wordsHtml(p) {
    const cx = PLAYER ? PLAYER.ctx() : { textB: 4, textA: 4 };
    if (p.ctx_start == null) {       // שיעורי הגמרא הנקיים: הסרגל הוא המקום כולו
      const c = corrFor(p), fixed = c && !c.confirmed && !c.excluded, surf = surfaceOf(c);
      const inner = fixed ? `<s title="היה בסרגל">${esc(p.truth) || "(בלי מילים)"}</s><ins>${esc(c.new) || "(נמחק)"}</ins>`
        : surf ? `<ins title="אותה מילה לספירה — הכתיב עודכן לתצוגה">${esc(surf)}</ins>` : (esc(p.truth) || "(בלי מילים)");
      const cls = fixed || surf ? " fixed" : c && c.excluded ? " unc" : c && c.confirmed ? " conf" : "";
      const bw = String(p.before || "").split(/\s+/).filter(Boolean), aw = String(p.after || "").split(/\s+/).filter(Boolean);
      return `<span class="ctx">${esc(bw.slice(Math.max(0, bw.length - cx.textB)).join(" "))}</span> <span class="tr w${cls}${c && c.pending ? " pend" : ""}" data-wspot="${p.spot_id}">${inner}</span> <span class="ctx">${esc(aw.slice(0, cx.textA).join(" "))}</span>`;
    }
    const out = [], last = p.ctx_words.length - 1;
    const lo = p.ref_start - cx.textB, hi = p.ref_end + cx.textA;
    p.ctx_words.forEach((word, k) => {
      const idx = p.ctx_start + k;
      if (idx < lo || idx >= hi) return;
      const c = corrAt(idx);
      let cls = "w" + (idx >= p.ref_start && idx < p.ref_end ? " trw" : " cw");
      let html = esc(word);
      const fixed = c && !c.confirmed && !c.excluded;
      if (fixed) { html = `<s title="היה בסרגל">${html}</s>`; cls += " fixed"; }
      else if (c && c.excluded) cls += " unc";
      else if (c && c.confirmed) cls += " conf";
      if (c && c.pending) cls += " pend";
      const surf = !fixed && surfaceOf(c);
      if (surf) cls += " surfhid";
      out.push(`<span class="${cls}" data-w="${idx}" title="${c ? esc(DEC_HE[c.decision] || "") : "לחץ לתיקון המילה בסרגל"}">${html}</span>`);
      if (surf && (idx === c.ref_end - 1 || k === last || idx === hi - 1)) out.push(`<ins class="w fixed surf${c.pending ? " pend" : ""}" data-w="${idx}" title="אותה מילה לספירה — הכתיב עודכן לתצוגה">${esc(surf)}</ins>`);
      if (fixed && (idx === c.ref_end - 1 || k === last || idx === hi - 1)) out.push(`<ins class="w fixed${c.pending ? " pend" : ""}" data-w="${idx}" title="תוקן${c.pending ? " — נשמר עכשיו" : ""}">${esc(c.new) || "(נמחק)"}</ins>`);
    });
    return out.join(" ");
  }

  let POP = null, SEL = null;
  function closePop() { const el = document.getElementById("pop"); if (el) el.remove(); POP = null; clearSel(); }
  function clearSel() { document.querySelectorAll(".w.sel").forEach(x => x.classList.remove("sel")); }
  function markSel(li, a, b) {
    clearSel();
    const lo = Math.min(a, b), hi = Math.max(a, b);
    li.querySelectorAll("[data-w]").forEach(x => { const i = +x.dataset.w; if (i >= lo && i <= hi) x.classList.add("sel"); });
  }
  function onWordDown(ev) {
    const w = ev.target.closest("[data-w],[data-wspot]");
    if (!w || ev.button !== 0) return;
    const li = w.closest("li.pc");
    ev.preventDefault();
    if (w.dataset.wspot != null) { openPop(li, w, { spot_id: +w.dataset.wspot }); return; }
    const i = +w.dataset.w;
    if (ev.shiftKey && SEL && SEL.li === li) { SEL.b = i; markSel(li, SEL.a, i); finishSel(); return; }
    SEL = { li, a: i, b: i, drag: true, el: w };
    markSel(li, i, i);
  }
  function onWordOver(ev) {
    if (!SEL || !SEL.drag) return;
    const w = ev.target.closest("[data-w]");
    if (!w || w.closest("li.pc") !== SEL.li) return;
    const i = +w.dataset.w;
    if (Math.abs(i - SEL.a) > 7) return;
    SEL.b = i; markSel(SEL.li, SEL.a, i);
  }
  function finishSel() {
    if (!SEL) return;
    SEL.drag = false;
    const lo = Math.min(SEL.a, SEL.b), hi = Math.max(SEL.a, SEL.b);
    const anchor = SEL.li.querySelector(`[data-w="${lo}"]`) || SEL.el;
    openPop(SEL.li, anchor, { ref_start: lo, ref_end: hi + 1 }, undefined, seenOf(findPlace(SEL.li), lo, hi + 1));
  }
  document.addEventListener("mouseup", () => { if (SEL && SEL.drag) finishSel(); });

  /** המילים שהכרטיס הציג במקום (טז22, 10.12.2026): נשלחות עם ההחלטה, והמחשב דוחה אותה אם הסרגל זז מאז. */
  function seenOf(p, s, e) {
    if (!p || p.spot_id != null) return null;
    if (p.ctx_start != null && Array.isArray(p.ctx_words) && s >= p.ctx_start && e <= p.ctx_start + p.ctx_words.length)
      return p.ctx_words.slice(s - p.ctx_start, e - p.ctx_start).join(" ");
    return s === p.ref_start && e === p.ref_end && p.truth != null ? p.truth : null;
  }
  async function openPop(li, anchor, where, prefill, seen) {
    const el0 = document.getElementById("pop"); if (el0) el0.remove();
    setCurrent(li);
    const pop = document.createElement("div");
    pop.id = "pop"; pop.className = "pop"; pop.setAttribute("role", "dialog"); pop.setAttribute("aria-label", "תיקון בסרגל");
    pop.innerHTML = `<p class="muted small">טוען הצעות…</p>`;
    document.body.appendChild(pop);
    placePop(pop, anchor);
    let d;
    try { d = await api(API + "ref/suggest", { set: ITEM.set, item: ITEM.item, ...where }); }
    catch (e) { pop.innerHTML = `<div class="err">${esc(e.message)}</div>`; return; }
    const c = d.exact;
    // המחשב יכול להרחיב את הטווח לכל הכרעה קודמת שחופפת לו (תיקון של חלק ממנה). אז "מה שהוצג" הוא הטווח המורחב:
    // לפי הכרטיס אם הוא בתוכו, ואחרת מה שהחלון מציג בשורה "בסרגל" (ביקורת 10.12: קודם נשלחו מילות הטווח הקצר, ונדחה תמיד)
    if (seen != null && (d.ref_start !== where.ref_start || d.ref_end !== where.ref_end)) {
      const wide = li && li.dataset && li.dataset.list ? seenOf(findPlace(li), d.ref_start, d.ref_end) : null;
      seen = wide != null ? wide : (d.old != null ? d.old : null);
    }
    POP = { li, d, certain: c ? !!c.certain : false, seen: seen == null ? null : seen };
    const names = g => g.names.length > 3 ? g.names.slice(0, 3).map(esc).join(" · ") + ` ועוד ${g.names.length - 3}` : g.names.map(esc).join(" · ");
    pop.innerHTML = `<div class="ph"><b>תיקון בסרגל</b><span class="muted small">${d.ref_end - d.ref_start > 1 && d.spot_id == null ? `${d.ref_end - d.ref_start} מילים` : ""}
        ${d.t0 != null ? fmtTime(d.t0) : ""}</span>
        ${d.t0 != null ? `<button class="play" data-pact="play" title="השמע">${I("play")}<span>השמע</span></button>` : ""}
        <button class="lite mini" data-pact="close" aria-label="סגור">${Lab.icon("x")}</button></div>
      <div class="small">בסרגל: <b>${esc(d.old) || "(בלי מילים)"}</b>${keyText(d.current) !== keyText(d.old) ? ` · עכשיו: <b>${esc(d.current) || "(נמחק)"}</b>` : ""}
        ${d.existing.length ? `<span class="badge">יש החלטה על המקום הזה</span>` : ""}</div>
      <input type="text" id="popin" maxlength="300" value="${esc(prefill != null ? prefill : d.current)}" placeholder="המילים הנכונות (ריק = למחוק)">
      <div class="small muted" style="margin-top:6px">מה כתבו הנוסחים במקום הזה (לחיצה שומרת):</div>
      <div class="sugs">${d.readings.map((g, gi) => `<button class="sug ${g.is_ref ? "isref" : ""}" data-pact="sug" data-g="${gi}" title="${g.names.map(esc).join(" · ")}">
        <b>${esc(g.text) || "(בלי מילים)"}</b><span>${g.count} · ${names(g)}${g.is_ref ? " · כמו בסרגל" : ""}</span></button>`).join("")}</div>
      <div class="acts"><button class="seal ${POP.certain ? "on" : ""}" data-pact="cert" title="סמן כוודאי: שמעתי ואין ספק">${SEAL}<span>${POP.certain ? "ודאי" : "ודאי?"}</span></button>
        <button class="go mini" data-pact="save">שמור</button><button class="lite mini" data-pact="close">ביטול</button>
        <button class="lite mini" data-pact="unclear">לא ברור</button>
        ${c ? `<button class="lite mini" data-pact="undo">בטל החלטה</button>` : ""}</div>
      <div class="err" id="poperr"></div>`;
    placePop(pop, anchor);
    const inp = document.getElementById("popin");
    inp.focus(); inp.select();
    inp.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); popSave("word", inp.value); } else if (e.key === "Escape") closePop(); };
    pop.onclick = e => {
      const b = e.target.closest("[data-pact]"); if (!b) return;
      const a = b.dataset.pact;
      if (a === "close") closePop();
      else if (a === "play") playWindow(d.t0, d.t1, d);
      else if (a === "cert") { POP.certain = !POP.certain; b.classList.toggle("on", POP.certain); b.querySelector("span").textContent = POP.certain ? "ודאי" : "ודאי?";
        if (c) popCertain(c); }
      else if (a === "sug") popSave("word", d.readings[+b.dataset.g].text);
      else if (a === "save") popSave("word", inp.value);
      else if (a === "unclear") popSave("unclear", "");
      else if (a === "undo") popSave("undo", "");
    };
  }
  function placePop(pop, anchor) {
    const r = anchor.getBoundingClientRect(), w = Math.min(420, window.innerWidth - 20);
    pop.style.width = w + "px";
    let left = r.right - w; left = Math.max(10, Math.min(left, window.innerWidth - w - 10));
    pop.style.left = (left + window.scrollX) + "px";
    pop.style.top = (r.bottom + window.scrollY + 6) + "px";
  }
  function popCertain(c) {
    mutate(API + "ref/certain", { id: c.id, certain: POP.certain }, certFn(c.id, POP.certain), "certain", { span: c });
  }
  function popSave(decision, text) {
    if (!POP) return;
    const { li, d, seen } = POP;
    stopClip();
    const after = AUTO && li && decision !== "undo" ? followingKeys(li) : null, fromKey = li ? liKey(li) : null;
    if (decision === "undo") {
      mutate(API + "ref/decide", { decision: "undo", id: d.exact.id }, removeFn(d.exact.id), "decide", { span: d.exact });
    } else {
      const place = { ref_start: d.ref_start, ref_end: d.ref_end, spot_id: d.spot_id, truth: d.old };
      mutate(API + "ref/decide", { decision, new: text, ref_start: d.ref_start, ref_end: d.ref_end, spot_id: d.spot_id, certain: POP.certain,
        ...(seen != null ? { seen } : {}), source: "תיקון מילה בכרטיס" + (LAST_SOURCE ? " (השוואה חיצונית: " + LAST_SOURCE + ")" : "") },
        decideFn(place, decision, text, POP.certain), "decide", { span: { ref_start: d.ref_start, ref_end: d.ref_end, spot: d.spot_id } });
    }
    closePop();
    if (after) goNext(after, fromKey);
  }

  /* ---------- כל שינוי בסרגל: מוצג מיד בכרטיס, נשמר ונספר מחדש ברקע, לפי הסדר ----------
     SERVER_CORR — ההחלטות כפי שהשרת החזיר בפעם האחרונה; PENDING — שינויים שנשלחו ועוד לא חזרו.
     מה שמוצג = SERVER_CORR ועליו השינויים הממתינים. כשהתשובה מגיעה היא מחליפה את הניחוש. */
  let SERVER_CORR = [], PENDING = [], QUEUE = Promise.resolve(), OPSEQ = 0;
  let STACK = { can_undo: false, can_redo: false }, LOG = [], LOG_FILTER = "all";
  const overlapsC = (a, b) => (a.spot != null || b.spot != null) ? a.spot === b.spot : (a.ref_start < b.ref_end && b.ref_start < a.ref_end);
  function decideFn(p, decision, text, certain) {
    const unclear = decision === "unclear";
    const c = { id: "tmp-" + (++OPSEQ), ref_start: p.ref_start, ref_end: p.ref_end, old: p.truth, new: unclear ? p.truth : text,
      decision, excluded: unclear, confirmed: !unclear && keyText(text) === keyText(p.truth), certain: !!certain && !unclear, pending: true };
    if (p.spot_id != null) c.spot = p.spot_id;
    return l => l.filter(x => !overlapsC(x, c)).concat([c]);
  }
  const removeFn = id => l => l.filter(c => c.id !== id);
  const certFn = (id, v) => l => l.map(c => c.id === id ? { ...c, certain: !!v } : c);
  function inverseFn(top, dir) {
    if (!top) return null;
    if (top.action === "certain") return certFn(top.id, dir === "undo" ? top.certain_before : top.certain_after);
    const drop = dir === "undo" ? (top.added || []) : (top.removed || []), back = dir === "undo" ? (top.removed || []) : (top.added || []);
    return l => l.filter(c => !drop.some(d => d.id === c.id)).concat(back.map(b => ({ ...b, pending: true })));
  }
  function recompute() {
    let l = SERVER_CORR.map(c => ({ ...c }));
    PENDING.forEach(op => { if (op.fn) l = op.fn(l); });
    REF.corrections = l;
  }
  function saveState(text, bad) {
    const el = document.getElementById("savestate");
    if (el) { el.textContent = text || ""; el.classList.toggle("lab-err", !!bad); }
  }
  function refreshButtons() {
    const u = document.getElementById("undobtn"), r = document.getElementById("redobtn");
    const pendingDecisions = PENDING.some(o => o.kind === "decide" || o.kind === "certain");
    if (u) u.disabled = DRY || !(STACK.can_undo || pendingDecisions);
    if (r) r.disabled = DRY || !STACK.can_redo || pendingDecisions;
    const top = STACK.undo_top, nxt = STACK.redo_top;
    if (u) u.title = "בטל (Ctrl+Z)" + (top ? " — " + (top.decision_he || "") + (top.new != null ? ": " + top.new : "") : "");
    if (r) r.title = "בצע שוב (Ctrl+Y)" + (nxt ? " — " + (nxt.decision_he || "") + (nxt.new != null ? ": " + nxt.new : "") : "");
  }
  /* שמירה: השינוי כבר מוצג; הבקשה נשלחת לפי הסדר, והשרת עונה מיד (הספירה מחדש של כל הנוסחים רצה אצלו ברקע).
     כשהשמירה נכשלת — השינוי חוזר, ובכרטיס מופיעה הודעה אדומה קטנה עם "נסה שוב". */
  window.__labTiming = window.__labTiming || [];
  function mutate(path, body, fn, kind, opts) {
    opts = opts || {};
    const t0 = performance.now(), timing = { kind, path: path.replace(API, "") };
    const op = { fn, kind };
    PENDING.push(op);
    recompute(); rerenderAll(); refreshButtons();
    timing.visible_ms = Math.round(performance.now() - t0);
    saveState("שומר…");
    const run = () => api(path, { set: ITEM.set, item: ITEM.item, dry_run: DRY, session: SESSION, ...body });
    const done = QUEUE.then(run).then(res => {
      timing.saved_ms = Math.round(performance.now() - t0);
      PENDING = PENDING.filter(x => x !== op);
      SERVER_CORR = res.corrections || SERVER_CORR;
      REF = { ...REF, counts: res.counts || REF.counts, version: res.version != null ? res.version : REF.version };
      if (res.stack) STACK = res.stack;
      recompute(); rerenderAll(); refreshButtons();
      if (CURRENT) { const el = liByKey(CURRENT); if (el) el.classList.add("curcard"); }
      if (res.rescoring || res.board_after) { CHANGED++; BOARD_DIRTY = true; watchRescore(res.version, timing, t0); }
      else { saveState(PENDING.length ? "שומר…" : "נשמר"); window.__labTiming.push(timing); }
      loadLog();
      if (opts.after) opts.after(res);
    }, e => {
      PENDING = PENDING.filter(x => x !== op);
      recompute(); rerenderAll(); refreshButtons();
      saveState("השמירה נכשלה", true);
      failNote(opts.span, e.message, () => mutate(path, body, fn, kind, opts));
    });
    QUEUE = done.catch(() => {});
    return done;
  }
  function failNote(span, message, retry) {
    const li = liOfSpan(span);
    const box = li || document.getElementById("refbox");
    if (!box) return;
    const note = document.createElement("div");
    note.className = "err small failnote";
    note.innerHTML = `${esc(message)} <button class="lite mini" type="button">נסה שוב</button>`;
    note.querySelector("button").onclick = e => { e.stopPropagation(); note.remove(); retry(); };
    box.appendChild(note);
  }
  /* הספירה מחדש ברקע: מחכים בשקט שהשרת יסיים, ואז מעדכנים את הלוח והשיא — בלי לחסום את הדף */
  let RESCORE_WAIT = null;
  function watchRescore(version, timing, t0) {
    saveState("מעדכן ציונים…");
    if (RESCORE_WAIT) clearTimeout(RESCORE_WAIT.timer);
    const w = RESCORE_WAIT = { version, timing, t0, timer: null };
    const tick = async () => {
      if (RESCORE_WAIT !== w) return;
      try {
        const st = await api(`${API}ref/rescore?set=${enc(ITEM.set)}&item=${enc(ITEM.item)}`);
        if (RESCORE_WAIT !== w) return;
        if (st.ready && st.version >= w.version) {
          RESCORE_WAIT = null;
          if (st.last) REF.last = st.last;
          renderRef();
          BOARD_DIRTY = true;
          const rank = document.getElementById("p-rank");
          if (rank && !rank.hidden) loadBoard();
          w.timing.board_ms = Math.round(performance.now() - w.t0);
          window.__labTiming.push(w.timing);
          saveState(PENDING.length ? "שומר…" : "עודכן");
          return;
        }
        if (st.error) { saveState(st.error, true); RESCORE_WAIT = null; return; }
      } catch (e) { /* ננסה שוב */ }
      w.timer = setTimeout(tick, 700);
    };
    w.timer = setTimeout(tick, 900);
  }
  function doUndo() {
    if (DRY) return;
    const pending = PENDING.some(o => o.kind === "decide" || o.kind === "certain");
    if (!pending && !STACK.can_undo) return;
    stopClip(); closePop();
    mutate(API + "ref/undo", {}, pending ? null : inverseFn(STACK.undo_top, "undo"), "undo", { after: res => flashSpan((res.target || {}).span) });
    if (!pending && STACK.undo_top) flashSpan(STACK.undo_top.span);
  }
  function doRedo() {
    if (DRY || !STACK.can_redo || PENDING.some(o => o.kind === "decide" || o.kind === "certain")) return;
    stopClip(); closePop();
    const top = STACK.redo_top;
    mutate(API + "ref/redo", {}, inverseFn(top, "redo"), "redo", { after: res => flashSpan((res.target || {}).span) });
    if (top) flashSpan(top.span);
  }
  function liOfSpan(span) {
    if (!span) return null;
    const hit = li => { const p = findPlace(li); if (!p) return false;
      return span.spot != null ? p.spot_id === span.spot : (p.ref_start != null && span.ref_start != null && p.ref_start < span.ref_end && span.ref_start < p.ref_end); };
    const panel = visiblePanel();
    const inPanel = panel ? [...panel.querySelectorAll("li.pc")].find(hit) : null;
    return inPanel || [...document.querySelectorAll("li.pc")].find(hit) || null;
  }
  function flashSpan(span) {
    const li = liOfSpan(span);
    if (!li) return false;
    const panel = li.closest('[role="tabpanel"]');
    if (panel && panel.hidden && SHOW_TAB) SHOW_TAB(panel.id.slice(2));
    setCurrent(li);
    li.scrollIntoView({ behavior: "smooth", block: "center" });
    li.classList.remove("flash"); void li.offsetWidth; li.classList.add("flash");
    return true;
  }
  async function loadLog() {
    try { const d = await api(`${API}ref/log?set=${enc(ITEM.set)}&item=${enc(ITEM.item)}`);
      LOG = d.entries || []; if (!PENDING.length) STACK = d; refreshButtons(); renderLog(d.total); }
    catch (e) { /* היומן הוא תצוגה בלבד */ }
  }
  const LOG_FILTERS = [["all", "הכול"], ["decide", "הכרעות"], ["listen", "הכרעות בשמיעה (מהתור)"], ["undo", "ביטולים וביצוע שוב"], ["certain", "ודאות"]];
  function renderLog(total) {
    const box = document.getElementById("logbox");
    if (!box) return;
    const rows = LOG.filter(r => LOG_FILTER === "all" || r.action === LOG_FILTER || (LOG_FILTER === "undo" && r.action === "redo"));
    box.innerHTML = `<div class="tools"><label class="small">סינון: <select id="logflt" class="flt">${LOG_FILTERS.map(([v, t]) =>
        `<option value="${v}" ${v === LOG_FILTER ? "selected" : ""}>${t}</option>`).join("")}</select></label>
        <span class="muted small">${total ? `${num(Math.min(total, 50))} האחרונות מתוך ${num(total)} · ` : ""}לחיצה על שורה מביאה לכרטיס.
        ההחלטות שנעשו לפני שהיומן נוצר אינן כאן.</span></div>
      ${rows.length ? `<ol class="loglist">${rows.map((r, i) => `<li data-log="${i}" tabindex="0" title="הבא אותי לכרטיס">
          <span class="lt">${esc(Lab.date(r.stamp))}</span><b>${esc(r.action_he)}</b>
          <span>${esc(r.decision_he || "")}</span>${r.via_he ? ` <span class="badge navy">${esc(r.via_he)}</span>` : ""}
          ${r.old != null || r.new != null ? `<span class="lo">${esc(r.old || "")}</span> ← <span class="ln">${esc(r.new == null ? "(הוסר)" : r.new || "(נמחק)")}</span>` : ""}
          ${r.certain ? `<span class="badge cert">${SEAL}ודאי</span>` : ""}
          <span class="muted small">גרסה ${num(r.version_before)} ← ${num(r.version_after)}</span></li>`).join("")}</ol>`
        : `<p class="muted small">עדיין אין הכרעות ביומן.</p>`}<div id="lognote" class="muted small"></div>`;
    document.getElementById("logflt").onchange = e => { LOG_FILTER = e.target.value; renderLog(total); };
    box.querySelectorAll("[data-log]").forEach(el => {
      const go = () => { const ok = flashSpan(rows[+el.dataset.log].span);
        document.getElementById("lognote").textContent = ok ? "" : "המקום הזה לא מוצג כרגע ברשימות שבדף. בחר הגשה קודמת או השוואה לפי בחירה שבהן הוא מופיע."; };
      el.onclick = go; el.onkeydown = e => { if (e.key === "Enter") go(); };
    });
  }

  /* ---------- השמעה אוטומטית של המקום הבא, וקיצורי מקלדת ---------- */
  let AUTO = localStorage.getItem("autoNext") === "1", CURRENT = null;
  function stopClip() { if (PLAYER) PLAYER.pause(); }
  function liKey(li) { return li.dataset.list + ":" + li.dataset.i; }
  function liByKey(k) { const [l, i] = k.split(":"); return document.querySelector(`li.pc[data-list="${l}"][data-i="${i}"]`); }
  function setCurrent(li) {
    document.querySelectorAll("li.pc.curcard").forEach(x => x.classList.remove("curcard"));
    if (!li) { CURRENT = null; return; }
    CURRENT = liKey(li); li.classList.add("curcard");
  }
  function followingKeys(li) {
    const ul = li.closest("ul");
    if (!ul) return [];
    const lis = [...ul.querySelectorAll("li.pc")];
    return lis.slice(lis.indexOf(li) + 1).map(liKey);
  }
  function goNext(keys, fromKey, retried) {
    for (const k of keys) {
      const el = liByKey(k);
      if (el && !corrFor(findPlace(el))) { focusCard(el, true); return; }
    }
    const from = fromKey && fromKey.startsWith("multi") && document.getElementById("mmore");
    if (from && !retried) { MULTI_SHOWN += 20; renderMulti(); const lis = [...document.querySelectorAll("#multiout li.pc")];
      goNext(lis.map(liKey), fromKey, true); return; }
    setCurrent(null);
  }
  function focusCard(li, play) {
    setCurrent(li);
    li.scrollIntoView({ behavior: "smooth", block: "center" });
    const p = findPlace(li);
    if (play && p.t0 != null) playWindow(p.t0, p.t1, p);
  }
  function visiblePanel() { return document.querySelector('.xc [role="tabpanel"]:not([hidden])'); }
  function currentLi() {
    const panel = visiblePanel();
    if (!panel) return null;
    let li = CURRENT && liByKey(CURRENT);
    if (li && !panel.contains(li)) li = null;
    if (!li) li = [...panel.querySelectorAll("li.pc")].find(x => !corrFor(findPlace(x)));
    return li;
  }
  function setAuto(on) {
    AUTO = !!on; localStorage.setItem("autoNext", AUTO ? "1" : "0");
    document.querySelectorAll(".autonext").forEach(cb => { cb.checked = AUTO; });
    document.querySelectorAll(".autohint").forEach(h => h.classList.toggle("hidden", !AUTO));
  }
  function toggleLoop(li) {
    if (!PLAYER || !li) return;
    const p = findPlace(li), k = placeKey(p);
    const on = !PLAYER.isLooping(k);
    PLAYER.loopKey(on ? k : null);
    document.querySelectorAll('[data-act="loop"]').forEach(b => { const x = b.closest("li.pc");
      const mine = x && placeKey(findPlace(x)) === k && on; b.setAttribute("aria-pressed", mine ? "true" : "false"); b.classList.toggle("on", mine); });
    setCurrent(li);
    if (on && p.t0 != null) playWindow(p.t0, p.t1, p);
  }
  let VIEWMODE = "list", HIDE_NAMES = false;
  try { const v = JSON.parse(localStorage.getItem("lab-item-view") || "{}"); VIEWMODE = v.mode || "list"; HIDE_NAMES = !!v.hideNames; } catch (e) { /* */ }
  function applyView() {
    const root = document.querySelector(".xc");
    if (!root) return;
    ["focus", "list", "table"].forEach(m => root.classList.toggle("v-" + m, VIEWMODE === m));
    root.classList.toggle("hide-names", HIDE_NAMES);
    document.querySelectorAll("[data-vmode]").forEach(b => b.setAttribute("aria-pressed", b.dataset.vmode === VIEWMODE ? "true" : "false"));
    document.querySelectorAll(".hidenames").forEach(cb => { cb.checked = HIDE_NAMES; });
    try { localStorage.setItem("lab-item-view", JSON.stringify({ mode: VIEWMODE, hideNames: HIDE_NAMES })); } catch (e) { /* */ }
    if (VIEWMODE === "focus") ensureFocus();
  }
  function ensureFocus() {
    const panel = visiblePanel();
    if (!panel) return;
    const cur = CURRENT && liByKey(CURRENT);
    if (cur && panel.contains(cur)) { cur.classList.add("curcard"); return; }
    const li = [...panel.querySelectorAll("li.pc")].find(x => !corrFor(findPlace(x))) || panel.querySelector("li.pc");
    if (li) setCurrent(li);
  }
  function goPrev(li) {
    const ul = li.closest("ul"); if (!ul) return;
    const lis = [...ul.querySelectorAll("li.pc")], i = lis.indexOf(li);
    if (i > 0) focusCard(lis[i - 1], true);
  }
  function viewBar() {
    return `<div class="lab-row xc-viewbar"><span class="lab-seg" role="group" aria-label="תצוגה">
        <button type="button" data-vmode="focus" title="מקום אחד בכל פעם (N הבא, P הקודם)">מיקוד</button>
        <button type="button" data-vmode="list">רשימה</button>
        <button type="button" data-vmode="table" title="שורות צפופות">טבלה מרוכזת</button></span>
      <label class="small"><input type="checkbox" class="hidenames"> להסתיר את שמות הנוסחים</label>
      <span class="muted small">מקשים: רווח השמע · R לולאה · + / − הקשר · [ ] מהירות · Ctrl+Z בטל · Ctrl+Y בצע שוב</span></div>`;
  }
  function wireViewBar(root) {
    root.querySelectorAll("[data-vmode]").forEach(b => b.onclick = () => { VIEWMODE = b.dataset.vmode; applyView(); });
    root.querySelectorAll(".hidenames").forEach(cb => cb.onchange = () => { HIDE_NAMES = cb.checked; applyView(); });
  }
  function autoBox() {
    return `${viewBar()}<div class="autobox"><label><input type="checkbox" class="autonext"> השמעה אוטומטית של המקום הבא</label>
      <div class="autohint small muted hidden">אחרי כל החלטה עוברים למקום הבא שלא סומן ומשמיעים אותו. מקשים: 1 הם צדקו · 2 אנחנו צדקנו · 3 שניהם טועים ·
      0 לא ברור · V ודאי · רווח השמע שוב · N דלג. בהשוואה לפי בחירה: מספר = הנוסח.</div></div>`;
  }
  document.addEventListener("keydown", ev => {
    if (ev.key === "Escape" && document.getElementById("pop")) { closePop(); return; }
    if ((ev.ctrlKey || ev.metaKey) && !ev.altKey && ITEM) {          // בטל / בצע שוב — לא בתוך תיבת טקסט (שם הביטול של הדפדפן)
      if (ev.target.closest && ev.target.closest("input, textarea, select, [contenteditable]")) return;
      if (ev.code === "KeyZ" && !ev.shiftKey) { ev.preventDefault(); doUndo(); return; }
      if (ev.code === "KeyY" || (ev.code === "KeyZ" && ev.shiftKey)) { ev.preventDefault(); doRedo(); return; }
      return;
    }
    if (!ITEM || ev.ctrlKey || ev.altKey || ev.metaKey) return;
    if (ev.target.closest && ev.target.closest("input, textarea, select, .pop, .lab-pop, [role=tab], button, a")) {
      if (!(ev.code === "Space" && ev.target.closest && ev.target.closest(".lab-pbar button"))) return;
    }
    const li = currentLi();
    // מקשי הנגן — תמיד (גם בלי השמעה אוטומטית): רווח, R, +/−, [ ]
    if (PLAYER) {
      if (ev.code === "BracketLeft" || ev.code === "BracketRight") { ev.preventDefault(); PLAYER.setRate(PLAYER.rate() + (ev.code === "BracketRight" ? 0.05 : -0.05)); return; }
      const plus = ev.key === "+" || ev.code === "NumpadAdd" || ev.code === "Equal", minus = ev.key === "-" || ev.code === "NumpadSubtract" || ev.code === "Minus";
      if (plus || minus) { ev.preventDefault(); const c = PLAYER.ctx(), d = plus ? 1 : -1;
        PLAYER.setCtx({ textB: c.textB + d, textA: c.textA + d, audioB: c.audioB + d * 0.5, audioA: c.audioA + d * 0.5 }); return; }
      if (!li) return;
      if (ev.code === "Space") { ev.preventDefault(); setCurrent(li); const p = findPlace(li); if (p.t0 != null) playWindow(p.t0, p.t1, p); return; }
      if (ev.code === "KeyR") { ev.preventDefault(); toggleLoop(li); return; }
      if (ev.code === "KeyP" && VIEWMODE === "focus") { ev.preventDefault(); goPrev(li); return; }
    }
    if (!AUTO || !li) {
      if (li && VIEWMODE === "focus" && ev.code === "KeyN") { ev.preventDefault(); stopClip(); goNext(followingKeys(li), liKey(li)); }
      return;
    }
    const code = ev.code, multi = li.dataset.list === "multi";
    const q = s => li.querySelector(s);
    let btn = null;
    const digit = (code.match(/^(?:Digit|Numpad)(\d)$/) || [])[1];
    if (digit === "0") btn = q('[data-act="unclear"]');
    else if (digit && multi) btn = li.querySelectorAll('.rrow[data-side="pick"]')[+digit - 1];
    else if (digit === "1") btn = q('[data-act="theirs"]');
    else if (digit === "2") btn = q('[data-act="ours"]');
    else if (digit === "3") btn = q('[data-act="open-typed"]');
    else if (code === "KeyV") btn = q('[data-act="cert"]');
    else if (code === "KeyN") { ev.preventDefault(); stopClip(); goNext(followingKeys(li), liKey(li)); return; }
    if (btn) { ev.preventDefault(); setCurrent(li); btn.click(); }
  });

  /* ---------- השמעת מקום ---------- */
  /* נגן משותף (lab-player.js): פס צף, מהירות, עוצמה, הקשר, חזרה — כמו בדף השמיעה */
  let PLAYER = null;
  function playWindow(t0, t1, p) {
    if (t0 == null || !PLAYER) return;
    const n = p && p.ref_end != null && p.ref_start != null ? Math.max(1, p.ref_end - p.ref_start) : 1;
    PLAYER.playWindow(t0, t1, { key: p ? placeKey(p) : null, perWord: t1 != null ? (t1 - t0) / n : null });
  }
  /* ---------- הנגן הקטן שליד כל שאלה (09.12.2026) ---------- */
  function paintMini(t) {
    if (!PLAYER) return;
    const key = PLAYER.key(), w = PLAYER.win(), now = typeof t === "number" ? t : PLAYER.audio.currentTime;
    document.querySelectorAll("[data-qbar]").forEach(bar => {
      const on = key != null && bar.dataset.qbar === String(key) && w;
      const f = on ? Math.max(0, Math.min(1, (now - w[0]) / Math.max(0.01, w[1] - w[0]))) : 0;
      bar.classList.toggle("on", !!on);
      bar.firstElementChild.style.width = (f * 100) + "%"; bar.lastElementChild.style.insetInlineStart = (f * 100) + "%";
    });
    document.querySelectorAll("[data-qtime]").forEach(el => {
      const on = key != null && el.dataset.qtime === String(key) && w;
      if (on) el.textContent = fmtTime(now) + " / " + fmtTime(w[1]);
      else if (el.textContent.includes("/")) el.textContent = el.textContent.split(" / ")[0];
    });
  }
  let miniDrag = null;
  function miniSeek(ev, commit) {
    const bar = miniDrag; if (!bar || !PLAYER) return;
    const li = bar.closest("li.pc"); if (!li) return;
    const p = findPlace(li);
    if (PLAYER.key() !== placeKey(p) || !PLAYER.win()) { setCurrent(li); playWindow(p.t0, p.t1, p); }      // קודם הופכים את המקום לנוכחי
    const w = PLAYER.win(); if (!w) return;
    const box = bar.getBoundingClientRect(), f = Math.max(0, Math.min(1, (box.right - ev.clientX) / box.width));   // מימין לשמאל
    const t = w[0] + f * (w[1] - w[0]);
    if (!commit) { paintMini(t); return; }
    PLAYER.seekInWindow(t); if (!PLAYER.playing()) PLAYER.toggle();
    paintMini();
  }
  document.addEventListener("pointerdown", ev => {
    const bar = ev.target.closest && ev.target.closest("[data-qbar]"); if (!bar) return;
    miniDrag = bar; try { bar.setPointerCapture(ev.pointerId); } catch (e) { /* */ }
    miniSeek(ev, false);
  });
  document.addEventListener("pointermove", ev => { if (miniDrag) miniSeek(ev, false); });
  document.addEventListener("pointerup", ev => { if (!miniDrag) return; miniSeek(ev, true); miniDrag = null; });
  document.addEventListener("pointercancel", () => { miniDrag = null; });
  /* ---------- שמירת החלטה ---------- */
  function findPlace(li) { return LISTS[li.dataset.list][+li.dataset.i]; }
  async function onCardClick(ev) {
    const rw = ev.target.closest(".rw");
    if (rw) {                                  // מילה בתוך שורת נוסח — חלונית התיקון, ממולאת בנוסח הזה
      const li = rw.closest("li.pc"), row = rw.closest(".rrow"), p = findPlace(li);
      if (p.ref_start == null) return;
      const text = row.dataset.side === "pick" ? p.readings[+row.dataset.g].text : row.dataset.side === "theirs" ? p.theirs_text : p.ours_text;
      openPop(li, rw, p.spot_id != null ? { spot_id: p.spot_id } : { ref_start: p.ref_start, ref_end: p.ref_end }, text, seenOf(p, p.ref_start, p.ref_end));
      return;
    }
    const b = ev.target.closest("[data-act]");
    if (!b) return;
    const li = b.closest("li.pc");
    if (!li) return;
    const p = findPlace(li), c = corrFor(p), list = li.dataset.list;
    let act = b.dataset.act;
    if (act === "row") {                       // שורת נוסח: בחירה, ולחיצה שנייה על השורה שנבחרה — ביטול
      if (b.classList.contains("chosen") && c) act = "undo";
      else act = b.dataset.side;
    }
    setCurrent(li);
    if (act === "play") { playWindow(p.t0, p.t1, p); return; }
    if (act === "loop") { toggleLoop(li); return; }
    if (act === "pop") { if (PLAYER) PLAYER.openPop(b.dataset.pop, b); return; }
    const typed = li.querySelector(".typed");
    if (act === "open-typed") {
      typed.classList.remove("hidden");
      const inp = typed.querySelector("input");
      inp.value = c && !c.excluded ? c.new : p.truth; inp.focus(); return;
    }
    if (act === "typed-cancel") { typed.classList.add("hidden"); return; }
    if (act === "cert") {
      if (!c) { PENDING_CERT[placeKey(p)] = !PENDING_CERT[placeKey(p)]; rerenderAll(); return; }
      mutate(API + "ref/certain", { id: c.id, certain: !c.certain }, certFn(c.id, !c.certain), "certain", { span: c }); return;
    }
    if (act === "undo") { if (c) mutate(API + "ref/decide", { decision: "undo", id: c.id }, removeFn(c.id), "decide", { span: c }); return; }
    stopClip();                                // החלטה בזמן השמעה — עוצרים קודם
    let decision = act, text = "";
    if (act === "theirs") text = p.theirs_text || "";
    else if (act === "ours") text = p.ours_text || "";
    else if (act === "pick") text = p.readings[+b.dataset.g].text;
    else if (act === "ref") text = p.truth;
    else if (act === "typed-save") { decision = list === "multi" || list === "both" ? "typed" : "both_wrong"; text = typed.querySelector("input").value; }
    else if (act !== "unclear") return;
    const source = list === "multi" ? "השוואה לפי בחירה: " + (MULTI ? MULTI.names.join(", ") : "")
                                    : "השוואה חיצונית: " + (LAST_SOURCE || "שירות חיצוני");
    const certain = !!PENDING_CERT[placeKey(p)];
    const after = AUTO ? followingKeys(li) : null, fromKey = liKey(li);
    const seen = seenOf(p, p.ref_start, p.ref_end);
    mutate(API + "ref/decide", { decision, new: text, ref_start: p.ref_start, ref_end: p.ref_end, spot_id: p.spot_id, certain, source, ...(seen != null ? { seen } : {}) },
      decideFn(p, decision, text, certain), "decide", { span: { ref_start: p.ref_start, ref_end: p.ref_end, spot: p.spot_id } });
    if (after) goNext(after, fromKey);
  }
  function wireCards(box) {
    box.onclick = onCardClick;
    box.addEventListener("mousedown", onWordDown);
    box.addEventListener("mouseover", onWordOver);
    box.addEventListener("keydown", e => {
      const inp = e.target.closest(".typed input"); if (!inp) return;
      const li = inp.closest("li.pc");
      if (e.key === "Enter") { e.preventDefault(); li.querySelector('[data-act="typed-save"]').click(); }
      else if (e.key === "Escape") { e.preventDefault(); li.querySelector(".typed").classList.add("hidden"); }
    });
  }
  function rerenderAll() { renderEx(); renderMulti(); renderRef(); if (VIEWMODE === "focus") ensureFocus(); }

  /* ---------- כרטיס הסרגל ---------- */
  function renderRef() {
    const box = document.getElementById("refbox");
    if (!box) return;
    const n = REF.counts || {};
    const last = REF.last;
    let boardHtml = "";
    if (last && last.diff) {
      const tracks = Object.keys(Object.assign({}, last.board_before.holders, last.board_after.holders));
      boardHtml = `<div class="note"><b>${esc(last.message || "")}</b> ${last.stamp ? `<span class="muted small">(${esc(last.stamp)})</span>` : ""}
        מילים נספרות: ${num(last.board_before.words)} ← ${num(last.board_after.words)}. הציונים לפני ואחרי נספרו כל אחד מול הסרגל שלו בלבד.</div>
        ${tracks.map(t => { const a = (last.board_before.holders || {})[t], b = (last.board_after.holders || {})[t];
          return `<div class="small">${I("trophy")} <b>${esc(t)}</b>: השיא לפני — ${a ? esc(a.name) + " " + pct(a.percent) : "—"};
            השיא אחרי — ${b ? "<b>" + esc(b.name) + "</b> " + pct(b.percent) : "—"}</div>`; }).join("")}
        <div id="diffbox" style="margin-top:8px">${diffTable(last.diff, 12)}</div>`;
    }
    box.innerHTML = `<div class="refline"><span class="badge navy big">גרסת הסרגל: ${num(REF.version || 0)}</span>
        <span>${num(n.total || 0)} החלטות: <b>${num(n.certain || 0)} ודאיים</b>, ${num(n.likely || 0)} סבירים,
        ${num(n.excluded || 0)} לא ברורים (יצאו מהספירה); מתוכן ${num(n.changed || 0)} שינו מילים ו-${num(n.confirmed || 0)} אישרו את הסרגל.</span>
        ${CHANGED ? `<button class="lite" id="endsess">סיים את הסבב ורשום ביומן הלקחים</button>` : ""}</div>${boardHtml}`;
    const end = document.getElementById("endsess");
    if (end) end.onclick = async () => {
      try { const r = await api(API + "ref/session-end", { set: ITEM.set, item: ITEM.item, session: SESSION });
        end.outerHTML = `<span class="ok small">${r.logged ? "נרשם ביומן הלקחים." : "אין מה לרשום."}</span>`; CHANGED = 0; }
      catch (e) { end.insertAdjacentHTML("afterend", `<span class="err">${esc(e.message)}</span>`); }
    };
    const all = document.querySelector("#diffbox [data-all]");
    if (all) all.onclick = () => { document.getElementById("diffbox").innerHTML = diffTable(last.diff, 0); };
  }
  function diffTable(rows, limit) {
    const shown = limit ? rows.slice(0, limit) : rows;
    return `<table><tr><th>נוסח</th><th>מסלול</th><th>לפני</th><th>אחרי</th><th>שינוי</th></tr>${shown.map(r => `<tr>
      <td>${esc(r.name)}</td><td class="small muted">${esc(r.track || "")}</td>
      <td>${r.before_percent == null ? "—" : pct(r.before_percent) + ` <span class="small muted">(${num(r.before_correct)} מתוך ${num(r.before_words)})</span>`}</td>
      <td><b>${pct(r.percent)}</b> <span class="small muted">(${num(r.correct)} מתוך ${num(r.words)})</span></td>
      <td class="${(r.delta_percent || 0) > 0 ? "ok" : (r.delta_percent || 0) < 0 ? "no" : ""}"><span class="lab-delta">${r.delta_percent == null ? "—" : (r.delta_percent > 0 ? "+" : "") + r.delta_percent.toFixed(2)}</span></td></tr>`).join("")}</table>
      ${limit && rows.length > limit ? `<button class="lite" style="margin-top:6px" data-all>הצג את כל ${rows.length} הנוסחים</button>` : ""}`;
  }

  /* ---------- השוואה לפי בחירה ---------- */
  function candsHtml(cands) {
    if (!cands.length) return `<p class="muted">אין נוסחים להשוואה.</p>`;
    return `<div class="cands">${cands.map((c, i) => `<label class="cand"><input type="checkbox" value="${esc(c.name)}" ${i < 2 ? "checked" : ""}>
      <span>${esc(c.name)}<br><span class="small muted">${KIND[c.kind] || ""} · ${esc(c.track || "")} · ${pct(c.percent)}</span></span></label>`).join("")}</div>
      <div class="row" style="align-items:center"><div style="flex:0 0 auto"><button class="go" id="multigo">${I("list")}הצג מקומות שונים</button></div>
      <div id="multierr" class="err"></div></div>`;
  }
  async function runMulti() {
    const names = [...document.querySelectorAll(".cand input:checked")].map(x => x.value);
    const err = document.getElementById("multierr"), go = document.getElementById("multigo");
    err.textContent = "";
    if (names.length < 2) { err.textContent = "צריך לסמן לפחות שני נוסחים."; return; }
    go.disabled = true;
    try { MULTI = await api(API + "multi", { set: ITEM.set, item: ITEM.item, names }); MULTI_SHOWN = 20;
      if (!PENDING.length) { SERVER_CORR = MULTI.corrections; REF = { ...REF, counts: MULTI.counts, version: MULTI.version }; recompute(); }
      renderMulti(); }
    catch (e) { err.textContent = e.message; }
    go.disabled = false;
  }
  function renderMulti() {
    const box = document.getElementById("multiout");
    if (!box || !MULTI) return;
    LISTS.multi = MULTI.places;
    const sevOk = p => { const l = p.severity ? p.severity.level : 2;
      return MULTI_SEV === "all" || (MULTI_SEV === "sub" ? l >= 1 && l <= 3 : String(l) === MULTI_SEV); };   // משמעותיים: הכי חמור, מהותי, בינוני
    const items = MULTI.places.map((p, i) => [p, i]).filter(([p]) => passFilter(p, MULTI_FILTER) && sevOk(p));
    const done = MULTI.places.filter(p => corrFor(p)).length;
    const cnt = l => MULTI.places.filter(p => (p.severity ? p.severity.level : 2) === l).length;
    const shown = items.slice(0, MULTI_SHOWN);
    box.innerHTML = `<div class="tools"><b>${num(MULTI.places.length)} מקומות שונים, ${num(done)} הוכרעו</b>
        ${filterSelect("mflt", MULTI_FILTER)}
        <label class="small">דרגה: <select id="msev">${[["sub", `משמעותיים בלבד (${num(cnt(1) + cnt(2) + cnt(3))})`], ["1", `1 · הכי חמור (${num(cnt(1))})`],
          ["2", `2 · מהותי (${num(cnt(2))})`], ["3", `3 · בינוני — שתי אותיות, או מילה קטנה שחסרה (${num(cnt(3))})`], ["4", `4 · קל — אות אחת, מילה קטנה, תחילית (${num(cnt(4))})`],
          ["0", `לא מהותי — פסיק, קו, כתיב (${num(cnt(0))})`], ["all", "הכול"]]
          .map(([v, t]) => `<option value="${v}" ${MULTI_SEV === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>
        <span class="muted small">לפי סדר הזמן בהקלטה. נוסחים זהים מקובצים יחד.</span></div>
      ${items.length ? `<ul class="ex">${shown.map(([p, i]) => multiCard(p, i)).join("")}</ul>` : `<p class="muted">אין מקומות בסינון הזה.</p>`}
      ${items.length > shown.length ? `<div class="row"><button class="lite" id="mmore">הצג עוד 20</button>
        <button class="lite" id="mall">הצג את כל המקומות (${num(items.length)})</button></div>` : ""}`;
    document.getElementById("mflt").onchange = e => { MULTI_FILTER = e.target.value; MULTI_SHOWN = 20; renderMulti(); };
    document.getElementById("msev").onchange = e => { MULTI_SEV = e.target.value; MULTI_SHOWN = 20; renderMulti(); };
    const more = document.getElementById("mmore"), all = document.getElementById("mall");
    if (more) more.onclick = () => { MULTI_SHOWN += 20; renderMulti(); };
    if (all) all.onclick = () => { MULTI_SHOWN = 1e9; renderMulti(); };
  }

  function historyHtml(hist) {
    if (!hist.length) return `<p class="muted">עדיין לא הוגש תמלול חיצוני להקלטה הזאת.</p>`;
    return `<table><tr><th>מתי</th><th>שירות</th><th>נכונות</th><th>אחוז</th><th>מול השיא</th><th></th></tr>${hist.map(h => `<tr>
      <td class="small">${esc(h.stamp)}</td><td>${esc(h.source)}${h.overlap ? `<span class="badge">בסיכון לחפיפה</span>` : ""}</td>
      <td>${h.correct == null ? "—" : num(h.correct) + " מתוך " + num(h.words)}</td><td><b>${pct(h.percent)}</b></td><td>${esc(h.verdict || "—")}</td>
      <td><button class="lite" data-h="${esc(h.file)}">הצג</button></td></tr>`).join("")}</table>`;
  }
  async function itemExt() {
    const d = await (PRE.ext || api(`${API}item?set=${enc(SID)}&item=${enc(IID)}`));
    PRE.ext = null;
    ITEM = d;
    document.getElementById("p-decide").innerHTML = `${autoBox()}
      <div class="lab-card" id="refcard"><h3 style="margin-top:0">${I("scale")}הסרגל של ההקלטה</h3>
        <div class="muted small">כשמתברר שהסרגל עצמו טעה (למשל כשכל המנועים שלנו טעו יחד במילה שאף פעם לא נשמעה), מחליטים על המקום
          בכרטיסים למטה. ההחלטות נשמרות בנפרד; הסרגל המקורי לא משתנה. אחרי כל החלטה כל הנוסחים של ההקלטה נספרים מחדש מול הסרגל
          המתוקן, והשיא נקבע מחדש עליו בלבד — ציונים מסרגל ישן ומסרגל חדש אינם מתערבבים.</div>
        ${(d.notes || []).map(n => `<div class="note">${esc(n)}</div>`).join("")}
        <div id="refbox" style="margin-top:10px"></div>
        <details class="lab-more" style="margin-top:10px" id="logwrap"><summary>היסטוריית הכרעות — כל הכרעה, ביטול וביצוע שוב, החדשה ראשונה</summary>
          <div id="logbox" style="margin-top:8px"></div></details></div>
      <div class="note" id="decidehint">כדי לראות את המקומות שבהם "מי צדק" — בוחרים הגשה קודמת בטבלה למטה, או מוסיפים נוסח בלשונית
        <a href="#add">הוספת נוסח</a>. כדי להשוות כמה נוסחים שלנו זה מול זה — <a href="#multi">השוואה לפי בחירה</a>.</div>
      <div class="lab-card hidden" id="result" style="margin-top:14px"></div>
      <h2 class="lab-h2">${I("clock")}הגשות קודמות</h2><div class="lab-card" id="hist">${historyHtml(d.history)}</div>`;
    document.getElementById("p-add").innerHTML = `<div class="lab-card"><h3 style="margin-top:0">${I("up")}התמלול של השירות</h3>
      <div class="muted small">אפשר להדביק טקסט, או לגרור קובץ: טקסט, וורד, כתוביות או ג'ייסון. זמנים ומספרי שורות יוסרו לבד.
        ${d.set === "plain-30" && d.item === "all" ? "בשלושים הקטעים: שורה אחת לכל קטע, לפי הסדר (או שם הקטע בתחילת השורה) — אז כל קטע נספר לבד, בדיוק כמו אצלנו." : ""}</div>
      <div class="drop" id="drop">${I("up")} גרור לכאן קובץ, או <u>לחץ לבחירת קובץ</u><input type="file" id="file" class="hidden" accept=".txt,.docx,.srt,.vtt,.json,text/plain"></div>
      <textarea id="text" placeholder="הדבק כאן את התמלול…"></textarea>
      <div class="row"><div><label><b>שם השירות</b></label><input type="text" id="source" maxlength="80" placeholder="למשל: השירות של חברה מסוימת"></div>
        <div style="flex:0 0 auto"><button class="go" id="go">${I("scale")}השווה</button></div></div>
      <label class="cb"><input type="checkbox" id="overlap" ${d.overlap ? "checked" : ""}><span><b>ייתכן שהשירות התאמן על ההקלטה הזאת</b><br>
        <span class="muted small">${esc(d.overlap_why)} תוצאה מסומנת מוצגת כרגיל, אבל אינה נכנסת לשיא.</span></span></label>
      <div id="err" class="err"></div>
      <p class="muted small">אחרי ההשוואה התוצאה נפתחת בלשונית "הכרעות על הסרגל", עם המקומות שבהם הם צדקו ואנחנו טעינו, ולהפך.</p></div>`;
    document.getElementById("p-multi").innerHTML = `${autoBox()}<div class="lab-card"><h3 style="margin-top:0">${I("list")}השוואה לפי בחירה</h3>
      <div class="muted small">מסמנים שניים או יותר מכל הנוסחים של ההקלטה (המנועים שלנו, התיקונים, מעבדת ההנחיות והגשות חיצוניות),
        ורואים את כל המקומות שבהם הם שונים זה מזה — עם הנוסח של הסרגל, השמעה, והחלטה שנשמרת באותו קובץ תיקונים של הסרגל.</div>
      <div id="multipick" style="margin-top:10px">${candsHtml(d.candidates || [])}</div></div>
      <div id="multiout" style="margin-top:12px"></div>`;
    REF = d.ref || REF;
    SERVER_CORR = REF.corrections || [];
    renderRef();
    loadLog();
    wireViewBar(main); applyView();
    document.getElementById("undobtn").onclick = doUndo;
    document.getElementById("redobtn").onclick = doRedo;
    const mg = document.getElementById("multigo");
    if (mg) mg.onclick = runMulti;
    wireCards(document.getElementById("multiout"));
    document.querySelectorAll(".autonext").forEach(cb => { cb.onchange = e => setAuto(e.target.checked); });
    setAuto(AUTO);
    wireHistory();
    const drop = document.getElementById("drop"), file = document.getElementById("file");
    drop.onclick = () => file.click();
    ["dragenter", "dragover"].forEach(e => drop.addEventListener(e, ev => { ev.preventDefault(); drop.classList.add("over"); }));
    ["dragleave", "drop"].forEach(e => drop.addEventListener(e, ev => { ev.preventDefault(); drop.classList.remove("over"); }));
    drop.addEventListener("drop", ev => { if (ev.dataTransfer.files[0]) readFile(ev.dataTransfer.files[0]); });
    file.onchange = () => { if (file.files[0]) readFile(file.files[0]); };
    document.getElementById("go").onclick = submit;
  }
  function wireHistory() {
    document.querySelectorAll("[data-h]").forEach(b => b.onclick = async () => {
      try {
        const e = await api(`${API}history-entry?set=${enc(ITEM.set)}&item=${enc(ITEM.item)}&file=${enc(b.dataset.h)}`);
        LAST_TEXT = e.text || ""; LAST_SOURCE = e.source || ""; EX_ALL = false;
        document.getElementById("decidehint").classList.add("hidden");
        showResult(e.result, e.stamp); document.getElementById("result").scrollIntoView({ behavior: "smooth" });
      } catch (err) { document.getElementById("err").textContent = err.message; }
    });
  }
  function readFile(f) {
    const err = document.getElementById("err"); err.textContent = "";
    if (f.size > 20 * 1024 * 1024) { err.textContent = "הקובץ גדול מדי (עד 20 מגה)."; return; }
    const r = new FileReader();
    r.onload = async () => {
      try {
        const out = await api(API + "parse", { name: f.name, data: String(r.result).split(",")[1] || "" });
        document.getElementById("text").value = out.text;
        document.getElementById("drop").innerHTML = `${I("check")} נקרא: ${esc(f.name)} · ${esc(out.format)} · ${num(out.words)} מילים`;
      } catch (e) { err.textContent = e.message; }
    };
    r.readAsDataURL(f);
  }
  async function submit() {
    const err = document.getElementById("err"), go = document.getElementById("go");
    const text = document.getElementById("text").value, source = document.getElementById("source").value.trim();
    err.textContent = "";
    if (!text.trim()) { err.textContent = "אין טקסט להשוואה."; return; }
    if (!source) { err.textContent = "כתוב את שם השירות."; return; }
    go.disabled = true; go.innerHTML = I("clock") + "משווה…";
    try {
      const res = await api(API + "score", { set: ITEM.set, item: ITEM.item, text, source, overlap: document.getElementById("overlap").checked, dry_run: DRY });
      LAST_TEXT = text; LAST_SOURCE = source;
      document.getElementById("decidehint").classList.add("hidden");
      SHOW_TAB("decide");
      showResult(res);
      document.getElementById("result").scrollIntoView({ behavior: "smooth" });
      if (!DRY) {
        const d = await api(`${API}item?set=${enc(ITEM.set)}&item=${enc(ITEM.item)}`);
        ITEM.candidates = d.candidates;
        document.getElementById("hist").innerHTML = historyHtml(d.history); wireHistory();
      }
    } catch (e) { err.textContent = e.message; }
    go.disabled = false; go.innerHTML = I("scale") + "השווה";
  }
  window.addEventListener("pagehide", () => {
    if (!CHANGED || !ITEM) return;
    fetch(API + "ref/session-end", { method: "POST", keepalive: true, headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ set: ITEM.set, item: ITEM.item, session: SESSION }) }).catch(() => {});
  });

  start().catch(Lab.fail);
})();
