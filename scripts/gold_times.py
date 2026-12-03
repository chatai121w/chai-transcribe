# -*- coding: utf-8 -*-
"""זמן לכל מילה בשיעורי המבחן, לדף הבדיקה של "הטקסט הנכון".

השיעור נשלח לשרת התמלול המקומי (חינם, בכרטיס המסך) עם המנוע המומלץ, והתשובה כוללת
זמן התחלה וסוף לכל מילה. בדף הבדיקה לחיצה על מילה משמיעה את המקום הזה בהקלטה.

    python scripts/gold_times.py                       כל 11 השיעורים
    python scripts/gold_times.py --lesson general_151849
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
import urllib.request
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LESSONS = os.path.join(ROOT, "benchmark_private", "daf-yomi")
OUT = os.path.join(ROOT, "benchmark_private", "gold", "times")
SERVER = os.environ.get("TRANSCRIBE_URL", "http://127.0.0.1:3000")
MODEL = "lora:night-20261201-1215"


def post_file(path: str, fields: dict) -> dict:
    boundary = uuid.uuid4().hex
    body = io.BytesIO()
    for key, value in fields.items():
        body.write(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode())
    body.write(f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{os.path.basename(path)}\"\r\n"
               f"Content-Type: audio/mpeg\r\n\r\n".encode())
    body.write(open(path, "rb").read())
    body.write(f"\r\n--{boundary}--\r\n".encode())
    request = urllib.request.Request(SERVER + "/transcribe", data=body.getvalue(),
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(request, timeout=3600) as response:
        return json.loads(response.read().decode("utf-8"))


def words_of(result: dict) -> list[dict]:
    """רשימת מילים עם זמנים, מכל צורה שהשרת מחזיר."""
    words = []
    for segment in result.get("segments") or []:
        for word in segment.get("words") or []:
            text = (word.get("word") or word.get("text") or "").strip()
            if text:
                words.append({"w": text, "s": round(float(word.get("start", 0)), 2),
                              "e": round(float(word.get("end", 0)), 2)})
    if not words:
        for word in (result.get("wordTimings") or result.get("words") or []):
            text = (word.get("word") or word.get("text") or "").strip()
            if text:
                words.append({"w": text, "s": round(float(word.get("start", 0)), 2),
                              "e": round(float(word.get("end", 0)), 2)})
    return words


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--lesson")
    args = parser.parse_args()
    os.makedirs(OUT, exist_ok=True)
    names = sorted(f[:-4] for f in os.listdir(LESSONS) if f.endswith(".mp3"))
    if args.lesson:
        names = [args.lesson]
    for name in names:
        target = os.path.join(OUT, name + ".json")
        if os.path.exists(target):
            print(f"{name}: כבר קיים")
            continue
        began = time.time()
        result = post_file(os.path.join(LESSONS, name + ".mp3"), {"language": "he", "model": MODEL})
        words = words_of(result)
        if not words:
            print(f"{name}: לא התקבלו מילים עם זמנים. המפתחות בתשובה: {list(result)}")
            return 2
        json.dump({"lesson": name, "model": MODEL, "run_report": result.get("run_report"), "words": words},
                  io.open(target, "w", encoding="utf-8"), ensure_ascii=False)
        print(f"{name}: {len(words)} מילים, {time.time() - began:.0f} שניות")
    return 0


if __name__ == "__main__":
    sys.exit(main())
