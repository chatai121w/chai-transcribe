# -*- coding: utf-8 -*-
"""מאיזה סוג השגיאות שנשארות אחרי התיקון? (07.12.2026)

מסווג כל שגיאה מול טקסט הייחוס:
  - כתיב בלבד: אותה מילה בכתיב אחר (ו/י/א/ה נוספות או חסרות, א↔ה בסוף מילה) — "שגיאה" שאינה שגיאת שמיעה;
  - אות דומה בצליל: הפרש אות אחת בין אותיות שנשמעות דומה (ס/צ/ש/ז, כ/ח/ק, ת/ט, א/ע/ה, ב/ו/פ);
  - תחילית: אותה מילה עם/בלי ו/ה/ב/כ/ל/מ/ש/ד בתחילתה;
  - מילה אחרת: כל השאר;
  - השמטה / תוספת: לפי המילים, כולל חזרות של אותה מילה ומילות מילוי.

    python scripts/error_types_after_correction.py --run תיקון-שלושה-עדים
"""
from __future__ import annotations

import argparse
import collections
import glob
import io
import json
import os
import sys

from rapidfuzz.distance import Levenshtein

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from regression_check import normalise  # noqa: E402

RUNS = os.path.join(HERE, "benchmark_private", "daf-yomi", "runs")
REFS = os.path.join(HERE, "benchmark_private", "daf-yomi")
MATRES = set("ויאה")
SOUND = [set("סצשז"), set("כחק"), set("תט"), set("אעה"), set("בופ"), set("גכ"), set("דת")]
PREFIX = set("והבכלמשד")
FILLERS = {"אה", "אממ", "המ", "אמ", "כאילו", "נו", "טוב", "כנ", "אוקיי", "יעני"}


def strip_matres(w: str) -> str:
    return w[0] + "".join(c for c in w[1:] if c not in MATRES) if w else w


def kind(ref: str, hyp: str) -> str:
    if strip_matres(ref) == strip_matres(hyp) or (ref[:-1] == hyp[:-1] and {ref[-1], hyp[-1]} <= {"א", "ה"}):
        return "כתיב בלבד"
    if ref[1:] == hyp or hyp[1:] == ref or ref[1:] == hyp[1:]:
        if (ref[0] in PREFIX) or (hyp[0] in PREFIX):
            return "תחילית"
    if len(ref) == len(hyp) and Levenshtein.distance(ref, hyp) == 1:
        a, b = next((x, y) for x, y in zip(ref, hyp) if x != y)
        if any(a in g and b in g for g in SOUND):
            return "אות דומה בצליל"
        return "אות אחת אחרת"
    if Levenshtein.distance(ref, hyp) <= max(1, len(ref) // 3):
        return "קרובה בכתיב"
    return "מילה אחרת"


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    p = argparse.ArgumentParser()
    p.add_argument("--run", action="append", required=True)
    args = p.parse_args()
    for run in args.run:
        kinds = collections.Counter(); ex = collections.defaultdict(list)
        dels = collections.Counter(); ins = collections.Counter()
        repeat_del = repeat_ins = 0
        for path in sorted(glob.glob(os.path.join(RUNS, run, "*.json"))):
            if path.endswith("summary.json"):
                continue
            d = json.load(io.open(path, encoding="utf-8"))
            ref_path = os.path.join(REFS, d["lesson"] + ".txt")
            if not os.path.exists(ref_path):
                continue
            ref = normalise(io.open(ref_path, encoding="utf-8").read()); hyp = normalise(d["text"])
            for tag, i1, i2, j1, j2 in Levenshtein.opcodes(ref, hyp):
                if tag == "replace":
                    n = min(i2 - i1, j2 - j1)
                    for k in range(n):
                        t = kind(ref[i1 + k], hyp[j1 + k]); kinds[t] += 1
                        if len(ex[t]) < 12:
                            ex[t].append(f"{hyp[j1 + k]}→{ref[i1 + k]}")
                    for i in range(i1 + n, i2):
                        kinds["השמטה"] += 1; dels[ref[i]] += 1
                        repeat_del += ref[i] == ref[i - 1]
                    for j in range(j1 + n, j2):
                        kinds["תוספת"] += 1; ins[hyp[j]] += 1
                elif tag == "delete":
                    for i in range(i1, i2):
                        kinds["השמטה"] += 1; dels[ref[i]] += 1
                        repeat_del += i > 0 and ref[i] == ref[i - 1]
                elif tag == "insert":
                    for j in range(j1, j2):
                        kinds["תוספת"] += 1; ins[hyp[j]] += 1
                        repeat_ins += j > 0 and hyp[j] == hyp[j - 1]
        total = sum(kinds.values())
        print(f"=== {run}: {total:,} שגיאות")
        for t, n in kinds.most_common():
            print(f"  {t}: {n:,} ({100 * n / total:.1f}%)  {' | '.join(ex[t][:8])}")
        print(f"  השמטות שהן חזרה על המילה הקודמת: {repeat_del}; מילות מילוי שהושמטו: "
              f"{sum(dels[w] for w in FILLERS)}")
        print("  המילים שהושמטו הכי הרבה:", ", ".join(f"{w}({n})" for w, n in dels.most_common(20)))
        print("  המילים שנוספו הכי הרבה:", ", ".join(f"{w}({n})" for w, n in ins.most_common(12)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
