/* איזה מנוע צדק (08.12.2026): /lab/scores/ — בכל מקום חלוק שהוכרע בשמיעה, איזה נוסח צדק; מצטבר על פני כל דפי
   השמיעה ומחולק לפי רב. הרעיון מהאתר השני (טבלת ניצחונות למנועים). "צדק לבד" = רק הנוסח הזה צדק — זה מה שקובע
   אם מנוע שווה משהו כעד בתיקון. הנתונים: /lab/api/scores (scripts/lab/scoreboard.py), קריאה בלבד. */
(function () {
  "use strict";
  const { esc, num } = Lab;
  const main = document.getElementById("main");
  let D = null, rabbi = null;

  const p1 = x => x == null ? "—" : Number(x).toFixed(1) + "%";
  function table(engines) {
    if (!engines.length) return `<p class="lab-empty">אין עדיין הכרעות בשמיעה.</p>`;
    const topAlone = Math.max(...engines.map(e => e.alone));
    return `<div class="lab-tablewrap"><table class="lab-table"><thead><tr><th>נוסח</th><th class="num">צדק</th>
      <th class="num">אחוז</th><th class="num">טווח סביר</th><th class="num" title="מקומות שבהם רק הנוסח הזה צדק וכל האחרים טעו">צדק לבד</th></tr></thead><tbody>
      ${engines.map((e, i) => `<tr class="${i === 0 ? "is-record" : ""}"><td><span class="lab-name">${esc(e.name)}</span></td>
        <td class="num">${num(e.right)} מתוך ${num(e.of)}</td>
        <td class="num"><b>${p1(e.percent)}</b><span class="lab-bar" aria-hidden="true"><i style="width:${e.percent || 0}%"></i></span></td>
        <td class="num lab-muted lab-small">${e.low == null ? "—" : `${e.low} עד ${e.high}`}</td>
        <td class="num">${e.alone ? `<b>${num(e.alone)}</b>${e.alone === topAlone ? " " + Lab.icon("trophy") : ""}` : `<span class="lab-muted">0</span>`}</td></tr>`).join("")}
      </tbody></table></div>`;
  }
  const NOTE = `<p class="lab-muted lab-small">נספרים רק מקומות ששמעת והכרעת (לא "מרוכז", לא "לא קשור להקלטה", לא "לא ברור").
    זה אחוז <b>המקומות החלוקים</b> שבהם הנוסח צדק — לא אחוז הדיוק בכל הטקסט. "טווח סביר" הוא רווח סמך של 95%:
    כששני טווחים חופפים, אי אפשר לומר מי טוב יותר. <b>"צדק לבד"</b> — רק הנוסח הזה צדק; מנוע שאף פעם לא צודק לבד
    לא מוסיף מידע כעד בתיקון.</p>`;

  function byRabbi() {
    if (!D.rabbis.length) return `<p class="lab-empty">אין עדיין הכרעות בשמיעה.</p>`;
    if (!D.rabbis.some(r => r.rabbi === rabbi)) rabbi = D.rabbis[0].rabbi;
    const r = D.rabbis.find(x => x.rabbi === rabbi);
    return `<div class="lab-chips" role="group" aria-label="בחירת רב">${D.rabbis.map(x => `<button type="button" class="lab-pill${x.rabbi === rabbi ? " on" : ""}"
        data-rabbi="${esc(x.rabbi)}" aria-pressed="${x.rabbi === rabbi}">${esc(x.rabbi)} <span class="lab-count">${num(x.decided)}</span></button>`).join("")}</div>
      <p class="lab-lead" style="margin-top:10px">${esc(r.rabbi)}: ${num(r.decided)} מקומות שהוכרעו בשמיעה, ב-${num(r.lessons)} ${r.lessons === 1 ? "שיעור" : "שיעורים"}.</p>
      ${table(r.engines)}`;
  }
  function overall() {
    const o = D.overall;
    return `<p class="lab-lead">${num(o.decided)} מקומות שהוכרעו בשמיעה, ב-${num(o.lessons)} שיעורים.
      נוסח שמופיע רק בחלק מהשיעורים נספר רק בהם — לכן "מתוך" שונה משורה לשורה, ולא כדאי להשוות אחוזים בין שורות כאלה.</p>${table(o.engines)}`;
  }
  function lessons() {
    return `<div class="lab-tablewrap"><table class="lab-table"><thead><tr><th>שיעור</th><th>רב</th><th class="num">הוכרעו</th>
      <th>הכי צודק</th><th>הכי הרבה "לבד"</th><th></th></tr></thead><tbody>
      ${D.lessons.map(l => {
        const best = l.engines[0], alone = [...l.engines].sort((a, b) => b.alone - a.alone)[0];
        return `<tr><td><span class="lab-name">${esc(l.folder)}</span>${l.saved_at ? `<span class="lab-meta">נשמר ${esc(l.saved_at)}</span>` : ""}</td>
          <td>${esc(l.rabbi)}</td><td class="num">${num(l.decided)} מתוך ${num(l.spots)}</td>
          <td>${l.decided && best ? `${esc(best.name)} <span class="lab-muted lab-small">${p1(best.percent)}</span>` : `<span class="lab-muted">—</span>`}</td>
          <td>${l.decided && alone && alone.alone ? `${esc(alone.name)} <span class="lab-muted lab-small">${num(alone.alone)}</span>` : `<span class="lab-muted">—</span>`}</td>
          <td><a class="lab-btn" href="${esc(l.url)}" target="_blank" rel="noopener">${Lab.icon("ear")}לשמיעה</a></td></tr>`;
      }).join("")}</tbody></table></div>
      <p class="lab-muted lab-small">כדי שהטבלה תגדל: לפתוח שיעור, לשמוע ולהכריע. גם תשובות מהטלפון נספרות.</p>`;
  }
  function paint() {
    document.getElementById("p-rabbi").innerHTML = byRabbi();
    document.getElementById("p-all").innerHTML = overall();
    document.getElementById("p-lessons").innerHTML = lessons();
  }
  main.addEventListener("click", e => {
    const b = e.target.closest("[data-rabbi]"); if (!b) return;
    rabbi = b.dataset.rabbi; try { localStorage.setItem("lab-scores-rabbi", rabbi); } catch (err) { }
    paint();
  });
  async function start() {
    try { rabbi = localStorage.getItem("lab-scores-rabbi"); } catch (e) { }
    D = await Lab.api("/lab/api/scores");
    main.innerHTML = `<h1 class="lab-h1">${Lab.icon("trophy")} איזה מנוע צדק</h1>
      <p class="lab-lead">בכל מקום שהמנועים חלוקים עליו והכרעת בשמיעה — מי כתב נכון. מצטבר על פני כל השיעורים, לפי רב.</p>
      ${NOTE}
      <nav class="lab-subtabs" role="tablist" aria-label="תצוגה">
        <button class="lab-tab" role="tab" type="button" id="t-rabbi" data-tab="rabbi" aria-controls="p-rabbi">${Lab.icon("trophy")}לפי רב<span class="lab-count">${num(D.rabbis.length)}</span></button>
        <button class="lab-tab" role="tab" type="button" id="t-all" data-tab="all" aria-controls="p-all">${Lab.icon("chart")}כל השיעורים יחד</button>
        <button class="lab-tab" role="tab" type="button" id="t-lessons" data-tab="lessons" aria-controls="p-lessons">${Lab.icon("list")}לפי שיעור<span class="lab-count">${num(D.lessons.length)}</span></button></nav>
      <section role="tabpanel" id="p-rabbi" aria-labelledby="t-rabbi" hidden></section>
      <section role="tabpanel" id="p-all" aria-labelledby="t-all" hidden></section>
      <section role="tabpanel" id="p-lessons" aria-labelledby="t-lessons" hidden></section>`;
    paint();
    Lab.tabs(main);
  }
  start().catch(Lab.fail);
})();
