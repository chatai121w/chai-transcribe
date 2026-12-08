# -*- coding: utf-8 -*-
"""הבקשות של מעבדת ההנחיות — מקום אחד לשני השרתים (08.12.2026).

עד היום הקוד הזה ישב בתוך scripts/prompt_lab_server.py (פתחה 3126). עכשיו מרכז הבדיקות שבשרת הראשי
(server/lab_routes.py, /lab/api/prompts/...) והשרת הישן משתמשים באותן פונקציות. הלוגיקה עצמה — ספירה,
שומר ההוצאות, יומן הלקחים, הרצה — ב-scripts/prompt_lab.py (לא שוכפלה).

נוסף: שני שלבים לכל גרסת הנחיה — ניסוי (זילברמן) ואישור (הקלטה אחרת עם טקסט נכון). ראו prompt_lab.py.

כל פונקציה מחזירה (קוד, מילון) — הקוד הוא קוד התשובה של השרת.
"""
from __future__ import annotations

import io
import json
import os
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(HERE, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(HERE, "scripts"))
import prompt_lab as lab  # noqa: E402
import record_judge  # noqa: E402

MAX_BODY = 300_000
JOB = {"running": False, "phase": "", "step": 0, "total": 0, "started": None, "results": [], "error": None,
       "lesson": None, "finished": None, "label": None, "stage": None}
LOCK = threading.Lock()
_ENGINE_ALONE: dict | None = None
_ENGINE_STAMP = object()


def engine_alone() -> dict:
    """המנוע לבד (מאומן-שני עד 34 דקות), באותה ספירה בדיוק — ונספר מחדש כשהסרגל משתנה."""
    global _ENGINE_ALONE, _ENGINE_STAMP
    stamp = lab.ruler_stamp()
    if _ENGINE_ALONE is None or stamp != _ENGINE_STAMP:
        _ENGINE_STAMP = stamp
        from listen_compare import load_versions
        import relisten_rerun as rr
        words = load_versions(lab.OLD_DIR, lab.UNTIL)[0][lab.DEFAULT_BASE]
        errors, known = rr.score_known(lab.reference(), rr.words_norm(words))
        _ENGINE_ALONE = {"errors": errors, "known": known, "correct": known - errors,
                         "percent": round(100.0 * (known - errors) / known, 2)}
    return _ENGINE_ALONE


def run_row(r: dict, version: str | None = None) -> dict:
    m = r["meta"]
    return {"id": r["id"], "label": m.get("label") or r["id"], "imported": bool(m.get("imported")),
            "note": m.get("note") or "", "stamp": m.get("stamp") or r["id"][:15], "start": m.get("start") or "original",
            "additions": (m.get("additions") or "")[:300], "full_edit": bool(m.get("full_edit")),
            "pair": bool(m.get("pair")), "dollars": m.get("dollars"), "model": m.get("model"), "until": m.get("until"),
            "percent": r["score"]["percent"], "correct": r["score"]["correct"], "known": r["score"]["known"],
            "errors": r["score"]["errors"], "verdict": r.get("verdict"), "delta": r.get("delta"),
            "noise": r.get("noise"), "is_record": bool(r.get("is_record")), "version": version}


def _version_of(folder: str) -> str | None:
    try:
        return lab.prompt_sha(io.open(os.path.join(folder, "prompt.txt"), encoding="utf-8").read())
    except OSError:
        return None


def state() -> dict:
    runs = lab.list_runs()
    record = lab.record_run(runs)
    rows = sorted((run_row(r, _version_of(r["folder"])) for r in runs), key=lambda x: (-x["correct"], x["id"]))
    second = next((x for x in rows if x["label"] == lab.PAST_RUNS[1]["label"]), None)
    rec = record["score"] if record else None
    other = second["correct"] if second else (rec["correct"] if rec else 0)
    judge_noise = round(record_judge.noise_in_words(rec["correct"], other, rec["known"])) if rec else None
    with LOCK:
        job = json.loads(json.dumps(JOB, ensure_ascii=False, default=str))
    return {
        "record": dict(rec, id=record["id"], label=record["meta"].get("label")) if rec else None,
        "second": second, "engine": engine_alone(), "measured_noise": lab.MEASURED_NOISE, "judge_noise": judge_noise,
        "original": lab.original_prompt(), "hebrew": lab.hebrew_prompt(), "additions_header": lab.ADDITIONS_HEADER,
        "runs": rows, "cost": lab.cost_estimate(), "spent_today": lab.spent_today(), "cap": lab.DAILY_CAP,
        "model": lab.DEFAULT_MODEL, "job": job, "versions": lab.versions(runs),
        "confirm_sets": list(lab.CONFIRM_SETS),
    }


def status() -> dict:
    with LOCK:
        return json.loads(json.dumps(JOB, ensure_ascii=False, default=str))


def _job_result(r: dict) -> dict:
    score = r["score"]
    return {"id": r["id"], "percent": score["percent"], "errors": score["errors"], "correct": score["correct"],
            "known": score.get("known", score.get("words")), "dollars": r["meta"].get("dollars"),
            "sentence": r["sentence"], "verdict": r["judgement"]["verdict"]}


