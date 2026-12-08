# -*- coding: utf-8 -*-
"""מדידת מנוע התמלול של יוב (yoob-asr-pro-v1) — 08.12.2026.

יוב: שירות מסחרי, ראשון בכל חמשת המבחנים בלוח העברית של הפרויקט הקהילתי. הממשק זהה לממשק התמלול
של OpenAI. המפתח נקרא מהקובץ המקומי .env.yoob.local (גיט מתעלם ממנו; הוזן בדף ההדבקה, לא בשיחה).

מבחן: 30 הקטעים המאומתים (593 מילים) — אותו ניקוד כמו server_transcribe_check.py ו-groq_plain_hebrew_score.py
(normalise + count_correct), נשמר בתיקיית benchmark_private/server-checks, שבה ההיסטוריה של הנושא, ומודפס
מול השיא של כל הזמנים בנושא. התמלולים הגולמיים נשמרים ב-benchmark_private/yoob-raw, כך שהרצה חוזרת
לא שולחת שוב (המסלול החינמי: 10 דקות בחודש, פי 3 בחודש הראשון).

    python scripts/yoob_check.py --save יוב-פרו
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import re
import sys
import time

import requests

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
import regression_check as rc  # noqa: E402
from record_judge import judge_one  # noqa: E402

RAW = os.path.join(HERE, "benchmark_private", "yoob-raw")
URL = "https://tts-api.yoob.com/v1/audio/transcriptions"
MODEL = "yoob-asr-pro-v1"


def api_key() -> str:
    for line in open(os.path.join(HERE, ".env.yoob.local"), encoding="utf-8"):
        m = re.match(r"^YOOB_API_KEY\s*=\s*(\S+)", line)
        if m:
            return m.group(1)
    raise SystemExit("אין מפתח יוב ב-.env.yoob.local")


def transcribe(path: str, key: str) -> dict:
    for attempt in range(4):
        started = time.time()
        with open(path, "rb") as handle:
            r = requests.post(URL, headers={"Authorization": f"Bearer {key}"},
                              files={"file": (os.path.basename(path), handle)},
                              data={"model": MODEL, "language": "he", "response_format": "json"}, timeout=300)
        if r.ok:
            return {"text": r.json().get("text", ""), "seconds": round(time.time() - started, 1)}
        if r.status_code in (429, 500, 502, 503):
            time.sleep(15 * (attempt + 1))
            continue
        raise SystemExit(f"יוב החזיר {r.status_code}: {r.text[:300]}")
    raise SystemExit("יוב לא ענה אחרי כמה ניסיונות")


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", default="יוב-פרו")
    args = parser.parse_args()
    key = api_key()
    os.makedirs(RAW, exist_ok=True)
    rows = []
    for meta_path in sorted(glob.glob(os.path.join(rc.BENCH_DIR, "*.json"))):
        meta = json.load(io.open(meta_path, encoding="utf-8"))
        audio = os.path.join(rc.AUDIO_DIR, meta["audio"])
        raw_path = os.path.join(RAW, meta["name"] + ".json")
        if os.path.exists(raw_path):
            result = json.load(io.open(raw_path, encoding="utf-8"))
        else:
            result = transcribe(audio, key)
            json.dump(result, io.open(raw_path, "w", encoding="utf-8"), ensure_ascii=False)
        ref = rc.normalise(meta["text"])
        rows.append({"name": meta["name"], "correct": rc.count_correct(ref, rc.normalise(result["text"])),
                     "words": len(ref), "text": result["text"], "seconds": result.get("seconds")})
    correct, words = sum(r["correct"] for r in rows), sum(r["words"] for r in rows)
    _, low, high = rc.wilson(correct, words)
    history = []
    for f in glob.glob(os.path.join(HERE, "benchmark_private", "server-checks", "*.json")):
        try:
            d = json.load(io.open(f, encoding="utf-8"))
            if d.get("words") == words and d.get("label") != args.save:
                history.append((d["correct"], d.get("label") or os.path.basename(f)))
        except (ValueError, KeyError):
            pass
    best = max(history) if history else None
    out = {"label": args.save, "fields": {"model": MODEL, "מנוע": "יוב, שירות מסחרי (ממשק כמו של OpenAI)", "language": "he"},
           "correct": correct, "words": words, "percent": round(100 * correct / words, 1),
           "ci": [round(low, 2), round(high, 2)], "seconds": round(sum(r["seconds"] or 0 for r in rows), 1),
           "weakened": [], "clips": rows, "note": "מנוע ענן (יוב) — נמדד ישירות מהמחשב, לא דרך השרת המקומי"}
    json.dump(out, io.open(os.path.join(HERE, "benchmark_private", "server-checks", args.save + ".json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(f"30 הקטעים המאומתים: {correct}/{words} = {100 * correct / words:.1f}% (טווח {low:.1f}–{high:.1f})")
    if best:
        # השופט הרגיל של הפרויקט: שיא חדש רק מעבר לרעש (תוקן 08.12.2026 — קודם כל מילה נוספת נקראה "שיא חדש")
        judged = judge_one(correct, words, best[0])
        print(f"   השיא בהיסטוריה של הנושא: {best[0]}/{words} ({best[1]}); הפרש {correct - best[0]:+} מילים, "
              f"רעש {judged['noise']} — {judged['verdict']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
