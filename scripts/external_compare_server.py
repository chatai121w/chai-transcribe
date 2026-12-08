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
MAX_SMALL = 64 * 1024                # החלטות על הסרגל והשוואה לפי בחירה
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
    sc = ec.Scorer(set_id, item_id)
    return {"set": set_id, "item": item_id, "title": title, "set_title": meta["title"], "about": meta["about"],
            "method": meta["method"], "unit": meta["unit"], "overlap": meta["overlap"],
            "overlap_why": meta["overlap_why"], "ours": ec.ours_table(set_id, item_id, sc),
            "history": _history(set_id, item_id), "ref": ec.ref_status(set_id, item_id, sc),
            "candidates": ec.candidates(set_id, item_id, sc), "notes": list(sc.notes)}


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
            if parts == ["api", "ref"]:
                self._json(200, ec.ref_status(q["set"][0], q["item"][0])); return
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
        path = urlparse(self.path).path
        if length <= 0 or length > MAX_BODY:
            self._json(413, {"error": "הבקשה גדולה מדי (עד 25 מגה)"}); return
        if path.startswith("/api/ref/") or path == "/api/multi":
            if length > MAX_SMALL:
                self._json(413, {"error": "הבקשה גדולה מדי"}); return
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError("בקשה לא תקינה")
            if path == "/api/parse":
                self._json(200, self._parse(body)); return
            if path == "/api/score":
                self._json(200, self._score(body)); return
            if path == "/api/examples":
                sid, iid = body["set"], body["item"]
                parsed = ec.parse_input(self._text(body))
                res = ec.score(sid, iid, parsed["text"], body.get("source") or "", bool(body.get("overlap")),
                               parsed["segments"], examples_vs=body.get("vs"), k=0 if body.get("all") else 10)
                self._json(200, res["examples"]); return
            if path == "/api/ref/decide":
                sid, iid = body["set"], ec.resolve_item(body["set"], body["item"])
                if body.get("dry_run"):
                    raise ValueError("מצב ניסיון: החלטות על הסרגל לא נשמרות")
                with SAVE_LOCK:
                    self._json(200, ec.decide_reference(sid, iid, body)); return
            if path == "/api/ref/certain":
                sid, iid = body["set"], ec.resolve_item(body["set"], body["item"])
                if body.get("dry_run"):
                    raise ValueError("מצב ניסיון: החלטות על הסרגל לא נשמרות")
                with SAVE_LOCK:
                    self._json(200, ec.set_certain(sid, iid, str(body["id"]), bool(body.get("certain")),
                                                   str(body.get("session") or ""))); return
            if path == "/api/ref/session-end":
                sid, iid = body["set"], ec.resolve_item(body["set"], body["item"])
                with SAVE_LOCK:
                    logged = ec.end_session(sid, iid, str(body.get("session") or ""))
                self._json(200, {"logged": bool(logged)}); return
            if path == "/api/ref/suggest":
                sid, iid = body["set"], ec.resolve_item(body["set"], body["item"])
                spot = body.get("spot_id")
                self._json(200, ec.suggest(sid, iid, body.get("ref_start"), body.get("ref_end"),
                                           None if spot is None else int(spot))); return
            if path == "/api/multi":
                sid, iid = body["set"], ec.resolve_item(body["set"], body["item"])
                names = body.get("names")
                if not isinstance(names, list) or len(names) > 60 or not all(isinstance(n, str) and len(n) < 200 for n in names):
                    raise ValueError("רשימת נוסחים לא תקינה")
                self._json(200, ec.multi_places(sid, iid, names)); return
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
    "play": '<path d="M9 7v10l8-5z"/>',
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
.tools{display:flex;gap:14px;align-items:center;flex-wrap:wrap;margin:4px 0 10px}
select.flt{font-size:14px;padding:4px 6px;border:1px solid var(--navy);border-radius:8px;background:#fff}
li.pc{position:relative}li.pc.decided{border-color:var(--gold);box-shadow:inset -3px 0 0 var(--gold)}li.pc.busy{opacity:.6;pointer-events:none}
li.pc .top{display:flex;gap:8px;align-items:center;margin-bottom:2px}
.acts{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:8px}
button.dec{background:#fff;color:var(--navy);border:1px solid var(--line);border-radius:999px;padding:2px 12px;font-size:13.5px;cursor:pointer}
button.dec:hover{border-color:var(--navy)}button.dec.cur{background:var(--navy);color:#fff;border-color:var(--navy)}
button.play{display:inline-flex;align-items:center;gap:2px;background:#fff;border:1px solid var(--navy);color:var(--navy);border-radius:999px;padding:0 10px 0 4px;font-size:13px;cursor:pointer}
button.play svg.i{width:16px;height:16px;margin:0}
button.lite.mini{padding:2px 10px;font-size:13px}
button.seal{display:inline-flex;align-items:center;gap:3px;background:#fff;border:1px solid transparent;border-radius:999px;padding:1px 8px 1px 4px;font-size:13px;color:var(--muted);cursor:pointer}
button.seal:hover{border-color:var(--gold2)}button.seal:disabled{opacity:.35;cursor:default}
svg.sealsvg{width:22px;height:22px;flex:none}svg.sealsvg .ring{fill:#fff;stroke:var(--navy);stroke-width:1.4}
svg.sealsvg .tick{fill:none;stroke:var(--gold);stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
button.seal.on{color:var(--navy);font-weight:600;border-color:var(--gold)}button.seal.on .ring{fill:var(--gold)}button.seal.on .tick{stroke:#fff}
.badge.cert{border-color:var(--navy);color:var(--navy);background:#fff}.badge.cert svg.sealsvg{width:15px;height:15px}
.badge.cert svg.sealsvg .ring{fill:var(--gold)}.badge.cert svg.sealsvg .tick{stroke:#fff}
.badge.bad{border-color:var(--bad);color:var(--bad);background:#fbefec}.badge.big{font-size:15px;padding:3px 14px}
.state{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:8px;padding:6px 10px;border-radius:8px;background:#f5f1e6;font-size:14px}
.state.chg{background:#eef6ef}.state.unc{background:#f3f3f3}.state .lite{margin-inline-start:auto}
.typed{display:flex;gap:6px;margin-top:8px}.typed input{flex:1;padding:6px 10px;font-size:15px}
.rds{margin-top:6px;display:grid;gap:4px}.rd{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:3px 6px;border-radius:6px}
.rd.cur{background:#eef1f7;box-shadow:inset -3px 0 0 var(--navy)}.rd .rtext{font-weight:600}.rd .names{color:var(--muted);font-size:12.5px}
.cands{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:6px}
label.cand{display:flex;gap:8px;align-items:flex-start;border:1px solid var(--line);border-radius:8px;padding:6px 10px;background:#fff;cursor:pointer;font-size:14.5px}
label.cand input{margin-top:5px;accent-color:var(--navy)}
.refline{display:flex;gap:14px;align-items:center;flex-wrap:wrap}
.autobox{margin-inline-start:auto;max-width:430px;background:#f7f4ec;border:1px solid var(--line);border-radius:10px;padding:6px 12px}
.autobox label{display:flex;gap:8px;align-items:center;font-weight:600;color:var(--navy);cursor:pointer}.autobox input{accent-color:var(--navy);width:17px;height:17px}
.words{line-height:2}.w{cursor:pointer;border-radius:4px;padding:0 1px;user-select:none}.w:hover{background:#efe6cc;outline:1px dashed var(--gold)}
.w.trw{font-weight:700;color:var(--navy);background:#f3ecd7}.w.cw{color:var(--muted)}.w.sel{background:#dfe6f5!important;outline:1px solid var(--navy)}
.w.fixed s{color:var(--bad)}ins.w.fixed{text-decoration:none;color:var(--good);font-weight:700;background:#eef6ef;margin-inline-start:2px}
.w.unc{text-decoration:line-through dotted;color:#999}.w.conf{border-bottom:2px solid var(--good)}
li.pc.curcard{outline:2px solid var(--navy);outline-offset:2px}
.pop{position:absolute;z-index:50;background:#fff;border:1px solid var(--navy);border-radius:12px;padding:10px 12px;box-shadow:0 14px 34px -12px rgba(31,42,68,.55)}
.pop.busy{opacity:.6;pointer-events:none}.pop .ph{display:flex;gap:8px;align-items:center;margin-bottom:4px}.pop .ph .lite{margin-inline-start:auto}
.pop input{width:100%;margin-top:6px;padding:7px 10px;font-size:16px;border:1px solid var(--navy);border-radius:8px}
.sugs{display:flex;flex-direction:column;gap:4px;margin-top:4px;max-height:220px;overflow:auto}
button.sug{display:flex;justify-content:space-between;gap:10px;text-align:right;background:#faf8f2;border:1px solid var(--line);border-radius:8px;padding:4px 10px;cursor:pointer;font-size:14.5px}
button.sug:hover{border-color:var(--navy)}button.sug span{color:var(--muted);font-size:12px}button.sug.isref{border-color:var(--gold2)}
button.go.mini{font-size:15px;padding:4px 16px}
.rows{display:grid;gap:4px;margin-top:6px}
.rrow{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:4px 8px;border:1px solid transparent;border-radius:8px}
.rrow.pickable{cursor:pointer}.rrow.pickable:hover{background:#faf5e6;border-color:var(--gold2)}
.rrow .rl{display:inline-flex;align-items:center;min-width:64px;font-weight:600}.rrow .rl.navy{color:var(--navy);min-width:24px}
.rrow .rt{font-weight:600}.rw{cursor:text;border-radius:3px;padding:0 1px}.rw:hover{background:#dfe6f5;outline:1px dashed var(--navy)}
.rrow .names{color:var(--muted);font-size:12.5px}
.rrow .pickhint{margin-inline-start:auto;font-size:12px;color:var(--muted);opacity:0}.rrow.pickable:hover .pickhint{opacity:1}
.rrow.chosen{border:2px solid var(--good);background:#eef6ef;box-shadow:inset -4px 0 0 var(--gold)}
.rrow .chk{margin-inline-start:auto;display:inline-flex;align-items:center;color:var(--good);font-weight:700;font-size:13px}
.rrow .chk svg.i{stroke:var(--good);width:16px;height:16px}
.sumbox{border:1px solid var(--navy);border-radius:10px;padding:10px 14px;margin:12px 0;background:#fff}.sumbox h3{margin-top:0}
.sums{display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin:6px 0 8px}@media(max-width:760px){.sums{grid-template-columns:repeat(2,1fr)}}
.sm{border:1px solid var(--line);border-radius:8px;padding:6px 10px;display:flex;flex-direction:column;background:#faf8f2}
.sm b{font:700 24px/1.1 "David","Times New Roman",serif;color:var(--navy)}.sm.ok b{color:var(--good)}.sm.no b{color:var(--bad)}.sm.muted b{color:var(--muted)}
.sumbox .small{margin-top:4px}
.hidden{display:none}
</style></head><body>
<header><div class="in"><svg class="i" viewBox="0 0 24 24" style="width:34px;height:34px">__ICON_scale__</svg>
<div><h1>השוואת תמלול חיצוני</h1><div class="sub">תמלול משירות אחר, נמדד באותו סרגל בדיוק כמו המנועים שלנו — מול השיא של כל הזמנים</div></div>
<div id="autobox" class="autobox hidden"><label><input type="checkbox" id="autonext"> השמעה אוטומטית של המקום הבא</label>
<div id="autohint" class="small muted hidden">אחרי כל החלטה עוברים למקום הבא שלא סומן ומשמיעים אותו. מקשים: 1 הם צדקו · 2 אנחנו צדקנו · 3 שניהם טועים ·
0 לא ברור · V ודאי · רווח השמע שוב · N דלג. בהשוואה לפי בחירה: מספר = הנוסח.</div></div></div></header>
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
    <div id="sumbox"></div>
    <div class="row" style="align-items:center"><div style="flex:0 0 auto"><b>הנוסח שלנו להשוואה:</b></div>
      <div><select id="vs" style="font-size:15px;padding:6px;border:1px solid var(--navy);border-radius:8px;max-width:100%">
      ${vsOptions(engines, (res.examples || {}).vs)}</select></div></div>
    <div id="exbox" style="margin-top:12px"></div>
    ${res.saved ? `<p class="muted small">נשמר בהיסטוריה: ${esc(res.saved)} · נרשם ביומן הלקחים.</p>` : ""}`;
  wireAll(document.getElementById("restable"), engines, res.unit);
  drawExamples(res.examples || {});
  const sel = document.getElementById("vs");
  sel.disabled = !LAST_TEXT;
  sel.onchange = () => refreshExamples(EX_ALL);
  wireCards(document.getElementById("exbox"));
  if (fromHistory && LAST_TEXT) refreshExamples(false);      // דוגמאות שנשמרו בעבר — מחושבות מחדש עם מקום בסרגל
}
/* ---------- מקומות: החלטות על הסרגל ---------- */
const SESSION = Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
const SEAL = `<svg class="sealsvg" viewBox="0 0 24 24" aria-hidden="true"><path class="ring" d="M12 2.2l2.3 1.7 2.9-.3 1.1 2.7 2.5 1.5-.7 2.8 1.2 2.6-2.2 1.9-.3 2.9-2.8.7L12 21.8l-2.3-1.7-2.9.3-1.1-2.7-2.5-1.5.7-2.8L2.7 10.8l2.2-1.9.3-2.9 2.8-.7z"/><path class="tick" d="m8.4 12.3 2.5 2.5 4.8-5"/></svg>`;
const DEC_HE = {theirs: "הם צדקו", ours: "אנחנו צדקנו", both_wrong: "שניהם טועים", unclear: "לא ברור", pick: "נבחר נוסח", typed: "אף אחד — נכתב נכון", ref: "הסרגל צדק"};
let REF = {corrections: [], counts: {}, version: 0, timed: false}, CHANGED = 0, PENDING_CERT = {};
let EX = null, EX_ALL = false, EX_FILTER = "all";
let MULTI = null, MULTI_FILTER = "all", MULTI_SHOWN = 20;
const LISTS = {they: [], we: [], both: [], multi: []};
const FILTERS = [["all", "הכול"], ["open", "לא סומנו"], ["done", "סומנו"], ["certain", "ודאיים"], ["likely", "סבירים"]];
const keyText = s => String(s || "").replace(/[\u0591-\u05C7"'״׳.,:;?!()\[\]\-–—]/g, "").replace(/[ךםןףץ]/g, c => ({"ך":"כ","ם":"מ","ן":"נ","ף":"פ","ץ":"צ"}[c])).replace(/\s+/g, " ").trim();
function corrFor(p) {
  return REF.corrections.find(c => p.spot_id != null ? c.spot === p.spot_id
    : (c.spot == null && c.ref_start < p.ref_end && p.ref_start < c.ref_end));
}
const placeKey = p => p.spot_id != null ? "s" + p.spot_id : p.ref_start + "-" + p.ref_end;
function passFilter(p, f) {
  const c = corrFor(p);
  if (f === "open") return !c;
  if (f === "done") return !!c;
  if (f === "certain") return !!c && !!c.certain;
  if (f === "likely") return !!c && !c.certain && !c.excluded;
  return true;
}
const fmtTime = t => t == null ? "" : Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");
function filterSelect(id, cur) {
  return `<label class="small">סינון: <select id="${id}" class="flt">${FILTERS.map(([v, t]) => `<option value="${v}" ${v === cur ? "selected" : ""}>${t}</option>`).join("")}</select></label>`;
}
function sealBtn(p, c) {
  const on = c ? !!c.certain : !!PENDING_CERT[placeKey(p)];
  return `<button class="seal ${on ? "on" : ""}" data-act="cert" aria-pressed="${on}" ${c && c.excluded ? "disabled" : ""}
    title="סמן כוודאי: שמעתי ואין ספק">${SEAL}<span>${on ? "ודאי" : "ודאי?"}</span></button>`;
}
function stateLine(c) {
  if (!c) return "";
  const what = c.excluded ? "המקום יצא מהספירה" : c.confirmed ? "הסרגל אושר כמו שהוא" : `בסרגל עכשיו: <b>${esc(c.new) || "(בלי מילים)"}</b>`;
  return `<div class="state ${c.excluded ? "unc" : c.confirmed ? "conf" : "chg"}">${I("check")}<span><b>${esc(DEC_HE[c.decision] || "הוחלט")}</b> — ${what}
    ${c.certain ? `<span class="badge cert">${SEAL}ודאי</span>` : c.excluded ? "" : `<span class="badge">סביר</span>`}
    ${c.stale ? `<span class="badge bad">לא תואם לסרגל הנוכחי — לא הולבש</span>` : ""}</span>
    <button class="lite mini" data-act="undo">בטל החלטה</button></div>`;
}
function placeHead(p) {
  const play = p.t0 != null ? `<button class="play" data-act="play" title="השמע את המקום">${I("play")}<span>השמע</span></button>` : "";
  return `<div class="top">${play}${p.spot ? `<span class="muted small">מקום ${p.spot}</span>` : ""}${p.t0 != null ? `<span class="muted small">${fmtTime(p.t0)}</span>` : ""}
    ${p.known === false ? `<span class="badge" title="המקום עדיין לא הוכרע בשמיעה, ולכן אינו נספר. החלטה כאן תכניס אותו לספירה.">לא נספר כרגע</span>` : ""}</div>
    <div class="words">${wordsHtml(p)}</div>`;
}
const typedBox = () => `<div class="typed hidden"><input type="text" maxlength="300" placeholder="כתוב את המילים הנכונות למקום הזה (רק המקום המודגש)">
  <button class="lite mini" data-act="typed-save">שמור</button><button class="lite mini" data-act="typed-cancel">ביטול</button></div>`;
function chosenText(p, c) { return c && !c.excluded ? keyText(c.confirmed ? p.truth : c.new) : null; }
function rwords(text) {
  const ws = String(text || "").split(/\s+/).filter(Boolean);
  return ws.length ? ws.map(w => `<span class="rw" title="לחץ על מילה כדי לתקן אותה">${esc(w)}</span>`).join(" ") : `<span class="muted">(חסר)</span>`;
}
function readRow(p, c, side, label, text, ok, can, g) {
  const chosen = chosenText(p, c) != null && chosenText(p, c) === keyText(text);
  const attrs = can ? `data-act="row" data-side="${side}" ${g != null ? `data-g="${g}"` : ""} title="${chosen ? "לחץ שוב — ביטול הבחירה" : "לחץ — זה הנוסח הנכון"}"` : "";
  return `<div class="rrow ${can ? "pickable" : ""} ${chosen ? "chosen" : ""}" ${attrs}>
    <span class="rl ${ok ? "ok" : "no"}">${I(ok ? "check" : "x")}${esc(label)}:</span><span class="rt">${rwords(text)}</span>
    ${chosen ? `<span class="chk">${I("check")}נבחר</span>` : can ? `<span class="pickhint">זה הנכון</span>` : ""}</div>`;
}
function exCard(p, list, i) {
  const c = corrFor(p), cur = c ? c.decision : "", they = list === "they", both = list === "both";
  const can = p.ref_start != null;
  return `<li class="pc ${c ? "decided" : ""}" data-list="${list}" data-i="${i}">${placeHead(p)}
    <div class="rows">${readRow(p, c, "theirs", "הם", p.theirs_text, they, can)}${readRow(p, c, "ours", "אנחנו", p.ours_text, !they && !both, can)}</div>
    ${can ? `<div class="acts">
      <button class="dec ${cur === "theirs" ? "cur" : ""}" data-act="theirs">הם צדקו</button>
      <button class="dec ${cur === "ours" ? "cur" : ""}" data-act="ours">אנחנו צדקנו</button>
      ${both ? `<button class="dec ${cur === "ref" ? "cur" : ""}" data-act="ref" title="המילים המודגשות של הסרגל הן הנכונות">הסרגל צדק</button>` : ""}
      <button class="dec ${cur === "both_wrong" || cur === "typed" ? "cur" : ""}" data-act="open-typed">${both ? "אף אחד — כתוב נכון" : "שניהם טועים"}</button>
      <button class="dec ${cur === "unclear" ? "cur" : ""}" data-act="unclear">לא ברור</button>${sealBtn(p, c)}</div>${typedBox()}` : ""}
    ${stateLine(c)}</li>`;
}
function multiCard(p, i) {
  const c = corrFor(p), curKey = c && !c.excluded ? keyText(c.confirmed ? p.truth : c.new) : null;
  const refKey = keyText(p.truth);
  const rows = p.readings.map((g, gi) => {
    const chosen = curKey != null && keyText(g.text) === curKey;
    return `<div class="rrow pickable ${chosen ? "chosen" : ""}" data-act="row" data-side="pick" data-g="${gi}"
        title="${chosen ? "לחץ שוב — ביטול הבחירה" : "לחץ — זה הנוסח הנכון"}">
      <span class="rl navy">${gi + 1}.</span><span class="rt">${rwords(g.text)}</span>
      ${keyText(g.text) === refKey ? `<span class="badge navy">כמו בסרגל</span>` : ""}
      <span class="names">${g.names.map(esc).join(" · ")}</span>
      ${chosen ? `<span class="chk">${I("check")}נבחר</span>` : `<span class="pickhint">זה הנכון</span>`}</div>`; }).join("");
  return `<li class="pc ${c ? "decided" : ""}" data-list="multi" data-i="${i}">${placeHead(p)}
    <div class="rows">${rows}</div>
    <div class="acts"><button class="dec ${c && c.decision === "typed" ? "cur" : ""}" data-act="open-typed">אף אחד — כתוב נכון</button>
      <button class="dec ${c && c.decision === "unclear" ? "cur" : ""}" data-act="unclear">לא ברור</button>${sealBtn(p, c)}</div>${typedBox()}
    ${stateLine(c)}</li>`;
}
function listBlock(list, kind, filter) {
  const items = LISTS[list].map((p, i) => [p, i]).filter(([p]) => passFilter(p, filter));
  const total = {they: EX.they_right_total, we: EX.we_right_total, both: EX.both_wrong_total}[list] || 0;
  if (!LISTS[list].length) return `<p class="muted">אין מקומות כאלה.</p>`;
  const done = LISTS[list].filter(p => corrFor(p)).length;
  return `<p class="muted small">${num(total)} מקומות בסך הכול; מוצגים ${num(LISTS[list].length)}${EX_ALL ? "" : ", מפוזרים לאורך ההקלטה"}.
     סומנו ${num(done)}. ${filter !== "all" ? `בסינון: ${num(items.length)}.` : ""}</p>
    <ul class="ex">${items.map(([p, i]) => exCard(p, list, i)).join("")}</ul>`;
}
function vsOptions(engines, cur) {
  const spots = ITEM && ITEM.set === "clean-gemara";
  let list = (ITEM && ITEM.candidates || []).filter(c => !(c.kind === "external-submitted" && (spots || (LAST_SOURCE && c.name.startsWith(LAST_SOURCE + " (הוגש")))));
  if (!list.length) list = engines.filter(r => r.kind !== "external-now");
  return list.map(r => `<option value="${esc(r.name)}" ${r.name === cur ? "selected" : ""}>${esc(r.name)}${r.percent != null ? " · " + pct(r.percent) : ""}${r.kind === "ours" ? "" : " · " + esc(KIND[r.kind] || "")}</option>`).join("");
}
function drawExamples(ex) {
  EX = ex; LISTS.they = ex.they_right || []; LISTS.we = ex.we_right || []; LISTS.both = ex.both_wrong || [];
  renderEx();
}
function summaryBox(ex) {
  const s = ex.summary;
  if (!s) return "";
  const spots = s.unit === "spots", u = spots ? "מקומות" : "מילים";
  const nc = spots ? "מקומות שעדיין לא הוכרעו בשמיעה, או שסומנו לא ברור"
    : ITEM.set === "zilberman" ? "מקומות שעדיין לא הוכרעו בשמיעה, מקומות שסומנו לא ברור" : "מקומות שסומנו לא ברור";
  const cell = (n, t, cls) => `<div class="sm ${cls}"><b>${num(n)}</b><span>${t}</span></div>`;
  return `<div class="sumbox"><h3>${I("scale")}מה נספר ומה לא</h3>
    <div class="sums">${cell(s.both_right, "שניהם נכונים", "")}${cell(s.only_them, "רק הם נכונים", "ok")}${cell(s.only_us, "רק אנחנו נכונים", "ok")}
      ${cell(s.both_wrong, "שניהם טועים", "no")}${cell(s.not_counted, "לא נספרו", "muted")}</div>
    <div class="small">מתוך ${num(s.total)} ${u} ${spots ? "בדף השמיעה של השיעור" : "בסרגל"}${s.until ? ` (הסרגל מכסה רק את ${Math.round(s.until / 60)} הדקות הראשונות של ההקלטה; מה שאחריהן אינו נספר כלל)` : ""}.
      "לא נספרו": ${nc}. הספירה היא מול הסרגל הנוכחי (גרסה ${num(ex.version || 0)}).</div>
    <div class="small">מושווה מול הנוסח שלנו: <b>${esc(ex.vs || "—")}</b>${ex.vs_percent != null ? ` (${pct(ex.vs_percent)}${ex.vs_track ? ", " + esc(ex.vs_track) : ""})` : ""}
      ${ex.vs_default ? " — זה המנוע הטוב ביותר שלנו במסלול \"מנוע לבדו\", ולא התיקון שמחזיק בשיא. אפשר לבחור נוסח אחר למטה." : " — נבחר ידנית."}</div>
    <div class="small muted">הבדלי כתיב שהנירמול מסיר — פיסוק, ניקוד, מרכאות ואותיות סופיות — אינם נחשבים הבדל ואינם מופיעים כאן.
      ${spots ? "" : "הציון למעלה סופר גם מילים מיותרות, ולכן הוא יכול להיות מעט נמוך מסכום הנכונים כאן."}</div></div>`;
}
function renderEx() {
  const box = document.getElementById("exbox");
  if (!box || !EX) return;
  const more = (EX.they_right_total || 0) > LISTS.they.length || (EX.we_right_total || 0) > LISTS.we.length
    || (EX.both_wrong_total || 0) > LISTS.both.length;
  const sb = document.getElementById("sumbox");
  if (sb) sb.innerHTML = summaryBox(EX);
  box.innerHTML = `<div class="tools">${filterSelect("exflt", EX_FILTER)}
      ${more && LAST_TEXT ? `<button class="lite" id="exall">הצג את כל המקומות (${num((EX.they_right_total || 0) + (EX.we_right_total || 0) + (EX.both_wrong_total || 0))})</button>` : ""}
      <span class="muted small">המקומות נמצאו מול הסרגל המקורי, כדי שכל מקום יישאר במקומו אחרי ההחלטה. ההחלטה מוצגת על הכרטיס.</span></div>
    <div class="grid2"><div><h3>${I("check")}כאן הם צדקו ואנחנו טעינו</h3>${listBlock("they", "they", EX_FILTER)}</div>
    <div><h3>${I("x")}כאן אנחנו צדקנו והם טעו</h3>${listBlock("we", "we", EX_FILTER)}</div></div>
    <h3>${I("warn")}כאן שניהם טועים</h3><div class="muted small">גם הם וגם הנוסח שלנו שונים מהסרגל. כאן כדאי במיוחד לבדוק אם הסרגל עצמו טעה.</div>
    ${listBlock("both", "both", EX_FILTER)}`;
  document.getElementById("exflt").onchange = e => { EX_FILTER = e.target.value; renderEx(); };
  const all = document.getElementById("exall");
  if (all) all.onclick = () => refreshExamples(true);
}
async function refreshExamples(all) {
  const sel = document.getElementById("vs"), box = document.getElementById("exbox");
  if (!LAST_TEXT || !box) return;
  box.insertAdjacentHTML("afterbegin", `<p class="muted" id="exwait">מחשב…</p>`);
  try {
    const ex = await api("/api/examples", {set: ITEM.set, item: ITEM.item, text: LAST_TEXT, vs: sel ? sel.value : null, source: LAST_SOURCE, all: !!all});
    EX_ALL = !!all; drawExamples(ex);
  } catch (e) { box.innerHTML = `<div class="err">${esc(e.message)}</div>`; }
}

/* ---------- מילים בכרטיס: כל מילה לחיצה, תיקון בחלונית ---------- */
const corrAt = idx => REF.corrections.find(c => c.spot == null && c.ref_start <= idx && idx < c.ref_end);
function wordsHtml(p) {
  if (p.ctx_start == null) {       // שיעורי הגמרא הנקיים: הסרגל הוא המקום כולו
    return `<span class="ctx">${esc(p.before)}</span> <span class="tr w" data-wspot="${p.spot_id}">${esc(p.truth) || "(בלי מילים)"}</span> <span class="ctx">${esc(p.after)}</span>`;
  }
  const out = [], last = p.ctx_words.length - 1;
  p.ctx_words.forEach((word, k) => {
    const idx = p.ctx_start + k, c = corrAt(idx);
    let cls = "w" + (idx >= p.ref_start && idx < p.ref_end ? " trw" : " cw");
    let html = esc(word);
    const fixed = c && !c.confirmed && !c.excluded;
    if (fixed) { html = `<s>${html}</s>`; cls += " fixed"; }
    else if (c && c.excluded) cls += " unc";
    else if (c && c.confirmed) cls += " conf";
    out.push(`<span class="${cls}" data-w="${idx}" title="${c ? esc(DEC_HE[c.decision] || "") : "לחץ לתיקון המילה בסרגל"}">${html}</span>`);
    if (fixed && (idx === c.ref_end - 1 || k === last)) out.push(`<ins class="w fixed" data-w="${idx}">${esc(c.new) || "(נמחק)"}</ins>`);
  });
  return out.join(" ");
}

let POP = null, SEL = null;
function closePop() { const el = document.getElementById("pop"); if (el) el.remove(); POP = null; clearSel(); }
function clearSel() { document.querySelectorAll(".w.sel").forEach(x => x.classList.remove("sel")); }
function markSel(li, a, b) {
  clearSel();
  const lo = Math.min(a, b), hi = Math.max(a, b);
  li.querySelectorAll("[data-w]").forEach(x => { const i = +x.dataset.w; if (i >= lo && i <= hi) x.classList.add("sel"); });
}
function onWordDown(ev) {
  const w = ev.target.closest("[data-w],[data-wspot]");
  if (!w || ev.button !== 0) return;
  const li = w.closest("li.pc");
  ev.preventDefault();
  if (w.dataset.wspot != null) { openPop(li, w, {spot_id: +w.dataset.wspot}); return; }
  const i = +w.dataset.w;
  if (ev.shiftKey && SEL && SEL.li === li) { SEL.b = i; markSel(li, SEL.a, i); finishSel(); return; }
  SEL = {li, a: i, b: i, drag: true, el: w};
  markSel(li, i, i);
}
function onWordOver(ev) {
  if (!SEL || !SEL.drag) return;
  const w = ev.target.closest("[data-w]");
  if (!w || w.closest("li.pc") !== SEL.li) return;
  const i = +w.dataset.w;
  if (Math.abs(i - SEL.a) > 7) return;
  SEL.b = i; markSel(SEL.li, SEL.a, i);
}
function finishSel() {
  if (!SEL) return;
  SEL.drag = false;
  const lo = Math.min(SEL.a, SEL.b), hi = Math.max(SEL.a, SEL.b);
  const anchor = SEL.li.querySelector(`[data-w="${lo}"]`) || SEL.el;
  openPop(SEL.li, anchor, {ref_start: lo, ref_end: hi + 1});
}
document.addEventListener("mouseup", () => { if (SEL && SEL.drag) finishSel(); });

async function openPop(li, anchor, where, prefill) {
  const el0 = document.getElementById("pop"); if (el0) el0.remove();
  setCurrent(li);
  const pop = document.createElement("div");
  pop.id = "pop"; pop.className = "pop"; pop.setAttribute("role", "dialog");
  pop.innerHTML = `<p class="muted small">טוען הצעות…</p>`;
  document.body.appendChild(pop);
  placePop(pop, anchor);
  let d;
  try { d = await api("/api/ref/suggest", {set: ITEM.set, item: ITEM.item, ...where}); }
  catch (e) { pop.innerHTML = `<div class="err">${esc(e.message)}</div>`; return; }
  const c = d.exact;
  POP = {li, d, certain: c ? !!c.certain : false};
  const names = g => g.names.length > 3 ? g.names.slice(0, 3).map(esc).join(" · ") + ` ועוד ${g.names.length - 3}` : g.names.map(esc).join(" · ");
  pop.innerHTML = `<div class="ph"><b>תיקון בסרגל</b><span class="muted small">${d.ref_end - d.ref_start > 1 && d.spot_id == null ? `${d.ref_end - d.ref_start} מילים` : ""}
      ${d.t0 != null ? fmtTime(d.t0) : ""}</span>
      ${d.t0 != null ? `<button class="play" data-pact="play" title="השמע">${I("play")}<span>השמע</span></button>` : ""}
      <button class="lite mini" data-pact="close" aria-label="סגור">✕</button></div>
    <div class="small">בסרגל: <b>${esc(d.old) || "(בלי מילים)"}</b>${keyText(d.current) !== keyText(d.old) ? ` · עכשיו: <b>${esc(d.current) || "(נמחק)"}</b>` : ""}
      ${d.existing.length ? `<span class="badge">יש החלטה על המקום הזה</span>` : ""}</div>
    <input type="text" id="popin" maxlength="300" value="${esc(prefill != null ? prefill : d.current)}" placeholder="המילים הנכונות (ריק = למחוק)">
    <div class="small muted" style="margin-top:6px">מה כתבו הנוסחים במקום הזה (לחיצה שומרת):</div>
    <div class="sugs">${d.readings.map((g, gi) => `<button class="sug ${g.is_ref ? "isref" : ""}" data-pact="sug" data-g="${gi}" title="${g.names.map(esc).join(" · ")}">
      <b>${esc(g.text) || "(בלי מילים)"}</b><span>${g.count} · ${names(g)}${g.is_ref ? " · כמו בסרגל" : ""}</span></button>`).join("")}</div>
    <div class="acts"><button class="seal ${POP.certain ? "on" : ""}" data-pact="cert" title="סמן כוודאי: שמעתי ואין ספק">${SEAL}<span>${POP.certain ? "ודאי" : "ודאי?"}</span></button>
      <button class="go mini" data-pact="save">שמור</button><button class="lite mini" data-pact="close">ביטול</button>
      <button class="lite mini" data-pact="unclear">לא ברור</button>
      ${c ? `<button class="lite mini" data-pact="undo">בטל החלטה</button>` : ""}</div>
    <div class="err" id="poperr"></div>`;
  placePop(pop, anchor);
  const inp = document.getElementById("popin");
  inp.focus(); inp.select();
  inp.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); popSave("word", inp.value); } else if (e.key === "Escape") closePop(); };
  pop.onclick = e => {
    const b = e.target.closest("[data-pact]"); if (!b) return;
    const a = b.dataset.pact;
    if (a === "close") closePop();
    else if (a === "play") playWindow(d.t0, d.t1);
    else if (a === "cert") { POP.certain = !POP.certain; b.classList.toggle("on", POP.certain); b.querySelector("span").textContent = POP.certain ? "ודאי" : "ודאי?";
      if (c) popCertain(c); }
    else if (a === "sug") popSave("word", d.readings[+b.dataset.g].text);
    else if (a === "save") popSave("word", inp.value);
    else if (a === "unclear") popSave("unclear", "");
    else if (a === "undo") popSave("undo", "");
  };
}
function placePop(pop, anchor) {
  const r = anchor.getBoundingClientRect(), w = Math.min(420, window.innerWidth - 20);
  pop.style.width = w + "px";
  let left = r.right - w; left = Math.max(10, Math.min(left, window.innerWidth - w - 10));
  pop.style.left = (left + window.scrollX) + "px";
  pop.style.top = (r.bottom + window.scrollY + 6) + "px";
}
async function popCertain(c) {
  try { const res = await api("/api/ref/certain", {set: ITEM.set, item: ITEM.item, dry_run: DRY, id: c.id, certain: POP.certain, session: SESSION});
    REF = {...REF, corrections: res.corrections, counts: res.counts, version: res.version}; rerenderAll(); }
  catch (e) { document.getElementById("poperr").textContent = e.message; }
}
async function popSave(decision, text) {
  if (!POP) return;
  const {li, d} = POP;
  stopClip();
  const body = decision === "undo" ? {decision: "undo", id: d.exact.id, session: SESSION}
    : {decision, new: text, ref_start: d.ref_start, ref_end: d.ref_end, spot_id: d.spot_id, certain: POP.certain,
       source: "תיקון מילה בכרטיס" + (LAST_SOURCE ? " (השוואה חיצונית: " + LAST_SOURCE + ")" : ""), session: SESSION};
  const pop = document.getElementById("pop");
  pop.classList.add("busy");
  const after = AUTO && li ? followingKeys(li) : null;
  try {
    const res = await api("/api/ref/decide", {set: ITEM.set, item: ITEM.item, dry_run: DRY, ...body});
    applyDecision(res, true);
    closePop();
    if (after) goNext(after, li.dataset.list + ":" + li.dataset.i);
  } catch (e) { pop.classList.remove("busy"); document.getElementById("poperr").textContent = e.message; }
}

/* ---------- השמעה אוטומטית של המקום הבא, וקיצורי מקלדת ---------- */
let AUTO = localStorage.getItem("autoNext") === "1", CURRENT = null;
function stopClip() { if (CLIP && !CLIP.paused) CLIP.pause(); CLIP_END = null; }
function liKey(li) { return li.dataset.list + ":" + li.dataset.i; }
function liByKey(k) { const [l, i] = k.split(":"); return document.querySelector(`li.pc[data-list="${l}"][data-i="${i}"]`); }
function setCurrent(li) {
  document.querySelectorAll("li.pc.curcard").forEach(x => x.classList.remove("curcard"));
  if (!li) { CURRENT = null; return; }
  CURRENT = liKey(li); li.classList.add("curcard");
}
function followingKeys(li) {
  const ul = li.closest("ul");
  if (!ul) return [];
  const lis = [...ul.querySelectorAll("li.pc")];
  return lis.slice(lis.indexOf(li) + 1).map(liKey);
}
function goNext(keys, fromKey, retried) {
  for (const k of keys) {
    const el = liByKey(k);
    if (el && !corrFor(findPlace(el))) { focusCard(el, true); return; }
  }
  const from = fromKey && fromKey.startsWith("multi") && document.getElementById("mmore");
  if (from && !retried) { MULTI_SHOWN += 20; renderMulti(); const lis = [...document.querySelectorAll("#multiout li.pc")];
    goNext(lis.map(liKey), fromKey, true); return; }
  setCurrent(null);
}
function focusCard(li, play) {
  setCurrent(li);
  li.scrollIntoView({behavior: "smooth", block: "center"});
  const p = findPlace(li);
  if (play && p.t0 != null) playWindow(p.t0, p.t1);
}
function currentLi() {
  let li = CURRENT && liByKey(CURRENT);
  if (!li) li = [...document.querySelectorAll("li.pc")].find(x => !corrFor(findPlace(x)));
  return li;
}
function setAuto(on) {
  AUTO = !!on; localStorage.setItem("autoNext", AUTO ? "1" : "0");
  const cb = document.getElementById("autonext"); if (cb) cb.checked = AUTO;
  const h = document.getElementById("autohint"); if (h) h.classList.toggle("hidden", !AUTO);
}
document.addEventListener("keydown", ev => {
  if (ev.key === "Escape" && document.getElementById("pop")) { closePop(); return; }
  if (!AUTO || VIEW !== "item" || ev.ctrlKey || ev.altKey || ev.metaKey) return;
  if (ev.target.closest && ev.target.closest("input, textarea, select, .pop")) return;
  const li = currentLi();
  if (!li) return;
  const code = ev.code, multi = li.dataset.list === "multi";
  const q = s => li.querySelector(s);
  let btn = null;
  const digit = (code.match(/^(?:Digit|Numpad)(\d)$/) || [])[1];
  if (digit === "0") btn = q('[data-act="unclear"]');
  else if (digit && multi) btn = li.querySelectorAll('.rrow[data-side="pick"]')[+digit - 1];
  else if (digit === "1") btn = q('[data-act="theirs"]');
  else if (digit === "2") btn = q('[data-act="ours"]');
  else if (digit === "3") btn = q('[data-act="open-typed"]');
  else if (code === "KeyV") btn = q('[data-act="cert"]');
  else if (code === "Space") { ev.preventDefault(); setCurrent(li); const p = findPlace(li); if (p.t0 != null) playWindow(p.t0, p.t1); return; }
  else if (code === "KeyN") { ev.preventDefault(); stopClip(); goNext(followingKeys(li), liKey(li)); return; }
  if (btn) { ev.preventDefault(); setCurrent(li); btn.click(); }
});

/* ---------- השמעת מקום ---------- */
let CLIP = null, CLIP_END = null;
function playWindow(t0, t1) {
  if (t0 == null) return;
  if (!CLIP) {
    CLIP = new Audio(`/audio/${encodeURIComponent(ITEM.set)}/${encodeURIComponent(ITEM.item)}`);
    CLIP.preload = "metadata";
    CLIP.addEventListener("timeupdate", () => { if (CLIP_END != null && CLIP.currentTime >= CLIP_END) { CLIP.pause(); CLIP_END = null; } });
  }
  const start = Math.max(0, t0 - 1.0);
  CLIP_END = (t1 == null ? t0 + 3 : t1) + 0.8;
  const go = () => { CLIP.currentTime = start; CLIP.play().catch(() => {}); };
  if (CLIP.readyState >= 1) go(); else { CLIP.addEventListener("loadedmetadata", go, {once: true}); CLIP.load(); }
}

/* ---------- שמירת החלטה ---------- */
function findPlace(li) { return LISTS[li.dataset.list][+li.dataset.i]; }
async function onCardClick(ev) {
  const rw = ev.target.closest(".rw");
  if (rw) {                                  // מילה בתוך שורת נוסח — חלונית התיקון, ממולאת בנוסח הזה
    const li = rw.closest("li.pc"), row = rw.closest(".rrow"), p = findPlace(li);
    if (p.ref_start == null) return;
    const text = row.dataset.side === "pick" ? p.readings[+row.dataset.g].text : row.dataset.side === "theirs" ? p.theirs_text : p.ours_text;
    openPop(li, rw, p.spot_id != null ? {spot_id: p.spot_id} : {ref_start: p.ref_start, ref_end: p.ref_end}, text);
    return;
  }
  const b = ev.target.closest("[data-act]");
  if (!b) return;
  const li = b.closest("li.pc");
  if (!li) return;
  const p = findPlace(li), c = corrFor(p), list = li.dataset.list;
  let act = b.dataset.act;
  if (act === "row") {                       // שורת נוסח: בחירה, ולחיצה שנייה על השורה שנבחרה — ביטול
    if (b.classList.contains("chosen") && c) act = "undo";
    else act = b.dataset.side;
  }
  setCurrent(li);
  if (act === "play") { playWindow(p.t0, p.t1); return; }
  const typed = li.querySelector(".typed");
  if (act === "open-typed") {
    typed.classList.remove("hidden");
    const inp = typed.querySelector("input");
    inp.value = c && !c.excluded ? c.new : p.truth; inp.focus(); return;
  }
  if (act === "typed-cancel") { typed.classList.add("hidden"); return; }
  if (act === "cert") {
    if (!c) { PENDING_CERT[placeKey(p)] = !PENDING_CERT[placeKey(p)]; rerenderAll(); return; }
    await send(li, "/api/ref/certain", {id: c.id, certain: !c.certain, session: SESSION}, false); return;
  }
  if (act === "undo") { if (c) await send(li, "/api/ref/decide", {decision: "undo", id: c.id, session: SESSION}, true); return; }
  stopClip();                                // החלטה בזמן השמעה — עוצרים קודם
  let decision = act, text = "";
  if (act === "theirs") text = p.theirs_text || "";
  else if (act === "ours") text = p.ours_text || "";
  else if (act === "pick") text = p.readings[+b.dataset.g].text;
  else if (act === "ref") text = p.truth;
  else if (act === "typed-save") { decision = list === "multi" || list === "both" ? "typed" : "both_wrong"; text = typed.querySelector("input").value; }
  else if (act !== "unclear") return;
  const source = list === "multi" ? "השוואה לפי בחירה: " + (MULTI ? MULTI.names.join(", ") : "")
                                  : "השוואה חיצונית: " + (LAST_SOURCE || "שירות חיצוני");
  await send(li, "/api/ref/decide", {decision, new: text, ref_start: p.ref_start, ref_end: p.ref_end,
    spot_id: p.spot_id, certain: !!PENDING_CERT[placeKey(p)], source, session: SESSION}, true);
}
function applyDecision(res, recount) {
  REF = {...REF, corrections: res.corrections, counts: res.counts, version: res.version};
  if (recount) { CHANGED++; REF.last = {board_before: res.board_before, board_after: res.board_after, diff: res.diff, message: res.message}; }
  rerenderAll();
  if (CURRENT) { const el = liByKey(CURRENT); if (el) el.classList.add("curcard"); }
}
async function send(li, path, body, recount) {
  li.classList.add("busy");
  const wait = document.createElement("div");
  wait.className = "muted small"; wait.textContent = recount ? "שומר וסופר מחדש את כל הנוסחים…" : "שומר…";
  li.appendChild(wait);
  const decided = recount && body.decision !== "undo";
  const after = AUTO && decided ? followingKeys(li) : null, fromKey = liKey(li);
  try {
    const res = await api(path, {set: ITEM.set, item: ITEM.item, dry_run: DRY, ...body});
    applyDecision(res, recount);
    if (after) goNext(after, fromKey);
  } catch (e) { li.classList.remove("busy"); wait.className = "err"; wait.textContent = e.message; }
}
function wireCards(box) {
  box.onclick = onCardClick;
  box.addEventListener("mousedown", onWordDown);
  box.addEventListener("mouseover", onWordOver);
  box.addEventListener("keydown", e => {
    const inp = e.target.closest(".typed input"); if (!inp) return;
    const li = inp.closest("li.pc");
    if (e.key === "Enter") { e.preventDefault(); li.querySelector('[data-act="typed-save"]').click(); }
    else if (e.key === "Escape") { e.preventDefault(); li.querySelector(".typed").classList.add("hidden"); }
  });
}
function rerenderAll() { renderEx(); renderMulti(); renderRef(); }

/* ---------- כרטיס הסרגל ---------- */
function renderRef() {
  const box = document.getElementById("refbox");
  if (!box) return;
  const n = REF.counts || {};
  const last = REF.last;
  let boardHtml = "";
  if (last && last.diff) {
    const tracks = Object.keys(Object.assign({}, last.board_before.holders, last.board_after.holders));
    boardHtml = `<div class="note"><b>${esc(last.message || "")}</b> ${last.stamp ? `<span class="muted small">(${esc(last.stamp)})</span>` : ""}
      מילים נספרות: ${num(last.board_before.words)} ← ${num(last.board_after.words)}. הציונים לפני ואחרי נספרו כל אחד מול הסרגל שלו בלבד.</div>
      ${tracks.map(t => { const a = (last.board_before.holders || {})[t], b = (last.board_after.holders || {})[t];
        return `<div class="small">${I("trophy")}<b>${esc(t)}</b>: השיא לפני — ${a ? esc(a.name) + " " + pct(a.percent) : "—"};
          השיא אחרי — ${b ? "<b>" + esc(b.name) + "</b> " + pct(b.percent) : "—"}</div>`; }).join("")}
      <div id="diffbox" style="margin-top:8px">${diffTable(last.diff, 12)}</div>`;
  }
  box.innerHTML = `<div class="refline"><span class="badge navy big">גרסת הסרגל: ${num(REF.version || 0)}</span>
      <span>${num(n.total || 0)} החלטות: <b>${num(n.certain || 0)} ודאיים</b>, ${num(n.likely || 0)} סבירים,
      ${num(n.excluded || 0)} לא ברורים (יצאו מהספירה); מתוכן ${num(n.changed || 0)} שינו מילים ו-${num(n.confirmed || 0)} אישרו את הסרגל.</span>
      ${CHANGED ? `<button class="lite" id="endsess">סיים את הסבב ורשום ביומן הלקחים</button>` : ""}</div>${boardHtml}`;
  const end = document.getElementById("endsess");
  if (end) end.onclick = async () => {
    try { const r = await api("/api/ref/session-end", {set: ITEM.set, item: ITEM.item, session: SESSION});
      end.outerHTML = `<span class="ok small">${r.logged ? "נרשם ביומן הלקחים." : "אין מה לרשום."}</span>`; CHANGED = 0; }
    catch (e) { end.insertAdjacentHTML("afterend", `<span class="err">${esc(e.message)}</span>`); }
  };
  const all = document.querySelector("#diffbox [data-all]");
  if (all) all.onclick = () => { document.getElementById("diffbox").innerHTML = diffTable(last.diff, 0); };
}
function diffTable(rows, limit) {
  const shown = limit ? rows.slice(0, limit) : rows;
  return `<table><tr><th>נוסח</th><th>מסלול</th><th>לפני</th><th>אחרי</th><th>שינוי</th></tr>${shown.map(r => `<tr>
    <td>${esc(r.name)}</td><td class="small muted">${esc(r.track || "")}</td>
    <td>${r.before_percent == null ? "—" : pct(r.before_percent) + ` <span class="small muted">(${num(r.before_correct)} מתוך ${num(r.before_words)})</span>`}</td>
    <td><b>${pct(r.percent)}</b> <span class="small muted">(${num(r.correct)} מתוך ${num(r.words)})</span></td>
    <td class="${(r.delta_percent || 0) > 0 ? "ok" : (r.delta_percent || 0) < 0 ? "no" : ""}">${r.delta_percent == null ? "—" : (r.delta_percent > 0 ? "+" : "") + r.delta_percent.toFixed(2)}</td></tr>`).join("")}</table>
    ${limit && rows.length > limit ? `<button class="lite" style="margin-top:6px" data-all>הצג את כל ${rows.length} הנוסחים</button>` : ""}`;
}

/* ---------- השוואה לפי בחירה ---------- */
function candsHtml(cands) {
  if (!cands.length) return `<p class="muted">אין נוסחים להשוואה.</p>`;
  return `<div class="cands">${cands.map((c, i) => `<label class="cand"><input type="checkbox" value="${esc(c.name)}" ${i < 2 ? "checked" : ""}>
    <span>${esc(c.name)}<br><span class="small muted">${KIND[c.kind] || ""} · ${esc(c.track || "")} · ${pct(c.percent)}</span></span></label>`).join("")}</div>
    <div class="row" style="align-items:center"><div style="flex:0 0 auto"><button class="go" id="multigo">${I("list")}הצג מקומות שונים</button></div>
    <div id="multierr" class="err"></div></div>`;
}
async function runMulti() {
  const names = [...document.querySelectorAll(".cand input:checked")].map(x => x.value);
  const err = document.getElementById("multierr"), go = document.getElementById("multigo");
  err.textContent = "";
  if (names.length < 2) { err.textContent = "צריך לסמן לפחות שני נוסחים."; return; }
  go.disabled = true;
  try { MULTI = await api("/api/multi", {set: ITEM.set, item: ITEM.item, names}); MULTI_SHOWN = 20;
    REF = {...REF, corrections: MULTI.corrections, counts: MULTI.counts, version: MULTI.version}; renderMulti(); }
  catch (e) { err.textContent = e.message; }
  go.disabled = false;
}
function renderMulti() {
  const box = document.getElementById("multiout");
  if (!box || !MULTI) return;
  LISTS.multi = MULTI.places;
  const items = MULTI.places.map((p, i) => [p, i]).filter(([p]) => passFilter(p, MULTI_FILTER));
  const done = MULTI.places.filter(p => corrFor(p)).length;
  const shown = items.slice(0, MULTI_SHOWN);
  box.innerHTML = `<div class="tools"><b>${num(MULTI.places.length)} מקומות שונים, ${num(done)} הוכרעו</b>
      ${filterSelect("mflt", MULTI_FILTER)}<span class="muted small">לפי סדר הזמן בהקלטה. נוסחים זהים מקובצים יחד.</span></div>
    ${items.length ? `<ul class="ex">${shown.map(([p, i]) => multiCard(p, i)).join("")}</ul>` : `<p class="muted">אין מקומות בסינון הזה.</p>`}
    ${items.length > shown.length ? `<div class="row"><button class="lite" id="mmore">הצג עוד 20</button>
      <button class="lite" id="mall">הצג את כל המקומות (${num(items.length)})</button></div>` : ""}`;
  document.getElementById("mflt").onchange = e => { MULTI_FILTER = e.target.value; MULTI_SHOWN = 20; renderMulti(); };
  const more = document.getElementById("mmore"), all = document.getElementById("mall");
  if (more) more.onclick = () => { MULTI_SHOWN += 20; renderMulti(); };
  if (all) all.onclick = () => { MULTI_SHOWN = 1e9; renderMulti(); };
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
  <div class="card" id="refcard"><h2>${I("scale")}הסרגל של ההקלטה</h2>
    <div class="muted small">כשמתברר שהסרגל עצמו טעה (למשל כשכל המנועים שלנו טעו יחד במילה שאף פעם לא נשמעה), מחליטים על המקום
      בכרטיסים למטה. ההחלטות נשמרות בנפרד; הסרגל המקורי לא משתנה. אחרי כל החלטה כל הנוסחים של ההקלטה נספרים מחדש מול הסרגל
      המתוקן, והשיא נקבע מחדש עליו בלבד — ציונים מסרגל ישן ומסרגל חדש אינם מתערבבים.</div>
    ${(d.notes || []).map(n => `<div class="note">${esc(n)}</div>`).join("")}
    <div id="refbox" style="margin-top:10px"></div></div>
  <div class="card hidden" id="result"></div>
  <div class="card"><h2>${I("list")}המנועים שלנו על ההקלטה הזאת</h2><div class="muted small">${esc(d.method)}</div>
    <div id="ours" style="margin-top:10px">${d.ours.words ? engineTable(d.ours.rows, d.unit, 12) : `<p class="muted">עדיין אין מקומות שהוכרעו — אין ציון.</p>`}</div></div>
  <div class="card"><h2>${I("list")}השוואה לפי בחירה</h2>
    <div class="muted small">מסמנים שניים או יותר מכל הנוסחים של ההקלטה (המנועים שלנו, התיקונים, מעבדת ההנחיות והגשות חיצוניות),
      ורואים את כל המקומות שבהם הם שונים זה מזה — עם הנוסח של הסרגל, השמעה, והחלטה שנשמרת באותו קובץ תיקונים של הסרגל.</div>
    <div id="multipick" style="margin-top:10px">${candsHtml(d.candidates || [])}</div>
    <div id="multiout" style="margin-top:12px"></div></div>
  <div class="card"><h2>${I("clock")}הגשות קודמות</h2><div id="hist">${historyHtml(d.history)}</div></div>`;
  REF = d.ref || REF;
  renderRef();
  const mg = document.getElementById("multigo");
  if (mg) mg.onclick = runMulti;
  wireCards(document.getElementById("multiout"));
  document.getElementById("autobox").classList.remove("hidden");
  setAuto(AUTO);
  document.getElementById("autonext").onchange = e => setAuto(e.target.checked);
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
      LAST_TEXT = e.text || ""; LAST_SOURCE = e.source || ""; EX_ALL = false;
      showResult(e.result, e.stamp); document.getElementById("result").scrollIntoView({behavior: "smooth"});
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
window.addEventListener("pagehide", () => {
  if (!CHANGED || !ITEM) return;
  fetch("/api/ref/session-end", {method: "POST", keepalive: true, headers: {"Content-Type": "application/json"},
    body: JSON.stringify({set: ITEM.set, item: ITEM.item, session: SESSION})}).catch(() => {});
});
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
