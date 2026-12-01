# -*- coding: utf-8 -*-
"""ניסוי הגדרות הפענוח על שיעורי הגמרא — לפני ואחרי, באותו מצב מחשב.

ההשערה (נרשמת לפני הניסוי): בונה מאגר הדף היומי מצא, על אותם 11 שיעורים, ששלושה
שינויים בהגדרות הפענוח שיפרו את התוצאה שלו בלי אימון נוסף: תמלול רציף עם הקשר
מהקטע הקודם, סף יחס דחיסה 2.8 במקום 2.4, וכיבוי גלאי הדיבור. אצלנו ברירת המחדל
היא תמלול בגושים, שאינו רואה את הקטע הקודם, ו-1,073 מילים נבלעות. ההשערה היא
שחלק מההגדרות האלה יעלו את אחוז ההצלחה ויקטינו את מספר המילים שנבלעות.

כללי הניסוי
-----------
* כל ההגדרות נמדדות על אותו מנוע, אותם 11 שיעורים, ברצף אחד.
* מדידת הבסיס נעשית טרייה בתחילת הרצף, ושוב בסופו. אם שתי מדידות הבסיס אינן
  שוות (עד כמה מילים), משהו במחשב השתנה באמצע והניסוי כולו מסומן כלא אמין.
* לפני כל מדידה בודקים שהמחשב באותו מצב: אין אימון או מדידה אחרת שרצים, יש
  מספיק זיכרון פנוי במחשב ובכרטיס המסך, והכרטיס והמעבד אינם עסוקים. אם לא —
  ממתינים. מצב המחשב נרשם ליד כל מדידה.
* שום ברירת מחדל אינה משתנה. הניסוי רק מודד וכותב סיכום; ההחלטה אם לאמץ
  נעשית אחר כך, ורק להגדרה ששיפרה מעבר לרעש ולא פגעה בעברית רגילה.

שימוש:
    python scripts/decoding_experiment.py                # ממתין שהמחשב יתפנה ומריץ הכול
    python scripts/decoding_experiment.py --summary      # רק לכתוב מחדש את הסיכום
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))

OUT_DIR = os.path.join(HERE, "benchmark_private", "decoding-experiment")
RUNS_DIR = os.path.join(HERE, "benchmark_private", "daf-yomi", "runs")
# שרת המדידה חייב לשבת מחוץ לטווח 3000 עד 3019. השומר האוטומטי והאתר סורקים את הטווח הזה
# ומאמצים כל שרת תמלול שעונה בו. ב-01.12.2026 השרת הראשי נעצר לרגע, ושניהם אימצו את שרת
# המדידה במקומו: האתר פנה אליו, והשומר לא הרים את הראשי מחדש.
PORT = 3111
COMPUTE = "int8_float16"
# מדידת השיעורים שלא נראו רצה על המעבד וצורכת זיכרון רב (המנוע המדויק לבדו כמה ג'יגה).
# ב-02.12.2026 היא נכשלה בחוסר זיכרון כשרצו לצידה תוכנות כבדות, ולכן אסור להתחיל לצידה עוד מדידה.
BUSY_SCRIPTS = ("train_lora.py", "night_train.py", "after_training.py", "saspeech_check.py",
                "lesson_benchmark.py", "server_transcribe_check.py", "build_unseen_benchmark.py")

CONTINUOUS = {"fast_mode": "0"}
WITH_CONTEXT = {**CONTINUOUS, "no_condition_on_previous": "0"}
# שם ← ההגדרות שנשלחות לשרת. הראשון הוא ברירת המחדל של היום.
VARIANTS: list[tuple[str, dict]] = [
    ("בסיס", {}),
    ("גושים-סף-2.8", {"compression_ratio_threshold": "2.8"}),
    ("רציף", CONTINUOUS),
    ("רציף-הקשר", WITH_CONTEXT),
    ("רציף-הקשר-סף-2.8", {**WITH_CONTEXT, "compression_ratio_threshold": "2.8"}),
    ("רציף-הקשר-סף-2.8-בלי-גלאי", {**WITH_CONTEXT, "compression_ratio_threshold": "2.8", "vad_filter": "0"}),
    ("רציף-הקשר-סף-2.8-בלי-גלאי-חיפוש-5",
     {**WITH_CONTEXT, "compression_ratio_threshold": "2.8", "vad_filter": "0", "beam_size": "5"}),
    ("בסיס-חוזר", {}),
]
BASELINE, REPEAT = "בסיס", "בסיס-חוזר"

# מצב המחשב שבו מותר למדוד. אותם ספים לכל המדידות, כדי שכולן ייעשו באותם תנאים.
# הזיכרון הפנוי בכרטיס נמדד כשהמנוע של הניסוי כבר טעון בו, ולכן הסף הוא מה שנדרש
# כדי שהמנוע לא יגלוש לזיכרון הרגיל, ולא כל מה שנדרש לטעינה ראשונה.
LIMITS = {"ram_free_gb": 6.0, "gpu_free_mb": 2500, "gpu_busy_percent": 20, "cpu_percent": 50}


def run_name(variant: str) -> str:
    return f"פענוח-{variant}"


def machine_ready(state: dict, limits: dict = LIMITS) -> list[str]:
    """למה אי אפשר למדוד עכשיו. רשימה ריקה פירושה שהמחשב במצב המוסכם."""
    reasons = []
    if state.get("busy_scripts"):
        reasons.append("רץ עכשיו: " + ", ".join(state["busy_scripts"]))
    if state.get("ram_free_gb") is not None and state["ram_free_gb"] < limits["ram_free_gb"]:
        reasons.append(f"זיכרון פנוי {state['ram_free_gb']:.1f} גיגה (נדרשים {limits['ram_free_gb']})")
    if state.get("gpu_free_mb") is not None and state["gpu_free_mb"] < limits["gpu_free_mb"]:
        reasons.append(f"בכרטיס המסך {state['gpu_free_mb']:.0f} מגה פנויים (נדרשים {limits['gpu_free_mb']})")
    if state.get("gpu_busy_percent") is not None and state["gpu_busy_percent"] > limits["gpu_busy_percent"]:
        reasons.append(f"כרטיס המסך עסוק ב-{state['gpu_busy_percent']:.0f}%")
    if state.get("cpu_percent") is not None and state["cpu_percent"] > limits["cpu_percent"]:
        reasons.append(f"המעבד עסוק ב-{state['cpu_percent']:.0f}%")
    return reasons


def read_machine() -> dict:
    import psutil
    state = {"time": dt.datetime.now().isoformat(timespec="seconds"),
             "ram_free_gb": round(psutil.virtual_memory().available / 2 ** 30, 1),
             "cpu_percent": psutil.cpu_percent(interval=3)}
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free,utilization.gpu,power.draw,clocks.current.graphics",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=15).stdout
        free, busy, power, clock = [part.strip() for part in out.strip().splitlines()[0].split(",")]
        state.update(gpu_free_mb=float(free), gpu_busy_percent=float(busy), gpu_power_w=float(power),
                     gpu_clock_mhz=float(clock))
    except Exception:
        pass
    busy_scripts = set()
    me = os.getpid()
    for process in psutil.process_iter(["pid", "cmdline"]):
        if process.info["pid"] == me:
            continue
        line = " ".join(process.info.get("cmdline") or [])
        busy_scripts.update(name for name in BUSY_SCRIPTS if name in line and "--pause" not in line)
    try:
        battery = psutil.sensors_battery()
        state["plugged"] = battery.power_plugged if battery else None
    except Exception:
        state["plugged"] = None
    state["busy_scripts"] = sorted(busy_scripts)
    return state


def wait_until_ready(minutes: float, say=print, read=read_machine, sleep=time.sleep) -> dict | None:
    """ממתין שהמחשב יגיע למצב המוסכם. מחזיר את המצב שנמדד, או None אם הזמן אזל."""
    deadline = time.time() + minutes * 60
    told = 0.0
    while True:
        state = read()
        reasons = machine_ready(state)
        if state.get("plugged") is False:
            reasons.append("המחשב אינו מחובר לחשמל")
        if not reasons:
            return state
        if time.time() >= deadline:
            return None
        if time.time() - told >= 900:
            say(f"[{dt.datetime.now():%H:%M}] ממתין למצב מחשב מתאים: " + "; ".join(reasons))
            told = time.time()
        sleep(60)


def noise_in_words(correct_a: float, correct_b: float, words: float) -> float:
    from dashboard_data import noise_in_words as shared
    return shared(correct_a, correct_b, words)


def judge(results: dict[str, dict]) -> dict:
    """משווה כל הגדרה למדידת הבסיס שנעשתה באותו רצף. results: שם ← {correct, words, deletions}."""
    base, again = results.get(BASELINE), results.get(REPEAT)
    verdict = {"baseline": base, "stable": None, "rows": []}
    if not base:
        return verdict
    if again:
        # אותו מנוע, אותן הגדרות, אותם שיעורים: ההפרש צריך להיות מילים בודדות
        verdict["stable"] = abs(again["correct"] - base["correct"]) <= 15
        verdict["repeat_delta"] = again["correct"] - base["correct"]
    for name, row in results.items():
        if name in (BASELINE, REPEAT):
            continue
        delta = row["correct"] - base["correct"]
        noise = noise_in_words(row["correct"], base["correct"], row["words"])
        outcome = "שיפור מעבר לרעש" if delta > noise else "נסיגה מעבר לרעש" if delta < -noise else "בתוך הרעש"
        verdict["rows"].append({"name": name, **row, "delta": delta, "noise": round(noise), "outcome": outcome,
                                "missing_delta": row["deletions"] - base["deletions"]})
    verdict["rows"].sort(key=lambda item: -item["correct"])
    return verdict


def summary_text(verdict: dict, record: int | None, general: dict | None = None) -> str:
    """הסיכום בעברית: אחוזי הצלחה, ההפרש מהבסיס של אותו רצף, והפסיקה."""
    def success(row):
        return f"{100 * row['correct'] / row['words']:.2f}%"

    lines = ["ניסוי הגדרות הפענוח על שיעורי הגמרא", "=" * 44]
    base = verdict.get("baseline")
    if not base:
        return "\n".join(lines + ["מדידת הבסיס לא הושלמה, ולכן אין למה להשוות."])
    lines.append(f"מדידת הבסיס (ההגדרות של היום): {success(base)} הצלחה, {base['correct']:,} מילים נכונות "
                 f"מתוך {base['words']:,}; {base['deletions']:,} מילים נבלעו.")
    if verdict.get("stable") is True:
        lines.append(f"מדידת הבסיס חזרה בסוף הרצף עם הפרש של {verdict['repeat_delta']:+d} מילים: המחשב היה באותו מצב, "
                     f"והמדידות ברות השוואה.")
    elif verdict.get("stable") is False:
        lines.append(f"אזהרה: מדידת הבסיס בסוף הרצף שונה ב-{verdict['repeat_delta']:+d} מילים מזו שבתחילתו. "
                     f"משהו השתנה באמצע, והניסוי אינו אמין. לא לאמץ דבר על סמך הטבלה הזאת.")
    else:
        lines.append("מדידת הבסיס החוזרת לא הושלמה, ולכן אי אפשר לאשר שהמחשב נשאר באותו מצב.")
    if record:
        lines.append(f"השיא ההיסטורי למנוע לבדו: {record:,} מילים נכונות.")
    lines.append("")
    for row in verdict["rows"]:
        beats = ""
        if record:
            beats = " | מעל השיא" if row["correct"] > record else " | לא מעל השיא"
        lines.append(f"{row['name']}: {success(row)} הצלחה ({row['delta']:+,} מילים מהבסיס, רעש {row['noise']:,}) — "
                     f"{row['outcome']}; מילים שנבלעו: {row['deletions']:,} ({row['missing_delta']:+,}){beats}")
    if general:
        lines.append("")
        lines.append(f"עברית רגילה (30 קטעים) עם ההגדרה הטובה ביותר, {general['name']}: {general['after']} מתוך "
                     f"{general['words']} מול {general['before']} בהגדרות של היום — {general['outcome']}.")
    lines.append("")
    lines.append("שום ברירת מחדל לא שונתה. מאמצים רק הגדרה ששיפרה מעבר לרעש, בניסוי אמין, ובלי לפגוע בעברית רגילה.")
    return "\n".join(lines)


def collect() -> dict[str, dict]:
    results = {}
    for name, _ in VARIANTS:
        path = os.path.join(RUNS_DIR, run_name(name), "summary.json")
        try:
            everything = json.load(io.open(path, encoding="utf-8"))["all"]
        except (OSError, ValueError, KeyError):
            continue
        results[name] = {"correct": everything["correct"], "words": everything["words"],
                         "deletions": everything["deletions"], "speed": everything.get("speed")}
    return results


def historical_record() -> int | None:
    try:
        rows = json.load(io.open(os.path.join(HERE, "benchmark_private", "dashboard", "measurements.json"),
                                 encoding="utf-8"))["rows"]
    except (OSError, ValueError, KeyError):
        return None
    alone = [row["correct"] for row in rows if row.get("track") == "מנוע לבדו" and row.get("is_record")
             and not str(row.get("name", "")).startswith("פענוח-")]
    return max(alone) if alone else None


def write_summary(general: dict | None = None) -> str:
    os.makedirs(OUT_DIR, exist_ok=True)
    text = summary_text(judge(collect()), historical_record(), general)
    with io.open(os.path.join(OUT_DIR, "סיכום.txt"), "w", encoding="utf-8") as handle:
        handle.write(text + "\n")
    return text


def main() -> int:
    if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", default="night-20261201-0221", help="ריצת האימון שהמנוע שלה נמדד")
    parser.add_argument("--wait-hours", type=float, default=14, help="כמה זמן להמתין שהמחשב יתפנה לפני המדידה הראשונה")
    parser.add_argument("--summary", action="store_true", help="רק לכתוב מחדש את הסיכום מהמדידות השמורות")
    args = parser.parse_args()
    if args.summary:
        print(write_summary())
        return 0

    os.makedirs(OUT_DIR, exist_ok=True)
    ct2 = os.path.join(HERE, "server", "lora_runs", "jobs", args.job, "ct2")
    if not os.path.isfile(os.path.join(ct2, "model.bin")):
        print(f"אין מנוע מוכן בתיקייה {ct2}")
        return 2
    model = f"lora:{args.job}"
    log_path = os.path.join(OUT_DIR, "מצב-המחשב.jsonl")
    with io.open(os.path.join(OUT_DIR, "תוכנית.json"), "w", encoding="utf-8") as handle:
        json.dump({"written": dt.datetime.now().isoformat(timespec="seconds"), "engine": model, "limits": LIMITS,
                   "hypothesis": "תמלול רציף עם הקשר, סף דחיסה 2.8 וכיבוי גלאי הדיבור יעלו את אחוז ההצלחה "
                                 "בשיעורי הגמרא ויקטינו את מספר המילים שנבלעות, כפי שמצא בונה המאגר.",
                   "variants": [{"name": name, "fields": fields} for name, fields in VARIANTS]},
                  handle, ensure_ascii=False, indent=1)

    print(f"[{dt.datetime.now():%H:%M}] ממתין שהאימון והמדידות שלו יסתיימו ושהמחשב יתפנה.")
    if wait_until_ready(args.wait_hours * 60) is None:
        print("המחשב לא התפנה בזמן שהוקצב. הניסוי לא רץ.")
        return 3

    url = f"http://127.0.0.1:{PORT}"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "WHISPER_SERVER_URL": url,
           "CHAI_MEASURE_MODEL": f"{model}={ct2}", "WHISPER_ACTIVITY_DIR": OUT_DIR}
    server_log = io.open(os.path.join(OUT_DIR, "שרת-המדידה.log"), "a", encoding="utf-8")
    server = subprocess.Popen([sys.executable, "server/transcribe_server.py", "--port", str(PORT), "--no-preload"],
                              cwd=HERE, env=env, stdout=server_log, stderr=subprocess.STDOUT)
    general = None
    try:
        from after_training import wait_for_server
        if not wait_for_server(url, 300):
            print("שרת המדידה לא עלה.")
            return 4
        for name, fields in VARIANTS:
            state = wait_until_ready(120)
            if state is None:
                print(f"[{dt.datetime.now():%H:%M}] המחשב לא חזר למצב המוסכם; מדלג על {name}.")
                continue
            with io.open(log_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps({"variant": name, **state}, ensure_ascii=False) + "\n")
            command = [sys.executable, "scripts/lesson_benchmark.py", "--set", "daf-yomi", "--save", run_name(name),
                       "--model", model, "--compute-type", COMPUTE]
            for key, value in fields.items():
                command += ["--field", f"{key}={value}"]
            print(f"[{dt.datetime.now():%H:%M}] מודד: {name}")
            done = subprocess.run(command, cwd=HERE, env=env, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", stdin=subprocess.DEVNULL)
            for line in done.stdout.strip().splitlines()[-4:]:
                if "הכול" in line:
                    print("   " + line)
            print(write_summary().splitlines()[2] if collect() else "")

        # ההגדרה הטובה ביותר ששיפרה מעבר לרעש נבדקת גם על עברית רגילה, מול ההגדרות של היום
        verdict = judge(collect())
        better = [row for row in verdict["rows"] if row["outcome"] == "שיפור מעבר לרעש"]
        if better and verdict.get("stable"):
            best = better[0]["name"]
            best_fields = dict(VARIANTS)[best]
            scores = {}
            for label, fields in (("לפני", {}), ("אחרי", best_fields)):
                wait_until_ready(120)
                save = f"פענוח-עברית-רגילה-{label}"
                command = [sys.executable, "scripts/server_transcribe_check.py", "--save", save,
                           "--field", f"model={model}", "--field", f"compute_type={COMPUTE}"]
                for key, value in fields.items():
                    command += ["--field", f"{key}={value}"]
                subprocess.run(command, cwd=HERE, env=env, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", stdin=subprocess.DEVNULL)
                try:
                    scores[label] = json.load(io.open(os.path.join(HERE, "benchmark_private", "server-checks",
                                                                   save + ".json"), encoding="utf-8"))
                except (OSError, ValueError):
                    pass
            if len(scores) == 2:
                before, after = scores["לפני"], scores["אחרי"]
                delta = after["correct"] - before["correct"]
                noise = noise_in_words(after["correct"], before["correct"], after["words"])
                outcome = "נפגעה" if delta < -noise else "השתפרה" if delta > noise else "לא נפגעה"
                general = {"name": best, "before": before["correct"], "after": after["correct"],
                           "words": after["words"], "outcome": outcome}
    finally:
        subprocess.run(["taskkill", "/PID", str(server.pid), "/T", "/F"], capture_output=True)
        server_log.close()
    print()
    print(write_summary(general))
    return 0


if __name__ == "__main__":
    sys.exit(main())
