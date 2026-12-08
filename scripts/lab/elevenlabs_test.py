# -*- coding: utf-8 -*-
"""בדיקת אילבן-לאבס כעד ממשפחה אחרת (08.12.2026) — מרכז הבדיקות, /lab/eleven/.

למה: 44% מהשגיאות שנשארות אחרי התיקון הן במקומות ששלושת העדים שלנו (כולם ממשפחת עברית בינה) הסכימו וטעו.
עד ממשפחה אחרת יכול "לפצל" את ההסכמות האלה. גמיני פיצל 65.5% מהן, אבל כשהוא לבד מול שלושה הוא צודק רק
בחצי מהפעמים. לאילבן-לאבס יש גם ציון ביטחון לכל מילה — אולי זה מה שמבדיל.

מה הכלי עושה:
  * שומר את המפתח בקובץ מוסתר במחשב (‎.env.elevenlabs.local‎, לא בגיט) — לא מחזיר אותו לעולם, רק 4 תווים אחרונים;
  * בודק כמה קרדיטים נשארו בחשבון (לפני ואחרי כל הרצה — כך יודעים כמה עלתה);
  * "בדיקת עלות": דקה אחת בלבד, כדי לדעת כמה קרדיטים לדקה לפני ששולחים שיעור שלם;
  * תמלול שיעור שלם מהמבחן (רק השיעורים שיש להם גם תמלול של גמיני), ושמירה כהרצה רגילה בתיקיית ההרצות;
  * מדידה: דיוק מול הטקסט הנכון; פיצול ההסכמות השגויות של שלושת העדים, מול גמיני על אותם מקומות;
    ולפי רצועות ביטחון — האם ביטחון גבוה מבדיל בין חלוקה נכונה לחלוקה שגויה.

הכתובות והשדות לפי התיעוד הרשמי: https://elevenlabs.io/docs/api-reference/speech-to-text/convert
"""
from __future__ import annotations

import io
import json
import math
import os
import subprocess
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
KEY_FILE = os.path.join(ROOT, ".env.elevenlabs.local")
SET_DIR = os.path.join(ROOT, "benchmark_private", "daf-yomi")
RUNS = os.path.join(SET_DIR, "runs")
API = "https://api.elevenlabs.io/v1"
MODELS = ["scribe_v3", "scribe_v2"]
LESSONS = ["general_151849", "general_304989", "general_303619"]   # יש להם תמלול של גמיני — מהקצר לארוך
WITNESSES = ["חוזר-מדויק", "חוזר-מאומן-שני", "חוזר-מאומן-ראשון"]    # שלושת העדים של "תיקון-שלושה-עדים"
GEMINI = "גמיני-3-מהיר-חלקי"
COMPARE = [("חוזר-מדויק", "המנוע המדויק שלנו"), ("חוזר-מאומן-שני", "המנוע המאומן"), (GEMINI, "גמיני 3 מהיר"),
           ("תיקון-שלושה-עדים", "תיקון בקלוד עם שלושה עדים")]
BANDS = [(0.0, 0.5), (0.5, 0.8), (0.8, 0.95), (0.95, 1.01)]

class KeyRejected(ValueError):
    """אילבן-לאבס דחה את המפתח."""


_JOB: dict = {"state": "idle"}
_LOCK = threading.Lock()


# ---------------------------------------------------------------- המפתח
def _read_key() -> str:
    if os.path.isfile(KEY_FILE):
        for line in io.open(KEY_FILE, encoding="utf-8-sig"):
            name, _, value = line.partition("=")
            if name.strip() == "ELEVENLABS_API_KEY" and value.strip():
                return value.strip()
    return os.environ.get("ELEVENLABS_API_KEY", "").strip()


def _headers() -> dict:
    key = _read_key()
    if not key:
        raise ValueError("עוד לא הוזן מפתח")
    return {"xi-api-key": key}


