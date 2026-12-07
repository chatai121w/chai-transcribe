# -*- coding: utf-8 -*-
"""כמה מהשגיאות שנשארות הן "מילים שלא קיימות"? בדיקת תקרה לפני שבונים שכבת מילון (07.12.2026).

הרעיון של המשתמש: שכבה משלנו, לפני או אחרי התיקון של קלוד, שמזהה מילים שאינן קיימות בעברית או בארמית
(לפי מילון שנבנה מטקסטים שיש לנו), ומילים שנכתבו בכמה צורות באותו שיעור. לפני שבונים — מודדים כמה היא
בכלל יכולה לתפוס:
  1. מתוך המילים השגויות בפלט, כמה אינן במילון (אלה בלבד שמילון יכול לזהות);
  2. מתוך המילים הנכונות, כמה אינן במילון (אזעקות שווא — מילים נכונות שהשכבה הייתה "מתקנת" בטעות);
  3. מתוך ההחלפות עם מילה לא קיימת — בכמה מילת הייחוס קרובה בכתיב ונמצאת במילון (כלומר תיקון אוטומטי אפשרי).
  4. אחידות: צמדי צורות קרובות באותו שיעור (הפרש אות אחת), וכמה מהן באמת שגיאה.

המילון: מילים מכל טקסטי האימון (תמלולי הפורטל, לא שיעורי המבחן) ומתמלולי האוסף הגדול של אייברית, מעל סף שכיחות.

    python scripts/lexicon_error_analysis.py --run תיקון-שלושה-עדים --run אימון-night-20261206-12k
"""
from __future__ import annotations

import argparse
import collections
import glob
import io
import json
import os
import pickle
import sys

from rapidfuzz.distance import Levenshtein

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from regression_check import normalise  # noqa: E402

RUNS = os.path.join(HERE, "benchmark_private", "daf-yomi", "runs")
REFS = os.path.join(HERE, "benchmark_private", "daf-yomi")
CACHE = os.path.join(HERE, "benchmark_private", "lexicon", "counts.pkl")
SOURCES = {
    "אימון": [os.path.join(HERE, "benchmark_private", "daf-yomi-train", "train.jsonl"),
              r"D:\datasets\daf-yomi-train-12k\train.jsonl"],
    "אייברית": [r"D:\datasets\ivrit-torah-pilot\ivrit_torah_map.jsonl"],
}


def build_counts() -> dict[str, collections.Counter]:
    if os.path.exists(CACHE):
        return pickle.load(open(CACHE, "rb"))
    counts = {}
    for name, paths in SOURCES.items():
        c = collections.Counter()
        for path in paths:
            if not os.path.exists(path):
                print("חסר:", path); continue
            with io.open(path, encoding="utf-8") as f:
                for line in f:
                    c.update(normalise(json.loads(line).get("text", "")))
        counts[name] = c
        print(f"{name}: {sum(c.values()):,} מילים, {len(c):,} צורות שונות", flush=True)
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    pickle.dump(counts, open(CACHE, "wb"))
    return counts


def lexicon(counts, min_count: int) -> set[str]:
    words = set()
    for c in counts.values():
        words |= {w for w, n in c.items() if n >= min_count}
    return words


def analyse(run: str, lex: set[str]) -> dict:
    stats = collections.Counter()
    pairs_total = pairs_wrong = 0
    examples = []
    for path in sorted(glob.glob(os.path.join(RUNS, run, "*.json"))):
        if path.endswith("summary.json") or "partial" in path:
            continue
        d = json.load(io.open(path, encoding="utf-8"))
        lesson = d["lesson"]
        ref_path = os.path.join(REFS, lesson + ".txt")
        if not os.path.exists(ref_path):
            continue
        ref = normalise(io.open(ref_path, encoding="utf-8").read())
        hyp = normalise(d["text"])
        wrong_hyp = set()
        for tag, i1, i2, j1, j2 in Levenshtein.opcodes(ref, hyp):
            for j in range(j1, j2):
                ok = tag == "equal"
                oov = hyp[j] not in lex
                stats[("נכונה" if ok else "שגויה", "לא במילון" if oov else "במילון")] += 1
                if not ok:
                    wrong_hyp.add(j)
            if tag == "replace":
                for k in range(min(i2 - i1, j2 - j1)):
                    r, h = ref[i1 + k], hyp[j1 + k]
                    if h not in lex:
                        near = Levenshtein.distance(r, h) <= max(1, len(r) // 4)
                        stats["החלפה לא במילון"] += 1
                        if near and r in lex:
                            stats["תיקון אפשרי: הייחוס קרוב ובמילון"] += 1
                        if len(examples) < 25:
                            examples.append(f"{h} → {r}")
        # אחידות בתוך השיעור: צורות שונות בהפרש אות אחת, באורך 4 ומעלה
        freq = collections.Counter(hyp)
        forms = [w for w in freq if len(w) >= 4]
        positions = collections.defaultdict(list)
        for j, w in enumerate(hyp):
            positions[w].append(j)
        for a_i, a in enumerate(forms):
            for b in forms[a_i + 1:]:
                if abs(len(a) - len(b)) <= 1 and Levenshtein.distance(a, b) == 1:
                    minority = a if freq[a] < freq[b] else b
                    pairs_total += 1
                    if any(j in wrong_hyp for j in positions[minority]):
                        pairs_wrong += 1
    stats["צמדי צורות קרובות"] = pairs_total
    stats["צמדים שבהם צורת המיעוט שגויה"] = pairs_wrong
    return {"stats": stats, "examples": examples}


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    p = argparse.ArgumentParser()
    p.add_argument("--run", action="append", required=True)
    p.add_argument("--min-count", type=int, nargs="*", default=[1, 3, 10])
    args = p.parse_args()
    counts = build_counts()
    for m in args.min_count:
        lex = lexicon(counts, m)
        print(f"\n===== מילון: מילים שמופיעות לפחות {m} פעמים ({len(lex):,} צורות)")
        for run in args.run:
            r = analyse(run, lex)
            s = r["stats"]
            wrong = s[("שגויה", "לא במילון")] + s[("שגויה", "במילון")]
            right = s[("נכונה", "לא במילון")] + s[("נכונה", "במילון")]
            print(f"--- {run}")
            print(f"  מילים שגויות בפלט: {wrong:,}; מהן לא במילון: {s[('שגויה', 'לא במילון')]:,} "
                  f"({100 * s[('שגויה', 'לא במילון')] / max(1, wrong):.1f}%)")
            print(f"  מילים נכונות בפלט: {right:,}; מהן לא במילון (אזעקת שווא): {s[('נכונה', 'לא במילון')]:,} "
                  f"({100 * s[('נכונה', 'לא במילון')] / max(1, right):.2f}%)")
            flagged = s[("שגויה", "לא במילון")] + s[("נכונה", "לא במילון")]
            print(f"  דיוק הסימון (כמה מהמסומנות באמת שגויות): {100 * s[('שגויה', 'לא במילון')] / max(1, flagged):.1f}%")
            print(f"  החלפות במילה לא קיימת: {s['החלפה לא במילון']:,}; מהן הייחוס קרוב בכתיב ובמילון: "
                  f"{s['תיקון אפשרי: הייחוס קרוב ובמילון']:,}")
            print(f"  אחידות: {s['צמדי צורות קרובות']:,} צמדים בהפרש אות אחת; בצורת המיעוט יש שגיאה ב-"
                  f"{s['צמדים שבהם צורת המיעוט שגויה']:,}")
            if m == args.min_count[0]:
                print("  דוגמאות (פלט → ייחוס):", " | ".join(r["examples"][:15]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
