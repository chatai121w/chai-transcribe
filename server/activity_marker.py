# -*- coding: utf-8 -*-
"""אות חיים של שרת התמלול — כדי שהשומר האוטומטי יבדיל בין שרת עסוק לשרת תקוע.

מה קרה
------
השומר (scripts/whisper-watchdog.ps1) בודק את השרת בפנייה ל-‎/health‎. ב-01.12.2026
השרת טען מנוע גדול בזמן שתהליך אחר העמיס על הדיסק, לא ענה לשלוש בדיקות ברצף,
והשומר הפעיל אותו מחדש באמצע תמלול. העבודה אבדה. אותו דבר קרה ב-27 עד 29.11.

בשחזור התברר שהשרת כן עונה בזמן טעינת מנוע ובזמן החלפת מנוע (מאות בדיקות,
כולן מתחת לשנייה). כלומר בדיקה שלא נענתה אינה מוכיחה שהשרת תקוע — רק שהמחשב
היה עמוס מדי באותו רגע. לכן השרת נותן סימן נוסף, שאינו תלוי ברשת:

קובץ קטן שנכתב מחדש כל כמה שניות, ובו מספר התהליך, השעה, והאם השרת באמצע
עבודה (תמלול או טעינת מנוע). שרת שתקוע באמת מפסיק לכתוב אותו. שרת עסוק ממשיך.
"""
from __future__ import annotations

import contextlib
import json
import os
import threading
import time

BEAT_SECONDS = 5.0
MARKER_DIR_ENV = "WHISPER_ACTIVITY_DIR"

_loading_lock = threading.Lock()
_loading_now: list[str] = []


def marker_path(port: int, environ=None, default_dir: str | None = None) -> str:
    """איפה נכתב אות החיים: בתיקיית היומנים, קובץ נפרד לכל שער.

    השומר קובע את התיקייה במשתנה סביבה כשהוא מפעיל את השרת, כדי ששניהם יסתכלו
    על אותו קובץ גם כשהיומנים נמצאים במקום אחר (בבדיקות, למשל).
    """
    environ = os.environ if environ is None else environ
    folder = environ.get(MARKER_DIR_ENV) or default_dir or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs")
    return os.path.join(folder, f"whisper-activity-{int(port)}.json")


@contextlib.contextmanager
def loading(what: str):
    """מסמן שמנוע נטען עכשיו. טעינה יכולה להימשך דקות כשהדיסק או כרטיס המסך עמוסים."""
    with _loading_lock:
        _loading_now.append(what)
    try:
        yield
    finally:
        with _loading_lock:
            with contextlib.suppress(ValueError):
                _loading_now.remove(what)


def loading_now() -> list[str]:
    with _loading_lock:
        return list(_loading_now)


def describe(transcribing: bool, loading_models: list[str]) -> tuple[bool, str]:
    """האם השרת באמצע עבודה, ובמה. זה מה שהשומר רושם ביומן כשהוא מחליט לא להרוג."""
    parts = []
    if transcribing:
        parts.append("transcribing")
    if loading_models:
        parts.append("loading " + ", ".join(loading_models))
    return bool(parts), "; ".join(parts)


def write_beat(path: str, busy: bool, what: str, now: float, pid: int) -> bool:
    """כותב את אות החיים בבת אחת (קובץ זמני והחלפה), כדי שהשומר לא יקרא קובץ חצי כתוב.

    כישלון בכתיבה לעולם אינו מפיל את השרת: אות חיים חסר רק מחזיר את השומר
    להתנהגות הקודמת שלו.
    """
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temporary = f"{path}.{pid}.tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump({"pid": pid, "beat": now, "busy": busy, "what": what}, handle)
        os.replace(temporary, path)
        return True
    except OSError:
        return False


def start_beating(path: str, read_state, interval: float = BEAT_SECONDS) -> threading.Thread:
    """מפעיל ברקע את כתיבת אות החיים. read_state מחזיר (עסוק, במה)."""
    def run():
        pid = os.getpid()
        while True:
            try:
                busy, what = read_state()
            except Exception:
                busy, what = False, ""
            write_beat(path, busy, what, time.time(), pid)
            time.sleep(interval)

    thread = threading.Thread(target=run, name="activity-beat", daemon=True)
    thread.start()
    return thread