def run_job(prompt: str, times: int, label: str, extra: dict, raised_cap, hypothesis: str, change: str,
            target: dict | None = None) -> None:
    """הרצה ברקע. target=None — שלב הניסוי (זילברמן); אחרת שלב האישור על {set, item, base}."""
    results = []
    try:
        for n in range(times):
            name = label + (f"-{n + 1}" if times == 2 else "")
            with LOCK:
                JOB.update(step=n + 1, phase=f"הרצה {n + 1} מתוך {times}: קלוד מתקן את השיעור (בדרך כלל פחות מדקה)")
            if target is None:
                r = lab.run_variant(prompt, label=name, raised_cap=raised_cap, extra_meta=dict(extra, pair=times == 2))
            else:
                r = lab.run_confirmation(prompt, target["set"], target["item"], target["base"], label=name,
                                         raised_cap=raised_cap, extra_meta=dict(extra, pair=times == 2))
            results.append(r)
            with LOCK:
                JOB["results"].append(_job_result(r))
        with LOCK:
            JOB["phase"] = "רושם ביומן הלקחים"
        code, out = log_results(results, hypothesis, change, target)
        with LOCK:
            JOB["lesson"] = "נרשם ביומן הלקחים" if code == 0 else "הרישום ביומן הלקחים נכשל: " + out[-300:]
    except lab.SpendingRefused as error:
        with LOCK:
            JOB["error"] = str(error)
    except Exception as error:  # noqa: BLE001 — כל תקלה מוצגת בדף
        traceback.print_exc()
        with LOCK:
            JOB["error"] = f"ההרצה נכשלה: {str(error)[:400]}"
        if results:
            try:
                log_results(results, hypothesis, change, target)
            except Exception:  # noqa: BLE001
                pass
    finally:
        with LOCK:
            JOB.update(running=False, finished=time.strftime("%H:%M:%S"),
                       phase="הסתיים" if not JOB.get("error") else "נעצר")


def log_results(results: list[dict], hypothesis: str, change: str, target: dict | None) -> tuple[int, str]:
    """ניסוי — log_lesson הקיים. אישור — אותו יומן, עם תווית ותוצאה של שלב האישור."""
    if target is None:
        return lab.log_lesson(results, hypothesis, change)
    import subprocess
    first = results[0]
    label = "מעבדת-ההנחיות-אישור-" + lab.safe_label(first["meta"].get("label") or "הנחיה")
    parts = [f"{r['score']['percent']:.2f}% ({r['score']['correct']} מתוך {r['score']['words']}), {r['sentence']} "
             f"עלות {r['meta'].get('dollars')} דולר" for r in results]
    verdicts = [r["judgement"]["verdict"] for r in results]
    if all(v == record_judge.BELOW for v in verdicts):
        learned, verdict = "ההנחיה לא החזיקה בהקלטה אחרת: מתחת לשיא שם. השיפור בזילברמן כנראה התאמה לשיעור אחד.", "נפסל"
    elif record_judge.NEW_RECORD in verdicts:
        learned, verdict = "ההנחיה עברה אישור בהקלטה אחרת, מעבר לרעש. מועמדת לאימוץ אחרי הרצה חוזרת.", "לא הוכרע"
    else:
        learned, verdict = "בהקלטה האחרת ההבדל בתוך הרעש: ההנחיה לא מזיקה שם, אבל גם לא הוכח שהיא עוזרת.", "לא הוכרע"
    args = [sys.executable, os.path.join(lab.HERE, "scripts", "regression_check.py"), "--lesson", label,
            "--hypothesis", hypothesis or "גרסת ההנחיה שעברה ניסוי בזילברמן תחזיק גם בהקלטה אחרת",
            "--change", change + f" שלב אישור: {target['set']} / {target['item']}, בסיס: {target['base']}.",
            "--outcome", "; ".join(parts), "--learned", learned, "--verdict", verdict]
    proc = subprocess.run(args, capture_output=True, cwd=lab.HERE, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                          timeout=120)
    return proc.returncode, (proc.stdout or b"").decode("utf-8", "replace") + (proc.stderr or b"").decode("utf-8", "replace")


def _parse_prompt(body: dict) -> tuple[str, str, str | None, str]:
    start = "hebrew" if body.get("start") == "hebrew" else "original"
    additions = str(body.get("additions") or "")[:20000]
    full = body.get("full_prompt")
    full = str(full)[:100000] if isinstance(full, str) and full.strip() else None
    return start, additions, full, lab.describe_change(start, additions, bool(full))


def check_before(body: dict) -> tuple[int, dict]:
    _, _, _, change = _parse_prompt(body)
    code, report = lab.check_before(change)
    return 200, {"code": code, "report": report, "description": change}


