# -*- coding: utf-8 -*-
"""אימון לילה של המנוע על שיעורי גמרא — מהפעלה אחת ועד תוצאה בבוקר.

התסריט נועד לרוץ בלי השגחה, ולכן כל מה שעלול להשתבש נבדק מראש או מטופל:

  לפני שמתחילים
    * יש מספיק מקום בכונן, מספיק זיכרון, והמחשב מחובר לחשמל.
    * חומר האימון והמנוע כבר במחשב — שום דבר אינו מורד באמצע הלילה.
    * כרטיס המסך פנוי. אם תוכנות אחרות מחזיקות אותו, התסריט ממתין עד שייסגרו,
      ואינו נוגע בהן.

  בזמן האימון
    * המחשב אינו נרדם.
    * תקרת זיכרון על הכרטיס: חריגה מסתיימת בשגיאה, ולא בתקיעה של כל המחשב.
    * אם המנה אינה נכנסת לזיכרון — ניסיון חוזר במנה קטנה יותר.
    * מצב הכרטיס והסוללה נרשם כל שתי דקות. במחשב הזה המטען אינו מספיק לכרטיס
      בעומס מלא, והסוללה מתרוקנת גם בחיבור לחשמל; אם היא יורדת מתחת לסף, האימון
      נעצר בצורה מסודרת ושומר את מה שהושג.
    * בשעה שנקבעה האימון נעצר בצורה מסודרת, גם אם לא סיים את כל החומר.

  בסוף
    * מדידה לפני ואחרי על שיעורים שלא השתתפו באימון, באותם תנאים בדיוק.
    * המנוע החדש נשמר לצד המנוע הרגיל, שאינו משתנה.
    * סיכום בעברית בקובץ ‎תוצאה.txt‎ בתיקיית הריצה.

שימוש:
    python scripts/night_train.py --until 06:30
"""
from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(HERE, "benchmark_private", "daf-yomi-train")
JOBS_DIR = os.path.join(HERE, "server", "lora_runs", "jobs")
BASE_MODEL = "ivrit-ai/whisper-large-v3-turbo"
HF_HUB = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")
# מנועים שמשמשים רק לאימון הועברו לדיסק החיצוני (01.12.2026), כי הכונן הראשי כמעט מלא.
# הם נטענים משם בנתיב ישיר. אין ליצור הפניה מהמחסן הראשי אל הדיסק הזה.
EXTERNAL_HUB = r"D:\huggingface-cache\hub"

# מנה וצבירה: קודם מנה של 2, ואם הזיכרון אינו מספיק — מנה של 1. המכפלה זהה (16),
# כך שהאימון עצמו שקול ורק המהירות משתנה.
BATCH_PLANS = [(2, 8), (1, 16)]
# זמן שמור למדידה שלפני האימון, להערכה הסופית, לשמירה ולהמרה. על כרטיס חנוק כל
# מדידה של 102 קטעי הבדיקה עלולה לקחת כ-20 דקות.
FINISH_RESERVE_HOURS = 1.0


# ── חישובים טהורים (נבדקים בבדיקות) ───────────────────────────────────

def hours_until(now: dt.datetime, clock: str) -> float:
    """כמה שעות מעכשיו ועד השעה הנקובה (‎HH:MM‎), בפעם הבאה שהיא מגיעה."""
    hour, minute = (int(part) for part in clock.split(":"))
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += dt.timedelta(days=1)
    return (target - now).total_seconds() / 3600


def training_budget(total_hours: float, reserve: float = FINISH_RESERVE_HOURS) -> float:
    """כמה מהזמן מוקצה לאימון עצמו, אחרי הזמן השמור לסיום."""
    return max(0.0, total_hours - reserve)


def parse_gpu_state(line: str) -> dict:
    """שורה אחת של כלי הכרטיס ← מילון. מחזיר ריק אם הפלט אינו כצפוי."""
    names = ("free_mb", "used_mb", "total_mb", "power_w", "clock_mhz", "temp_c", "util_pct")
    parts = [part.strip() for part in line.strip().split(",")]
    if len(parts) != len(names):
        return {}
    state = {}
    for name, part in zip(names, parts):
        try:
            state[name] = float(part.split()[0])
        except (ValueError, IndexError):
            state[name] = None
    return state


def is_out_of_memory(error_text: str) -> bool:
    text = (error_text or "").lower()
    return "out of memory" in text or "cuda oom" in text or "outofmemoryerror" in text


