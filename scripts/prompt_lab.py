# -*- coding: utf-8 -*-
"""מעבדת ההנחיות: ניסוי בהנחיה של תיקון קלוד על שיעור הרב זילברמן, מול השיא של כל הזמנים (08.12.2026).

מה יש כאן:
- score_text(text): ספירה של נוסח מול ההכרעות בשמיעה, בדיוק כמו relisten_rerun --known-only
  (אותן פונקציות מיובאות, לא נכתבו מחדש).
- run_variant(prompt, ...): שולח את התמלול של המנוע לתיקון בשרת המקומי (/claude-edit, כמו correct()),
  שומר הכול בתיקייה משלו, סופר, ושופט מול השיא דרך record_judge — עם הרעש שנמדד בין שתי הרצות זהות.
- spots(run, record): איפה ההרצה החדשה צדקה והשיא טעה ("כאן השתפר"), ולהפך ("כאן נפגע").
- שומר הוצאות: יומן הוצאות של המעבדה, וסירוב להרצה שתעבור 5 דולר ביום בלי תקרה מוגדלת במפורש.
- יומן הלקחים: log_lesson() רושם כל הרצה אמיתית; check_before() — הבדיקה שלפני ניסיון.

הבסיס: התמלול של המנוע "מאומן-שני" עד דקה 34 (2040 שניות), כמו בהרצה שמחזיקה בשיא — הפלט שלה
(3,425 מילים) מראה שהיא תיקנה רק את 34 הדקות, ולא את כל 4,486 המילים של השיעור.

    python scripts/prompt_lab.py --score קובץ.txt
    python scripts/prompt_lab.py --import-past
    python scripts/prompt_lab.py --list
    python scripts/prompt_lab.py --run --additions "..." --label שם [--twice] [--raised-cap 8]
"""
from __future__ import annotations

import argparse
import datetime as _dt
import difflib
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
import record_judge  # noqa: E402
import relisten_rerun as rr  # noqa: E402

SERVER = os.environ.get("WHISPER_SERVER_URL", "http://127.0.0.1:3000")
OLD_DIR = os.path.join(HERE, "benchmark_private", "zilberman")
LAB = os.path.join(HERE, "benchmark_private", "prompt-lab")
RUNS = os.path.join(LAB, "zilberman")
LEDGER = os.path.join(LAB, "ledger.json")
ORIGINAL_PROMPT = os.path.join(OLD_DIR, "prompt3.prompt")
TRANSLATION = os.path.join(LAB, "prompt3-תרגום-לעברית.md")
UNTIL = 2040.0
DEFAULT_BASE = "מאומן-שני"
DEFAULT_MODEL = "claude-fable-5-2"
DAILY_CAP = 5.0
FALLBACK_COST = 0.80
ADDITIONS_HEADER = "\n\n---\n\n## הנחיות נוספות\n"
TRACK = "שיעור זילברמן · מנוע + תיקון"

# שתי הרצות של אותה הנחיה בדיוק (06.12.2026). זה הרעש שנמדד בפועל בין הרצה להרצה.
MEASURED_NOISE = {
    "errors": 18,
    "a": {"name": "מאומן-ועוד-פייבל", "errors": 148, "percent": 94.20},
    "b": {"name": "מאומן-שני-ועוד-פייבל-שוב", "errors": 166, "percent": 93.50},
    "note": "שימו לב: ההרצה השנייה תיקנה את כל השיעור ולא רק 34 דקות, "
            "ולכן חלק מהפער אולי נובע מזה ולא רק מהמקריות של קלוד.",
}
# הרצות קודמות שנכנסות להיסטוריה של המעבדה כנקודת פתיחה. לא נרשמות שוב ביומן הלקחים.
PAST_RUNS = [
    {"label": "השיא-מאומן-ועוד-פייבל", "txt": os.path.join(OLD_DIR, "מאומן-ועוד-פייבל.txt"),
     "meta": os.path.join(OLD_DIR, "מאומן-ועוד-פייבל.meta"), "until": UNTIL,
     "note": "יובא מהרצה קודמת: ההרצה שמחזיקה בשיא (05.12.2026), תיקון של 34 הדקות"},
    {"label": "אותה-הנחיה-שוב", "txt": os.path.join(HERE, "benchmark_private", "zilberman-0612", "מאומן-שני-ועוד-פייבל-שוב.txt"),
     "meta": os.path.join(HERE, "benchmark_private", "zilberman-0612", "מאומן-שני-ועוד-פייבל-שוב.meta"), "until": None,
     "note": "יובא מהרצה קודמת: אותה הנחיה בדיוק פעם שנייה (06.12.2026), תיקון של כל השיעור"},
]

