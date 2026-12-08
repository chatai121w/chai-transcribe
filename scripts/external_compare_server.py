# -*- coding: utf-8 -*-
"""השרת הישן של דף ההשוואה החיצונית (פתחה 3125) — עכשיו רק מפנה למרכז הבדיקות (08.12.2026).

הדפים עברו לשרת הראשי, בכתובת אחת ובמראה אחד:
    http://127.0.0.1:3125/                     ← http://127.0.0.1:3000/lab/sets/
    http://127.0.0.1:3125/item/<מבחן>/<הקלטה>  ← http://127.0.0.1:3000/lab/item/<מבחן>/<הקלטה>/

נקודות הנתונים (/api/... ו-/audio/...) עדיין עובדות כאן לתקופת מעבר, כדי שדף שכבר פתוח בדפדפן ימשיך
לשמור. הן קוראות לאותן פונקציות בדיוק כמו מרכז הבדיקות (scripts/lab/ext_api.py) — אין עותק שני של הקוד.

מאזין רק למחשב הזה (127.0.0.1), בפתחה 3125 — מחוץ לטווח שהשומר והאתר סורקים (3000–3019).

    python scripts/external_compare_server.py
"""
from __future__ import annotations

import io
import json
import mimetypes
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
sys.path.insert(0, os.path.join(HERE, "scripts", "lab"))
import external_compare as ec  # noqa: E402,F401 — נשאר לייבוא מבחוץ
import ext_api as api  # noqa: E402

PORT = 3125
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
ALLOWED_ORIGINS = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}
LAB_URL = os.environ.get("LAB_URL", "http://127.0.0.1:3000").rstrip("/")

# לתאימות עם קוד שקרא לשמות האלה מכאן
MAX_BODY, MAX_TEXT, MAX_SMALL, SAVE_LOCK = api.MAX_BODY, api.MAX_TEXT, api.MAX_SMALL, api.SAVE_LOCK
sets_payload, item_payload = api.sets_payload, api.item_payload


def lab_url(path: str, query: str = "") -> str:
    """הכתובת המקבילה במרכז הבדיקות."""
    parts = [unquote(p) for p in path.split("/") if p]
    if len(parts) == 3 and parts[0] == "item":
        target = f"/lab/item/{quote(parts[1], safe='')}/{quote(parts[2], safe='')}/"
    else:
        target = "/lab/sets/"
    return LAB_URL + target + (("?" + query) if query else "")


class Handler(BaseHTTPRequestHandler):
    server_version = "external-compare"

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

    def _redirect(self, url: str):
        body = f'<!doctype html><meta charset="utf-8"><a href="{url}">הדף עבר למרכז הבדיקות</a>'.encode("utf-8")
        self._send(302, body, "text/html; charset=utf-8", {"Location": url})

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
            if not parts or (parts[0] == "item" and len(parts) == 3):
                self._redirect(lab_url(url.path, url.query)); return
            if parts[0] == "audio" and len(parts) == 3:
                self._audio(parts[1], parts[2], "download" in q); return
            if parts == ["api", "sets"]:
                self._json(200, api.sets_payload()); return
            if parts == ["api", "item"]:
                self._json(200, api.item_payload(q["set"][0], q["item"][0])); return
            if parts == ["api", "ref"]:
                self._json(200, api.ref_status(q["set"][0], q["item"][0])); return
            if parts == ["api", "ref", "rescore"]:
                self._json(200, api.ref_rescore(q["set"][0], q["item"][0])); return
            if parts == ["api", "ref", "log"]:
                self._json(200, api.ref_log(q["set"][0], q["item"][0])); return
            if parts == ["api", "history-entry"]:
                self._json(200, api.history_entry(q["set"][0], q["item"][0], q["file"][0])); return
        except (KeyError, IndexError, FileNotFoundError) as err:
            self._json(404, {"error": str(err).strip("'") or "לא נמצא"}); return
        self._json(404, {"error": "לא נמצא"})

    do_HEAD = do_GET

    def _audio(self, set_id: str, item_id: str, download: bool):
        path, name = api.audio_file(set_id, item_id)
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
        sub = path[len("/api/"):] if path.startswith("/api/") else ""
        too_big = api.check_size(sub, length)
        if too_big:
            self._json(413, {"error": too_big}); return
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            self._json(200, api.post(sub, body)); return
        except api.UnknownPath:
            self._json(404, {"error": "לא נמצא"}); return
        except (KeyError, ValueError) as err:
            self._json(400, {"error": str(err).strip("'")}); return
        except Exception as err:          # תקלה — מוחזרת לדף, לא מפילה את השרת
            self._json(500, {"error": f"תקלה: {err}"}); return


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    print(f"דף ההשוואה החיצונית עבר למרכז הבדיקות: {LAB_URL}/lab/  (כאן נשארו רק נקודות הנתונים)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
