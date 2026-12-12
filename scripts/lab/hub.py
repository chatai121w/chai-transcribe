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
EC_OF_SET = {"daf-yomi": "daf-yomi", "plain-30": "plain-30", "zilberman": "zilberman", "shapira": "shapira", "clean-gemara": "clean-gemara",
             "daf-yomi-unseen": "gemara-3min"}
LIVE_SETS = {"zilberman": "lesson", "shapira": "lesson"}       # הסרגל משתנה עם כל החלטה — השיא מחושב חי, לא מהמאגר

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


# ====================================================================== זיכרון לחישובים הכבדים (09.12.2026)
# הלוחות, הדף הראשי ונתוני ההקלטה נספרים פעם אחת ונשמרים בזיכרון, עם "חותמת" של הקבצים שהם נבנים מהם
# (זמן שינוי וגודל). כל הכרעה, תיקון סרגל, שמירה בדף השמיעה, הגשה חדשה או רישום במאגר משנים את החותמת —
# והחישוב הבא נעשה מחדש. החותמת זולה (רק קריאת תאריכי קבצים), ולכן נבדקת בכל בקשה.
_MEMO: dict = {}
_MEMO_LOCK = threading.Lock()
_KEY_LOCKS: dict = {}
MEMO_STATS = {"hit": 0, "miss": 0}


def memo(key, stamp, compute):
    """הערך מהזיכרון אם החותמת לא השתנתה; אחרת מחשב (פעם אחת גם כשכמה בקשות מגיעות יחד) ושומר."""
    with _MEMO_LOCK:
        hit = _MEMO.get(key)
        if hit is not None and hit[0] == stamp:
            MEMO_STATS["hit"] += 1
            return hit[1]
        lock = _KEY_LOCKS.setdefault(key, threading.Lock())
    with lock:
        with _MEMO_LOCK:
            hit = _MEMO.get(key)
            if hit is not None and hit[0] == stamp:
                MEMO_STATS["hit"] += 1
                return hit[1]
        value = compute()
        with _MEMO_LOCK:
            _MEMO[key] = (stamp, value)
            MEMO_STATS["miss"] += 1
        return value


def memo_peek(key, stamp):
    """הערך מהזיכרון רק אם הוא עדכני — בלי לחשב."""
    with _MEMO_LOCK:
        hit = _MEMO.get(key)
        return hit[1] if hit is not None and hit[0] == stamp else None


def memo_clear() -> None:
    with _MEMO_LOCK:
        _MEMO.clear()


def files_stamp(*patterns) -> tuple:
    out = []
    for pat in patterns:
        for p in sorted(glob.glob(pat)):
            try:
                st = os.stat(p)
            except OSError:
                continue
            out.append((p, st.st_mtime_ns, st.st_size))
    return tuple(out)


_LDIG: dict = {}


