# -*- coding: utf-8 -*-
"""דף קטן במחשב להדבקת מפתח של אתר המודלים — בלי שהמפתח יעבור דרך השיחה (07.12.2026).

המשתמש מדביק את המפתח בתיבה ולוחץ "שמור". השרת כותב אותו לקובץ שבו ספריית אתר המודלים מחפשת
מפתח (C:/Users/jj121/.cache/huggingface/token), ומחזיר רק "נשמר" — בלי להדפיס את המפתח, בלי יומן.
מאזין רק למחשב הזה. נסגר מעצמו אחרי שמירה מוצלחת.

    python scripts/key_input_page.py      (פתחה 3123)
"""
from __future__ import annotations

import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

TARGET = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "token")
PAGE = """<!doctype html><html dir="rtl" lang="he"><head><meta charset="utf-8"><title>מפתח לאתר המודלים</title>
<style>body{font-family:system-ui,Arial;background:#f6f4ef;color:#222;display:flex;justify-content:center;padding:40px 16px}
.box{background:#fff;border:1px solid #ddd;border-radius:12px;padding:28px;max-width:460px;width:100%}
h1{font-size:20px;margin:0 0 12px}p{line-height:1.6;color:#555}input{width:100%;box-sizing:border-box;font-size:16px;padding:10px;
border:1px solid #bbb;border-radius:8px;direction:ltr}button{margin-top:14px;font-size:16px;padding:10px 22px;border:0;border-radius:8px;
background:#1f5f3f;color:#fff;cursor:pointer}.msg{margin-top:14px;font-weight:600}</style></head><body><div class="box">
<h1>הדבקת מפתח קריאה לאתר המודלים</h1>
<p>הדבק כאן את המפתח שמתחיל ב-hf_ ולחץ "שמור". המפתח נשמר רק במחשב שלך, בקובץ של אתר המודלים.</p>
<form method="post" action="/save"><input type="password" name="key" placeholder="hf_..." autocomplete="off" autofocus>
<button type="submit">שמור</button></form>__MSG__</div></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def _page(self, msg: str = "", code: int = 200):
        body = PAGE.replace("__MSG__", f'<div class="msg">{msg}</div>' if msg else "").encode("utf-8")
        self.send_response(code); self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        self._page()

    def do_POST(self):
        data = parse_qs(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8"))
        key = "".join((data.get("key") or [""])[0].split())
        if not key.startswith("hf_") or len(key) < 20:
            self._page("זה לא נראה כמו מפתח (צריך להתחיל ב-hf_). נסה להדביק שוב.", 400); return
        os.makedirs(os.path.dirname(TARGET), exist_ok=True)
        with open(TARGET, "w", encoding="utf-8") as f:
            f.write(key)
        self._page("נשמר. אפשר לסגור את הדף ולחזור לשיחה.")
        threading.Timer(2.0, lambda: os._exit(0)).start()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 3123), Handler).serve_forever()
