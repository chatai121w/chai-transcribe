# -*- coding: utf-8 -*-
"""האם מחלוקת בין שני מנועים חינמיים מנבאת כמה קשה השיעור?

הרעיון (03.12.2026): בשיעור קל (הגייה ישראלית) המנוע לבד מספיק, ובשיעור קשה (אשכנזית)
כדאי "דיוק מרבי" בתשלום. אם אחוז המחלוקת בין המנוע המהיר למנוע המאומן מנבא את שיעור
השגיאה — אפשר להחליט אוטומטית, בלי לשלם ובלי לדעת מראש את ההגייה.

הכלי בודק על שיעורי המבחן (11 + 27) עם תמלולים שכבר שמורים: מחלוקת על כל השיעור, ועל
300 המילים הראשונות בלבד (כמו שיהיה באתר: החלטה מוקדמת).

    python scripts/difficulty_signal.py
"""
from __future__ import annotations

import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from lesson_benchmark import score_words  # noqa: E402
from regression_check import normalise  # noqa: E402

SETS = [
    ("daf-yomi", "מהיר", "חוזר-מאומן-שני"),
    ("daf-yomi-unseen", "שרת-מהיר", "שרת-מאומן-שני"),
]
FIRST_WORDS = 300


def disagreement(a: list[str], b: list[str]) -> float:
    """אחוז המילים של א שאינן במקומן ב-ב (שיעור שגיאה של אחד מול השני)."""
    if not a:
        return 0.0
    return 100 - 100 * score_words(a, b)["correct"] / len(a)


def load(path: str) -> str:
    return json.load(io.open(path, encoding="utf-8")).get("text", "") if os.path.exists(path) else ""


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    rows = []
    for folder, fast_run, main_run in SETS:
        base = os.path.join(HERE, "benchmark_private", folder)
        for name in sorted(f[:-4] for f in os.listdir(base) if f.endswith(".txt")):
            fast = normalise(load(os.path.join(base, "runs", fast_run, name + ".json")))
            main_text = normalise(load(os.path.join(base, "runs", main_run, name + ".json")))
            if not fast or not main_text:
                continue
            reference = normalise(io.open(os.path.join(base, name + ".txt"), encoding="utf-8-sig").read())
            error = 100 - 100 * score_words(reference, main_text)["correct"] / max(1, len(reference))
            rows.append({"lesson": name, "group": "אשכנזית/אחר" if name.startswith("general") else "",
                         "error": error, "all": disagreement(main_text, fast),
                         "first": disagreement(main_text[:FIRST_WORDS], fast[:int(FIRST_WORDS * 1.2)])})
    n = len(rows)

    def corr(key: str) -> float:
        xs, ys = [r[key] for r in rows], [r["error"] for r in rows]
        mx, my = sum(xs) / n, sum(ys) / n
        cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        sx = sum((x - mx) ** 2 for x in xs) ** 0.5
        sy = sum((y - my) ** 2 for y in ys) ** 0.5
        return cov / (sx * sy) if sx and sy else 0.0

    print(f"{n} שיעורים. מתאם בין מחלוקת המנועים לשיעור השגיאה של המנוע המאומן:")
    print(f"  על כל השיעור: {corr('all'):.2f}   על {FIRST_WORDS} המילים הראשונות: {corr('first'):.2f}")
    print("\nשיעור | שגיאה של המאומן | מחלוקת בהתחלה | מחלוקת בכל השיעור")
    for row in sorted(rows, key=lambda r: r["first"]):
        print(f"{row['lesson']:<22} {row['error']:6.1f}% {row['first']:8.1f}% {row['all']:8.1f}% {row['group']}")
    # סף פשוט: "קשה" = שגיאה מעל 10%. כמה מזוהים נכון לפי סף מחלוקת בהתחלה
    hard = [r for r in rows if r["error"] > 10]
    print(f"\nשיעורים קשים (שגיאה מעל 10%): {len(hard)}")
    for cut in (8, 10, 12, 15, 20):
        flagged = [r for r in rows if r["first"] >= cut]
        caught = sum(r["error"] > 10 for r in flagged)
        print(f"  סף מחלוקת {cut}%: סומנו {len(flagged)}, מתוכם קשים {caught} מתוך {len(hard)}; "
              f"קלים שסומנו לשווא {len(flagged) - caught}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
