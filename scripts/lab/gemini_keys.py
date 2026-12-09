# -*- coding: utf-8 -*-
"""מאגר מפתחות גוגל חינמיים למרכז הבדיקות (08.12.2026), עם מעבר אוטומטי.

המשתמש ביקש: כמה מפתחות, וכשהמכסה של אחד נגמרת — מיד ממשיכים עם הבא, בלי להיתקע.
  * המפתחות נשמרים בקובץ מוסתר ‎.env.gemini.local‎ (לא בגיט), שורה לכל מפתח: GEMINI_FREE_API_KEY_1=…, _2=…
    (גם השורה הישנה GEMINI_FREE_API_KEY נקראת, כדי שהמפתח שכבר נשמר לא יאבד).
  * מפתח חדש נבדק מול רשימת המודלים של גוגל — בדיקה שאינה צורכת מהמכסה — ורק אז נשמר.
  * מפתח שנגמרה לו המכסה (429) מסומן "נגמר להיום" עד חצות שעון גוגל (קליפורניה; בערך 10:00 בבוקר אצלנו בחורף),
    והסימון נשמר בקובץ, כך שגם אחרי הפעלה מחדש של השרת לא חוזרים אליו לשווא.
  * הדף מציג רק את 4 התווים האחרונים של כל מפתח.

שימו לב (תנאי גוגל): מפתחות מאותו פרויקט חולקים את אותה מכסה — מפתח נוסף עוזר רק אם הוא מפרויקט אחר.
אסור לפתוח חשבונות נוספים רק כדי להכפיל את המכסה החינמית.
"""
from __future__ import annotations

import io
import json
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
KEY_FILE = os.path.join(ROOT, ".env.gemini.local")
EXHAUSTED_FILE = os.path.join(ROOT, "benchmark_private", "gemini-keys-exhausted.json")   # רק 4 תווים אחרונים
_LINE = re.compile(r"^\s*GEMINI_FREE_API_KEY(?:_(\d+))?\s*=\s*(\S+)\s*$")
_LOCK = threading.Lock()


class AllKeysExhausted(RuntimeError):
    """כל המפתחות הגיעו למכסה היומית."""


def keys() -> list[str]:
    out: list[tuple[int, str]] = []
    if os.path.isfile(KEY_FILE):
        for line in io.open(KEY_FILE, encoding="utf-8-sig"):
            m = _LINE.match(line)
            if m:
                out.append((int(m.group(1) or 0), m.group(2)))
    seen, ordered = set(), []
    for _n, k in sorted(out):
        if k not in seen:
            seen.add(k)
            ordered.append(k)
    return ordered


def _tail(k: str) -> str:
    return "…" + k[-4:]


def _pacific_day_end() -> float:
    """סוף היום לפי שעון קליפורניה (UTC-8 בחורף) — אז גוגל מאפס את המכסה החינמית."""
    now = datetime.now(timezone(timedelta(hours=-8)))
    end = (now + timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)
    return end.timestamp()


def _exhausted() -> dict:
    try:
        with io.open(EXHAUSTED_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    now = time.time()
    return {t: until for t, until in data.items() if until > now}


def mark_exhausted(key: str) -> None:
    with _LOCK:
        data = _exhausted()
        data[_tail(key)] = _pacific_day_end()
        os.makedirs(os.path.dirname(EXHAUSTED_FILE), exist_ok=True)
        with io.open(EXHAUSTED_FILE, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)


def available() -> list[str]:
    ex = _exhausted()
    return [k for k in keys() if _tail(k) not in ex]


def status() -> list[dict]:
    ex = _exhausted()
    avail = available()
    return [{"n": i + 1, "masked": _tail(k), "exhausted": _tail(k) in ex,
             "until": time.strftime("%d.%m %H:%M", time.localtime(ex[_tail(k)])) if _tail(k) in ex else None,
             "current": bool(avail) and k == avail[0]} for i, k in enumerate(keys())]


def add_key(body: dict) -> dict:
    """בודק מול גוגל (רשימת המודלים — לא צורכת מכסה) ומוסיף לסוף הרשימה. מפתח שכבר קיים — לא נוסף שוב."""
    import requests
    key = str((body or {}).get("key") or "").strip()
    if len(key) < 20 or any(c.isspace() for c in key):
        raise ValueError("זה לא נראה כמו מפתח של גוגל. העתק את כל המפתח, בלי רווחים")
    current = keys()
    if key in current:
        return {"ok": True, "added": False, "masked": _tail(key), "message": "המפתח הזה כבר שמור", "keys": status()}
    r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", headers={"x-goog-api-key": key},
                     timeout=20)
    if r.status_code in (400, 401, 403):
        raise ValueError("גוגל דחה את המפתח — בדוק שהעתקת אותו במלואו")
    if r.status_code >= 400:
        raise ValueError(f"לא הצלחתי לבדוק את המפתח מול גוגל (שגיאה {r.status_code})")
    allk = current + [key]
    tmp = KEY_FILE + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        for i, k in enumerate(allk, 1):
            fh.write(f"GEMINI_FREE_API_KEY_{i}={k}\n")
    os.replace(tmp, KEY_FILE)
    return {"ok": True, "added": True, "masked": _tail(key), "keys": status()}


def is_quota_error(status_code: int, text: str) -> bool:
    """האם המכסה *היומית* של המפתח נגמרה. הגבלת קצב לדקה אינה סוף המכסה — ראו rate_limit_wait.

    09.12.2026: כל 429 נחשב "נגמר להיום", ושני המפתחות סומנו כגמורים אחרי 7 ו-5 בקשות בלבד,
    כשבפועל גוגל רק ביקשה להאט. גוגל כותבת בתשובה איזו הגבלה נפגעה (PerDay או PerMinute).
    """
    if not (status_code == 429 or "RESOURCE_EXHAUSTED" in (text or "")):
        return False
    return rate_limit_wait(status_code, text) is None


def rate_limit_wait(status_code: int, text: str) -> float | None:
    """כמה שניות לחכות אם זו רק הגבלת קצב לדקה; None אם זו לא הגבלת קצב (או שזו המכסה היומית)."""
    text = text or ""
    if not (status_code == 429 or "RESOURCE_EXHAUSTED" in text):
        return None
    if "PerDay" in text:
        return None
    if "PerMinute" not in text:
        return None                      # לא ברור איזו הגבלה — נוהגים כמו קודם: נגמר להיום
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', text)
    return min(float(m.group(1)) + 2.0, 90.0) if m else 30.0


def call(fn, on_switch=None):
    """מריץ fn(key) עם המפתח הזמין הראשון. אם המכסה שלו נגמרה (fn זורק QuotaHit) — מסמן אותו ועובר מיד לבא.
    כשכל המפתחות נגמרו — AllKeysExhausted."""
    tried = set()
    while True:
        avail = [k for k in available() if k not in tried]
        if not avail:
            raise AllKeysExhausted("המכסה החינמית נגמרה בכל המפתחות להיום. כל מה שכבר נעשה שמור — ממשיכים מחר מאותו מקום.")
        key = avail[0]
        try:
            return fn(key)
        except QuotaHit:
            mark_exhausted(key)
            tried.add(key)
            if on_switch:
                on_switch(_tail(key))


class QuotaHit(RuntimeError):
    """המכסה של המפתח הנוכחי נגמרה — לעבור לבא."""
