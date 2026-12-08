# -*- coding: utf-8 -*-
"""דף מעבדת ההנחיות במחשב הזה בלבד (08.12.2026).

הדף מציג את ההנחיה של תיקון קלוד (המקורית ותרגום לעברית), מאפשר להוסיף או לערוך הנחיות, להריץ את
התיקון על שיעור הרב זילברמן, ולהשוות כל גרסה לשיא של כל הזמנים — עם הרעש.

אין כאן מפתחות: הפנייה לקלוד עוברת דרך שרת התמלול המקומי (פתחה 3000), שמחזיק את המפתח.
מאזין רק ל-127.0.0.1, דוחה פניות שלא מהמחשב הזה או מדף אחר, ומגביל את גודל הבקשה.

    .venv/Scripts/python.exe scripts/prompt_lab_server.py        (פתחה 3126)
"""
from __future__ import annotations

import io
import json
import os
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import prompt_lab as lab  # noqa: E402
import record_judge  # noqa: E402

PORT = 3126
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
ORIGINS = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}
MAX_BODY = 300_000
PAGE = os.path.join(HERE, "prompt_lab_page.html")

JOB = {"running": False, "phase": "", "step": 0, "total": 0, "started": None, "results": [], "error": None,
       "lesson": None, "finished": None, "label": None}
LOCK = threading.Lock()
_ENGINE_ALONE: dict | None = None
_ENGINE_STAMP = object()


def engine_alone() -> dict:
    """המנוע לבד (מאומן-שני עד 34 דקות), באותה ספירה בדיוק — ונספר מחדש כשהסרגל משתנה."""
    global _ENGINE_ALONE, _ENGINE_STAMP
    stamp = lab.ruler_stamp()
    if _ENGINE_ALONE is None or stamp != _ENGINE_STAMP:
        _ENGINE_STAMP = stamp
        from listen_compare import load_versions
        import relisten_rerun as rr
        words = load_versions(lab.OLD_DIR, lab.UNTIL)[0][lab.DEFAULT_BASE]
        errors, known = rr.score_known(lab.reference(), rr.words_norm(words))
        _ENGINE_ALONE = {"errors": errors, "known": known, "correct": known - errors,
                         "percent": round(100.0 * (known - errors) / known, 2)}
    return _ENGINE_ALONE


def run_row(r: dict) -> dict:
    m = r["meta"]
    return {"id": r["id"], "label": m.get("label") or r["id"], "imported": bool(m.get("imported")),
            "note": m.get("note") or "", "stamp": m.get("stamp") or r["id"][:15], "start": m.get("start") or "original",
            "additions": (m.get("additions") or "")[:300], "full_edit": bool(m.get("full_edit")),
            "pair": bool(m.get("pair")), "dollars": m.get("dollars"), "model": m.get("model"), "until": m.get("until"),
            "percent": r["score"]["percent"], "correct": r["score"]["correct"], "known": r["score"]["known"],
            "errors": r["score"]["errors"], "verdict": r.get("verdict"), "delta": r.get("delta"),
            "noise": r.get("noise"), "is_record": bool(r.get("is_record"))}


def state() -> dict:
    runs = lab.list_runs()
    record = lab.record_run(runs)
    rows = sorted((run_row(r) for r in runs), key=lambda x: (-x["correct"], x["id"]))
    second = next((x for x in rows if x["label"] == lab.PAST_RUNS[1]["label"]), None)
    rec = record["score"] if record else None
    other = second["correct"] if second else (rec["correct"] if rec else 0)
    judge_noise = round(record_judge.noise_in_words(rec["correct"], other, rec["known"])) if rec else None
    with LOCK:
        job = json.loads(json.dumps(JOB, ensure_ascii=False, default=str))
    return {
        "record": dict(rec, id=record["id"], label=record["meta"].get("label")) if rec else None,
        "second": second, "engine": engine_alone(), "measured_noise": lab.MEASURED_NOISE, "judge_noise": judge_noise,
        "original": lab.original_prompt(), "hebrew": lab.hebrew_prompt(), "additions_header": lab.ADDITIONS_HEADER,
        "runs": rows, "cost": lab.cost_estimate(), "spent_today": lab.spent_today(), "cap": lab.DAILY_CAP,
        "model": lab.DEFAULT_MODEL, "job": job,
    }