def _state_digest(path: str):
    """תוכן ההכרעות השמורות בלי שעת השמירה: דף השמיעה שומר מחדש (רק את השעה) בכל פתיחה, וזה לא אמור לבטל
    את הלוחות שבזיכרון. הקובץ נקרא רק כשזמן השינוי או הגודל שלו השתנו."""
    import hashlib
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = (st.st_mtime_ns, st.st_size)
    hit = _LDIG.get(path)
    if hit and hit[0] == key:
        return hit[1]
    data = _json(path, None)
    if isinstance(data, dict):
        data = {k: v for k, v in data.items() if k != "saved_at"}
    digest = hashlib.sha1(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    _LDIG[path] = (key, digest)
    return digest


def listen_stamp() -> tuple:
    """כל דפי השמיעה: ההכרעות השמורות (לפי התוכן, בלי שעת השמירה) ונתוני ההשוואה."""
    mids = (("*",), ("reviews", "*"))
    states = sorted(p for mid in mids for p in glob.glob(os.path.join(BP, *mid, LISTEN_STATE)))
    return (tuple((p, _state_digest(p)) for p in states),
            files_stamp(*(os.path.join(BP, *mid, "השוואה.json") for mid in mids)))


def corr_stamp(set_id: str | None = None) -> tuple:
    """תיקוני הסרגל, ההיסטוריה ויומן ההכרעות (בתיקייה הנוכחית של התיקונים — גם תיקייה זמנית בבדיקות)."""
    import reference_corrections as rcorr
    return (rcorr.ROOT, files_stamp(os.path.join(rcorr.ROOT, set_id or "*", "*", "*")))


def registry_stamp() -> tuple:
    return files_stamp(reg.REGISTRY_PATH)


def item_stamp(set_id: str, item_id: str) -> tuple:
    """כל מה שהלוח והנתונים של הקלטה נבנים ממנו."""
    ec = _ec()
    data = None
    if set_id in ec.SETS:
        item_id = ec.resolve_item(set_id, item_id)
        data = (ec._data_stamp(set_id, item_id), ec.ref_version(set_id, item_id))
    return (set_id, item_id, data, corr_stamp(set_id), listen_stamp(), registry_stamp())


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
    b = decisions.cached_board(set_id, item_id)        # אותו לוח בדיוק, אם כבר נספר ברקע
    if b is not None:
        sc = decisions.base_scorer(set_id, item_id)
    else:
        # כמו ec.board (=_board_from(Scorer)), אבל ה-Scorer נבנה פעם אחת ומשמש גם לתצוגת התיקונים וגם כסרגל
        # המקורי להחלטה הראשונה — בדיוק כמו ext_api.item_payload. חוסך בנייה שנייה (כשנייה) בכניסה הראשונה.
        stamp = ec._data_stamp(set_id, item_id)
        sc = ec.Scorer(set_id, item_id)
        b = ec._board_from(sc)
        with decisions._BASE_LOCK:
            decisions._BASE[(set_id, item_id)] = (stamp, sc)
    status = decisions.fast_view(sc, set_id, item_id)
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
        item_id = ec.resolve_item(set_id, item_id)
        return memo(("board", set_id, item_id), item_stamp(set_id, item_id), lambda: ec_board(set_id, item_id))
    return memo(("board", set_id, item_id), item_stamp(set_id, item_id), lambda: registry_board(set_id, item_id))


def board_peek(set_id: str, item_id: str) -> dict | None:
    """הלוח אם כבר נספר מול המצב הנוכחי — בלי לספור (לסרגל הצד)."""
    try:
        return memo_peek(("board", set_id, _ec().resolve_item(set_id, item_id)), item_stamp(set_id, item_id))
    except KeyError:
        return None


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
    """פרטי ההקלטה לראש הדף ולשונית "פרטים" (מהזיכרון, כל עוד הנתונים ודפי השמיעה לא השתנו)."""
    ec = _ec()
    if set_id in ec.SETS:
        item_id = ec.resolve_item(set_id, item_id)
    return memo(("meta", set_id, item_id), item_stamp(set_id, item_id), lambda: _item_meta(set_id, item_id))


def _item_meta(set_id: str, item_id: str) -> dict:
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
    if name == "shapira-chanukah":                    # שיעור שפירא לחנוכה (12.12.2026), כמו זילברמן
        return ("shapira", "lesson")
    return None


WORDS_HE = {"lesson": "שיעור", "milai": "מילאי", "shapira": "שפירא", "compare": "השוואה", "ui": "ממשק", "test": "בדיקה",
            "listen": "שמיעה", "zilberman": "זילברמן", "review": "בדיקה"}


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
    elif name == "shapira-chanukah":
        title = "שיעור רבי משה שפירא · חנוכה"
    elif name.startswith("zilberman"):            # שם התיקייה באנגלית — כותרת בעברית לתצוגה
        tail = name[len("zilberman"):].strip("-_")
        title = "שיעור זילברמן" + (f" · השוואה מ-{tail[:2]}.{tail[2:]}" if len(tail) == 4 and tail.isdigit() else "")
    if not any("֐" <= ch <= "׿" for ch in title):  # עדיין בלי עברית — תרגום מילים מוכרות בשם התיקייה
        title = " ".join(WORDS_HE.get(w.lower(), w) for w in title.replace("_", "-").split("-") if w)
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
    stamp = item_stamp(set_id, LIVE_SETS[set_id]) if set_id in LIVE_SETS else (set_id, registry_stamp())
    return memo(("records", set_id), stamp, lambda: _set_records(set_id))


def _set_records(set_id: str) -> dict:
    out = {"set": set_id, "title": set_title(set_id), "unit": reg.SETS.get(set_id, {}).get("unit", "מילים"),
           "tracks": {}, "source": "registry", "page_set": EC_OF_SET.get(set_id)}
    if set_id in LIVE_SETS:
        ec = _ec()
        item = LIVE_SETS[set_id]
        b = board(set_id, item)                # אותו לוח בדיוק כמו בדף ההקלטה (ומאותו זיכרון)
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
    return memo(("spend",), (lab._today(), files_stamp(lab.LEDGER)), _spend)


def _spend() -> dict:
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
            "spend": spend(), "queue": queue_summary()}


