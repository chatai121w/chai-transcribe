/* בדיקת אילבן-לאבס (08.12.2026): /lab/eleven/ — הזנת מפתח, בדיקת עלות בדקה אחת, תמלול שיעור מהמבחן ומדידה:
   דיוק מול הטקסט הנכון, והאם הוא "מפצל" את המקומות ששלושת העדים שלנו הסכימו בהם וטעו (מול גמיני על אותם מקומות).
   השרת: scripts/lab/elevenlabs_test.py. המפתח נשמר רק במחשב, ולא חוזר לדף אף פעם (רק 4 תווים אחרונים). */
(function () {
  "use strict";
  const { esc, num } = Lab;
  const main = document.getElementById("main");
  let S = null, poll = null;
  const p2 = x => x == null ? "—" : Number(x).toFixed(2) + "%";
  const mins = s => s == null ? "—" : (s / 60).toFixed(1) + " דקות";

  function keyCard() {
    const sub = S.subscription;
    return `<section class="lab-card"><h2 class="lab-h">${Lab.icon("shield")} המפתח</h2>
      ${S.has_key ? `<p>מפתח שמור במחשב: <b dir="ltr">${esc(S.masked)}</b>.
          ${sub ? `חשבון: <b>${esc(sub.tier || "")}</b> · נשארו <b>${num(sub.left)}</b> קרדיטים מתוך ${num(sub.limit)}.` : ""}
          ${S.subscription_error ? `<span class="lab-badge warn">${esc(S.subscription_error)}</span>` : ""}</p>`
        : `<p class="lab-lead">עוד לא הוזן מפתח. איך מוציאים: נכנסים לאתר אילבן-לאבס ומתחברים, לוחצים על הפרופיל,
          בוחרים במסך המפתחות ויוצרים מפתח חדש. מעתיקים אותו ומדביקים כאן.</p>`}
      <div class="lab-row" style="gap:8px;flex-wrap:wrap;align-items:center">
        <input id="ekey" class="lab-input" type="password" autocomplete="off" spellcheck="false" dir="ltr"
          placeholder="${S.has_key ? "להחלפת המפתח — הדבק מפתח חדש" : "הדבק כאן את המפתח"}" style="flex:1;min-width:240px">
        <button class="lab-btn" id="esave" type="button">${Lab.icon("check")}שמור ובדוק</button></div>
      <p class="lab-muted lab-small">המפתח נשמר רק במחשב הזה, בקובץ מוסתר שלא עולה לגיט. הדף לא מציג אותו שוב.
        מהטלפון אי אפשר לשמור מפתח.</p><div id="ekeymsg"></div></section>`;
  }

  function runCard() {
    const busy = S.job && S.job.state === "running";
    return `<section class="lab-card"><h2 class="lab-h">${Lab.icon("flask")} הבדיקה</h2>
      <p class="lab-lead">שני שלבים: קודם <b>בדיקת עלות</b> על דקה אחת — כדי לדעת כמה קרדיטים עולה דקה, לפני ששולחים שיעור שלם.
        אחר כך <b>שיעור שלם</b>, שנמדד מול הטקסט הנכון ומול שלושת העדים שלנו.</p>
      <div class="lab-filters">
        <label>שיעור<select id="eles" class="lab-input">${S.lessons.map(l => `<option value="${esc(l.lesson)}">${esc(l.lesson)} · ${mins(l.seconds)}${l.done.length ? " · כבר נבדק" : ""}</option>`).join("")}</select></label>
        <label>מודל<select id="emodel" class="lab-input">${S.models.map((m, i) => `<option value="${esc(m)}">${esc(m)}${i === 0 ? " (החדש)" : ""}</option>`).join("")}</select></label></div>
      <div class="lab-row" style="gap:8px;flex-wrap:wrap;margin-top:8px">
        <button class="lab-btn" id="eprobe" type="button" ${!S.has_key || busy ? "disabled" : ""}>${Lab.icon("dollar")}בדיקת עלות — דקה אחת</button>
        <button class="lab-btn" id="efull" type="button" ${!S.has_key || busy ? "disabled" : ""}>${Lab.icon("play")}תמלל את כל השיעור ומדוד</button></div>
      <div id="econfirm"></div><div id="ejob" style="margin-top:10px"></div></section>`;
  }

  function jobView(j) {
    if (!j || j.state === "idle") return "";
    if (j.state === "running") return `<p>${Lab.icon("clock")} ${esc(j.step || "רץ")}…</p>`;
    if (j.state === "error") return `<p class="lab-badge bad">${esc(j.error || "נכשל")}</p>`;
    const r = j.result || {};
    let h = `<dl class="lab-kv"><dt>אורך</dt><dd>${mins(r.seconds)} · זמן תמלול ${num(r.took)} שניות</dd>
      <dt>קרדיטים</dt><dd>${r.credits == null ? "לא ידוע" : `${num(r.credits)} (כ-${num(r.credits_per_minute)} לדקה)`}${r.subscription_after ? ` · נשארו ${num(r.subscription_after.left)}` : ""}</dd>
      <dt>ביטחון לכל מילה</dt><dd>${r.has_confidence ? "יש" : "אין"}</dd>
      <dt>תחילת הטקסט</dt><dd>${esc(r.text_start || "")}</dd></dl>`;
    if (r.probe) {
      const les = S.lessons.find(l => l.lesson === j.lesson);
      if (r.credits_per_minute && les) h += `<p class="lab-lead">שיעור שלם (${mins(les.seconds)}) יעלה בערך <b>${num(Math.round(r.credits_per_minute * les.seconds / 60))}</b> קרדיטים.</p>`;
      return h;
    }
    const a = r.analysis; if (!a) return h;
    const s = a.score;
    h += `<h3 class="lab-mini-h">דיוק מול הטקסט הנכון</h3><div class="lab-tablewrap"><table class="lab-table"><thead><tr><th>מנוע</th><th class="num">נכונות</th><th class="num">אחוז הצלחה</th></tr></thead><tbody>
      <tr class="is-record"><td><b>אילבן-לאבס (${esc(j.model)})</b></td><td class="num">${num(s.correct)} מתוך ${num(s.words)}</td><td class="num"><b>${p2(s.percent)}</b></td></tr>
      ${a.compare.map(c => `<tr><td>${esc(c.name)}</td><td class="num">${num(c.correct)} מתוך ${num(c.words)}</td><td class="num">${p2(c.percent)}</td></tr>`).join("")}</tbody></table></div>`;
    const sp = a.split;
    if (sp) {
      const pc = (x, y) => y ? (100 * x / y).toFixed(1) + "%" : "—";
      h += `<h3 class="lab-mini-h">האם הוא מפצל את ההסכמות השגויות של שלושת העדים שלנו?</h3>
        <div class="lab-tablewrap"><table class="lab-table"><thead><tr><th></th><th class="num">אילבן-לאבס</th>${sp.has_gemini ? `<th class="num">גמיני (להשוואה)</th>` : ""}</tr></thead><tbody>
        <tr><td>שלושתם הסכימו וטעו (${num(sp.agree_wrong)}) — העד כתב נכון</td><td class="num"><b>${num(sp.el_right)}</b> (${pc(sp.el_right, sp.agree_wrong)})</td>${sp.has_gemini ? `<td class="num">${num(sp.gem_right)} (${pc(sp.gem_right, sp.agree_wrong)})</td>` : ""}</tr>
        <tr><td>שלושתם הסכימו וצדקו (${num(sp.agree_right)}) — העד חלק וטעה</td><td class="num">${num(sp.el_dissent_wrong)} (${pc(sp.el_dissent_wrong, sp.agree_right)})</td>${sp.has_gemini ? `<td class="num">${num(sp.gem_dissent_wrong)} (${pc(sp.gem_dissent_wrong, sp.agree_right)})</td>` : ""}</tr>
        <tr><td>כשהוא לבד מול שלושה — כמה מהפעמים הוא צודק</td><td class="num"><b>${pc(sp.el_right, sp.el_right + sp.el_dissent_wrong)}</b></td>${sp.has_gemini ? `<td class="num">${pc(sp.gem_right, sp.gem_right + sp.gem_dissent_wrong)}</td>` : ""}</tr>
        ${sp.has_gemini ? `<tr><td>צדק במקום שגם גמיני טעה בו</td><td class="num">${num(sp.el_only_right)}</td><td></td></tr>` : ""}
        </tbody></table></div>
        <h3 class="lab-mini-h">לפי הביטחון שלו — כשהוא חולק על שלושה</h3>
        <div class="lab-tablewrap"><table class="lab-table"><thead><tr><th>ביטחון</th><th class="num">חלק וצדק</th><th class="num">חלק וטעה</th><th class="num">צודק</th></tr></thead><tbody>
        ${Object.entries(sp.bands).map(([b, v]) => `<tr><td dir="ltr" style="text-align:right">${esc(b)}</td><td class="num">${num(v.dissent_right)}</td><td class="num">${num(v.dissent_wrong)}</td><td class="num">${pc(v.dissent_right, v.dissent_right + v.dissent_wrong)}</td></tr>`).join("")}
        </tbody></table></div>
        <p class="lab-muted lab-small">אם בביטחון הגבוה הוא צודק ברוב הפעמים כשהוא חולק — זה הסימן שחסר לנו כדי להאמין לעד ממשפחה אחרת.
          ההרצה נשמרה בתיקיית ההרצות, ואפשר להשתמש בה כעד בתיקון.</p>`;
    }
    return h;
  }

  function paintJob() { const b = document.getElementById("ejob"); if (b) b.innerHTML = jobView(S.job); }
  function startPoll() {
    clearInterval(poll);
    poll = setInterval(async () => {
      S.job = await Lab.api("/lab/api/eleven/job").catch(() => S.job);
      paintJob();
      if (!S.job || S.job.state !== "running") { clearInterval(poll); await load(); }
    }, 2000);
  }

  function paint() {
    main.innerHTML = `<h1 class="lab-h1">${Lab.icon("flask")} בדיקת אילבן-לאבס</h1>
      <p class="lab-lead">מנוע תמלול ממשפחה אחרת משלנו, שמחזיר גם ביטחון לכל מילה. השאלה: האם הוא צודק במקומות ששלושת העדים שלנו
        הסכימו בהם וטעו — ומתי אפשר להאמין לו.</p>${keyCard()}${runCard()}`;
    paintJob();
    document.getElementById("esave").onclick = async () => {
      const el = document.getElementById("ekey"), msg = document.getElementById("ekeymsg");
      const key = el.value.trim(); if (!key) { msg.innerHTML = `<p class="lab-badge warn">הדבק מפתח קודם</p>`; return; }
      msg.innerHTML = `<p>${Lab.icon("clock")} בודק את המפתח מול אילבן-לאבס…</p>`;
      try { await Lab.api("/lab/api/eleven/key", { key }); el.value = ""; await load(); }
      catch (e) { el.value = ""; msg.innerHTML = `<p class="lab-badge bad">${esc(e.message)}</p>`; }
    };
    const go = async probe => {
      const lesson = document.getElementById("eles").value, model = document.getElementById("emodel").value;
      const les = S.lessons.find(l => l.lesson === lesson), box = document.getElementById("econfirm");
      if (!probe) {
        const left = S.subscription ? S.subscription.left : null;
        box.innerHTML = `<div class="lab-note" style="margin-top:8px">לשלוח ${mins(les && les.seconds)} שמע (${esc(lesson)}) לאילבן-לאבס?
          ${left != null ? `נשארו ${num(left)} קרדיטים.` : ""} מומלץ להריץ קודם בדיקת עלות.
          <div class="lab-row" style="gap:8px;margin-top:6px"><button class="lab-btn" id="eyes" type="button">${Lab.icon("check")}כן, שלח</button>
          <button class="lab-btn" id="eno" type="button">ביטול</button></div></div>`;
        document.getElementById("eno").onclick = () => { box.innerHTML = ""; };
        document.getElementById("eyes").onclick = async () => { box.innerHTML = ""; await send(lesson, model, false); };
        return;
      }
      await send(lesson, model, true);
    };
    const send = async (lesson, model, probe) => {
      try { S.job = await Lab.api("/lab/api/eleven/run", { lesson, model, probe }); paintJob(); startPoll(); }
      catch (e) { document.getElementById("ejob").innerHTML = `<p class="lab-badge bad">${esc(e.message)}</p>`; }
    };
    document.getElementById("eprobe").onclick = () => go(true);
    document.getElementById("efull").onclick = () => go(false);
    if (S.job && S.job.state === "running") startPoll();
  }

  async function load() { S = await Lab.api("/lab/api/eleven/status"); paint(); }
  load().catch(Lab.fail);
})();