def _subscription() -> dict:
    import requests
    r = requests.get(API + "/user/subscription", headers=_headers(), timeout=20)
    if r.status_code in (400, 401) or "invalid_api_key" in r.text:
        raise KeyRejected("המפתח נדחה בידי אילבן-לאבס — בדוק שהעתקת אותו במלואו")
    if r.status_code == 403:
        raise ValueError("למפתח אין הרשאה לקרוא את פרטי המנוי. אפשר להמשיך, אבל לא נדע כמה קרדיטים נשארו")
    if r.status_code >= 400:
        raise ValueError(f"אילבן-לאבס החזיר שגיאה {r.status_code}")
    d = r.json()
    used, limit = d.get("character_count"), d.get("character_limit")
    return {"tier": d.get("tier"), "used": used, "limit": limit,
            "left": (limit - used) if isinstance(used, int) and isinstance(limit, int) else None,
            "resets": d.get("next_character_count_reset_unix")}


def save_key(body: dict) -> dict:
    key = str((body or {}).get("key") or "").strip()
    if len(key) < 20 or any(c.isspace() for c in key):
        raise ValueError("זה לא נראה כמו מפתח. העתק את כל המפתח מהאתר שלהם (בלי רווחים)")
    old = _read_key() if os.path.isfile(KEY_FILE) else ""
    tmp = KEY_FILE + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        fh.write("ELEVENLABS_API_KEY=" + key + "\n")
    os.replace(tmp, KEY_FILE)
    try:
        sub = _subscription()
    except Exception as e:  # noqa: BLE001
        if isinstance(e, ValueError) and not isinstance(e, KeyRejected):
            return {"ok": True, "masked": "…" + key[-4:], "warning": str(e)}      # למשל 403: המפתח תקין, בלי פרטי מנוי
        if old:                                   # מפתח פסול או תקלה — לא משאירים אותו
            with io.open(KEY_FILE, "w", encoding="utf-8") as fh:
                fh.write("ELEVENLABS_API_KEY=" + old + "\n")
        else:
            os.remove(KEY_FILE)
        if isinstance(e, KeyRejected):
            raise
        raise ValueError("לא הצלחתי לבדוק את המפתח מול אילבן-לאבס: " + str(e)[:200]) from e
    return {"ok": True, "masked": "…" + key[-4:], "subscription": sub}


def status() -> dict:
    key = _read_key()
    out = {"has_key": bool(key), "masked": ("…" + key[-4:]) if key else None, "models": MODELS,
           "lessons": [_lesson_info(les) for les in LESSONS], "job": job()}
    if key:
        try:
            out["subscription"] = _subscription()
        except Exception as e:  # noqa: BLE001 — מציגים את השגיאה, לא מפילים את הדף
            out["subscription_error"] = str(e)
    return out


def _audio_seconds(path: str) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True, timeout=60)
    return float(r.stdout.strip() or 0)


def _lesson_info(les: str) -> dict:
    audio = os.path.join(SET_DIR, les + ".mp3")
    info = {"lesson": les, "seconds": round(_audio_seconds(audio)) if os.path.isfile(audio) else None, "done": []}
    for m in MODELS:
        if os.path.isfile(os.path.join(RUNS, "אילבן-לאבס-" + m, les + ".json")):
            info["done"].append(m)
    return info


# ---------------------------------------------------------------- הרצה
def job() -> dict:
    with _LOCK:
        return dict(_JOB)


def _set(**kw):
    with _LOCK:
        _JOB.update(kw)


def start(body: dict) -> dict:
    body = body or {}
    les = body.get("lesson")
    model = body.get("model") or MODELS[0]
    probe = bool(body.get("probe"))
    if les not in LESSONS:
        raise ValueError("שיעור לא מוכר")
    if model not in MODELS:
        raise ValueError("מודל לא מוכר")
    if not _read_key():
        raise ValueError("עוד לא הוזן מפתח")
    if job().get("state") == "running":
        raise ValueError("כבר רצה בדיקה. חכה שתסתיים")
    with _LOCK:
        _JOB.clear()
        _JOB.update(state="running", lesson=les, model=model, probe=probe, step="מתחיל", started=time.time())
    threading.Thread(target=_run, args=(les, model, probe), daemon=True).start()
    return job()


