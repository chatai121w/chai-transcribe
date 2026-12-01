# -*- coding: utf-8 -*-
"""בדיקה אמיתית של שומר השרת מול שרת שעסוק ואינו עונה.

מה שקרה ב-01.12.2026 (וגם ב-27 עד 29.11): השרת היה באמצע עבודה כשהמחשב היה עמוס,
לא ענה לכמה בדיקות דופק ברצף, והשומר הפעיל אותו מחדש — באמצע תמלול. העבודה אבדה.

הבדיקה מריצה את השומר האמיתי מול ארבעה שרתי דמה. כל אחד עונה תחילה כרגיל (כדי
שהשומר יראה אותו בריא), ואז מפסיק לענות:

    עובד-ומדווח   ממשיך לכתוב אות חיים שאומר "באמצע תמלול".     אסור להרוג.
    עובד-בשקט     אינו כותב אות חיים, אבל צורך זמן מעבד.         אסור להרוג.
    דומם          אינו כותב דבר ואינו צורך מעבד — תקוע באמת.      חייבים להפעיל מחדש.
    חי-ובטל       כותב אות חיים שאומר "אין עבודה", ואינו עונה.     חייבים להפעיל מחדש.
    עובד-בלי-סוף   מדווח על עבודה, אבל עבר את תקרת הסבלנות.        חייבים להפעיל מחדש.

שלושת האחרונים מוודאים שהתיקון לא הפך את השומר לחסר שיניים: שרת תקוע עדיין מופעל מחדש.

כל שרת דמה רץ בטווח שערים משלו ועם תיקיית יומנים זמנית, כך שהשרת האמיתי אינו
מושפע. הבדיקה לוקחת כדקה ופותחת חלונות פקודות, ולכן אינה חלק מהריצה הרגילה:
    RUN_WATCHDOG_TEST=1 python -m pytest scripts/test_watchdog_busy_server.py
או ישירות, עם פירוט:
    python scripts/test_watchdog_busy_server.py [נתיב לקובץ השומר]
"""
from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WATCHDOG = os.path.join(HERE, "whisper-watchdog.ps1")
SERVER_DIR = os.path.join(os.path.dirname(HERE), "server")
ANSWER_SECONDS = 14            # כמה זמן שרת הדמה עונה לפני שהוא משתתק
RUN_SECONDS = 70

# שרת הדמה. השם מכיל transcribe_server כדי שהשומר יזהה אותו כמו את השרת האמיתי. את
# אות החיים הוא כותב בעזרת הקוד האמיתי של השרת, כדי שהבדיקה תבדוק גם שהשומר קורא
# את מה שהשרת באמת כותב.
FAKE_SERVER = '''
import json, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
port = int(sys.argv[sys.argv.index("--port") + 1])
mode, answer_seconds = os.environ["FAKE_MODE"], float(os.environ["FAKE_ANSWER_SECONDS"])
sys.path.insert(0, os.environ["REAL_SERVER_DIR"])
import activity_marker
folder = os.path.dirname(os.path.abspath(__file__))
open(os.path.join(folder, "pid-%d-%d.txt" % (port, os.getpid())), "w").close()
began = time.time()

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if time.time() - began > answer_seconds:
            time.sleep(3600)                      # מחזיק את הבקשה ולא עונה
        body = json.dumps({"status": "ok"}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *args):
        pass

import socket
class V6(ThreadingHTTPServer):
    address_family = socket.AF_INET6
# מקשיב בשתי הכתובות כמו השרת האמיתי. השומר פונה ל-localhost, שמנסה קודם את ‎::1‎;
# שרת שמקשיב רק ב-IPv4 נראה לו כבוי.
threading.Thread(target=ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever, daemon=True).start()
threading.Thread(target=V6(("::1", port), Handler).serve_forever, daemon=True).start()
if mode in ("working-and-reporting", "alive-and-idle", "working-past-the-limit"):
    busy = mode != "alive-and-idle"
    activity_marker.start_beating(activity_marker.marker_path(port),
                                  lambda: activity_marker.describe(busy, []), interval=1.0)
while True:
    if mode == "working-quietly" and time.time() - began > answer_seconds:
        sum(i * i for i in range(200000))         # עבודה אמיתית של המעבד
    else:
        time.sleep(0.2)
'''

MODES = {                      # שם ← (השער הראשון בטווח, האם השומר אמור להשאיר אותו בחיים)
    "working-and-reporting": (3960, True),
    "working-quietly": (3964, True),
    "silent": (3968, False),
    "alive-and-idle": (3972, False),
    "working-past-the-limit": (3976, False),
}
# תקרת הסבלנות לשרת שמראה סימני עבודה, בדקות. במצב האחרון היא קצרה מאוד, כדי לבדוק
# שגם שרת ש"עובד" בלי סוף מופעל מחדש בסופו של דבר.
BUSY_LIMIT_MINUTES = {"working-past-the-limit": "0.25"}


def kill(pid: int) -> None:
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)


