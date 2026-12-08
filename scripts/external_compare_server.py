# -*- coding: utf-8 -*-
"""דף מקומי להשוואת תמלול חיצוני מול המנועים שלנו (08.12.2026).

מאזין רק למחשב הזה (127.0.0.1), בפתחה 3125 — מחוץ לטווח שהשומר והאתר סורקים (3000–3019).
דוחה בקשות שלא הגיעו מהדף עצמו, ומגביל את גודל הבקשה. הניקוד עצמו: scripts/external_compare.py.

    python scripts/external_compare_server.py
    http://127.0.0.1:3125/                                    כל המבחנים וההקלטות
    http://127.0.0.1:3125/item/<מבחן>/<הקלטה>                  דף הקלטה אחת
    http://127.0.0.1:3125/item/clean-gemara/<שם התיקייה>      לשיעורי הגמרא הנקיים (למשל clean-gemara-dahan_arachin20)
    ?dry=1 בסוף הכתובת: ניסיון בלבד — לא נשמר ולא נרשם ביומן (לבדיקת הכלי).
"""
from __future__ import annotations

import io
import json
import mimetypes
import os
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
import external_compare as ec  # noqa: E402

PORT = 3125
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
ALLOWED_ORIGINS = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}
MAX_BODY = 25 * 1024 * 1024          # 25 מגה לבקשה
MAX_TEXT = 3_000_000                 # תווים
SAVE_LOCK = threading.Lock()


def _history(set_id: str, item_id: str) -> list[dict]:
    rows = ec._history_rows(set_id, item_id)
    return [{k: r[k] for k in ("file", "stamp", "source", "overlap", "correct", "words", "percent", "verdict")}
            for r in reversed(rows)]


def sets_payload() -> list[dict]:
    out = []
    for sid, meta in ec.SETS.items():
        items = []
        for it in ec.list_items(sid):
            items.append({**it, "history": len(ec._history_rows(sid, it["id"]))})
        out.append({"id": sid, "title": meta["title"], "about": meta["about"], "overlap": meta["overlap"],
                    "overlap_why": meta["overlap_why"], "items": items})
    return out


def item_payload(set_id: str, item_id: str) -> dict:
    item_id = ec.resolve_item(set_id, item_id)
    meta = ec.SETS[set_id]
    title = next(x["title"] for x in ec.list_items(set_id) if x["id"] == item_id)
    return {"set": set_id, "item": item_id, "title": title, "set_title": meta["title"], "about": meta["about"],
            "method": meta["method"], "unit": meta["unit"], "overlap": meta["overlap"],
            "overlap_why": meta["overlap_why"], "ours": ec.ours_table(set_id, item_id),
            "history": _history(set_id, item_id)}