def _run(les: str, model: str, probe: bool) -> None:
    import requests
    try:
        audio = os.path.join(SET_DIR, les + ".mp3")
        before = _safe_sub()
        with tempfile.TemporaryDirectory() as tmp:
            src = audio
            if probe:                                       # דקה אחת בלבד — למדידת העלות
                src = os.path.join(tmp, "probe.mp3")
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", audio, "-t", "60", "-c", "copy", src],
                               check=True, timeout=120)
            seconds = _audio_seconds(src)
            _set(step=f"שולח {round(seconds / 60, 1)} דקות שמע לאילבן-לאבס", seconds=round(seconds))
            t0 = time.time()
            with open(src, "rb") as fh:
                r = requests.post(API + "/speech-to-text", headers=_headers(), timeout=1800,
                                  files={"file": (os.path.basename(src), fh, "audio/mpeg")},
                                  data={"model_id": model, "language_code": "he", "diarize": "false",
                                        "tag_audio_events": "false", "timestamps_granularity": "word"})
            took = round(time.time() - t0, 1)
        if r.status_code >= 400:
            raise ValueError(f"אילבן-לאבס החזיר שגיאה {r.status_code}: {r.text[:400]}")
        raw = r.json()
        after = _safe_sub()
        credits = (after["used"] - before["used"]) if before and after and isinstance(before.get("used"), int) \
            and isinstance(after.get("used"), int) else None
        words = [{"w": w.get("text", ""), "s": w.get("start"), "e": w.get("end"),
                  "p": round(math.exp(w["logprob"]), 4) if isinstance(w.get("logprob"), (int, float)) else None}
                 for w in raw.get("words") or [] if w.get("type", "word") == "word"]
        result = {"lesson": les, "model": model, "probe": probe, "seconds": round(seconds), "took": took,
                  "credits": credits, "credits_per_minute": round(credits / (seconds / 60)) if credits and seconds else None,
                  "subscription_after": after, "words_returned": len(words),
                  "has_confidence": any(w["p"] is not None for w in words),
                  "text_start": (raw.get("text") or "")[:300]}
        if not probe:
            _set(step="מודד מול הטקסט הנכון ומול שלושת העדים")
            result["analysis"] = analyse(les, raw.get("text") or "", words)
            _save(les, model, raw, words, result)
        _set(state="done", step="הסתיים", result=result, finished=time.time())
    except Exception as e:  # noqa: BLE001
        _set(state="error", step="נכשל", error=str(e), finished=time.time())


def _safe_sub():
    try:
        return _subscription()
    except Exception:  # noqa: BLE001
        return None


def _save(les, model, raw, words, result):
    out = os.path.join(RUNS, "אילבן-לאבס-" + model)
    os.makedirs(out, exist_ok=True)
    a = result["analysis"]
    rec = {"lesson": les, "set": "general", "fields": {"model": model, "מנוע": "אילבן-לאבס", "שפה": "he",
                                                       "זיהוי דוברים": "כבוי"},
           "score": a["score"], "audio_seconds": result["seconds"], "seconds": result["took"],
           "credits": result["credits"], "text": raw.get("text") or "", "words": words}
    with io.open(os.path.join(out, les + ".json"), "w", encoding="utf-8") as fh:
        json.dump(rec, fh, ensure_ascii=False, indent=1)
    with io.open(os.path.join(out, les + ".raw.json"), "w", encoding="utf-8") as fh:
        json.dump(raw, fh, ensure_ascii=False)


# ---------------------------------------------------------------- מדידה
def _norm():
    import sys
    scripts = os.path.dirname(HERE)
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from regression_check import normalise
    return normalise


def _per_ref(ref, hyp, with_index=False):
    from rapidfuzz.distance import Levenshtein
    out = [None] * len(ref)
    for tag, r0, r1, h0, h1 in Levenshtein.opcodes(ref, hyp):
        if tag in ("equal", "replace"):
            m = h1 - h0
            for k in range(r1 - r0):
                j = h0 + min(k, m - 1) if m else None
                out[r0 + k] = j if with_index else (hyp[j] if j is not None else None)
    return out


