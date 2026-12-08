# -*- coding: utf-8 -*-
"""ניקוד מנועי גוגל על שלושת השיעורים שהושלמו (19 קטעים, 12,086 מילים) — 08.12.2026.

הקטעים תומללו מהדפדפן (scripts/gemini_browser_loop.js) לתיקיות benchmark_private/gemini35/raw-<מנוע>.
מנוע נכנס להשוואה רק אם כל 19 הקטעים שלו קיימים. ההשוואה מזווגת, שיעור מול שיעור, מול גמיני 3 המהיר
(89.22%, הטוב ביותר עד 08.12) ומול המנועים והתיקון שכבר נשמרו כריצות. מילים מיותרות (הוספות) נספרות
בנפרד, כי מודלי שיחה נוטים להמציא.

    python scripts/gemini_three_lessons_score.py
"""
from __future__ import annotations

import glob
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from lesson_benchmark import score_words  # noqa: E402
from record_judge import paired_noise  # noqa: E402
from regression_check import normalise  # noqa: E402

BASE = os.path.join(HERE, "benchmark_private", "gemini35")
LESSONS_DIR = os.path.join(HERE, "benchmark_private", "daf-yomi")
LESSONS = ["general_151849", "general_303619", "general_304989"]
BASELINE = "raw-gemini3flash"
SAVED_RUNS = ["פורטל-גדול", "פורטל-מהיר", "אימון-night-20261206-12k", "חוזר-מדויק", "תיקון-עד-שלישי-פורטל"]


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    plan = json.load(io.open(os.path.join(BASE, "parts", "plan.json"), encoding="utf-8"))
    refs = {l: normalise(io.open(os.path.join(LESSONS_DIR, l + ".txt"), encoding="utf-8").read()) for l in LESSONS}

    def score_raw(raw: str):
        out = []
        for lesson in LESSONS:
            texts = []
            for part in plan[lesson]:
                path = os.path.join(BASE, raw, part["file"][:-4] + ".json")
                if not os.path.exists(path):
                    return None
                texts.append(json.load(io.open(path, encoding="utf-8")).get("text") or "")
            out.append(score_words(refs[lesson], normalise(" ".join(texts))))
        return out

    rows = []
    for folder in sorted(glob.glob(os.path.join(BASE, "raw-*"))):
        raw = os.path.basename(folder)
        scores = score_raw(raw)
        if scores is not None:
            rows.append((raw.removeprefix("raw-"), scores))
    for run in SAVED_RUNS:
        scores = []
        for lesson in LESSONS:
            path = os.path.join(LESSONS_DIR, "runs", run, lesson + ".json")
            if not os.path.exists(path):
                scores = None
                break
            scores.append(json.load(io.open(path, encoding="utf-8"))["score"])
        if scores:
            rows.append(("ריצה: " + run, scores))

    base = dict(rows).get(BASELINE.removeprefix("raw-"))
    words = sum(s["words"] for s in rows[0][1])
    print(f"{'מנוע':34} {'נכונות':>8} {'הצלחה':>7} {'מיותרות':>8}  מול גמיני 3 (שיעור מול שיעור)")
    for name, scores in sorted(rows, key=lambda r: -sum(s["correct"] for s in r[1])):
        correct = sum(s["correct"] for s in scores)
        inserted = sum(s.get("insertions", 0) for s in scores)
        versus = ""
        if base and name != BASELINE.removeprefix("raw-"):
            diffs = [a["correct"] - b["correct"] for a, b in zip(scores, base)]
            versus = f"{sum(diffs):+d}, רעש מזווג {round(paired_noise(diffs))}, לפי שיעור {diffs}"
        print(f"{name:34} {correct:>8,} {100 * correct / words:>6.2f}% {inserted:>8}  {versus}")
    print(f"\nסך הכול {words:,} מילים בשלושה שיעורים.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
