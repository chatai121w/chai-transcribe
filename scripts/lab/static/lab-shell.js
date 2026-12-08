/* ======================================================================
   המעטפת המשותפת של דפי מרכז הבדיקות (08.12.2026): הפס העליון עם הלשוניות, כפתור ההגדרות,
   ועזרים קטנים (פנייה לשרת, מספרים, תאריכים). כל דף טוען את הקובץ הזה ואחריו את הקובץ שלו.
   ====================================================================== */
(function () {
  "use strict";
  const U = window.LabUI;
  const VIEW = document.body.dataset.view;
  const TABS = [
    ["home", "/lab/", "home", "ראשי"],
    ["sets", "/lab/sets/", "chart", "מבחנים"],
    ["prompts", "/lab/prompts/", "note", "הנחיות"],
    ["history", "/lab/history/", "history", "היסטוריה"],
  ];
  const ACTIVE = { home: "home", sets: "sets", set: "sets", item: "sets", prompts: "prompts", history: "history" }[VIEW];

  const top = document.getElementById("labtop");
  top.innerHTML = `<div class="lab-top-in">
    <a class="lab-brand" href="/lab/"><span class="lab-logo">${U.icon("flask")}</span>מרכז הבדיקות<span class="lab-wide lab-muted" style="font-weight:400;font-size:14px">· תמלול שיעורים</span></a>
    <nav class="lab-tabs" aria-label="אזורי מרכז הבדיקות">${TABS.map(([k, href, ic, t]) =>
      `<a class="lab-tab" href="${href}" ${k === ACTIVE ? 'aria-current="page"' : ""}>${U.icon(ic)}${t}</a>`).join("")}</nav>
    <span class="lab-grow"></span>
    <div class="lab-actions" id="topactions"><span class="lab-sep" aria-hidden="true"></span>
      <button class="lab-ibtn" type="button" id="lookbtn">${U.icon("sliders")}</button></div></div>`;
  U.mountSettings(document.getElementById("lookbtn"));

  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pct = x => x == null ? "—" : (Math.round(x * 100) / 100).toFixed(2) + "%";
  const num = x => x == null ? "—" : Number(x).toLocaleString("he-IL");
  const enc = encodeURIComponent;

  async function api(path, body) {
    const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
    const j = await r.json().catch(() => ({ error: "תשובה לא תקינה מהשרת" }));
    if (!r.ok) { const e = new Error(j.error || ("שגיאה " + r.status)); e.status = r.status; e.data = j; throw e; }
    return j;
  }
  /** "2026-12-08 17:22:17" או "20261208-172217" → "08.12.2026 17:22" */
  function date(s) {
    if (s == null || s === "") return "";
    if (typeof s === "number") { const d = new Date(s * 1000); return d.toLocaleDateString("he-IL") + " " + d.toTimeString().slice(0, 5); }
    let m = String(s).match(/^(\d{4})-?(\d\d)-?(\d\d)[ T-]?(\d\d)?:?(\d\d)?/);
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
  function crumbs(parts) {
    return `<nav class="lab-crumbs" aria-label="מיקום">${parts.map(([t, href]) => href ? `<a href="${href}">${esc(t)}</a>` : `<span>${esc(t)}</span>`)
      .join(`<span class="lab-crumb-sep">${U.icon("next")}</span>`)}</nav>`;
  }
  function fail(e) {
    document.getElementById("main").innerHTML = `<div class="lab-note warn">${U.icon("warn")}<div>${esc(e.message || e)}</div></div>`;
  }
  /** לשוניות בתוך דף: כפתורים עם role=tab, והלשונית הפתוחה נשמרת בכתובת (#שם) */
  function tabs(root, onShow) {
    const btns = [...root.querySelectorAll('[role="tab"]')];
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
      if (onShow) onShow(key);
    }
    btns.forEach((b, i) => {
      b.addEventListener("click", () => show(b.dataset.tab));
      b.addEventListener("keydown", e => {
        const d = e.key === "ArrowLeft" ? 1 : e.key === "ArrowRight" ? -1 : 0;   // מימין לשמאל
        if (d) { e.preventDefault(); const n = btns[(i + d + btns.length) % btns.length]; show(n.dataset.tab, true); }
      });
    });
    const want = location.hash.slice(1);
    show(btns.some(b => b.dataset.tab === want) ? want : btns[0].dataset.tab);
    window.addEventListener("hashchange", () => { const k = location.hash.slice(1); if (btns.some(b => b.dataset.tab === k)) show(k); });
    return show;
  }

  window.Lab = { VIEW, api, esc, pct, num, enc, date, verdictBadge, crumbs, fail, tabs, icon: U.icon, badge: U.badge, progress: U.progress };
})();
