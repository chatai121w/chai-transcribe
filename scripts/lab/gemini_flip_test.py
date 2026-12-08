# -*- coding: utf-8 -*-
"""ניסוי היפוך תפקידים בתיקון, עם גמיני כמתקן — בחינם (08.12.2026). מרכז הבדיקות, /lab/flip/.

השאלה (הצעה של לאבבל): גמיני לבדו 89.22% בשלושת השיעורים, והמנוע שלנו 63.78%. אולי עדיף שהתמלול של גמיני
יהיה הבסיס של התיקון, והמנועים שלנו רק עדים?

כדי להפריד בין "היפוך התפקידים" לבין "גמיני כמתקן" יש שתי זרועות, באותו מתקן, באותה הנחיה ובאותם שלושה תמלולים.
ההבדל היחיד: מי הבסיס.
  זרוע א — היפוך:  בסיס = גמיני;            עדים = המאומן השני + המדויק
  זרוע ב — ביקורת: בסיס = המדויק (כמו בשיא); עדים = המאומן השני + גמיני
המתקן: gemini-3-flash-preview, חשיבה נמוכה, טמפרטורה 0. ההנחיה: תיקון_שיעור_גמרא_שלושה_עדים.md (בלי ההערות).
קטעים של 1,800 מילים — 9 בקשות לזרוע, 18 בסך הכול: בתוך המכסה החינמית היומית (20).

המפתח: נשלח מהדף פעם אחת ונשאר רק בזיכרון של השרת עד סוף ההרצה. לא נשמר בשום קובץ.
מכסה שנגמרה (429): ההרצה נעצרת, וכל קטע שכבר תוקן שמור — ממשיכים מחר מאותו מקום.
מכיוון שזה אותו מתקן בשתי הזרועות, ההשוואה ביניהן הוגנת. ההשוואה לשיא (קלוד) מוצגת בנפרד.
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "server")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SET_DIR = os.path.join(ROOT, "benchmark_private", "daf-yomi")
RUNS = os.path.join(SET_DIR, "runs")
PROMPT = os.path.join(ROOT, "scripts", "prompts", "תיקון_שיעור_גמרא_שלושה_עדים.md")
MODEL = "gemini-3-flash-preview"
CHUNK_WORDS = 1800
LESSONS = ["general_151849", "general_304989", "general_303619"]
GEM, PRECISE, TRAINED = "גמיני-3-מהיר-חלקי", "חוזר-מדויק", "חוזר-מאומן-שני"
ARMS = {
    "flip": {"name": "היפוך: גמיני בסיס", "folder": "גמיני-מתקן-היפוך", "base": GEM, "second": TRAINED, "third": PRECISE},
    "control": {"name": "ביקורת: המדויק בסיס", "folder": "גמיני-מתקן-ביקורת", "base": PRECISE, "second": TRAINED, "third": GEM},
}
RECORD = "תיקון-שלושה-עדים"

_STATE: dict = {"state": "idle"}
_LOCK = threading.Lock()


def _set(**kw):
    with _LOCK:
        _STATE.update(kw)


def job() -> dict:
    with _LOCK:
        return json.loads(json.dumps(_STATE))


def system_prompt() -> str:
    text = io.open(PROMPT, encoding="utf-8").read()
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S).strip()
    return text.replace("{}", "לא ידוע")


def _text(run: str, les: str) -> str:
    with io.open(os.path.join(RUNS, run, les + ".json"), encoding="utf-8") as fh:
        return json.load(fh)["text"]


def plan() -> list[dict]:
    """כל הקטעים בשתי הזרועות, וכמה מהם כבר תוקנו (שמורים בדיסק)."""
    import text_correction as tc
    from second_witness import parallel_parts, with_witnesses
    out = []
    for arm, cfg in ARMS.items():
        for les in LESSONS:
            chunks = tc.split_into_chunks(_text(cfg["base"], les), CHUNK_WORDS)
            seconds = parallel_parts(chunks, _text(cfg["second"], les))
            thirds = parallel_parts(chunks, _text(cfg["third"], les))
            for i, (c, s, t) in enumerate(zip(chunks, seconds, thirds)):
                path = os.path.join(RUNS, cfg["folder"], "קטעים", f"{les}-{i:02d}.json")
                out.append({"arm": arm, "lesson": les, "i": i, "n": len(chunks), "chunk": c,
                            "message": with_witnesses(c, s, t), "path": path, "done": os.path.isfile(path)})
    return out


def status() -> dict:
    p = plan()
    by_arm = {a: {"name": ARMS[a]["name"], "total": sum(1 for x in p if x["arm"] == a),
                  "done": sum(1 for x in p if x["arm"] == a and x["done"])} for a in ARMS}
    return {"model": MODEL, "chunk_words": CHUNK_WORDS, "arms": by_arm, "job": job(), "key": key_status(),
            "results": results() if all(x["done"] for x in p) else partial_results()}


def _call(key: str, system: str, message: str) -> str:
    import requests
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": message}]}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": 32768, "thinkingConfig": {"thinkingLevel": "low"}}}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    for attempt in range(4):
        r = requests.post(url, headers={"x-goog-api-key": key}, json=body, timeout=600)
        if r.status_code == 400 and "thinking" in r.text.lower() and "thinkingConfig" in body["generationConfig"]:
            del body["generationConfig"]["thinkingConfig"]           # מודל שלא מכיר את הגדרת החשיבה
            continue
        if r.status_code == 429 or "RESOURCE_EXHAUSTED" in r.text:
            raise QuotaOver("המכסה החינמית של גמיני נגמרה להיום. כל קטע שתוקן שמור — ממשיכים מחר מאותו מקום.")
        if r.status_code in (401, 403):
            raise ValueError("גוגל דחה את המפתח")
        if r.status_code >= 500:
            time.sleep(10 * (attempt + 1))
            continue
        if r.status_code >= 400:
            raise ValueError(f"גוגל החזיר שגיאה {r.status_code}: {r.text[:300]}")
        data = r.json()
        parts = ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        if text.strip():
            return text
        time.sleep(5)
    raise ValueError("גמיני החזיר תשובה ריקה כמה פעמים")


class QuotaOver(RuntimeError):
    pass


# ---------------------------------------------------------------- המפתח החינמי של גוגל (שמור במחשב, 08.12.2026)
# המשתמש ביקש לשמור את המפתח במערכת, כדי שאפשר יהיה להריץ בדיקות בלי להדביק אותו כל פעם. נשמר בקובץ מוסתר
# שלא עולה לגיט (*.local), כמו מפתח קלוד ואילבן-לאבס. הבדיקה שהמפתח תקין היא רשימת המודלים — לא צורכת מהמכסה.
KEY_FILE = os.path.join(ROOT, ".env.gemini.local")


def _saved_key() -> str:
    if os.path.isfile(KEY_FILE):
        for line in io.open(KEY_FILE, encoding="utf-8-sig"):
            name, _, value = line.partition("=")
            if name.strip() == "GEMINI_FREE_API_KEY" and value.strip():
                return value.strip()
    return ""


def key_status() -> dict:
    k = _saved_key()
    return {"has_key": bool(k), "masked": ("…" + k[-4:]) if k else None}


def save_key(body: dict) -> dict:
    import requests
    key = str((body or {}).get("key") or "").strip()
    if len(key) < 20 or any(c.isspace() for c in key):
        raise ValueError("זה לא נראה כמו מפתח של גוגל. העתק את כל המפתח, בלי רווחים")
    r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", headers={"x-goog-api-key": key},
                     timeout=20)
    if r.status_code in (400, 401, 403):
        raise ValueError("גוגל דחה את המפתח — בדוק שהעתקת אותו במלואו")
    if r.status_code >= 400:
        raise ValueError(f"לא הצלחתי לבדוק את המפתח מול גוגל (שגיאה {r.status_code})")
    names = [m.get("name", "") for m in (r.json().get("models") or [])]
    tmp = KEY_FILE + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        fh.write("GEMINI_FREE_API_KEY=" + key + "\n")
    os.replace(tmp, KEY_FILE)
    return {"ok": True, "masked": "…" + key[-4:], "model_available": any(n.endswith("/" + MODEL) for n in names)}


def start(body: dict) -> dict:
    key = str((body or {}).get("key") or "").strip() or _saved_key()
    if not key:
        raise ValueError("עוד לא הוזן מפתח")
    if len(key) < 20 or any(c.isspace() for c in key):
        raise ValueError("זה לא נראה כמו מפתח של גוגל")
    if job().get("state") == "running":
        raise ValueError("הניסוי כבר רץ")
    with _LOCK:
        _STATE.clear()
        _STATE.update(state="running", step="מתחיל", done_now=0, started=time.time())
    threading.Thread(target=_run, args=(key,), daemon=True).start()
    return job()


def _run(key: str) -> None:
    from second_witness import clean_answer
    try:
        system = system_prompt()
        todo = [x for x in plan() if not x["done"]]
        for n, x in enumerate(todo, 1):
            _set(step=f"{ARMS[x['arm']]['name']} · {x['lesson']} קטע {x['i'] + 1}/{x['n']} ({n}/{len(todo)})")
            t0 = time.time()
            answer = clean_answer(_call(key, system, x["message"]), x["chunk"])
            os.makedirs(os.path.dirname(x["path"]), exist_ok=True)
            with io.open(x["path"], "w", encoding="utf-8") as fh:
                json.dump({"text": answer, "chunk_words": len(x["chunk"].split()), "answer_words": len(answer.split()),
                           "seconds": round(time.time() - t0, 1), "model": MODEL}, fh, ensure_ascii=False, indent=1)
            with _LOCK:
                _STATE["done_now"] = _STATE.get("done_now", 0) + 1
        _assemble()
        _set(state="done", step="הסתיים", finished=time.time())
    except QuotaOver as e:
        _set(state="paused", step="נעצר", error=str(e), finished=time.time())
    except Exception as e:  # noqa: BLE001
        _set(state="error", step="נכשל", error=str(e)[:400], finished=time.time())
    finally:
        key = None  # noqa: F841 — המפתח לא נשמר אחרי ההרצה


def _assemble() -> None:
    """מחבר את הקטעים לשיעור שלם ושומר כהרצה רגילה (עם הציון), כמו כל הרצה בתיקיית ההרצות."""
    from lesson_benchmark import score_words
    from regression_check import normalise
    p = plan()
    for arm, cfg in ARMS.items():
        for les in LESSONS:
            parts = sorted((x for x in p if x["arm"] == arm and x["lesson"] == les), key=lambda x: x["i"])
            if not all(x["done"] for x in parts):
                continue
            text = " ".join(json.load(io.open(x["path"], encoding="utf-8"))["text"] for x in parts)
            ref = normalise(io.open(os.path.join(SET_DIR, les + ".txt"), encoding="utf-8").read())
            rec = {"lesson": les, "set": "general", "fields": {"מתקן": MODEL, "בסיס": cfg["base"], "עד שני": cfg["second"],
                   "עד שלישי": cfg["third"], "הנחיה": os.path.basename(PROMPT), "chunk_words": CHUNK_WORDS},
                   "score": score_words(ref, normalise(text)), "text": text}
            with io.open(os.path.join(RUNS, cfg["folder"], les + ".json"), "w", encoding="utf-8") as fh:
                json.dump(rec, fh, ensure_ascii=False, indent=1)


def _score(run: str, lessons: list[str]) -> dict | None:
    c = w = 0
    for les in lessons:
        p = os.path.join(RUNS, run, les + ".json")
        if not os.path.isfile(p):
            return None
        s = json.load(io.open(p, encoding="utf-8"))["score"]
        c, w = c + s["correct"], w + s["words"]
    return {"correct": c, "words": w, "percent": round(100 * c / w, 2) if w else None}


def results() -> dict:
    _assemble()
    rows = [{"name": cfg["name"], **(_score(cfg["folder"], LESSONS) or {})} for cfg in ARMS.values()]
    rows.append({"name": "השיא: קלוד עם שלושה עדים (המדויק בסיס)", **(_score(RECORD, LESSONS) or {})})
    rows.append({"name": "גמיני לבד, בלי תיקון", **(_score(GEM, LESSONS) or {})})
    per = []
    for les in LESSONS:
        row = {"lesson": les}
        for arm, cfg in ARMS.items():
            s = _score(cfg["folder"], [les])
            row[arm] = s and s["correct"]
        row["words"] = (_score(RECORD, [les]) or {}).get("words")
        per.append(row)
    return {"complete": True, "rows": rows, "per_lesson": per}


def partial_results() -> dict:
    _assemble()
    done = [les for les in LESSONS if all(os.path.isfile(os.path.join(RUNS, ARMS[a]["folder"], les + ".json")) for a in ARMS)]
    if not done:
        return {"complete": False, "lessons_done": []}
    rows = [{"name": cfg["name"], **(_score(cfg["folder"], done) or {})} for cfg in ARMS.values()]
    rows.append({"name": "השיא: קלוד עם שלושה עדים", **(_score(RECORD, done) or {})})
    return {"complete": False, "lessons_done": done, "rows": rows}