class Handler(BaseHTTPRequestHandler):
    server_version = "external-compare"

    # ---------- עזר
    def _local(self) -> bool:
        if self.client_address[0] != "127.0.0.1":
            return False
        return (self.headers.get("Host") or "") in ALLOWED_HOSTS     # נגד הפניית שם מבחוץ לכתובת המקומית

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code: int, payload):
        self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _page(self, html: str):
        self._send(200, html.encode("utf-8"), "text/html; charset=utf-8",
                   {"Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                               "script-src 'self' 'unsafe-inline'; media-src 'self'; img-src 'self' data:",
                    "X-Frame-Options": "SAMEORIGIN"})

    def log_message(self, *args):
        pass

    # ---------- קריאה
    def do_GET(self):
        if not self._local():
            self._json(403, {"error": "רק מהמחשב הזה"}); return
        url = urlparse(self.path)
        parts = [unquote(p) for p in url.path.split("/") if p]
        q = parse_qs(url.query)
        try:
            if not parts:
                self._page(PAGE.replace("__VIEW__", "home")); return
            if parts[0] == "item" and len(parts) == 3:
                ec.resolve_item(parts[1], parts[2])
                self._page(PAGE.replace("__VIEW__", "item")); return
            if parts[0] == "audio" and len(parts) == 3:
                self._audio(parts[1], parts[2], "download" in q); return
            if parts == ["api", "sets"]:
                self._json(200, sets_payload()); return
            if parts == ["api", "item"]:
                self._json(200, item_payload(q["set"][0], q["item"][0])); return
            if parts == ["api", "history-entry"]:
                sid, iid = q["set"][0], ec.resolve_item(q["set"][0], q["item"][0])
                name = q["file"][0]
                if not re.fullmatch(r"[\w֐-׿\-. ]{1,120}\.json", name) or ".." in name:
                    raise KeyError("שם קובץ לא תקין")
                path = os.path.join(ec.STORE, sid, iid, name)
                self._json(200, json.load(io.open(path, encoding="utf-8"))); return
        except (KeyError, IndexError, FileNotFoundError) as err:
            self._json(404, {"error": str(err).strip("'") or "לא נמצא"}); return
        self._json(404, {"error": "לא נמצא"})

    do_HEAD = do_GET

    def _audio(self, set_id: str, item_id: str, download: bool):
        path = ec.audio_path(set_id, item_id)
        if not path or not os.path.exists(path):
            self._json(404, {"error": "אין קובץ שמע להקלטה הזאת"}); return
        size = os.path.getsize(path)
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        start, end, code = 0, size - 1, 200
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
            else:
                start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
            if start > end:
                self.send_response(416); self.send_header("Content-Range", f"bytes */{size}"); self.end_headers(); return
            code = 206
        name = f"{set_id}-{ec.resolve_item(set_id, item_id)}{os.path.splitext(path)[1]}"
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Disposition", ("attachment" if download else "inline") + f"; filename*=UTF-8''{quote(name)}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as fh:
            fh.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = fh.read(min(65536, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (ConnectionError, OSError):
                    return
                left -= len(chunk)

    # ---------- שליחה
    def do_POST(self):
        if not self._local():
            self._json(403, {"error": "רק מהמחשב הזה"}); return
        origin = self.headers.get("Origin")
        if origin is not None and origin not in ALLOWED_ORIGINS:
            self._json(403, {"error": "בקשה ממקור אחר נדחתה"}); return
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            self._json(415, {"error": "רק ג'ייסון"}); return
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY:
            self._json(413, {"error": "הבקשה גדולה מדי (עד 25 מגה)"}); return
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            path = urlparse(self.path).path
            if path == "/api/parse":
                self._json(200, self._parse(body)); return
            if path == "/api/score":
                self._json(200, self._score(body)); return
            if path == "/api/examples":
                sid, iid = body["set"], body["item"]
                parsed = ec.parse_input(self._text(body))
                res = ec.score(sid, iid, parsed["text"], body.get("source") or "", bool(body.get("overlap")),
                               parsed["segments"], examples_vs=body.get("vs"))
                self._json(200, res["examples"]); return
        except (KeyError, ValueError) as err:
            self._json(400, {"error": str(err).strip("'")}); return
        except Exception as err:          # תקלה — מוחזרת לדף, לא מפילה את השרת
            self._json(500, {"error": f"תקלה: {err}"}); return
        self._json(404, {"error": "לא נמצא"})

    @staticmethod
    def _text(body: dict) -> str:
        text = body.get("text") or ""
        if not isinstance(text, str) or len(text) > MAX_TEXT:
            raise ValueError("הטקסט ארוך מדי")
        return text

    @staticmethod
    def _parse(body: dict) -> dict:
        import base64
        name = str(body.get("name") or "")[:200]
        data = base64.b64decode(body.get("data") or "", validate=False)
        if len(data) > MAX_BODY:
            raise ValueError("הקובץ גדול מדי")
        parsed = ec.parse_input(data, name)
        if len(parsed["text"]) > MAX_TEXT:
            raise ValueError("הטקסט ארוך מדי")
        return {"text": parsed["text"], "format": parsed["format"], "words": len(parsed["text"].split())}

    def _score(self, body: dict) -> dict:
        sid, iid = body["set"], ec.resolve_item(body["set"], body["item"])
        source = re.sub(r"\s+", " ", str(body.get("source") or "")).strip()[:80]
        if not source:
            raise ValueError("צריך לכתוב את שם השירות")
        parsed = ec.parse_input(self._text(body))
        if not parsed["text"].strip():
            raise ValueError("הטקסט ריק")
        overlap = bool(body.get("overlap"))
        res = ec.score(sid, iid, parsed["text"], source, overlap, parsed["segments"])
        res["format"] = parsed["format"]
        if body.get("dry_run"):
            res["saved"] = None
            res["dry_run"] = True
        else:
            with SAVE_LOCK:
                res["saved"] = os.path.relpath(ec.save(sid, iid, parsed["text"], source, overlap, res,
                                                       body.get("format") or parsed["format"]), HERE)
        return res


ICONS = {
    "head": '<path d="M4 15v-3a8 8 0 0 1 16 0v3"/><rect x="3" y="14" width="4" height="6" rx="1.5"/><rect x="17" y="14" width="4" height="6" rx="1.5"/>',
    "down": '<path d="M12 4v11"/><path d="m7 10 5 5 5-5"/><path d="M5 20h14"/>',
    "up": '<path d="M12 20V9"/><path d="m7 14 5-5 5 5"/><path d="M5 4h14"/>',
    "scale": '<path d="M12 4v16"/><path d="M7 20h10"/><path d="M5 7h14"/><path d="m5 7-3 6a3 3 0 0 0 6 0z"/><path d="m19 7-3 6a3 3 0 0 0 6 0z"/>',
    "trophy": '<path d="M8 4h8v5a4 4 0 0 1-8 0z"/><path d="M16 6h3a3 3 0 0 1-3 4"/><path d="M8 6H5a3 3 0 0 0 3 4"/><path d="M12 13v4"/><path d="M8 20h8"/>',
    "check": '<path d="m5 12 4 4 10-10"/>',
    "x": '<path d="M6 6l12 12M18 6 6 18"/>',
    "clock": '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',
    "book": '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M4 19V5"/>',
    "doc": '<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4"/><path d="M9 12h6M9 16h6"/>',
    "warn": '<path d="M12 4 2 20h20z"/><path d="M12 10v4M12 17v.5"/>',
    "back": '<path d="m9 6 6 6-6 6"/>',
    "list": '<path d="M8 6h12M8 12h12M8 18h12"/><circle cx="4" cy="6" r="1"/><circle cx="4" cy="12" r="1"/><circle cx="4" cy="18" r="1"/>',
}

PAGE = r"""<!doctype html><html dir="rtl" lang="he"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>השוואת תמלול חיצוני</title>
<style>
:root{--cream:#faf7f0;--paper:#fffdf9;--navy:#1f2a44;--navy2:#2e3d5f;--gold:#b8902f;--gold2:#e9dcb8;--ink:#1c2233;
--muted:#6b7085;--line:#d9d3c4;--good:#2f6b45;--bad:#9a3324;--mid:#7a6420}
*{box-sizing:border-box}
body{margin:0;background:var(--cream);color:var(--ink);font:16px/1.65 "Segoe UI","Arial",sans-serif}
h1,h2,h3{font-family:"David","Frank Ruhl Libre","Times New Roman",serif;color:var(--navy);font-weight:700;margin:0}
a{color:var(--navy);text-decoration:none;border-bottom:1px solid var(--gold2)}a:hover{border-bottom-color:var(--gold)}
svg.i{width:20px;height:20px;fill:none;stroke:var(--gold);stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round;vertical-align:-4px;margin-left:6px;flex:none}
header{background:var(--paper);border-bottom:2px solid var(--navy);box-shadow:0 2px 0 var(--gold2)}
header .in{max-width:1180px;margin:0 auto;padding:18px 24px;display:flex;align-items:center;gap:14px}
header h1{font-size:28px;letter-spacing:.3px}header .sub{color:var(--muted);font-size:14px}
.crumb{max-width:1180px;margin:14px auto 0;padding:0 24px;color:var(--muted);font-size:14px}
main{max-width:1180px;margin:0 auto;padding:18px 24px 60px}
.card{background:var(--paper);border:1px solid var(--navy);border-radius:12px;padding:22px 24px;margin:0 0 20px;box-shadow:0 1px 0 var(--gold2),0 8px 24px -18px rgba(31,42,68,.45)}
.card h2{font-size:23px;display:flex;align-items:center;margin-bottom:6px}
.card h3{font-size:19px;display:flex;align-items:center;margin:14px 0 8px}
.muted{color:var(--muted)}.small{font-size:14px}
.badge{display:inline-flex;align-items:center;gap:4px;border:1px solid var(--gold);color:var(--mid);background:#fbf5e6;border-radius:999px;padding:1px 10px;font-size:13px;margin-inline-start:8px;white-space:nowrap}
.badge.navy{border-color:var(--navy);color:var(--navy);background:#eef1f7}
table{width:100%;border-collapse:collapse;font-size:15px}
th{color:var(--navy);font-weight:600;text-align:right;border-bottom:2px solid var(--navy);padding:8px 10px;background:#f5f1e6}
td{border-bottom:1px solid var(--line);padding:8px 10px;vertical-align:middle}
tr.ext td{background:#fbf3dc;font-weight:600}tr.ext td:first-child{box-shadow:inset -4px 0 0 var(--gold)}
.bar{height:8px;border-radius:4px;background:#ece7da;min-width:120px;overflow:hidden}.bar i{display:block;height:100%;background:var(--navy2)}
tr.ext .bar i{background:var(--gold)}
.links a{margin-inline-end:14px;display:inline-flex;align-items:center}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:18px}@media(max-width:860px){.grid2{grid-template-columns:1fr}}
textarea{width:100%;min-height:260px;border:1px solid var(--navy);border-radius:10px;padding:12px 14px;font:16px/1.7 "David","Segoe UI",serif;background:#fff;resize:vertical}
input[type=text]{border:1px solid var(--navy);border-radius:8px;padding:9px 12px;font-size:16px;width:100%;background:#fff}
textarea:focus,input:focus{outline:2px solid var(--gold);outline-offset:1px}
.drop{border:1.5px dashed var(--navy);border-radius:10px;padding:16px;text-align:center;color:var(--navy);background:#f7f4ec;cursor:pointer;margin:10px 0}
.drop.over{background:#fbf3dc;border-color:var(--gold)}
.row{display:flex;gap:16px;align-items:flex-end;flex-wrap:wrap;margin-top:12px}.row>div{flex:1;min-width:220px}
label.cb{display:flex;gap:10px;align-items:flex-start;background:#f7f4ec;border:1px solid var(--line);border-radius:10px;padding:10px 12px;margin-top:12px;cursor:pointer}
label.cb input{margin-top:6px;accent-color:var(--navy);width:18px;height:18px}
button.go{background:var(--navy);color:#fff;border:0;border-radius:10px;padding:12px 34px;font-size:18px;font-family:"David","Segoe UI",serif;cursor:pointer;display:inline-flex;align-items:center;box-shadow:inset 0 -2px 0 var(--gold)}
button.go svg.i{stroke:var(--gold2)}button.go:disabled{opacity:.55;cursor:wait}
button.lite{background:#fff;color:var(--navy);border:1px solid var(--navy);border-radius:8px;padding:5px 14px;font-size:14px;cursor:pointer}
.big{display:flex;gap:24px;align-items:center;flex-wrap:wrap;margin:6px 0 10px}
.big .num{font:700 46px/1 "David","Times New Roman",serif;color:var(--navy)}.big .of{color:var(--muted)}
.verdict{border-radius:10px;padding:10px 14px;margin:6px 0;border:1px solid var(--line);background:#fff;display:flex;gap:8px;align-items:flex-start}
.verdict b.v{font-size:17px}.verdict.new{border-color:var(--good);background:#eef6ef}.verdict.new b.v{color:var(--good)}
.verdict.below{border-color:var(--bad);background:#fbefec}.verdict.below b.v{color:var(--bad)}
.verdict.noise{border-color:var(--gold);background:#fbf5e6}.verdict.noise b.v{color:var(--mid)}
.note{border-inline-start:3px solid var(--gold);background:#fbf7ea;padding:8px 12px;border-radius:6px;margin:6px 0;font-size:15px}
.ex{list-style:none;padding:0;margin:0}.ex li{border:1px solid var(--line);border-radius:8px;padding:8px 12px;margin:0 0 8px;background:#fff;font-size:15px}
.ex .ctx{color:var(--muted)}.ex .tr{font-weight:700;color:var(--navy);background:#f3ecd7;padding:0 4px;border-radius:4px}
.ex .who{display:grid;grid-template-columns:max-content 1fr;gap:2px 10px;margin-top:4px}
.ok{color:var(--good)}.no{color:var(--bad)}
.err{color:var(--bad);font-weight:600;margin-top:10px}
.setcard summary{cursor:pointer;list-style:none}.setcard summary::-webkit-details-marker{display:none}
.dry{background:#fbefec;border:1px solid var(--bad);color:var(--bad);border-radius:8px;padding:8px 12px;margin-bottom:14px}
audio{width:100%;margin-top:8px}
.hidden{display:none}
</style></head><body>
<header><div class="in"><svg class="i" viewBox="0 0 24 24" style="width:34px;height:34px">__ICON_scale__</svg>
<div><h1>השוואת תמלול חיצוני</h1><div class="sub">תמלול משירות אחר, נמדד באותו סרגל בדיוק כמו המנועים שלנו — מול השיא של כל הזמנים</div></div></div></header>
<div class="crumb" id="crumb"></div>
<main id="main"><div class="card muted">טוען…</div></main>
<script>
const VIEW = "__VIEW__";
const ICONS = __ICONS__;
const I = n => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n] || ""}</svg>`;
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const pct = x => x == null ? "—" : (Math.round(x * 100) / 100).toFixed(2) + "%";
const num = x => x == null ? "—" : Number(x).toLocaleString("he-IL");
const KIND = {"external-now": "השירות שהגשת", "ours": "שלנו", "external-before": "שירות חיצוני שנמדד בעבר", "external-submitted": "הגשה קודמת"};
const DRY = new URLSearchParams(location.search).get("dry") === "1";
const main = document.getElementById("main");
async function api(path, body) {
  const r = await fetch(path, body ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)} : {});
  const j = await r.json().catch(() => ({error: "תשובה לא תקינה"}));
  if (!r.ok) throw new Error(j.error || ("שגיאה " + r.status));
  return j;
}

/* ---------- דף הבית: כל המבחנים וההקלטות ---------- */
async function home() {
  document.getElementById("crumb").innerHTML = "";
  const sets = await api("/api/sets");
  main.innerHTML = `<div class="card"><h2>${I("book")}איך זה עובד</h2>
    <p>בוחרים הקלטה, מורידים את השמע, מתמללים אותו בשירות אחר, ומדביקים או מעלים את התוצאה בדף ההקלטה.
    הכלי סופר אותה באותו סרגל שבו נמדדו המנועים שלנו על אותה הקלטה, משווה לשיא של כל הזמנים, ושומר בהיסטוריה.</p></div>` +
  sets.map(s => `<details class="card setcard" ${s.items.length < 13 ? "open" : ""}><summary><h2>${I("list")}${esc(s.title)}
      ${s.overlap ? `<span class="badge">${I("warn")}בסיכון לחפיפה כברירת מחדל</span>` : `<span class="badge navy">נקי</span>`}
      <span class="badge navy">${s.items.length} הקלטות</span></h2>
      <div class="muted small">${esc(s.about)}</div></summary>
    <table style="margin-top:12px"><tr><th>הקלטה</th><th>פעולות</th><th>הגשות קודמות</th></tr>
    ${s.items.map(it => `<tr><td>${esc(it.title)}</td><td class="links">
      <a href="/item/${encodeURIComponent(s.id)}/${encodeURIComponent(it.id)}">${I("doc")}לדף ההקלטה</a>
      <a href="/audio/${encodeURIComponent(s.id)}/${encodeURIComponent(it.id)}?download=1">${I("down")}הורדת השמע</a></td>
      <td>${it.history || "—"}</td></tr>`).join("")}</table></details>`).join("");
}

/* ---------- דף הקלטה אחת ---------- */
let ITEM = null, LAST_TEXT = "", LAST_SOURCE = "";
function engineTable(rows, unit, limit) {
  const max = Math.max(1, ...rows.map(r => r.words || 1));
  let shown = limit ? rows.slice(0, limit) : rows;
  if (limit && !shown.some(r => r.kind === "external-now")) shown = shown.concat(rows.filter(r => r.kind === "external-now"));
  const place = new Map(rows.map((r, i) => [r, i + 1]));
  return `<table><tr><th>מקום</th><th>נוסח</th><th>סוג</th><th>מסלול</th><th>נכונות</th><th>אחוז הצלחה</th><th></th></tr>
   ${shown.map((r, i) => `<tr class="${r.kind === "external-now" ? "ext" : ""}"><td>${place.get(r)}</td>
     <td>${esc(r.name)}${(r.is_record || []).length ? `<span class="badge" title="מחזיק בשיא של כל הזמנים במסלול ${esc(r.is_record.join(", "))}">${I("trophy")}שיא</span>` : ""}
       ${r.overlap ? `<span class="badge" title="ייתכן שהתאמן על ההקלטה — לא נכנס לשיא">בסיכון לחפיפה</span>` : ""}</td>
     <td class="small">${KIND[r.kind] || ""}</td><td class="small muted">${esc(r.track || "")}</td>
     <td>${num(r.correct)} מתוך ${num(r.words)}</td><td><b>${pct(r.percent)}</b></td>
     <td><div class="bar"><i style="width:${Math.max(0, Math.min(100, r.percent || 0))}%"></i></div></td></tr>`).join("")}</table>
   ${limit && rows.length > limit ? `<button class="lite" style="margin-top:8px" data-all>הצג את כל ${rows.length} הנוסחים</button>` : ""}`;
}
function wireAll(box, rows, unit) {
  const b = box.querySelector("[data-all]");
  if (b) b.onclick = () => { box.innerHTML = engineTable(rows, unit, 0); };
}
function verdictBox(v, words, unit) {
  const cls = v.verdict === "שיא חדש" ? "new" : v.verdict === "מתחת לשיא" ? "below" : v.verdict === "מדידה ראשונה" ? "" : "noise";
  const holder = v.holder ? `השיא: <b>${esc(v.holder)}</b> — ${num(v.holder_correct)} מתוך ${num(words)} (${pct(v.holder_percent)}).
     הפרש ${v.delta > 0 ? "+" : ""}${num(v.delta)} ${esc(unit)}, גבול הרעש ${num(v.noise)}.` : "אין עדיין מדידה קודמת במסלול הזה.";
  return `<div class="verdict ${cls}">${I(cls === "new" ? "trophy" : cls === "below" ? "x" : "scale")}
    <div><b class="v">${esc(v.verdict)}</b> <span class="muted">מול השיא של כל הזמנים בהקלטה — ${esc(v.track)}</span><br>${holder}</div></div>`;
}
function exList(list, total, kind) {
  if (!list || !list.length) return `<p class="muted">אין מקומות כאלה.</p>`;
  return `<p class="muted small">${num(total)} מקומות בסך הכול; מוצגים ${list.length}, מפוזרים לאורך ההקלטה.</p><ul class="ex">` + list.map(p => `<li>
    ${p.spot ? `<span class="muted small">מקום ${p.spot}${p.start != null ? ` · ${Math.floor(p.start / 60)}:${String(Math.floor(p.start % 60)).padStart(2, "0")}` : ""}</span><br>` : ""}
    <span class="ctx">${esc(p.before)}</span> <span class="tr">${esc(p.truth) || "(בלי מילים)"}</span> <span class="ctx">${esc(p.after)}</span>
    <div class="who"><span class="${kind === "they" ? "ok" : "no"}">${I(kind === "they" ? "check" : "x")}הם:</span><span>${esc(p.theirs)}</span>
    <span class="${kind === "they" ? "no" : "ok"}">${I(kind === "they" ? "x" : "check")}אנחנו:</span><span>${esc(p.ours)}</span></div></li>`).join("") + "</ul>";
}
function showResult(res, fromHistory) {
  const box = document.getElementById("result");
  box.classList.remove("hidden");
  if (res.correct == null) {
    box.innerHTML = `<h2>${I("scale")}תוצאה</h2>${(res.notes || []).map(n => `<div class="note">${esc(n)}</div>`).join("")}
      ${res.saved ? `<p class="muted small">נשמר: ${esc(res.saved)}</p>` : ""}`;
    return;
  }
  const engines = res.engines || res.engines_top || [];
  const best = res.best_ours;
  box.innerHTML = `<h2>${I("scale")}תוצאה${res.source ? ": " + esc(res.source) : ""}</h2>
    ${res.dry_run ? `<div class="dry">ניסיון בלבד — לא נשמר בהיסטוריה ולא נרשם ביומן.</div>` : ""}
    ${fromHistory ? `<div class="note">הגשה קודמת (${esc(fromHistory)}). המספרים כפי שנמדדו בזמן ההגשה.</div>` : ""}
    <div class="big"><div class="num">${pct(res.percent)}</div><div><div><b>${num(res.correct)} מתוך ${num(res.words)}</b> ${esc(res.unit)} נכונות</div>
      <div class="of small">טווח סמך: ${res.ci ? res.ci[0] + "% עד " + res.ci[1] + "%" : "—"}</div></div></div>
    ${(res.verdicts || []).map(v => verdictBox(v, res.words, res.unit)).join("")}
    ${best ? `<div class="verdict">${I("scale")}<div>מול המנוע הטוב שלנו (<b>${esc(best.name)}</b>, ${num(best.correct)} — ${pct(best.percent)}):
      הפרש <b>${best.delta > 0 ? "+" : ""}${num(best.delta)}</b> ${esc(res.unit)}, גבול הרעש ${num(best.noise)} —
      ${Math.abs(best.delta) <= best.noise ? "בתוך הרעש, אי אפשר להסיק" : best.delta > 0 ? "השירות טוב יותר מעבר לרעש" : "המנוע שלנו טוב יותר מעבר לרעש"}.</div></div>` : ""}
    ${(res.notes || []).map(n => `<div class="note">${esc(n)}</div>`).join("")}
    <h3>${I("list")}כל הנוסחים על ההקלטה הזאת — מהטוב לחלש</h3><div id="restable">${engineTable(engines, res.unit, 15)}</div>
    <p class="muted small">שיטת הספירה: ${esc(res.method || "")} "שיא" לפי כלל השופט של הפרויקט: מדידה שעלתה רק בתוך הרעש אינה מחליפה את השיא.</p>
    <div class="row" style="align-items:center"><div style="flex:0 0 auto"><b>הדוגמאות — מול:</b></div>
      <div><select id="vs" style="font-size:15px;padding:6px;border:1px solid var(--navy);border-radius:8px;max-width:100%">
      ${engines.filter(r => r.kind !== "external-now").map(r => `<option ${r.name === (res.examples || {}).vs ? "selected" : ""}>${esc(r.name)}</option>`).join("")}</select></div></div>
    <div class="grid2" id="exbox" style="margin-top:12px"></div>
    ${res.saved ? `<p class="muted small">נשמר בהיסטוריה: ${esc(res.saved)} · נרשם ביומן הלקחים.</p>` : ""}`;
  wireAll(document.getElementById("restable"), engines, res.unit);
  drawExamples(res.examples || {});
  const sel = document.getElementById("vs");
  sel.disabled = !LAST_TEXT || !!fromHistory;
  sel.onchange = async () => {
    document.getElementById("exbox").innerHTML = `<p class="muted">מחשב…</p>`;
    try { drawExamples(await api("/api/examples", {set: ITEM.set, item: ITEM.item, text: LAST_TEXT, vs: sel.value, source: LAST_SOURCE})); }
    catch (e) { document.getElementById("exbox").innerHTML = `<div class="err">${esc(e.message)}</div>`; }
  };
}
function drawExamples(ex) {
  document.getElementById("exbox").innerHTML = `<div><h3>${I("check")}כאן הם צדקו ואנחנו טעינו</h3>${exList(ex.they_right, ex.they_right_total, "they")}</div>
    <div><h3>${I("x")}כאן אנחנו צדקנו והם טעו</h3>${exList(ex.we_right, ex.we_right_total, "we")}</div>`;
}
function historyHtml(hist) {
  if (!hist.length) return `<p class="muted">עדיין לא הוגש תמלול חיצוני להקלטה הזאת.</p>`;
  return `<table><tr><th>מתי</th><th>שירות</th><th>נכונות</th><th>אחוז</th><th>מול השיא</th><th></th></tr>${hist.map(h => `<tr>
    <td class="small">${esc(h.stamp)}</td><td>${esc(h.source)}${h.overlap ? `<span class="badge">בסיכון לחפיפה</span>` : ""}</td>
    <td>${h.correct == null ? "—" : num(h.correct) + " מתוך " + num(h.words)}</td><td><b>${pct(h.percent)}</b></td><td>${esc(h.verdict || "—")}</td>
    <td><button class="lite" data-h="${esc(h.file)}">הצג</button></td></tr>`).join("")}</table>`;
}
async function item() {
  const [, , sid, iid] = location.pathname.split("/").map(decodeURIComponent);
  const d = await api(`/api/item?set=${encodeURIComponent(sid)}&item=${encodeURIComponent(iid)}`);
  ITEM = d;
  document.getElementById("crumb").innerHTML = `<a href="/">כל המבחנים</a> ${I("back")} ${esc(d.set_title)} ${I("back")} ${esc(d.title)}`;
  const audio = `/audio/${encodeURIComponent(d.set)}/${encodeURIComponent(d.item)}`;
  const dec = d.ours.decided;
  main.innerHTML = `${DRY ? `<div class="dry">מצב ניסיון: ההשוואות בדף הזה לא יישמרו בהיסטוריה ולא יירשמו ביומן.</div>` : ""}
  <div class="card"><h2>${I("head")}${esc(d.title)}<span class="badge navy">${esc(d.set_title)}</span></h2>
    <div class="muted">${esc(d.about)}</div>
    ${dec ? `<div class="note">הכרעות בשמיעה: ${num(dec.decided)} מתוך ${num(dec.total)} מקומות הוכרעו${dec.counted != null && dec.counted !== dec.decided ? ` (${num(dec.counted)} נספרים)` : ""}.</div>` : ""}
    <audio controls preload="none" src="${audio}"></audio>
    <div class="links" style="margin-top:6px"><a href="${audio}?download=1">${I("down")}הורדת קובץ השמע</a></div></div>
  <div class="card"><h2>${I("up")}התמלול של השירות</h2>
    <div class="muted small">אפשר להדביק טקסט, או לגרור קובץ: טקסט, וורד, כתוביות או ג'ייסון. זמנים ומספרי שורות יוסרו לבד.
      ${d.set === "plain-30" && d.item === "all" ? "בשלושים הקטעים: שורה אחת לכל קטע, לפי הסדר (או שם הקטע בתחילת השורה) — אז כל קטע נספר לבד, בדיוק כמו אצלנו." : ""}</div>
    <div class="drop" id="drop">${I("up")}גרור לכאן קובץ, או <u>לחץ לבחירת קובץ</u><input type="file" id="file" class="hidden" accept=".txt,.docx,.srt,.vtt,.json,text/plain"></div>
    <textarea id="text" placeholder="הדבק כאן את התמלול…"></textarea>
    <div class="row"><div><label><b>שם השירות</b></label><input type="text" id="source" maxlength="80" placeholder="למשל: השירות של חברה מסוימת"></div>
      <div style="flex:0 0 auto"><button class="go" id="go">${I("scale")}השווה</button></div></div>
    <label class="cb"><input type="checkbox" id="overlap" ${d.overlap ? "checked" : ""}><span><b>ייתכן שהשירות התאמן על ההקלטה הזאת</b><br>
      <span class="muted small">${esc(d.overlap_why)} תוצאה מסומנת מוצגת כרגיל, אבל אינה נכנסת לשיא.</span></span></label>
    <div id="err" class="err"></div></div>
  <div class="card hidden" id="result"></div>
  <div class="card"><h2>${I("list")}המנועים שלנו על ההקלטה הזאת</h2><div class="muted small">${esc(d.method)}</div>
    <div id="ours" style="margin-top:10px">${d.ours.words ? engineTable(d.ours.rows, d.unit, 12) : `<p class="muted">עדיין אין מקומות שהוכרעו — אין ציון.</p>`}</div></div>
  <div class="card"><h2>${I("clock")}הגשות קודמות</h2><div id="hist">${historyHtml(d.history)}</div></div>`;
  wireAll(document.getElementById("ours"), d.ours.rows, d.unit);
  wireHistory();
  const drop = document.getElementById("drop"), file = document.getElementById("file");
  drop.onclick = () => file.click();
  ["dragenter", "dragover"].forEach(e => drop.addEventListener(e, ev => { ev.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach(e => drop.addEventListener(e, ev => { ev.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", ev => { if (ev.dataTransfer.files[0]) readFile(ev.dataTransfer.files[0]); });
  file.onchange = () => { if (file.files[0]) readFile(file.files[0]); };
  document.getElementById("go").onclick = submit;
}
function wireHistory() {
  document.querySelectorAll("[data-h]").forEach(b => b.onclick = async () => {
    try {
      const e = await api(`/api/history-entry?set=${encodeURIComponent(ITEM.set)}&item=${encodeURIComponent(ITEM.item)}&file=${encodeURIComponent(b.dataset.h)}`);
      LAST_TEXT = ""; showResult(e.result, e.stamp); document.getElementById("result").scrollIntoView({behavior: "smooth"});
    } catch (err) { document.getElementById("err").textContent = err.message; }
  });
}
function readFile(f) {
  const err = document.getElementById("err"); err.textContent = "";
  if (f.size > 20 * 1024 * 1024) { err.textContent = "הקובץ גדול מדי (עד 20 מגה)."; return; }
  const r = new FileReader();
  r.onload = async () => {
    try {
      const out = await api("/api/parse", {name: f.name, data: String(r.result).split(",")[1] || ""});
      document.getElementById("text").value = out.text;
      document.getElementById("drop").innerHTML = `${I("check")}נקרא: ${esc(f.name)} · ${esc(out.format)} · ${num(out.words)} מילים`;
    } catch (e) { err.textContent = e.message; }
  };
  r.readAsDataURL(f);
}
async function submit() {
  const err = document.getElementById("err"), go = document.getElementById("go");
  const text = document.getElementById("text").value, source = document.getElementById("source").value.trim();
  err.textContent = "";
  if (!text.trim()) { err.textContent = "אין טקסט להשוואה."; return; }
  if (!source) { err.textContent = "כתוב את שם השירות."; return; }
  go.disabled = true; go.innerHTML = I("clock") + "משווה…";
  try {
    const res = await api("/api/score", {set: ITEM.set, item: ITEM.item, text, source, overlap: document.getElementById("overlap").checked, dry_run: DRY});
    LAST_TEXT = text; LAST_SOURCE = source;
    showResult(res);
    document.getElementById("result").scrollIntoView({behavior: "smooth"});
    if (!DRY) {
      const d = await api(`/api/item?set=${encodeURIComponent(ITEM.set)}&item=${encodeURIComponent(ITEM.item)}`);
      document.getElementById("hist").innerHTML = historyHtml(d.history); wireHistory();
    }
  } catch (e) { err.textContent = e.message; }
  go.disabled = false; go.innerHTML = I("scale") + "השווה";
}
(VIEW === "home" ? home() : item()).catch(e => { main.innerHTML = `<div class="card err">${esc(e.message)}</div>`; });
</script></body></html>"""
PAGE = PAGE.replace("__ICONS__", json.dumps(ICONS, ensure_ascii=False)).replace("__ICON_scale__", ICONS["scale"])


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    print(f"דף ההשוואה החיצונית: http://127.0.0.1:{PORT}/  (רק למחשב הזה)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
