/* המבחנים וההקלטות (08.12.2026): /lab/sets/ — כל המבחנים; /lab/sets/<מבחן>/ — ההקלטות של מבחן. */
(function () {
  "use strict";
  const { esc, num, enc } = Lab;
  const main = document.getElementById("main");

  async function index() {
    const sets = await Lab.api("/lab/api/sets");
    const pages = sets.filter(s => s.source === "pages"), reg = sets.filter(s => s.source === "registry" && !s.page_set);
    main.innerHTML = `<h1 class="lab-h1">המבחנים</h1>
      <p class="lab-lead">כל מבחן הוא אוסף הקלטות עם טקסט נכון. בדף של כל הקלטה: הדירוג של כל הנוסחים, הכרעות על הסרגל, הוספת נוסח חיצוני
        והשוואה בין נוסחים.</p>
      <div class="lab-cards">${pages.map(s => `<a class="lab-card clickable" style="text-decoration:none;color:inherit" href="/lab/sets/${enc(s.set)}/">
        <h3>${Lab.icon("list")}${esc(s.title)}</h3><div class="lab-sub">${num(s.items)} הקלטות</div>
        <div class="lab-small" style="margin-top:6px">${esc(s.about || "")}</div></a>`).join("")}</div>
      ${reg.length ? `<h2 class="lab-h2">${Lab.icon("layers")}מבחנים שיש להם רק לוח (בלי דף השוואה)</h2>
        <div class="lab-cards">${reg.map(s => `<a class="lab-card clickable" style="text-decoration:none;color:inherit" href="/lab/sets/${enc(s.set)}/">
          <h3>${Lab.icon("chart")}${esc(s.title)}</h3><div class="lab-sub">${num(s.items)} הקלטות · מהמאגר של מרכז הבדיקות</div></a>`).join("")}</div>` : ""}`;
  }

  async function oneSet() {
    const sid = decodeURIComponent(location.pathname.split("/").filter(Boolean)[2]);
    const d = await Lab.api(`/lab/api/set/${enc(sid)}`);
    document.title = "מרכז הבדיקות · " + d.title;
    main.innerHTML = `${Lab.crumbs([["מבחנים", "/lab/sets/"], [d.title]])}
      <h1 class="lab-h1">${esc(d.title)}</h1>
      <p class="lab-lead">${esc(d.about || "")} ${d.overlap ? `<br>${Lab.badge("overlap", "בסיכון לחפיפה כברירת מחדל")} ${esc(d.overlap_why)}` : ""}</p>
      <div class="lab-tablewrap"><table class="lab-table"><thead><tr><th>הקלטה</th><th>פעולות</th>${d.has_pages ? "<th class=\"num\">הגשות חיצוניות</th>" : ""}</tr></thead><tbody>
      ${d.items.map(it => { const ps = it.page_set || sid;
        return `<tr><td class="lab-name">${esc(it.title)}</td><td><div class="lab-row">
          <a class="lab-pill sm" href="/lab/item/${enc(ps)}/${enc(it.id)}/">${Lab.icon("chart")}לדף ההקלטה</a>
          ${d.has_pages ? `<a class="lab-pill sm" href="/lab/audio/${enc(sid)}/${enc(it.id)}?download=1">${Lab.icon("download")}הורדת השמע</a>` : ""}</div></td>
          ${d.has_pages ? `<td class="num">${it.history ? num(it.history) : "—"}</td>` : ""}</tr>`; }).join("")}</tbody></table></div>`;
  }

  (Lab.VIEW === "set" ? oneSet() : index()).catch(Lab.fail);
})();
