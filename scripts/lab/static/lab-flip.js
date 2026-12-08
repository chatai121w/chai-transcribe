/* ניסוי היפוך תפקידים עם גמיני כמתקן (08.12.2026): /lab/flip/. שתי זרועות באותו מתקן ובאותה הנחיה — ההבדל היחיד
   הוא מי הבסיס. המפתח נשלח פעם אחת ונשאר רק בזיכרון השרת לזמן ההרצה. השרת: scripts/lab/gemini_flip_test.py. */
(function () {
  "use strict";
  const { esc, num } = Lab;
  const main = document.getElementById("main");
  let S = null, poll = null;
  const p2 = x => x == null ? "—" : Number(x).toFixed(2) + "%";

  function resultsView(r) {
    if (!r || !r.rows) return `<p class="lab-muted">עוד אין תוצאות.</p>`;
    let h = `${r.complete ? "" : `<p class="lab-badge warn">תוצאה חלקית — ${num((r.lessons_done || []).length)} מתוך 3 שיעורים</p>`}
      <div class="lab-tablewrap"><table class="lab-table"><thead><tr><th>נוסח</th><th class="num">נכונות</th><th class="num">אחוז הצלחה</th></tr></thead><tbody>
      ${r.rows.map((x, i) => `<tr class="${i < 2 ? "is-record" : ""}"><td>${esc(x.name)}</td><td class="num">${x.correct == null ? "—" : num(x.correct) + " מתוך " + num(x.words)}</td><td class="num"><b>${p2(x.percent)}</b></td></tr>`).join("")}
      </tbody></table></div>`;
    if (r.per_lesson) h += `<h3 class="lab-mini-h">לפי שיעור (מילים נכונות)</h3><div class="lab-tablewrap"><table class="lab-table"><thead><tr><th>שיעור</th><th class="num">היפוך</th><th class="num">ביקורת</th><th class="num">הפרש</th></tr></thead><tbody>
      ${r.per_lesson.map(x => `<tr><td>${esc(x.lesson)}</td><td class="num">${num(x.flip)}</td><td class="num">${num(x.control)}</td><td class="num"><b>${x.flip != null && x.control != null ? (x.flip - x.control > 0 ? "+" : "") + num(x.flip - x.control) : "—"}</b></td></tr>`).join("")}</tbody></table></div>`;
    return h + `<p class="lab-muted lab-small">ההשוואה ההוגנת היא בין שתי השורות הראשונות — אותו מתקן ואותה הנחיה. השיא (קלוד) מוצג לידן, אבל הוא מתקן אחר.</p>`;
  }
  function jobView(j) {
    if (!j || j.state === "idle") return "";
    if (j.state === "running") return `<p>${Lab.icon("clock")} ${esc(j.step || "רץ")}…</p>`;
    if (j.state === "paused") return `<p class="lab-badge warn">${esc(j.error)}</p>`;
    if (j.state === "error") return `<p class="lab-badge bad">${esc(j.error || "נכשל")}</p>`;
    return `<p class="lab-badge ok">${Lab.icon("check")} הסתיים</p>`;
  }
  function paint() {
    const a = S.arms, busy = S.job && S.job.state === "running";
    const left = a.flip.total + a.control.total - a.flip.done - a.control.done;
    main.innerHTML = `<h1 class="lab-h1">${Lab.icon("scale")} ניסוי היפוך עם גמיני</h1>
      <p class="lab-lead">האם עדיף שהתמלול של גמיני יהיה הבסיס של התיקון, והמנועים שלנו רק עדים? כדי שהתשובה תהיה הוגנת, שתי זרועות
        באותו מתקן (גמיני 3 מהיר), באותה הנחיה ובאותם שלושה תמלולים — ההבדל היחיד הוא מי הבסיס.</p>
      <section class="lab-card"><h2 class="lab-h">${Lab.icon("list")} מצב</h2>
        <dl class="lab-kv"><dt>${esc(a.flip.name)}</dt><dd>${num(a.flip.done)} מתוך ${num(a.flip.total)} קטעים</dd>
          <dt>${esc(a.control.name)}</dt><dd>${num(a.control.done)} מתוך ${num(a.control.total)} קטעים</dd>
          <dt>נשארו</dt><dd><b>${num(left)}</b> בקשות לגמיני (המכסה החינמית: 20 ביום)</dd></dl>
        <div id="fjob">${jobView(S.job)}</div></section>
      ${left ? `<section class="lab-card"><h2 class="lab-h">${Lab.icon("shield")} הפעלה</h2>
        <p>הדבק את <b>המפתח החינמי</b> של גוגל (אותו מפתח שבאתר). הוא נשאר רק בזיכרון של השרת עד סוף ההרצה — לא נשמר בשום קובץ.
          אם המכסה החינמית נגמרת באמצע, הניסוי נעצר וממשיך מאותו מקום בפעם הבאה.</p>
        <div class="lab-row" style="gap:8px;flex-wrap:wrap"><input id="fkey" class="lab-input" type="password" autocomplete="off" spellcheck="false" dir="ltr"
          placeholder="מפתח חינמי של גוגל" style="flex:1;min-width:240px">
          <button class="lab-btn" id="fgo" type="button" ${busy ? "disabled" : ""}>${Lab.icon("play")}התחל</button></div>
        <p class="lab-muted lab-small">אל תדביק מפתח בתשלום: הניסוי לא יודע להבחין, ומפתח בתשלום יחויב.</p><div id="fmsg"></div></section>` : ""}
      <section class="lab-card"><h2 class="lab-h">${Lab.icon("chart")} תוצאות</h2>${resultsView(S.results)}</section>`;
    const go = document.getElementById("fgo");
    if (go) go.onclick = async () => {
      const el = document.getElementById("fkey"), key = el.value.trim(); el.value = "";
      if (!key) { document.getElementById("fmsg").innerHTML = `<p class="lab-badge warn">הדבק מפתח קודם</p>`; return; }
      try { S.job = await Lab.api("/lab/api/flip/start", { key }); paint(); startPoll(); }
      catch (e) { document.getElementById("fmsg").innerHTML = `<p class="lab-badge bad">${esc(e.message)}</p>`; }
    };
    if (busy) startPoll();
  }
  function startPoll() {
    clearInterval(poll);
    poll = setInterval(async () => {
      const j = await Lab.api("/lab/api/flip/job").catch(() => null);
      if (j) { S.job = j; const b = document.getElementById("fjob"); if (b) b.innerHTML = jobView(j); }
      if (!j || j.state !== "running") { clearInterval(poll); await load(); }
    }, 3000);
  }
  async function load() { S = await Lab.api("/lab/api/flip/status"); paint(); }
  load().catch(Lab.fail);
})();
