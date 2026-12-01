# -*- coding: utf-8 -*-
"""משווה מנועים על השיעורים שהמנועים לא ראו אף פעם (benchmark_private/daf-yomi-unseen).

למה זה חשוב: השיפור של המנועים המאומנים נמדד על 11 שיעורי המבחן. כדי לדעת שהוא אמיתי
ולא תלוי בחומר הזה, צריך לראות אותו גם בשיעורים אחרים — כאלה שלא היו באימון (נבדק לפי
מזהה השיעור) ולא היו במבחן.

המבחן הזה קטן (כ-5,000 מילים), ולכן הרעש בו גדול. הכלי מציג שני מבחנים:
  1. סך המילים הנכונות מול גבול הרעש (אותו חישוב כמו בלוח המצב).
  2. השוואה שיעור מול שיעור: בכמה שיעורים המנוע עלה, בכמה ירד, ובכמה שווה. בטקסט
     קטן זה המבחן החזק יותר: מנוע שעולה כמעט בכל השיעורים טוב יותר גם כשהסכום קרוב.
רק שיעורים שנמדדו בכל המנועים נכנסים לחשבון, כדי שההשוואה תהיה על אותן מילים בדיוק.

    python scripts/unseen_report.py מעבד מהיר-רגיל מאומן-ראשון מאומן-שני
    python scripts/unseen_report.py --repair-loops מעבד מהיר-רגיל ...

--repair-loops: כלי המדידה של המבחן הזה מתמלל ישירות במנוע, בלי שלב התיקון שהשרת של
האתר מריץ אחרי התמלול. שלב זה מקצץ "לולאות" — רצף שבו המנוע נתקע וחוזר על אותה מילה
שוב ושוב (נמצא: "שני" 101 פעמים ברצף). הדגל מחיל על הפלט של כל המנועים בדיוק את אותה
פונקציה של השרת (collapse_loops), ומחשב את הציון מחדש. התוצאה בלי הדגל נשארת הגולמית.
זהירות: זה רק חלק מהתיקון של השרת. כשהמנוע תקוע הוא גם מדלג על הדיבור האמיתי, והשרת מתמלל
את האזור הזה מחדש מתוך השמע (speech_holes). את ההשלמה הזאת אי אפשר לדמות כאן, ולכן
ב-02.12.2026 הקיצוץ לבדו לא שינה אף מילה נכונה: 70 המילים שהלולאה בלעה פשוט חסרות.
"""
from __future__ import annotations

import glob
import io
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from dashboard_data import noise_in_words  # noqa: E402

SET_DIR = os.path.join(HERE, "benchmark_private", "daf-yomi-unseen")


def collapse_loop_text(text: str) -> str:
    """אותו קיצוץ לולאות שהשרת של האתר עושה אחרי התמלול (server/speech_holes.collapse_loops)."""
    sys.path.insert(0, os.path.join(HERE, "server"))
    from speech_holes import collapse_loops  # noqa: E402
    return " ".join(word["word"] for word in collapse_loops([{"word": word} for word in text.split()]))


def load_run(name: str, set_dir: str = SET_DIR, repair_loops: bool = False) -> dict[str, dict]:
    """שיעור ← {correct, words} מתוך ריצה שמורה. עם repair_loops הציון מחושב מחדש אחרי קיצוץ לולאות."""
    rows = {}
    for path in glob.glob(os.path.join(set_dir, "runs", name, "unseen_*.json")):
        row = json.load(io.open(path, encoding="utf-8"))
        score = row["score"]
        if repair_loops:
            from lesson_benchmark import score_words  # noqa: E402
            from regression_check import normalise  # noqa: E402
            reference = io.open(os.path.join(set_dir, row["lesson"] + ".txt"), encoding="utf-8").read()
            score = score_words(normalise(reference), normalise(collapse_loop_text(row["text"])))
        rows[row["lesson"]] = {"correct": score["correct"], "words": score["words"]}
    return rows


def common_lessons(runs: dict[str, dict[str, dict]]) -> list[str]:
    """השיעורים שנמדדו בכל הריצות, ושמספר המילים בייחוס שלהם זהה בכולן."""
    names = set.intersection(*(set(rows) for rows in runs.values())) if runs else set()
    same = [lesson for lesson in names if len({rows[lesson]["words"] for rows in runs.values()}) == 1]
    return sorted(same)


def sign_test_p(wins: int, losses: int) -> float:
    """הסיכוי לקבל חלוקה קיצונית כזאת או יותר במקרה (דו-צדדי), כשאין באמת הבדל.
    שיעורים שבהם התוצאה שווה אינם נספרים."""
    trials = wins + losses
    if trials == 0:
        return 1.0
    extreme = max(wins, losses)
    tail = sum(math.comb(trials, k) for k in range(extreme, trials + 1)) / 2 ** trials
    return min(1.0, 2 * tail)


def compare(runs: dict[str, dict[str, dict]], baseline: str) -> dict:
    """משווה כל ריצה לריצת הבסיס על השיעורים המשותפים."""
    lessons = common_lessons(runs)
    words = sum(runs[baseline][lesson]["words"] for lesson in lessons)
    base_correct = sum(runs[baseline][lesson]["correct"] for lesson in lessons)
    report = {"lessons": len(lessons), "words": words, "rows": []}
    for name, rows in runs.items():
        correct = sum(rows[lesson]["correct"] for lesson in lessons)
        wins = sum(rows[lesson]["correct"] > runs[baseline][lesson]["correct"] for lesson in lessons)
        losses = sum(rows[lesson]["correct"] < runs[baseline][lesson]["correct"] for lesson in lessons)
        delta = correct - base_correct
        noise = noise_in_words(correct, base_correct, words) if words else 0.0
        if name == baseline:
            verdict = "נקודת הייחוס"
        elif delta > noise:
            verdict = "שיפור מעבר לרעש"
        elif delta < -noise:
            verdict = "נסיגה מעבר לרעש"
        else:
            verdict = "בתוך הרעש"
        report["rows"].append({
            "name": name, "correct": correct, "percent": round(100 * correct / words, 2) if words else 0.0,
            "delta": delta, "noise": round(noise), "verdict": verdict,
            "wins": wins, "losses": losses, "ties": len(lessons) - wins - losses,
            "sign_p": round(sign_test_p(wins, losses), 4),
        })
    return report


def render(report: dict, baseline: str) -> str:
    lines = [f"השיעורים שלא נראו: {report['lessons']} שיעורים, {report['words']:,} מילים. "
             f"הבסיס להשוואה: {baseline}.", ""]
    for row in report["rows"]:
        line = f"{row['name']}: {row['correct']:,} נכונות ({row['percent']}%)"
        if row["name"] != baseline:
            line += (f" | {row['delta']:+,} מילים, רעש {row['noise']} — {row['verdict']}"
                     f" | שיעור מול שיעור: עלה ב-{row['wins']}, ירד ב-{row['losses']}, שווה ב-{row['ties']}"
                     f" (סיכוי למקרה: {row['sign_p']})")
        lines.append(line)
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    repair = "--repair-loops" in argv
    argv = [name for name in argv if name != "--repair-loops"]
    if len(argv) < 2:
        print(__doc__)
        return 2
    runs = {name: load_run(name, repair_loops=repair) for name in argv}
    empty = [name for name, rows in runs.items() if not rows]
    if empty:
        print("אין מדידות בריצות: " + ", ".join(empty))
        return 2
    report = compare(runs, argv[0])
    if repair:
        print("אחרי קיצוץ לולאות, כמו בשרת של האתר:")
    print(render(report, argv[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