def next_move(done: bool, error: str, plan_index: int, plan_count: int, resumes: int,
              max_resumes: int, hours_left: float, has_checkpoint: bool, paused: bool = False) -> str:
    """מה עושים אחרי ניסיון אימון. מחזיר אחת מ: השהיה, סיום, מנה קטנה, המשך, סגירה, ויתור.

    * הושהה לבקשת המשתמש — השהיה: ממתינים שיבקש להמשיך, ואז ממשיכים מאותו צעד.
      זו אינה נפילה, ולכן אינה נספרת בניסיונות ואינה מקטינה את המנה.

    * הצליח — סיום.
    * הזיכרון בכרטיס לא הספיק, ויש מנה קטנה יותר — עוברים אליה (וממשיכים מנקודת הביניים).
    * נפל מסיבה אחרת, יש זמן ועוד לא מיצינו את הניסיונות — ממשיכים מנקודת הביניים.
      כך נפילה רגעית (למשל מחסור זיכרון כשתוכנה אחרת נפתחת) עולה דקה ולא לילה.
    * אי אפשר להמשיך, אבל יש נקודת ביניים — סוגרים: מודדים, שומרים וממירים את מה
      שכבר נלמד, כדי שבבוקר יהיה מנוע ולא רק הודעת שגיאה.
    * אחרת — ויתור.
    """
    if paused:
        return "השהיה"
    if done:
        return "סיום"
    can_continue = hours_left >= 0.2
    if is_out_of_memory(error) and plan_index + 1 < plan_count and can_continue:
        return "מנה קטנה"
    if can_continue and resumes < max_resumes and not is_out_of_memory(error):
        return "המשך"
    return "סגירה" if has_checkpoint else "ויתור"


# ── השהיה והמשך ──────────────────────────────────────────────────────

def pause_file(job_dir: str) -> str:
    return os.path.join(job_dir, "PAUSE")


# ── פינוי אוטומטי של כרטיס המסך ──────────────────────────────────────
#
# העבודה של המשתמש קודמת לאימון. כשתוכנה אחרת (שרטוט, הדמיה) צריכה את כרטיס
# המסך והזיכרון הפנוי בו כמעט אוזל, כל הקצאה נוספת גולשת לזיכרון הרגיל של המחשב
# והכול מאט בצורה קיצונית — גם התוכנה של המשתמש. לכן האימון משהה את עצמו, מפנה
# את הכרטיס, וחוזר לבד כשיש שוב מקום.

YIELD_MARGIN_MB = 600      # חוזרים רק כשיש מקום לאימון ועוד מרווח, כדי לא להשהות ולחזור לסירוגין


def should_yield_card(free_mb_samples: list, floor_mb: float) -> bool:
    """האם לפנות את הכרטיס: שתי קריאות רצופות מתחת לרצפה. קריאה בודדת יכולה להיות רגעית."""
    if floor_mb <= 0 or len(free_mb_samples) < 2:
        return False
    return all(sample is not None and sample < floor_mb for sample in free_mb_samples[-2:])


def can_take_card_back(free_mb: float, need_mb: float, margin_mb: float = YIELD_MARGIN_MB) -> bool:
    """האם יש שוב מקום לאימון. נדרש יותר ממה שנדרש כדי להתחיל, אחרת האימון יחזור ויושהה מיד."""
    return free_mb >= need_mb + margin_mb


def pause_is_automatic(job_dir: str) -> bool:
    """השהיה שהתסריט יזם בעצמו מסתיימת לבד. השהיה שהמשתמש ביקש מסתיימת רק כשהוא מבקש."""
    try:
        with io.open(pause_file(job_dir), encoding="utf-8") as handle:
            return handle.read().strip() == "auto"
    except OSError:
        return False


def latest_job(jobs_dir: str) -> str | None:
    """תיקיית ריצת האימון האחרונה (לפי השם, שמתחיל בתאריך ובשעה). None אם אין."""
    try:
        names = sorted(name for name in os.listdir(jobs_dir)
                       if name.startswith("night-") and os.path.isdir(os.path.join(jobs_dir, name)))
    except OSError:
        return None
    return os.path.join(jobs_dir, names[-1]) if names else None


def script_is_alive(job_dir: str, now: float, fresh_seconds: float = 240) -> bool:
    """האם תסריט האימון פועל: הוא כותב את מצבו לקובץ לפחות פעם בשתי דקות."""
    try:
        with io.open(os.path.join(job_dir, "night_status.json"), encoding="utf-8") as handle:
            return now - float(json.load(handle).get("time") or 0) <= fresh_seconds
    except (OSError, ValueError):
        return False


