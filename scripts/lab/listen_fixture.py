# -*- coding: utf-8 -*-
"""תיקיית בדיקה קטנה ומלאכותית לדף השמיעה — בשביל בדיקות הדפדפן האוטומטיות (e2e-listen).

אין בה שום חומר אמיתי: 240 מילים מומצאות (שתי דקות, חצי שנייה למילה), שני "מנועים" עם זמנים ונוסח "מתוקן",
ושישה מקומות חלוקים במקומות ידועים — שלושה בדקה הראשונה ושלושה בשנייה. ההקלטה היא שקט.
כל הרצה בונה את התיקייה מחדש ומוחקת את ההכרעות שלה, כך שכל בדיקה מתחילה נקי.

    python scripts/lab/listen_fixture.py            # בונה את benchmark_private/auto-test-listen
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(HERE, "scripts"))
import listen_compare as lc  # noqa: E402

NAME = "auto-test-listen"
FOLDER = os.path.join(HERE, "benchmark_private", NAME)
LETTERS = "אבגדהזחטכלמנסעפצקרשת"
SECONDS_PER_WORD = 0.5
# מקום במילים ← (מה כתב מנוע א, מה כתב מנוע ב). הנוסח המתוקן כותב את המילה המקורית.
DIFFS = {10: ("שגויא", None), 30: (None, "שגויב"), 55: ("טעותא", "טעותב"),
         130: ("שגויג", None), 170: (None, "שגויד"), 200: ("טעותג", "טעותד")}


def words() -> list[str]:
    out, seen = [], set()
    i = 0
    while len(out) < 240:
        w = LETTERS[i % 20] + LETTERS[(i * 7 + 3) % 20] + LETTERS[(i // 20 + i * 3) % 20] + LETTERS[(i * 11 + 5) % 20]
        i += 1
        if w not in seen:
            seen.add(w)
            out.append(w)
    return out


def silent_mp3(path: str, seconds: float) -> None:
    """קובץ שמע שקט, בלי תוכנה חיצונית (10.12.2026: תוכנת השמע נתקעה במחשב ולא נעצרה, והבדיקות נתקעו איתה).
    מסגרות של קידוד שמע רגיל בקצב קבוע (44.1 אלף דגימות בשנייה, ערוץ אחד), שכל התוכן שלהן אפסים = שקט.
    קצב קבוע: הדפדפן יודע לקפוץ לכל נקודה, כמו בקובץ שנוצר קודם."""
    frame = bytes([0xFF, 0xFB, 0x10, 0xC0]) + bytes(100)                 # 104 בתים, 1152 דגימות כל מסגרת
    count = -(-int(seconds * 44100) // 1152)
    with open(path, "wb") as fh:
        fh.write(frame * count)


def build() -> str:
    if os.path.isdir(FOLDER):
        shutil.rmtree(FOLDER)
    os.makedirs(FOLDER)
    base = words()
    engines = {"מנוע-א": [DIFFS[i][0] or w if i in DIFFS else w for i, w in enumerate(base)],
               "מנוע-ב": [DIFFS[i][1] or w if i in DIFFS else w for i, w in enumerate(base)]}
    for name, ws in engines.items():
        timings = [{"word": w, "start": round(i * SECONDS_PER_WORD, 2), "end": round(i * SECONDS_PER_WORD + 0.4, 2)} for i, w in enumerate(ws)]
        with io.open(os.path.join(FOLDER, name + ".json"), "w", encoding="utf-8") as fh:
            json.dump({"wordTimings": timings, "model": "בדיקה", "duration": 120}, fh, ensure_ascii=False)
    with io.open(os.path.join(FOLDER, "מתוקן.txt"), "w", encoding="utf-8") as fh:
        fh.write(" ".join(base))
    silent_mp3(os.path.join(FOLDER, "audio.mp3"), 122)
    lc.build(FOLDER, "מנוע-א", "audio.mp3", 1e9)
    return FOLDER


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    folder = build()
    data = json.load(io.open(os.path.join(folder, "השוואה.json"), encoding="utf-8"))
    print(f"נבנה: {folder} · {len(data['spots'])} מקומות · בסיס: {data['base']}")
