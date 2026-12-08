# -*- coding: utf-8 -*-
"""השרת הישן של מעבדת ההנחיות (פתחה 3126) — עכשיו רק מפנה למרכז הבדיקות (08.12.2026).

הדף עבר לשרת הראשי, בכתובת אחת ובמראה אחד:
    http://127.0.0.1:3126/   ←   http://127.0.0.1:3000/lab/prompts/

נקודות הנתונים (/api/...) עדיין עובדות כאן לתקופת מעבר, כדי שדף שכבר פתוח בדפדפן ימשיך לעבוד. הן קוראות
לאותן פונקציות בדיוק כמו מרכז הבדיקות (scripts/lab/prompt_api.py) — אין עותק שני של הקוד.

אין כאן מפתחות: הפנייה לקלוד עוברת דרך שרת התמלול המקומי (פתחה 3000), שמחזיק את המפתח.
מאזין רק ל-127.0.0.1, דוחה פניות שלא מהמחשב הזה או מדף אחר, ומגביל את גודל הבקשה.

    .venv/Scripts/python.exe scripts/prompt_lab_server.py        (פתחה 3126)
"""
from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "lab"))
import prompt_lab as lab  # noqa: E402
import prompt_api as api  # noqa: E402

PORT = 3126
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
ORIGINS = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}
MAX_BODY = api.MAX_BODY
LAB_URL = os.environ.get("LAB_URL", "http://127.0.0.1:3000").rstrip("/")

# לתאימות עם קוד שקרא לשמות האלה מכאן
JOB, LOCK, engine_alone, run_row, state, run_job = api.JOB, api.LOCK, api.engine_alone, api.run_row, api.state, api.run_job


class Handler(BaseHTTPRequestHandler):
    server_version = "prompt-lab"

    def _send(self, code: int, payload, kind: str = "application/json; charset=utf-8", extra: dict | None = None):
        body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                    "script-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _local(self) -> bool:
        if self.client_address[0] != "127.0.0.1":
            return False
        if (self.headers.get("Host") or "") not in HOSTS:      # הגנה מכתובת זרה שמצביעה למחשב הזה
            return False
        origin = self.headers.get("Origin")
        if origin is not None and origin not in ORIGINS:
            return False
        site = self.headers.get("Sec-Fetch-Site")
        return site in (None, "same-origin", "none")

    def do_GET(self):
        if not self._local():
            self._send(403, {"error": "רק מהמחשב הזה"}); return
        url = urlparse(self.path)
        if url.path == "/":
            target = LAB_URL + "/lab/prompts/"
            self._send(302, f'<!doctype html><meta charset="utf-8"><a href="{target}">הדף עבר למרכז הבדיקות</a>'.encode("utf-8"),
                       "text/html; charset=utf-8", {"Location": target}); return
        if url.path == "/api/state":
            self._send(200, api.state()); return
        if url.path == "/api/status":
            self._send(200, api.status()); return
        if url.path == "/api/run":
            q = parse_qs(url.query)
            code, payload = api.view_run((q.get("id") or [""])[0], (q.get("what") or [""])[0])
            self._send(code, payload); return
        self._send(404, {"error": "לא נמצא"})

    def do_POST(self):
        if not self._local():
            self._send(403, {"error": "רק מהמחשב הזה"}); return
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            self._send(415, {"error": "צריך בקשה מסוג נתונים"}); return
        size = int(self.headers.get("Content-Length") or 0)
        if size <= 0 or size > MAX_BODY:
            self._send(413, {"error": "הבקשה גדולה מדי"}); return
        try:
            body = json.loads(self.rfile.read(size).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            self._send(400, {"error": "בקשה לא תקינה"}); return
        if self.path == "/api/check-before":
            self._send(*api.check_before(body)); return
        if self.path == "/api/run":
            self._send(*api.start_run(body)); return
        self._send(404, {"error": "לא נמצא"})

    def log_message(self, *args):
        pass


def main() -> None:
    os.makedirs(lab.RUNS, exist_ok=True)
    print(f"מעבדת ההנחיות עברה למרכז הבדיקות: {LAB_URL}/lab/prompts/  (כאן נשארו רק נקודות הנתונים)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
