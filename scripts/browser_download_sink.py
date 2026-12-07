# -*- coding: utf-8 -*-
"""מקבל קובץ גדול בחלקים מהדפדפן ושומר אותו בדיסק (07.12.2026).

למה: מנוע שנעול מאחורי אישור תנאים באתר המודלים. המשתמש התחבר ואישר בדפדפן, אבל אין במחשב מפתח
קריאה. הדף (בתוך האתר, עם החיבור של המשתמש) מוריד את הקובץ בחלקים של 32 מגה ושולח כל חלק לכאן,
והשרת כותב אותו במקום הנכון בקובץ. מאזין רק למחשב הזה. היעד: מחסן המודלים הכללי (לא תיקייה בפרויקט).

    python scripts/browser_download_sink.py --out C:/Users/jj121/.cache/huggingface/local/portal-daf-yomi--whisper-large-v3-turbo-ct2
"""
from __future__ import annotations

import argparse
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

SAFE = re.compile(r"^[A-Za-z0-9_\-.]+$")
OUT = ""


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "https://huggingface.co")
        self.send_header("Access-Control-Allow-Headers", "content-type")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def do_OPTIONS(self):
        self.send_response(204); self._cors(); self.end_headers()

    def do_POST(self):
        url = urlparse(self.path)
        name = url.path.removeprefix("/put/")
        offset = int((parse_qs(url.query).get("offset") or ["0"])[0])
        if not SAFE.match(name):
            self.send_response(400); self._cors(); self.end_headers(); return
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        path = os.path.join(OUT, name)
        mode = "r+b" if os.path.exists(path) else "wb"
        with open(path, mode) as f:
            f.seek(offset); f.write(body)
        self.send_response(200); self._cors(); self.end_headers()
        self.wfile.write(str(os.path.getsize(path)).encode())

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    a = p.parse_args()
    OUT = a.out
    os.makedirs(OUT, exist_ok=True)
    ThreadingHTTPServer(("127.0.0.1", 3122), Handler).serve_forever()