def request_pause(job_dir: str, now: float) -> str:
    """מבקש השהיה. מחזיר משפט למשתמש שאומר מה יקרה."""
    try:
        status = json.load(io.open(os.path.join(job_dir, "progress.json"), encoding="utf-8")).get("status")
    except (OSError, ValueError):
        status = None
    if status == "done":
        return "האימון כבר הסתיים. אין מה להשהות."
    io.open(pause_file(job_dir), "w").close()
    if not script_is_alive(job_dir, now):
        return ("בקשת ההשהיה נרשמה, אבל תסריט האימון אינו פועל כרגע. "
                "מה שנלמד עד עכשיו שמור, וההפעלה הבאה תמשיך מאותה נקודה.")
    return ("האימון ייעצר בתוך כחצי דקה, בסוף הצעד הנוכחי. המקום המדויק נשמר, וכרטיס המסך מתפנה. "
            "כדי להמשיך מאותה נקודה: להפעיל את \"המשך אימון\".")


def request_continue(job_dir: str, now: float) -> str:
    """מבטל את ההשהיה. מחזיר משפט למשתמש שאומר מה יקרה."""
    was_paused = os.path.exists(pause_file(job_dir))
    if was_paused:
        os.remove(pause_file(job_dir))
    if not script_is_alive(job_dir, now):
        return ("ההשהיה בוטלה, אבל תסריט האימון אינו פועל כרגע (למשל אחרי הפעלה מחדש של המחשב). "
                "צריך להפעיל אותו שוב, והוא ימשיך מהנקודה השמורה ולא מההתחלה.")
    if not was_paused:
        return "האימון אינו מושהה. אין מה להמשיך."
    return "האימון ימשיך בתוך כדקה מאותה נקודה שבה נעצר, ברגע שיהיה מקום בכרטיס המסך."


def wait_while_paused(job_dir: str, sleep=time.sleep, on_tick=None, tick_seconds: float = 15) -> None:
    """ממתין כל עוד יש בקשת השהיה. on_tick נקרא בכל סיבוב, כדי שהמצב שנכתב לקובץ יישאר טרי."""
    while os.path.exists(pause_file(job_dir)):
        if on_tick:
            on_tick()
        sleep(tick_seconds)


def tell_user(text: str) -> None:
    """חלונית הודעה בעברית. המסוף מציג עברית בסדר הפוך, ולכן לא מדפיסים אליו."""
    try:
        # 0x40 סימן מידע, 0x00080000 יישור לימין, 0x00100000 קריאה מימין לשמאל
        ctypes.windll.user32.MessageBoxW(None, text, "אימון המנוע", 0x40 | 0x00080000 | 0x00100000)
    except Exception:
        try:
            print(text)
        except Exception:
            pass


def battery_needs_stop(percent: float | None, plugged: bool | None, floor: float) -> bool:
    """לעצור רק כשיש קריאה אמינה והסוללה באמת נמוכה. בלי קריאה — לא עוצרים."""
    if percent is None:
        return False
    return percent < floor


NOT_MEASURED_YET = ("מה עדיין לא נבדק: המנוע החדש לא נמדד על 11 שיעורי המבחן המלאים ולא על\n"
                    "מבחן העברית הרגילה. עד אז אין להחליף בו את המנוע שבשימוש.")


def with_measurement(summary: str, measurement: str) -> str:
    """מצרף לסיכום האימון את המדידה שנעשתה בסופו, ומסיר את המשפט "עוד לא נמדד" שכבר אינו נכון."""
    return summary.replace(NOT_MEASURED_YET, "").rstrip() + "\n\n" + measurement.strip()


