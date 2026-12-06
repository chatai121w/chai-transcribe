# -*- coding: utf-8 -*-
"""מכין את הנתונים ללוח המצב: היסטוריית המדידות מול השיא, בדיקות הרגרסיה והאימונים.

הלוח עצמו הוא דף שמציג שלושה קבצים שהכלי הזה כותב. שום מספר אינו מוקלד ביד:
הכול נקרא מיומן המדידות, מקובצי הבדיקות השמורים ומתיקיות האימון.

הכלל שהלוח אוכף: כל מדידה נשפטת מול השיא שהיה עד אותו רגע באותו מסלול, ולא מול
המדידה שלפניה. 75 אחרי 70 אינו התקדמות אם כבר היינו ב-80.

שימוש:
    python scripts/dashboard_data.py            # כותב ל-benchmark_private/dashboard
"""
from __future__ import annotations

import datetime as dt
import glob
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))

OUT_DIR = os.path.join(HERE, "benchmark_private", "dashboard")
CHECKS_DIR = os.path.join(HERE, "benchmark_private", "server-checks")
JOBS_DIR = os.path.join(HERE, "server", "lora_runs", "jobs")
LESSON_WORDS = 50169                 # 11 שיעורי המבחן המלאים
LESSON_HOURS = 357.2 / 60            # משך השמע שלהם
SHEKELS_PER_DOLLAR = 3.7

ENGINES = {
    "ivrit-ai/whisper-large-v3-turbo-ct2": "המהיר הרגיל",
    "ivrit-ai/whisper-large-v3-ct2": "המדויק הרגיל",
}
RUN_ENGINES = {"מדויק": "המדויק הרגיל", "מהיר": "המהיר הרגיל"}
# שם המודל המתקן, והעלות שנמדדה בפועל להרצה על כל 11 השיעורים (בדולרים)
CORRECTORS = {
    "claude-haiku-5-5": ("זול", 0.155),
    "claude-sonnet-5-5": ("בינוני", 2.13),
    "claude-opus-5-5": ("חזק", 4.75),
    "claude-fable-5-2": ("החזק ביותר", 10.3),
}


from record_judge import noise_in_words, judge_against_record  # noqa: E402,F401  השופט האחד לכל הכלים


def success(correct, words) -> float | None:
    """אחוז ההצלחה: כמה מכל מאה מילים יצאו נכונות. גבוה יותר פירושו טוב יותר.

    זו אותה מדידה כמו שיעור השגיאה, מהצד השני: 85 אחוזי הצלחה הם 15 אחוזי שגיאה
    בקירוב. היא מוצגת לצד שיעור השגיאה כי קל יותר לקרוא "75 טוב מ-30".
    """
    if correct is None or not words:
        return None
    return round(100 * correct / words, 2)


PLAIN_FIELDS = {"language", "model", "compute_type", "מקור", "chunk_words", "טבלה", "חתימת ההנחיה"}


def settings_note(fields: dict) -> str:
    """תיאור בעברית של הגדרות פענוח שאינן ברירת המחדל. ריק כשהמדידה נעשתה בהגדרות הרגילות.

    בלי זה, שתי מדידות של אותו מנוע בהגדרות שונות נראות בלוח כאותה מדידה, ואי אפשר
    לדעת מה השתנה ביניהן.
    """
    parts = []
    if str(fields.get("fast_mode")) == "0":
        parts.append("תמלול רציף")
    if str(fields.get("no_condition_on_previous")) == "0":
        parts.append("עם הקשר מהקטע הקודם")
    if fields.get("compression_ratio_threshold"):
        parts.append(f"סף דחיסה {fields['compression_ratio_threshold']}")
    if str(fields.get("vad_filter")) == "0":
        parts.append("בלי גלאי הדיבור")
    if fields.get("beam_size"):
        parts.append(f"רוחב חיפוש {fields['beam_size']}")
    known = {"fast_mode", "no_condition_on_previous", "compression_ratio_threshold", "vad_filter", "beam_size"}
    parts += [f"{key}={value}" for key, value in sorted(fields.items()) if key not in PLAIN_FIELDS | known]
    return ", ".join(parts)


def describe_run(label: str, fields: dict, trained_names: dict[str, str]) -> dict:
    """מה נמדד, במילים: איזה מנוע, איזה תיקון, וכמה זה עולה לשעת שיעור."""
    name = label.split(" · ")[0]
    model = str(fields.get("model") or "")
    source = str(fields.get("מקור") or "")
    if model in CORRECTORS:
        corrector, dollars = CORRECTORS[model]
        engine = RUN_ENGINES.get(source) or trained_names.get(source) or source
        # תיקון שקיבל גם תמלול של מנוע שני הוא שיטה אחרת, ולכן אסור שייראה בלוח כמו התיקון הרגיל
        second = str(fields.get("עד שני") or "")
        if second:
            witness = RUN_ENGINES.get(second) or trained_names.get(second) or second
            engine = f"{engine}, ועד שני: {witness}"
        cost = dollars * SHEKELS_PER_DOLLAR / LESSON_HOURS
        settings = ""
        if fields.get("עיבוד") == "לא דחוף":
            cost /= 2
            settings = "עיבוד לא דחוף, בחצי מחיר"
        return {"name": name, "track": "מנוע + תיקון", "engine": engine, "corrector": corrector,
                "cost_per_hour": round(cost, 2), "settings": settings}
    engine = ENGINES.get(model) or trained_names.get(model) or trained_names.get(name) or name
    return {"name": name, "track": "מנוע לבדו", "engine": engine, "corrector": "בלי", "cost_per_hour": 0,
            "settings": settings_note(fields)}