def _target(body: dict) -> dict | None:
    """שלב האישור: לאן ומה. None = שלב הניסוי (זילברמן)."""
    if body.get("stage") != "confirm":
        return None
    t = body.get("target") or {}
    sid, iid, base = str(t.get("set") or ""), str(t.get("item") or ""), str(t.get("base") or "")
    if not (sid and iid and base):
        raise ValueError("בשלב האישור צריך לבחור הקלטה ותמלול בסיס")
    if sid not in lab.CONFIRM_SETS:
        raise ValueError("אפשר להריץ אישור רק על הקלטה עם טקסט נכון מלא")
    return {"set": sid, "item": iid, "base": base}


def start_run(body: dict, launch=None) -> tuple[int, dict]:
    """בודק הכול (הרצה אחרת, תקרה, יומן הלקחים) ומתחיל הרצה ברקע. launch — לבדיקות (במקום חוט אמיתי)."""
    start, additions, full, change = _parse_prompt(body)
    with LOCK:
        if JOB["running"]:
            return 409, {"error": "הרצה אחרת כבר פועלת"}
    try:
        target = _target(body)
    except ValueError as error:
        return 400, {"error": str(error)}
    times = 2 if body.get("twice") else 1
    raised = body.get("raised_cap")
    try:
        raised = float(raised) if raised not in (None, "", False) else None
    except (TypeError, ValueError):
        return 400, {"error": "התקרה המוגדלת אינה מספר"}
    if raised is not None and not (0 < raised <= 50):
        return 400, {"error": "התקרה המוגדלת צריכה להיות בין 0 ל-50 דולר"}
    try:
        each = None
        if target is not None:
            bases = {b["name"]: b for b in lab.confirm_bases(target["set"], target["item"])["bases"]}
            if target["base"] not in bases:
                return 400, {"error": "לא נמצא תמלול בסיס בשם הזה בהקלטה"}
            each = lab.confirm_cost(bases[target["base"]]["text_words"])
        spend = lab.check_spending(times, raised, each=each)
    except lab.SpendingRefused as error:
        return 402, {"error": str(error)}
    except (KeyError, ValueError) as error:
        return 400, {"error": str(error).strip("'")}
    code, report = lab.check_before(change)
    if code == 1 and not body.get("confirm_similar"):
        return 409, {"error": "ניסיון דומה כבר נפסל ביומן הלקחים. קרא את הבדיקה ואשר אם יש סיבה חדשה.",
                     "report": report, "similar": True}
    prompt = lab.build_prompt(start, additions, full)
    label = lab.safe_label(str(body.get("label") or ""))
    extra = {"start": start, "additions": additions, "full_edit": bool(full),
             "hypothesis": str(body.get("hypothesis") or "")[:1000], "prompt_sha": lab.prompt_sha(prompt),
             "stage": lab.STAGE_CONFIRM if target else lab.STAGE_EXPERIMENT}
    with LOCK:
        JOB.update(running=True, phase="מתחיל", step=0, total=times, started=time.strftime("%H:%M:%S"),
                   started_at=time.time(), results=[], error=None, lesson=None, finished=None, label=label,
                   stage=extra["stage"])
    args = (prompt, times, label, extra, raised, extra["hypothesis"], change, target)
    if launch is not None:
        launch(*args)
    else:
        threading.Thread(target=run_job, args=args, daemon=True).start()
    return 200, {"started": True, "spend": spend, "stage": extra["stage"]}


def view_run(run_id: str, what: str) -> tuple[int, dict]:
    runs = {r["id"]: r for r in lab.list_runs()}
    if run_id not in runs or what not in ("prompt", "output", "spots"):
        conf = {c["id"]: c for c in lab.list_confirm_runs()}
        if run_id in conf and what in ("prompt", "output"):
            name = "prompt.txt" if what == "prompt" else "output.txt"
            return 200, {"text": io.open(os.path.join(conf[run_id]["folder"], name), encoding="utf-8").read()}
        return 404, {"error": "לא נמצא"}
    folder = runs[run_id]["folder"]
    if what == "spots":
        record = lab.record_run(list(runs.values()))
        record_text = io.open(os.path.join(record["folder"], "output.txt"), encoding="utf-8").read()
        text = io.open(os.path.join(folder, "output.txt"), encoding="utf-8").read()
        return 200, dict(lab.spots(text, record_text), record_id=record["id"], same=run_id == record["id"])
    name = "prompt.txt" if what == "prompt" else "output.txt"
    return 200, {"text": io.open(os.path.join(folder, name), encoding="utf-8").read()}


def confirm_targets() -> tuple[int, dict]:
    return 200, {"targets": lab.confirm_targets()}


def confirm_bases(set_id: str, item_id: str) -> tuple[int, dict]:
    try:
        out = lab.confirm_bases(set_id, item_id)
    except (KeyError, ValueError) as error:
        return 400, {"error": str(error).strip("'")}
    for b in out["bases"]:
        b["cost"] = lab.confirm_cost(b["text_words"])
    return 200, out


def mark(body: dict) -> tuple[int, dict]:
    try:
        return 200, lab.mark_stage(str(body.get("version") or ""), str(body.get("status") or ""), str(body.get("note") or ""))
    except ValueError as error:
        return 400, {"error": str(error)}
