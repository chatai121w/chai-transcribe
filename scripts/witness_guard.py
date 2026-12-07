# -*- coding: utf-8 -*-
"""שומר העדים: שכבה שלנו אחרי התיקון של קלוד (07.12.2026).

השגיאה הנפוצה ביותר אחרי התיקון היא מילה שנעלמה (29%), ובעיקר מילים קטנות ("זה", "הוא", "את").
ההשערה: חלק מהן קלוד מחק או שינה למרות ששלושת המנועים שמעו אותן באותו מקום. השכבה הזאת עוברת על
הטקסט המתוקן, ובכל מקום שבו קלוד השמיט / שינה מילה ששלושת העדים מסכימים עליה — מחזירה את מילת העדים.
אין כאן קריאה לקלוד ואין כרטיס מסך: רק יישור טקסטים שכבר יש לנו, ולכן אפשר לבדוק מיד מול הייחוס.

מצבים: restore (רק החזרת מילים שנמחקו), revert (רק ביטול החלפות), both.
כמה עדים צריכים להסכים: --agree 3 (כולם) או 2.

    python scripts/witness_guard.py --run תיקון-שלושה-עדים
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys

from rapidfuzz.distance import Levenshtein

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from regression_check import normalise  # noqa: E402
from lesson_benchmark import score_words  # noqa: E402

RUNS = os.path.join(HERE, "benchmark_private", "daf-yomi", "runs")
REFS = os.path.join(HERE, "benchmark_private", "daf-yomi")


def support(main: list[str], others: list[list[str]]) -> list[int]:
    """לכל מילה בעד הראשי: בכמה עדים (כולל הוא עצמו) היא מופיעה באותו מקום מיושר."""
    votes = [1] * len(main)
    for other in others:
        for tag, i1, i2, j1, j2 in Levenshtein.opcodes(main, other):
            if tag == "equal":
                for i in range(i1, i2):
                    votes[i] += 1
    return votes


def guard(corrected: list[str], witnesses: list[list[str]], mode: str, agree: int,
          max_span: int, only_short: bool) -> tuple[list[str], int, int]:
    main, others = witnesses[0], witnesses[1:]
    votes = support(main, others)
    out: list[str] = []
    restored = reverted = 0
    for tag, i1, i2, j1, j2 in Levenshtein.opcodes(corrected, main):
        if tag == "equal":
            out += corrected[i1:i2]
            continue
        span = main[j1:j2]
        sure = j2 > j1 and all(votes[j] >= agree for j in range(j1, j2)) and len(span) <= max_span
        if only_short:
            sure = sure and all(len(w) <= 3 for w in span)
        if tag == "insert" and sure and mode in ("restore", "both"):
            out += span; restored += len(span)
        elif tag == "replace" and sure and mode in ("revert", "both") and (i2 - i1) == (j2 - j1):
            out += span; reverted += len(span)
        else:
            out += corrected[i1:i2]
    return out, restored, reverted


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    p = argparse.ArgumentParser()
    p.add_argument("--run", default="תיקון-שלושה-עדים")
    p.add_argument("--save", help="לשמור את התוצאה הטובה כריצה חדשה בשם הזה (מצב ופרמטרים מ---mode וכו')")
    p.add_argument("--mode", default=None)
    p.add_argument("--agree", type=int, default=None)
    p.add_argument("--max-span", type=int, default=None)
    p.add_argument("--only-short", action="store_true")
    args = p.parse_args()
    summary = json.load(io.open(os.path.join(RUNS, args.run, "summary.json"), encoding="utf-8"))
    f = summary["fields"]
    witness_runs = [f["מקור"], f.get("עד שני"), f.get("עד שלישי")]
    witness_runs = [w for w in witness_runs if w]
    print("עדים:", witness_runs)
    lessons = []
    for path in sorted(glob.glob(os.path.join(RUNS, args.run, "*.json"))):
        if path.endswith("summary.json"):
            continue
        d = json.load(io.open(path, encoding="utf-8"))
        ref = normalise(io.open(os.path.join(REFS, d["lesson"] + ".txt"), encoding="utf-8").read())
        wit = [normalise(json.load(io.open(os.path.join(RUNS, w, os.path.basename(path)), encoding="utf-8"))["text"])
               for w in witness_runs]
        lessons.append((d, ref, normalise(d["text"]), wit))

    base = sum(score_words(ref, hyp)["correct"] for _, ref, hyp, _ in lessons)
    words = sum(len(ref) for _, ref, _, _ in lessons)
    print(f"בסיס: {base:,}/{words:,} = {100 * base / words:.2f}%")
    grid = ([(args.mode, args.agree, args.max_span, args.only_short)] if args.mode else
            [(m, a, s, o) for m in ("restore", "revert", "both") for a in (3, 2) for s in (1, 2, 4) for o in (False, True)])
    for mode, agree, span, short in grid:
        total = restored = reverted = 0; per = []
        for d, ref, hyp, wit in lessons:
            out, r1, r2 = guard(hyp, wit, mode, agree, span, short)
            sc = score_words(ref, out)["correct"]; total += sc; restored += r1; reverted += r2
            per.append(sc - score_words(ref, hyp)["correct"])
        up = sum(x > 0 for x in per); down = sum(x < 0 for x in per)
        print(f"{mode:8s} הסכמה {agree} עד {span} מילים{' קצרות' if short else ''}: {total:,} ({total - base:+,}) · "
              f"הוחזרו {restored:,}, בוטלו {reverted:,} · עלה ב-{up} שיעורים, ירד ב-{down}")
        if args.save:
            out_dir = os.path.join(RUNS, args.save); os.makedirs(out_dir, exist_ok=True)
            for d, ref, hyp, wit in lessons:
                out, _, _ = guard(hyp, wit, mode, agree, span, short)
                row = dict(d, text=" ".join(out), score=score_words(ref, out),
                           fields=dict(d.get("fields") or {}, שומר=f"{mode}/{agree}/{span}/{short}"))
                json.dump(row, io.open(os.path.join(out_dir, d["lesson"] + ".json"), "w", encoding="utf-8"),
                          ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
