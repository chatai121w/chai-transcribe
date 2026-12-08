/* תור הבדיקה בכל ההקלטות (/lab/queue/) והבדיקה בטלפון (/lab/phone/) — 09.12.2026.
   הנתונים: /lab/api/quiz/overview (כמה מקומות מחכים בכל הקלטה, לפי רמת החשד) ו-/lab/api/nav (הכתובת לטלפון).
   מה שעוד לא נספר נספר ברקע בשרת, והדף בודק שוב כל כמה שניות עד שהכול מוכן. */
(function () {
  "use strict";
  const { esc, num, enc } = Lab;
  const main = document.getElementById("main");
  const TIER = { a: "חשד חזק", b: "עוד לא הוכרע בשמיעה", c: "חשד חלש" };

  function queuePage(rows, stale) {
    const total = rows.reduce((a, r) => a + (r.total || 0), 0);
    const building = rows.some(r => r.building);
    const sum = t => rows.reduce((a, r) => a + ((r.counts || {})[t] || 0), 0);
    Lab.actions.innerHTML = `<a class="lab-pill primary" href="/lab/quiz/">${Lab.icon("play")}בדיקה מהירה</a>`;
    main.innerHTML = `<div class="lab-head" style="align-items:baseline"><div class="lab-grow"><h1 class="lab-h1">תור בדיקה</h1>
        <p class="lab-lead" style="margin:0 0 16px">המקומות שבהם הכי סביר שהסרגל טועה, בכל ההקלטות. שאלה אחת בכל פעם, עם השמעה — במחשב או בטלפון.
        כל הכרעה נשמרת באותם קבצים של דף ההקלטה ודף השמיעה. מקום שכבר הוכרע לא מופיע.</p></div>
        <span class="lab-fresh">${building ? "סופר ברקע…" : stale ? "מתעדכן…" : ""}</span></div>
      <div class="lab-kpis" style="grid-template-columns:repeat(4,minmax(0,1fr));margin-bottom:16px">
        <div class="lab-kpi"><b>${num(total)}</b><span>בסך הכול</span></div>
        ${["a", "b", "c"].map(t => `<div class="lab-kpi"><b>${num(sum(t))}</b><span>${TIER[t]}</span></div>`).join("")}</div>
      <div class="lab-tablewrap"><table class="lab-table"><thead><tr><th>הקלטה</th><th>מבחן</th>
        ${["a", "b", "c"].map(t => `<th class="num">${TIER[t]}</th>`).join("")}<th class="num">סך הכול</th><th>פעולות</th></tr></thead><tbody>
        ${rows.map(r => `<tr><td class="lab-name"><a href="/lab/item/${enc(r.set)}/${enc(r.item)}/#queue">${esc(r.title)}</a></td>
          <td class="lab-muted">${esc(r.set_title)}</td>
          ${r.error ? `<td colspan="4" class="lab-err">${esc(r.error)}</td>` : r.building ? `<td colspan="4" class="lab-muted">נספר ברקע…</td>`
            : `${["a", "b", "c"].map(t => `<td class="num">${num((r.counts || {})[t] || 0)}</td>`).join("")}<td class="num"><b>${num(r.total)}</b></td>`}
          <td><div class="lab-row" style="flex-wrap:nowrap"><a class="lab-pill sm${r.total ? " primary" : ""}" href="/lab/quiz/${enc(r.set)}/${enc(r.item)}/">${Lab.icon("play")}לבדוק</a>
            <a class="lab-pill sm" href="/lab/item/${enc(r.set)}/${enc(r.item)}/#queue">${Lab.icon("list")}בדף ההקלטה</a></div></td></tr>`).join("")
          || `<tr><td colspan="7" class="lab-empty">אין הקלטות עם תור בדיקה.</td></tr>`}</tbody></table></div>`;
    if (building) setTimeout(load, 3000);
  }
  function load() {
    let shown = false;
    Lab.cached("/lab/api/quiz/overview", (rows, stale) => { shown = true; queuePage(rows, stale); })
      .catch(e => { if (!shown) Lab.fail(e); });
  }

  function phonePage(nav) {
    const url = nav && nav.phone;
    main.innerHTML = `<h1 class="lab-h1">בדיקה בטלפון</h1>
      <p class="lab-lead">אותו תור בדיקה, בטלפון: שאלה אחת בכל פעם, השמעה וכפתורים גדולים. כל תשובה נשמרת מיד במחשב.
        הכתובת עובדת רק ברשת הפרטית (המחשב והטלפון מחוברים אליה) — לא מהאינטרנט ולא מהרשת הביתית הרגילה.</p>
      <div class="lab-grid2"><div class="lab-card dash"><div class="lab-card-h"><h3>${Lab.icon("phone")}הכתובת לטלפון</h3></div>
        ${url ? `<div class="lab-big-url" id="phoneurl">${esc(url)}</div>
          <div class="lab-row"><button class="lab-pill primary" type="button" id="copyurl">${Lab.icon("copy")}העתקת הכתובת</button>
          <a class="lab-pill" href="/lab/quiz/">${Lab.icon("play")}לפתוח כאן במחשב</a></div>`
        : nav ? `<div class="lab-note warn">${Lab.icon("warn")}<div>המחשב לא מחובר עכשיו לרשת הפרטית, ולכן הבדיקה זמינה רק כאן במחשב.</div></div>
          <p><a class="lab-pill primary" href="/lab/quiz/">${Lab.icon("play")}לפתוח כאן במחשב</a></p>` : Lab.skeleton("lines", 3)}</div>
        <div class="lab-card dash"><div class="lab-card-h"><h3>${Lab.icon("info")}איך זה עובד</h3></div>
          <ul class="lab-rows"><li>פותחים את הכתובת בדפדפן של הטלפון (אפשר לשמור אותה במסך הבית).</li>
          <li>בוחרים הקלטה, או מתחילים מהחשוד ביותר בכל ההקלטות.</li>
          <li>שומעים את המקום ובוחרים בכפתור מה נאמר. "לא ברור" — כשאי אפשר להכריע.</li>
          <li>דף ההקלטה במחשב מתעדכן לבד תוך כמה שניות.</li></ul></div></div>`;
    const b = document.getElementById("copyurl");
    if (b) b.onclick = () => navigator.clipboard.writeText(url).then(() => { b.innerHTML = Lab.icon("check") + "הועתק"; });
  }

  if (Lab.VIEW === "phone") { phonePage(null); Lab.onNav(phonePage); } else load();
})();