def lenient_score(run_dir: str, set_dir: str) -> int | None:
    """מילים נכונות בסרגל המקל, מחושב מחדש מהתמלולים השמורים של מדידה. None אם חסר שיעור."""
    from lenient_ruler import lenient_correct
    from regression_check import normalise
    total = 0
    try:
        index = json.load(io.open(os.path.join(set_dir, "index.json"), encoding="utf-8"))
        for item in index:
            saved = json.load(io.open(os.path.join(run_dir, item["lesson"] + ".json"), encoding="utf-8"))
            reference = io.open(os.path.join(set_dir, item["lesson"] + ".txt"), encoding="utf-8").read()
            total += lenient_correct(normalise(reference), normalise(saved.get("text", "")))
    except (OSError, ValueError, KeyError):
        return None
    return total


def add_lenient_ruler(rows: list[dict], score) -> list[dict]:
    """מוסיף לכל מדידה את התוצאה בסרגל המקל ואת הפסיקה שלה מול השיא של אותו סרגל.

    לסרגל המקל יש שיא היסטורי משלו, שמחושב על כל המדידות מההתחלה. מספר בסרגל
    אחד אינו מושווה לעולם למספר בסרגל האחר.
    """
    scored = [(row, score(row["name"])) for row in rows]
    judged = judge_against_record([{"track": row["track"], "correct": value, "words": row["words"]}
                                   for row, value in scored if value is not None])
    verdicts = iter(judged)
    for row, value in scored:
        if value is None:
            row.update(lenient_correct=None, lenient_error=None, lenient_success=None, lenient_verdict="לא חושב")
            continue
        verdict = next(verdicts)
        row.update(lenient_correct=value, lenient_error=round(100 - 100 * value / row["words"], 2),
                   lenient_success=success(value, row["words"]),
                   lenient_verdict=verdict["verdict"], lenient_delta=verdict["delta"])
    return rows


def lesson_measurements(journal: list[dict], trained_names: dict[str, str]) -> list[dict]:
    full = [entry for entry in journal
            if entry.get("words") == LESSON_WORDS and "· הכול" in str(entry.get("label"))]
    # מדידת תיקון מציינת את המנוע בשם המדידה שממנה לקחה את התמלול. כדי שאותו מנוע
    # ייקרא באותו שם בשני המסלולים, לומדים קודם איזה מנוע עמד מאחורי כל מדידה.
    names = dict(trained_names)
    for entry in full:
        described = describe_run(entry["label"], entry.get("fields") or {}, trained_names)
        if described["corrector"] == "בלי":
            names[described["name"]] = described["engine"]
    rows = []
    for entry in full:
        rows.append({"when": str(entry.get("stamp"))[:16], "correct": entry["correct"], "words": entry["words"],
                     "error_rate": entry.get("error_rate"),
                     **describe_run(entry["label"], entry.get("fields") or {}, names)})
    rows.sort(key=lambda row: row["when"])
    judged = judge_against_record(rows)
    for number, row in enumerate(judged, 1):
        row["order"] = number
        row["what"] = row["engine"] if row["corrector"] == "בלי" else f"{row['engine']} + תיקון {row['corrector']}"
        if row.get("settings"):
            row["what"] += f" · {row['settings']}"
        row["success"] = success(row["correct"], row["words"])
        row["record_success_before"] = success(row["record_before"], row["words"])
    return judged