# ====================================================================== סרגל הצד: כל המבחנים וההקלטות (09.12.2026)
def queue_peek() -> list[dict]:
    """כמו check_queue.overview, אבל בלי להתחיל ספירה ברקע: רק תורים שכבר נספרו (השאר — building).
    הדף הראשי וסרגל הצד לא מפעילים את הספירה הכבדה; היא מתחילה בדף התור, בבדיקה בטלפון, או בחימום של השרת."""
    import check_queue as cq
    ec = _ec()
    out = []
    for set_id in cq.SUPPORTED:
        for it in ec.list_items(set_id):
            row = {"set": set_id, "item": it["id"], "title": it["title"], "set_title": ec.SETS[set_id]["title"]}
            try:
                stamp = cq._stamp(set_id, it["id"])
            except Exception as err:  # noqa: BLE001
                out.append({**row, "counts": {"a": 0, "b": 0, "c": 0}, "total": 0, "error": str(err)})
                continue
            with cq._CACHE_LOCK:
                hit = cq._CACHE.get((set_id, it["id"]))
            if hit and hit[0] == stamp:
                out.append({**row, "counts": hit[1]["counts"], "total": hit[1]["total"], "timed": hit[1]["timed"]})
            else:
                out.append({**row, "counts": {"a": 0, "b": 0, "c": 0}, "total": 0, "building": True})
    return out


def queue_summary() -> dict:
    """תור הבדיקה בכל ההקלטות: כמה מקומות מחכים בכל אחת (מה שעוד לא נספר — building)."""
    try:
        rows = queue_peek()
    except Exception as err:  # noqa: BLE001 — התור לא מפיל את הדף
        return {"total": 0, "items": [], "building": False, "error": str(err)}
    return {"total": sum(r.get("total") or 0 for r in rows), "building": any(r.get("building") for r in rows),
            "items": rows}


_PHONE = {"at": 0.0, "url": None}


def phone_url() -> str | None:
    """הכתובת של הבדיקה בטלפון ברשת הפרטית (נשמרת לדקה — הבדיקה פונה לשירות הרשת)."""
    import time
    if time.time() - _PHONE["at"] > 60:
        try:
            import assistant_phone
            base = assistant_phone.secure_base()
        except Exception:  # noqa: BLE001
            base = None
        _PHONE.update(at=time.time(), url=f"{base}/whisper/lab/quiz/" if base else None)
    return _PHONE["url"]


REG_OF_EC = {v: k for k, v in EC_OF_SET.items()}


def _best_record(set_id: str, item_id: str) -> dict | None:
    """השיא הנקי של הקלטה, לתווית הקטנה בסרגל הצד: "מנוע + תיקון" אם יש, אחרת "מנוע לבדו"."""
    holders = None
    if set_id in LIVE_SETS:
        b = board_peek(set_id, item_id)
        if b:
            holders = b["holders"]
    if holders is None:
        r, rset = registry(), REG_OF_EC.get(set_id, set_id)
        holders = {}
        for tr in (rj.ENGINE_TRACK, rj.CORRECTION_TRACK):
            try:
                h = r.record(rset, item_id, tr)
            except Exception:  # noqa: BLE001
                h = None
            if h:
                holders[tr] = {"percent": h["score"]["percent"], "name": h["candidate"]}
    for tr in (rj.CORRECTION_TRACK, rj.ENGINE_TRACK):
        h = holders.get(tr)
        if h and h.get("percent") is not None:
            return {"percent": h["percent"], "track": tr, "name": h.get("name")}
    return None


def nav() -> dict:
    """עץ המבחנים וההקלטות לסרגל הצד, עם שיא, התקדמות בשמיעה ותור בדיקה לכל הקלטה."""
    ec = _ec()
    listen = {}
    for p in listen_all():
        if p["item"]:
            key = (p["item"]["set"], p["item"]["item"])
            d, t = listen.get(key, (0, 0))
            listen[key] = (d + p["decided"], t + p["total"])
    q = queue_summary()
    qmap = {(r["set"], r["item"]): r for r in q["items"]}

    def entry(set_id, item_id, title):
        d = listen.get((set_id, item_id))
        qr = qmap.get((set_id, item_id))
        return {"id": item_id, "title": title, "href": f"/lab/item/{set_id}/{item_id}/",
                "record": _best_record(set_id, item_id),
                "listen": {"decided": d[0], "total": d[1]} if d and d[1] else None,
                "queue": qr.get("total") if qr and not qr.get("building") else None}

    sets = []
    for sid, meta in ec.SETS.items():
        try:
            items = [entry(sid, it["id"], it["title"]) for it in ec.list_items(sid)]
        except Exception as err:  # noqa: BLE001 — מבחן אחד לא מפיל את הסרגל
            items, meta = [], {**meta, "error": str(err)}
        sets.append({"set": sid, "title": meta["title"], "href": f"/lab/sets/{sid}/", "items": items})
    for sid in reg.SETS:
        if sid in EC_OF_SET:
            continue
        items = [entry(sid, i, i) for i in registry().items_of(sid)]
        sets.append({"set": sid, "title": set_title(sid), "href": f"/lab/sets/{sid}/", "items": items})
    return {"sets": sets, "queue": {"total": q["total"], "building": q["building"]}, "phone": phone_url(),
            "quiz": "/lab/quiz/"}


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