def summary_text(progress: dict, plan: tuple[int, int], samples: list[dict]) -> str:
    """הסיכום שייקרא בבוקר. בעברית, עם מספרים מוחלטים ועם מה שלא נבדק."""
    lines = ["סיכום אימון הלילה", "=" * 40]
    status = progress.get("status")
    if status != "done":
        lines.append(f"האימון לא הסתיים כראוי. מצב: {status}.")
        if progress.get("error"):
            lines.append(f"השגיאה: {str(progress['error'])[:400]}")
        return "\n".join(lines)

    before, after = progress.get("wer_before"), progress.get("wer_after")
    lines.append(f"קטעי אימון: {progress.get('dataset_size', '?')} | "
                 f"קטעי בדיקה שלא השתתפו באימון: {progress.get('eval_sample_count', '?')}")
    lines.append(f"צעדי עדכון שבוצעו: {progress.get('current_step', '?')} מתוך {progress.get('total_steps', '?')} "
                 f"(מנה {plan[0]}, צבירה {plan[1]})")
    if progress.get("stopped_early"):
        lines.append("האימון נעצר בצורה מסודרת לפני סוף החומר (הזמן נגמר או שהתבקשה עצירה).")
    if before is not None and after is not None:
        change = after - before
        lines.append("")
        lines.append(f"שיעור שגיאה במילים לפני האימון: {before:.2f}%")
        lines.append(f"שיעור שגיאה במילים אחרי האימון:  {after:.2f}%")
        if change < -0.5:
            lines.append(f"שיפור של {-change:.2f} נקודות.")
        elif change > 0.5:
            lines.append(f"נסיגה של {change:.2f} נקודות — המנוע החדש גרוע יותר על קטעי הבדיקה.")
        else:
            lines.append("אין שינוי של ממש (פחות מחצי נקודה).")
    else:
        lines.append("לא התקבלה מדידה של לפני ואחרי.")

    if progress.get("ct2_model_path"):
        lines.append("")
        lines.append(f"המנוע החדש (בצורה שהשרת מריץ): {progress['ct2_model_path']}")
    lines.append(f"התוספת עצמה: {progress.get('adapter_path', '?')}")

    powers = [row["gpu"].get("power_w") for row in samples if row.get("gpu") and row["gpu"].get("power_w")]
    clocks = [row["gpu"].get("clock_mhz") for row in samples if row.get("gpu") and row["gpu"].get("clock_mhz")]
    charges = [row["battery"] for row in samples if row.get("battery") is not None]
    if powers:
        lines.append("")
        lines.append(f"כרטיס המסך בזמן האימון: הספק ממוצע {sum(powers) / len(powers):.0f} ואט, "
                     f"תדר ממוצע {sum(clocks) / max(1, len(clocks)):.0f} מגהרץ.")
        if clocks and sum(clocks) / len(clocks) < 600:
            lines.append("הכרטיס היה חנוק רוב הזמן (פחות מחמישית מהמהירות שלו), ולכן האימון כיסה מעט חומר.")
            lines.append("זו מגבלה של המחשב והמטען, לא של השיטה. על כרטיס שכור אותו אימון מהיר בהרבה.")
    if charges:
        lines.append(f"סוללה: התחילה ב-{charges[0]:.0f}% והסתיימה ב-{charges[-1]:.0f}%.")

    lines.append("")
    lines.append(NOT_MEASURED_YET)
    return "\n".join(lines)


# ── מצב המחשב ─────────────────────────────────────────────────────────

def gpu_state() -> dict:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free,memory.used,memory.total,power.draw,clocks.gr,"
                           "temperature.gpu,utilization.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=20).stdout
        return parse_gpu_state(out.splitlines()[0]) if out.strip() else {}
    except Exception:
        return {}


def battery_state() -> tuple[float | None, bool | None]:
    try:
        import psutil
        battery = psutil.sensors_battery()
        return (battery.percent, battery.power_plugged) if battery else (None, None)
    except Exception:
        return None, None


def free_ram_gb() -> float:
    import psutil
    return psutil.virtual_memory().available / 2 ** 30


def keep_awake(on: bool) -> None:
    """מונע מהמחשב להירדם בזמן האימון. סגירת המכסה עדיין מרדימה אותו."""
    try:
        flags = 0x80000000 | (0x00000001 if on else 0)      # רציף + המערכת נדרשת
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:
        pass


def snapshot_with_weights(hub: str, name: str) -> str:
    """התיקייה של המנוע בתוך מחסן, בצורה שמתאימה לאימון. ריק אם איננה שם."""
    folder = os.path.join(hub, "models--" + name.replace("/", "--"), "snapshots")
    if not os.path.isdir(folder):
        return ""
    for snap in sorted(os.listdir(folder)):
        if os.path.exists(os.path.join(folder, snap, "model.safetensors")):
            return os.path.join(folder, snap)
    return ""


def model_in_store(name: str) -> bool:
    return bool(snapshot_with_weights(HF_HUB, name))


def resolve_base_model(name: str, hubs: tuple[str, ...] = (HF_HUB, EXTERNAL_HUB)) -> str:
    """מה מעבירים לאימון כמנוע בסיסי: השם, אם המנוע במחסן הראשי; אחרת הנתיב שלו בדיסק החיצוני.

    ריק כשהמנוע אינו באף אחד מהם (למשל כשהדיסק החיצוני מנותק) — ואז האימון לא מתחיל,
    במקום לנסות להוריד שלושה גיגה לכונן שכמעט מלא.
    """
    if os.path.isdir(name):
        return name
    for index, hub in enumerate(hubs):
        found = snapshot_with_weights(hub, name)
        if found:
            return name if index == 0 else found
    return ""


def has_checkpoint(checkpoints_dir: str) -> bool:
    if not os.path.isdir(checkpoints_dir):
        return False
    return any(name.startswith("checkpoint-") and
               os.path.isfile(os.path.join(checkpoints_dir, name, "trainer_state.json"))
               for name in os.listdir(checkpoints_dir))


STATUS_FILE = {"path": ""}       # נקבע כשתיקיית הריצה ידועה