_REF_LOCK = threading.Lock()
_REF: list | None = None
_REF_STAMP = None


class SpendingRefused(RuntimeError):
    """ההרצה תעבור את תקרת ההוצאה היומית של המעבדה."""


# ---------------------------------------------------------------- ספירה

def reference() -> list[tuple[str, bool]]:
    """טקסט הייחוס של ההכרעות בשמיעה — אותו אחד ש---known-only משתמש בו.

    כולל תיקוני ייחוס (reference_corrections), שמולבשים בתוך known_reference. הזיכרון מתרענן כשקובץ
    התיקונים משתנה, כדי שלא ייספר מול סרגל ישן.
    """
    global _REF, _REF_STAMP
    import reference_corrections
    stamp = reference_corrections.stamp_for_folder(OLD_DIR)
    with _REF_LOCK:
        if _REF is None or stamp != _REF_STAMP:
            _REF = rr.known_reference(OLD_DIR, UNTIL)
            _REF_STAMP = stamp
        return _REF


def surface_words(text: str) -> list[str]:
    """המילים כמו שהן כתובות, באותו סינון כמו load_versions לקובץ טקסט."""
    norm = _norm()
    return [w for w in text.split() if norm(w)]


def text_words(text: str) -> list[str]:
    """המילים המנורמלות, בדיוק כמו בספירה הקיימת: words_norm על מילות הקובץ."""
    return rr.words_norm(surface_words(text))


def _norm():
    from listen_compare import norm
    return norm


def score_text(text: str) -> dict:
    """אחוז הצלחה מול ההכרעות בשמיעה. אותה ספירה בדיוק כמו relisten_rerun --known-only."""
    errors, known = rr.score_known(reference(), text_words(text))
    correct = known - errors
    return {"errors": errors, "known": known, "correct": correct,
            "percent": round(100.0 * correct / known, 2) if known else 0.0}


# ---------------------------------------------------------------- איפה השתפר ואיפה נפגע

def _counted_ops(ref_words: list[str], known: list[bool], words: list[str]) -> list[tuple]:
    """הקטעים שנספרו כשגיאה, לפי אותם כללים של score_known (מילים מחוץ לקטע שנבדק — לא)."""
    ops = difflib.SequenceMatcher(None, ref_words, words, autojunk=False).get_opcodes()
    equal = [op for op in ops if op[0] == "equal"]
    first_j, last_j = (equal[0][3], equal[-1][4]) if equal else (0, len(words))
    counted = []
    for tag, i1, i2, j1, j2 in ops:
        if tag == "equal":
            continue
        if tag == "insert":
            if j2 <= first_j or j1 >= last_j:
                continue
            neighbours = [known[i] for i in (i1 - 1, i1) if 0 <= i < len(known)]
            if neighbours and all(neighbours):
                counted.append((tag, i1, i2, j1, j2, j2 - j1))
            continue
        span = [known[i] for i in range(i1, i2)]
        if all(span):
            counted.append((tag, i1, i2, j1, j2, max(i2 - i1, j2 - j1)))
        elif any(span):
            counted.append((tag, i1, i2, j1, j2, sum(span)))
    return ops, counted


def _bad_slots(known: list[bool], counted: list[tuple]) -> set[int]:
    """מקום 2i+1 = המילה ה-i בייחוס שגויה; מקום 2i = נוספה מילה מיותרת לפני המילה ה-i."""
    slots = set()
    for tag, i1, i2, _j1, _j2, _n in counted:
        if tag == "insert":
            slots.add(2 * i1)
        else:
            slots.update(2 * i + 1 for i in range(i1, i2) if known[i])
    return slots


