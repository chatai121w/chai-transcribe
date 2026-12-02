# -*- coding: utf-8 -*-
"""מדידת התמלול הרגיל **דרך השרת** על קטעי המבחן המאומתים.

למה צריך את זה בנוסף ל-regression_check.py: הכלי ההוא טוען את מנוע התמלול
ישירות, ולכן אינו רואה שום דבר שהשרת עושה סביבו — הגדרות ברירת מחדל, רמזים,
השלמת דיבור חסר. שינוי בשרת יכול לשבור את התמלול בלי שהכלי ההוא ירגיש.

הכלי הזה שולח כל קטע לשרת בדיוק כמו שהאתר שולח, שומר את הטקסט שחזר, ומשווה
מדידה מול מדידה **קטע אחר קטע**: כל קטע שהטקסט שלו השתנה מוצג.

שימוש:
    python scripts/server_transcribe_check.py --save לפני
    python scripts/server_transcribe_check.py --save אחרי --compare לפני
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys
import time

import requests

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from regression_check import AUDIO_DIR, BENCH_DIR, count_correct, normalise, wilson  # noqa: E402

OUT_DIR = os.path.join(HERE, "benchmark_private", "server-checks")
SERVER = os.environ.get("WHISPER_SERVER_URL", "http://127.0.0.1:3000")
PINNED_MODEL = "ivrit-ai/whisper-large-v3-ct2"
PINNED_COMPUTE_TYPE = "float16"


def transcribe(audio_path: str, fields: dict[str, str]) -> dict:
    with open(audio_path, "rb") as handle:
        response = requests.post(f"{SERVER}/transcribe-stream", files={"file": (os.path.basename(audio_path), handle)},
                                 data=fields, stream=True, timeout=1800)
    response.raise_for_status()
    final = None
    for raw in response.iter_lines(decode_unicode=True):
        if raw and raw.startswith("data: "):
            try:
                event = json.loads(raw[6:])
            except ValueError:
                continue
            if event.get("type") == "done":
                final = event
            elif event.get("type") == "error":
                raise RuntimeError(event.get("error"))
    if final is None:
        raise RuntimeError("השרת לא החזיר תוצאה")
    return final


def run_status(result: dict) -> str:
    """תקין, איטי, מוחלש או לא ידוע (שרת או מדידה מלפני 02.12.2026)."""
    return str((result.get("run_report") or {}).get("status") or "unknown")


def weakened(rows: list[dict], key: str = "name") -> list[str]:
    """שמות הקטעים שהשרת דיווח שרצו מוחלשים. עומס שרק מאט אינו נספר."""
    return [str(row.get(key)) for row in rows if run_status(row) == "affected"]


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", required=True, help="שם המדידה")
    parser.add_argument("--compare", help="שם של מדידה קודמת להשוואה קטע אחר קטע")
    parser.add_argument("--field", action="append", default=[], help="שדה נוסף לבקשה, בצורת שם=ערך")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    # המנוע ודיוק החישוב נקבעים במפורש. בלי זה השרת בוחר לפי מה שהיה טעון אצלו
    # קודם, ושתי מדידות "זהות" רצות על מנועים שונים (קרה: 22 מתוך 30 קטעים השתנו
    # אחרי הפעלה מחדש של השרת, בלי שום שינוי בקוד שנמדד).
    fields = {"language": "he", "model": PINNED_MODEL, "compute_type": PINNED_COMPUTE_TYPE}
    for item in args.field:
        key, _, value = item.partition("=")
        fields[key] = value

    clips = sorted(glob.glob(os.path.join(BENCH_DIR, "*.json")))
    if args.limit:
        clips = clips[:args.limit]
    if not clips:
        print("אין קטעי בדיקה")
        return 2

    os.makedirs(OUT_DIR, exist_ok=True)
    started = time.time()
    rows, correct, total = [], 0, 0
    for path in clips:
        meta = json.load(io.open(path, encoding="utf-8"))
        audio = os.path.join(AUDIO_DIR, meta["audio"])
        if not os.path.exists(audio):
            continue
        result = transcribe(audio, fields)
        reference = normalise(meta["text"])
        hits = count_correct(reference, normalise(result.get("text", "")))
        correct += hits
        total += len(reference)
        rows.append({"name": meta["name"], "correct": hits, "words": len(reference), "text": result.get("text", ""),
                     "repair": result.get("repair"), "model": result.get("model"),
                     "compute_type": result.get("compute_type"), "run_report": result.get("run_report")})
    percent, low, high = wilson(correct, total)
    weak = weakened(rows)
    models = sorted({str(row.get("model")) for row in rows})
    if len(models) != 1 or models[0] != fields.get("model"):
        print(f"⚠ השרת השתמש במנוע אחר ממה שהתבקש: {models}")
        return 2
    payload = {"label": args.save, "fields": fields, "correct": correct, "words": total,
               "percent": round(percent, 2), "ci": [round(low, 2), round(high, 2)],
               "seconds": round(time.time() - started, 1), "weakened": weak, "clips": rows}
    with io.open(os.path.join(OUT_DIR, f"{args.save}.json"), "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
    print(f"{args.save}: {correct}/{total} מילים נכונות ({percent:.2f}%, רווח סמך {low:.1f} עד {high:.1f}), "
          f"{len(rows)} קטעים, {payload['seconds']} שניות")

    if weak:
        print(f"⚠ {len(weak)} קטעים רצו מוחלשים ({', '.join(weak[:5])}). התוצאה אינה מעידה על המנוע. "
              "לסגור תוכנות כבדות ולמדוד שוב.")
        return 3

    if args.compare:
        before_path = os.path.join(OUT_DIR, f"{args.compare}.json")
        if not os.path.exists(before_path):
            print(f"אין מדידה בשם {args.compare}")
            return 2
        before = json.load(io.open(before_path, encoding="utf-8"))
        pinned = ("model", "compute_type", "language")
        if any(before.get("fields", {}).get(key) != fields.get(key) for key in pinned):
            print("⚠ המדידה הקודמת רצה על מנוע אחר או בדיוק חישוב אחר — אי אפשר להשוות.")
            return 2
        old_weak = weakened(before["clips"])
        if old_weak:
            print(f"⚠ במדידה הקודמת {len(old_weak)} קטעים רצו מוחלשים — אי אפשר להשוות.")
            return 2
        old = {row["name"]: row for row in before["clips"]}
        changed = [(row, old[row["name"]]) for row in rows if row["name"] in old and row["text"] != old[row["name"]]["text"]]
        print(f"מול '{args.compare}': {before['correct']}/{before['words']} → {correct}/{total} | "
              f"{len(changed)} קטעים שהטקסט שלהם השתנה מתוך {len(rows)}")
        for new, prev in changed:
            print(f"  {new['name']}: {prev['correct']} → {new['correct']} מתוך {new['words']}"
                  + (f" | השלמה: {new['repair']}" if new.get("repair") else ""))
            print(f"     לפני: {prev['text'][:160]}")
            print(f"     אחרי: {new['text'][:160]}")
        worse = [1 for new, prev in changed if new["correct"] < prev["correct"]]
        if worse:
            print(f"  ⚠ {len(worse)} קטעים ירדו")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