def say(text: str) -> None:
    """מדפיס למסוף, ורושם את אותו משפט לקובץ שדוח ההתקדמות מציג.

    המסוף מציג עברית בסדר הפוך, ולכן המשתמש קורא את המצב בדוח ולא כאן.
    """
    print(f"[{dt.datetime.now():%H:%M:%S}] {text}", flush=True)
    if STATUS_FILE["path"]:
        try:
            with io.open(STATUS_FILE["path"], "w", encoding="utf-8") as handle:
                json.dump({"time": time.time(), "text": text}, handle, ensure_ascii=False)
        except OSError:
            pass


# ── המהלך עצמו ────────────────────────────────────────────────────────

def preflight(args) -> list[str]:
    """כל מה שחייב להיות תקין לפני שמתחילים. מחזיר רשימת בעיות (ריקה = תקין)."""
    problems = []
    for name in ("train.jsonl", "dev.jsonl"):
        if not os.path.exists(os.path.join(DATA_DIR, name)):
            problems.append(f"חסר קובץ חומר האימון {name}. להריץ קודם: scripts/prepare_lesson_training.py")
    if not resolve_base_model(args.base_model):
        problems.append(f"המנוע {args.base_model} אינו במחסן המשותף ולא בדיסק החיצוני "
                        f"({EXTERNAL_HUB}) בצורה שמתאימה לאימון. האם הדיסק החיצוני מחובר?")
    free_disk = shutil.disk_usage(HERE).free / 2 ** 30
    if free_disk < args.min_disk_gb:
        problems.append(f"בכונן נשארו {free_disk:.1f} גיגה, נדרשים לפחות {args.min_disk_gb:.0f}")
    if not gpu_state():
        problems.append("כרטיס המסך אינו מגיב לכלי הבדיקה שלו")
    return problems


def resources_ready(gpu_free_mb: float, ram_free_gb: float, need_gpu_mb: float, need_ram_gb: float,
                    plugged: bool | None = True) -> bool:
    """האם אפשר להתחיל: מספיק זיכרון פנוי בכרטיס המסך ובמחשב, והמחשב מחובר לחשמל.

    על סוללה לא מתחילים — הכרטיס צורך יותר ממה שהסוללה מחזיקה לאימון שלם. כשאין
    קריאה של מצב החשמל (None) לא חוסמים, כי במחשב נייח אין סוללה לקרוא.
    """
    return plugged is not False and gpu_free_mb >= need_gpu_mb and ram_free_gb >= need_ram_gb


def wait_for_resources(args) -> bool:
    """ממתין עד שיש מספיק זיכרון פנוי בכרטיס ובמחשב, ושהמחשב מחובר לחשמל.

    אינו סוגר ואינו נוגע בתוכנות אחרות. הזיכרון מתפנה כשהמשתמש סוגר את תוכנות
    השרטוט, והחשמל מתחבר כשהוא מחבר את המטען — בשני המקרים ממתינים, ולא נכשלים
    בבדיקה המקדימה. כך אימון שהופעל כשהמחשב על סוללה מתחיל לבד ברגע שמחברים.
    """
    deadline = time.time() + args.wait_minutes * 60
    told = 0.0
    while True:
        gpu_free = gpu_state().get("free_mb") or 0
        ram = free_ram_gb()
        plugged = battery_state()[1]
        if resources_ready(gpu_free, ram, args.min_gpu_free_mb, args.min_ram_gb, plugged):
            say(f"יש מקום: {gpu_free:.0f} מגה פנויים בכרטיס, {ram:.1f} גיגה זיכרון פנוי.")
            return True
        if time.time() >= deadline:
            say(f"המשאבים לא התפנו תוך {args.wait_minutes} דקות "
                f"(כרטיס: {gpu_free:.0f} מגה, זיכרון: {ram:.1f} גיגה). מוותר.")
            return False
        if plugged is False and time.time() - told >= 120:
            say("ממתין: המחשב אינו מחובר לחשמל. האימון יתחיל לבד כשיחובר המטען.")
            told = time.time()
        if time.time() - told >= 120:
            say(f"ממתין: בכרטיס {gpu_free:.0f} מגה פנויים (נדרשים {args.min_gpu_free_mb}), "
                f"זיכרון {ram:.1f} גיגה (נדרשים {args.min_ram_gb:.0f}). "
                f"האימון יתחיל לבד כשיתפנה מקום (תוכנות השרטוט מחזיקות את הכרטיס).")
            told = time.time()
        time.sleep(30)


def keep_status_fresh(path: str, now: float) -> None:
    """מעדכן את השעה שבקובץ המצב בלי לשנות את המשפט שבו.

    התסריט כותב לקובץ רק כשיש לו מה לומר, ובזמן אימון הוא שותק שעות. בלי העדכון
    הזה, מי ששואל "האם התסריט חי?" קיבל תשובה שלילית בדיוק כשהאימון רץ — וההודעה
    למשתמש אמרה שהתסריט אינו פועל (נתפס בבדיקה חיה ב-01.12.2026).
    """
    try:
        with io.open(path, encoding="utf-8") as handle:
            status = json.load(handle)
        status["time"] = now
        temporary = path + ".tmp"
        with io.open(temporary, "w", encoding="utf-8") as handle:
            json.dump(status, handle, ensure_ascii=False)
        os.replace(temporary, path)
    except (OSError, ValueError):
        pass