def _text_over(ops: list[tuple], surface: list[str], a: int, b: int) -> str:
    """מה הנוסח כתב בקטע [a, b) של טקסט הייחוס."""
    js = []
    for tag, i1, i2, j1, j2 in ops:
        if tag == "equal":
            lo, hi = max(i1, a), min(i2, b)
            if lo < hi:
                js += [j1 + lo - i1, j1 + hi - i1 - 1]
        elif tag == "insert":
            if a <= i1 <= b and j2 > j1:
                js += [j1, j2 - 1]
        elif i1 < b and i2 > a and j2 > j1:
            js += [j1, j2 - 1]
    if not js:
        return ""
    return " ".join(surface[min(js):max(js) + 1])


def spots(new_text: str, record_text: str, context: int = 4) -> dict:
    """מקומות שבהם הנוסח החדש צדק והשיא טעה ("השתפר"), ולהפך ("נפגע")."""
    ref = reference()
    ref_words = [w for w, _ in ref]
    known = [k for _, k in ref]
    sides = {}
    for name, text in (("new", new_text), ("record", record_text)):
        words = text_words(text)
        ops, counted = _counted_ops(ref_words, known, words)
        sides[name] = {"ops": ops, "surface": surface_words(text), "bad": _bad_slots(known, counted),
                       "errors": sum(c[5] for c in counted)}
    out = {"השתפר": [], "נפגע": [], "same_text": 0}
    for kind, only in (("השתפר", sides["record"]["bad"] - sides["new"]["bad"]),
                       ("נפגע", sides["new"]["bad"] - sides["record"]["bad"])):
        clusters: list[list[int]] = []
        for slot in sorted(only):
            if clusters and slot - clusters[-1][-1] <= 4:
                clusters[-1].append(slot)
            else:
                clusters.append([slot])
        for cluster in clusters:
            a = min(s // 2 for s in cluster)
            b = max((s // 2 + 1) if s % 2 else s // 2 for s in cluster)
            new_here = _text_over(sides["new"]["ops"], sides["new"]["surface"], a, b)
            record_here = _text_over(sides["record"]["ops"], sides["record"]["surface"], a, b)
            if rr.words_norm(new_here.split()) == rr.words_norm(record_here.split()):
                # שני הנוסחים כתבו כאן אותו דבר; ההבדל נובע רק מהיישור, לא מהתיקון
                out["same_text"] += 1
                continue
            out[kind].append({
                "before": " ".join(ref_words[max(0, a - context):a]),
                "truth": " ".join(ref_words[a:b]) or "(בלי מילה)",
                "after": " ".join(ref_words[b:b + context]),
                "new": new_here or "(חסר)",
                "record": record_here or "(חסר)",
                "words": len(cluster),
                "at": a,
            })
    out["errors_new"] = sides["new"]["errors"]
    out["errors_record"] = sides["record"]["errors"]
    return out


# ---------------------------------------------------------------- הנחיות

def original_prompt() -> str:
    return io.open(ORIGINAL_PROMPT, encoding="utf-8").read()


def hebrew_prompt() -> str:
    return io.open(TRANSLATION, encoding="utf-8").read()


def build_prompt(start: str = "original", additions: str = "", full_text: str | None = None) -> str:
    """ההנחיה שתישלח: נקודת התחלה (המקורית או התרגום), ואחריה התוספות כפרק נוסף.

    full_text — עריכה מלאה: הטקסט הזה הוא ההנחיה כולה, והתוספות עדיין מצורפות אחריו.
    """
    if full_text is not None and full_text.strip():
        prompt = full_text.rstrip()
    else:
        prompt = (hebrew_prompt() if start == "hebrew" else original_prompt()).rstrip()
    if additions.strip():
        prompt += ADDITIONS_HEADER + additions.strip()
    return prompt + "\n"


def base_text(base: str = DEFAULT_BASE, until: float | None = UNTIL) -> str:
    """התמלול של המנוע שנשלח לתיקון. עד 34 דקות, כמו בהרצה שמחזיקה בשיא."""
    data = json.load(io.open(os.path.join(OLD_DIR, f"{base}.json"), encoding="utf-8"))
    if until is None:
        return data["text"]
    return " ".join(w["word"].strip() for w in data.get("wordTimings") or []
                    if (w.get("start") or 0) < until and w["word"].strip())


# ---------------------------------------------------------------- היסטוריית ההרצות

def _read_json(path: str, default=None):
    try:
        return json.load(io.open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: str, data) -> None:
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def safe_label(label: str) -> str:
    label = re.sub(r"\s+", "-", (label or "").strip())
    label = re.sub(r"[^\w\-]", "", label)[:40].strip("-")
    return label or "הנחיה"


_RESCORE: dict = {}


def ruler_stamp():
    """חותמת הסרגל הנוכחי: משתנה בכל פעם שקובץ תיקוני הסרגל משתנה."""
    import reference_corrections
    return reference_corrections.stamp_for_folder(OLD_DIR)


def _current_score(folder: str) -> dict:
    key = (folder, ruler_stamp(), os.path.getmtime(os.path.join(folder, "output.txt")))
    if key not in _RESCORE:
        _RESCORE[key] = score_text(io.open(os.path.join(folder, "output.txt"), encoding="utf-8").read())
    return _RESCORE[key]


def list_runs() -> list[dict]:
    """כל ההרצות של המעבדה מהישנה לחדשה, כל אחת נשפטת מול השיא שהיה לפניה."""
    rows = []
    for folder in sorted(glob.glob(os.path.join(RUNS, "*"))):
        if not os.path.isdir(folder):
            continue
        meta = _read_json(os.path.join(folder, "meta.json"), {})
        saved = _read_json(os.path.join(folder, "score.json"))
        if not saved or not os.path.exists(os.path.join(folder, "output.txt")):
            continue
        # 08.12.2026: כל הרצה נספרת מחדש מול הסרגל הנוכחי (כולל תיקוני הסרגל של המשתמש), אחרת הלוח
        # מערבב ציונים מסרגל ישן וחדש. הציון מזמן ההרצה נשמר ב-score_at_run להיסטוריה.
        score = _current_score(folder)
        rows.append({"id": os.path.basename(folder), "folder": folder, "meta": meta, "score": score,
                     "score_at_run": saved,
                     "track": TRACK, "correct": score["correct"], "words": score["known"]})
    judged = record_judge.judge_against_record(rows)
    for row in judged:
        row.pop("track", None)
    return judged


def record_run(runs: list[dict] | None = None) -> dict | None:
    """מי מחזיק בשיא — לפי אותו כלל של השופט: עלייה בתוך הרעש לא מזיזה את השיא."""
    runs = list_runs() if runs is None else runs
    return record_judge.record_holder(runs)


def compare_to_record(score: dict, record: dict | None) -> dict:
    """פסיקה מול השיא, והרעש בשתי הצורות: של השופט, ושנמדד בין שתי הרצות זהות."""
    if record is None:
        out = record_judge.judge_one(score["correct"], score["known"], None)
    else:
        out = record_judge.judge_one(score["correct"], score["known"], record["score"]["correct"])
        out["record_id"] = record["id"]
        out["record_percent"] = record["score"]["percent"]
        out["record_errors"] = record["score"]["errors"]
    out["measured_noise"] = MEASURED_NOISE["errors"]
    return out


def verdict_sentence(judgement: dict) -> str:
    """משפט אחד בעברית פשוטה על הפסיקה, עם שני גבולות הרעש."""
    if judgement.get("record_before") is None:
        return "מדידה ראשונה במעבדה."
    delta = judgement["delta"]
    better = f"{delta} תשובות נכונות יותר" if delta > 0 else (f"{-delta} תשובות נכונות פחות" if delta < 0 else "בדיוק כמו")
    return (f"{judgement['verdict']}: {better} מהשיא. גבול הרעש של השופט: {judgement['noise']} מילים; "
            f"בין שתי הרצות זהות נמדד הפרש של {MEASURED_NOISE['errors']} שגיאות.")


def import_past_runs() -> list[str]:
    """רושם את שתי ההרצות הקודמות בהיסטוריה של המעבדה. בלי יומן הלקחים — הן כבר רשומות."""
    os.makedirs(RUNS, exist_ok=True)
    done = []
    existing = {(_read_json(os.path.join(f, "meta.json"), {}) or {}).get("source") for f in glob.glob(os.path.join(RUNS, "*"))}
    for past in PAST_RUNS:
        if past["txt"] in existing:
            continue
        text = io.open(past["txt"], encoding="utf-8").read()
        old_meta = _read_json(past["meta"], {}) or {}
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(os.path.getmtime(past["txt"])))
        folder = os.path.join(RUNS, f"{stamp}-{past['label']}")
        os.makedirs(folder, exist_ok=True)
        shutil.copyfile(ORIGINAL_PROMPT, os.path.join(folder, "prompt.txt"))
        io.open(os.path.join(folder, "output.txt"), "w", encoding="utf-8").write(text)
        meta = {"label": past["label"], "imported": True, "note": past["note"], "source": past["txt"],
                "start": "original", "additions": "", "model": old_meta.get("model"),
                "dollars": old_meta.get("dollars"), "chunks": old_meta.get("chunks"),
                "truncated": old_meta.get("truncated"), "seconds": old_meta.get("_seconds"),
                "base": DEFAULT_BASE, "until": past["until"], "stamp": stamp}
        _write_json(os.path.join(folder, "meta.json"), meta)
        _write_json(os.path.join(folder, "score.json"), score_text(text))
        done.append(folder)
    return done


# ---------------------------------------------------------------- הוצאות

def _today() -> str:
    return _dt.date.today().isoformat()


def read_ledger() -> dict:
    return _read_json(LEDGER, {"entries": []}) or {"entries": []}


def spent_today() -> float:
    return round(sum(e.get("dollars") or 0 for e in read_ledger()["entries"] if e.get("date") == _today()), 4)


def add_to_ledger(label: str, dollars: float, folder: str) -> None:
    os.makedirs(LAB, exist_ok=True)
    ledger = read_ledger()
    ledger["entries"].append({"date": _today(), "time": time.strftime("%H:%M:%S"), "label": label,
                              "dollars": round(float(dollars or 0), 4), "folder": os.path.basename(folder)})
    _write_json(LEDGER, ledger)


def cost_estimate() -> dict:
    """כמה עולה הרצה, לפי ההרצות שכבר היו במעבדה (ממוצע, והיקרה ביותר לשומר ההוצאות)."""
    past = [r["meta"].get("dollars") for r in list_runs() if r["meta"].get("model") == DEFAULT_MODEL and r["meta"].get("dollars")]
    if not past:
        return {"average": FALLBACK_COST, "max": FALLBACK_COST, "runs": 0}
    return {"average": round(sum(past) / len(past), 2), "max": round(max(past), 2), "runs": len(past)}


def check_spending(planned_runs: int, raised_cap: float | None = None) -> dict:
    """מסרב אם ההוצאה של היום ועוד ההרצות המתוכננות יעברו את התקרה.

    התקרה היא 5 דולר ביום. אפשר להגדיל אותה רק במפורש (raised_cap מהדף), אף פעם לא להקטין מתחת ל-5
    בלי כוונה — ערך קטן מ-5 פשוט מחמיר.
    """
    cap = DAILY_CAP if raised_cap in (None, "", 0) else float(raised_cap)
    each = cost_estimate()["max"]
    spent = spent_today()
    planned = round(each * planned_runs, 2)
    if spent + planned > cap + 1e-9:
        raise SpendingRefused(
            f"ההרצה נעצרה לפני שנשלחה: היום כבר הוצאו {spent:.2f} דולר במעבדה, ההרצה תעלה בערך {planned:.2f} דולר, "
            f"והתקרה היומית היא {cap:.2f} דולר. כדי להמשיך צריך להגדיל את התקרה במפורש בדף.")
    return {"cap": cap, "spent": spent, "planned": planned, "each": each}


# ---------------------------------------------------------------- הרצה

def post_claude_edit(text: str, system: str, model: str) -> dict:
    """אותה פנייה כמו correct() ב-relisten_rerun: השרת המקומי מחזיק את המפתח, וחותך לקטעים."""
    return rr.correct(text, system, model)


def run_variant(prompt_text: str, base: str = DEFAULT_BASE, model: str = DEFAULT_MODEL, label: str = "הנחיה",
                until: float | None = UNTIL, extra_meta: dict | None = None, raised_cap: float | None = None,
                poster=None, check_spend: bool = True) -> dict:
    """הרצה אחת: תיקון בשרת, שמירה, ספירה, ופסיקה מול השיא. poster — לבדיקות בלבד (בלי פנייה אמיתית)."""
    if not prompt_text.strip():
        raise ValueError("ההנחיה ריקה")
    if check_spend:
        check_spending(1, raised_cap)
    record_before = record_run()
    source = base_text(base, until)
    began = time.time()
    body = (poster or post_claude_edit)(source, prompt_text, model)
    seconds = round(time.time() - began, 1)
    text = (body or {}).get("text") or ""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    folder = os.path.join(RUNS, f"{stamp}-{safe_label(label)}")
    suffix = 2
    while os.path.exists(folder):
        folder = os.path.join(RUNS, f"{stamp}-{safe_label(label)}-{suffix}")
        suffix += 1
    os.makedirs(folder)
    io.open(os.path.join(folder, "prompt.txt"), "w", encoding="utf-8").write(prompt_text)
    io.open(os.path.join(folder, "output.txt"), "w", encoding="utf-8").write(text)
    meta = {"label": label, "imported": False, "model": body.get("model") or model, "dollars": body.get("dollars"),
            "chunks": body.get("chunks"), "truncated": body.get("truncated"), "tokens": body.get("tokens"),
            "base": base, "until": until, "seconds": seconds, "stamp": stamp}
    meta.update(extra_meta or {})
    _write_json(os.path.join(folder, "meta.json"), meta)
    add_to_ledger(label, body.get("dollars") or 0, folder)
    if not text.strip():
        raise RuntimeError("השרת החזיר טקסט ריק")
    score = score_text(text)
    _write_json(os.path.join(folder, "score.json"), score)
    judgement = compare_to_record(score, record_before)
    return {"id": os.path.basename(folder), "folder": folder, "meta": meta, "score": score,
            "judgement": judgement, "sentence": verdict_sentence(judgement)}


# ---------------------------------------------------------------- יומן הלקחים

def check_before(description: str) -> tuple[int, str]:
    """הבדיקה שלפני ניסיון (--check-before). קוד 1 = משהו דומה כבר נפסל."""
    proc = subprocess.run([sys.executable, os.path.join(HERE, "scripts", "regression_check.py"),
                           "--check-before", description], capture_output=True, cwd=HERE,
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=120)
    return proc.returncode, (proc.stdout or b"").decode("utf-8", "replace") + (proc.stderr or b"").decode("utf-8", "replace")


def journal_verdict(verdicts: list[str]) -> str:
    """מתחת לשיא בכל ההרצות — נפסל. כל דבר אחר עוד לא הוכרע: שיא חדש מאמצים רק אחרי הרצה חוזרת."""
    return "נפסל" if verdicts and all(v == record_judge.BELOW for v in verdicts) else "לא הוכרע"


def log_lesson(results: list[dict], hypothesis: str, change: str) -> tuple[int, str]:
    """רושם ניסוי אמיתי (הרצה אחת או שתיים של אותה הנחיה) ביומן הלקחים."""
    first = results[0]
    label = "מעבדת-ההנחיות-" + safe_label(first["meta"].get("label") or "הנחיה")
    parts = []
    for r in results:
        j, s = r["judgement"], r["score"]
        parts.append(f"{s['percent']:.2f}% ({s['correct']} מתוך {s['known']}, {s['errors']} שגיאות), "
                     f"{j['verdict']}, הפרש {j.get('delta')} מול השיא, רעש השופט {j.get('noise')}, "
                     f"עלות {r['meta'].get('dollars')} דולר")
    if len(results) == 2:
        parts.append(f"הפרש בין שתי ההרצות: {abs(results[0]['score']['errors'] - results[1]['score']['errors'])} שגיאות")
    record = first["judgement"]
    outcome = "; ".join(parts) + (f". השיא: {record.get('record_percent')}% ({record.get('record_errors')} שגיאות)"
                                  if record.get("record_percent") is not None else "")
    verdicts = [r["judgement"]["verdict"] for r in results]
    if record_judge.NEW_RECORD in verdicts:
        learned = "נראה שיפור מעבר לרעש. לפני שמאמצים את ההנחיה באתר — להריץ אותה שוב ולראות שהשיפור חוזר."
    elif all(v == record_judge.BELOW for v in verdicts):
        learned = "השינוי הזה בהנחיה הוריד את התיקון מתחת לשיא. לא לחזור עליו בלי סיבה חדשה."
    else:
        learned = f"ההבדל קטן מהרעש (בין שתי הרצות זהות נמדדו {MEASURED_NOISE['errors']} שגיאות). אי אפשר לומר שהשינוי עזר או הזיק."
    args = [sys.executable, os.path.join(HERE, "scripts", "regression_check.py"), "--lesson", label,
            "--hypothesis", hypothesis or "שינוי בהנחיה ישפר את תיקון קלוד בשיעור זילברמן",
            "--change", change, "--outcome", outcome, "--learned", learned, "--verdict", journal_verdict(verdicts)]
    proc = subprocess.run(args, capture_output=True, cwd=HERE, env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=120)
    return proc.returncode, (proc.stdout or b"").decode("utf-8", "replace") + (proc.stderr or b"").decode("utf-8", "replace")


def describe_change(start: str, additions: str, full_edit: bool) -> str:
    what = {"original": "ההנחיה המקורית (prompt3)", "hebrew": "ההנחיה כולה בעברית (התרגום)"}.get(start, start)
    text = f"מעבדת ההנחיות, שיעור זילברמן. נקודת התחלה: {what}."
    if full_edit:
        text += " ההנחיה נערכה בעריכה מלאה."
    if additions.strip():
        text += " תוספות: " + additions.strip()[:400]
    return text


# ---------------------------------------------------------------- שורת הפקודה

def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser(description="מעבדת ההנחיות")
    parser.add_argument("--score", metavar="קובץ", help="לספור קובץ טקסט מול ההכרעות בשמיעה")
    parser.add_argument("--import-past", action="store_true", help="לרשום את שתי ההרצות הקודמות בהיסטוריה")
    parser.add_argument("--list", action="store_true", help="כל ההרצות, מהטובה לגרועה")
    parser.add_argument("--run", action="store_true", help="הרצה אמיתית (בתשלום)")
    parser.add_argument("--start", choices=["original", "hebrew"], default="original")
    parser.add_argument("--additions", default="")
    parser.add_argument("--prompt-file", help="עריכה מלאה: קובץ עם ההנחיה כולה")
    parser.add_argument("--label", default="הנחיה")
    parser.add_argument("--hypothesis", default="")
    parser.add_argument("--twice", action="store_true", help="להריץ פעמיים כדי למדוד רעש")
    parser.add_argument("--raised-cap", type=float, default=None)
    args = parser.parse_args()
    if args.score:
        s = score_text(io.open(args.score, encoding="utf-8").read())
        print(f"{s['percent']:.2f}%  ({s['correct']} מתוך {s['known']} מילים ידועות, {s['errors']} שגיאות)")
        return 0
    if args.import_past:
        for folder in import_past_runs():
            print("נרשם:", os.path.basename(folder))
        return 0
    if args.list:
        for r in sorted(list_runs(), key=lambda r: -r["correct"]):
            print(f"  {r['score']['percent']:6.2f}%  {r['score']['errors']:4d} שגיאות  {r['verdict']:<12} {r['id']}")
        return 0
    if args.run:
        full = io.open(args.prompt_file, encoding="utf-8").read() if args.prompt_file else None
        prompt = build_prompt(args.start, args.additions, full)
        change = describe_change(args.start, args.additions, bool(full))
        code, report = check_before(change)
        print(report)
        times = 2 if args.twice else 1
        check_spending(times, args.raised_cap)
        results = []
        for n in range(times):
            r = run_variant(prompt, label=args.label + (f"-{n + 1}" if times == 2 else ""), raised_cap=args.raised_cap,
                            extra_meta={"start": args.start, "additions": args.additions, "full_edit": bool(full),
                                        "hypothesis": args.hypothesis, "pair": times == 2})
            print(f"{r['score']['percent']:.2f}%  {r['sentence']}")
            results.append(r)
        print(log_lesson(results, args.hypothesis, change)[1])
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
