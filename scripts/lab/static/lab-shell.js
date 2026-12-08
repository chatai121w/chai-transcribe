/* ======================================================================
   המעטפת המשותפת של דפי מרכז הבדיקות (08.12.2026; סרגל צד — 09.12.2026)

   סרגל צד קבוע מימין: שם וסמל, חיפוש הקלטות, ראשי · מבחנים (עץ: כל מבחן ← ההקלטות שלו, עם תווית קטנה של השיא
   או של ההתקדמות בשמיעה, וההקלטה הנוכחית מודגשת) · תור בדיקה (עם מספר) · הנחיות · בדיקה בטלפון · היסטוריה,
   ובתחתית — הגדרות תצוגה. אפשר לכווץ לפס סמלים (נשמר בדפדפן). מתחת ל-1000 פיקסלים הסרגל הופך למגירה.
   פס עליון דק: מיקום (פירורי לחם) ופעולות של הדף בלבד.

   מהירות: הסרגל מצויר מיד מהעותק האחרון ששמור בדפדפן, ומתעדכן ברקע מ-/lab/api/nav.
   עזרים לדפים: Lab.api, Lab.cached (עותק שמור + עדכון), Lab.setCrumbs, Lab.actions, Lab.tabs, Lab.skeleton ...
   ====================================================================== */
