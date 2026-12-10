# -*- coding: utf-8 -*-
"""יומן ההכרעות על הסרגל, וביטול / ביצוע שוב (08.12.2026).

כל הכרעה בדף ההקלטה (הם צדקו, אנחנו צדקנו, שניהם טועים, בחירת שורה, תיקון מילה, הצעה, לא ברור, ודאי,
ביטול החלטה של כרטיס) — וכל ביטול וביצוע שוב — נרשמים בשורה אחת בקובץ:
    benchmark_private/references/<מבחן>/<הקלטה>/יומן-הכרעות.jsonl
רק מוסיפים לקובץ, אף פעם לא כותבים אותו מחדש. קובץ התיקונים (תיקוני-ייחוס.json) נשאר המצב הנוכחי.

הערימה של "בטל" ו"בצע שוב" נבנית מחדש מהיומן בכל פעם (ולכן נשמרת גם אחרי רענון הדף), לכל הקלטה לבד:
    החלטה או ודאות → נכנסת לערימת הביטול, וערימת "בצע שוב" מתרוקנת
    ביטול          → יוצא מערימת הביטול ונכנס לערימת "בצע שוב"
    ביצוע שוב      → חוזר לערימת הביטול
ביטול וביצוע שוב עוברים באותה דרך כמו החלטה: אותו קובץ תיקונים (reference_corrections.apply_change),
ספירה מחדש של כל הנוסחים, ורישום בהיסטוריה של הסרגל (external_compare.apply_reference_change).
החלטות שנעשו לפני שהיומן נוצר אינן בערימה — אפשר לבטל אותן רק בכפתור "בטל החלטה" שבכרטיס.
"""
from __future__ import annotations

import io
import json
import os
import sys
import time
import uuid

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(HERE, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(HERE, "scripts"))
import external_compare as ec  # noqa: E402
import reference_corrections as rcorr  # noqa: E402

LOG = "יומן-הכרעות.jsonl"
SHOW = 50
ACTION_HE = {"decide": "הכרעה", "certain": "ודאות", "undo": "ביטול", "redo": "ביצוע שוב", "listen": "שמיעה"}
VIA_HE = {"phone": "נענה בטלפון", "desktop": "נענה בבדיקה המהירה", "cloud": "נענה בטלפון (ענן)"}


def log_path(set_id: str, item_id: str) -> str:
    return os.path.join(rcorr.folder(set_id, item_id), LOG)


def read_log(set_id: str, item_id: str) -> list[dict]:
    path = log_path(set_id, item_id)
    out = []
    if os.path.exists(path):
        with io.open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        continue
    return out


def append_log(set_id: str, item_id: str, row: dict) -> dict:
    """שורה אחת, בכתיבה אחת לסוף הקובץ (לא כותבים את הקובץ מחדש)."""
    row = {"seq": uuid.uuid4().hex[:12], "stamp": time.strftime("%Y-%m-%d %H:%M:%S"), **row}
    os.makedirs(rcorr.folder(set_id, item_id), exist_ok=True)
    data = (json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8")
    fd = os.open(log_path(set_id, item_id), os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o644)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)
    return row