def run_mode(mode: str, watchdog_path: str = WATCHDOG, seconds: int = RUN_SECONDS) -> dict:
    first_port, _ = MODES[mode]
    folder = tempfile.mkdtemp(prefix=f"watchdog-busy-{mode}-")
    fake = os.path.join(folder, "fake_transcribe_server.py")
    with io.open(fake, "w", encoding="utf-8") as handle:
        handle.write(FAKE_SERVER)
    command = ["pwsh", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", watchdog_path,
               "-Port", str(first_port), "-ScanFrom", str(first_port), "-ScanTo", str(first_port + 3),
               "-IntervalSeconds", "3", "-StartupGraceSeconds", "25", "-FailuresBeforeRestart", "2",
               "-HealthTimeoutSeconds", "1", "-ServerScript", fake, "-LogDir", folder,
               "-MaxBusyMinutes", BUSY_LIMIT_MINUTES.get(mode, "30")]
    env = {**os.environ, "FAKE_MODE": mode, "FAKE_ANSWER_SECONDS": str(ANSWER_SECONDS), "REAL_SERVER_DIR": SERVER_DIR}
    watchdog = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    try:
        time.sleep(seconds)
    finally:
        kill(watchdog.pid)
        copies = [name for name in os.listdir(folder) if name.startswith("pid-")]
        for name in copies:
            kill(int(name[:-4].split("-")[2]))
        time.sleep(1)
    log_path = os.path.join(folder, "watchdog.log")
    log = io.open(log_path, encoding="utf-8-sig").read() if os.path.exists(log_path) else ""
    shutil.rmtree(folder, ignore_errors=True)
    return {"mode": mode, "copies_started": len(copies), "log": log}


def run_all(watchdog_path: str = WATCHDOG) -> dict[str, dict]:
    """מריץ את כל המצבים במקביל (כל אחד בטווח שערים משלו), כדי שהבדיקה תארך דקה ולא חמש."""
    results: dict[str, dict] = {}
    threads = [threading.Thread(target=lambda m=mode: results.__setitem__(m, run_mode(m, watchdog_path)))
               for mode in MODES]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def judge(results: dict[str, dict]) -> list[str]:
    """רשימת הכשלים. ריקה פירושה שהשומר נהג נכון בכל ארבעת המצבים."""
    failures = []
    for mode, (_, must_survive) in MODES.items():
        result = results[mode]
        if result["copies_started"] < 1:
            failures.append(f"{mode}: השומר לא הפעיל אף עותק — הבדיקה לא בדקה כלום")
        elif "Server is healthy again" not in result["log"]:
            failures.append(f"{mode}: שרת הדמה לא נראה בריא לפני שהשתתק — הבדיקה לא בדקה כלום")
        elif must_survive and result["copies_started"] != 1:
            failures.append(f"{mode}: שרת עסוק הופעל מחדש ({result['copies_started']} עותקים) — עבודה הייתה אובדת")
        elif not must_survive and result["copies_started"] < 2:
            failures.append(f"{mode}: שרת תקוע לא הופעל מחדש")
    return failures


def test_a_busy_server_is_left_alone_and_a_stuck_one_is_still_restarted():
    import pytest
    if os.environ.get("RUN_WATCHDOG_TEST") != "1":
        pytest.skip("בדיקה של כדקה שפותחת חלונות פקודות; להריץ עם RUN_WATCHDOG_TEST=1")
    results = run_all()
    assert judge(results) == [], {mode: result["log"][-600:] for mode, result in results.items()}


def test_the_verdict_catches_each_way_the_watchdog_can_be_wrong():
    healthy = "x Server is healthy again x"
    good = {"working-and-reporting": {"copies_started": 1, "log": healthy},
            "working-quietly": {"copies_started": 1, "log": healthy},
            "silent": {"copies_started": 2, "log": healthy},
            "alive-and-idle": {"copies_started": 3, "log": healthy},
            "working-past-the-limit": {"copies_started": 2, "log": healthy}}
    assert judge(good) == []
    killed_busy = {**good, "working-and-reporting": {"copies_started": 2, "log": healthy}}
    assert any("עבודה הייתה אובדת" in line for line in judge(killed_busy))
    toothless = {**good, "silent": {"copies_started": 1, "log": healthy}}
    assert any("לא הופעל מחדש" in line for line in judge(toothless))
    never_healthy = {**good, "working-quietly": {"copies_started": 1, "log": "nothing"}}
    assert any("לא בדקה כלום" in line for line in judge(never_healthy))
    endless = {**good, "working-past-the-limit": {"copies_started": 1, "log": healthy}}
    assert any("לא הופעל מחדש" in line for line in judge(endless))


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    outcome = run_all(sys.argv[1] if len(sys.argv) > 1 else WATCHDOG)
    for mode, (_, must_survive) in MODES.items():
        expected = "אסור להרוג" if must_survive else "חייבים להפעיל מחדש"
        print(f"{mode} ({expected}): הופעלו {outcome[mode]['copies_started']} עותקים")
        for line in outcome[mode]["log"].strip().splitlines():
            print("      " + line[20:150])
    problems = judge(outcome)
    for line in problems:
        print("כשל:", line)
    print("תוצאה:", "עבר — שרת עסוק נשאר בחיים, ושרת תקוע הופעל מחדש" if not problems else "נכשל")
    sys.exit(0 if not problems else 1)
