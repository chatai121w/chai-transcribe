# -*- coding: utf-8 -*-
"""הבקשות של דף ההקלטה (השוואה חיצונית ותיקוני סרגל) — מקום אחד לשני השרתים (08.12.2026).

עד היום הקוד הזה ישב בתוך scripts/external_compare_server.py (פתחה 3125). עכשיו מרכז הבדיקות שבשרת
הראשי (server/lab_routes.py, /lab/api/ext/...) והשרת הישן משתמשים באותן פונקציות בדיוק — אין עותק שני.
הספירה עצמה: scripts/external_compare.py ו-scripts/reference_corrections.py (לא שונו כאן).

כל פונקציה מקבלת מילון (גוף הבקשה) ומחזירה מילון. שגיאה של המשתמש: KeyError (לא נמצא) או ValueError
(בקשה לא תקינה) — והשרת מחזיר אותן כהודעה בעברית.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import sys
import threading

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(HERE, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(HERE, "scripts"))
import external_compare as ec  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import decisions  # noqa: E402 — יומן ההכרעות, ביטול וביצוע שוב

MAX_BODY = 25 * 1024 * 1024          # 25 מגה לבקשה
MAX_TEXT = 3_000_000                 # תווים
MAX_SMALL = 64 * 1024                # החלטות על הסרגל והשוואה לפי בחירה
SAVE_LOCK = threading.Lock()         # שמירה אחת בכל פעם בתוך השרת
SMALL_PATHS = ("ref/decide", "ref/certain", "ref/session-end", "ref/suggest", "ref/undo", "ref/redo", "multi")
HISTORY_NAME = re.compile(r"[\w֐-׿\-. ]{1,120}\.json")


# ------------------------------------------------------------ קריאה
def history(set_id: str, item_id: str) -> list[dict]:
    rows = ec._history_rows(set_id, item_id)
    return [{k: r[k] for k in ("file", "stamp", "source", "overlap", "correct", "words", "percent", "verdict")}
            for r in reversed(rows)]


def sets_payload() -> list[dict]:
    out = []
    for sid, meta in ec.SETS.items():
        items = [{**it, "history": len(ec._history_rows(sid, it["id"]))} for it in ec.list_items(sid)]
        out.append({"id": sid, "title": meta["title"], "about": meta["about"], "overlap": meta["overlap"],
                    "overlap_why": meta["overlap_why"], "items": items})
    return out


def item_title(set_id: str, item_id: str) -> str:
    return next(x["title"] for x in ec.list_items(set_id) if x["id"] == item_id)


def item_payload(set_id: str, item_id: str) -> dict:
    item_id = ec.resolve_item(set_id, item_id)
    meta = ec.SETS[set_id]
    stamp = ec._data_stamp(set_id, item_id)    # לפני הבנייה: אם קובץ משתנה באמצע, נשמרת חותמת ישנה והסרגל ייבנה מחדש
    sc = ec.Scorer(set_id, item_id)
    with decisions._BASE_LOCK:                 # הסרגל המקורי מוכן מראש להחלטה הראשונה (שתהיה מהירה)
        decisions._BASE[(set_id, item_id)] = (stamp, sc)
    return {"set": set_id, "item": item_id, "title": item_title(set_id, item_id), "set_title": meta["title"],
            "about": meta["about"], "method": meta["method"], "unit": meta["unit"], "overlap": meta["overlap"],
            "overlap_why": meta["overlap_why"], "ours": ec.ours_table(set_id, item_id, sc),
            "history": history(set_id, item_id), "ref": ec.ref_status(set_id, item_id, sc),
            "candidates": ec.candidates(set_id, item_id, sc), "notes": list(sc.notes)}


def item_payload_cached(set_id: str, item_id: str) -> dict:
    """item_payload מהזיכרון (09.12.2026), כל עוד הנתונים, התיקונים, דפי השמיעה וההגשות לא השתנו
    (hub.item_stamp). אותה תשובה בדיוק — רק בלי לבנות את הסרגל מחדש בכל כניסה לדף."""
    import hub
    if set_id not in ec.SETS:
        raise KeyError("אין מבחן כזה")
    item_id = ec.resolve_item(set_id, item_id)
    return hub.memo(("ext-item", set_id, item_id), hub.item_stamp(set_id, item_id), lambda: item_payload(set_id, item_id))


def ref_status(set_id: str, item_id: str) -> dict:
    return ec.ref_status(set_id, item_id)


def history_entry(set_id: str, item_id: str, name: str) -> dict:
    item_id = ec.resolve_item(set_id, item_id)
    if not HISTORY_NAME.fullmatch(name or "") or ".." in name:
        raise KeyError("שם קובץ לא תקין")
    path = os.path.join(ec.STORE, set_id, item_id, name)
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def audio_file(set_id: str, item_id: str) -> tuple[str, str]:
    """(נתיב הקובץ, שם להורדה). KeyError אם אין שמע."""
    item_id = ec.resolve_item(set_id, item_id)
    path = ec.audio_path(set_id, item_id)
    if not path or not os.path.exists(path):
        raise KeyError("אין קובץ שמע להקלטה הזאת")
    return path, f"{set_id}-{item_id}{os.path.splitext(path)[1]}"


# ------------------------------------------------------------ שליחה
def _text(body: dict) -> str:
    text = body.get("text") or ""
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        raise ValueError("הטקסט ארוך מדי")
    return text


def parse(body: dict) -> dict:
    name = str(body.get("name") or "")[:200]
    data = base64.b64decode(body.get("data") or "", validate=False)
    if len(data) > MAX_BODY:
        raise ValueError("הקובץ גדול מדי")
    parsed = ec.parse_input(data, name)
    if len(parsed["text"]) > MAX_TEXT:
        raise ValueError("הטקסט ארוך מדי")
    return {"text": parsed["text"], "format": parsed["format"], "words": len(parsed["text"].split())}


def score(body: dict) -> dict:
    sid, iid = body["set"], ec.resolve_item(body["set"], body["item"])
    source = re.sub(r"\s+", " ", str(body.get("source") or "")).strip()[:80]
    if not source:
        raise ValueError("צריך לכתוב את שם השירות")
    parsed = ec.parse_input(_text(body))
    if not parsed["text"].strip():
        raise ValueError("הטקסט ריק")
    overlap = bool(body.get("overlap"))
    res = ec.score(sid, iid, parsed["text"], source, overlap, parsed["segments"])
    res["format"] = parsed["format"]
    if body.get("dry_run"):
        res["saved"] = None
        res["dry_run"] = True
    else:
        with SAVE_LOCK:
            res["saved"] = os.path.relpath(ec.save(sid, iid, parsed["text"], source, overlap, res,
                                                   body.get("format") or parsed["format"]), HERE)
    return res


def examples(body: dict) -> dict:
    sid, iid = body["set"], body["item"]
    parsed = ec.parse_input(_text(body))
    res = ec.score(sid, iid, parsed["text"], body.get("source") or "", bool(body.get("overlap")),
                   parsed["segments"], examples_vs=body.get("vs"), k=0 if body.get("all") else 10)
    return res["examples"]


def ref_decide(body: dict) -> dict:
    sid, iid = body["set"], ec.resolve_item(body["set"], body["item"])
    if body.get("dry_run"):
        raise ValueError("מצב ניסיון: החלטות על הסרגל לא נשמרות")
    with SAVE_LOCK:
        return decisions.decide(sid, iid, body)


def ref_certain(body: dict) -> dict:
    sid, iid = body["set"], ec.resolve_item(body["set"], body["item"])
    if body.get("dry_run"):
        raise ValueError("מצב ניסיון: החלטות על הסרגל לא נשמרות")
    with SAVE_LOCK:
        return decisions.certain(sid, iid, str(body["id"]), bool(body.get("certain")), str(body.get("session") or ""))


def ref_undo(body: dict) -> dict:
    """בטל את ההכרעה האחרונה בהקלטה (Ctrl+Z)."""
    sid, iid = body["set"], ec.resolve_item(body["set"], body["item"])
    if body.get("dry_run"):
        raise ValueError("מצב ניסיון: החלטות על הסרגל לא נשמרות")
    with SAVE_LOCK:
        return decisions.undo(sid, iid, str(body.get("session") or ""))


def ref_redo(body: dict) -> dict:
    """בצע שוב את מה שבוטל אחרון (Ctrl+Y)."""
    sid, iid = body["set"], ec.resolve_item(body["set"], body["item"])
    if body.get("dry_run"):
        raise ValueError("מצב ניסיון: החלטות על הסרגל לא נשמרות")
    with SAVE_LOCK:
        return decisions.redo(sid, iid, str(body.get("session") or ""))


def ref_rescore(set_id: str, item_id: str) -> dict:
    """האם הספירה מחדש ברקע הסתיימה, והלוח לפני ואחרי."""
    return decisions.rescore_status(set_id, item_id)


def ref_log(set_id: str, item_id: str) -> dict:
    """היסטוריית ההכרעות (50 האחרונות) ומצב הביטול."""
    return decisions.log_view(set_id, item_id)


def session_end(body: dict) -> dict:
    sid, iid = body["set"], ec.resolve_item(body["set"], body["item"])
    with SAVE_LOCK:
        logged = ec.end_session(sid, iid, str(body.get("session") or ""))
    return {"logged": bool(logged)}


def suggest(body: dict) -> dict:
    sid, iid = body["set"], ec.resolve_item(body["set"], body["item"])
    spot = body.get("spot_id")
    return ec.suggest(sid, iid, body.get("ref_start"), body.get("ref_end"), None if spot is None else int(spot))


def multi(body: dict) -> dict:
    sid, iid = body["set"], ec.resolve_item(body["set"], body["item"])
    names = body.get("names")
    if not isinstance(names, list) or len(names) > 60 or not all(isinstance(n, str) and len(n) < 200 for n in names):
        raise ValueError("רשימת נוסחים לא תקינה")
    return ec.multi_places(sid, iid, names)


class UnknownPath(Exception):
    """אין נתיב כזה (404)."""


POST = {"parse": parse, "score": score, "examples": examples, "ref/decide": ref_decide, "ref/certain": ref_certain,
        "ref/session-end": session_end, "ref/suggest": suggest, "ref/undo": ref_undo, "ref/redo": ref_redo,
        "multi": multi}


def check_size(path: str, length: int) -> str | None:
    """הודעת שגיאה אם הבקשה גדולה מדי לנתיב הזה (path בלי /api/ בהתחלה)."""
    if length <= 0 or length > MAX_BODY:
        return "הבקשה גדולה מדי (עד 25 מגה)"
    if path in SMALL_PATHS and length > MAX_SMALL:
        return "הבקשה גדולה מדי"
    return None


def post(path: str, body) -> dict:
    """path: למשל "ref/decide". KeyError — לא נמצא; ValueError — בקשה לא תקינה."""
    if not isinstance(body, dict):
        raise ValueError("בקשה לא תקינה")
    fn = POST.get(path)
    if fn is None:
        raise UnknownPath(path)
    return fn(body)