def monitor(job_dir: str, stop: threading.Event, samples: list[dict], battery_floor: float,
            yield_below_mb: float = 0) -> None:
    """רושם כל שתי דקות את מצב הכרטיס והסוללה, ומבקש עצירה אם הסוללה נמוכה מדי.

    בין הרישומים, כל חצי דקה, בודק אם תוכנה אחרת צריכה את כרטיס המסך, ואם כן משהה
    את האימון (ראה should_yield_card).
    """
    path = os.path.join(job_dir, "night_log.jsonl")
    free_samples: list = []
    rounds = 0
    while not stop.wait(30):
        rounds += 1
        free_samples = (free_samples + [gpu_state().get("free_mb")])[-2:]
        if should_yield_card(free_samples, yield_below_mb) and not os.path.exists(pause_file(job_dir)):
            with io.open(pause_file(job_dir), "w", encoding="utf-8") as handle:
                handle.write("auto")
            say(f"תוכנה אחרת צריכה את כרטיס המסך (נשארו {free_samples[-1]:.0f} מגה פנויים). "
                f"משהה את האימון ומפנה את הכרטיס. האימון ימשיך לבד כשיתפנה מקום.")
            free_samples = []
        if rounds % 4:
            continue
        keep_status_fresh(os.path.join(job_dir, "night_status.json"), time.time())
        percent, plugged = battery_state()
        row = {"time": dt.datetime.now().isoformat(timespec="seconds"), "gpu": gpu_state(),
               "battery": percent, "plugged": plugged, "ram_free_gb": round(free_ram_gb(), 1)}
        samples.append(row)
        try:
            with io.open(path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError:
            pass
        if battery_needs_stop(percent, plugged, battery_floor):
            say(f"הסוללה ירדה ל-{percent:.0f}%. מבקש מהאימון לעצור בצורה מסודרת ולשמור את מה שהושג.")
            io.open(os.path.join(job_dir, "STOP"), "w").close()


def run_training(args, job_name: str, plan: tuple[int, int], hours: float) -> tuple[int, dict]:
    job_dir = os.path.join(JOBS_DIR, job_name)
    os.makedirs(job_dir, exist_ok=True)
    stop_file = os.path.join(job_dir, "STOP")
    if os.path.exists(stop_file):
        os.remove(stop_file)
    command = [sys.executable, os.path.join(HERE, "server", "train_lora.py"),
               "--dataset", os.path.join(DATA_DIR, "train.jsonl"),
               "--eval-dataset", os.path.join(DATA_DIR, "dev.jsonl"),
               "--base-model", resolve_base_model(args.base_model) or args.base_model,
               "--job-name", job_name, "--output-dir", JOBS_DIR,
               "--epochs", str(args.epochs), "--batch-size", str(plan[0]), "--grad-accum", str(plan[1]),
               "--lazy-features", "--timestamps-prob", str(args.timestamps_prob),
               "--gpu-memory-fraction", str(args.gpu_fraction), "--max-hours", f"{hours:.3f}",
               "--merge-and-convert"]
    if args.clips:
        command += ["--max-samples", str(args.clips)]
    if args.save_memory:
        command += ["--save-memory"]
    # שמירה כל כמה דקות, והמשך מנקודת הביניים האחרונה אם יש כזאת. בלי נקודת ביניים
    # האפשרות אינה עושה דבר, ולכן היא דלוקה תמיד.
    command += ["--save-steps", str(args.save_steps), "--resume"]
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "PYTHONIOENCODING": "utf-8"}   # שום הורדה באמצע הלילה
    with io.open(os.path.join(job_dir, "stdout.log"), "a", encoding="utf-8") as log:
        code = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, env=env, cwd=HERE).returncode
    try:
        progress = json.load(io.open(os.path.join(job_dir, "progress.json"), encoding="utf-8"))
    except Exception:
        progress = {"status": "failed", "error": "לא נוצר קובץ התקדמות"}
    return code, progress