(function () {
  "use strict";
  const U = window.LabUI;
  const VIEW = document.body.dataset.view;
  const root = document.documentElement;
  const SIDE_KEY = "lab-side", OPEN_KEY = "lab-side-open", NAV_KEY = "lab-nav-cache";
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pct = x => x == null ? "—" : (Math.round(x * 100) / 100).toFixed(2) + "%";
  const num = x => x == null ? "—" : Number(x).toLocaleString("he-IL");
  const enc = encodeURIComponent;
  const store = {
    get(k) { try { return JSON.parse(localStorage.getItem(k)); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* מלא — לא חשוב */ } },
  };

  /* ---------- איפה אנחנו ---------- */
  const PATH = location.pathname.split("/").filter(Boolean).map(decodeURIComponent);
  const HERE = { set: VIEW === "set" ? PATH[2] : VIEW === "item" ? PATH[2] : null, item: VIEW === "item" ? PATH[3] : null };
  const SECTION = { home: "home", sets: "sets", set: "sets", item: "sets", prompts: "prompts", history: "history", queue: "queue", phone: "phone", scores: "scores", eleven: "eleven", flip: "flip", keys: "keys" }[VIEW];
  const LINKS = [
    ["home", "/lab/", "home", "ראשי"],
    ["sets", "/lab/sets/", "chart", "מבחנים"],
    ["queue", "/lab/queue/", "list", "תור בדיקה"],
    ["prompts", "/lab/prompts/", "note", "הנחיות"],
    ["phone", "/lab/phone/", "phone", "בדיקה בטלפון"],
    ["scores", "/lab/scores/", "trophy", "איזה מנוע צדק"],
    ["eleven", "/lab/eleven/", "flask", "בדיקת אילבן-לאבס"],
    ["flip", "/lab/flip/", "scale", "ניסוי היפוך עם גמיני"],
    ["keys", "/lab/keys/", "shield", "מפתחות גוגל"],
    ["history", "/lab/history/", "history", "היסטוריה"],
  ];

  /* ---------- פנייה לשרת ---------- */
  async function api(path, body) {
    const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
    const j = await r.json().catch(() => ({ error: "תשובה לא תקינה מהשרת" }));
    if (!r.ok) { const e = new Error(j.error || ("שגיאה " + r.status)); e.status = r.status; e.data = j; throw e; }
    return j;
  }
  /** עותק שמור + עדכון: onData נקרא מיד עם העותק האחרון מהדפדפן (אם יש), ושוב כשהתשובה הטרייה מגיעה
      (רק אם היא שונה). מחזיר הבטחה לנתונים הטריים. */
  function cached(path, onData) {
    const key = "lab-cache:" + path;
    const old = store.get(key);
    let oldText = null;
    if (old && old.data) { oldText = JSON.stringify(old.data); try { onData(old.data, true); } catch (e) { console.error(e); } }
    return api(path).then(d => {
      const text = JSON.stringify(d);
      if (text !== oldText) { store.set(key, { at: Date.now(), data: d }); onData(d, false); }
      return d;
    });
  }

  /** "2026-12-08 17:22:17" או "20261208-172217" → "08.12.2026 17:22" */
  function date(s) {
    if (s == null || s === "") return "";
    if (typeof s === "number") { const d = new Date(s * 1000); return d.toLocaleDateString("he-IL") + " " + d.toTimeString().slice(0, 5); }
    const m = String(s).match(/^(\d{4})-?(\d\d)-?(\d\d)[ T-]?(\d\d)?:?(\d\d)?/);
    return m ? `${m[3]}.${m[2]}.${m[1]}${m[4] ? " " + m[4] + ":" + m[5] : ""}` : String(s);
  }
  function verdictBadge(v) {
    if (!v) return "";
    if (v === "מחזיק בשיא" || v === "שיא חדש") return U.badge("record", v);
    if (v === "מתחת לשיא" || v === "נפסל") return U.badge("below", v);
    if (v === "בתוך הרעש" || v === "שווה לשיא" || v === "לא הוכרע") return U.badge("noise", v);
    if (v === "אומץ" || v === "עבר אישור") return U.badge("sure", v);
    return U.badge("kind", v);
  }

  /* =================================================================== סרגל הצד */
  const side = document.getElementById("side");
  let NAV = (store.get(NAV_KEY) || {}).data || null;
  let OPEN = store.get(OPEN_KEY) || {};
  let QUERY = "";
  if (HERE.set) OPEN[HERE.set] = true;
  if (OPEN.__sets === undefined) OPEN.__sets = true;

  function chip(it) {
    if (it.record) return `<span class="lab-nchip" title="השיא הנקי (${esc(it.record.track)}): ${esc(it.record.name || "")}">${pct(it.record.percent)}</span>`;
    if (it.listen) return `<span class="lab-nchip" title="הוכרעו בשמיעה">${num(it.listen.decided)}/${num(it.listen.total)}</span>`;
    return "";
  }
  function itemRow(s, it) {
    const cur = HERE.item && s.set === HERE.set && (it.id === HERE.item);
    const lp = it.listen && it.listen.total ? Math.round(100 * it.listen.decided / it.listen.total) : null;
    return `<a class="lab-nitem${cur ? " cur" : ""}" href="${esc(it.href)}" ${cur ? 'aria-current="page"' : ""} data-q="${esc((it.title + " " + it.id + " " + s.title).toLowerCase())}"
      title="${esc(it.title)}${it.queue ? " · " + num(it.queue) + " בתור הבדיקה" : ""}${it.listen ? " · הוכרעו בשמיעה " + num(it.listen.decided) + " מתוך " + num(it.listen.total) : ""}">
      <span class="lab-nitem-t">${esc(it.title)}</span>${chip(it)}${lp != null ? `<i class="lab-nline" style="--p:${lp}%"></i>` : ""}</a>`;
  }
  function treeHtml() {
    if (!NAV) return `<div class="lab-side-skel sm"><span class="lab-skel"></span><span class="lab-skel"></span><span class="lab-skel"></span></div>`;
    const q = QUERY.trim().toLowerCase();
    const sets = NAV.sets.map(s => {
      const items = q ? s.items.filter(it => (it.title + " " + it.id + " " + s.title).toLowerCase().includes(q)) : s.items;
      if (q && !items.length) return "";
      const open = q || OPEN[s.set];
      return `<div class="lab-nset${open ? " open" : ""}${HERE.set === s.set && !HERE.item ? " cur" : ""}" data-set="${esc(s.set)}">
        <div class="lab-nset-h"><button type="button" class="lab-ntoggle" data-toggle="${esc(s.set)}" aria-expanded="${open ? "true" : "false"}"
            aria-label="${open ? "לסגור" : "לפתוח"} את ${esc(s.title)}">${U.icon("down")}</button>
          <a href="${esc(s.href)}" class="lab-nset-t" ${HERE.set === s.set && !HERE.item ? 'aria-current="page"' : ""}>${esc(s.title)}</a>
          <span class="lab-ncount">${num(s.items.length)}</span></div>
        ${open ? `<div class="lab-nitems">${items.map(it => itemRow(s, it)).join("")}</div>` : ""}</div>`;
    }).join("");
    return sets || `<p class="lab-nempty">אין הקלטה בשם הזה.</p>`;
  }
  function linkHtml([k, href, ic, t]) {
    const on = SECTION === k;
    const count = k === "queue" && NAV && NAV.queue ? `<span class="lab-ncount${NAV.queue.total ? " hot" : ""}">${NAV.queue.building ? "…" : num(NAV.queue.total)}</span>` : "";
    const tog = k === "sets" ? `<button type="button" class="lab-ntoggle big" data-toggle="__sets" aria-expanded="${OPEN.__sets ? "true" : "false"}"
      aria-label="${OPEN.__sets ? "לסגור" : "לפתוח"} את רשימת המבחנים">${U.icon("down")}</button>` : "";
    return `<div class="lab-nrow${on ? " on" : ""}"><a class="lab-nlink" href="${href}" ${on && (VIEW !== "item" && VIEW !== "set") ? 'aria-current="page"' : ""} title="${t}">
      <span class="lab-nic">${U.icon(ic)}</span><span class="lab-nlabel">${t}</span>${count}</a>${tog}</div>
      ${k === "sets" ? `<div class="lab-tree${OPEN.__sets ? "" : " closed"}" id="labtree">${treeHtml()}</div>` : ""}`;
  }
  function paintSide() {
    const searchVal = QUERY;
    const hadFocus = document.activeElement && document.activeElement.id === "labsearch";
    const scroll = (side.querySelector(".lab-side-nav") || {}).scrollTop || 0;
    side.innerHTML = `<div class="lab-side-head">
        <a class="lab-side-brand" href="/lab/" title="מרכז הבדיקות"><span class="lab-side-logo">${U.icon("flask")}</span>
          <span class="lab-side-name">מרכז הבדיקות<small>תמלול שיעורים</small></span></a>
        <button type="button" class="lab-side-btn" id="railbtn" title="לכווץ או לפתוח את סרגל הצד" aria-label="לכווץ או לפתוח את סרגל הצד"
          aria-pressed="${root.dataset.side === "rail" ? "true" : "false"}">${U.icon("rail")}</button></div>
      <div class="lab-side-search"><label class="lab-search">${U.icon("search")}<input id="labsearch" type="search" placeholder="חיפוש הקלטה…"
        aria-label="חיפוש הקלטה לפי שם" value="${esc(searchVal)}" autocomplete="off"></label></div>
      <nav class="lab-side-nav" aria-label="אזורי מרכז הבדיקות">${LINKS.map(linkHtml).join("")}</nav>
      <div class="lab-side-foot"><button type="button" class="lab-nlink lab-nbtn" id="lookbtn" title="הגדרות תצוגה"><span class="lab-nic">${U.icon("sliders")}</span>
        <span class="lab-nlabel">הגדרות תצוגה</span></button></div>`;
    U.mountSettings(document.getElementById("lookbtn"));
    const navEl = side.querySelector(".lab-side-nav");
    navEl.scrollTop = scroll;
    if (hadFocus) { const s = document.getElementById("labsearch"); s.focus(); s.setSelectionRange(s.value.length, s.value.length); }
    const cur = side.querySelector(".lab-nitem.cur");
    if (cur && !paintSide.scrolled) { paintSide.scrolled = true; cur.scrollIntoView({ block: "nearest" }); }
  }
  function repaintTree() {
    const t = document.getElementById("labtree");
    if (t) t.innerHTML = treeHtml(); else paintSide();
  }
  side.addEventListener("click", e => {
    const tog = e.target.closest("[data-toggle]");
    if (tog) {
      const k = tog.dataset.toggle;
      OPEN[k] = !OPEN[k]; store.set(OPEN_KEY, OPEN);
      if (root.dataset.side === "rail" && k === "__sets") { setRail(false); return; }
      paintSide(); side.querySelector(`[data-toggle="${CSS.escape(k)}"]`).focus();
      return;
    }
    if (e.target.closest("#railbtn")) { setRail(root.dataset.side !== "rail"); return; }
    if (root.dataset.side === "rail" && e.target.closest(".lab-side-search")) { setRail(false); setTimeout(() => document.getElementById("labsearch").focus(), 0); }
  });
  side.addEventListener("input", e => {
    if (e.target.id !== "labsearch") return;
    QUERY = e.target.value;
    if (QUERY && !OPEN.__sets) { OPEN.__sets = true; paintSide(); return; }
    repaintTree();
  });
  side.addEventListener("keydown", e => {
    if (e.target.id === "labsearch" && e.key === "Enter") {
      const first = side.querySelector(".lab-nitem");
      if (first) location.href = first.getAttribute("href");
    }
    if (e.target.id === "labsearch" && e.key === "Escape" && QUERY) { QUERY = ""; e.target.value = ""; repaintTree(); e.stopPropagation(); }
  });
  document.addEventListener("keydown", e => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.code === "KeyK") {        // Ctrl+K — חיפוש הקלטה
      e.preventDefault();
      if (root.dataset.side === "rail") setRail(false);
      if (isNarrow()) openDrawer(true);
      const s = document.getElementById("labsearch"); if (s) { s.focus(); s.select(); }
    }
  });
  function setRail(on) {
    if (on) root.dataset.side = "rail"; else delete root.dataset.side;
    try { localStorage.setItem(SIDE_KEY, on ? "rail" : "full"); } catch (e) { /* */ }
    paintSide();
  }

  /* ---------- מגירה במסכים צרים ---------- */
  const scrim = document.getElementById("scrim");
  const narrowQ = matchMedia("(max-width: 1023px)");
  const isNarrow = () => narrowQ.matches;
  function openDrawer(on) {
    root.classList.toggle("lab-drawer-open", on);
    scrim.hidden = !on;
    const b = document.getElementById("drawerbtn"); if (b) b.setAttribute("aria-expanded", on ? "true" : "false");
  }
  scrim.addEventListener("click", () => openDrawer(false));
  document.addEventListener("keydown", e => { if (e.key === "Escape" && root.classList.contains("lab-drawer-open")) openDrawer(false); });
  narrowQ.addEventListener("change", () => openDrawer(false));

  function refreshNav() {
    return api("/lab/api/nav").then(d => {
      const changed = JSON.stringify(d) !== JSON.stringify(NAV);
      NAV = d; store.set(NAV_KEY, { at: Date.now(), data: d });
      if (changed) paintSide();
      navWaiters.splice(0).forEach(fn => fn(d));
      return d;
    }).catch(() => NAV);
  }
  const navWaiters = [];
  /** פרטי ההקלטה מהסרגל (מיד, מהעותק השמור) — לכותרת של דף ההקלטה לפני שהנתונים מגיעים */
  function navItem(setId, itemId) {
    if (!NAV) return null;
    const s = NAV.sets.find(x => x.set === setId);
    const it = s && s.items.find(x => x.id === itemId);
    return it ? { ...it, set_title: s.title } : (s ? { set_title: s.title } : null);
  }
  function onNav(fn) { if (NAV) fn(NAV); navWaiters.push(fn); }

  /* =================================================================== הפס העליון */
  const top = document.getElementById("labtop");
  top.innerHTML = `<div class="lab-top-in">
    <button class="lab-side-btn lab-drawer-btn" type="button" id="drawerbtn" aria-label="תפריט" aria-controls="side" aria-expanded="false">${U.icon("menu")}</button>
    <nav class="lab-crumbs" id="crumbs" aria-label="מיקום"></nav>
    <span class="lab-grow"></span>
    <div class="lab-actions" id="topactions"></div></div>`;
  document.getElementById("drawerbtn").addEventListener("click", () => openDrawer(!root.classList.contains("lab-drawer-open")));
  const TITLES = { home: "ראשי", sets: "מבחנים", prompts: "מעבדת ההנחיות", history: "היסטוריה", queue: "תור בדיקה", phone: "בדיקה בטלפון", scores: "איזה מנוע צדק", eleven: "בדיקת אילבן-לאבס", flip: "ניסוי היפוך עם גמיני", keys: "מפתחות גוגל" };
  function setCrumbs(parts) {
    const all = [["מרכז הבדיקות", VIEW === "home" ? null : "/lab/"], ...parts];
    document.getElementById("crumbs").innerHTML = all.map(([t, href], i) => (href && i < all.length - 1 ? `<a href="${href}">${esc(t)}</a>` : `<span${i === all.length - 1 ? ' aria-current="page"' : ""}>${esc(t)}</span>`))
      .join(`<span class="lab-crumb-sep">${U.icon("next")}</span>`);
  }
  if (VIEW !== "item" && VIEW !== "set") setCrumbs(VIEW === "home" ? [] : [[TITLES[VIEW] || ""]]);
  /** תאימות לדפים הקיימים: המיקום עבר לפס העליון, ולכן לא מוחזר HTML לתוך הדף */
  function crumbs(parts) { setCrumbs(parts); return ""; }

  paintSide();
  refreshNav();
  setInterval(() => { if (!document.hidden) refreshNav(); }, 60000);

  /* =================================================================== עזרים לדפים */
  function fail(e) {
    document.getElementById("main").innerHTML = `<div class="lab-note warn">${U.icon("warn")}<div>${esc(e.message || e)}</div></div>`;
  }
  /** שלד זמני בזמן שהנתונים בדרך: "cards" (כרטיסים), "table" (טבלה), "lines" (שורות) */
  function skeleton(kind, n) {
    n = n || 3;
    if (kind === "cards") return `<div class="lab-skel-grid">${"<span class=\"lab-skel\"></span>".repeat(n)}</div>`;
    if (kind === "table") return `<div class="lab-skel-table">${"<span class=\"lab-skel\"></span>".repeat(n + 4)}</div>`;
    return `<div class="lab-skel-lines">${"<span class=\"lab-skel\"></span>".repeat(n)}</div>`;
  }
  /** לשוניות בתוך דף: כפתורים עם role=tab, והלשונית הפתוחה נשמרת בכתובת (#שם).
      opts.remember — מפתח לזכירת הלשונית האחרונה (כשאין # בכתובת); opts.fallback — ברירת המחדל */
  function tabs(rootEl, onShow, opts) {
    opts = opts || {};
    const btns = [...rootEl.querySelectorAll('[role="tab"]')];
    const mem = opts.remember ? (store.get("lab-tabs") || {}) : null;
    function show(key, focus) {
      btns.forEach(b => {
        const on = b.dataset.tab === key;
        b.setAttribute("aria-selected", on ? "true" : "false");
        b.tabIndex = on ? 0 : -1;
        const panel = document.getElementById(b.getAttribute("aria-controls"));
        if (panel) panel.hidden = !on;
        if (on && focus) b.focus();
      });
      if (location.hash.slice(1) !== key) history.replaceState(null, "", "#" + key);
      if (mem) { mem[opts.remember] = key; store.set("lab-tabs", mem); }
      if (onShow) onShow(key);
    }
    btns.forEach((b, i) => {
      b.addEventListener("click", () => show(b.dataset.tab));
      b.addEventListener("keydown", e => {
        const d = e.key === "ArrowLeft" ? 1 : e.key === "ArrowRight" ? -1 : 0;   // מימין לשמאל
        if (d) { e.preventDefault(); const n = btns[(i + d + btns.length) % btns.length]; show(n.dataset.tab, true); }
      });
    });
    const has = k => btns.some(b => b.dataset.tab === k);
    const want = location.hash.slice(1);
    // לשונית שמתחילה לנגן מעצמה (שמיעה והכרעה) לא נפתחת לבד בכניסה הבאה — רק כשבוחרים בה או מה-# בכתובת
    const remembered = mem && !(opts.noRestore || []).includes(mem[opts.remember]) ? mem[opts.remember] : null;
    show(has(want) ? want : has(remembered) ? remembered : has(opts.fallback) ? opts.fallback : btns[0].dataset.tab);
    window.addEventListener("hashchange", () => { const k = location.hash.slice(1); if (has(k)) show(k); });
    return show;
  }

  window.Lab = { VIEW, HERE, api, cached, esc, pct, num, enc, date, verdictBadge, crumbs, setCrumbs, fail, tabs, skeleton,
    navItem, onNav, refreshNav, store, actions: document.getElementById("topactions"),
    icon: U.icon, badge: U.badge, progress: U.progress };
})();
