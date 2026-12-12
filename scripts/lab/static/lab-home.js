/* הדף הראשי של מרכז הבדיקות (08.12.2026; לוח בקרה — 09.12.2026):
   השיאים של כל מבחן · מה מחכה לך (תור הבדיקה, שמיעה, תיקוני הסרגל) · ניסויים אחרונים · הוצאה היום · בדיקה בטלפון.
   הלוח מצויר מיד מהעותק האחרון ששמור בדפדפן, ומתעדכן כשהנתונים הטריים מגיעים (Lab.cached). */
(function () {
  "use strict";
  const { esc, pct, num, enc } = Lab;
  const main = document.getElementById("main");
  const TRACKS = ["מנוע לבדו", "מנוע + תיקון"];
  const SHORT = { "מנוע לבדו": "מנוע לבדו", "מנוע + תיקון": "עם תיקון" };

  function setCard(s) {
    if (s.error) return `<div class="lab-card dash"><h3>${Lab.icon("chart")}${esc(s.title)}</h3><div class="lab-err">${esc(s.error)}</div></div>`;
    const href = (s.set === "zilberman" || s.set === "shapira") ? `/lab/item/${s.set}/lesson/` : `/lab/sets/${enc(s.page_set || s.set)}/`;
    const src = s.source === "live" ? `מול הסרגל הנוכחי (גרסה ${num(s.ruler_version)})` : "מהמאגר";
    return `<a class="lab-card dash clickable" href="${href}">
      <div class="lab-card-h"><h3>${Lab.icon("trophy")}${esc(s.title)}</h3></div>
      <div class="lab-sub">${num(s.items)} הקלטות${s.words ? ` · ${num(s.words)} ${esc(s.unit)}` : ""} · ${src}</div>
      <div>${TRACKS.map(t => { const x = (s.tracks || {})[t] || {}, c = x.clean, o = x.with_overlap;
        const ov = o && (!c || o.name !== c.name) ? `<span class="ov" title="${esc(o.name)}">כולל מנועים בסיכון לחפיפה: <span class="lab-num">${pct(o.percent)}</span> · ${esc(o.name)}</span>` : "";
        return `<div class="lab-recrow"><span class="t">${SHORT[t]}</span>${c ? `<b>${pct(c.percent)}</b><span class="n" title="${esc(c.name)} · ${num(c.correct)} מתוך ${num(c.words)}">${esc(c.name)}</span>`
          : `<span class="n">אין עדיין</span>`}${ov}</div>`; }).join("")}</div></a>`;
  }

  function waiting(d) {
    const q = d.queue || { total: 0, items: [] };
    const listen = d.listen.filter(p => p.total);
    const listenLeft = listen.reduce((a, p) => a + (p.total - p.decided), 0);
    const corr = d.corrections.reduce((a, c) => a + (c.likely || 0), 0);
    const top = (q.items || []).filter(r => r.total).sort((a, b) => b.total - a.total).slice(0, 5);
    return `<div class="lab-card dash">
      <div class="lab-card-h"><h3>${Lab.icon("ear")}מה מחכה לך</h3><a class="lab-more-link" href="/lab/queue/">לכל תור הבדיקה</a></div>
      <div class="lab-kpis">
        <a class="lab-kpi" href="/lab/queue/"><b>${q.building ? "…" : num(q.total)}</b><span>מקומות בתור הבדיקה</span></a>
        <a class="lab-kpi" href="#listen-list"><b>${num(listenLeft)}</b><span>עוד לא הוכרעו בשמיעה</span></a>
        <a class="lab-kpi" href="#corr-list"><b>${num(corr)}</b><span>תיקוני סרגל "סבירים" לשמוע שוב</span></a></div>
      <div class="lab-row" style="margin-top:4px"><a class="lab-pill primary sm" href="/lab/quiz/">${Lab.icon("play")}בדיקה מהירה — מהחשוד ביותר</a>
        <a class="lab-pill sm" href="/lab/phone/">${Lab.icon("phone")}בטלפון</a></div>
      ${top.length ? `<h4 class="lab-mini-h">הכי הרבה בתור</h4><ul class="lab-rows">${top.map(r => `<li><div class="grow">
          <a href="/lab/item/${enc(r.set)}/${enc(r.item)}/#queue">${esc(r.title)}</a><div class="sub">${esc(r.set_title)}</div></div>
          <span class="lab-ncount hot">${num(r.total)}</span>
          <a class="lab-pill sm" href="/lab/quiz/${enc(r.set)}/${enc(r.item)}/">${Lab.icon("play")}לבדוק</a></li>`).join("")}</ul>` : ""}
      <h4 class="lab-mini-h" id="listen-list">הכרעות בשמיעה</h4>
      <ul class="lab-rows">${listen.map(p => `<li><div class="grow">
          <a href="${p.item ? `/lab/item/${enc(p.item.set)}/${enc(p.item.item)}/#listen` : esc(p.url)}">${esc(p.title)}</a>
          <div class="sub">${num(p.decided)} מתוך ${num(p.total)}${p.unclear ? ` · ${num(p.unclear)} לא ברורים` : ""}${p.saved_at ? ` · ${esc(Lab.date(p.saved_at))}` : ""}${p.review ? " · בדיקה מהעורך" : ""}</div></div>
          ${Lab.progress(p.decided, p.total, "הכרעות בשמיעה: " + p.title)}</li>`).join("") || `<li class="lab-empty">אין דפי שמיעה.</li>`}</ul>
      <h4 class="lab-mini-h" id="corr-list">תיקוני הסרגל</h4>
      ${d.corrections.length ? `<ul class="lab-rows">${d.corrections.map(c => `<li><div class="grow">
          <a href="/lab/item/${enc(c.set)}/${enc(c.item)}/#decide">${esc(c.title)}</a>
          <div class="sub">גרסת הסרגל ${num(c.version)} · ${num(c.total)} החלטות (${num(c.changed)} שינו מילים, ${num(c.confirmed)} אישרו את הסרגל${c.excluded ? `, ${num(c.excluded)} לא ברורים` : ""})</div></div>
          ${Lab.badge("sure", num(c.certain) + " ודאיים")} ${Lab.badge("noise", num(c.likely) + " סבירים")}</li>`).join("")}</ul>`
        : `<p class="lab-empty">עדיין אין תיקוני סרגל.</p>`}</div>`;
  }

  function spendCard(sp) {
    return `<a class="lab-card dash clickable" href="/lab/prompts/">
      <div class="lab-card-h"><h3>${Lab.icon("dollar")}הוצאה על קלוד היום</h3><span class="lab-more-link">למעבדת ההנחיות</span></div>
      <div class="lab-stat">${sp.spent_today.toFixed(2)} <small>דולר מתוך ${sp.cap.toFixed(2)}</small></div>
      ${Lab.progress(sp.spent_today, sp.cap, "הוצאה היום מתוך התקרה")}
      <div class="lab-sub">הרצה עולה בערך ${sp.estimate.average.toFixed(2)} דולר (היקרה ביותר: ${sp.estimate.max.toFixed(2)}).</div>
      ${sp.entries.length ? `<ul class="lab-rows">${sp.entries.slice(-4).map(e => `<li class="lab-small"><div class="grow">${esc(e.label)}<div class="sub">${esc(e.time)}</div></div>
        <b class="lab-num">${Number(e.dollars || 0).toFixed(2)}</b></li>`).join("")}</ul>` : `<p class="lab-empty" style="padding:4px 0">לא הוצא כסף היום.</p>`}</a>`;
  }
  function phoneCard() {
    return `<a class="lab-card dash clickable" href="/lab/phone/">
      <div class="lab-card-h"><h3>${Lab.icon("phone")}בדיקה בטלפון</h3><span class="lab-more-link">לכתובת</span></div>
      <div class="lab-sub">שאלה אחת בכל פעם, עם השמעה וכפתורים גדולים. כל תשובה נשמרת מיד במחשב, באותם קבצים של דף ההקלטה.</div>
      <div class="lab-small" id="phoneurl"></div></a>`;
  }
  function lessonsCard(lessons) {
    return `<div class="lab-card dash" style="margin-top:16px">
      <div class="lab-card-h"><h3>${Lab.icon("history")}ניסויים אחרונים</h3><a class="lab-more-link" href="/lab/history/#lessons">לכל יומן הלקחים</a></div>
      <ul class="lab-rows">${lessons.map(l => `<li><div class="grow"><b>${esc(l.label)}</b>
          <div class="sub">${esc(Lab.date(l.stamp))}${l.lesson ? " · " + esc(l.lesson.length > 180 ? l.lesson.slice(0, 180) + "…" : l.lesson) : ""}</div></div>
          ${Lab.verdictBadge(l.verdict)}</li>`).join("") || `<li class="lab-empty">אין עדיין ניסויים.</li>`}</ul></div>`;
  }

  function paint(d, stale) {
    main.innerHTML = `<div class="lab-head" style="align-items:baseline"><div class="lab-grow"><h1 class="lab-h1">ראשי</h1>
        <p class="lab-lead" style="margin:0 0 16px">השיא הנקי של כל מבחן בכל מסלול (בלי מנועים ושירותים שאולי התאמנו על ההקלטות).
        מבחנים שונים לא מושווים זה לזה.</p></div><span class="lab-fresh" id="fresh">${stale ? "מתעדכן…" : ""}</span></div>
      <div class="lab-dash">${d.sets.map(setCard).join("")}</div>
      <div class="lab-dash2">${waiting(d)}<div class="lab-stack">${spendCard(d.spend)}${phoneCard()}</div></div>
      ${lessonsCard(d.lessons)}`;
    paintPhone();
  }
  let PHONE;
  function paintPhone() {
    const el = document.getElementById("phoneurl");
    if (!el || PHONE === undefined) return;
    el.innerHTML = PHONE ? `ברשת הפרטית: <b class="lab-ltr">${esc(PHONE)}</b>` : "המחשב לא מחובר עכשיו לרשת הפרטית — הבדיקה זמינה רק כאן.";
  }
  Lab.onNav(n => { PHONE = n.phone; paintPhone(); });

  let shown = false;
  Lab.cached("/lab/api/home", (d, stale) => { shown = true; paint(d, stale); })
    .then(() => { const f = document.getElementById("fresh"); if (f) f.textContent = ""; })
    .catch(e => { if (!shown) Lab.fail(e); else { const f = document.getElementById("fresh"); if (f) f.textContent = "לא התעדכן: " + e.message; } });
})();
