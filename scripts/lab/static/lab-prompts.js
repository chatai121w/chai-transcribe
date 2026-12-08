/* ======================================================================
   מעבדת ההנחיות במרכז הבדיקות (08.12.2026): /lab/prompts/
   הועבר מהדף הישן (scripts/prompt_lab_page.html, פתחה 3126) — אותן פעולות, אותו שומר הוצאות —
   ונוסף שלב שני: אישור על הקלטה אחרת עם טקסט נכון. הנתונים: /lab/api/prompts/... (scripts/lab/prompt_api.py).
   ====================================================================== */
(function () {
  "use strict";
  const { esc, num, enc } = Lab;
  const P = "/lab/api/prompts/";
  const main = document.getElementById("main");
  const pct = x => Number(x).toFixed(2) + "%";
  const usd = x => x == null ? "לא ידוע" : Number(x).toFixed(2) + " דולר";
  let S = null, polling = null, confirmSimilar = false, TARGETS = null, BASES = null;
  const $ = id => document.getElementById(id);

  function layout() {
    main.innerHTML = `<h1 class="lab-h1">מעבדת ההנחיות</h1>
      <p class="lab-lead">ההוראות שקלוד מקבל כשהוא מתקן את התמלול. כל גרסה עוברת שני שלבים: ניסוי על שיעור הרב זילברמן, ואחר כך אישור
        על הקלטה אחרת שיש לה טקסט נכון מלא — כדי לוודא שהשיפור אינו רק התאמה לשיעור אחד. כל גרסה נשפטת מול השיא של כל הזמנים, עם הרעש.</p>
      <div class="lab-cards" id="cards"></div>
      <div class="lab-note" id="noiseNote" style="margin-top:12px"></div>

      <h2 class="lab-h2">${Lab.icon("layers")}גרסאות ההנחיה ושני השלבים</h2>
      <p class="lab-muted lab-small" style="margin-top:-4px">הכלל: <b>ניסוי</b> נפסל כשכל ההרצות על זילברמן מתחת לשיא, ועובר כשלפחות הרצה אחת אינה מתחת לשיא.
        <b>אישור</b> — אותו דבר מול השיא של התיקון בהקלטה האחרת (ואם אין בה עדיין תיקון — מול המנוע לבד). "עבר אישור" רק אחרי שעבר גם ניסוי.
        גרסה = הטקסט המדויק שנשלח לקלוד.</p>
      <div class="lab-tablewrap"><table class="lab-table"><thead><tr><th>גרסה</th><th>מצב</th><th>ניסוי · זילברמן</th><th>אישור · הקלטה אחרת</th><th></th></tr></thead>
        <tbody id="versions"></tbody></table></div>

      <h2 class="lab-h2">${Lab.icon("doc")}ההנחיה הטובה ביותר עד היום</h2>
      <div class="lab-grid2"><div class="lab-card"><h3>ההנחיה בעברית ${Lab.badge("kind", "תרגום לקריאה בלבד")}</h3>
          <div class="lab-pre lab-read" id="hebrewText" style="max-height:420px"></div></div>
        <div class="lab-card"><h3>ההנחיה המקורית</h3>
          <details class="lab-more"><summary>מה שנשלח לקלוד בפועל (באנגלית, לחץ כדי לפתוח)</summary><pre class="lab-pre ltr" id="origText"></pre></details>
          <p class="lab-muted lab-small">ההנחיה המקורית כתובה באנגלית. התרגום הוא לקריאה בלבד; הוא נשלח לקלוד רק אם בוחרים "ההנחיה כולה בעברית".</p></div></div>

      <h2 class="lab-h2">${Lab.icon("edit")}גרסה חדשה של ההנחיה</h2>
      <div class="lab-card">
        <div class="lab-row"><b>נקודת ההתחלה:</b>
          <label><input type="radio" name="start" value="original" checked> ההנחיה המקורית (מחזיקה בשיא)</label>
          <label><input type="radio" name="start" value="hebrew"> ההנחיה כולה בעברית (התרגום נשלח במקום המקורית)</label></div>
        <label class="lab-field" style="margin-top:12px"><span>התוספות שלך</span>
          <span class="lab-muted lab-small" style="font-weight:400">מה שתכתוב כאן יתווסף בסוף ההנחיה, כפרק בשם "הנחיות נוספות". אפשר לכתוב בעברית.</span>
          <textarea class="lab-input" id="additions" rows="4" placeholder="למשל: כשהרב אומר מספר סעיף, כתוב אותו באות עברית עם גרש (סעיף א')."></textarea></label>
        <details class="lab-more" style="margin-top:12px"><summary>עריכה מתקדמת: לערוך את כל ההנחיה</summary>
          <div class="lab-row" style="margin:8px 0"><label><input type="checkbox" id="fullOn"> להשתמש בטקסט שבתיבה הזאת כהנחיה כולה (במקום נקודת ההתחלה)</label>
            <button class="lab-pill sm" type="button" id="fullReset">${Lab.icon("reset")}להחזיר לנקודת ההתחלה</button></div>
          <textarea class="lab-input ltr" id="fullText" rows="14"></textarea></details>
        <h3 style="margin-top:14px">מה השתנה <span class="lab-muted lab-small" id="diffBase"></span></h3>
        <div class="lab-diff" id="diff"></div>
        <div class="lab-row" style="margin-top:12px;align-items:flex-end">
          <label class="lab-field"><span>שם לגרסה</span><input class="lab-input" type="text" id="label" maxlength="40" placeholder="למשל: סעיפים-באותיות"></label>
          <label class="lab-field" style="flex:2"><span>מה אתה מצפה שיקרה, ולמה (נרשם ביומן הלקחים)</span><input class="lab-input" type="text" id="hyp" maxlength="300"></label></div></div>

      <h2 class="lab-h2">${Lab.icon("play")}הרצה</h2>
      <div class="lab-card">
        <div class="lab-row"><b>שלב:</b><span class="lab-seg" role="group" aria-label="שלב">
          <button type="button" data-stage="experiment" aria-pressed="true">ניסוי · שיעור זילברמן</button>
          <button type="button" data-stage="confirm" aria-pressed="false">אישור · הקלטה אחרת עם טקסט נכון</button></span></div>
        <div id="confirmBox" class="lab-row lab-hidden" style="margin-top:12px;align-items:flex-end">
          <label class="lab-field"><span>ההקלטה</span><select class="lab-input" id="target"></select></label>
          <label class="lab-field"><span>התמלול שנשלח לתיקון (המנוע לבד)</span><select class="lab-input" id="base"></select></label>
          <div class="lab-small lab-muted" id="baseInfo" style="flex-basis:100%"></div></div>
        <p id="costLine" style="margin:12px 0 6px"></p>
        <div class="lab-row"><label><input type="checkbox" id="twice"> להריץ פעמיים כדי למדוד רעש (העלות כפולה)</label></div>
        <div class="lab-row" style="margin-top:6px"><label><input type="checkbox" id="raiseOn"> להגדיל את תקרת ההוצאה של היום ל-</label>
          <input class="lab-input" type="number" id="raiseVal" min="1" max="50" step="1" value="10" style="width:90px"> <span>דולר</span></div>
        <div style="margin-top:12px"><button class="lab-pill primary" id="runBtn" type="button">${Lab.icon("play")}<span id="runBtnText">הרצה</span></button></div>
        <div class="lab-status lab-hidden" id="status"></div></div>

      <h2 class="lab-h2">${Lab.icon("list")}כל ההרצות על זילברמן, מהטובה לחלשה</h2>
      <div class="lab-tablewrap"><table class="lab-table"><thead><tr><th>גרסה</th><th class="num">הצלחה</th><th class="num">מתוך</th><th class="num">שגיאות</th>
        <th class="num">עלות</th><th>מול השיא שהיה לפניה</th><th>לצפייה</th></tr></thead><tbody id="runs"></tbody></table></div>
      <p class="lab-muted lab-small">כל הרצה נספרת מחדש מול הסרגל הנוכחי (כולל תיקוני הסרגל), ונשפטת מול השיא שהיה בזמן שהורצה. "שיא חדש" רק כשהשיפור גדול מהרעש.</p>
      <section id="viewer" class="lab-hidden"><h2 class="lab-h2">${Lab.icon("eye")}<span id="viewTitle"></span></h2><div id="viewBody"></div></section>`;
  }

  function card(title, s, sub, isRecord) {
    return `<div class="lab-card ${isRecord ? "is-record" : ""}"><h3>${Lab.icon(isRecord ? "trophy" : "chart")}${esc(title)}</h3>
      <div class="lab-stat">${pct(s.percent)}</div><div class="lab-sub">${num(s.correct)} מתוך ${num(s.known)} מילים · ${num(s.errors)} שגיאות</div>
      ${sub ? `<div class="lab-sub">${esc(sub)}</div>` : ""}</div>`;
  }
  function renderBoard() {
    $("cards").innerHTML = (S.record ? card("השיא של כל הזמנים", S.record, "המנוע \"מאומן-שני\" ותיקון בקלוד, ההנחיה המקורית", true) : "")
      + (S.second ? card("אותה הנחיה בדיוק, הרצה שנייה", S.second, "מראה כמה התוצאה זזה מעצמה") : "")
      + card("המנוע לבד, בלי תיקון", S.engine, "מאומן-שני, 34 הדקות הראשונות");
    const m = S.measured_noise;
    $("noiseNote").innerHTML = `${Lab.icon("wave")}<div>הרעש: שתי הרצות של אותה הנחיה בדיוק נתנו ${m.a.errors} ו-${m.b.errors} שגיאות — הפרש של ${m.errors}
      שגיאות בלי ששום דבר השתנה. השופט קובע "שיא חדש" רק כשהגרסה החדשה צודקת ביותר מכ-${S.judge_noise} מילים מהשיא. ${esc(m.note)}</div>`;
  }
  const STATUS_BADGE = { "עבר אישור": "sure", "עבר ניסוי": "noise", "נפסל": "below", "לא נבדק": "kind" };
  function renderVersions() {
    const order = { "עבר אישור": 0, "עבר ניסוי": 1, "לא נבדק": 2, "נפסל": 3 };
    const vs = [...S.versions].sort((a, b) => order[a.status] - order[b.status]);
    $("versions").innerHTML = vs.map(v => `<tr><td><span class="lab-name">${esc(v.labels.join(" · "))}</span>
        <span class="lab-meta lab-ltr">${esc(v.version)}</span></td>
      <td>${Lab.badge(STATUS_BADGE[v.status] || "kind", v.status)}${v.manual ? `<span class="lab-meta">סומן ידנית: ${esc(v.manual.note || "")}</span>` : ""}</td>
      <td class="lab-small">${v.experiment.length ? v.experiment.map(e => `${pct(e.percent)} · ${esc(e.verdict || "")}`).join("<br>") : "<span class='lab-muted'>לא הורץ</span>"}</td>
      <td class="lab-small">${v.confirm.length ? v.confirm.map(c => `${esc(c.set)} / ${esc(c.item)}: ${pct(c.percent)} · ${esc(c.verdict || "")}
          <span class="lab-muted">(מול ${esc(c.against_kind || "")})</span>`).join("<br>") : "<span class='lab-muted'>עוד לא</span>"}</td>
      <td>${v.status !== "נפסל" ? `<button class="lab-pill sm" type="button" data-reject="${esc(v.version)}">${Lab.icon("ban")}סמן כנפסל</button>` : ""}</td></tr>`).join("")
      || `<tr><td colspan="5" class="lab-empty">אין גרסאות.</td></tr>`;
    document.querySelectorAll("[data-reject]").forEach(b => b.onclick = async () => {
      const note = prompt("למה הגרסה נפסלת? (נרשם ביומן השלבים)");
      if (note == null) return;
      try { await Lab.api(P + "mark", { version: b.dataset.reject, status: "נפסל", note }); await load(); }
      catch (e) { showStatus(e.message, true); }
    });
  }

  const startText = () => document.querySelector("input[name=start]:checked").value === "hebrew" ? S.hebrew : S.original;
  function builtPrompt() {
    const adds = $("additions").value.trim();
    let p = ($("fullOn").checked ? $("fullText").value : startText()).replace(/\s+$/, "");
    if (adds) p += S.additions_header + adds;
    return p + "\n";
  }
  function lineDiff(a, b) {
    const n = a.length, m = b.length, L = Array.from({ length: n + 1 }, () => new Int32Array(m + 1));
    for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--)
      L[i][j] = a[i] === b[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
    const out = []; let i = 0, j = 0;
    while (i < n && j < m) {
      if (a[i] === b[j]) { out.push(["same", a[i]]); i++; j++; }
      else if (L[i + 1][j] >= L[i][j + 1]) out.push(["del", a[i++]]);
      else out.push(["add", b[j++]]);
    }
    while (i < n) out.push(["del", a[i++]]);
    while (j < m) out.push(["add", b[j++]]);
    return out;
  }
  function renderDiff() {
    const base = startText(), hebrew = base === S.hebrew;
    $("diffBase").textContent = hebrew ? "(בהשוואה לתרגום העברי, שכולו נשלח במקום ההנחיה המקורית)" : "(בהשוואה להנחיה המקורית שמחזיקה בשיא)";
    const ops = lineDiff(base.replace(/\s+$/, "").split("\n"), builtPrompt().replace(/\s+$/, "").split("\n"));
    if (!ops.some(o => o[0] !== "same")) {
      $("diff").innerHTML = `<div class="gap">${hebrew ? "אין שינוי מעבר להחלפת ההנחיה כולה בתרגום העברי." : "אין שינוי: זו ההנחיה המקורית בדיוק."}</div>`;
      return;
    }
    let skipped = 0, html = "";
    ops.forEach((o, k) => {
      const near = ops.slice(Math.max(0, k - 2), k + 3).some(x => x[0] !== "same");
      if (o[0] === "same" && !near) { skipped++; return; }
      if (skipped) { html += `<div class="gap">… ${skipped} שורות שלא השתנו</div>`; skipped = 0; }
      html += `<div class="${o[0] === "same" ? "" : o[0]}">${esc((o[0] === "add" ? "+ " : o[0] === "del" ? "− " : "  ") + (o[1] || " "))}</div>`;
    });
    if (skipped) html += `<div class="gap">… ${skipped} שורות שלא השתנו</div>`;
    $("diff").innerHTML = html;
  }

  const stage = () => document.querySelector("[data-stage][aria-pressed=true]").dataset.stage;
  function currentBase() { return BASES && (BASES.bases || []).find(b => b.name === $("base").value); }
  function renderCost() {
    const times = $("twice").checked ? 2 : 1;
    const each = stage() === "confirm" ? (currentBase() || {}).cost : S.cost.average;
    $("costLine").textContent = (each == null ? "בחר הקלטה ותמלול כדי לראות את העלות." : "עלות משוערת: כ-" + (each * times).toFixed(2) + " דולר (" + times + " " + (times === 2 ? "הרצות" : "הרצה")
      + (stage() === "confirm" ? ", לפי ההרצה היקרה ביותר במעבדה ואורך התמלול" : ", כ-" + each.toFixed(2) + " דולר להרצה לפי " + S.cost.runs + " הרצות קודמות") + "). ")
      + "הוצאה במעבדה היום: " + S.spent_today.toFixed(2) + " דולר מתוך תקרה של " + S.cap.toFixed(2) + " דולר. המודל: פייבל 5.2, כמו בשיא.";
  }
  async function loadTargets() {
    if (!TARGETS) {
      TARGETS = (await Lab.api(P + "targets")).targets;
      $("target").innerHTML = TARGETS.map((t, i) => `<option value="${i}">${esc(t.set_title)} · ${esc(t.title)}</option>`).join("");
      $("target").onchange = loadBases;
    }
    await loadBases();
  }
  async function loadBases() {
    const t = TARGETS[+$("target").value];
    $("base").innerHTML = `<option>טוען…</option>`; $("baseInfo").textContent = "";
    try {
      BASES = await Lab.api(`${P}bases?set=${enc(t.set)}&item=${enc(t.item)}`);
      $("base").innerHTML = BASES.bases.map(b => `<option value="${esc(b.name)}">${esc(b.name)} · ${pct(b.percent)}${b.overlap ? " · בסיכון לחפיפה" : ""}</option>`).join("");
      const rec = BASES.correction_record;
      $("baseInfo").textContent = rec ? `השיא של התיקון בהקלטה הזאת: ${rec.name}, ${pct(rec.percent)} (${num(rec.correct)} מתוך ${num(BASES.words)}). ההרצה תישפט מולו.`
        : `אין עדיין תיקון בהקלטה הזאת — ההרצה תישפט מול התמלול שנשלח לתיקון (המנוע לבד).`;
    } catch (e) { $("baseInfo").textContent = e.message; }
    renderCost();
  }

  const VERDICT_CLS = v => v === "שיא חדש" ? "lab-ok" : v === "מתחת לשיא" ? "lab-bad" : "";
  function renderRuns() {
    $("runs").innerHTML = S.runs.map((r, i) => {
      const bits = [];
      if (r.imported) bits.push("יובא מהרצה קודמת");
      if (r.start === "hebrew") bits.push("ההנחיה בעברית");
      if (r.full_edit) bits.push("עריכה מלאה");
      if (r.additions) bits.push("עם תוספות");
      if (r.pair) bits.push("חלק מזוג");
      bits.push(Lab.date(r.stamp));
      return `<tr class="${r.is_record ? "is-record" : ""}"><td><span class="lab-name">${esc(r.label)}</span><span class="lab-meta">${esc(bits.join(" · "))}</span>
          ${r.note ? `<span class="lab-meta">${esc(r.note)}</span>` : ""}</td>
        <td class="num"><b>${pct(r.percent)}</b></td><td class="num">${num(r.correct)} מתוך ${num(r.known)}</td><td class="num">${num(r.errors)}</td>
        <td class="num">${usd(r.dollars)}</td>
        <td>${r.is_record ? Lab.badge("record", "מחזיק בשיא") : ""}${r.verdict && r.verdict !== "מדידה ראשונה" ? `${Lab.verdictBadge(r.verdict)}
          <span class="lab-meta"><span class="lab-delta">${r.delta > 0 ? "+" : ""}${r.delta}</span> מילים נכונות · רעש ${r.noise}</span>` : (!r.is_record ? esc(r.verdict || "") : "")}</td>
        <td><div class="lab-row" style="gap:4px">${[["prompt", "ההנחיה"], ["output", "הטקסט"], ["spots", "איפה השתפר ואיפה נפגע"]].map(([w, t]) =>
          `<button class="lab-pill sm" type="button" data-runview="${i}:${w}">${esc(t)}</button>`).join("")}</div></td></tr>`;
    }).join("");
    document.querySelectorAll("[data-runview]").forEach(b => b.onclick = () => { const [i, w] = b.dataset.runview.split(":"); view(S.runs[+i], w); });
  }
  async function view(r, what) {
    const box = $("viewer"), body = $("viewBody");
    box.classList.remove("lab-hidden");
    $("viewTitle").textContent = { prompt: "ההנחיה שנשלחה", output: "הטקסט שקלוד החזיר", spots: "איפה השתפר ואיפה נפגע, מול השיא" }[what] + " · " + r.label;
    body.innerHTML = `<p class="lab-muted">טוען…</p>`;
    box.scrollIntoView({ behavior: "smooth" });
    let data;
    try { data = await Lab.api(`${P}run?id=${enc(r.id)}&what=${what}`); }
    catch (e) { body.innerHTML = `<p class="lab-err">${esc(e.message)}</p>`; return; }
    if (what !== "spots") {
      const ltr = what === "prompt" && !/[א-ת]{20}/.test(data.text.slice(0, 400));
      body.innerHTML = `<div class="lab-pre ${ltr ? "ltr" : "lab-read"}">${esc(data.text)}</div>`;
      return;
    }
    if (data.same) { body.innerHTML = `<p>זו ההרצה שמחזיקה בשיא, ולכן אין מול מה להשוות.</p>`; return; }
    const pane = (k, title, good) => `<div class="lab-card"><h3>${esc(title)}</h3>${data[k].map(s => `<div class="lab-spot">
        <div><span class="ctx">${esc(s.before)} </span><b class="truth">${esc(s.truth)}</b><span class="ctx"> ${esc(s.after)}</span></div>
        <div>הגרסה הזאת: <span class="${good ? "lab-ok" : "lab-bad"}">${esc(s.new)}</span></div>
        <div>השיא: <span class="${good ? "lab-bad" : "lab-ok"}">${esc(s.record)}</span></div></div>`).join("") || `<p class="lab-muted">אין</p>`}</div>`;
    body.innerHTML = `<p>השוואה מקום מול מקום, רק במילים שהוכרעו בשמיעה. "מה נאמר" הוא ההכרעה; לצידו מה כתבה הגרסה הזאת ומה כתב השיא.
      שגיאות בגרסה הזאת: ${num(data.errors_new)}, בשיא: ${num(data.errors_record)}.</p>
      <div class="lab-grid2">${pane("השתפר", `כאן השתפר (${data["השתפר"].length} מקומות): הגרסה הזאת צדקה והשיא טעה`, true)}
        ${pane("נפגע", `כאן נפגע (${data["נפגע"].length} מקומות): השיא צדק והגרסה הזאת טעתה`, false)}</div>`;
  }

  function showStatus(text, isErr) {
    const s = $("status"); s.classList.remove("lab-hidden");
    s.innerHTML = `<div class="${isErr ? "lab-err" : ""}">${esc(text)}</div>`;
  }
  function renderJob(job) {
    const busy = job.running;
    $("runBtn").disabled = busy;
    $("runBtnText").textContent = busy ? "רץ…" : (confirmSimilar ? "הרצה בכל זאת (יש סיבה חדשה)" : "הרצה");
    if (!job.started && !job.error) return;
    const lines = [];
    if (job.stage) lines.push("שלב: " + job.stage);
    if (busy) lines.push(job.phase + " · עברו " + Math.round(Date.now() / 1000 - job.started_at) + " שניות");
    (job.results || []).forEach((r, k) => lines.push("הרצה " + (k + 1) + ": " + pct(r.percent) + " (" + num(r.correct) + " מתוך " + num(r.known)
      + ", " + num(r.errors) + " שגיאות), עלות " + usd(r.dollars) + ". " + r.sentence));
    if ((job.results || []).length === 2) lines.push("ההפרש בין שתי ההרצות של אותה גרסה: " + Math.abs(job.results[0].errors - job.results[1].errors) + " שגיאות.");
    if (job.lesson) lines.push(job.lesson);
    const s = $("status"); s.classList.remove("lab-hidden");
    s.innerHTML = lines.map(t => `<div>${esc(t)}</div>`).join("") + (job.error ? `<div class="lab-err">${esc(job.error)}</div>` : "");
  }
  async function poll() {
    const job = await Lab.api(P + "status");
    renderJob(job);
    if (!job.running) { clearInterval(polling); polling = null; await load(); }
  }
  async function run() {
    const raise = $("raiseOn").checked ? Number($("raiseVal").value) : null;
    const st = stage();
    const t = st === "confirm" && TARGETS ? TARGETS[+$("target").value] : null;
    const payload = {
      start: document.querySelector("input[name=start]:checked").value, additions: $("additions").value,
      full_prompt: $("fullOn").checked ? $("fullText").value : null, label: $("label").value, hypothesis: $("hyp").value,
      twice: $("twice").checked, raised_cap: raise, confirm_similar: confirmSimilar, stage: st,
      target: t ? { set: t.set, item: t.item, base: $("base").value } : null,
    };
    if (st === "experiment" && !payload.full_prompt && !payload.additions.trim() && payload.start === "original" &&
        !confirm("לא שינית כלום — זו ההנחיה המקורית בדיוק. להריץ בכל זאת (מודד רק את הרעש)?")) return;
    if (!confirm(`ההרצה עולה כסף (${$("costLine").textContent.split(".")[0]}). להריץ?`)) return;
    showStatus("בודק ביומן הלקחים אם ניסיון דומה כבר נפסל, ואת תקרת ההוצאה…");
    $("runBtn").disabled = true;
    try {
      await Lab.api(P + "run", payload);
      confirmSimilar = false;
      polling = setInterval(poll, 2000); poll();
    } catch (e) {
      $("runBtn").disabled = false;
      if (e.status === 409 && e.data && e.data.similar) {
        showStatus(e.message + "\n\n" + e.data.report, true);
        confirmSimilar = true; $("runBtnText").textContent = "הרצה בכל זאת (יש סיבה חדשה)";
        return;
      }
      showStatus(e.message, true);
    }
  }

  async function load() {
    S = await Lab.api(P + "state");
    renderBoard(); renderVersions(); renderCost(); renderRuns(); renderJob(S.job);
    $("hebrewText").textContent = S.hebrew;
    $("origText").textContent = S.original;
    if (!$("fullText").value) $("fullText").value = startText();
    renderDiff();
    if (S.job.running && !polling) polling = setInterval(poll, 2000);
  }
  function wire() {
    document.querySelectorAll("input[name=start]").forEach(r => r.addEventListener("change", () => {
      if (!$("fullOn").checked) $("fullText").value = startText();
      renderDiff();
    }));
    ["additions", "fullText"].forEach(id => $(id).addEventListener("input", () => { confirmSimilar = false; renderDiff(); }));
    $("fullOn").addEventListener("change", renderDiff);
    $("fullReset").addEventListener("click", () => { $("fullText").value = startText(); renderDiff(); });
    $("twice").addEventListener("change", renderCost);
    $("base").addEventListener("change", renderCost);
    $("runBtn").addEventListener("click", run);
    document.querySelectorAll("[data-stage]").forEach(b => b.addEventListener("click", () => {
      document.querySelectorAll("[data-stage]").forEach(x => x.setAttribute("aria-pressed", x === b ? "true" : "false"));
      const conf = b.dataset.stage === "confirm";
      $("confirmBox").classList.toggle("lab-hidden", !conf);
      if (conf) loadTargets().catch(e => showStatus(e.message, true)); else renderCost();
    }));
  }
  layout(); wire();
  load().catch(e => showStatus("הדף לא הצליח לטעון את הנתונים: " + e.message, true));
})();