def _run_text(run, les):
    p = os.path.join(RUNS, run, les + ".json")
    if not os.path.isfile(p):
        return None
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def analyse(les: str, text: str, words: list[dict]) -> dict:
    from rapidfuzz.distance import Levenshtein  # noqa: F401 — נדרש ב-_per_ref
    normalise = _norm()
    with io.open(os.path.join(SET_DIR, les + ".txt"), encoding="utf-8") as fh:
        ref = normalise(fh.read())
    hyp, prob = [], []
    for w in words:                                  # נרמול מילה מילה, כדי שלכל מילה יישאר הביטחון שלה
        for part in normalise(w["w"]):
            hyp.append(part)
            prob.append(w["p"])
    if not hyp:                                      # אם לא חזרו מילים — לפי הטקסט המלא
        hyp, prob = normalise(text), []
    idx = _per_ref(ref, hyp, with_index=True)
    el = [hyp[j] if j is not None else None for j in idx]
    correct = sum(1 for i, w in enumerate(ref) if el[i] == w)
    from rapidfuzz.distance import Levenshtein as L
    ops = L.opcodes(ref, hyp)
    subs = sum(r1 - r0 for t, r0, r1, _, _ in ops if t == "replace")
    dels = sum(r1 - r0 for t, r0, r1, _, _ in ops if t == "delete")
    ins = sum(h1 - h0 for t, _, _, h0, h1 in ops if t == "insert")
    score = {"words": len(ref), "correct": sum(r1 - r0 for t, r0, r1, _, _ in ops if t == "equal"),
             "substitutions": subs, "deletions": dels, "insertions": ins,
             "error_rate": round(100 * (subs + dels + ins) / len(ref), 2) if ref else 0.0}
    score["percent"] = round(100 * score["correct"] / score["words"], 2) if score["words"] else None

    compare = []
    for run, label in COMPARE:
        d = _run_text(run, les)
        if d and d.get("score"):
            s = d["score"]
            compare.append({"name": label, "correct": s["correct"], "words": s["words"],
                            "percent": round(100 * s["correct"] / s["words"], 2)})

    wit = [_run_text(r, les) for r in WITNESSES]
    gem = _run_text(GEMINI, les)
    split = None
    if all(wit):
        a, b, c = (_per_ref(ref, normalise(w["text"])) for w in wit)
        g = _per_ref(ref, normalise(gem["text"])) if gem else None
        S = {"agree_wrong": 0, "el_right": 0, "gem_right": 0, "both_right": 0, "agree_right": 0,
             "el_dissent_wrong": 0, "gem_dissent_wrong": 0, "el_only_right": 0}
        bands = {f"{lo:.2f}-{min(hi, 1):.2f}": {"dissent_right": 0, "dissent_wrong": 0} for lo, hi in BANDS}
        for i, w in enumerate(ref):
            if a[i] is None or not (a[i] == b[i] == c[i]):
                continue
            p = prob[idx[i]] if prob and idx[i] is not None and idx[i] < len(prob) else None
            band = next((f"{lo:.2f}-{min(hi, 1):.2f}" for lo, hi in BANDS if p is not None and lo <= p < hi), None)
            if a[i] != w:
                S["agree_wrong"] += 1
                er, gr = el[i] == w, bool(g) and g[i] == w
                S["el_right"] += er
                S["gem_right"] += gr
                S["both_right"] += er and gr
                S["el_only_right"] += er and not gr
                if er and band:
                    bands[band]["dissent_right"] += 1
            else:
                S["agree_right"] += 1
                if el[i] != w:
                    S["el_dissent_wrong"] += 1
                    if band:
                        bands[band]["dissent_wrong"] += 1
                if g and g[i] != w:
                    S["gem_dissent_wrong"] += 1
        split = {**S, "bands": bands, "has_gemini": bool(gem)}
    return {"score": score, "compare": compare, "split": split}
