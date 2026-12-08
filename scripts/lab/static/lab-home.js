/* הדף הראשי של מרכז הבדיקות (08.12.2026): השיאים של כל מבחן, מה מחכה לשמיעה, ניסויים אחרונים, הוצאה היום. */
(function () {
  "use strict";
  const { esc, pct, num, enc } = Lab;
  const main = document.getElementById("main");
  const TRACKS = ["מנוע לבדו", "מנוע + תיקון"];

  function rec(r, label, ov) {
    if (!r) return `<div class="lab-rec ${ov ? "ov" : ""}"><span class="lab-muted">${esc(label)}</span><span class="lab-muted">אין עדיין</span></div>`;
    return `<div class="lab-rec ${ov ? "ov" : ""}"><span class="lab-muted">${esc(label)}</span><b class="p">${pct(r.percent)}</b>
      <span class="lab-small">${num(r.correct)} מתוך ${num(r.words)}</span><span class="lab-muted">${esc(r.name)}</span></div>`;
  }
  function setCard(s) {
    if (s.error) return `<div class="lab-card"><h3>${Lab.icon("chart")}${esc(s.title)}</h3><div class="lab-err">${esc(s.error)}</div></div>`;
    const link = `/lab/sets/${enc(s.page_set || s.set)}/`;
    const src = s.source === "live" ? `נספר עכשיו מול הסרגל הנוכחי (גרסה ${num(s.ruler_version)})` : "מהמאגר של מרכז הבדיקות";
    return `<a class="lab-card clickable" href="${link}" style="text-decoration:none;color:inherit">
      <h3>${Lab.icon("trophy")}${esc(s.title)}</h3>
      <div class="lab-sub">${num(s.items)} הקלטות${s.words ? ` · ${num(s.words)} ${esc(s.unit)}` : ""} · ${src}</div>
      ${TRACKS.map(t => { const x = (s.tracks || {})[t] || {};
        const same = x.clean && x.with_overlap && x.clean.name === x.with_overlap.name;
        return `<div style="margin-top:10px"><div class="lab-small" style="font-weight:600">${esc(t)}</div>
          <div class="lab-two" style="margin-top:4px">${rec(x.clean, "שיא נקי")}${same ? `<div class="lab-rec ov"><span class="lab-muted">כולל בסיכון לחפיפה</span><span class="lab-small">אותו שיא</span></div>`
            : rec(x.with_overlap, "כולל בסיכון לחפיפה", true)}</div></div>`; }).join("")}</a>`;
  }

  async function start() {
    const d = await Lab.api("/lab/api/home");
    const listen = d.listen.filter(p => p.total);
    const open = listen.filter(p => p.decided < p.total);
    const sp = d.spend;
    main.innerHTML = `<h1 class="lab-h1">השיאים של כל הזמנים</h1>
      <p class="lab-lead">לכל מבחן, בכל מסלול: השיא הנקי, ולצידו (בקו מקווקו) השיא כשסופרים גם מנועים ושירותים שאולי התאמנו על ההקלטות.
        רק השיא הנקי נחשב. מבחנים שונים לא מושווים זה לזה.</p>
      <div class="lab-cards" style="grid-template-columns:repeat(auto-fill,minmax(320px,1fr))">${d.sets.map(setCard).join("")}</div>

      <h2 class="lab-h2">${Lab.icon("ear")}מה מחכה לך</h2>
      <a class="lab-card clickable" href="/lab/quiz/" style="display:block;text-decoration:none;color:inherit;margin-bottom:16px">
        <h3>${Lab.icon("list")}בדיקה מהירה — גם בטלפון</h3>
        <div class="lab-sub">שאלה אחת בכל פעם, מהמקום החשוד ביותר: שומעים ובוחרים בכפתור גדול מה נאמר. כל תשובה נשמרת מיד במחשב,
          באותם קבצים של דף ההקלטה ודף השמיעה.</div>
        <div class="lab-small" id="phoneurl" style="margin-top:8px"></div></a>
      <div class="lab-grid2"><div class="lab-card"><h3>${Lab.icon("ear")}הכרעות בשמיעה</h3>
        <div class="lab-sub">כמה מקומות הוכרעו מתוך כל המקומות בכל דף שמיעה. ${num(open.length)} דפים עוד לא הושלמו.</div>
        <ul class="lab-list" style="margin-top:10px">${listen.map(p => `<li><div class="lab-head" style="margin:0"><div class="lab-grow">
            <a href="${esc(p.url)}"><b>${esc(p.title)}</b></a>${p.review ? ` ${Lab.badge("kind", "בדיקה מהעורך")}` : ""}
            <div class="lab-muted lab-small">${num(p.decided)} מתוך ${num(p.total)}${p.unclear ? ` · ${num(p.unclear)} לא ברורים` : ""}${p.saved_at ? ` · ${esc(Lab.date(p.saved_at))}` : ""}</div></div>
            ${p.item ? `<a class="lab-pill sm" href="/lab/item/${enc(p.item.set)}/${enc(p.item.item)}/">${Lab.icon("chart")}לדף ההקלטה</a>` : ""}</div>
            <div style="margin-top:6px">${Lab.progress(p.decided, p.total, "הכרעות בשמיעה: " + p.title)}</div></li>`).join("")}</ul></div>
      <div class="lab-card"><h3>${Lab.icon("scale")}תיקוני הסרגל</h3>
        <div class="lab-sub">החלטות על מקומות שבהם הסרגל עצמו טעה. "ודאי" — שמעת ואין ספק; "סביר" — עוד כדאי לשמוע שוב.</div>
        ${d.corrections.length ? `<ul class="lab-list" style="margin-top:10px">${d.corrections.map(c => `<li><div class="lab-head" style="margin:0"><div class="lab-grow">
            <a href="${esc(c.url)}#decide"><b>${esc(c.title)}</b></a><div class="lab-muted lab-small">גרסת הסרגל ${num(c.version)} · ${num(c.total)} החלטות
            (${num(c.changed)} שינו מילים, ${num(c.confirmed)} אישרו את הסרגל${c.excluded ? `, ${num(c.excluded)} לא ברורים` : ""})</div></div>
            ${Lab.badge("sure", num(c.certain) + " ודאיים")} ${Lab.badge("noise", num(c.likely) + " סבירים")}</div></li>`).join("")}</ul>`
          : `<p class="lab-empty">עדיין אין תיקוני סרגל.</p>`}</div></div>

      <div class="lab-grid2" style="margin-top:16px"><div class="lab-card"><h3>${Lab.icon("history")}ניסויים אחרונים</h3>
        <ul class="lab-list" style="margin-top:8px">${d.lessons.map(l => `<li><div class="lab-head" style="margin:0"><div class="lab-grow"><b>${esc(l.label)}</b>
          <div class="lab-muted lab-small">${esc(Lab.date(l.stamp))}</div></div>${Lab.verdictBadge(l.verdict)}</div>
          ${l.lesson ? `<div class="lab-small" style="margin-top:4px">${esc(l.lesson.length > 220 ? l.lesson.slice(0, 220) + "…" : l.lesson)}</div>` : ""}</li>`).join("")}</ul>
        <p><a href="/lab/history/#lessons">לכל יומן הלקחים</a></p></div>
      <div class="lab-card"><h3>${Lab.icon("dollar")}הוצאה על קלוד היום</h3>
        <div class="lab-stat">${sp.spent_today.toFixed(2)} <small>דולר מתוך תקרה של ${sp.cap.toFixed(2)}</small></div>
        ${Lab.progress(sp.spent_today, sp.cap, "הוצאה היום מתוך התקרה")}
        <div class="lab-sub" style="margin-top:8px">יומן ההוצאות של מעבדת ההנחיות. הרצה עולה בערך ${sp.estimate.average.toFixed(2)} דולר
          (היקרה ביותר: ${sp.estimate.max.toFixed(2)}).</div>
        ${sp.entries.length ? `<ul class="lab-list" style="margin-top:8px">${sp.entries.map(e => `<li class="lab-small">${esc(e.time)} · ${esc(e.label)} · ${Number(e.dollars || 0).toFixed(2)} דולר</li>`).join("")}</ul>`
          : `<p class="lab-empty">לא הוצא כסף היום.</p>`}
        <p><a class="lab-pill" href="/lab/prompts/">${Lab.icon("note")}למעבדת ההנחיות</a></p></div></div>`;
  }
  start().then(async () => {
    const el = document.getElementById("phoneurl");
    try {
      const w = await Lab.api("/lab/api/quiz/where");
      el.innerHTML = w.phone ? `בטלפון (רק ברשת הפרטית): <b class="lab-ltr">${esc(w.phone)}</b>`
        : "בטלפון: המחשב לא מחובר עכשיו לרשת הפרטית, ולכן הבדיקה זמינה רק כאן.";
    } catch (e) { /* לא חיוני */ }
  }).catch(Lab.fail);
})();
