# -*- coding: utf-8 -*-
"""רושם מנוע שאומן ברשימת המנועים של האתר — על סמך מדידה, לא על סמך הצהרה.

מנוע שאומן על מאגר ציבורי אינו נושא את תיעוד הכיתוב של חומר שאושר באתר, ולכן
שער האיכות חוסם אותו. הכלי הזה אוסף את הראיה החלופית מתוך המדידות השמורות
(לא ממספרים שמקלידים ביד): כמה מילים נכונות לפני ואחרי על שיעורים מלאים,
האם שיעור מבחן כלשהו השתתף באימון, ומה קרה לעברית רגילה. את ההחלטה מקבל שער
האיכות שבשרת; אם הראיה אינה מספיקה, המנוע אינו נרשם.

הרישום מוסיף את המנוע כבחירה נוספת. הוא אינו מחליף את המנוע שבשימוש.

שימוש:
    python scripts/register_measured_model.py --job night-20261201-0221 \\
        --set daf-yomi --before מהיר --after מהיר-אחרי-אימון-לילה \\
        --general-before עברית-רגילה-מהיר-היום --general-after עברית-רגילה-אחרי-אימון-לילה \\
        --train-data daf-yomi-train --label-source portal-daf-yomi/portal-daf-yomi-whisper-dataset \\
        --label "מהיר + לשון הקודש"
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRIVATE = os.path.join(HERE, "benchmark_private")
JOBS = os.path.join(HERE, "server", "lora_runs", "jobs")


def read_json(path: str):
    with io.open(path, encoding="utf-8") as handle:
        return json.load(handle)


def recording_ids(jsonl_path: str) -> set[str]:
    """מזהי ההקלטות המלאות שמהן נחתכו קטעי האימון."""
    found = set()
    with io.open(jsonl_path, encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                found.add(str(json.loads(line).get("group_id") or "").strip())
    found.discard("")
    return found


def build_evidence(model_id: str, before: dict, after: dict, general_before: dict, general_after: dict,
                   benchmark_ids: set[str], train_ids: set[str], eval_ids: set[str],
                   label_source: str, today: str) -> dict:
    """בונה את רשומת הראיה משתי מדידות שמורות. זורק שגיאה כשהן אינן ברות השוואה.

    שתי המדידות חייבות להיות על אותם שיעורים בדיוק ועל אותן מילים, והמדידה
    "אחרי" חייבת להיות של המנוע שנרשם — אחרת הראיה שייכת למנוע אחר.
    """
    if after["fields"].get("model") != model_id:
        raise ValueError(f"המדידה 'אחרי' היא של {after['fields'].get('model')}, לא של {model_id}")
    if before["fields"].get("model") == model_id:
        raise ValueError("המדידה 'לפני' היא של אותו מנוע")
    lessons_before = {row["lesson"]: row["score"]["words"] for row in before["lessons"]}
    lessons_after = {row["lesson"]: row["score"]["words"] for row in after["lessons"]}
    if lessons_before != lessons_after:
        raise ValueError("שתי המדידות אינן על אותם שיעורים ואותן מילים")
    if general_after.get("fields", {}).get("model") != model_id:
        raise ValueError("מדידת העברית הרגילה 'אחרי' אינה של המנוע שנרשם")
    if general_before["words"] != general_after["words"]:
        raise ValueError("מדידות העברית הרגילה אינן על אותן מילים")
    return {
        "set": after.get("set"),
        "label_source": label_source,
        "measured_at": today,
        "before_run": before.get("label"), "after_run": after.get("label"),
        "base_model": before["fields"].get("model"),
        "lessons": len(lessons_after),
        "words": after["all"]["words"],
        "correct_before": before["all"]["correct"], "correct_after": after["all"]["correct"],
        "train_recordings": len(train_ids),
        "shared_recordings": len(benchmark_ids & (train_ids | eval_ids)),
        "general_words": general_after["words"],
        "general_correct_before": general_before["correct"], "general_correct_after": general_after["correct"],
    }


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, help="שם ריצת האימון")
    parser.add_argument("--set", required=True, help="שם תיקיית המבחן")
    parser.add_argument("--before", required=True, help="שם המדידה של המנוע הרגיל")
    parser.add_argument("--after", required=True, help="שם המדידה של המנוע שאומן")
    parser.add_argument("--general-before", required=True)
    parser.add_argument("--general-after", required=True)
    parser.add_argument("--train-data", required=True, help="תיקיית חומר האימון בתוך benchmark_private")
    parser.add_argument("--label-source", required=True, help="מאיפה הכיתוב של חומר האימון")
    parser.add_argument("--label", default="", help="השם שיוצג באתר")
    parser.add_argument("--dry-run", action="store_true", help="רק להציג את הראיה ואת פסיקת השער")
    args = parser.parse_args()

    sys.path.insert(0, os.path.join(HERE, "server"))
    from training_routes import _model_quality_gate, register_trained_model

    job_dir = os.path.join(JOBS, args.job)
    progress_path = os.path.join(job_dir, "progress.json")
    progress = read_json(progress_path)
    ct2 = os.path.join(job_dir, "ct2")
    if not os.path.isfile(os.path.join(ct2, "model.bin")):
        print(f"אין מנוע מוכן בתיקייה {ct2}")
        return 2

    runs = os.path.join(PRIVATE, args.set, "runs")
    checks = os.path.join(PRIVATE, "server-checks")
    data = os.path.join(PRIVATE, args.train_data)
    try:
        evidence = build_evidence(
            f"lora:{args.job}",
            read_json(os.path.join(runs, args.before, "summary.json")),
            read_json(os.path.join(runs, args.after, "summary.json")),
            read_json(os.path.join(checks, args.general_before + ".json")),
            read_json(os.path.join(checks, args.general_after + ".json")),
            {str(item["id"]) for item in read_json(os.path.join(PRIVATE, args.set, "index.json"))},
            recording_ids(os.path.join(data, "train.jsonl")),
            recording_ids(os.path.join(data, "dev.jsonl")),
            args.label_source, dt.date.today().isoformat())
    except ValueError as problem:
        print(f"הראיה אינה תקפה: {problem}")
        return 2

    progress["independent_benchmark"] = evidence
    passed, reasons = _model_quality_gate(progress)
    print(f"שיעורים מלאים: {evidence['correct_before']} ← {evidence['correct_after']} מילים נכונות "
          f"מתוך {evidence['words']} ({evidence['lessons']} שיעורים)")
    print(f"עברית רגילה: {evidence['general_correct_before']} ← {evidence['general_correct_after']} "
          f"מתוך {evidence['general_words']}")
    print(f"הקלטות באימון: {evidence['train_recordings']} | משותפות עם המבחן: {evidence['shared_recordings']}")
    if not passed:
        print("שער האיכות לא אישר את המנוע:")
        for reason in reasons:
            print(f"  - {reason}")
        return 1
    print("שער האיכות אישר את המנוע.")
    if args.dry_run:
        print("ניסיון יבש — דבר לא נרשם.")
        return 0
    with io.open(progress_path, "w", encoding="utf-8") as handle:
        json.dump(progress, handle, ensure_ascii=False, indent=2)
    model_id = register_trained_model(args.job, ct2, progress, label=args.label)
    print(f"נרשם ברשימת המנועים: {model_id}" + (f" ({args.label})" if args.label else ""))
    print("המנוע שבשימוש לא הוחלף.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
