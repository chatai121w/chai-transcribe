# -*- coding: utf-8 -*-
"""מדידת התמלול על שיעורים מלאים עם תמלול ייחוס — דרך השרת, כמו שהאתר עובד.

מבחן הקטעים הקצרים (server_transcribe_check.py) מודד 30 קטעים של עברית רגילה.
הכלי הזה מודד שיעורים שלמים: כל קובץ שמע בתיקיית המבחן נשלח לשרת, והטקסט שחזר
מיושר מילה מול מילה לתמלול הייחוס. התוצאה נשמרת שיעור אחר שיעור, כך שהרצה
שנקטעה ממשיכה מאיפה שעצרה.

תיקיית מבחן מכילה לכל שיעור קובץ שמע וקובץ ‎.txt‎ באותו שם, ו-index.json שמתאר
כל שיעור (שם, קבוצה). ראה benchmark_private/daf-yomi/fetch_eval.py.

שימוש:
    python scripts/lesson_benchmark.py --set daf-yomi --save מהיר \\
        --model ivrit-ai/whisper-large-v3-turbo-ct2 --compute-type int8_float16
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import time

from rapidfuzz.distance import Levenshtein

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from regression_check import normalise, wilson  # noqa: E402

AUDIO_EXTENSIONS = (".mp3", ".wav", ".m4a", ".flac", ".ogg", ".opus")


def score_words(reference: list[str], hypothesis: list[str]) -> dict:
    """יישור מילה מול מילה. מחזיר כמה מילות ייחוס נמצאו נכונות, וכמה מכל סוג שגיאה.

    correct הוא מספר מילות הייחוס שהופיעו במקומן. שיעור השגיאה הוא
    (החלפות + השמטות + תוספות) חלקי מספר מילות הייחוס — ההגדרה המקובלת.
    """
    hits = substitutions = deletions = insertions = 0
    for tag, ref_start, ref_end, hyp_start, hyp_end in Levenshtein.opcodes(reference, hypothesis):
        if tag == "equal":
            hits += ref_end - ref_start
        elif tag == "replace":
            substitutions += ref_end - ref_start
        elif tag == "delete":
            deletions += ref_end - ref_start
        elif tag == "insert":
            insertions += hyp_end - hyp_start
    words = len(reference)
    errors = substitutions + deletions + insertions
    return {"words": words, "correct": hits, "substitutions": substitutions, "deletions": deletions,
            "insertions": insertions, "error_rate": round(100 * errors / words, 2) if words else 0.0}


def make_qwen_transcriber(model_path: str, dtype_name: str, batch_size: int):
    """מנוע ניסיוני ממשפחת Qwen3-ASR, נטען ישירות ולא דרך השרת. מחזיר פונקציה: נתיב שמע ← תוצאה.

    מיועד למדידה לפני שמחליטים אם לחבר מנוע חדש למערכת. מריצים מתוך הסביבה הנפרדת:
        .venv-qwen/Scripts/python scripts/lesson_benchmark.py --engine qwen --model <תיקייה> --compute-type bfloat16 ...

    הזיכרון של התהליך בכרטיס המסך מוגבל, כדי שחריגה תיכשל בשגיאה במקום לגלוש
    לזיכרון הרגיל של המחשב ולתקוע אותו.
    """
    import torch
    from qwen_asr import Qwen3ASRModel
    from qwen_asr.inference import utils as qwen_utils

    if "Hebrew" not in qwen_utils.SUPPORTED_LANGUAGES:      # החבילה הכללית אינה מכירה עברית; המנוע המכויל כן
        qwen_utils.SUPPORTED_LANGUAGES.append("Hebrew")
    torch.cuda.set_per_process_memory_fraction(0.8)
    model = Qwen3ASRModel.from_pretrained(model_path, dtype=getattr(torch, dtype_name), device_map="cuda:0",
                                          max_inference_batch_size=batch_size, max_new_tokens=512)

    def transcribe(audio_path: str, _fields: dict) -> dict:
        result = model.transcribe(audio=audio_path, language="Hebrew")[0]
        return {"text": result.text, "model": model_path, "repair": None}

    return transcribe


def trained_model_folder(model_id: str) -> str:
    """התיקייה של מנוע מאומן (lora:שם), כמו שהשרת מוצא אותה: מרשימת המנועים המאומנים."""
    listing = os.path.join(HERE, "server", "lora_runs", "trained_models.json")
    for item in json.load(io.open(listing, encoding="utf-8")):
        if item.get("model_id") == model_id and os.path.isfile(os.path.join(item.get("ct2_path", ""), "model.bin")):
            return item["ct2_path"]
    raise SystemExit(f"לא נמצאה תיקייה למנוע {model_id}")


def make_raw_transcriber(model_id: str, compute_type: str):
    """המנוע לבד, נקי, מחוץ לשרת (13.12.2026): כל ההגדרות בברירת המחדל של המנוע.

    בלי גלאי דיבור, בלי מילים מועדפות, בלי השלמת חורים ובלי ניקוי — רק
    WhisperModel(מנוע, device="cuda") ו-transcribe(שמע, language="he"), כמו בבדיקת שיעור שפירא.
    זה קו הבסיס שכל תוספת בשרת צריכה לעבור. compute_type "default" = הדיוק שהמנוע נשמר בו.
    """
    from faster_whisper import WhisperModel

    path = trained_model_folder(model_id) if model_id.startswith("lora:") else model_id
    model = WhisperModel(path, device="cuda", compute_type=compute_type)

    def transcribe(audio_path: str, _fields: dict) -> dict:
        segments, _info = model.transcribe(audio_path, language="he")
        text = " ".join(segment.text.strip() for segment in segments)
        return {"text": text, "model": model_id, "repair": None}

    return transcribe


def gpu_state() -> str:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=power.draw,clocks.gr,utilization.gpu,temperature.gpu,memory.used",
             "--format=csv,noheader"], capture_output=True, text=True, timeout=10).stdout.strip()
        return out.splitlines()[0] if out else ""
    except Exception:
        return ""


# מתחת לזה לא מתחילים שיעור נוסף. ב-29.11.2026 מדידה ארוכה רצה כשהזיכרון של המחשב
# היה מלא ב-82% וכרטיס המסך ב-7.3 מתוך 8 גיגה, והמחשב נתקע. עדיף שהמדידה תעצור
# בעצמה ותמשיך אחר כך (היא שומרת שיעור אחר שיעור) מאשר שתפיל את המחשב.
MIN_FREE_RAM_GB = 4.0
MIN_FREE_GPU_MB = 600


def free_memory() -> tuple[float | None, float | None]:
    """(זיכרון פנוי במחשב בגיגה, זיכרון פנוי בכרטיס המסך במגה). None למה שאי אפשר למדוד."""
    ram = gpu = None
    try:
        import psutil
        ram = psutil.virtual_memory().available / (1024 ** 3)
    except Exception:
        pass
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout.strip()
        gpu = float(out.splitlines()[0])
    except Exception:
        pass
    return ram, gpu


def reason_to_stop(free_ram_gb: float | None, free_gpu_mb: float | None) -> str | None:
    """למה לא להתחיל עכשיו שיעור נוסף, או None אם יש מקום. מה שלא נמדד אינו עוצר."""
    if free_ram_gb is not None and free_ram_gb < MIN_FREE_RAM_GB:
        return f"במחשב נשארו רק {free_ram_gb:.1f} גיגה זיכרון פנוי (צריך לפחות {MIN_FREE_RAM_GB:.0f})"
    if free_gpu_mb is not None and free_gpu_mb < MIN_FREE_GPU_MB:
        return f"בכרטיס המסך נשארו רק {free_gpu_mb:.0f} מגה פנויים (צריך לפחות {MIN_FREE_GPU_MB})"
    return None


def audio_seconds(path: str) -> float:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                             capture_output=True, text=True, timeout=30).stdout.strip()
        return float(out)
    except Exception:
        return 0.0


def find_audio(folder: str, lesson: str) -> str | None:
    for extension in AUDIO_EXTENSIONS:
        path = os.path.join(folder, lesson + extension)
        if os.path.exists(path):
            return path
    return None


def summary_file_name(partial: bool) -> str:
    """שם קובץ הסיכום. מדידה חלקית נכתבת לקובץ נפרד.

    כלים אחרים (רישום מנוע, השוואות) קוראים את summary.json כסיכום של המדידה
    המלאה. בדיקה של שיעור אחד דרסה אותו פעם, והמדידה המלאה נראתה כאילו יש בה
    שיעור אחד בלבד.
    """
    return "summary-partial.json" if partial else "summary.json"


def summarise(rows: list[dict]) -> dict:
    totals = {key: sum(row["score"][key] for row in rows) for key in ("words", "correct", "substitutions", "deletions", "insertions")}
    errors = totals["substitutions"] + totals["deletions"] + totals["insertions"]
    percent, low, high = wilson(totals["correct"], totals["words"]) if totals["words"] else (0.0, 0.0, 0.0)
    audio = sum(row["audio_seconds"] for row in rows)
    took = sum(row["seconds"] for row in rows)
    return {**totals, "error_rate": round(100 * errors / totals["words"], 2) if totals["words"] else 0.0,
            "percent": round(percent, 2), "ci": [round(low, 2), round(high, 2)], "lessons": len(rows),
            "audio_seconds": round(audio), "seconds": round(took), "speed": round(audio / took, 1) if took else 0.0}


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", required=True, help="שם תיקיית המבחן בתוך benchmark_private")
    parser.add_argument("--save", required=True, help="שם המדידה")
    parser.add_argument("--model", required=True)
    parser.add_argument("--compute-type", required=True)
    parser.add_argument("--only", help="להריץ רק קבוצה אחת (לפי השדה set ב-index.json)")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--field", action="append", default=[], help="שדה נוסף לבקשה, בצורת שם=ערך")
    parser.add_argument("--daf-hint-server", action="store_true",
                        help="לכל שיעור: שולח את שם המסכת והדף (daf_hint), והשרת עצמו בונה את הרמז — כמו באתר")
    parser.add_argument("--daf-hints", action="store_true",
                        help="לכל שיעור: שמות החכמים השכיחים בדף שלו כרשימת מילים מועדפות (scripts/daf_hints.py)")
    parser.add_argument("--daf-terms", type=int, default=0,
                        help="ניסוי 08.12.2026: שמות החכמים ועוד מילים אופייניות לדף, עד המספר הזה (scripts/daf_hints.py)")
    parser.add_argument("--engine", choices=("server", "qwen", "raw"), default="server",
                        help="server: דרך שרת התמלול (ברירת מחדל). qwen: מנוע ניסיוני שנטען ישירות. "
                             "raw: המנוע לבד, נקי, מחוץ לשרת, בהגדרות הבסיס שלו (--compute-type default)")
    parser.add_argument("--batch", type=int, default=4, help="גודל מנה למנוע הניסיוני")
    args = parser.parse_args()

    folder = os.path.join(HERE, "benchmark_private", args.set)
    index = json.load(io.open(os.path.join(folder, "index.json"), encoding="utf-8"))
    if args.only:
        index = [item for item in index if item.get("set") == args.only]
    index.sort(key=lambda item: item.get("ref_words", 0))      # הקצרים קודם: תוצאה ראשונה מהר
    if args.limit:
        index = index[:args.limit]

    out_dir = os.path.join(folder, "runs", args.save)
    os.makedirs(out_dir, exist_ok=True)
    fields = {"language": "he", "model": args.model, "compute_type": args.compute_type}
    # רמזי הדף משנים את התוצאה, ולכן נרשמים בהגדרות — מדידה עם רמזים אינה "רגילה" (מפת הכשלים, ממצא 6)
    if args.daf_hints:
        fields["רמזי דף"] = "מילים מועדפות"
    if args.daf_hint_server:
        fields["רמז דף לשרת"] = "כן"
    if args.daf_terms:
        fields["מונחי דף"] = str(args.daf_terms)
    for item in args.field:
        key, _, value = item.partition("=")
        fields[key] = value
    if args.engine == "qwen":
        fields["engine"] = "qwen"
        fields["batch"] = str(args.batch)
        transcribe = make_qwen_transcriber(args.model, args.compute_type, args.batch)
    elif args.engine == "raw":
        fields["engine"] = "raw"
        transcribe = make_raw_transcriber(args.model, args.compute_type)
    else:
        from server_transcribe_check import transcribe  # אותה פנייה לשרת כמו במבחן הקצר

    rows = []
    for item in index:
        lesson = item["lesson"]
        saved = os.path.join(out_dir, lesson + ".json")
        if os.path.exists(saved):
            row = json.load(io.open(saved, encoding="utf-8"))
            # שיעור שרץ מוחלש נמדד שוב: התוצאה שלו אינה מעידה על המנוע
            if row.get("fields") == fields and (row.get("run_report") or {}).get("status") != "affected":
                rows.append(row)
                print(f"  (כבר נמדד) {lesson}: {row['score']['correct']}/{row['score']['words']}")
                continue
        audio = find_audio(folder, lesson)
        if not audio:
            print(f"  אין קובץ שמע ל-{lesson}")
            continue
        stop = reason_to_stop(*free_memory())
        if stop:
            print(f"⚠ עוצר לפני {lesson}: {stop}. מה שנמדד נשמר; הרצה חוזרת תמשיך מכאן.")
            return 3
        reference = normalise(io.open(os.path.join(folder, lesson + ".txt"), encoding="utf-8").read())
        duration = audio_seconds(audio)
        began = time.time()
        lesson_fields = dict(fields)
        if args.daf_hint_server and item.get("daf"):
            name, _, number = item["daf"].rpartition("_")
            lesson_fields["daf_hint"] = f"{ {'menachot': 'מנחות', 'chulin': 'חולין'}.get(name, name)} {number}"
        if args.daf_hints and item.get("daf"):
            from daf_hints import hotwords_for_daf
            hints = hotwords_for_daf(item["daf"])
            if hints:
                lesson_fields["hotwords"] = hints
        if args.daf_terms and item.get("daf"):
            from daf_hints import terms_hotwords
            hints = terms_hotwords(item["daf"], args.daf_terms)
            if hints:
                lesson_fields["hotwords"] = hints
        result = transcribe(audio, lesson_fields)
        took = time.time() - began
        if str(result.get("model")) != args.model:
            print(f"⚠ השרת השתמש במנוע אחר ממה שהתבקש: {result.get('model')}")
            return 2
        text = result.get("text", "")
        row = {"lesson": lesson, "set": item.get("set"), "teacher": item.get("teacher"), "fields": fields,
               "hotwords": lesson_fields.get("hotwords", ""),
               "score": score_words(reference, normalise(text)), "audio_seconds": round(duration, 1),
               "seconds": round(took, 1), "repair": result.get("repair"), "gpu": gpu_state(),
               "run_report": result.get("run_report"), "text": text}
        with io.open(saved, "w", encoding="utf-8") as handle:
            json.dump(row, handle, ensure_ascii=False, indent=1)
        rows.append(row)
        score = row["score"]
        print(f"  {lesson} ({item.get('teacher')}): {score['correct']}/{score['words']} נכונות, "
              f"שגיאה {score['error_rate']}% | {duration / 60:.1f} דקות שמע ב-{took:.0f} שניות "
              f"(פי {duration / took:.1f}) | כרטיס: {row['gpu']}")

    if not rows:
        print("לא נמדד אף שיעור")
        return 2
    from server_transcribe_check import weakened
    weak = weakened(rows, "lesson")
    unknown = sum(1 for row in rows if not row.get("run_report"))
    summary = {"label": args.save, "set": args.set, "fields": fields, "all": summarise(rows),
               "weakened": weak, "conditions_unknown": unknown,
               "groups": {group: summarise([row for row in rows if row.get("set") == group])
                          for group in sorted({str(row.get("set")) for row in rows})},
               "lessons": [{key: row[key] for key in ("lesson", "set", "teacher", "score", "audio_seconds", "seconds")} for row in rows]}
    with io.open(os.path.join(out_dir, summary_file_name(bool(args.limit or args.only))), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=1)
    for name, part in [("הכול", summary["all"]), *summary["groups"].items()]:
        print(f"{args.save} · {name}: {part['correct']}/{part['words']} מילים נכונות ({part['percent']}%, "
              f"רווח סמך {part['ci'][0]} עד {part['ci'][1]}), שיעור שגיאה {part['error_rate']}%, "
              f"{part['lessons']} שיעורים, מהירות פי {part['speed']}")

    if weak:
        print(f"⚠ {len(weak)} שיעורים רצו מוחלשים ({', '.join(weak[:5])}). לא נרשם בהיסטוריה, כי זה לא המנוע. "
              "לסגור תוכנות כבדות ולהריץ שוב: רק הם יימדדו מחדש.")
        return 3
    if args.limit or args.only:
        print("מדידה חלקית — לא נרשמת בהיסטוריה ולא מושווית מול השיא.")
        return 0
    missing = missing_lessons(index, rows)
    if missing:
        print(f"⚠ חסרים {len(missing)} שיעורים ({', '.join(missing[:5])}). מדידה חלקית לא נרשמת בהיסטוריה — "
              "היא הייתה נראית כחומר חדש וכ'מדידה ראשונה'.")
        return 3
    return record_and_compare(args.save, args.set, folder, rows, summary)


def reference_fingerprint(folder: str, lessons: list[str]) -> str:
    """טביעת אצבע של טקסטי הייחוס. מדידות על חומר שונה אינן מושוות זו לזו."""
    import hashlib
    digest = hashlib.sha256()
    for lesson in sorted(lessons):
        digest.update(lesson.encode("utf-8"))
        digest.update(io.open(os.path.join(folder, lesson + ".txt"), encoding="utf-8").read().encode("utf-8"))
    return digest.hexdigest()[:16]


def verdict_against_record(correct: int, words: int, best: dict | None, _significant=None) -> tuple[str, int]:
    """מה להגיד על מדידה מול השיא ההיסטורי של המסלול שלה. מחזיר (הודעה, קוד יציאה).

    ההשוואה היא תמיד מול השיא של כל הזמנים באותו מסלול ועל אותו חומר — לא מול המדידה
    הקודמת. מדידה שעלתה מ-70 ל-75 אחרי שכבר היה 80 היא נסיגה, לא התקדמות.
    הפסיקה עצמה באה מהשופט המשותף (record_judge), כמו בלוח המצב ובמבחן הגדול.
    """
    from record_judge import BELOW, EQUAL, FIRST, NEW_RECORD, exit_code, judge_one
    judged = judge_one(correct, words, best["correct"] if best else None)
    kind, gap, noise = judged["verdict"], judged["delta"], judged["noise"]
    if kind == FIRST:
        return "מדידה ראשונה במסלול הזה על החומר הזה — נקודת פתיחה, אין עדיין שיא להשוות אליו.", 0
    where = f"השיא: {best['correct']}/{words} ('{best['label']}', {best['stamp']})"
    if kind == NEW_RECORD:
        message = f"✓ שיא חדש: +{gap} מילים, מעבר לרעש של {noise}. {where}"
    elif kind == EQUAL:
        message = f"= שווה לשיא. {where}"
    elif kind == BELOW:
        message = f"✗ נסיגה מול השיא: {gap} מילים, מעבר לרעש של {noise}. {where}"
    elif gap > 0:
        message = f"≈ מעל השיא ב-{gap} מילים, אבל בתוך הרעש של {noise} — לא שיא חדש, לא להסיק. {where}"
    else:
        message = f"≈ מתחת לשיא ב-{-gap} מילים, בתוך הרעש של {noise}. {where}"
    return message, exit_code(kind)


def record_and_compare(label: str, set_name: str, folder: str, rows: list[dict], summary: dict) -> int:
    from regression_check import comparable, read_journal, record_simple
    from record_judge import record_holder, track_of

    journal = read_journal()                        # נקרא לפני הרישום, כדי להשוות מול העבר בלבד
    track = track_of(summary.get("fields"))         # מנוע לבדו ומנוע + תיקון לעולם אינם מושווים זה לזה
    parts = [("הכול", summary["all"], rows)]
    parts += [(group, part, [row for row in rows if str(row.get("set")) == group]) for group, part in summary["groups"].items()]
    status = 0
    print(f"מול השיא ההיסטורי (מסלול: {track}):")
    for name, part, part_rows in parts:
        benchmark = f"{set_name}:{name}:{reference_fingerprint(folder, [row['lesson'] for row in part_rows])}"
        pool = [entry for entry in comparable(journal, part["words"], benchmark, "torah-lesson")
                if track_of(entry.get("fields")) == track]
        best = record_holder(pool)
        message, code = verdict_against_record(part["correct"], part["words"], best)
        status = max(status, code)
        print(f"  {name}: {part['correct']}/{part['words']} ({part['percent']}%) — {message}")
        record_simple(f"{label} · {set_name} · {name}", "torah-lesson", part["correct"], part["words"], benchmark,
                      {"fields": summary["fields"], "error_rate": part["error_rate"], "lessons": part["lessons"],
                       "speed": part["speed"]})
    return status


def missing_lessons(index: list[dict], rows: list[dict]) -> list[str]:
    """שיעורים מהמבחן שלא נמדדו. הרצה חסרה אסור שתירשם: היא נראית כ"חומר חדש — מדידה ראשונה"."""
    measured = {row["lesson"] for row in rows}
    return [item["lesson"] for item in index if item["lesson"] not in measured]


if __name__ == "__main__":
    sys.exit(main())
