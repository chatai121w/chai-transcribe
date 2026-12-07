# -*- coding: utf-8 -*-
"""מחבר את קטעי התמלול של גוגל לשיעור שלם, ושומר כריצה רגילה של 11 השיעורים (07.12.2026).

הקטעים נוצרו ב-scripts/split_at_silence.py (עד 290 שניות, חיתוך בשקט) ותומללו מתוך הדפדפן
(המפתח האישי נשאר שם) לתיקייה benchmark_private/gemini35/raw-parts. כאן: חיבור לפי הסדר, ניקוד מול
טקסט הייחוס, שמירה בתיקיית הריצות, ורישום ביומן מול השיא — כמו כל מדידה אחרת. שיעור זילברמן נשמר
בנפרד בתיקייה zilberman-0612 כדי שכלי ההשוואה בשמיעה (relisten_rerun) ינקד אותו.

    python scripts/gemini35_score.py --save גוגל-תמלול-35
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from lesson_benchmark import record_and_compare, score_words, summarise  # noqa: E402
from regression_check import normalise  # noqa: E402

BASE = os.path.join(HERE, "benchmark_private", "gemini35")
LESSONS = os.path.join(HERE, "benchmark_private", "daf-yomi")


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    p = argparse.ArgumentParser()
    p.add_argument("--save", default="גוגל-תמלול-35")
    p.add_argument("--no-record", action="store_true")
    p.add_argument("--raw", default="raw-parts", help="תיקיית התמלולים של הקטעים (raw-parts לגוגל, raw-groq לגרוק)")
    p.add_argument("--engine", default="google", choices=("google", "groq"))
    a = p.parse_args()
    plan = json.load(io.open(os.path.join(BASE, "parts", "plan.json"), encoding="utf-8"))
    index = {x["lesson"]: x for x in json.load(io.open(os.path.join(LESSONS, "index.json"), encoding="utf-8"))}
    texts, missing = {}, []
    for lesson, parts in plan.items():
        chunks = []
        for part in parts:
            path = os.path.join(BASE, a.raw, part["file"][:-4] + ".json")
            if not os.path.exists(path):
                missing.append(part["file"]); continue
            chunks.append(json.load(io.open(path, encoding="utf-8"))["text"])
        texts[lesson] = " ".join(chunks)
    if missing:
        print("חסרים קטעים — לא נרשם דבר:", ", ".join(missing))
        return 1
    zil = texts.pop("zilberman")
    zil_name = "גוגל-תמלול" if a.engine == "google" else "גרוק-ויספר-גדול"
    json.dump({"text": zil, "engine": a.engine},
              io.open(os.path.join(HERE, "benchmark_private", "zilberman-0612", zil_name + ".json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    out = os.path.join(LESSONS, "runs", a.save)
    os.makedirs(out, exist_ok=True)
    fields = ({"model": "gemini-3.5-transcribe", "מנוע": "גוגל, תמלול ייעודי", "מצב": "מילה במילה",
               "קטעים": "עד 290 שניות, חיתוך בשקט", "שפה": "זיהוי אוטומטי (קוד שפה מחזיר ריק)"} if a.engine == "google" else
              {"model": "groq/whisper-large-v3", "מנוע": "גרוק, ויספר הגדול הכללי (בלי אימון לעברית)",
               "קטעים": "עד 290 שניות, חיתוך בשקט", "שפה": "עברית"})
    rows = []
    for lesson, text in sorted(texts.items()):
        ref = normalise(io.open(os.path.join(LESSONS, lesson + ".txt"), encoding="utf-8").read())
        audio = plan[lesson][-1]["end"]
        row = {"lesson": lesson, "set": index[lesson]["set"], "teacher": index[lesson].get("teacher"), "fields": fields,
               "score": score_words(ref, normalise(text)), "audio_seconds": audio, "seconds": 0, "text": text}
        rows.append(row)
        json.dump(row, io.open(os.path.join(out, lesson + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
        s = row["score"]
        print(f"  {lesson}: {s['correct']}/{s['words']} ({100 * s['correct'] / s['words']:.1f}%)")
    summary = {"label": a.save, "set": "daf-yomi", "fields": fields, "all": summarise(rows),
               "groups": {g: summarise([r for r in rows if r.get("set") == g]) for g in sorted({r["set"] for r in rows})}}
    json.dump(summary, io.open(os.path.join(out, "summary.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"הכול: {summary['all']['correct']:,}/{summary['all']['words']:,} = {summary['all']['percent']}%")
    if not a.no_record:
        record_and_compare(a.save, "daf-yomi", LESSONS, rows, summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
