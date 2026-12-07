# -*- coding: utf-8 -*-
"""ניקוד גרוק (ויספר הגדול הכללי) בשני מבחני העברית הרגילה, ורישום בהיסטוריה מול השיא (07.12.2026).

1. 30 הקטעים המאומתים (593 מילים) — אותו ניקוד כמו server_transcribe_check.py (normalise + count_correct),
   נשמר כקובץ בתיקיית benchmark_private/server-checks, שבה ההיסטוריה של הנושא הזה.
2. המדגם הגדול (2,986 משפטים, 35,096 מילים) — אותו ניקוד כמו saspeech_check.py (בלי מילות מילוי,
   וגם אחרי איחוד צורת מספרים), נרשם ביומן בנושא "עברית רגילה" ובמזהה המבחן saspeech-2986,
   כך שהוא נשפט מול כל המנועים שנמדדו שם מראשית ההיסטוריה.

התמלולים נשמרו מהדפדפן (המפתחות של המשתמש נשארו שם) ב-D:/datasets/saspeech-mp3/groq-raw.

    python scripts/groq_plain_hebrew_score.py --save גרוק-ויספר-גדול
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
os.chdir(HERE)
import regression_check as rc  # noqa: E402
from saspeech_check import drop_fillers, fold_numbers  # noqa: E402

DATA = "D:/datasets/saspeech-mp3"
RAW = os.path.join(DATA, "groq-raw")
FIELDS = {"model": "groq/whisper-large-v3", "מנוע": "גרוק, ויספר הגדול הכללי (בלי אימון לעברית)", "language": "he"}


def heard(name: str) -> str | None:
    path = os.path.join(RAW, name + ".json")
    return json.load(io.open(path, encoding="utf-8"))["text"] if os.path.exists(path) else None


def approved(label: str) -> None:
    rows, missing = [], []
    for path in sorted(glob.glob(os.path.join(rc.BENCH_DIR, "*.json"))):
        meta = json.load(io.open(path, encoding="utf-8"))
        text = heard("a_" + os.path.splitext(meta["audio"])[0])
        if text is None:
            missing.append(meta["name"]); continue
        ref = rc.normalise(meta["text"])
        rows.append({"name": meta["name"], "correct": rc.count_correct(ref, rc.normalise(text)), "words": len(ref), "text": text})
    if missing:
        print("30 הקטעים: חסרים", len(missing), "— לא נשמר"); return
    correct, words = sum(r["correct"] for r in rows), sum(r["words"] for r in rows)
    _, low, high = rc.wilson(correct, words)
    history = []
    for f in glob.glob(os.path.join(HERE, "benchmark_private", "server-checks", "*.json")):
        try:
            d = json.load(io.open(f, encoding="utf-8"))
            if d.get("words") == words:
                history.append((d["correct"], d.get("label") or os.path.basename(f)))
        except (ValueError, KeyError):
            pass
    best = max(history) if history else None
    out = {"label": label, "fields": FIELDS, "correct": correct, "words": words, "percent": round(100 * correct / words, 1),
           "ci": [round(low, 2), round(high, 2)], "seconds": 0, "weakened": [], "clips": rows,
           "note": "מנוע ענן (גרוק) — נמדד מהדפדפן, לא דרך השרת המקומי"}
    json.dump(out, io.open(os.path.join(HERE, "benchmark_private", "server-checks", label + ".json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(f"30 הקטעים המאומתים: {correct}/{words} = {100 * correct / words:.1f}% (טווח {low:.1f}–{high:.1f})")
    if best:
        print(f"   השיא בהיסטוריה של הנושא: {best[0]}/{words} ({best[1]}); הפרש {correct - best[0]:+} מילים")


def saspeech(label: str) -> None:
    refs = json.load(io.open(os.path.join(DATA, "refs.json"), encoding="utf-8"))
    strict = {"c": 0, "n": 0}; folded = {"c": 0, "n": 0}; missing = 0
    for r in refs:
        text = heard(r["file"][:-4])
        if text is None:
            missing += 1; continue
        ref, hyp = drop_fillers(rc.normalise(r["text"])), drop_fillers(rc.normalise(text))
        strict["c"] += rc.count_correct(ref, hyp); strict["n"] += len(ref)
        rf, hf = fold_numbers(ref), fold_numbers(hyp)
        folded["c"] += rc.count_correct(rf, hf); folded["n"] += len(rf)
    if missing:
        print(f"המדגם הגדול: חסרים {missing} משפטים — לא נרשם"); return
    pct = 100 * strict["c"] / strict["n"]
    print(f"המדגם הגדול: {strict['c']}/{strict['n']} = {pct:.2f}% · אחרי איחוד מספרים {folded['c']}/{folded['n']}")
    journal = [e for e in rc.read_journal() if e.get("benchmark") == f"saspeech-{len(refs)}"]
    if journal:
        best = max(journal, key=lambda e: int(e["correct"]))
        print(f"   השיא בהיסטוריה: {best['correct']}/{best['words']} ({best['label']}, {best['stamp'][:10]}); "
              f"הפרש {strict['c'] - int(best['correct']):+} מילים")
    rc.record_simple(label=label, topic="modern-hebrew", correct=strict["c"], total=strict["n"],
                     benchmark=f"saspeech-{len(refs)}",
                     extra={"fields": FIELDS, "utterances": len(refs), "folded_numbers_correct": folded["c"],
                            "normalisation": rc.normalisation_fingerprint(),
                            "note": "מנוע ענן (גרוק), נמדד מהדפדפן; ההפניה נוצרה בתיקון ידני של תמלול מכונה מוויספר"})


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    p = argparse.ArgumentParser()
    p.add_argument("--save", default="גרוק-ויספר-גדול")
    p.add_argument("--only", choices=("approved", "saspeech"))
    a = p.parse_args()
    if a.only != "saspeech":
        approved(f"עברית-רגילה-{a.save}")
    if a.only != "approved":
        saspeech(f"עברית-רגילה-גדול-{a.save}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
