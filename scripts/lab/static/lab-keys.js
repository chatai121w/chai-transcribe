/* מפתחות גוגל (08.12.2026): /lab/keys/ — רשימת המפתחות החינמיים, והוספת מפתח חדש לסוף הרשימה בלי לדרוס את הקודמים.
   כשהמכסה של מפתח נגמרת, הניסויים עוברים מיד לבא. השרת: scripts/lab/gemini_keys.py. מוצגים רק 4 תווים אחרונים. */
(function () {
  "use strict";
  const { esc, num } = Lab;
  const main = document.getElementById("main");
  let K = [];

  function paint(msg) {
    const avail = K.filter(k => !k.exhausted).length;
    main.innerHTML = `<h1 class="lab-h1">${Lab.icon("shield")} מפתחות גוגל</h1>
      <p class="lab-lead">המפתחות החינמיים של גמיני, לפי סדר השימוש. כשהמכסה היומית של מפתח נגמרת, הניסויים עוברים מיד למפתח הבא,
        בלי לעצור. מפתח חדש <b>נוסף לסוף הרשימה</b> — הקודמים לא נמחקים ולא נדרסים.</p>
      <section class="lab-card"><h2 class="lab-h">${Lab.icon("list")} המפתחות השמורים <span class="lab-count">${num(K.length)}</span></h2>
        ${K.length ? `<div class="lab-tablewrap"><table class="lab-table"><thead><tr><th>#</th><th>מפתח</th><th>מצב</th></tr></thead><tbody>
          ${K.map(k => `<tr class="${k.current ? "is-record" : ""}"><td class="num">${num(k.n)}</td><td dir="ltr" style="text-align:right"><b>${esc(k.masked)}</b></td>
            <td>${k.exhausted ? `<span class="lab-badge warn">המכסה נגמרה עד ${esc(k.until)}</span>` : k.current ? `<span class="lab-badge ok">בשימוש עכשיו</span>` : `<span class="lab-badge">מחכה בתור</span>`}</td></tr>`).join("")}
          </tbody></table></div><p class="lab-muted lab-small">${num(avail)} מתוך ${num(K.length)} זמינים עכשיו. המכסה מתחדשת כל יום בערך ב-10:00 בבוקר.</p>`
          : `<p class="lab-empty">עוד אין מפתחות.</p>`}</section>
      <section class="lab-card"><h2 class="lab-h">${Lab.icon("plus")} הוספת מפתח</h2>
        <div class="lab-row" style="gap:8px;flex-wrap:wrap"><input id="kkey" class="lab-input" type="password" autocomplete="off" spellcheck="false" dir="ltr"
          placeholder="הדבק כאן מפתח חינמי נוסף" style="flex:1;min-width:240px">
          <button class="lab-btn" id="kadd" type="button">${Lab.icon("plus")}הוסף ובדוק</button></div>
        <p class="lab-muted lab-small">המפתח נבדק מול גוגל (בדיקה שלא צורכת מהמכסה) ונשמר רק במחשב הזה, בקובץ מוסתר שלא עולה לגיט.
          לפי תנאי גוגל, מפתחות מאותו פרויקט חולקים את אותה מכסה — מפתח נוסף עוזר רק אם הוא מפרויקט אחר.
          אל תוסיף מפתח בתשלום: הניסויים לא יודעים להבחין, ומפתח בתשלום יחויב.</p>
        <div id="kmsg">${msg || ""}</div></section>`;
    document.getElementById("kadd").onclick = async () => {
      const el = document.getElementById("kkey"), key = el.value.trim(); el.value = "";
      const box = document.getElementById("kmsg");
      if (!key) { box.innerHTML = `<p class="lab-badge warn">הדבק מפתח קודם</p>`; return; }
      box.innerHTML = `<p>${Lab.icon("clock")} בודק את המפתח מול גוגל…</p>`;
      try {
        const r = await Lab.api("/lab/api/keys/add", { key });
        K = r.keys || K;
        paint(r.added ? `<p class="lab-badge ok">${Lab.icon("check")} המפתח ${esc(r.masked)} נוסף לסוף הרשימה</p>`
                      : `<p class="lab-badge warn">${esc(r.message || "המפתח כבר שמור")}</p>`);
      } catch (e) { box.innerHTML = `<p class="lab-badge bad">${esc(e.message)}</p>`; }
    };
  }
  async function load() { K = (await Lab.api("/lab/api/keys")).keys || []; paint(); }
  load().catch(Lab.fail);
})();
