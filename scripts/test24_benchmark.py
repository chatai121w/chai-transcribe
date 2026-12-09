# -*- coding: utf-8 -*-
"""מדידה על המבחן הגדול (24 שיעורים מחלקי המבחן של המאגר, 9 שעות) — דרך השרת, כמו האתר (06.12.2026).

לכל מנוע: מתמלל כל שיעור דרך השרת (התוצאה נשמרת, כך שהמשך אחרי הפסקה לא חוזר על עבודה), ומודד מול
תמלול המאגר באותו סרגל של כל המדידות בפרויקט (normalise + score_words, ומקל — lenient_correct).
שומר לכל שיעור גם את מצב כרטיס המסך, כי מהירות בעומס אינה ניתנת להשוואה (הדיוק כן).

    python scripts/test24_benchmark.py --model lora:night-20261201-1215 --label מאומן-שני
    python scripts/test24_benchmark.py --compare מאומן-שני מדויק-רגיל
    python scripts/test24_benchmark.py --table
    python scripts/test24_benchmark.py --history      # לפי הזמן, כל מדידה מול השיא שהיה לפניה
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import math
import os
import subprocess
import sys
import time

import requests

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from regression_check import normalise  # noqa: E402
from lesson_benchmark import score_words  # noqa: E402
from lenient_ruler import lenient_correct  # noqa: E402

ROOT = os.path.join(HERE, "benchmark_private", "daf-yomi-test24")
RESULTS = os.path.join(ROOT, "results")
FAILED = 3                 # קוד יציאה לתקלה. 1 שמור ל"נמדד ונמצא מתחת לשיא" בכלים האחרים — תקלה אסור שתיבלע
SERVER = os.environ.get("WHISPER_SERVER_URL", "http://127.0.0.1:3000")
EXTRA_FIELDS: dict = {}          # שדות נוספים לבקשה (--field), למשל רוחב החיפוש (08.12.2026)
COMPUTE_TYPE = "int8_float16"   # כמו בכל המדידות של 11 השיעורים — נשלח במפורש ונבדק בתשובה (מפת הכשלים, ממצא 5)
MIN_QUALITY = 0.5          # שיעור שתמלול המאגר שלו פגום (23423: ציון 0.29, 119 מילים ב-4.4 דקות) — לא נספר


def gpu_state() -> str:
    try:
        return subprocess.run(["nvidia-smi", "--query-gpu=clocks.sm,power.draw,memory.used,temperature.gpu",
                               "--format=csv,noheader"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception as error:      # noqa: BLE001
        return f"לא ידוע: {error}"


def power_state() -> str:
    """מטען מחובר או סוללה, ואחוז הסוללה — מטען חלש חונק את כרטיס המסך, וזה משנה את המהירות (06.12.2026)."""
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "$s=Get-CimInstance -Namespace root/wmi BatteryStatus; "
                              "$f=(Get-CimInstance -Namespace root/wmi BatteryFullChargedCapacity).FullChargedCapacity; "
                              "'{0}|{1:N0}' -f $s.PowerOnline, (100*$s.RemainingCapacity/$f)"],
                             capture_output=True, text=True, timeout=20).stdout.strip()
        online, percent = out.split("|")
        return f"{'מטען מחובר' if online == 'True' else 'סוללה'} · {percent}%"
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


def lessons() -> list[str]:
    out = []
    for meta_path in sorted(glob.glob(os.path.join(ROOT, "*", "meta.json"))):
        meta = json.load(io.open(meta_path, encoding="utf-8"))
        if meta.get("quality", 1) >= MIN_QUALITY:
            out.append(os.path.basename(os.path.dirname(meta_path)))
    return out


def transcribe(audio: str, model: str) -> dict:
    with open(audio, "rb") as handle:
        response = requests.post(f"{SERVER}/transcribe-stream", files={"file": ("audio.mp3", handle)},
                                 data={"language": "he", "model": model, "compute_type": COMPUTE_TYPE, **EXTRA_FIELDS},
                                 stream=True, timeout=7200)
    response.raise_for_status()
    final = None
    for raw in response.iter_lines(decode_unicode=True):
        if raw and raw.startswith("data: "):
            try:
                event = json.loads(raw[6:])
            except ValueError:
                continue
            if event.get("type") == "done":
                final = event
            elif event.get("type") == "error":
                raise RuntimeError(event.get("error"))
    if not final:
        raise RuntimeError("השרת לא החזיר תוצאה")
    return final


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if not n:
        return 0.0, 0.0
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return 100 * (c - h), 100 * (c + h)


def measure(model: str, label: str) -> dict:
    os.makedirs(RESULTS, exist_ok=True)
    rows, weak = [], []
    for lesson in lessons():
        folder = os.path.join(ROOT, lesson)
        cache = os.path.join(folder, f"{label}.json")
        result = json.load(io.open(cache, encoding="utf-8")) if os.path.isfile(cache) else None
        if result and (result.get("run_report") or {}).get("status") == "affected":
            result = None             # שיעור שרץ מוחלש נמדד שוב: התוצאה שלו אינה מעידה על המנוע
        if result is None:
            began, before = time.time(), gpu_state()
            result = transcribe(os.path.join(folder, "audio.mp3"), model)
            result["_seconds"], result["_gpu_before"], result["_gpu_after"] = round(time.time() - began, 1), before, gpu_state()
            result["_power"] = power_state()
            with io.open(cache, "w", encoding="utf-8") as handle:
                json.dump(result, handle, ensure_ascii=False)
        if result.get("model") and result["model"] != model:
            print(f"השרת תמלל ב-{result['model']} ולא ב-{model} — המדידה לא תקפה", flush=True)
            raise SystemExit(FAILED)
        if result.get("compute_type") and result["compute_type"] != COMPUTE_TYPE:
            print(f"השרת תמלל בדיוק {result['compute_type']} ולא ב-{COMPUTE_TYPE} — המדידה לא תקפה", flush=True)
            raise SystemExit(FAILED)
        if (result.get("run_report") or {}).get("status") == "affected":
            weak.append(lesson)
        ref = normalise(io.open(os.path.join(folder, "reference.txt"), encoding="utf-8").read())
        hyp = normalise(result.get("text", ""))
        score = score_words(ref, hyp)
        rows.append({"lesson": lesson, "words": len(ref), "correct": score["correct"],
                     "lenient": lenient_correct(ref, hyp), "seconds": result.get("_seconds"), "gpu": result.get("_gpu_after"),
                     "run": (result.get("run_report") or {}).get("status")})
        print(f"  {label} · {lesson}: {100 * score['correct'] / max(1, len(ref)):.1f}% ({score['correct']}/{len(ref)}) "
              f"· {result.get('_seconds')} שניות · {result.get('_gpu_after', '')}", flush=True)
    if weak:
        print(f"⚠ {len(weak)} שיעורים רצו מוחלשים ({', '.join(weak[:5])}). לא נרשם — לסגור תוכנות כבדות "
              "ולהריץ שוב: רק הם יימדדו מחדש.", flush=True)
        raise SystemExit(FAILED)
    total = sum(r["words"] for r in rows); correct = sum(r["correct"] for r in rows); lenient = sum(r["lenient"] for r in rows)
    # זמן המדידה הוא הזמן שבו נמדדה לראשונה. הרצה חוזרת (שכל שיעוריה כבר שמורים) אינה מזיזה אותו,
    # אחרת מדידה ישנה נראית חדשה ונשפטת מול שיא שנקבע אחריה (נמצא בסקירה, 06.12.2026).
    when = time.strftime("%Y-%m-%d %H:%M")
    old_path = os.path.join(RESULTS, f"{label}.json")
    if os.path.isfile(old_path):
        try:
            old = json.load(io.open(old_path, encoding="utf-8"))
            if old.get("model") == model and old.get("when"):
                when = old["when"]
        except (OSError, ValueError):
            pass
    summary = {"label": label, "model": model, "compute_type": COMPUTE_TYPE, "when": when, "lessons": len(rows),
               "words": total, "correct": correct, "lenient": lenient, "rows": rows}
    with io.open(os.path.join(RESULTS, f"{label}.json"), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=1)
    lo, hi = wilson(correct, total)
    print(f"{label}: {correct:,}/{total:,} = {100 * correct / total:.2f}% (רווח סמך {lo:.2f}–{hi:.2f}) · מקל {100 * lenient / total:.2f}%")
    against_record(label)
    return summary


def against_record(label: str) -> None:
    """משווה מדידה מול השיא ההיסטורי של המבחן הגדול — לא מול המדידה הקודמת (80 ← 70 ← 75 אינו התקדמות).

    הפסיקה מהשופט המשותף (record_judge), כמו בלוח המצב. ההשוואה המזווגת לפי שיעור מוצגת בנוסף.
    """
    from record_judge import FIRST, judge_one, record_holder
    others = [json.load(io.open(p, encoding="utf-8")) for p in glob.glob(os.path.join(RESULTS, "*.json"))]
    mine = next((s for s in others if s["label"] == label), None)
    earlier = sorted((s for s in others if s["label"] != label and s.get("words")
                      and (mine is None or s.get("when", "") < mine.get("when", ""))),     # רק מה שנמדד לפניה
                     key=lambda s: s.get("when", ""))
    record = record_holder([{**s, "correct": s["correct"], "words": s["words"]} for s in earlier
                            if mine is None or s["words"] == mine["words"]])
    judged = judge_one(mine["correct"], mine["words"], record["correct"] if record else None) if mine else None
    if not judged or judged["verdict"] == FIRST:
        print("זו המדידה הראשונה במבחן הגדול — אין עדיין שיא להשוות אליו.")
        return
    print(f"השיא ההיסטורי לפני המדידה: {record['label']} — {100 * record['correct'] / record['words']:.2f}% ({record['when']})")
    print(f"הפסיקה מול השיא: {judged['verdict']} ({judged['delta']:+,} מילים, רעש {judged['noise']:,})")
    compare(label, record["label"])


def history() -> None:
    """כל המדידות לפי סדר הזמן, כל אחת מול השיא שהיה עד אליה."""
    from dashboard_data import big_test_measurements
    for row in big_test_measurements(RESULTS):
        extra = f" · {row['delta']:+,} מילים מהשיא (רעש {row['noise']:,})" if row["delta"] is not None else ""
        before = f" · השיא לפני: {row['record_success_before']}%" if row["record_success_before"] else ""
        print(f"{row['order']:>2}. {row['when']} · {row['what']:<16} {row['success']:6.2f}%{before} → {row['verdict']}{extra}")


def compare(a: str, b: str) -> None:
    A = json.load(io.open(os.path.join(RESULTS, f"{a}.json"), encoding="utf-8"))
    B = json.load(io.open(os.path.join(RESULTS, f"{b}.json"), encoding="utf-8"))
    rb = {r["lesson"]: r for r in B["rows"]}
    up = down = 0; diff = 0; diffs = []
    for r in A["rows"]:
        if r["lesson"] not in rb:
            continue
        d = r["correct"] - rb[r["lesson"]]["correct"]; diff += d; diffs.append(d)
        up += d > 0; down += d < 0
    n = up + down
    p = sum(math.comb(n, i) for i in range(0, min(up, down) + 1)) * 2 / 2 ** n if n else 1.0
    from record_judge import paired_noise
    noise = paired_noise(diffs)     # רעש על הסכום, מזווג לפי שיעור — מידע נוסף; הפסיקה מול השיא באה מהשופט המשותף
    print(f"{a} מול {b}: {diff:+,} מילים נכונות · עלה ב-{up} שיעורים, ירד ב-{down} · מובהקות סימנים {min(1, p):.3f} · "
          f"רעש מזווג ±{noise:,.0f} מילים → {'הבדל אמיתי' if abs(diff) > noise else 'בתוך הרעש'} (בהשוואה המזווגת)")


def table() -> None:
    rows = [json.load(io.open(p, encoding="utf-8")) for p in glob.glob(os.path.join(RESULTS, "*.json"))]
    for s in sorted(rows, key=lambda s: -s["correct"] / max(1, s["words"])):
        lo, hi = wilson(s["correct"], s["words"])
        print(f"{s['label']:<18} {100 * s['correct'] / s['words']:6.2f}% ({lo:.2f}–{hi:.2f}) · מקל {100 * s['lenient'] / s['words']:6.2f}% · "
              f"{s['correct']:,}/{s['words']:,} · {s['lessons']} שיעורים · {s['when']}")


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--model"); parser.add_argument("--label")
    parser.add_argument("--field", action="append", default=[],
                        help="שדה נוסף לבקשה לשרת, בצורת שם=ערך (למשל beam_size=5). נכנס גם לשם המדידה כדי לא להתערבב")
    parser.add_argument("--compare", nargs=2); parser.add_argument("--table", action="store_true")
    parser.add_argument("--history", action="store_true", help="כל המדידות לפי הזמן, כל אחת מול השיא שהיה לפניה")
    args = parser.parse_args()
    for item in args.field:
        key, _, value = item.partition("=")
        EXTRA_FIELDS[key.strip()] = value.strip()
    if args.compare:
        compare(*args.compare)
    elif args.table:
        table()
    elif args.history:
        history()
    elif args.model and args.label:
        measure(args.model, args.label)
    else:
        parser.error("צריך --model ו---label, או --compare, או --table")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except BaseException as error:                 # כל קריסה מחזירה קוד תקלה, לא 1
        print(f"המדידה נכשלה: {error}", flush=True)
        raise SystemExit(FAILED)
