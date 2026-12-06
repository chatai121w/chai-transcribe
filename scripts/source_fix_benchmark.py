# -*- coding: utf-8 -*-
"""מדידה: האם תיקון מילים בתוך ציטוטים, לפי הנוסח האמיתי של המקור, משפר את התמלול.

השיטה (server/source_finder.py): קלוד מזהה ציטוטים ומציע מקור; השרת מאמת מול ספריא;
בציטוט מאומת מוחלפות רק מילים ששונות במשמעות ("אלעזר" ← "אליעזר", "רבה" ← "רבא"),
לא הבדלי כתיב ולא מילים שהמגיד הוסיף או דילג עליהן.

המקורות שנמצאו נשמרים ליד הריצה (‎<שיעור>.sources.json‎), כדי לא לשלם שוב על אותו זיהוי.

    python scripts/source_fix_benchmark.py --from "תיקון-שלושה-עדים-עם-ביאור" --save "תיקון-ציטוטים-מקור"
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
sys.path.insert(0, os.path.join(HERE, "server"))
from lesson_benchmark import record_and_compare, score_words, summarise  # noqa: E402
from lenient_ruler import lenient_correct  # noqa: E402
from regression_check import normalise  # noqa: E402
import source_finder  # noqa: E402
import text_correction  # noqa: E402

LESSONS = os.path.join(HERE, "benchmark_private", "daf-yomi")


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--from", dest="source_run", default="תיקון-שלושה-עדים-עם-ביאור")
    parser.add_argument("--save", default="תיקון-ציטוטים-מקור")
    parser.add_argument("--model", default="claude-fable-5-2")
    args = parser.parse_args()

    out_dir = os.path.join(LESSONS, "runs", args.save)
    os.makedirs(out_dir, exist_ok=True)
    client = None
    total = {"words": 0, "before": 0, "after": 0, "lenient_before": 0, "lenient_after": 0, "fixes": 0, "dollars": 0.0}
    samples = []
    rows = []          # לרישום בהיסטוריה, באותה צורה כמו בכלי השיעורים
    sets = {item["lesson"]: item.get("set") for item in json.load(io.open(os.path.join(LESSONS, "index.json"),
                                                                          encoding="utf-8"))}
    lessons = sorted(f[:-4] for f in os.listdir(LESSONS) if f.endswith(".txt"))
    for lesson in lessons:
        text = json.load(io.open(os.path.join(LESSONS, "runs", args.source_run, lesson + ".json"),
                                 encoding="utf-8"))["text"]
        cache = os.path.join(out_dir, lesson + ".sources.json")
        if os.path.exists(cache):
            found = json.load(io.open(cache, encoding="utf-8"))
        else:
            if client is None:
                client = text_correction.make_client(text_correction.api_key())
            ask = lambda c, m, s, ch: text_correction.correct_chunk(c, m, s, ch, 8000)[:3]  # noqa: E731
            found = source_finder.find_sources(client, args.model, text, ask)
            found["dollars"] = text_correction.cost_in_dollars(args.model, found["tokens"]["in"], found["tokens"]["out"])
            json.dump(found, io.open(cache, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        fixed, count = source_finder.apply_source_fixes(text, found["sources"])
        reference = normalise(io.open(os.path.join(LESSONS, lesson + ".txt"), encoding="utf-8-sig").read())
        before, after = score_words(reference, normalise(text)), score_words(reference, normalise(fixed))
        row = {"lesson": lesson, "words": before["words"], "before": before["correct"], "after": after["correct"],
               "lenient_before": lenient_correct(reference, normalise(text)),
               "lenient_after": lenient_correct(reference, normalise(fixed)), "fixes": count,
               "sources": len(found["sources"]),
               "verified": sum(s["status"] in (source_finder.EXACT, source_finder.VERIFIED) for s in found["sources"])}
        for key in ("words", "before", "after", "lenient_before", "lenient_after", "fixes"):
            total[key] += row[key]
        rows.append({"lesson": lesson, "set": sets.get(lesson), "score": after, "audio_seconds": 0, "seconds": 0})
        total["dollars"] += found.get("dollars", 0.0)
        json.dump({"lesson": lesson, "text": fixed, "fields": {"מקור": args.source_run, "model": args.model},
                   "row": row}, io.open(os.path.join(out_dir, lesson + ".json"), "w", encoding="utf-8"),
                  ensure_ascii=False)
        for source in found["sources"]:
            for said, written in source_finder.word_fixes(source["quote"], source.get("snippet", "")):
                if source["status"] in (source_finder.EXACT, source_finder.VERIFIED):
                    samples.append(f"{lesson}: {said} ← {written}  ({source['label']})")
        print(f"{lesson}: מקורות {row['sources']} (מאומתים {row['verified']}), תיקונים {count}, "
              f"נכונות {row['before']}→{row['after']}, מקל {row['lenient_before']}→{row['lenient_after']}")
    words = total["words"] or 1
    print(f"\nסך הכול: {total['before']}→{total['after']} מתוך {words} "
          f"({100 * total['before'] / words:.2f}% → {100 * total['after'] / words:.2f}%), "
          f"מקל {100 * total['lenient_before'] / words:.2f}% → {100 * total['lenient_after'] / words:.2f}%, "
          f"תיקונים {total['fixes']}, עלות {total['dollars']:.2f} דולר")
    print("\nדוגמאות לתיקונים:")
    for line in samples[:40]:
        print("  " + line)

    # כל מדידה נרשמת בהיסטוריה ונשפטת מול השיא של מסלול התיקון (מפת הכשלים 06.12.2026, ממצא 8).
    # בעבר הכלי הזה רק הדפיס, ולכן ניסוי תיקון הציטוטים לא הופיע בלוח המצב.
    fields = {"מקור": args.source_run, "model": args.model, "שיטה": "תיקון ציטוטים לפי המקור"}
    summary = {"fields": fields, "all": summarise(rows),
               "groups": {group: summarise([row for row in rows if row.get("set") == group])
                          for group in sorted({str(row.get("set")) for row in rows})}}
    return record_and_compare(args.save, "daf-yomi", LESSONS, rows, summary)


if __name__ == "__main__":
    sys.exit(main())