def main() -> int:
    # בהפעלה בלי חלון (לחיצה כפולה) אין לאן להדפיס. משנים את הקידוד במקום, בלי לעטוף
    # מחדש: עטיפה חדשה סוגרת את הערוץ המקורי כשהיא מתפנה.
    if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--pause", action="store_true",
                        help="להשהות את האימון שרץ: שומר את המקום המדויק ומפנה את כרטיס המסך")
    parser.add_argument("--continue", dest="resume_paused", action="store_true",
                        help="להמשיך אימון מושהה מאותה נקודה")
    parser.add_argument("--until", default="06:30", help="השעה שבה הכול צריך להיות גמור, בצורת HH:MM")
    parser.add_argument("--base-model", default=BASE_MODEL)
    parser.add_argument("--epochs", type=int, default=3, help="כמה מעברים על החומר מתוכננים (הזמן עלול לקצר)")
    parser.add_argument("--clips", type=int, default=0, help="כמה קטעי אימון לכל היותר (0 = כל מה שהוכן)")
    parser.add_argument("--timestamps-prob", type=float, default=0.4)
    parser.add_argument("--gpu-fraction", type=float, default=0.8, help="תקרת הזיכרון בכרטיס לתהליך האימון")
    parser.add_argument("--min-gpu-free-mb", type=int, default=6000)
    parser.add_argument("--min-ram-gb", type=float, default=5.0)
    parser.add_argument("--min-disk-gb", type=float, default=6.0)
    parser.add_argument("--battery-floor", type=float, default=12.0, help="מתחת לאחוז הזה האימון נעצר ושומר")
    parser.add_argument("--wait-minutes", type=int, default=360, help="כמה זמן להמתין שהכרטיס יתפנה")
    parser.add_argument("--save-memory", action="store_true",
                        help="מצב חיסכון בזיכרון הכרטיס: מאפשר לאמן גם כשתוכנות אחרות מחזיקות חלק ממנו. "
                             "נמדד: כ-2 גיגה במנה של 1, 1.5 שניות לקטע")
    parser.add_argument("--save-steps", type=int, default=20, help="שמירת נקודת ביניים כל כמה צעדי עדכון")
    parser.add_argument("--yield-below-mb", type=int, default=400,
                        help="כשנשארים בכרטיס פחות מזה, האימון משהה את עצמו ומפנה אותו לתוכנות אחרות (0 = כבוי)")
    parser.add_argument("--no-measure", action="store_true",
                        help="לא למדוד את המנוע בסוף האימון (ברירת המחדל: למדוד ולפסוק מול השיא)")
    parser.add_argument("--max-resumes", type=int, default=8, help="כמה פעמים להמשיך אחרי נפילה")
    parser.add_argument("--data-dir", default="", help="תיקיית חומר האימון (ברירת מחדל: benchmark_private/daf-yomi-train)")
    parser.add_argument("--job-name", default="",
                        help="שם הריצה. שם של ריצה קיימת ממשיך אותה מנקודת הביניים האחרונה שלה")
    args = parser.parse_args()
    if args.data_dir:
        # חומר האימון יכול לשבת בדיסק החיצוני (נתיב ישיר, בלי הפניה מהכונן הראשי). התוצאה זהה;
        # רק נקודות השמירה של האימון נשארות בכונן הראשי (03.12.2026).
        global DATA_DIR
        DATA_DIR = os.path.abspath(args.data_dir)

    if args.pause or args.resume_paused:
        target = os.path.join(JOBS_DIR, args.job_name) if args.job_name else latest_job(JOBS_DIR)
        if not target or not os.path.isdir(target):
            tell_user("לא נמצאה ריצת אימון.")
            return 2
        tell_user(request_pause(target, time.time()) if args.pause else request_continue(target, time.time()))
        return 0

    job_name = args.job_name or f"night-{dt.datetime.now():%Y%m%d-%H%M}"
    os.makedirs(os.path.join(JOBS_DIR, job_name), exist_ok=True)
    STATUS_FILE["path"] = os.path.join(JOBS_DIR, job_name, "night_status.json")
    say(f"אימון לילה '{job_name}'. הכול אמור להיות גמור עד {args.until}.")

    problems = preflight(args)
    if problems:
        say("אי אפשר להתחיל:")
        for problem in problems:
            say("  • " + problem)
        return 2
    say("הבדיקות המקדימות עברו: חומר, מנוע ומקום בכונן.")

    keep_awake(True)
    try:
        if not wait_for_resources(args):
            return 3
        total = hours_until(dt.datetime.now(), args.until)
        if training_budget(total) < 0.5:
            say(f"נשארו רק {total:.1f} שעות עד {args.until} — לא מספיק לאימון של ממש. לא מתחיל.")
            return 4

        job_dir = os.path.join(JOBS_DIR, job_name)
        os.makedirs(job_dir, exist_ok=True)
        samples: list[dict] = []
        stop = threading.Event()
        watcher = threading.Thread(target=monitor, daemon=True,
                                   args=(job_dir, stop, samples, args.battery_floor, args.yield_below_mb))
        watcher.start()

        progress, plan_index, resumes = {}, 0, 0
        checkpoints = os.path.join(job_dir, "checkpoints")
        while True:
            if os.path.exists(pause_file(job_dir)):
                step = progress.get("paused_at_step") or progress.get("current_step") or 0
                automatic = pause_is_automatic(job_dir)
                if not automatic:
                    say(f"האימון מושהה לבקשתך בצעד {step}. המקום נשמר וכרטיס המסך פנוי. "
                        f"ימשיך מאותה נקודה כשתפעיל את \"המשך אימון\".")
                    keep_awake(False)         # בהשהיה שהמשתמש ביקש המחשב רשאי להירדם
                ready = [0]

                def tick():
                    if not pause_is_automatic(job_dir):
                        say(f"מושהה לבקשתך בצעד {step}. ימשיך מאותה נקודה כשתפעיל את \"המשך אימון\".")
                        return
                    free = gpu_state().get("free_mb") or 0
                    ready[0] = ready[0] + 1 if can_take_card_back(free, args.min_gpu_free_mb) else 0
                    if ready[0] >= 2:          # שתי קריאות רצופות עם מקום: חוזרים
                        os.remove(pause_file(job_dir))
                        return
                    say(f"מושהה בצעד {step} כי תוכנה אחרת צריכה את כרטיס המסך ({free:.0f} מגה פנויים, "
                        f"נדרשים {args.min_gpu_free_mb + YIELD_MARGIN_MB}). ימשיך לבד כשיתפנה מקום.")

                wait_while_paused(job_dir, tick_seconds=30, on_tick=tick)
                keep_awake(True)
                say("ההשהיה הסתיימה. ממשיך מאותה נקודה.")
                if not wait_for_resources(args):
                    break
            hours = training_budget(hours_until(dt.datetime.now(), args.until))
            plan = BATCH_PLANS[plan_index]
            if hours >= 0.2:
                say(f"מתחיל אימון: מנה {plan[0]}, צבירה {plan[1]}, עד {hours:.1f} שעות. "
                    f"ההתקדמות נרשמת ב-{os.path.join(job_dir, 'stdout.log')}")
                code, progress = run_training(args, job_name, plan, hours)
            move = next_move(progress.get("status") == "done", str(progress.get("error")), plan_index,
                             len(BATCH_PLANS), resumes, args.max_resumes, hours, has_checkpoint(checkpoints),
                             paused=progress.get("status") == "paused")
            if move == "השהיה":
                if not os.path.exists(pause_file(job_dir)):
                    # הבקשה בוטלה בזמן שהאימון נעצר ושמר: ממשיכים מיד
                    progress = {**progress, "status": "resuming"}
                continue
            if move == "סיום":
                break
            if move == "מנה קטנה":
                plan_index += 1
                say("הזיכרון בכרטיס לא הספיק למנה הזאת. עובר למנה קטנה יותר.")
                continue
            if move == "המשך":
                resumes += 1
                say(f"האימון נפל ({str(progress.get('error'))[:120]}). ממשיך מנקודת הביניים האחרונה "
                    f"בעוד דקה — ניסיון {resumes} מתוך {args.max_resumes}.")
                time.sleep(60)
                continue
            if move == "סגירה":
                say("אי אפשר להמשיך לאמן. סוגר את מה שכבר נלמד: מדידה, שמירה והמרה.")
                code, progress = run_training(args, job_name, plan, 0.0003)
                break
            say("האימון נכשל ואין נקודת ביניים לסגור ממנה.")
            break
        used_plan = BATCH_PLANS[plan_index]

        stop.set()
        text = summary_text(progress, used_plan, samples)
        if progress.get("status") == "done" and not args.no_measure:
            # המדד שבתוך האימון אינו הקובע. מודדים מיד על השיעורים המלאים ופוסקים מול השיא.
            say("האימון הסתיים. מודד את המנוע החדש על 11 השיעורים המלאים ועל העברית הרגילה.")
            measured = subprocess.run([sys.executable, os.path.join(HERE, "scripts", "after_training.py"),
                                       "--job", job_name], cwd=HERE, capture_output=True, text=True,
                                      encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
            try:
                with io.open(os.path.join(job_dir, "מדידה.txt"), encoding="utf-8") as handle:
                    text = with_measurement(text, handle.read())
                say("המדידה הסתיימה. הסיכום נמצא בקובץ התוצאה שבתיקיית הריצה.")
            except OSError:
                text += "\n\nהמדידה האוטומטית לא הושלמה: " + (measured.stdout or measured.stderr or "")[-300:]
                say("המדידה האוטומטית לא הושלמה. המנוע עצמו שמור.")
        with io.open(os.path.join(job_dir, "תוצאה.txt"), "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
        print()
        print(text)
        return 0 if progress.get("status") == "done" else 1
    finally:
        keep_awake(False)


if __name__ == "__main__":
    sys.exit(main())
