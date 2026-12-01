# -*- coding: utf-8 -*-
"""ניסוי של מודל שפה מקומי וחינמי כמתקן, שממתין בתור עד שכרטיס המסך מתפנה.

למה לחכות: אימון ומדידות אחרות משתמשים באותו כרטיס מסך. הרצה במקביל הייתה משהה את
האימון ומשבשת את מדידות המהירות של האחרים. לכן הניסוי הזה רץ אחרון, לבד.

מה נמדד: אותם שלושה שיעורים (12,716 מילים) שעליהם נמדדו שאר הניסויים של 01.12.2026,
מאותו תמלול מקור ("מדויק") ובאותה הנחיה. נקודות ההשוואה:
  בלי תיקון: 8,877 מילים נכונות. עם התיקון החזק שבענן: 11,868.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from decoding_experiment import read_machine  # noqa: E402

LESSONS = ("general_151849", "general_303619", "israeli_310660")

# המודל יושב בדיסק החיצוני ונטען ישירות מהנתיב, כי בכונן הראשי כמעט לא נשאר מקום.
# אין ליצור אליו הפניה ממחסן המודלים: ב-29.11.2026 הפניות כאלה תקעו את כל המחשב.
MODEL_ON_EXTERNAL_DISK = r"D:\ai\מודלים-לתיקון\DictaLM-3.0-1.7B-Instruct-W4A16"
MODEL_IN_SHARED_STORE = "dicta-il/DictaLM-3.0-1.7B-Instruct-W4A16"


def default_model(exists=os.path.isdir) -> str:
    """הנתיב בדיסק החיצוני אם הוא מחובר, אחרת השם במחסן המשותף."""
    return MODEL_ON_EXTERNAL_DISK if exists(MODEL_ON_EXTERNAL_DISK) else MODEL_IN_SHARED_STORE
OTHERS = ("decoding_experiment.py",)          # מי שעוד צריך את הכרטיס לפנינו, מלבד מה ש-read_machine מזהה


def others_running() -> list[str]:
    import psutil
    found = set()
    me = os.getpid()
    for process in psutil.process_iter(["pid", "cmdline"]):
        if process.info["pid"] == me:
            continue
        line = " ".join(process.info.get("cmdline") or [])
        found.update(name for name in OTHERS if name in line)
    return sorted(found)


def why_not_now(state: dict, others: list[str], gpu_free_mb: int) -> list[str]:
    """למה אי אפשר להתחיל עכשיו. רשימה ריקה פירושה שהכרטיס פנוי והתור התרוקן."""
    reasons = []
    busy = sorted(set(state.get("busy_scripts") or []) | set(others))
    if busy:
        reasons.append("רץ עכשיו: " + ", ".join(busy))
    free = state.get("gpu_free_mb")
    if free is not None and free < gpu_free_mb:
        reasons.append(f"בכרטיס המסך פנויים {free} מגה (נדרשים {gpu_free_mb})")
    return reasons


def say(text: str) -> None:
    print(f"[{dt.datetime.now():%H:%M}] {text}", flush=True)


def trials(small_model: str) -> list[tuple[str, str]]:
    """הניסויים לפי הסדר: (המודל, שם המדידה). הבינוני ראשון, כי הוא המחובר לאתר והחזק מבין השניים."""
    return [("ollama:dicta-12b", "ניסוי-דיקטה-בינוני"), (small_model, "ניסוי-דיקטה-קטן")]


def trial_command(model: str, save: str, max_tokens: int) -> list[str]:
    command = [sys.executable, os.path.join(HERE, "scripts", "llm_correct_benchmark.py"),
               "--set", "daf-yomi", "--from", "מדויק", "--save", save, "--no-table",
               "--local-model", model, "--max-tokens", str(max_tokens)]
    for lesson in LESSONS:
        command += ["--lesson", lesson]
    return command


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--small-model", default=default_model())
    parser.add_argument("--wait-hours", type=float, default=30)
    parser.add_argument("--gpu-free-mb", type=int, default=3500)
    parser.add_argument("--max-tokens", type=int, default=6000)
    args = parser.parse_args()

    deadline = time.time() + args.wait_hours * 3600
    told = 0.0
    quiet_rounds = 0
    while True:
        reasons = why_not_now(read_machine(), others_running(), args.gpu_free_mb)
        quiet_rounds = 0 if reasons else quiet_rounds + 1
        if quiet_rounds >= 3:                 # שלוש בדיקות רצופות, כדי לא להתחיל ברווח קצר בין שתי מדידות
            break
        if time.time() > deadline:
            say("הזמן אזל והכרטיס לא התפנה. הניסוי לא רץ.")
            return 2
        if reasons and time.time() - told > 900:
            say("ממתין בתור: " + "; ".join(reasons))
            told = time.time()
        time.sleep(60)

    worst = 0
    for model, save in trials(args.small_model):
        say(f"הכרטיס פנוי. מתחיל את הניסוי {save} עם {model}.")
        code = subprocess.run(trial_command(model, save, args.max_tokens), cwd=HERE,
                              stdin=subprocess.DEVNULL).returncode
        say(f"{save}: הסתיים." if code == 0 else f"{save}: נכשל (קוד {code}). ממשיך לניסוי הבא.")
        worst = max(worst, code)
    return worst


if __name__ == "__main__":
    sys.exit(main())
