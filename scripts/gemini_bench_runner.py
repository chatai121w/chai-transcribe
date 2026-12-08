# -*- coding: utf-8 -*-
"""מדידת מנועי גוגל ברקע, בלי לשונית פתוחה בדפדפן (08.12.2026).

למה: הרצה מתוך דף באתר נעצרה כשהדף נטען מחדש, הואטה כשהלשונית מוסתרת, ותפסה את הדפדפן של המשתמש.
כאן הכול רץ בתהליך נפרד. המפתח לא נשמר בשום קובץ: הדף באתר שולח אותו פעם אחת ל-/start (רק מהמחשב
הזה), והוא נשאר בזיכרון של התהליך עד שהוא נסגר.

התקרה: הדף שולח גם כמה נשאר עד התקרה החודשית של המפתח. ההרצה נעצרת כשהעלות המשוערת מגיעה אליה,
לפי היחידות שגוגל מחזירה ולפי המחירון (כמו src/lib/geminiPricing.ts). בסוף, /status מחזיר את העלות לכל
מנוע, והדף מוסיף אותה למונה של המפתח.

תוכנית ההרצה: רשימה של [מנוע, תיקייה, ביטוי לשמות קטעים]. מנוע התמלול הייעודי (gemini-3.5-transcribe)
עובר דרך פונקציית התמלול בענן של האתר, כמו באתר עצמו.

    python scripts/gemini_bench_runner.py        (פתחה 3124)
"""
from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import requests

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(HERE, "benchmark_private", "gemini35")
AUDIO = os.path.join(BASE, os.environ.get("G35_AUDIO", "parts"))   # תיקיית הקטעים, יחסית ל-gemini35
PROMPT = ("אתה מתמלל מקצועי. תמלל את קובץ האודיו המצורף במדויק, מילה במילה. The spoken language is Hebrew. "
          "Transcribe only in that language.\nהחזר אך ורק את הטקסט המתומלל, ללא הקדמות, הסברים, כותרות או סימני ציטוט.")
# דולר למיליון יחידות: (קלט שמע, פלט כולל חשיבה). מנוע שאינו כאן: הערכה זהירה.
PRICES = {
    "gemini-3-flash-preview": (1.00, 3.00), "gemini-3.6-flash": (1.50, 7.50), "gemini-3.8-flash": (1.50, 7.50),
    "gemini-4-hydrogen": (1.50, 7.50), "gemini-3.1-pro-preview": (2.00, 12.00), "gemini-4-neon": (3.00, 15.00),
    "gemini-4-carbon": (4.00, 20.00),
}
TRANSCRIBE_PER_SECOND = 0.30 / 3600   # המנוע הייעודי: לפי זמן שמע
RAW_NAME = re.compile(r"^raw-[A-Za-z0-9_\-.]+$")

STATE = {"running": False, "step": None, "done": {}, "spent": {}, "errors": [], "stopped": None, "budget": None}
LOCK = threading.Lock()


def read_env(name: str) -> str:
    for file in (".env.local", ".env"):
        try:
            for line in open(os.path.join(HERE, file), encoding="utf-8"):
                m = re.match(rf'^{name}\s*=\s*"?([^"\r\n]+)"?', line)
                if m:
                    return m.group(1).strip()
        except OSError:
            pass
    return ""


def audio_seconds(name: str) -> float:
    plan = json.load(open(os.path.join(BASE, "parts", "plan.json"), encoding="utf-8"))
    for parts in plan.values():
        for part in parts:
            if part["file"] == name:
                return float(part["end"]) - float(part.get("start", 0))
    return 290.0


def spend_total() -> float:
    return sum(STATE["spent"].values())


def via_google(key: str, model: str, data: bytes) -> dict:
    body = {"contents": [{"role": "user", "parts": [{"text": PROMPT}, {"inline_data": {"mime_type": "audio/mp3",
             "data": base64.b64encode(data).decode()}}]}], "generationConfig": {"temperature": 0.1}}
    # G35_THINKING=low: חשיבה נמוכה. בלי זה גמיני 3 "חשב" לפעמים כ-63 אלף יחידות על קטע של 30 שניות (08.12.2026)
    thinking = os.environ.get("G35_THINKING", "").strip()
    if thinking:
        body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": thinking}
    for attempt in range(5):
        started = time.time()
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                              headers={"x-goog-api-key": key}, json=body, timeout=240)
        except requests.RequestException:
            time.sleep(10)
            continue
        j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.ok:
            usage = j.get("usageMetadata") or {}
            cand = (j.get("candidates") or [{}])[0]
            text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts", [])).strip()
            prompt = usage.get("promptTokenCount") or 0
            completion = max(0, (usage.get("totalTokenCount") or 0) - prompt)
            audio_in, out = PRICES.get(model, (3.00, 15.00))
            dollars = prompt / 1e6 * audio_in + completion / 1e6 * out
            return {"model": model, "text": text, "finish": cand.get("finishReason"), "usage": usage,
                    "seconds": round(time.time() - started, 1), "dollars": round(dollars, 5)}
        message = str((j.get("error") or {}).get("message", ""))[:200]
        if r.status_code == 429 and re.search(r"per ?day", message, re.I):
            raise RuntimeError("STOP: המכסה היומית של המפתח נגמרה")
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(30)
            continue
        raise RuntimeError(f"{r.status_code} {message}")
    raise RuntimeError("נכשל אחרי כמה ניסיונות")


