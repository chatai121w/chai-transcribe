/* ההיסטוריה (08.12.2026): /lab/history/ — יומן המדידות (כל מדידה עם הפסיקה מול השיא שהיה לפניה באותו נושא
   ובאותם נתונים) ויומן הלקחים, עם סינון לפי נושא, פסיקה, תאריך וטקסט. הנתונים: /lab/api/history (scripts/lab/hub.py). */
(function () {
  "use strict";
  const { esc, pct, num } = Lab;
  const main = document.getElementById("main");
  let D = null;
  const F = { m: { topic: "", verdict: "", from: "", to: "", q: "" }, l: { verdict: "", from: "", to: "", q: "" } };

  const day = s => String(s || "").slice(0, 10);
  const inRange = (s, f) => (!f.from || day(s) >= f.from) && (!f.to || day(s) <= f.to);
  const hasText = (obj, q) => !q || Object.values(obj).some(v => typeof v === "string" && v.includes(q));
  const options = (vals, cur, all) => `<option value="">${all}</option>` + vals.map(([v, t]) => `<option value="${esc(v)}" ${v === cur ? "selected" : ""}>${esc(t)}</option>`).join("");
  function filters(kind, topics, verdicts) {
    const f = F[kind];
    return `<div class="lab-filters" data-kind="${kind}">
      ${topics ? `<label>נושא<select class="lab-input" data-f="topic">${options(topics, f.topic, "כל הנושאים")}</select></label>` : ""}
      <label>פסיקה<select class="lab-input" data-f="verdict">${options(verdicts.map(v => [v, v]), f.verdict, "כל הפסיקות")}</select></label>
      <label>מתאריך<input class="lab-input" type="date" data-f="from" value="${esc(f.from)}"></label>
      <label>עד תאריך<input class="lab-input" type="date" data-f="to" value="${esc(f.to)}"></label>
      <label style="flex:1;min-width:200px">חיפוש<input class="lab-input" type="search" data-f="q" value="${esc(f.q)}" placeholder="מילה מתוך השם, ההשערה או הלקח"></label></div>`;
  }
  function measurements() {
    const f = F.m;
    const rows = D.measurements.filter(r => (!f.topic || r.topic === f.topic) && (!f.verdict || r.verdict === f.verdict) && inRange(r.stamp, f) && hasText(r, f.q));
    const topics = [...new Set(D.measurements.map(r => r.topic))].map(t => [t, D.topics[t] || t]);
    const verdicts = [...new Set(D.measurements.map(r => r.verdict))];
    return `${filters("m", topics, verdicts)}
      <p class="lab-muted lab-small">${num(rows.length)} מתוך ${num(D.measurements.length)} מדידות. כל מדידה נשפטת מול השיא של כל הזמנים באותו נושא,
        על אותם נתונים בדיוק ובאותו מסלול — לא מול המדידה הקודמת.</p>
      <div class="lab-tablewrap"><table class="lab-table"><thead><tr><th>מתי</th><th>מדידה</th><th>נושא</th><th>מסלול</th><th class="num">נכונות</th>
        <th class="num">אחוז הצלחה</th><th>פסיקה</th></tr></thead><tbody>
        ${rows.map(r => `<tr class="${r.is_record ? "is-record" : ""}"><td class="lab-small">${esc(Lab.date(r.stamp))}</td>
          <td><span class="lab-name">${esc(r.label)}</span>${r.note ? `<span class="lab-meta">${esc(r.note)}</span>` : ""}</td>
          <td>${esc(r.topic_he)}</td><td class="lab-muted">${esc(r.track)}</td>
          <td class="num">${r.correct == null ? "—" : num(r.correct) + " מתוך " + num(r.words)}</td><td class="num"><b>${r.percent == null ? "—" : pct(r.percent)}</b></td>
          <td>${Lab.verdictBadge(r.verdict)}${r.delta != null ? ` <span class="lab-muted lab-small"><span class="lab-delta">${r.delta > 0 ? "+" : ""}${num(r.delta)}</span>, רעש ${num(r.noise)}</span>` : ""}</td></tr>`).join("")
          || `<tr><td colspan="7" class="lab-empty">אין מדידות בסינון הזה.</td></tr>`}</tbody></table></div>`;
  }
  function lessons() {
    const f = F.l;
    const rows = D.lessons.filter(r => (!f.verdict || r.verdict === f.verdict) && inRange(r.stamp, f) && hasText(r, f.q));
    const verdicts = [...new Set(D.lessons.map(r => r.verdict).filter(Boolean))];
    return `${filters("l", null, verdicts)}<p class="lab-muted lab-small">${num(rows.length)} מתוך ${num(D.lessons.length)} ניסויים. החדש ראשון.</p>
      <ul class="lab-list">${rows.map(r => `<li><div class="lab-head" style="margin:0"><div class="lab-grow"><b>${esc(r.label)}</b>
          <div class="lab-muted lab-small">${esc(Lab.date(r.stamp))}${r.correct != null ? ` · ${num(r.correct)} מתוך ${num(r.words)} (${pct(r.percent)})` : ""}</div></div>
          ${Lab.verdictBadge(r.verdict)}</div>
        <dl class="lab-kv" style="margin-top:6px">${[["השערה", r.hypothesis], ["שינוי", r.change], ["תוצאה", r.outcome], ["לקח", r.lesson]]
          .filter(x => x[1]).map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl></li>`).join("")
        || `<li class="lab-empty">אין ניסויים בסינון הזה.</li>`}</ul>`;
  }
  function paint(kind) {
    const box = document.getElementById(kind === "m" ? "p-measure" : "p-lessons");
    const active = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.f : null;
    box.innerHTML = kind === "m" ? measurements() : lessons();
    box.querySelectorAll("[data-f]").forEach(el => {
      el.addEventListener(el.type === "search" ? "input" : "change", () => { F[kind][el.dataset.f] = el.value; paint(kind); });
    });
    if (active) { const el = box.querySelector(`[data-f="${active}"]`); if (el) { el.focus(); if (el.type === "search") el.setSelectionRange(el.value.length, el.value.length); } }
  }
  async function start() {
    D = await Lab.api("/lab/api/history");
    main.innerHTML = `<h1 class="lab-h1">היסטוריה</h1>
      <p class="lab-lead">כל מדידה וכל ניסוי, כולל ניסויים שנכשלו ונפסלו. השוואה תמיד מול השיא של כל הזמנים באותו נושא.</p>
      <nav class="lab-subtabs" role="tablist" aria-label="יומנים">
        <button class="lab-tab" role="tab" type="button" id="t-measure" data-tab="measure" aria-controls="p-measure">${Lab.icon("chart")}יומן המדידות<span class="lab-count">${num(D.measurements.length)}</span></button>
        <button class="lab-tab" role="tab" type="button" id="t-lessons" data-tab="lessons" aria-controls="p-lessons">${Lab.icon("note")}יומן הלקחים<span class="lab-count">${num(D.lessons.length)}</span></button></nav>
      <section role="tabpanel" id="p-measure" aria-labelledby="t-measure" hidden></section>
      <section role="tabpanel" id="p-lessons" aria-labelledby="t-lessons" hidden></section>`;
    paint("m"); paint("l");
    Lab.tabs(main);
  }
  start().catch(Lab.fail);
})();
