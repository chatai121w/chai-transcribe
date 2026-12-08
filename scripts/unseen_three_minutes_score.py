# -*- coding: utf-8 -*-
"""גמרא, 3 דקות: המנועים שלנו מול יוב וגמיני 3 המהיר, על אותם קטעים (08.12.2026).

שלושה "שיעורים" של 6 קטעים (3 דקות כל אחד) ממבחן 27 השיעורים שהמנוע לא ראה. הטקסט הנכון והסרגל — כמו
בכל מדידה של המבחן (benchmark_private/daf-yomi-unseen/<שיעור>.txt, normalise + score_words).
- המנועים שלנו: מהריצות השמורות של המבחן (אותם קטעים בדיוק).
- יוב וגמיני 3: מהתיקיות benchmark_private/gemini35/raw-*-unseen, קטע אחרי קטע לפי הסדר.
אזהרה: הקטעים מחלק האימון של מאגר הפורטל — תוצאות מנועי הפורטל בסיכון לחפיפה.

    python scripts/unseen_three_minutes_score.py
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
from regression_check import normalise  # noqa: E402

SET = os.path.join(HERE, "benchmark_private", "daf-yomi-unseen")
RAW = os.path.join(HERE, "benchmark_private", "gemini35")
LESSONS = ["unseen_166834", "unseen_264795", "unseen_132612"]
RUNS = {"שרת-מאומן-שני": "שלנו: המאומן השני", "שרת-מאומן-שלישי": "שלנו: המאומן השלישי",
        "שרת-מהיר": "שלנו: המהיר הרגיל", "שרת-מדויק": "שלנו: המדויק הרגיל",
        "שרת-פורטל-גדול": "פורטל גדול (בסיכון לחפיפה)", "שרת-פורטל-מהיר": "פורטל מהיר (בסיכון לחפיפה)"}
RAWS = {"raw-gemini3flash-unseen": "גמיני 3 המהיר", "raw-yoob-pro-unseen": "יוב"}


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    table: dict[str, dict[str, dict]] = {}
    for run, label in RUNS.items():
        for lesson in LESSONS:
            path = os.path.join(SET, "runs", run, lesson + ".json")
            if os.path.exists(path):
                table.setdefault(label, {})[lesson] = json.load(io.open(path, encoding="utf-8"))["score"]
    for raw, label in RAWS.items():
        for lesson in LESSONS:
            parts = sorted(glob.glob(os.path.join(RAW, raw, lesson + "--*.json")))
            if len(parts) != 6:
                continue
            text = " ".join(json.load(io.open(p, encoding="utf-8")).get("text") or "" for p in parts)
            ref = normalise(io.open(os.path.join(SET, lesson + ".txt"), encoding="utf-8").read())
            table.setdefault(label, {})[lesson] = score_words(ref, normalise(text))

    def line(label, scores, lessons):
        c = sum(scores[l]["correct"] for l in lessons)
        w = sum(scores[l]["words"] for l in lessons)
        ins = sum(scores[l].get("insertions", 0) for l in lessons)
        return f"  {label:28} {c:>4}/{w:<4} {100 * c / w:6.2f}%  מיותרות {ins}"

    print("שיעור אחד, 3 דקות (unseen_166834) — כל המנועים, כולל יוב:")
    rows = [(l, s) for l, s in table.items() if "unseen_166834" in s]
    for label, scores in sorted(rows, key=lambda r: -r[1]["unseen_166834"]["correct"]):
        print(line(label, scores, ["unseen_166834"]))
    print("\nשלושה שיעורים, 9 דקות — בלי יוב:")
    rows = [(l, s) for l, s in table.items() if all(x in s for x in LESSONS)]
    for label, scores in sorted(rows, key=lambda r: -sum(r[1][x]["correct"] for x in LESSONS)):
        print(line(label, scores, LESSONS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
