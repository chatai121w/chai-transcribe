# -*- coding: utf-8 -*-
"""מדידה אוטומטית של מנוע בסוף האימון, ופסיקה מול השיא ההיסטורי.

עד עכשיו אימון הסתיים עם מנוע ועם מדד פנימי בלבד, והמדידה האמיתית חיכתה
שמישהו יריץ אותה ביד. הכלי הזה עושה אותה מיד בסוף האימון, באותו מסלול בדיוק
שבו נמדדו כל המנועים הקודמים:

  1. מפעיל שרת מדידה נפרד (השרת הראשי אינו מושפע) שמכיר את המנוע החדש.
  2. מודד את 11 השיעורים המלאים. המדידה נרשמת ביומן ומושווית מול השיא.
     אחריהם את המבחן הגדול (23 שיעורים), גם הוא מול השיא שלו (נוסף ב-06.12.2026).
  3. מודד את 30 קטעי העברית הרגילה, כדי לוודא שהאימון לא קלקל אותה.
  4. מגיש את המנוע לשער האיכות. אם הראיה מספיקה, המנוע נוסף לרשימת הבחירה
     באתר. המנוע שבשימוש אינו מוחלף.
  5. מעדכן את נתוני לוח המצב וכותב סיכום בעברית בתיקיית הריצה.

הפסיקה היא מול השיא שהיה עד עכשיו, לא מול נקודת ההתחלה של האימון: מנוע שהשתפר
במהלך האימון אבל לא עבר את השיא אינו התקדמות.

שימוש:
    python scripts/after_training.py --job night-20261201-1215
    python scripts/after_training.py --job night-20261201-0221 --quick   # בדיקת הכלי עצמו
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))

JOBS = os.path.join(HERE, "server", "lora_runs", "jobs")
PRIVATE = os.path.join(HERE, "benchmark_private")
# שרת המדידה חייב לשבת מחוץ לטווח 3000 עד 3019. השומר האוטומטי והאתר סורקים את הטווח הזה
# ומאמצים כל שרת תמלול שעונה בו. ב-01.12.2026 השרת הראשי נעצר לרגע, ושניהם אימצו את שרת
# המדידה במקומו: האתר פנה אליו, והשומר לא הרים את הראשי מחדש.
PORT = 3110
COMPUTE = "int8_float16"
LABEL_SOURCE = "portal-daf-yomi/portal-daf-yomi-whisper-dataset"


def run_names(job: str) -> dict:
    """השמות שבהם המדידות נשמרות. שם הריצה נכנס לשם, כדי שמדידה של אימון אחד לא תדרוס אחרת."""
    return {"lessons": f"אימון-{job}", "general": f"עברית-רגילה-{job}"}


BIG_BENCHMARK = "saspeech-2986"          # המדגם הגדול של עברית רגילה: 35,096 מילים, כארבע שעות
BASE_ENGINE = "ivrit-ai/whisper-large-v3-turbo-ct2"


def big_general_steps(job: str, python: str, measured: set[str], other_trained: list[str]) -> list[dict]:
    """מדידות על המדגם הגדול של העברית הרגילה, למנועים שעוד לא נמדדו עליו.

    30 הקטעים הקצרים תופסים רק קלקול גדול (הרעש שלהם כחמש נקודות אחוז). המדגם
    הגדול מבחין בהפרש של שליש נקודה, ולכן רק הוא יכול לקבוע שהאימון לא פגע
    בעברית רגילה. המנוע החדש נמדד ראשון; אחריו נקודת הייחוס (המנוע המהיר
    הרגיל) ומנועים קודמים שאומנו — כל אחד רק אם עוד לא נמדד.
    """
    wanted = [(f"lora:{job}", f"עברית-רגילה-גדול-{job}"), (BASE_ENGINE, "עברית-רגילה-גדול-מהיר")]
    wanted += [(f"lora:{name}", f"עברית-רגילה-גדול-{name}") for name in other_trained if name != job]
    return [{"name": f"עברית רגילה, המדגם הגדול: {model}",
             "command": [python, "scripts/saspeech_check.py", "--model", model, "--compute-type", COMPUTE,
                         "--save", label], "direct": True}
            for model, label in wanted if model not in measured]


def big_general_verdict(new: dict | None, base: dict | None) -> str | None:
    """משפט אחד: האם העברית הרגילה נפגעה, לפי המדגם הגדול. None כשאין מה להשוות."""
    if not new:
        return None
    line = (f"עברית רגילה, המדגם הגדול: {100 * new['correct'] / new['words']:.2f}% הצלחה "
            f"({new['correct']:,} מתוך {new['words']:,}).")
    if not base or base["words"] != new["words"]:
        return line + " המנוע המהיר הרגיל עוד לא נמדד על המדגם הזה, ולכן אין למה להשוות."
    from dashboard_data import noise_in_words
    delta, noise = new["correct"] - base["correct"], noise_in_words(new["correct"], base["correct"], new["words"])
    verdict = "נפגעה" if delta < -noise else "השתפרה" if delta > noise else "לא נפגעה"
    return (line + f" המנוע המהיר הרגיל: {100 * base['correct'] / base['words']:.2f}%. "
            f"הפרש {delta:+,} מילים, רעש המדידה {noise:.0f}. הפסיקה: העברית הרגילה {verdict}.")


def big_test_verdict(label: str) -> str | None:
    """משפט אחד על המבחן הגדול (23 שיעורים): התוצאה מול השיא שהיה לפני המדידה (06.12.2026)."""
    from dashboard_data import big_test_measurements
    row = next((item for item in big_test_measurements() if item["name"] == label), None)
    if not row:
        return None
    line = f"המבחן הגדול (23 שיעורים): {row['success']}% הצלחה ({row['correct']:,} מתוך {row['words']:,})."
    if row["record_before"] is None:
        return line + " זו המדידה הראשונה במבחן."
    return line + (f" השיא שהיה לפני: {row['record_success_before']}%. הפרש {row['delta']:+,} מילים, "
                   f"רעש {row['noise']:,}. הפסיקה: {row['verdict']}.")


def steps(job: str, python: str, quick: bool = False, base_lessons: str = "מהיר",
          base_general: str = "עברית-רגילה-מהיר-היום", clips: int | None = None,
          big: list[dict] | None = None) -> list[dict]:
    """רשימת הצעדים שיורצו, לפי הסדר. במצב מהיר (לבדיקת הכלי) נמדד מעט, ודבר אינו נרשם."""
    names = run_names(job)
    model = f"lora:{job}"
    lessons = [python, "scripts/lesson_benchmark.py", "--set", "daf-yomi", "--save", names["lessons"],
               "--model", model, "--compute-type", COMPUTE]
    general = [python, "scripts/server_transcribe_check.py", "--save", names["general"],
               "--field", f"model={model}", "--field", f"compute_type={COMPUTE}"]
    if quick:
        return [{"name": "שיעור אחד", "command": lessons + ["--limit", "1"]},
                {"name": "שני קטעים של עברית רגילה", "command": general + ["--limit", "2"]}]
    label = f"מהיר + לשון הקודש ({clips:,} קטעים)" if clips else "מהיר + לשון הקודש"
    register = [python, "scripts/register_measured_model.py", "--job", job, "--set", "daf-yomi",
                "--before", base_lessons, "--after", names["lessons"],
                "--general-before", base_general, "--general-after", names["general"],
                "--train-data", "daf-yomi-train", "--label-source", LABEL_SOURCE, "--label", label]
    big_test = [python, "scripts/test24_benchmark.py", "--model", model, "--label", names["lessons"]]
    return [{"name": "11 השיעורים המלאים", "command": lessons},
            {"name": "המבחן הגדול (23 שיעורים)", "command": big_test, "strict": True},
            {"name": "עברית רגילה", "command": general},
            {"name": "שער האיכות", "command": register, "may_refuse": True},
            *(big or []),
            {"name": "נתוני לוח המצב", "command": [python, "scripts/dashboard_data.py"]}]


def summary_text(job: str, row: dict | None, general: dict | None, general_before: dict | None,
                 gate_passed: bool | None, gate_output: str, problems: list[str], big_line: str | None = None) -> str:
    """הסיכום שנכתב בתיקיית הריצה. בעברית, עם מספרים מוחלטים ועם הפסיקה מול השיא."""
    lines = ["מדידת המנוע אחרי האימון", "=" * 40]
    if row:
        lines.append(f"שיעורים מלאים: {row['correct']:,} מילים נכונות מתוך {row['words']:,} "
                     f"(שיעור שגיאה {row['error_rate']}%).")
        if row.get("record_before") is None:
            lines.append("זו המדידה הראשונה במסלול הזה.")
        else:
            lines.append(f"השיא שהיה לפני המדידה: {row['record_before']:,}. הפסיקה: {row['verdict']} "
                         f"(הפרש {row['delta']:+,} מילים, רעש המדידה {row['noise']:,}).")
        if row["verdict"] == "מתחת לשיא":
            lines.append("כלומר האימון הזה נסוג מהשיא, גם אם השתפר ביחס לנקודת ההתחלה שלו.")
        if row["verdict"] == "בתוך הרעש":
            lines.append("כלומר אי אפשר לומר שהאימון הזה טוב יותר מהשיא.")
        if row.get("lenient_error") is not None:
            lines.append(f"בסרגל המקל: שיעור שגיאה {row['lenient_error']}% ({row['lenient_verdict']}).")
    else:
        lines.append("המדידה על השיעורים המלאים לא הושלמה.")
    if general and general_before:
        lines.append(f"עברית רגילה: {general['correct']} מילים נכונות מתוך {general['words']} "
                     f"(המנוע הרגיל: {general_before['correct']}).")
    elif general:
        lines.append(f"עברית רגילה: {general['correct']} מילים נכונות מתוך {general['words']}.")
    else:
        lines.append("העברית הרגילה לא נמדדה.")
    if big_line:
        lines.append(big_line)
    if gate_passed is True:
        lines.append("שער האיכות אישר את המנוע, והוא נוסף לרשימת הבחירה באתר.")
    elif gate_passed is False:
        reasons = [line.strip() for line in gate_output.splitlines() if line.strip().startswith("-")]
        lines.append("שער האיכות לא אישר את המנוע" + (": " + "; ".join(reasons) if reasons else "."))
    for problem in problems:
        lines.append(f"תקלה: {problem}")
    lines.append("המנוע שבשימוש לא הוחלף.")
    return "\n".join(lines)


MIN_RAM_GB = 4.5           # כלי המדידה עצמו דורש 4; המרווח מונע עצירה באמצע
MIN_GPU_MB = 1500          # המנוע המהיר תופס כגיגה אחת בכרטיס


def enough_room(ram_free_gb: float, gpu_free_mb: float, need_ram_gb: float = MIN_RAM_GB,
                need_gpu_mb: float = MIN_GPU_MB) -> bool:
    """האם יש מספיק זיכרון פנוי, במחשב ובכרטיס המסך, כדי למדוד בלי להעמיס על המחשב."""
    return ram_free_gb >= need_ram_gb and gpu_free_mb >= need_gpu_mb


def wait_for_room(minutes: float, read=None, sleep=time.sleep, say=print) -> bool:
    """ממתין שיתפנה זיכרון. בבדיקה חיה ב-01.12.2026 נשארו 3.1 גיגה פנויים (תוכנות שרטוט
    ואימון רצו יחד) והמדידה סירבה להתחיל; עדיף להמתין מאשר לסיים בלי מדידה."""
    if read is None:
        from night_train import free_ram_gb, gpu_state
        read = lambda: (free_ram_gb(), gpu_state().get("free_mb") or 0)    # noqa: E731
    deadline = time.time() + minutes * 60
    told = 0.0
    while True:
        ram, gpu = read()
        if enough_room(ram, gpu):
            return True
        if time.time() >= deadline:
            return False
        if time.time() - told >= 600:
            say(f"ממתין למדידה: {ram:.1f} גיגה זיכרון פנוי (נדרשים {MIN_RAM_GB}), "
                f"{gpu:.0f} מגה בכרטיס המסך (נדרשים {MIN_GPU_MB}). המדידה תתחיל לבד כשיתפנה מקום.")
            told = time.time()
        sleep(60)


def big_measurements() -> dict[str, dict]:
    """המדידה האחרונה על המדגם הגדול לכל מנוע, מתוך יומן המדידות."""
    from regression_check import read_journal
    found = {}
    for entry in read_journal():
        if entry.get("benchmark") == BIG_BENCHMARK:
            model = (entry.get("fields") or {}).get("model") or "ivrit-ai/whisper-large-v3-ct2"
            found[model] = entry
    return found


def measured_on_big() -> set[str]:
    return set(big_measurements())


def other_trained_jobs() -> list[str]:
    """ריצות אימון קודמות שיש להן מנוע מוכן."""
    try:
        return sorted(name for name in os.listdir(JOBS) if name.startswith("night-")
                      and os.path.isfile(os.path.join(JOBS, name, "ct2", "model.bin")))
    except OSError:
        return []


def wait_for_server(url: str, seconds: float) -> bool:
    import requests
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            if requests.get(url + "/health", timeout=3).ok:
                return True
        except Exception:
            pass
        time.sleep(2)
    return False


def main() -> int:
    if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, help="שם ריצת האימון")
    parser.add_argument("--quick", action="store_true", help="בדיקת הכלי עצמו: מודד מעט ואינו רושם דבר")
    parser.add_argument("--wait-minutes", type=float, default=480, help="כמה זמן להמתין שיתפנה זיכרון למדידה")
    args = parser.parse_args()

    job_dir = os.path.join(JOBS, args.job)
    ct2 = os.path.join(job_dir, "ct2")
    if not os.path.isfile(os.path.join(ct2, "model.bin")):
        print(f"אין מנוע מוכן בתיקייה {ct2}")
        return 2
    try:
        clips = json.load(io.open(os.path.join(job_dir, "progress.json"), encoding="utf-8")).get("dataset_size")
    except (OSError, ValueError):
        clips = None

    if not args.quick and not wait_for_room(args.wait_minutes):
        text = summary_text(args.job, None, None, None, None, "",
                            [f"לא התפנה מספיק זיכרון למדידה תוך {args.wait_minutes:.0f} דקות. "
                             f"המנוע שמור; להריץ שוב: python scripts/after_training.py --job {args.job}"])
        with io.open(os.path.join(job_dir, "מדידה.txt"), "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
        print(text)
        return 3

    url = f"http://127.0.0.1:{PORT}"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "WHISPER_SERVER_URL": url,
           "CHAI_MEASURE_MODEL": f"lora:{args.job}={ct2}",
           "WHISPER_ACTIVITY_DIR": job_dir}          # אות החיים של שרת המדידה לא מתערבב עם של הראשי
    server_log = io.open(os.path.join(job_dir, "measure-server.log"), "a", encoding="utf-8")
    server = subprocess.Popen([sys.executable, "server/transcribe_server.py", "--port", str(PORT), "--no-preload"],
                              cwd=HERE, env=env, stdout=server_log, stderr=subprocess.STDOUT)
    problems, gate_passed, gate_output = [], None, ""
    try:
        if not wait_for_server(url, 300):
            problems.append("שרת המדידה לא עלה תוך חמש דקות")
        else:
            big = [] if args.quick else big_general_steps(args.job, sys.executable, measured_on_big(),
                                                             other_trained_jobs())
            server_stopped = False
            for step in steps(args.job, sys.executable, quick=args.quick, clips=clips, big=big):
                if step.get("direct") and not server_stopped:
                    # המדגם הגדול נמדד בטעינה ישירה של המנוע. שרת המדידה כבר אינו נחוץ,
                    # וסגירתו מפנה את הזיכרון שהמדידה הזאת צריכה.
                    subprocess.run(["taskkill", "/PID", str(server.pid), "/T", "/F"], capture_output=True)
                    server_stopped = True
                    wait_for_room(args.wait_minutes)
                print(f"— {step['name']}")
                done = subprocess.run(step["command"], cwd=HERE, env=env, capture_output=True, text=True,
                                      encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
                tail = "\n".join(done.stdout.strip().splitlines()[-6:])
                print(tail)
                if step.get("may_refuse"):
                    gate_passed, gate_output = done.returncode == 0, done.stdout
                elif step.get("strict") and done.returncode != 0:
                    # המבחן הגדול מחזיר 0 גם כשהמנוע מתחת לשיא; כל קוד אחר הוא תקלה ונכתב בסיכום
                    problems.append(f"{step['name']}: {(done.stdout + done.stderr).strip().splitlines()[-1][:200] if (done.stdout + done.stderr).strip() else 'נכשל'}")
                elif done.returncode not in (0, 1):     # 1 = נמדד ונמצא מתחת לשיא; זו תוצאה, לא תקלה
                    problems.append(f"{step['name']}: {(done.stderr or tail).strip().splitlines()[-1][:200]}")
                    break
    finally:
        subprocess.run(["taskkill", "/PID", str(server.pid), "/T", "/F"], capture_output=True)
        server_log.close()

    names = run_names(args.job)
    row = general = general_before = None
    try:
        measured = json.load(io.open(os.path.join(PRIVATE, "dashboard", "measurements.json"), encoding="utf-8"))
        row = next((item for item in measured["rows"] if item["name"] == names["lessons"]), None)
    except (OSError, ValueError):
        pass
    for name, target in ((names["general"], "general"), ("עברית-רגילה-מהיר-היום", "before")):
        try:
            loaded = json.load(io.open(os.path.join(PRIVATE, "server-checks", name + ".json"), encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if target == "general":
            general = loaded
        else:
            general_before = loaded
    if args.quick:
        print("בדיקת הכלי הסתיימה" + (": " + "; ".join(problems) if problems else " בלי תקלות") + ". דבר לא נרשם.")
        for name in (names["general"],):
            path = os.path.join(PRIVATE, "server-checks", name + ".json")
            if os.path.exists(path):
                os.remove(path)                      # מדידה חלקית לא נשארת תחת שם של מדידה מלאה
        return 0 if not problems else 1
    measured_big = big_measurements()
    big_line = big_general_verdict(measured_big.get(f"lora:{args.job}"), measured_big.get(BASE_ENGINE))
    big_test_line = big_test_verdict(names["lessons"])
    if big_test_line:
        big_line = (big_line + "\n" if big_line else "") + big_test_line
    text = summary_text(args.job, row, general, general_before, gate_passed, gate_output, problems, big_line)
    with io.open(os.path.join(job_dir, "מדידה.txt"), "w", encoding="utf-8") as handle:
        handle.write(text + "\n")
    print()
    print(text)
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