def stacks(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """(ערימת ביטול, ערימת ביצוע שוב) — האחרון בסוף."""
    by = {r["seq"]: r for r in rows}
    undo, redo = [], []
    for r in rows:
        if r.get("action") in ("decide", "certain"):
            undo.append(r)
            redo.clear()
        elif r.get("action") == "undo":
            t = by.get(r.get("target"))
            if t and undo and undo[-1]["seq"] == t["seq"]:
                undo.pop()
                redo.append(t)
        elif r.get("action") == "redo":
            t = by.get(r.get("target"))
            if t and redo and redo[-1]["seq"] == t["seq"]:
                redo.pop()
                undo.append(t)
    return undo, redo


def _brief(r: dict | None) -> dict | None:
    if not r:
        return None
    return {k: r.get(k) for k in ("seq", "action", "decision", "decision_he", "span", "old", "new", "certain", "added",
                                  "removed", "id", "certain_before", "certain_after", "stamp")}


def stack_info(set_id: str, item_id: str, rows: list[dict] | None = None) -> dict:
    rows = read_log(set_id, item_id) if rows is None else rows
    undo, redo = stacks(rows)
    return {"can_undo": bool(undo), "can_redo": bool(redo), "undo_top": _brief(undo[-1] if undo else None),
            "redo_top": _brief(redo[-1] if redo else None), "undo_count": len(undo), "redo_count": len(redo)}


def log_view(set_id: str, item_id: str) -> dict:
    """50 השורות האחרונות (החדשה ראשונה) וערימות הביטול."""
    item_id = ec.resolve_item(set_id, item_id)
    rows = read_log(set_id, item_id)
    return {"entries": [dict(r, action_he=ACTION_HE.get(r.get("action"), r.get("action")), via_he=VIA_HE.get(r.get("via"), ""))
                        for r in rows[-SHOW:]][::-1],
            "total": len(rows), **stack_info(set_id, item_id, rows)}


def _span(c: dict | None) -> dict | None:
    if not c:
        return None
    return {"ref_start": c.get("ref_start"), "ref_end": c.get("ref_end"), "spot": c.get("spot")}


def _view_span(res: dict, cid: str | None) -> dict | None:
    """המקום כפי שהדף רואה אותו (במילות הסרגל של ההקלטה), לפי ההחלטה בתצוגת התיקונים."""
    c = next((x for x in res.get("corrections") or [] if x.get("id") == cid), None) if cid else None
    return _span(c)


def _store_item_of(set_id: str, item_id: str, cid: str) -> str:
    if set_id == "plain-30" and item_id == "all":
        for clip in ec._plain_clips():
            if any(c.get("id") == cid for c in rcorr.corrections(set_id, clip["name"])):
                return clip["name"]
    return item_id


# ---------------------------------------------------------------- מהיר: שמירה מיד, ספירה מחדש ברקע (08.12.2026)
#
# קודם כל החלטה חיכתה לספירה מחדש של כל הנוסחים (כ-3 שניות), והדף "קפא". עכשיו:
#   1. ההחלטה נבדקת ונשמרת מיד (אותו קובץ תיקונים, אותו build_entry), ונרשמת ביומן — התשובה חוזרת מהר.
#   2. הספירה מחדש של כל הנוסחים רצה ברקע, אחרי הפסקה קצרה (DEBOUNCE): חמש החלטות מהירות = ספירה אחת.
#      היא בדיוק external_compare.board — אותה ספירה מלאה (לא חלקית), ולכן התוצאה זהה.
#   3. הלוח החדש, וההבדל מהלוח שלפני סבב ההחלטות, נשמרים בזיכרון (rescore_status) ונרשמים בהיסטוריה של הסרגל.
import threading  # noqa: E402

DEBOUNCE = 1.5
_BASE: dict = {}            # (מבחן, הקלטה) ← (חותמת הנתונים, Scorer) — הסרגל המקורי, לא תלוי בתיקונים
_BASE_LOCK = threading.Lock()
_JOBS: dict = {}            # (מבחן, הקלטה) ← מצב הספירה ברקע
_JOBS_LOCK = threading.Lock()


def base_scorer(set_id: str, item_id: str):
    """Scorer לשימוש בסרגל המקורי בלבד (מיקומים, מילים ישנות, כתיב). נבנה מחדש רק כשהנתונים השתנו."""
    stamp = ec._data_stamp(set_id, item_id)
    with _BASE_LOCK:
        hit = _BASE.get((set_id, item_id))
        if hit and hit[0] == stamp:
            return hit[1]
    sc = ec.Scorer(set_id, item_id)
    with _BASE_LOCK:
        _BASE[(set_id, item_id)] = (stamp, sc)
    return sc


def fast_view(sc, set_id: str, item_id: str) -> dict:
    """אותה תצוגת תיקונים כמו external_compare.corrections_view, בלי לבנות את כל הסרגל מחדש."""
    out = []
    if sc.mode == "clips" and sc.item_id == "all":
        for name, (off, _length) in sc.offsets.items():
            for c in rcorr.corrections(set_id, name):
                out.append({**c, "item": name, "ref_start": c["ref_start"] + off, "ref_end": c["ref_end"] + off})
        stale = set()
    else:
        out = [{**c, "item": item_id} for c in rcorr.corrections(set_id, item_id)]
        if sc.mode == "spots":
            truths = {spot["id"]: ec.key_of(mid) for spot, _t, mid in sc.base_truths}
            stale = {c.get("id") for c in out if c.get("spot") is not None
                     and (c["spot"] not in truths or ec.key_of(c.get("old")) != truths[c["spot"]])}
        else:
            known = sc.base_known if sc.mode == "known" else None
            got = rcorr.apply(sc.base_ref, known, [c for c in out if c.get("spot") is None], ec._to_words(sc))
            stale = {c.get("id") for c in got["stale"]}
    for c in out:
        c["stale"] = c.get("id") in stale
    return {"corrections": out, "counts": rcorr.counts(out), "version": ec.ref_version(set_id, item_id),
            "timed": sc.mode in ("known", "spots")}


def _state_of(set_id: str, store: str) -> list[dict]:
    return [dict(c) for c in rcorr.corrections(set_id, store)]


def _schedule(set_id: str, item_id: str, store: str, before: list[dict], version_before: int, session: str) -> None:
    """מסמן שצריך ספירה מחדש. המצב "לפני" נשמר מההחלטה הראשונה בסבב, כדי שהלוח לפני/אחרי יהיה של כל הסבב."""
    key = (set_id, item_id)
    with _JOBS_LOCK:
        job = _JOBS.setdefault(key, {"ready_version": None, "board": None, "last": None, "running": False,
                                     "error": None, "timer": None, "pending": None})
        if job["pending"] is None:
            job["pending"] = {"before": {}, "version_before": version_before}
        job["pending"]["before"].setdefault(store, before)
        job["pending"]["session"] = session
        if job["timer"]:
            job["timer"].cancel()
        job["timer"] = threading.Timer(DEBOUNCE, _run, args=(set_id, item_id))
        job["timer"].daemon = True
        job["timer"].start()


def _run(set_id: str, item_id: str) -> None:
    key = (set_id, item_id)
    with _JOBS_LOCK:
        job = _JOBS[key]
        if job["running"]:                                   # ספירה קודמת עוד רצה — ננסה שוב אחר כך
            job["timer"] = threading.Timer(DEBOUNCE, _run, args=(set_id, item_id))
            job["timer"].daemon = True
            job["timer"].start()
            return
        pending, job["pending"], job["timer"], job["running"] = job["pending"], None, None, True
    try:
        version = ec.ref_version(set_id, item_id)
        before = job["board"] if job["board"] is not None and job["ready_version"] == pending["version_before"] else \
            ec.board(set_id, item_id, corrections=pending["before"])
        after = ec.board(set_id, item_id)
        view = fast_view(base_scorer(set_id, item_id), set_id, item_id)
        changed = sum(1 for c in view["corrections"] if not c.get("confirmed"))
        last = {"stamp": time.strftime("%Y-%m-%d %H:%M:%S"), "board_before": before, "board_after": after,
                "diff": ec.board_diff(before, after), "message": f"הסרגל תוקן ב-{changed} מקומות; כל הנוסחים נספרו מחדש."}
        record = {"version": version, "version_before": pending["version_before"], "action": "rescore",
                  "session": pending.get("session", "")[:40], "counts": view["counts"],
                  "words_before": before["words"], "words_after": after["words"], "board_before": before, "board_after": after}
        rcorr.append_history(set_id, item_id, record)
        try:
            ec._log_open_sessions(set_id, item_id, keep=record["session"])
        except Exception:  # noqa: BLE001 — רישום ביומן הלקחים לא מפיל את הספירה
            pass
        with _JOBS_LOCK:
            job.update(ready_version=version, board=after, last=last, error=None)
    except Exception as err:  # noqa: BLE001
        with _JOBS_LOCK:
            job["error"] = f"הספירה מחדש נכשלה: {err}"
    finally:
        with _JOBS_LOCK:
            job["running"] = False


def rescore_status(set_id: str, item_id: str) -> dict:
    """האם הלוח כבר נספר מול הגרסה הנוכחית של הסרגל, והלוח האחרון (לפני ואחרי)."""
    item_id = ec.resolve_item(set_id, item_id)
    version = ec.ref_version(set_id, item_id)
    with _JOBS_LOCK:
        job = _JOBS.get((set_id, item_id)) or {}
        busy = bool(job.get("pending") or job.get("running"))
        out = {"version": version, "ready_version": job.get("ready_version"), "busy": busy, "error": job.get("error"),
               "ready": not busy and job.get("ready_version") == version}
        if out["ready"] and job.get("last"):
            out["last"] = job["last"]
            out["holders"] = job["board"]["holders"]
    return out


def prime_board(set_id: str, item_id: str) -> None:
    """מוודא שיש בזיכרון לוח של הגרסה הנוכחית — כדי שהלוח "לפני" של שינוי שבא מבחוץ לקובץ התיקונים (הכרעה בשמיעה
    מתור הבדיקה) יהיה נכון. אם כבר יש, או שספירה רצה — לא עושה כלום."""
    item_id = ec.resolve_item(set_id, item_id)
    if cached_board(set_id, item_id) is not None:
        return
    version = ec.ref_version(set_id, item_id)
    b = ec.board(set_id, item_id)
    with _JOBS_LOCK:
        job = _JOBS.setdefault((set_id, item_id), {"ready_version": None, "board": None, "last": None, "running": False,
                                                   "error": None, "timer": None, "pending": None})
        if not job["pending"] and not job["running"]:
            job.update(ready_version=version, board=b)


def forget_board(set_id: str, item_id: str) -> None:
    """הסרגל השתנה בלי שגרסת התיקונים עלתה (הכרעה בדף השמיעה) — הלוח שבזיכרון כבר לא נכון."""
    with _JOBS_LOCK:
        job = _JOBS.get((set_id, item_id))
        if job and not job["pending"] and not job["running"]:
            job.update(ready_version=None, board=None)


def cached_board(set_id: str, item_id: str) -> dict | None:
    """הלוח מהספירה ברקע, אם הוא של הגרסה הנוכחית — כדי לא לספור פעמיים."""
    st = rescore_status(set_id, item_id)
    if not st["ready"]:
        return None
    with _JOBS_LOCK:
        return _JOBS[(set_id, ec.resolve_item(set_id, item_id))]["board"]


def wait_idle(set_id: str, item_id: str, timeout: float = 60) -> dict:
    """לבדיקות: מחכה שהספירה ברקע תסתיים."""
    end = time.time() + timeout
    while time.time() < end:
        with _JOBS_LOCK:
            job = _JOBS.get((set_id, item_id)) or {}
            if not job.get("pending") and not job.get("running") and not job.get("timer"):
                break
        time.sleep(0.05)
    return rescore_status(set_id, item_id)


# ---------------------------------------------------------------- פעולות
def decide(set_id: str, item_id: str, body: dict) -> dict:
    item_id = ec.resolve_item(set_id, item_id)
    decision = body.get("decision")
    if decision not in set(rcorr.DECISIONS) | {"undo"}:
        raise ValueError("החלטה לא מוכרת")
    sc = base_scorer(set_id, item_id)
    if decision != "undo":
        _check_seen(sc, body)
    view = fast_view(sc, set_id, item_id)
    store, entry, remove_id = ec.build_entry(sc, view, body)
    span = _span(entry) if entry else _view_span(view, remove_id)
    if entry is not None and sc.mode == "clips" and item_id == "all":
        span = {"ref_start": body.get("ref_start"), "ref_end": body.get("ref_end"), "spot": None}
    before_state = _state_of(set_id, store)
    old_state, _new_state, removed = rcorr.decide(set_id, store, entry, remove_id)
    res = fast_view(sc, set_id, item_id)
    session = str(body.get("session") or "")[:40]
    rcorr.append_history(set_id, item_id, {"version": res["version"], "version_before": view["version"], "action": decision,
                                           "session": session, "item": store, "correction": entry or (removed[0] if removed else None),
                                           "replaced": removed if entry else [], "counts": res["counts"]})
    _schedule(set_id, item_id, store, before_state, view["version"], session)
    row = append_log(set_id, item_id, {
        "action": "decide", "decision": decision, "decision_he": rcorr.DECISIONS.get(decision, "ביטול החלטה"),
        "item": store, "span": span, "old": (entry or (removed[0] if removed else {})).get("old"),
        "new": entry.get("new") if entry else None, "certain": bool(entry and entry.get("certain")),
        "source": (entry or {}).get("source") or str(body.get("source") or "")[:160],
        "via": str(body.get("via") or "")[:20], "session": session, "version_before": view["version"], "version_after": res["version"],
        "added": [entry] if entry else [], "removed": removed, "ctx": _ctx_of(sc, ([entry] if entry else []) + list(removed))})
    return {**res, "entry": entry, "removed": removed, "store_item": store, "version_before": view["version"],
            "rescoring": True, "log": _brief(row), "stack": stack_info(set_id, item_id)}


SHIFTED = "לא נשמר: הטקסט הנכון זז מאז שהדף נטען (הכרעה בשמיעה או בטלפון). רענן את הדף ונסה שוב"
SHIFTED_REPLAY = "אי אפשר לבטל או לבצע שוב: הטקסט הנכון זז מאז ההחלטה. החלט שוב על המקום"


def _known_ruler(sc) -> bool:
    return getattr(sc, "mode", "") == "known" and bool(getattr(sc, "base_ref", None))


def _check_seen(sc, body: dict) -> None:
    """טז22 (10.12.2026): הכרעה מדף ההקלטה נשלחת עם המילים שהיו בכרטיס (seen). אם הסרגל זז מאז שהדף נטען
    (הכרעה בשמיעה או בטלפון לפני המקום), במספר הזה יש היום מילה אחרת — וההכרעה הייתה נשמרת עליה בשקט.
    עכשיו היא נדחית, ושום דבר לא נכתב. בלי seen (תור הבדיקה, הסנכרון, קריאות ישנות) — כמו קודם; לתור יש בדיקה משלו."""
    seen = body.get("seen")
    if not isinstance(seen, str) or body.get("spot_id") is not None or not _known_ruler(sc):
        return
    try:
        s, e = int(body.get("ref_start")), int(body.get("ref_end"))
    except (TypeError, ValueError):
        return
    if not (0 <= s <= e <= len(sc.base_ref)) or ec._to_words(sc)(seen) != sc.base_ref[s:e]:
        raise ValueError(SHIFTED)


def _ctx_of(sc, corrs: list) -> dict:
    """לכל תיקון ביומן: שלוש מילים לפני ושלוש אחרי בסרגל — כדי שביטול / ביצוע שוב יזהו גם מילה שחוזרת על עצמה."""
    if not _known_ruler(sc):
        return {}
    ref, out = sc.base_ref, {}
    for c in corrs:
        if c and c.get("spot") is None and c.get("id") and isinstance(c.get("ref_start"), int):
            s, e = c["ref_start"], c["ref_end"]
            out[c["id"]] = {"b": ref[max(0, s - 3):s], "a": ref[e:e + 3]}
    return out


def _check_replay(sc, back: list, ctx: dict) -> None:
    """טז23 (10.12.2026): ביטול / ביצוע שוב מחזירים תיקון כפי שנרשם ביומן ביום ההחלטה. אם הסרגל זז מאז, במספר
    הישן יש מילים אחרות — התיקון היה חוזר "לא תואם" או, במילה שחוזרת, חל בשקט על המופע הלא נכון. עכשיו נדחה."""
    if not _known_ruler(sc):
        return
    ref, to_words = sc.base_ref, ec._to_words(sc)
    for c in back:
        if c.get("spot") is not None or not isinstance(c.get("ref_start"), int):
            continue
        s, e = c["ref_start"], c["ref_end"]
        if not (0 <= s <= e <= len(ref)) or to_words(c.get("old") or "") != ref[s:e]:
            raise ValueError(SHIFTED_REPLAY)
        around = ctx.get(c.get("id")) or {}
        if around and (ref[max(0, s - len(around["b"])):s] != around["b"] or ref[e:e + len(around["a"])] != around["a"]):
            raise ValueError(SHIFTED_REPLAY)


def certain(set_id: str, item_id: str, cid: str, value: bool, session: str = "") -> dict:
    item_id = ec.resolve_item(set_id, item_id)
    sc = base_scorer(set_id, item_id)
    view = fast_view(sc, set_id, item_id)
    before = next((c for c in view["corrections"] if c.get("id") == cid), None)
    if before is None:
        raise KeyError("אין החלטה כזאת")
    rcorr.set_certain(set_id, before["item"], cid, value)
    rcorr.append_history(set_id, item_id, {"version": view["version"], "action": "certain", "session": session[:40],
                                           "id": cid, "certain": bool(value)})
    res = fast_view(sc, set_id, item_id)
    row = append_log(set_id, item_id, {
        "action": "certain", "decision": "certain", "decision_he": "ודאי" if value else "לא ודאי",
        "item": before["item"], "id": cid, "span": _span(before), "old": before.get("old"), "new": before.get("new"),
        "certain": bool(value), "certain_before": bool(before.get("certain")), "certain_after": bool(value),
        "session": session[:40], "version_before": view["version"], "version_after": res["version"]})
    return {**res, "log": _brief(row), "stack": stack_info(set_id, item_id)}


def _replay(set_id: str, item_id: str, target: dict, direction: str, session: str) -> dict:
    """מבטל (direction="undo") או מבצע שוב (direction="redo") את השורה target, באותה דרך כמו החלטה."""
    store = target.get("item") or item_id
    sc = base_scorer(set_id, item_id)
    view = fast_view(sc, set_id, item_id)
    if target["action"] == "certain":
        value = target["certain_before"] if direction == "undo" else target["certain_after"]
        rcorr.set_certain(set_id, store, target["id"], bool(value))
    else:
        added, removed = target.get("added") or [], target.get("removed") or []
        drop, back = (added, removed) if direction == "undo" else (removed, added)
        _check_replay(sc, back, target.get("ctx") or {})
        before_state = _state_of(set_id, store)
        rcorr.apply_change(set_id, store, [c["id"] for c in drop], back)
        _schedule(set_id, item_id, store, before_state, view["version"], session[:40])
    res = fast_view(sc, set_id, item_id)
    rcorr.append_history(set_id, item_id, {"version": res["version"], "version_before": view["version"], "action": direction,
                                           "session": session[:40], "item": store, "target": target["seq"],
                                           "correction": ((target.get("added") or target.get("removed") or [None])[0]),
                                           "counts": res["counts"]})
    row = append_log(set_id, item_id, {
        "action": direction, "target": target["seq"], "decision": target.get("decision"),
        "decision_he": target.get("decision_he"), "item": store, "span": target.get("span"), "old": target.get("old"),
        "new": target.get("new"), "certain": target.get("certain"), "session": session[:40],
        "version_before": view["version"], "version_after": res["version"]})
    return {**res, "log": _brief(row), "target": _brief(target), "rescoring": target["action"] != "certain",
            "stack": stack_info(set_id, item_id)}


def undo(set_id: str, item_id: str, session: str = "") -> dict:
    item_id = ec.resolve_item(set_id, item_id)
    stack, _ = stacks(read_log(set_id, item_id))
    if not stack:
        raise ValueError("אין מה לבטל")
    return _replay(set_id, item_id, stack[-1], "undo", session)


def redo(set_id: str, item_id: str, session: str = "") -> dict:
    item_id = ec.resolve_item(set_id, item_id)
    _, stack = stacks(read_log(set_id, item_id))
    if not stack:
        raise ValueError("אין מה לבצע שוב")
    return _replay(set_id, item_id, stack[-1], "redo", session)
