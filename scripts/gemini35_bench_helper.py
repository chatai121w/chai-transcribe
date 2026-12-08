# -*- coding: utf-8 -*-
"""שרת עזר קטן למדידת מנוע התמלול הייעודי של גוגל (07.12.2026).

למה דרך הדפדפן: המפתח האישי של המשתמש לגוגל שמור בדפדפן (בזיכרון של האתר). כדי שהמפתח לא ייצא לשום
קובץ ולא יודפס, הדף עצמו שולח את השמע לגוגל. השרת הזה רק מגיש לדף את קבצי השמע של המבחן ושומר את
התמלולים שחוזרים. מאזין רק למחשב הזה.

    python scripts/gemini35_bench_helper.py      (פתחה 3121)
"""
from __future__ import annotations

import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(HERE, "benchmark_private", "gemini35")
AUDIO, RAW = os.path.join(BASE, os.environ.get("G35_AUDIO", "parts")), os.path.join(BASE, os.environ.get("G35_RAW", "raw-parts"))
SAFE = re.compile(r"^[A-Za-z0-9_\-.]+$")
RAW_NAME = re.compile(r"^raw-[A-Za-z0-9_\-.]+$")


def raw_dir(path: str) -> str:
    """תיקיית השמירה: ברירת המחדל, או ?raw=raw-<שם> — כדי להריץ כמה מנועים ברצף בלי להפעיל מחדש (08.12.2026)."""
    wanted = (parse_qs(urlparse(path).query).get("raw") or [""])[0]
    if wanted and RAW_NAME.match(wanted):
        folder = os.path.join(BASE, wanted)
        os.makedirs(folder, exist_ok=True)
        return folder
    return RAW


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "http://localhost:8080")
        self.send_header("Access-Control-Allow-Headers", "content-type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def do_OPTIONS(self):
        self.send_response(204); self._cors(); self.end_headers()

    def do_GET(self):
        if urlparse(self.path).path == "/list":
            names = sorted(n for n in os.listdir(AUDIO) if n.endswith((".mp3", ".wav")))
            done = {n[:-5] for n in os.listdir(raw_dir(self.path)) if n.endswith(".json")}
            body = json.dumps([n for n in names if n[:-4] not in done]).encode()
            self.send_response(200); self._cors(); self.send_header("Content-Type", "application/json")
            self.end_headers(); self.wfile.write(body); return
        name = self.path.removeprefix("/audio/")
        path = os.path.join(AUDIO, name)
        if not SAFE.match(name) or not os.path.isfile(path):
            self.send_response(404); self._cors(); self.end_headers(); return
        data = open(path, "rb").read()
        self.send_response(200); self._cors(); self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

    def do_POST(self):
        name = urlparse(self.path).path.removeprefix("/save/")
        if not SAFE.match(name):
            self.send_response(400); self._cors(); self.end_headers(); return
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        payload = json.loads(body.decode("utf-8"))
        with open(os.path.join(raw_dir(self.path), name + ".json"), "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
        print("נשמר:", name, len(payload.get("text") or ""), "תווים", flush=True)
        self.send_response(200); self._cors(); self.end_headers()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    os.makedirs(RAW, exist_ok=True)
    ThreadingHTTPServer(("127.0.0.1", 3121), Handler).serve_forever()
