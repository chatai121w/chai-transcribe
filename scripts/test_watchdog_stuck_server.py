# -*- coding: utf-8 -*-
"""בדיקה אמיתית של שומר השרת מול שרת שתקוע בהפעלה.

מה שקרה ב-29.11.2026: השרת נתקע בהפעלה (דיסק חיצוני שהפסיק להגיב), תפס את השער
ולא ענה. השומר הסיק ש"תוכנה אחרת" תופסת את השער, עבר לשער הבא והפעיל עותק נוסף —
16 פעמים, עד שהמחשב נחנק.

הבדיקה מריצה את השומר האמיתי מול שרת דמה שעושה בדיוק את זה: תופס שער ולעולם לא
עונה. היא רצה בטווח שערים נפרד (3950 עד 3957) ועם תיקיית יומנים זמנית, כך שהשרת
האמיתי והיומנים שלו אינם מושפעים. לאורך כדקה היא דוגמת כמה עותקים חיים ובאילו
שערים, ובסוף סוגרת הכול.

הדרישה: לעולם לא יותר מעותק אחד חי, ותמיד באותו שער.

הבדיקה לוקחת כדקה ופותחת חלון פקודות, ולכן אינה חלק מהריצה הרגילה:
    RUN_WATCHDOG_TEST=1 python -m pytest scripts/test_watchdog_stuck_server.py
או ישירות, עם פירוט:
    python scripts/test_watchdog_stuck_server.py [נתיב לקובץ השומר]
"""
from __future__ import annotations

import io
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WATCHDOG = os.path.join(HERE, "whisper-watchdog.ps1")
FIRST_PORT, LAST_PORT = 3950, 3957

# שרת דמה: תופס את השער ולא עונה לעולם. השם מכיל transcribe_server כדי שהשומר יזהה
# אותו כמו את השרת האמיתי. הוא רושם את מספר התהליך שלו כדי שהבדיקה תוכל לסגור אותו.
STUCK_SERVER = '''
import os, socket, sys, time
port = int(sys.argv[sys.argv.index("--port") + 1])
folder = os.path.dirname(os.path.abspath(__file__))
open(os.path.join(folder, "pid-%d-%d.txt" % (port, os.getpid())), "w").close()
s = socket.socket()
s.bind(("0.0.0.0", port))
s.listen(50)
time.sleep(3600)
'''


def listening_ports() -> list[int]:
    found = []
    for port in range(FIRST_PORT, LAST_PORT + 1):
        probe = socket.socket()
        probe.settimeout(0.3)
        try:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                found.append(port)
        finally:
            probe.close()
    return found


def kill(pid: int) -> None:
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)


def run_watchdog(watchdog_path: str = WATCHDOG, seconds: int = 55) -> dict:
    folder = tempfile.mkdtemp(prefix="watchdog-test-")
    stuck = os.path.join(folder, "stuck_transcribe_server.py")
    with io.open(stuck, "w", encoding="utf-8") as handle:
        handle.write(STUCK_SERVER)
    command = ["pwsh", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", watchdog_path,
               "-Port", str(FIRST_PORT), "-ScanFrom", str(FIRST_PORT), "-ScanTo", str(LAST_PORT),
               "-IntervalSeconds", "3", "-StartupGraceSeconds", "6", "-FailuresBeforeRestart", "2",
               "-HealthTimeoutSeconds", "1", "-ServerScript", stuck, "-LogDir", folder]
    watchdog = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    samples: list[list[int]] = []
    try:
        began = time.time()
        while time.time() - began < seconds:
            samples.append(listening_ports())
            time.sleep(2)
    finally:
        kill(watchdog.pid)
        for name in os.listdir(folder):
            if name.startswith("pid-"):
                kill(int(name[:-4].split("-")[2]))
        time.sleep(1)
    log_path = os.path.join(folder, "watchdog.log")
    log = io.open(log_path, encoding="utf-8-sig").read() if os.path.exists(log_path) else ""
    started = sum(1 for name in os.listdir(folder) if name.startswith("pid-"))
    shutil.rmtree(folder, ignore_errors=True)
    used = sorted({port for sample in samples for port in sample})
    return {"max_copies_alive": max((len(sample) for sample in samples), default=0), "ports_used": used,
            "copies_started": started, "left_listening": listening_ports(), "log": log}


def test_a_stuck_server_never_leads_to_more_than_one_copy():
    import pytest
    if os.environ.get("RUN_WATCHDOG_TEST") != "1":
        pytest.skip("בדיקה של כדקה שפותחת חלון פקודות; להריץ עם RUN_WATCHDOG_TEST=1")
    result = run_watchdog()
    assert result["copies_started"] >= 1, "השומר לא הפעיל אף עותק — הבדיקה לא בדקה כלום"
    assert result["max_copies_alive"] == 1, result
    assert result["ports_used"] == [FIRST_PORT], result
    assert result["left_listening"] == [], "הבדיקה השאירה עותק דמה פתוח"


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    outcome = run_watchdog(sys.argv[1] if len(sys.argv) > 1 else WATCHDOG)
    print(f"עותקים שהופעלו במהלך הבדיקה: {outcome['copies_started']}")
    print(f"הכי הרבה עותקים חיים באותו רגע: {outcome['max_copies_alive']}")
    print(f"שערים שנתפסו: {outcome['ports_used']}")
    print(f"נשארו פתוחים בסוף: {outcome['left_listening']}")
    print("--- יומן השומר בבדיקה:")
    print(outcome["log"].strip())
    ok = outcome["max_copies_alive"] == 1 and outcome["ports_used"] == [FIRST_PORT] and outcome["copies_started"] >= 1
    print("תוצאה:", "עבר — עותק אחד בלבד, באותו שער" if ok else "נכשל — השומר הערים עותקים או החליף שערים")
    sys.exit(0 if ok else 1)