def via_transcribe_function(key: str, model: str, name: str, data: bytes) -> dict:
    url = read_env("VITE_SUPABASE_URL").rstrip("/") + "/functions/v1/transcribe-gemini"
    anon = read_env("VITE_SUPABASE_PUBLISHABLE_KEY")
    for attempt in range(3):
        started = time.time()
        try:
            r = requests.post(url, headers={"apikey": anon, "Authorization": f"Bearer {anon}"},
                              files={"file": (name, data, "audio/mpeg")},
                              data={"model": model, "language": "he", "apiKey": key}, timeout=600)
        except requests.RequestException:
            time.sleep(15)
            continue
        j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.ok:
            return {"model": j.get("model"), "requestedModel": j.get("requestedModel"), "provider": j.get("provider"),
                    "fallbackReason": j.get("fallbackReason"), "text": j.get("text") or "", "usage": j.get("usage"),
                    "seconds": round(time.time() - started, 1),
                    "dollars": round(audio_seconds(name) * TRANSCRIBE_PER_SECOND, 5) if j.get("provider") == "personal" else 0.0}
        time.sleep(15)
    raise RuntimeError(f"פונקציית התמלול נכשלה ({r.status_code}): {str(j)[:160]}")


def run(key: str, plan: list, budget: float) -> None:
    try:
        for model, raw, pattern in plan:
            if not RAW_NAME.match(raw):
                continue
            folder = os.path.join(BASE, raw)
            os.makedirs(folder, exist_ok=True)
            step = f"{model} · {pattern}"
            with LOCK:
                STATE["step"] = step
                STATE["done"].setdefault(step, 0)
            names = sorted(n for n in os.listdir(AUDIO) if n.endswith(".mp3") and re.match(pattern, n)
                           and not os.path.exists(os.path.join(folder, n[:-4] + ".json")))
            for name in names:
                if spend_total() >= budget:
                    raise RuntimeError(f"STOP: הגענו לתקרה ({budget:.2f} דולר שנשארו בתחילת ההרצה)")
                data = open(os.path.join(AUDIO, name), "rb").read()
                try:
                    result = (via_transcribe_function(key, model, name, data) if model == "gemini-3.5-transcribe"
                              else via_google(key, model, data))
                except RuntimeError as error:
                    if str(error).startswith("STOP"):
                        raise
                    with LOCK:
                        STATE["errors"].append([model, name, str(error)[:200]])
                    continue
                with open(os.path.join(folder, name[:-4] + ".json"), "w", encoding="utf-8") as handle:
                    json.dump(result, handle, ensure_ascii=False, indent=1)
                with LOCK:
                    STATE["done"][step] += 1
                    STATE["spent"][model] = round(STATE["spent"].get(model, 0.0) + result.get("dollars", 0.0), 5)
                print(f"נשמר: {raw}/{name} · {result.get('seconds')} שניות · {result.get('dollars')} דולר", flush=True)
    except RuntimeError as error:
        STATE["stopped"] = str(error)
        print(str(error), flush=True)
    finally:
        STATE["running"] = False
        STATE["step"] = None
        print("סיום", json.dumps(STATE["spent"], ensure_ascii=False), flush=True)


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Access-Control-Allow-Origin", "http://localhost:8080")
        self.send_header("Access-Control-Allow-Headers", "content-type")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._send(204, {})

    def do_GET(self):
        if self.path == "/status":
            with LOCK:
                self._send(200, dict(STATE))
            return
        self._send(404, {})

    def do_POST(self):
        if self.path != "/start" or self.client_address[0] != "127.0.0.1":
            self._send(403, {}); return
        if STATE["running"]:
            self._send(409, {"error": "כבר רץ"}); return
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8"))
        key, plan, budget = (body.get("key") or "").strip(), body.get("plan") or [], float(body.get("budget") or 0)
        if not key or not plan or budget <= 0:
            self._send(400, {"error": "חסר מפתח, תוכנית או תקציב"}); return
        STATE.update({"running": True, "stopped": None, "budget": round(budget, 2)})
        threading.Thread(target=run, args=(key, plan, budget), daemon=True).start()
        self._send(200, {"started": True, "budget": budget})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print("מאזין בפתחה 3124 (רק למחשב הזה)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 3124), Handler).serve_forever()
