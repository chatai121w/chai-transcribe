# -*- coding: utf-8 -*-
"""מודל הבדיקה של מעבדת ההנחיות (08.12.2026): כמה הרצות זו לצד זו, מקום אחרי מקום, מול השיא.

לכל הרצה: ציון מול הסרגל הנוכחי (כולל תיקוני הסרגל של המשתמש), הפרש מהשיא, וכמה מקומות השתפרו ונפגעו.
אחר כך טבלה אחת של כל המקומות שבהם הרצה כלשהי שונה מהשיא — מה כתב השיא ומה כתבה כל הרצה,
ומי צדק מול הסרגל. כך רואים אם שינוי בהנחיה עזר באותם מקומות בכל ההרצות (אמיתי) או רק באחת (רעש).

    python scripts/prompt_lab_compare.py --runs "מילון-והקשר" "כללי-לשון-הקודש-1" "כללי-לשון-הקודש-2" --out דוח.md
"""
from __future__ import annotations

import argparse
import glob
import io
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
import prompt_lab as lab  # noqa: E402
import record_judge  # noqa: E402

RECORD_TEXT = os.path.join(HERE, "benchmark_private", "zilberman", "מאומן-ועוד-פייבל.txt")
AGAIN_TEXT = os.path.join(HERE, "benchmark_private", "zilberman-0612", "מאומן-שני-ועוד-פייבל-שוב.txt")


def find_run(label: str) -> str:
    hits = sorted(glob.glob(os.path.join(lab.RUNS, f"*-{label}")))
    if not hits:
        raise SystemExit(f"לא נמצאה הרצה בשם {label}")
    return hits[-1]


def read(path: str) -> str:
    return io.open(path, encoding="utf-8").read()


def compare(labels: list[str]) -> dict:
    record = read(RECORD_TEXT)
    rec_score = lab.score_text(record)
    runs = [("הרצה חוזרת של ההנחיה המקורית", read(AGAIN_TEXT))]
    runs += [(label, read(os.path.join(find_run(label), "output.txt"))) for label in labels]
    rows, places = [], {}
    for name, text in runs:
        s = lab.score_text(text)
        j = record_judge.judge_one(s["correct"], s["known"], rec_score["correct"])
        d = lab.spots(text, record)
        rows.append({"name": name, **s, "delta": s["correct"] - rec_score["correct"], "noise": j.get("noise"),
                     "verdict": j.get("verdict"), "better": len(d["השתפר"]), "worse": len(d["נפגע"])})
        for kind, mark in (("השתפר", "✓"), ("נפגע", "✗")):
            for p in d[kind]:
                key = p["at"]
                slot = places.setdefault(key, {"at": key, "before": p["before"], "truth": p["truth"],
                                               "after": p["after"], "record": p["record"], "runs": {}})
                slot["runs"][name] = (mark, p["new"])
    return {"record": rec_score, "rows": rows, "places": [places[k] for k in sorted(places)],
            "names": [n for n, _ in runs]}


def to_markdown(res: dict, title: str) -> str:
    rec = res["record"]
    out = [f"# {title}", "", "## הלוח (מול הסרגל הנוכחי, כולל תיקוני הסרגל)", "",
           "| נוסח | נכונות | הצלחה | הפרש מהשיא | גבול הרעש | פסיקה | השתפרו | נפגעו |", "|---|---|---|---|---|---|---|---|",
           f"| **השיא: ההנחיה המקורית** | {rec['correct']:,} מתוך {rec['known']:,} | **{rec['percent']}%** | — | — | — | — | — |"]
    for r in res["rows"]:
        out.append(f"| {r['name']} | {r['correct']:,} מתוך {r['known']:,} | {r['percent']}% | {r['delta']:+d} | "
                   f"{round(r['noise']) if r['noise'] is not None else '—'} | {r['verdict'] or '—'} | {r['better']} | {r['worse']} |")
    names = res["names"]
    out += ["", "## כל המקומות שבהם הרצה כלשהי שונה מהשיא",
            "✓ = צדק כשהשיא טעה · ✗ = טעה כשהשיא צדק · ריק = כמו השיא", "",
            "| ההקשר והנוסח הנכון («...») | השיא | " + " | ".join(names) + " |",
            "|---|---|" + "---|" * len(names)]
    for p in res["places"]:
        cells = []
        for n in names:
            if n in p["runs"]:
                mark, txt = p["runs"][n]
                cells.append(f"{mark} {txt or '(חסר)'}")
            else:
                cells.append("")
        hits = sum(1 for n in names if n in p["runs"])
        out.append(f"| [{p['before']}] «{p['truth']}» [{p['after']}]{' **(בכל ההרצות)**' if hits == len(names) else ''} | "
                   f"{p['record'] or '(חסר)'} | " + " | ".join(cells) + " |")
    return "\n".join(out) + "\n"


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True, help="שמות ההרצות במעבדה (סוף שם התיקייה)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", default="מודל הבדיקה — השוואת הרצות מול השיא, שיעור זילברמן")
    a = ap.parse_args()
    res = compare(a.runs)
    io.open(a.out, "w", encoding="utf-8").write(to_markdown(res, a.title))
    for r in res["rows"]:
        print(f"{r['name']}: {r['correct']} מתוך {r['known']} ({r['percent']}%) · הפרש {r['delta']:+d} · {r['verdict']} · "
              f"השתפרו {r['better']} נפגעו {r['worse']}")
    print("מקומות בטבלה:", len(res["places"]), "·", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