def regression_checks(folder: str, pinned_model: str, pinned_compute: str) -> list[dict]:
    """בדיקות העברית הרגילה (30 קטעים) שנעשו באותו מנוע קבוע — רק הן ברות השוואה זו לזו."""
    rows = []
    for path in glob.glob(os.path.join(folder, "*.json")):
        try:
            data = json.load(io.open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        fields = data.get("fields") or {}
        if fields.get("model") != pinned_model or fields.get("compute_type") != pinned_compute:
            continue
        if data.get("weakened"):
            continue                    # רצה מוחלשת מעומס: אינה מעידה על המנוע
        if set(fields) - {"language", "model", "compute_type"} or not data.get("words"):
            continue                    # מדידה עם שדה נוסף היא ניסוי אחר, לא בדיקת הרגרסיה הקבועה
        stamp = dt.datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d %H:%M")
        rows.append({"when": stamp, "name": str(data.get("label") or os.path.basename(path)[:-5]),
                     "track": f"{data['words']} מילים", "correct": data["correct"], "words": data["words"],
                     "success": success(data["correct"], data["words"]),
                     "error_rate": round(100 - 100 * data["correct"] / data["words"], 2)})
    # בדיקה שהורצה על חלק מהקטעים אינה בת השוואה לבדיקה המלאה, ולכן אינה מוצגת
    full = max((row["words"] for row in rows), default=0)
    rows = sorted((row for row in rows if row["words"] == full), key=lambda row: row["when"])
    judged = judge_against_record(rows)
    for number, row in enumerate(judged, 1):
        row["order"] = number
    return judged


STATUS_NAMES = {"done": "הסתיים", "training": "מאמן עכשיו", "failed": "נפל", "preparing": "מתכונן",
                "evaluating": "מודד", "cancelled": "בוטל", "finalizing": "מסיים וממיר", "waiting": "ממתין להתחלה", "paused": "מושהה לבקשתך"}


def training_runs(jobs_dir: str, engine_record_before: dict[str, int]) -> list[dict]:
    """ריצות האימון: כמה התקדמו, ומה יצא במדידה על שיעורים מלאים (אם נמדד)."""
    rows = []
    for folder in sorted(glob.glob(os.path.join(jobs_dir, "night-*"))):
        note = {}
        try:
            note = json.load(io.open(os.path.join(folder, "night_status.json"), encoding="utf-8"))
        except (OSError, ValueError):
            pass
        try:
            progress = json.load(io.open(os.path.join(folder, "progress.json"), encoding="utf-8"))
        except (OSError, ValueError):
            if not note:
                continue
            progress = {"status": "waiting"}      # התסריט הופעל ועוד לא התחיל לאמן
        job = os.path.basename(folder)
        done, total = int(progress.get("current_step") or 0), int(progress.get("total_steps") or 0)
        evidence = progress.get("independent_benchmark") or {}
        updated = progress.get("updated_at")
        rows.append({
            "job": job,
            "started": f"{job[6:10]}-{job[10:12]}-{job[12:14]} {job[15:17]}:{job[17:19]}",
            "clips": progress.get("dataset_size"),
            "steps_done": done, "steps_total": total,
            "percent": round(100 * done / total) if total else 0,
            "status": STATUS_NAMES.get(str(progress.get("status")), "לא ידוע"),
            "clip_error_before": round(progress["wer_before"], 2) if progress.get("wer_before") is not None else None,
            "clip_error_after": round(progress["wer_after"], 2) if progress.get("wer_after") is not None else None,
            "lessons_before": evidence.get("correct_before"),
            "lessons_after": evidence.get("correct_after"),
            "lessons_words": evidence.get("words"),
            "lessons_success_before": success(evidence.get("correct_before"), evidence.get("words")),
            "lessons_success_after": success(evidence.get("correct_after"), evidence.get("words")),
            # המדד שבתוך האימון הוא שיעור שגיאה מחמיר; ההצלחה היא המשלים שלו
            "clip_success_before": round(100 - progress["wer_before"], 2) if progress.get("wer_before") is not None else None,
            "clip_success_after": round(100 - progress["wer_after"], 2) if progress.get("wer_after") is not None else None,
            "updated": dt.datetime.fromtimestamp(updated or note.get("time") or 0).strftime("%Y-%m-%d %H:%M")
                       if (updated or note.get("time")) else None,
            "note": "" if progress.get("status") == "done" else str(note.get("text") or "")[:160],
        })
    return rows


DEFAULT_ENGINE = "ivrit-ai/whisper-large-v3-turbo-ct2"      # ברירת המחדל באתר


def general_checks_by_engine(folder: str, trained_names: dict[str, str]) -> dict[str, dict]:
    """המדידה המלאה האחרונה של עברית רגילה (30 קטעים) לכל מנוע.

    נספרות רק מדידות בהגדרות הרגילות: מדידה עם שדה נוסף היא ניסוי אחר, ומדידה על
    חלק מהקטעים אינה בת השוואה.
    """
    found: dict[str, dict] = {}
    files = []
    for path in glob.glob(os.path.join(folder, "*.json")):
        try:
            data = json.load(io.open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        fields = data.get("fields") or {}
        if not fields.get("model") or set(fields) - {"language", "model", "compute_type"} or not data.get("words"):
            continue
        if data.get("weakened"):
            continue
        files.append((os.path.getmtime(path), data, fields))
    full = max((data["words"] for _, data, _ in files), default=0)
    for stamp, data, fields in sorted(files, key=lambda item: item[0]):
        if data["words"] != full:
            continue
        name = ENGINES.get(fields["model"]) or trained_names.get(fields["model"]) or fields["model"]
        found[name] = {"correct": data["correct"], "words": data["words"], "model": fields["model"],
                       "when": dt.datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M")}
    return found


BIG_BENCHMARK = "saspeech-2986"      # המדגם הגדול של עברית רגילה: 35,096 מילים, כארבע שעות הקראה


def big_general_by_engine(journal: list[dict], trained_names: dict[str, str]) -> dict[str, dict]:
    """המדידה האחרונה של כל מנוע על המדגם הגדול של העברית הרגילה.

    מדידות ישנות נרשמו בלי שם המנוע, כי הכלי ידע אז למדוד רק את המנוע המדויק.
    """
    found: dict[str, dict] = {}
    for entry in journal:
        if entry.get("benchmark") != BIG_BENCHMARK:
            continue
        model = (entry.get("fields") or {}).get("model") or "ivrit-ai/whisper-large-v3-ct2"
        name = ENGINES.get(model) or trained_names.get(model) or model
        found[name] = {"correct": entry["correct"], "words": entry["words"], "when": str(entry.get("stamp"))[:16]}
    return found


def against_default(mine: dict | None, base: dict | None, is_default: bool) -> tuple[str, int | None, int | None]:
    """עברית רגילה של מנוע מול זו של ברירת המחדל: (פסיקה, הפרש במילים, רעש)."""
    if is_default:
        return ("נקודת הייחוס" if mine else "עוד לא נמדדה"), None, None
    if not mine:
        return "עוד לא נמדדה", None, None
    if not base or base["words"] != mine["words"]:
        return "ברירת המחדל עוד לא נמדדה", None, None
    delta = mine["correct"] - base["correct"]
    noise = noise_in_words(mine["correct"], base["correct"], mine["words"])
    verdict = ("נמוכה מברירת המחדל" if delta < -noise else "גבוהה מברירת המחדל" if delta > noise
               else "כמו ברירת המחדל (ההפרש בתוך הרעש)")
    return verdict, delta, round(noise)


def engines_table(measurements: list[dict], general: dict[str, dict], approved: set[str],
                  default_name: str, big: dict[str, dict] | None = None) -> list[dict]:
    """שורה לכל מנוע: כמה הוא מצליח בשיעורי תורה, כמה בעברית רגילה, ומה מצבו באתר.

    השאלה שהטבלה עונה עליה: האם מנוע שהשתפר בשיעורי תורה שילם על כך בעברית
    רגילה. לכן העברית הרגילה של כל מנוע נשפטת מול ברירת המחדל של האתר, עם
    רעש המדידה — מדגם של כמה מאות מילים אינו מבחין בהפרש של מילים בודדות.
    """
    lessons: dict[str, dict] = {}
    for row in measurements:                      # ממוינות מהישנה לחדשה: האחרונה לכל מנוע נשארת
        if row["corrector"] == "בלי" and not row.get("settings"):      # רק בהגדרות הרגילות
            lessons[row["engine"]] = row
    base = general.get(default_name)
    big = big or {}
    rows = []
    for name in list(dict.fromkeys([default_name, *lessons, *general, *big])):
        lesson, plain = lessons.get(name), general.get(name)
        if not lesson and not plain and name not in big:
            continue
        model = (plain or {}).get("model") or ""
        trained = name not in ENGINES.values()
        row = {"engine": name, "kind": "אומן אצלנו" if trained else "רגיל",
               "lessons_success": lesson["success"] if lesson else None,
               "lessons_correct": lesson["correct"] if lesson else None,
               "lessons_words": lesson["words"] if lesson else None,
               "general_success": success(plain["correct"], plain["words"]) if plain else None,
               "general_correct": plain["correct"] if plain else None,
               "general_words": plain["words"] if plain else None,
               "general_delta": None, "general_noise": None}
        if name == default_name:
            row["general_verdict"] = "נקודת הייחוס"
            row["status"] = "ברירת המחדל באתר"
        else:
            if plain and base and plain["words"] == base["words"]:
                delta = plain["correct"] - base["correct"]
                noise = noise_in_words(plain["correct"], base["correct"], plain["words"])
                row["general_delta"], row["general_noise"] = delta, round(noise)
                row["general_verdict"] = ("נמוכה מברירת המחדל" if delta < -noise
                                          else "גבוהה מברירת המחדל" if delta > noise
                                          else "כמו ברירת המחדל (ההפרש בתוך הרעש)")
            else:
                row["general_verdict"] = "לא נמדדה"
            row["status"] = ("זמין לבחירה" if not trained or name in approved else "עוד לא אושר")
        large = big.get(name)
        verdict, delta, noise = against_default(large, big.get(default_name), name == default_name)
        row.update(big_success=success(large["correct"], large["words"]) if large else None,
                   big_correct=large["correct"] if large else None, big_words=large["words"] if large else None,
                   big_verdict=verdict, big_delta=delta, big_noise=noise)
        rows.append(row)
    return rows


DIARY_START = "2026-11-28"      # תחילת העבודה על שיעורי התורה; לפני כן נמדדו דברים אחרים
BIG_TRACK = "המבחן הגדול · מנוע לבדו"
UNSEEN_TRACK = "שיעורים שהמנוע לא ראה · מנוע לבדו"
TRACKS = ("מנוע לבדו", "מנוע + תיקון", BIG_TRACK, UNSEEN_TRACK)
UNSEEN_RUNS = os.path.join(HERE, "benchmark_private", "daf-yomi-unseen", "runs")
BIG_TEST_RESULTS = os.path.join(HERE, "benchmark_private", "daf-yomi-test24", "results")


def _gpu_numbers(text: str) -> tuple[float | None, float | None, float | None]:
    """'1095 MHz, 19.41 W, 2270 MiB, 55' ← (תדר, ואט, חום)."""
    try:
        parts = [part.strip().split()[0] for part in str(text).split(",")]
        return float(parts[0]), float(parts[1]), float(parts[3])
    except (IndexError, ValueError):
        return None, None, None


def machine_and_speed(set_dir: str, label: str) -> dict:
    """מהירות ומצב המחשב בזמן מדידה במבחן הגדול, מתוך התוצאות השמורות של כל שיעור.

    עומס משפיע על המהירות ולא על הדיוק: מדידה שבה כרטיס המסך היה חנוק (מטען חלש, חום) או
    שהמחשב היה עמוס מסומנת כ"מהירות לא ברת השוואה", והדיוק שלה נשאר תקף.
    """
    audio = took = 0.0
    clocks, watts, temps, cpus, free_ram, busy, power = [], [], [], [], [], 0, []
    settings = set()
    for folder in glob.glob(os.path.join(set_dir, "*", "")):
        path = os.path.join(folder, f"{label}.json")
        if not os.path.isfile(path):
            continue
        try:
            item = json.load(io.open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        audio += float(item.get("duration") or 0)
        took += float(item.get("_seconds") or item.get("processing_time") or 0)
        clock, watt, temp = _gpu_numbers(item.get("_gpu_after", ""))
        if clock is not None:
            clocks.append(clock); watts.append(watt); temps.append(temp)
        report = item.get("run_report") or {}
        if report.get("cpu_percent") is not None:
            cpus.append(report["cpu_percent"])
        if report.get("free_ram_mb") is not None:
            free_ram.append(report["free_ram_mb"])
        busy += bool(report.get("busy"))
        if item.get("device"):
            settings.add(f"{item.get('device', '')} · {item.get('compute_type', '')} · רוחב חיפוש {item.get('beam_size', '')}"
                         f"{' · מצב מהיר' if item.get('fast_mode') else ''}")
        if item.get("_power"):
            power.append(item["_power"])
    if not took:
        return {}
    middle = lambda values: sorted(values)[len(values) // 2] if values else None
    clock = middle(clocks)
    # התדר נדגם רגע אחרי סוף התמלול ולכן יורד מעצמו; ההספק מעיד טוב יותר: מטען חלש נעל את הכרטיס על כ-5.5 ואט
    throttled = middle(watts) is not None and middle(watts) < 10
    loaded = (middle(cpus) or 0) > 60 or busy > 0
    return {"audio_hours": round(audio / 3600, 2), "seconds": round(took), "speed": round(audio / took, 1) if took else None,
            "gpu_clock": clock, "gpu_watts": middle(watts), "gpu_temp": middle(temps), "cpu": middle(cpus),
            "free_ram_gb": round(min(free_ram) / 1024, 1) if free_ram else None,
            "settings": " | ".join(sorted(settings)),
            "power": max(set(power), key=power.count) if power else "לא נרשם",
            "speed_valid": "לא — כרטיס המסך היה חנוק" if throttled else ("לא — המחשב היה עמוס" if loaded else "כן")}


def big_test_measurements(results_dir: str = BIG_TEST_RESULTS, trained_names: dict | None = None) -> list[dict]:
    """המבחן הגדול (23 שיעורים, 70,194 מילים, 06.12.2026): כל מדידה לפי סדר הזמן, מול השיא שהיה לפניה.

    מסלול נפרד: מספר מהמבחן הגדול אינו מושווה לעולם למספר מ-11 השיעורים.
    """
    rows = []
    for path in sorted(glob.glob(os.path.join(results_dir, "*.json"))):
        try:
            item = json.load(io.open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not item.get("words"):
            continue
        model = str(item.get("model") or "")
        # השם להצגה: שם המנוע בעברית, ולא שם הקובץ של הריצה (למשל "אימון-night-...")
        shown = ENGINES.get(model) or (trained_names or {}).get(model) or item["label"]
        rows.append({"when": item["when"], "track": BIG_TRACK, "name": item["label"], "what": shown,
                     "model": item.get("model", ""), "correct": item["correct"], "words": item["words"],
                     "lessons": item.get("lessons"), "lenient": item.get("lenient"),
                     **machine_and_speed(os.path.dirname(results_dir), item["label"])})
    rows.sort(key=lambda row: row["when"])
    judged = judge_against_record(rows)
    lenient = judge_against_record([{"track": row["track"], "correct": row["lenient"], "words": row["words"]}
                                    for row in rows if row["lenient"] is not None])
    lenient_iter = iter(lenient)
    for number, row in enumerate(judged, 1):
        row["order"] = number
        row["success"] = success(row["correct"], row["words"])
        row["record_success_before"] = success(row["record_before"], row["words"])
        if row["lenient"] is not None:
            verdict = next(lenient_iter)
            row["lenient_success"] = success(row["lenient"], row["words"])
            row["lenient_verdict"] = verdict["verdict"]
    return judged


def unseen_measurements(runs_dir: str = UNSEEN_RUNS, trained_names: dict | None = None) -> list[dict]:
    """27 שיעורים שלא היו באימון ולא במבחן (5,100 מילים): כל מדידה לפי הזמן, מול השיא שהיה לפניה.

    נושא נפרד: הוא בודק שהשיפור של המנועים המאומנים אינו תלוי בחומר של 11 השיעורים.
    נכנסות רק מדידות שעברו דרך השרת, כמו באתר. המדידות הישירות במנוע (02.12) רצו מוחלשות,
    על המעבד ובדיוק מקוצר, ולכן אינן נספרות (נמצא ב-03.12.2026).
    בגלל שהמבחן קטן, לכל מדידה מוצגת גם השוואה שיעור מול שיעור מול מחזיק השיא.
    """
    from record_judge import FIRST, NEW_RECORD, paired_noise
    names = trained_names or {}
    rows = []
    for path in glob.glob(os.path.join(runs_dir, "*", "summary.json")):
        try:
            item = json.load(io.open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        fields = item.get("fields") or {}
        total = item.get("all") or {}
        if fields.get("engine") != "server" or not total.get("words"):
            continue
        model = str(fields.get("model") or "")
        when = item.get("stamp") or dt.datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d %H:%M")
        rows.append({"when": when, "track": UNSEEN_TRACK, "name": item.get("label") or os.path.basename(os.path.dirname(path)),
                     "what": ENGINES.get(model) or names.get(model) or model, "model": model,
                     "correct": total["correct"], "words": total["words"], "lessons": total.get("lessons"),
                     "speed": total.get("speed"),
                     "per_lesson": {lesson["lesson"]: lesson["score"]["correct"] for lesson in item.get("lessons", [])}})
    if not rows:
        return []
    usual = max({row["words"] for row in rows}, key=lambda words: sum(row["words"] == words for row in rows))
    rows = sorted((row for row in rows if row["words"] == usual), key=lambda row: row["when"])   # רק על אותן מילים בדיוק
    judged = judge_against_record(rows)
    holder = None
    for number, row in enumerate(judged, 1):
        row["order"] = number
        row["success"] = success(row["correct"], row["words"])
        row["record_success_before"] = success(row["record_before"], row["words"])
        row.update(record_name=None, lessons_up=None, lessons_down=None, paired_noise=None)
        if holder:
            diffs = [row["per_lesson"][lesson] - holder["per_lesson"][lesson]
                     for lesson in row["per_lesson"] if lesson in holder["per_lesson"]]
            row.update(record_name=holder["what"], lessons_up=sum(d > 0 for d in diffs),
                       lessons_down=sum(d < 0 for d in diffs), paired_noise=round(paired_noise(diffs)))
        if row["verdict"] in (FIRST, NEW_RECORD):
            holder = row
    for row in judged:
        row.pop("per_lesson", None)
    return judged


QUICK_LESSONS = ("general_151849", "general_303619", "israeli_310660")     # 12,716 מילים
QUICK_RUNS = os.path.join(HERE, "benchmark_private", "daf-yomi", "runs")


def quick_measurements(runs_dir: str = QUICK_RUNS) -> list[dict]:
    """הניסויים המהירים על שלושה שיעורים קבועים (12,716 מילים): כל ניסוי לפי הזמן, מול השיא של שיטתו.

    המסלול נקבע לפי השיטה (כמה תמלולים קיבל המתקן), כי ניסוי בעד אחד אינו מושווה לשיא של שלושה עדים.
    לכל ניסוי נרשם גם ההפרש מבסיס טרי מאותו יום, אם נמדד כזה — כך רואים גם "עלה מול הבסיס של היום"
    וגם "מתחת לשיא של כל הזמנים", ואף אחד מהם אינו מסתיר את השני.
    הרצה חוזרת על חלק מהשיעורים (שם שמסתיים ב"-חוזר") מחליפה בניסוי המקורי את השיעורים שנקטעו.
    """
    found = {}
    for path in glob.glob(os.path.join(runs_dir, "*", "summary-partial.json")):
        try:
            item = json.load(io.open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        lessons = {row["lesson"]: row["score"]["correct"] for row in item.get("lessons", [])}
        cut = set()
        for name in lessons:                       # אילו שיעורים נקטעו במדידה הזאת (נרשם מ-06.12.2026)
            try:
                if json.load(io.open(os.path.join(os.path.dirname(path), name + ".json"), encoding="utf-8")).get("truncated"):
                    cut.add(name)
            except (OSError, ValueError):
                pass
        when = item.get("stamp") or dt.datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d %H:%M")
        found[item.get("label")] = {"item": item, "lessons": lessons, "cut": cut, "when": when}
    for label, run in list(found.items()):
        if label and label.endswith("-חוזר") and label[:-len("-חוזר")] in found:
            base = found[label[:-len("-חוזר")]]
            same = (base["item"].get("fields") or {}) == (run["item"].get("fields") or {})
            # רק שיעור שנקטע באמת, ורק באותן הגדרות: אחרת זו בחירה של התוצאה הטובה, לא תיקון
            # ניסוי-מושגים נמדד לפני שהקטיעה נרשמה לכל שיעור; היומן של אותה הרצה אומר שנקטע קטע ב-general_151849
            known_cut = {"ניסוי-מושגים": {"general_151849"}}.get(label[:-len("-חוזר")], set())
            repaired = {name: value for name, value in run["lessons"].items()
                        if same and (name in base["cut"] or name in known_cut)}
            if repaired:
                base["lessons"].update(repaired)
                base["note"] = "קטע שנקטע הורץ שוב: " + ", ".join(sorted(repaired))
    rows = []
    for label, run in found.items():
        if label.endswith("-חוזר") or set(run["lessons"]) != set(QUICK_LESSONS):
            continue
        fields = run["item"].get("fields") or {}
        witnesses = 1 + bool(fields.get("עד שני")) + bool(fields.get("עד שלישי"))
        extras = [value for key, value in fields.items() if key in ("הנחיה", "טקסט הדף", "טבלה") and value not in ("בלי",)]
        rows.append({"when": run["when"], "name": label, "what": label,
                     "track": f"ניסוי מהיר · {witnesses} {'תמלול' if witnesses == 1 else 'תמלולים'} למתקן",
                     "model": fields.get("model", ""), "settings": " · ".join(str(x) for x in extras),
                     "correct": sum(run["lessons"].values()), "words": run["item"]["all"]["words"],
                     "note": run.get("note", "")})
    rows.sort(key=lambda row: row["when"])
    judged = judge_against_record(rows)
    for number, row in enumerate(judged, 1):
        row["order"] = number
        row["success"] = success(row["correct"], row["words"])
        row["record_success_before"] = success(row["record_before"], row["words"])
        same_day = [other for other in judged if other["when"][:10] == row["when"][:10] and other is not row
                    and "בסיס" in other["name"] and other["track"] == row["track"]]
        row["vs_day_base"] = (row["correct"] - same_day[0]["correct"]) if same_day and "בסיס" not in row["name"] else None
    return judged


def real_progress(day_rows: list[dict]) -> tuple[str, str, list[str]]:
    """האם היום הזה הביא התקדמות אמיתית. מחזיר (כן / לא / לא נמדד, משפט הסבר, שורות פירוט).

    "אמיתית" פירושה דבר אחד בלבד: מדידה שעלתה על השיא שהיה עד אותו רגע ביותר
    מהרעש. מדידה שגבוהה מהמדידה שלפניה אבל לא מהשיא אינה התקדמות, וגם לא מדידה
    שעלתה על השיא בתוך הרעש.
    """
    if not day_rows:
        return "לא נמדד", "ביום הזה לא נעשתה מדידה מלאה (11 השיעורים או המבחן הגדול), ולכן אי אפשר לדעת.", []
    lines, records, baselines = [], [], []
    for track in TRACKS + tuple(sorted({row["track"] for row in day_rows} - set(TRACKS))):
        mine = [row for row in day_rows if row["track"] == track]
        if not mine:
            continue
        broke = [row for row in mine if row["verdict"] == "שיא חדש"]
        first = [row for row in mine if row["verdict"] == "מדידה ראשונה"]
        best = max(mine, key=lambda row: row["correct"])
        if first and broke:
            # מבחן שנפתח היום: המדידות הראשונות קובעות נקודת פתיחה. מנוע שהיה קיים כבר
            # ונמדד היום לראשונה אינו התקדמות של היום, גם אם עלה על מנוע אחר באותו מבחן.
            lines.append(f"{track}: מסלול חדש — נקודת הפתיחה נקבעה היום. השיא: {best['success']}% הצלחה ({best['what']}). "
                         "התקדמות תימדד מכאן והלאה.")
            baselines.append(track)
        elif broke:
            last = broke[-1]
            start = broke[0]["record_success_before"]
            lines.append(f"{track}: שיא חדש — {start}% ← {last['success']}% הצלחה ({last['what']}).")
            records.append(track)
        elif first and len(mine) == len(first):
            lines.append(f"{track}: מדידה ראשונה במסלול — {best['success']}% הצלחה ({best['what']}). אין עדיין שיא להשוות אליו.")
        else:
            record = next((row["record_success_before"] for row in mine if row["record_success_before"] is not None), None)
            lines.append(f"{track}: אין שיא חדש. הטוב ביותר שנמדד היום: {best['success']}% הצלחה ({best['what']}), "
                         f"מול שיא של {record}%.")
    if records:
        return "כן", "נשבר שיא ב: " + ", ".join(records) + ".", lines
    if all(row["verdict"] == "מדידה ראשונה" or row["track"] in baselines for row in day_rows):
        return "לא נמדד", "אלה המדידות הראשונות במבחן, ולכן אין עדיין שיא להשוות אליו. התקדמות תימדד מכאן והלאה.", lines
    return "לא", f"נמדדו {len(day_rows)} מדידות, ואף אחת לא עלתה על השיא ביותר מהרעש.", lines


def diary(measurements: list[dict], lessons: list[dict], commits: list[tuple[str, str]],
          start: str = DIARY_START) -> list[dict]:
    """סיכום לכל יום עבודה: מה עשינו, מה למדנו, מה התקדמנו, והאם ההתקדמות אמיתית.

    שום דבר אינו נכתב ביד: "מה עשינו" הוא הודעות השמירה של אותו יום, "מה למדנו"
    הוא יומן הלקחים, ו"מה התקדמנו" מחושב מיומן המדידות. כך היומן קיים תמיד,
    ואינו יכול לספר סיפור אחר ממה שנמדד.
    """
    days: dict[str, dict] = {}

    def day(date: str) -> dict:
        return days.setdefault(date, {"did": [], "learned": [], "measured": []})

    for date, subject in commits:
        if date >= start:
            day(date)["did"].append(subject.strip())
    for lesson in lessons:
        date = str(lesson.get("stamp") or "")[:10]
        if date >= start and (lesson.get("lesson") or "").strip():
            verdict = f" ({lesson['verdict']})" if lesson.get("verdict") else ""
            day(date)["learned"].append(f"{lesson.get('label')}{verdict}: {lesson['lesson'].strip()}")
    for row in measurements:
        date = row["when"][:10]
        if date >= start:
            day(date)["measured"].append(row)

    rows = []
    for date in sorted(days, reverse=True):
        entry = days[date]
        real, why, lines = real_progress(entry["measured"])
        rows.append({"date": date, "real": real, "real_why": why,
                     "did": "\n".join(reversed(entry["did"])), "learned": "\n".join(entry["learned"]),
                     "progress": "\n".join(lines), "did_count": len(entry["did"]),
                     "learned_count": len(entry["learned"]), "measured_count": len(entry["measured"])})
    return rows


def git_commits() -> list[tuple[str, str]]:
    """(תאריך, שורת הנושא) של כל שמירה, מהחדשה לישנה. ריק כשאין גיט."""
    import subprocess
    try:
        out = subprocess.run(["git", "log", "--since", DIARY_START, "--date=short", "--format=%ad\t%s"],
                             cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [tuple(line.split("\t", 1)) for line in out.splitlines() if "\t" in line]


def with_meta(rows: list[dict], source: str, now: str) -> dict:
    return {"rows": rows, "meta": [{"label": "נוצר על ידי", "value": "scripts/dashboard_data.py"},
                                   {"label": "המקור", "value": source}, {"label": "עודכן", "value": now}]}


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    from regression_check import read_journal
    from server_transcribe_check import PINNED_COMPUTE_TYPE, PINNED_MODEL

    os.makedirs(OUT_DIR, exist_ok=True)
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    registry_path = os.path.join(HERE, "server", "lora_runs", "trained_models.json")
    trained_names = {}
    for folder in glob.glob(os.path.join(JOBS_DIR, "night-*")):
        job = os.path.basename(folder)
        trained_names[f"lora:{job}"] = f"המהיר אחרי האימון של {job[12:14]}.{job[10:12]} {job[15:17]}:{job[17:19]}"
    approved: set[str] = set()
    if os.path.exists(registry_path):
        sys.path.insert(0, os.path.join(HERE, "server"))
        from training_routes import _model_quality_gate
        for item in json.load(io.open(registry_path, encoding="utf-8")):
            if item.get("label"):
                trained_names[item["model_id"]] = item["label"]
                if _model_quality_gate(item)[0]:
                    approved.add(item["label"])

    lessons = lesson_measurements(read_journal(), trained_names)
    set_dir = os.path.join(HERE, "benchmark_private", "daf-yomi")
    add_lenient_ruler(lessons, lambda name: lenient_score(os.path.join(set_dir, "runs", name), set_dir))
    checks = regression_checks(CHECKS_DIR, PINNED_MODEL, PINNED_COMPUTE_TYPE)
    training = training_runs(JOBS_DIR, {})
    from regression_check import read_lessons
    big = big_test_measurements(trained_names=trained_names)
    quick = quick_measurements()
    unseen = unseen_measurements(trained_names=trained_names)
    days = diary(sorted(lessons + big + quick + unseen, key=lambda row: row["when"]), read_lessons(), git_commits())
    journal = read_journal()
    engines = engines_table(lessons, general_checks_by_engine(CHECKS_DIR, trained_names), approved,
                            ENGINES[DEFAULT_ENGINE], big_general_by_engine(journal, trained_names))
    files = {
        "engines.json": with_meta(engines, "המדידה האחרונה של כל מנוע: 11 השיעורים המלאים ו-30 קטעי העברית הרגילה", now),
        "diary.json": with_meta(days, "הודעות השמירה, יומן הלקחים ויומן המדידות — מחושב, לא נכתב ביד", now),
        "measurements.json": with_meta(lessons, "יומן המדידות — 11 שיעורים מלאים, 50,169 מילים", now),
        "checks.json": with_meta(checks, "בדיקות הרגרסיה הקבועות — 30 קטעי עברית רגילה במנוע המדויק", now),
        "training.json": with_meta(training, "תיקיות ריצות האימון", now),
        "quick.json": with_meta(quick, "ניסויים מהירים על שלושה שיעורים קבועים, 12,716 מילים (benchmark_private/daf-yomi/runs)", now),
        "bigtest.json": with_meta(big, "המבחן הגדול — 23 שיעורים, 70,194 מילים (benchmark_private/daf-yomi-test24/results)", now),
        "unseen.json": with_meta(unseen, "27 שיעורים שהמנוע לא ראה, 5,100 מילים — רק מדידות דרך השרת (benchmark_private/daf-yomi-unseen/runs)", now),
    }
    for name, content in files.items():
        with io.open(os.path.join(OUT_DIR, name), "w", encoding="utf-8") as handle:
            json.dump(content, handle, ensure_ascii=False, indent=1)
        print(f"{name}: {len(content['rows'])} שורות")
    for row in lessons:
        print(f"  {row['when']} | {row['what']} | {row['correct']} | {row['verdict']}"
              + (f" ({row['delta']:+d}, רעש {row['noise']})" if row["delta"] is not None else "")
              + f" || מקל: {row['lenient_correct']} ({row['lenient_error']}%) {row['lenient_verdict']}")
    for row in quick:
        print(f"  ניסוי מהיר {row['when']} | {row['track']} | {row['what']} | {row['success']}% | {row['verdict']}"
              + (f" ({row['delta']:+d}, רעש {row['noise']})" if row["delta"] is not None else "")
              + (f" | מול בסיס היום {row['vs_day_base']:+d}" if row["vs_day_base"] is not None else ""))
    for row in big:
        print(f"  מבחן גדול {row['when']} | {row['what']} | {row['success']}% | {row['verdict']}"
              + (f" ({row['delta']:+d}, רעש {row['noise']})" if row["delta"] is not None else ""))
    for row in unseen:
        print(f"  לא ראה {row['when']} | {row['what']} | {row['success']}% | {row['verdict']}"
              + (f" ({row['delta']:+d}, רעש {row['noise']})" if row["delta"] is not None else "")
              + (f" | מול {row['record_name']}: עלה ב-{row['lessons_up']}, ירד ב-{row['lessons_down']}, "
                 f"רעש מזווג {row['paired_noise']}" if row["record_name"] else ""))
    for row in engines:
        print(f"  מנוע {row['engine']} | שיעורים {row['lessons_success']}% | עברית רגילה {row['general_success']}% "
              f"| {row['general_verdict']} | מדגם גדול {row['big_success']}% {row['big_verdict']} | {row['status']}")
    for row in days[:4]:
        print(f"  יומן {row['date']} | התקדמות אמיתית: {row['real']} | {row['real_why']} "
              f"| {row['did_count']} פעולות, {row['learned_count']} לקחים")
    for row in checks[-4:]:
        print(f"  בדיקה {row['when']} | {row['name']} | {row['correct']}/{row['words']} | {row['verdict']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
