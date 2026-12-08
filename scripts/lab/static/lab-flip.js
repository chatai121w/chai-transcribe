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
      <section class="lab-card"><h2 class="lab-h">${Lab.icon("shield")} המפתח החינמי של גוגל</h2>
        ${S.key && S.key.has_key ? `<p>מפתח שמור במחשב: <b dir="ltr">${esc(S.key.masked)}</b>.</p>`
          : `<p class="lab-lead">עוד לא הוזן מפתח. הדבק את <b>המפתח החינמי</b> של גוגל ולחץ "שמור ובדוק".</p>`}
        <div class="lab-row" style="gap:8px;flex-wrap:wrap"><input id="fkey" class="lab-input" type="password" autocomplete="off" spellcheck="false" dir="ltr"
          placeholder="${S.key && S.key.has_key ? "להחלפת המפתח — הדבק מפתח חדש" : "הדבק כאן את המפתח החינמי"}" style="flex:1;min-width:240px">
          <button class="lab-btn" id="fsave" type="button">${Lab.icon("check")}שמור ובדוק</button></div>
        <p class="lab-muted lab-small">נשמר רק במחשב הזה, בקובץ מוסתר שלא עולה לגיט. הבדיקה שהמפתח תקין לא צורכת מהמכסה היומית.
          אל תדביק מפתח בתשלום: הניסוי לא יודע להבחין, ומפתח בתשלום יחויב.</p><div id="fmsg"></div></section>
      ${left ? `<section class="lab-card"><h2 class="lab-h">${Lab.icon("play")} הפעלה</h2>
        <p>${num(left)} בקשות. אם המכסה החינמית נגמרת באמצע, הניסוי נעצר וממשיך מאותו מקום בפעם הבאה.</p>
        <button class="lab-btn" id="fgo" type="button" ${busy || !(S.key && S.key.has_key) ? "disabled" : ""}>${Lab.icon("play")}התחל את הניסוי</button></section>` : ""}
      <section class="lab-card"><h2 class="lab-h">${Lab.icon("chart")} תוצאות</h2>${resultsView(S.results)}</section>`;
    document.getElementById("fsave").onclick = async () => {
      const el = document.getElementById("fkey"), key = el.value.trim(), msg = document.getElementById("fmsg"); el.value = "";
      if (!key) { msg.innerHTML = `<p class="lab-badge warn">הדבק מפתח קודם</p>`; return; }
      msg.innerHTML = `<p>${Lab.icon("clock")} בודק את המפתח מול גוגל…</p>`;
      try { const r = await Lab.api("/lab/api/flip/key", { key }); await load();
        document.getElementById("fmsg").innerHTML = `<p class="lab-badge ok">${Lab.icon("check")} המפתח נשמר ותקין${r.model_available ? "" : " (אבל המודל של הניסוי לא מופיע ברשימה שלו)"}</p>`; }
      catch (e) { msg.innerHTML = `<p class="lab-badge bad">${esc(e.message)}</p>`; }
    };
    const go = document.getElementById("fgo");
    if (go) go.onclick = async () => {
      try { S.job = await Lab.api("/lab/api/flip/start", {}); paint(); startPoll(); }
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
