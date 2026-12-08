# -*- coding: utf-8 -*-
"""הנתונים של דפי מרכז הבדיקות (08.12.2026): הדף הראשי, רשימות ההקלטות, לוח הדירוג וההיסטוריה.

אין כאן ספירה חדשה. כל מספר מגיע מכלי קיים:
    השיאים של כל מבחן      registry.Registry (המאגר האחד) — ובשיעור זילברמן, שהסרגל שלו משתנה בכל החלטה,
                           external_compare.board (אותו לוח כמו בדף ההקלטה, מול הסרגל הנוכחי)
    לוח הדירוג של הקלטה    external_compare.board — אותה פונקציה בדיוק שהלוח הישן (פתחה 3125) השתמש בה
    הפסיקות                record_judge (השיא של כל הזמנים, רעש)
    ההכרעות בשמיעה         הקבצים שדף השמיעה שומר (החלטות-שמורות.json)
    תיקוני הסרגל           reference_corrections
    יומני המדידות והלקחים   regression_check
    הוצאה על קלוד היום     prompt_lab (יומן ההוצאות של המעבדה)
"""
from __future__ import annotations

import glob
import io
import json
import os
import sys
import threading

LAB = os.path.dirname(os.path.abspath(__file__))
HERE = os.path.dirname(os.path.dirname(LAB))
for _p in (LAB, os.path.join(HERE, "scripts"), os.path.join(HERE, "server")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import record_judge as rj  # noqa: E402
import registry as reg  # noqa: E402

BP = os.path.join(HERE, "benchmark_private")
LISTEN_PAGE = "השוואה-בשמיעה.html"
LISTEN_STATE = "החלטות-שמורות.json"

# מבחן במאגר ← המבחן בדף ההקלטה (external_compare). "גמרא, 3 דקות" הוא שלוש הקלטות מתוך 27 השיעורים שלא נראו.
EC_OF_SET = {"daf-yomi": "daf-yomi", "plain-30": "plain-30", "zilberman": "zilberman", "clean-gemara": "clean-gemara",
             "daf-yomi-unseen": "gemara-3min"}
LIVE_SETS = {"zilberman": "lesson"}       # הסרגל משתנה עם כל החלטה — השיא מחושב חי, לא מהמאגר

KIND_HE = {"ours": "המנוע שלנו", "correction": "תיקון", "prompt-lab": "מעבדת ההנחיות",
           "external-before": "שירות חיצוני", "external-submitted": "הגשה חיצונית"}
KIND_REG = {"engine": "ours", "correction": "correction", "combo": "correction", "external": "external-before"}

_REG_LOCK = threading.Lock()
_REG: dict = {"mtime": None, "reg": None}


def registry() -> reg.Registry:
    """המאגר, נטען מחדש רק כשהקובץ השתנה."""
    with _REG_LOCK:
        try:
            mtime = os.path.getmtime(reg.REGISTRY_PATH)
        except OSError:
            mtime = None
        if _REG["reg"] is None or _REG["mtime"] != mtime:
            _REG["reg"], _REG["mtime"] = reg.Registry(), mtime
        return _REG["reg"]


def _ec():
    import external_compare
    return external_compare


def _json(path, default=None):
    try:
        with io.open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


# ====================================================================== שורת לוח אחת
def category(row: dict) -> str:
    """מאיפה הנוסח: המנוע שלנו / תיקון / מעבדת ההנחיות / שירות חיצוני / הגשה חיצונית."""
    if row.get("note") == "prompt-lab" or str(row.get("name", "")).startswith("מעבדת ההנחיות"):
        return "prompt-lab"
    kind = row.get("kind") or "ours"
    if kind == "ours":
        return "correction" if row.get("track") == rj.CORRECTION_TRACK else "ours"
    return kind


def judged_rows(rows: list[dict], holders: dict) -> list[dict]:
    """לכל שורה: הפסיקה מול מחזיק השיא במסלול שלה (אותו סרגל), והרעש."""
    out = []
    for r in rows:
        row = dict(r)
        row["category"] = category(r)
        row["category_he"] = KIND_HE.get(row["category"], row["category"])
        h = holders.get(r.get("track"))
        row["is_record"] = bool(h and h["name"] == r["name"])
        if h and not row["is_record"]:
            j = rj.judge_one(r["correct"], r["words"], h["correct"])
            row.update(verdict=j["verdict"], delta=j["delta"], noise=j["noise"])
        elif row["is_record"]:
            row["verdict"] = "מחזיק בשיא"
        if r.get("overlap"):
            row["verdict_note"] = "בסיכון לחפיפה — מוצג, לא נכנס לשיא"
        out.append(row)
    return out


# ====================================================================== לוח הדירוג של הקלטה
def ec_board(set_id: str, item_id: str) -> dict:
    """הלוח של הקלטה: כל הנוסחים מול הסרגל הנוכחי — external_compare.board, בלי שינוי."""
    ec = _ec()
    item_id = ec.resolve_item(set_id, item_id)
    import decisions
    b = decisions.cached_board(set_id, item_id) or ec.board(set_id, item_id)   # אותו לוח בדיוק, אם כבר נספר ברקע
    status = decisions.fast_view(decisions.base_scorer(set_id, item_id), set_id, item_id)
    return {"source": "live", "set": set_id, "item": item_id, "words": b["words"], "unit": ec.SETS[set_id]["unit"],
            "holders": b["holders"], "rows": judged_rows(b["rows"], b["holders"]),
            "ruler": {"version": ec.ref_version(set_id, item_id), "counts": status.get("counts") or {}},
            "registry": registry_rows(set_id, item_id)}


def registry_rows(set_id: str, item_id: str) -> list[dict]:
    """הרשומות של ההקלטה במאגר (עם הפסיקה שנקבעה בזמן הרישום), מהחדשה לישנה."""
    rows = registry().query(set=reg.canonical_set(set_id), item=item_id)
    out = [{"candidate": e["candidate"], "kind": e["kind"], "track": e["track"], "score": e["score"],
            "verdict": (e.get("verdict") or {}).get("verdict"), "holder": (e.get("verdict") or {}).get("holder"),
            "overlap": bool(e.get("overlap_risk")), "not_for_record": e.get("not_for_record"),
            "created_at": e["created_at"], "reference_version": e["reference_version"]} for e in rows]
    return sorted(out, key=lambda r: r["created_at"], reverse=True)


def registry_board(set_id: str, item_id: str) -> dict:
    """הלוח של הקלטה שאין לה דף השוואה (המבחן הגדול, רוב 27 השיעורים) — מהמאגר."""
    r = registry()
    set_id = reg.canonical_set(set_id)
    if item_id not in r.items_of(set_id):
        raise KeyError("אין הקלטה כזאת במבחן")
    board = r.board(set_id, item_id)
    holders = {}
    for tr in (rj.ENGINE_TRACK, rj.CORRECTION_TRACK):
        h = r.record(set_id, item_id, tr)
        if h:
            holders[tr] = {"name": h["candidate"], "correct": h["score"]["correct"], "percent": h["score"]["percent"]}
    rows = [{"name": e["candidate"], "correct": e["score"]["correct"], "words": e["score"]["total"],
             "percent": e["score"]["percent"], "kind": KIND_REG.get(e["kind"], "ours"), "track": e["track"],
             "overlap": bool(e.get("overlap_risk")) or bool(e.get("not_for_record")), "stamp": e["created_at"],
             "note": "prompt-lab" if str(e["candidate"]).startswith("מעבדת ההנחיות") else ""} for e in board]
    words = rows[0]["words"] if rows else 0
    return {"source": "registry", "set": set_id, "item": item_id, "words": words,
            "unit": reg.SETS.get(set_id, {}).get("unit", "מילים"), "holders": holders,
            "rows": judged_rows(rows, holders),
            "ruler": {"version": r.current_reference(set_id, item_id), "counts": {}},
            "registry": registry_rows(set_id, item_id)}


def board(set_id: str, item_id: str) -> dict:
    ec = _ec()
    if set_id in ec.SETS:
        return ec_board(set_id, item_id)
    return registry_board(set_id, item_id)


# ====================================================================== מבחנים והקלטות
def set_title(set_id: str) -> str:
    ec = _ec()
    if set_id in ec.SETS:
        return ec.SETS[set_id]["title"]
    return reg.SETS.get(set_id, {}).get("title", set_id)


def items_of(set_id: str) -> list[dict]:
    """ההקלטות של מבחן: [{id, title, has_page}]."""
    ec = _ec()
    if set_id in ec.SETS:
        return [{"id": it["id"], "title": it["title"], "has_page": True,
                 "history": len(ec._history_rows(set_id, it["id"]))} for it in ec.list_items(set_id)]
    if set_id in reg.SETS:
        pages = {it["id"] for it in ec.list_items(EC_OF_SET[set_id])} if set_id in EC_OF_SET else set()
        return [{"id": i, "title": i, "has_page": i in pages, "page_set": EC_OF_SET.get(set_id) if i in pages else None}
                for i in registry().items_of(set_id)]
    raise KeyError("אין מבחן כזה")


def set_payload(set_id: str) -> dict:
    ec = _ec()
    meta = ec.SETS.get(set_id) or {}
    return {"set": set_id, "title": set_title(set_id), "about": meta.get("about", ""), "overlap": meta.get("overlap"),
            "overlap_why": meta.get("overlap_why", ""), "items": items_of(set_id), "has_pages": set_id in ec.SETS}


def item_meta(set_id: str, item_id: str) -> dict:
    """פרטי ההקלטה לראש הדף ולשונית "פרטים"."""
    ec = _ec()
    if set_id in ec.SETS:
        item_id = ec.resolve_item(set_id, item_id)
        meta = ec.SETS[set_id]
        path = ec.audio_path(set_id, item_id)
        return {"set": set_id, "item": item_id, "title": next(x["title"] for x in ec.list_items(set_id) if x["id"] == item_id),
                "set_title": meta["title"], "about": meta["about"], "method": meta["method"], "unit": meta["unit"],
                "overlap": meta["overlap"], "overlap_why": meta["overlap_why"], "has_page": True,
                "audio": bool(path and os.path.exists(path)), "listen": listen_folders_for(set_id, item_id),
                "engines": engine_details(set_id, item_id)}
    if set_id in reg.SETS:
        if item_id not in registry().items_of(set_id):
            raise KeyError("אין הקלטה כזאת במבחן")
        return {"set": set_id, "item": item_id, "title": item_id, "set_title": reg.SETS[set_id]["title"],
                "about": "", "method": "", "unit": reg.SETS[set_id]["unit"], "overlap": None, "overlap_why": "",
                "has_page": False, "audio": False, "listen": [], "engines": []}
    raise KeyError("אין מבחן כזה")


def engine_details(set_id: str, item_id: str) -> list[dict]:
    """פרטי המנועים שידועים לדף השמיעה של ההקלטה (engine_info בהשוואה.json), אם יש."""
    out = []
    for f in listen_folders_for(set_id, item_id):
        data = _json(os.path.join(f["path"], "השוואה.json"), {}) or {}
        info = data.get("engine_info") or {}
        if not info:
            try:
                import listen_compare
                info = listen_compare.engine_details(f["path"], data.get("names") or [])
            except Exception:  # noqa: BLE001 — פרטים בלבד
                info = {}
        for name, d in info.items():
            out.append({"folder": f["name"], "name": name, **{k: v for k, v in (d or {}).items() if isinstance(v, (str, int, float))}})
    return out


# ====================================================================== שמיעה והכרעה
def listen_folders() -> list[str]:
    paths = glob.glob(os.path.join(BP, "*", LISTEN_PAGE)) + glob.glob(os.path.join(BP, "reviews", "*", LISTEN_PAGE))
    return sorted(os.path.dirname(p) for p in paths)


def item_of_folder(name: str) -> tuple[str, str] | None:
    """אותו כלל כמו כפתור "השוואה לתמלול חיצוני" בדף השמיעה."""
    if name.startswith("clean-gemara-"):
        return ("clean-gemara", name)
    if name.startswith("zilberman"):
        return ("zilberman", "lesson")
    return None


def listen_progress(folder: str) -> dict:
    name = os.path.basename(folder)
    data = _json(os.path.join(folder, "השוואה.json"), {}) or {}
    saved = _json(os.path.join(folder, LISTEN_STATE), {}) or {}
    spots = data.get("spots") or []
    bulk = set(((saved.get("meta") or {}).get("bulk") or {}).keys())
    decisions = saved.get("decisions") or {}
    ids = {str(s.get("id")) for s in spots}
    decided = sum(1 for k, v in decisions.items() if v is not None and k in ids and k not in bulk)
    unclear = sum(1 for k, v in decisions.items() if v == "unclear" and k in ids)
    item = item_of_folder(name)
    title = name
    if name.startswith("clean-gemara-"):
        try:
            title = _ec()._clean_title(name)
        except Exception:  # noqa: BLE001
            pass
    elif (data.get("editor") or {}).get("title"):
        title = data["editor"]["title"]
    return {"name": name, "title": title, "path": folder, "decided": decided, "unclear": unclear,
            "bulk": len(bulk & ids), "total": len(spots), "saved_at": saved.get("saved_at"),
            "url": f"/listen/{name}/", "review": os.path.basename(os.path.dirname(folder)) == "reviews",
            "item": {"set": item[0], "item": item[1]} if item else None}


def listen_all() -> list[dict]:
    return [listen_progress(f) for f in listen_folders()]


def listen_folders_for(set_id: str, item_id: str) -> list[dict]:
    return [p for p in listen_all() if p["item"] == {"set": set_id, "item": item_id}]


def corrections_summary() -> list[dict]:
    """תיקוני הסרגל לכל הקלטה: כמה ודאיים, כמה סבירים, כמה לא ברורים."""
    import reference_corrections as rcorr
    out = []
    for path in sorted(glob.glob(os.path.join(rcorr.ROOT, "*", "*", rcorr.FILE))):
        item_dir = os.path.dirname(path)
        set_id, item_id = os.path.basename(os.path.dirname(item_dir)), os.path.basename(item_dir)
        state = rcorr.load(set_id, item_id)
        c = rcorr.counts(state["corrections"])
        try:
            title = next(x["title"] for x in _ec().list_items(set_id) if x["id"] == item_id)
        except Exception:  # noqa: BLE001
            title = f"{set_title(set_id)} · {item_id}"
        out.append({"set": set_id, "item": item_id, "title": title, "version": state.get("version", 0), **c,
                    "url": f"/lab/item/{set_id}/{item_id}/"})
    return out


# ====================================================================== הדף הראשי
def _holder_card(h: dict | None, words: int | None = None) -> dict | None:
    if not h:
        return None
    return {"name": h["name"], "correct": h["correct"], "words": words or h.get("words"), "percent": h["percent"]}


def set_records(set_id: str) -> dict:
    """השיא בכל מסלול: נקי (בלי בסיכון לחפיפה) ועם בסיכון לחפיפה — בנפרד, עם תווית."""
    out = {"set": set_id, "title": set_title(set_id), "unit": reg.SETS.get(set_id, {}).get("unit", "מילים"),
           "tracks": {}, "source": "registry", "page_set": EC_OF_SET.get(set_id)}
    if set_id in LIVE_SETS:
        ec = _ec()
        item = LIVE_SETS[set_id]
        b = ec.board(set_id, item)
        for tr in (rj.ENGINE_TRACK, rj.CORRECTION_TRACK):
            pool = sorted([r for r in b["rows"] if r["track"] == tr], key=lambda r: r.get("stamp") or 0)
            clean = rj.record_holder([r for r in pool if not r["overlap"]])
            withov = rj.record_holder(pool)
            out["tracks"][tr] = {"clean": _holder_card(clean, b["words"]), "with_overlap": _holder_card(withov, b["words"]),
                                 "candidates": len(pool)}
        out.update(source="live", ruler_version=ec.ref_version(set_id, item), items=1, words=b["words"])
        return out
    r = registry()
    out["items"] = len(r.items_of(set_id))
    for tr in (rj.ENGINE_TRACK, rj.CORRECTION_TRACK):
        clean, withov = r.record(set_id, None, tr), r.record(set_id, None, tr, include_overlap=True)
        conv = (lambda e: {"name": e["candidate"], "correct": e["score"]["correct"], "words": e["score"]["total"],
                           "percent": e["score"]["percent"]} if e else None)
        out["tracks"][tr] = {"clean": conv(clean), "with_overlap": conv(withov)}
        if clean or withov:
            out["words"] = (clean or withov)["score"]["total"]
    return out


def spend() -> dict:
    import prompt_lab as lab
    today = lab._today()
    entries = [e for e in lab.read_ledger()["entries"] if e.get("date") == today]
    return {"spent_today": lab.spent_today(), "cap": lab.DAILY_CAP, "entries": entries, "estimate": lab.cost_estimate()}


def read_lessons() -> list[dict]:
    import regression_check as rc
    path = rc.lessons_path()
    rows = []
    if os.path.exists(path):
        for line in io.open(path, encoding="utf-8"):
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
    return rows


def lesson_row(e: dict) -> dict:
    return {"label": e.get("label") or "", "stamp": e.get("stamp") or "", "hypothesis": e.get("hypothesis") or "",
            "change": e.get("change") or "", "outcome": e.get("outcome") or "", "lesson": e.get("lesson") or "",
            "verdict": e.get("verdict") or "", "topic": e.get("topic") or "", "percent": e.get("percent"),
            "correct": e.get("correct"), "words": e.get("words")}


def home() -> dict:
    sets = []
    for sid in reg.SETS:
        try:
            sets.append(set_records(sid))
        except Exception as err:  # noqa: BLE001 — מבחן אחד לא מפיל את הדף
            sets.append({"set": sid, "title": set_title(sid), "error": str(err)})
    lessons = read_lessons()
    return {"sets": sets, "listen": [{k: v for k, v in p.items() if k != "path"} for p in listen_all()],
            "corrections": corrections_summary(), "lessons": [lesson_row(e) for e in lessons[-8:]][::-1],
            "spend": spend()}


# ====================================================================== היסטוריה
def measurements() -> list[dict]:
    """יומן המדידות, וכל מדידה עם הפסיקה מול השיא שהיה לפניה באותו נושא ובאותם נתונים בדיוק."""
    import regression_check as rc
    rows = rc.read_journal()
    groups: dict = {}
    for i, r in enumerate(rows):
        if r.get("correct") is None or not r.get("words") or r.get("void"):
            continue
        key = (r.get("topic") or rc.DEFAULT_TOPIC, json.dumps(r.get("benchmark"), ensure_ascii=False, sort_keys=True),
               r.get("words"), json.dumps(r.get("normalisation"), sort_keys=True), rj.track_of(r.get("fields")))
        groups.setdefault(key, []).append((i, r))
    verdict = {}
    for pool in groups.values():
        pool.sort(key=lambda t: t[1].get("stamp") or "")
        judged = rj.judge_against_record([{"track": "x", "correct": r["correct"], "words": r["words"]} for _, r in pool])
        for (i, _), j in zip(pool, judged):
            verdict[i] = {"verdict": j["verdict"], "delta": j.get("delta"), "noise": j.get("noise"),
                          "is_record": j.get("is_record")}
    out = []
    for i, r in enumerate(rows):
        v = verdict.get(i) or {"verdict": "לא נספר" if r.get("void") else "בלי ציון"}
        out.append({"label": r.get("label") or "", "stamp": r.get("stamp") or "", "topic": r.get("topic") or rc.DEFAULT_TOPIC,
                    "topic_he": rc.TOPICS.get(r.get("topic") or rc.DEFAULT_TOPIC, r.get("topic") or ""),
                    "correct": r.get("correct"), "words": r.get("words"), "percent": r.get("percent"),
                    "track": rj.track_of(r.get("fields")), "note": r.get("note") or "", "engine": r.get("engine") or "",
                    "commit": (r.get("git") or {}).get("commit") or "", **v})
    return out[::-1]


def history() -> dict:
    import regression_check as rc
    return {"measurements": measurements(), "lessons": [lesson_row(e) for e in read_lessons()][::-1],
            "topics": rc.TOPICS}
