// תמלול קטעי שיעורים במנועי גוגל מתוך הדפדפן (המפתח האישי נשאר באתר ולא יוצא ממנו). 07.12.2026.
// שימוש: להפעיל את שרת העזר
//   G35_AUDIO=parts G35_RAW=raw-<שם> python scripts/gemini35_bench_helper.py      (פתחה 3121)
// ואז להדביק את הקוד הזה בדף האתר המקומי (localhost:8080), אחרי שמשנים את MODEL ואת ONLY.
// מצב ההרצה: window.__gx. נעצר מעצמו כשנגמרת המכסה היומית (במסלול החינמי: 20 בקשות ביום לכל מנוע).
// ניקוד: ראו scripts/gemini35_score.py (כל 11 השיעורים) או השוואה ידנית על השיעורים שהושלמו.
// המפתח נבחר מרשימת המפתחות של האתר בכל בקשה: מעבר אוטומטי כשמפתח נגמר, ועצירה בתקרה החודשית
const G = await import('/src/lib/personalGemini.ts');
const MODEL = 'gemini-3-flash-preview';
const ONLY = /^(general_151849|general_303619|general_304989)--/; // שלושת השיעורים של ההשוואה; /./ לכולם
// ההנחיה שבה נמדדו גמיני 3 (89.22%) וגמיני 3.6 (85.55%) — לא לשנות בלי לרשום, אחרת ההשוואה אינה הוגנת
const PROMPT = 'אתה מתמלל מקצועי. תמלל את קובץ האודיו המצורף במדויק, מילה במילה. The spoken language is Hebrew. Transcribe only in that language.\nהחזר אך ורק את הטקסט המתומלל, ללא הקדמות, הסברים, כותרות או סימני ציטוט.';
window.__gx = { model: MODEL, done: 0, errors: [], waits: 0, empty: 0, finished: false, left: null, last: '' };
const sleep = (ms) => new Promise(z => setTimeout(z, ms));
const b64 = (buf) => { let s = ''; const u = new Uint8Array(buf); for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000)); return btoa(s); };
async function one(name) {
  const data = b64(await (await fetch('http://127.0.0.1:3121/audio/' + name)).arrayBuffer());
  for (let tries = 0; tries < 8; tries++) {
    const entry = G.pickGeminiKey();
    if (!entry) throw new Error('מכסה יומית — אין מפתח זמין (כולם נגמרו או הגיעו לתקרה)');
    let r;
    try {
      r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${MODEL}:generateContent`, {
        method: 'POST', headers: { 'x-goog-api-key': entry.key, 'Content-Type': 'application/json' },
        body: JSON.stringify({ contents: [{ role: 'user', parts: [{ text: PROMPT }, { inline_data: { mime_type: 'audio/mp3', data } }] }], generationConfig: { temperature: 0.1 } }) });
    } catch (e) { await sleep(15000); continue; }
    const j = await r.json().catch(() => ({}));
    if (r.ok) {
      const u = j.usageMetadata || {};
      G.recordGeminiKeySpend(entry.key, MODEL, u.promptTokenCount || 0, Math.max(0, (u.totalTokenCount || 0) - (u.promptTokenCount || 0)), 'audio');
      const c = (j.candidates || [])[0] || {};
      const text = ((c.content || {}).parts || []).map(p => p.text || '').join('').trim();
      if (!text) { window.__gx.empty++; if (tries < 2) { await sleep(20000); continue; } }
      await fetch('http://127.0.0.1:3121/save/' + name.replace('.mp3', ''), { method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ model: MODEL, text, finish: c.finishReason || null, usage: j.usageMetadata || null }) });
      return;
    }
    window.__gx.last = r.status + ' ' + String(j.error && j.error.message || '').slice(0, 160);
    if (r.status === 429 && /per day/i.test(window.__gx.last)) { G.markGeminiKeyExhausted(entry.id, 60, true); continue; } // המפתח הבא
    if (r.status === 429 || r.status === 503 || r.status === 500) { window.__gx.waits++; await sleep(45000); continue; }
    throw new Error(window.__gx.last);
  }
  throw new Error('failed after retries');
}
(async () => {
  const list = (await (await fetch('http://127.0.0.1:3121/list')).json()).filter(n => ONLY.test(n));
  window.__gx.left = list.length;
  for (const name of list) {
    try { await one(name); window.__gx.done++; } catch (e) {
      window.__gx.errors.push([name, String(e.message || e).slice(0, 160)]);
      if (String(e.message).includes('מכסה')) break;
    }
    window.__gx.left--; await sleep(7000);
  }
  window.__gx.finished = true;
})();