def run_job(prompt: str, times: int, label: str, extra: dict, raised_cap, hypothesis: str, change: str) -> None:
    results = []
    try:
        for n in range(times):
            with LOCK:
                JOB.update(step=n + 1, phase=f"הרצה {n + 1} מתוך {times}: קלוד מתקן את השיעור (בדרך כלל פחות מדקה)")
            r = lab.run_variant(prompt, label=label + (f"-{n + 1}" if times == 2 else ""), raised_cap=raised_cap,
                                extra_meta=dict(extra, pair=times == 2))
            results.append(r)
            with LOCK:
                JOB["results"].append({"id": r["id"], "percent": r["score"]["percent"], "errors": r["score"]["errors"],
                                       "correct": r["score"]["correct"], "known": r["score"]["known"],
                                       "dollars": r["meta"].get("dollars"), "sentence": r["sentence"],
                                       "verdict": r["judgement"]["verdict"]})
        with LOCK:
            JOB["phase"] = "רושם ביומן הלקחים"
        code, out = lab.log_lesson(results, hypothesis, change)
        with LOCK:
            JOB["lesson"] = "נרשם ביומן הלקחים" if code == 0 else "הרישום ביומן הלקחים נכשל: " + out[-300:]
    except lab.SpendingRefused as error:
        with LOCK:
            JOB["error"] = str(error)
    except Exception as error:  # noqa: BLE001 — כל תקלה מוצגת בדף
        traceback.print_exc()
        with LOCK:
            JOB["error"] = f"ההרצה נכשלה: {str(error)[:400]}"
        if results:
            try:
                lab.log_lesson(results, hypothesis, change)
            except Exception:  # noqa: BLE001
                pass
    finally:
        with LOCK:
            JOB.update(running=False, finished=time.strftime("%H:%M:%S"),
                       phase="הסתיים" if not JOB.get("error") else "נעצר")


class Handler(BaseHTTPRequestHandler):
    server_version = "prompt-lab"

    def _send(self, code: int, payload, kind: str = "application/json; charset=utf-8"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                    "script-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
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
            self._send(200, io.open(PAGE, encoding="utf-8").read().encode("utf-8"), "text/html; charset=utf-8"); return
        if url.path == "/api/state":
            self._send(200, state()); return
        if url.path == "/api/status":
            with LOCK:
                self._send(200, dict(JOB)); return
        if url.path == "/api/run":
            q = parse_qs(url.query)
            run_id, what = (q.get("id") or [""])[0], (q.get("what") or [""])[0]
            runs = {r["id"]: r for r in lab.list_runs()}
            if run_id not in runs or what not in ("prompt", "output", "spots"):
                self._send(404, {"error": "לא נמצא"}); return
            folder = runs[run_id]["folder"]
            if what == "spots":
                record = lab.record_run(list(runs.values()))
                record_text = io.open(os.path.join(record["folder"], "output.txt"), encoding="utf-8").read()
                text = io.open(os.path.join(folder, "output.txt"), encoding="utf-8").read()
                self._send(200, dict(lab.spots(text, record_text), record_id=record["id"], same=run_id == record["id"])); return
            name = "prompt.txt" if what == "prompt" else "output.txt"
            self._send(200, {"text": io.open(os.path.join(folder, name), encoding="utf-8").read()}); return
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
        except ValueError:
            self._send(400, {"error": "בקשה לא תקינה"}); return
        start = "hebrew" if body.get("start") == "hebrew" else "original"
        additions = str(body.get("additions") or "")[:20000]
        full = body.get("full_prompt")
        full = str(full)[:100000] if isinstance(full, str) and full.strip() else None
        change = lab.describe_change(start, additions, bool(full))
        if self.path == "/api/check-before":
            code, report = lab.check_before(change)
            self._send(200, {"code": code, "report": report, "description": change}); return
        if self.path != "/api/run":
            self._send(404, {"error": "לא נמצא"}); return
        with LOCK:
            if JOB["running"]:
                self._send(409, {"error": "הרצה אחרת כבר פועלת"}); return
        times = 2 if body.get("twice") else 1
        raised = body.get("raised_cap")
        try:
            raised = float(raised) if raised not in (None, "", False) else None
        except (TypeError, ValueError):
            self._send(400, {"error": "התקרה המוגדלת אינה מספר"}); return
        if raised is not None and not (0 < raised <= 50):
            self._send(400, {"error": "התקרה המוגדלת צריכה להיות בין 0 ל-50 דולר"}); return
        try:
            spend = lab.check_spending(times, raised)
        except lab.SpendingRefused as error:
            self._send(402, {"error": str(error)}); return
        code, report = lab.check_before(change)
        if code == 1 and not body.get("confirm_similar"):
            self._send(409, {"error": "ניסיון דומה כבר נפסל ביומן הלקחים. קרא את הבדיקה ואשר אם יש סיבה חדשה.",
                             "report": report, "similar": True}); return
        prompt = lab.build_prompt(start, additions, full)
        label = lab.safe_label(str(body.get("label") or ""))
        extra = {"start": start, "additions": additions, "full_edit": bool(full),
                 "hypothesis": str(body.get("hypothesis") or "")[:1000]}
        with LOCK:
            JOB.update(running=True, phase="מתחיל", step=0, total=times, started=time.strftime("%H:%M:%S"),
                       started_at=time.time(), results=[], error=None, lesson=None, finished=None, label=label)
        threading.Thread(target=run_job, args=(prompt, times, label, extra, raised, extra["hypothesis"], change),
                         daemon=True).start()
        self._send(200, {"started": True, "spend": spend})

    def log_message(self, *args):
        pass


def main() -> None:
    os.makedirs(lab.RUNS, exist_ok=True)
    print(f"מעבדת ההנחיות: http://127.0.0.1:{PORT}/  (רק למחשב הזה)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
