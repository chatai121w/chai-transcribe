# -*- coding: utf-8 -*-
"""בונה מבחן מחומר שהמודל לא יכול היה לראות — כדי לשלול זיכרון.

הבעיה: 11 שיעורי המבחן שלנו באים ממאגר שפורסם במאי 2026, בדיוק בגבול מועד סיום
הידע של מודלי השפה. לכן אי אפשר לשלול שהשיפור שמדדנו הוא שליפה מהזיכרון ולא
תיקון אמיתי.

הפתרון: מאגר האימון של פורטל הדף היומי פורסם ב-16.11.2026 — **אחרי** מועד סיום
הידע. המודל פיזית לא יכול היה לראות את התמלולים שלו. הקטעים כבר הוכנו בתיקייה
benchmark_private/daf-yomi-train, והשיעורים שבמבחן הוצאו מהם מראש.

הכלי עושה שלושה דברים:
  1. מקבץ את הקטעים לפי השיעור שממנו הם באו, ובונה "שיעור" מלאכותי לכל קבוצה.
  2. כותב את התמלול המדויק כקובץ ייחוס, בדיוק במבנה של ערכת מבחן רגילה.
  3. מתמלל כל קטע ושומר את התוצאה במבנה של ריצה שמורה.

התמלול רץ על **המעבד** ולא על כרטיס המסך, כדי שאפשר יהיה להריץ אותו גם כשהכרטיס
תפוס בעבודה אחרת. זה איטי יותר, אבל הדיוק אינו מושפע מעומס — רק המהירות.

אחרי זה אפשר להריץ עליו את כלי התיקון כמו על כל ערכה אחרת:
    python scripts/llm_correct_benchmark.py --set daf-yomi-unseen --from מעבד --save ...

שימוש:
    python scripts/build_unseen_benchmark.py --clips 102
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from lesson_benchmark import score_words, summarise  # noqa: E402
from regression_check import normalise  # noqa: E402

SOURCE_DIR = os.path.join(HERE, "benchmark_private", "daf-yomi-train")
OUT_SET = os.path.join(HERE, "benchmark_private", "daf-yomi-unseen")


def load_clips(which: str, limit: int) -> list[dict]:
    """קורא את רשימת הקטעים שהוכנה מראש. כל שורה: קובץ שמע, טקסט, ומזהה השיעור."""
    path = os.path.join(SOURCE_DIR, which + ".jsonl")
    rows = [json.loads(line) for line in io.open(path, encoding="utf-8") if line.strip()]
    return rows[:limit] if limit else rows


def group_by_lesson(clips: list[dict]) -> dict[str, list[dict]]:
    """מקבץ לפי השיעור. קטעים מאותו שיעור נשארים יחד ובסדר שבו הוכנו."""
    groups: dict[str, list[dict]] = {}
    for clip in clips:
        groups.setdefault(str(clip.get("group_id")), []).append(clip)
    return groups


SEVERITY = ("normal", "slow", "slight", "unknown", "affected")


def worst_report(reports: list[dict | None]) -> dict | None:
    """הדוח החמור ביותר מבין הקטעים של השיעור: קטע מוחלש אחד מספיק כדי לפסול."""
    known = [report for report in reports if report]
    return max(known, key=lambda report: SEVERITY.index(report["status"])) if known else None


def server_listener(model: str, compute_type: str, extra: dict | None = None):
    """תמלול קטע דרך השרת. השרת מגביל קצב בקשות, ולכן ממתינים ומנסים שוב."""
    import requests
    from server_transcribe_check import transcribe

    def hear(path):
        for _ in range(20):
            try:
                result = transcribe(path, {"language": "he", "model": model, "compute_type": compute_type,
                                           **(extra or {})})
            except requests.HTTPError as err:
                if err.response is None or err.response.status_code != 429:
                    raise
                time.sleep(10)
                continue
            if str(result.get("model")) != model:
                raise RuntimeError(f"השרת השתמש במנוע אחר: {result.get('model')}")
            return result.get("text", ""), result.get("run_report")
        raise RuntimeError("השרת מגביל את הקצב, והניסיונות נגמרו")
    return hear


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--which", default="dev", choices=("dev", "train"),
                        help="מאיזו רשימה לקחת קטעים")
    parser.add_argument("--clips", type=int, default=102, help="כמה קטעים לכל היותר")
    parser.add_argument("--model", default="ivrit-ai/whisper-large-v3-ct2",
                        help="המנוע. אותו מנוע כמו בשיא, כדי שהמספרים יהיו דומים")
    parser.add_argument("--compute-type", default="int8", help="דיוק החישוב. על המעבד: int8")
    parser.add_argument("--device", default="cpu", choices=("cpu", "cuda"))
    parser.add_argument("--engine", choices=("direct", "server"), default="direct",
                        help="server: דרך שרת התמלול, כמו באתר, כולל רישום אם הרצה הוחלשה מעומס")
    parser.add_argument("--threads", type=int, default=8, help="כמה ליבות מעבד")
    parser.add_argument("--save", default="מעבד", help="שם הריצה השמורה")
    parser.add_argument("--field", action="append", default=[],
                        help="שדה נוסף לבקשה לשרת, בצורה שם=ערך (למשל beam_size=5). אפשר כמה פעמים")
    parser.add_argument("--min-clips", type=int, default=4,
                        help="שיעור עם פחות קטעים מזה אינו נכנס — מדגם קטן מדי")
    args = parser.parse_args()

    clips = load_clips(args.which, args.clips)
    groups = {name: rows for name, rows in group_by_lesson(clips).items()
              if len(rows) >= args.min_clips}
    if not groups:
        print("לא נמצאה אף קבוצה גדולה מספיק")
        return 2

    os.makedirs(OUT_SET, exist_ok=True)
    run_dir = os.path.join(OUT_SET, "runs", args.save)
    os.makedirs(run_dir, exist_ok=True)

    index = [{"lesson": "unseen_" + name, "set": "unseen", "teacher": name,
              "ref_words": sum(len(clip["text"].split()) for clip in rows)}
             for name, rows in sorted(groups.items())]
    with io.open(os.path.join(OUT_SET, "index.json"), "w", encoding="utf-8") as handle:
        json.dump(index, handle, ensure_ascii=False, indent=1)

    total_clips = sum(len(rows) for rows in groups.values())
    print(f"{len(groups)} שיעורים, {total_clips} קטעים, כ-{total_clips * 30 / 60:.0f} דקות שמע.")
    fields = {"language": "he", "model": args.model, "compute_type": args.compute_type}
    if args.engine == "server":
        fields["engine"] = "server"
        extra = dict(item.split("=", 1) for item in args.field)
        fields.update(extra)
        hear = server_listener(args.model, args.compute_type, extra)
    else:
        fields["device"] = args.device
        from faster_whisper import WhisperModel
        model = WhisperModel(args.model, device=args.device, compute_type=args.compute_type,
                             cpu_threads=args.threads)

        def hear(path):
            segments, _ = model.transcribe(path, language="he", beam_size=5,
                                           vad_filter=False, condition_on_previous_text=False)
            return " ".join(segment.text.strip() for segment in segments), None
    rows_out = []
    for name, group in sorted(groups.items()):
        lesson = "unseen_" + name
        gold = " ".join(clip["text"] for clip in group)
        with io.open(os.path.join(OUT_SET, lesson + ".txt"), "w", encoding="utf-8") as handle:
            handle.write(gold)

        saved = os.path.join(run_dir, lesson + ".json")
        if os.path.exists(saved):
            row = json.load(io.open(saved, encoding="utf-8"))
            if row.get("fields") == fields and (row.get("run_report") or {}).get("status") != "affected":
                rows_out.append(row)
                print(f"  (כבר תומלל) {lesson}")
                continue

        began = time.time()
        pieces, reports = [], []
        for clip in group:
            text, report = hear(clip["audio"])
            pieces.append(text)
            reports.append(report)
        took = time.time() - began
        heard = " ".join(pieces)

        row = {"lesson": lesson, "set": "unseen", "teacher": name, "fields": fields,
               "score": score_words(normalise(gold), normalise(heard)),
               "audio_seconds": round(len(group) * 30.0, 1), "seconds": round(took, 1),
               "repair": None, "gpu": args.device, "clips": len(group),
               "run_report": worst_report(reports), "text": heard}
        with io.open(saved, "w", encoding="utf-8") as handle:
            json.dump(row, handle, ensure_ascii=False, indent=1)
        rows_out.append(row)
        score = row["score"]
        print(f"  {lesson}: {score['correct']}/{score['words']} נכונות, "
              f"שגיאה {score['error_rate']}% | {len(group)} קטעים ב-{took:.0f} שניות")

    summary = {"label": args.save, "set": "daf-yomi-unseen", "fields": fields,
               "all": summarise(rows_out),
               "groups": {"unseen": summarise(rows_out)},
               "lessons": [{key: row[key] for key in ("lesson", "set", "teacher", "score",
                                                      "audio_seconds", "seconds")} for row in rows_out]}
    with io.open(os.path.join(run_dir, "summary.json"), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=1)
    part = summary["all"]
    weak = [row["lesson"] for row in rows_out if (row.get("run_report") or {}).get("status") == "affected"]
    if weak:
        print(f"⚠ {len(weak)} שיעורים רצו מוחלשים. התוצאה אינה מעידה על המנוע; הרצה נוספת תמדוד רק אותם.")
    print(f"\nסך הכול: {part['correct']}/{part['words']} מילים נכונות ({part['percent']}%), "
          f"שיעור שגיאה {part['error_rate']}%, {part['lessons']} שיעורים")
    print("עכשיו אפשר להריץ את כלי התיקון על הערכה הזאת.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
