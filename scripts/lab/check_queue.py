# -*- coding: utf-8 -*-
"""תור הבדיקה: איפה כדאי לשמוע קודם, לפי חשד (09.12.2026).

הטקסט הנכון של הקלטות המבחן נבנה ממנועים ומהכרעות. כדי לבדוק אותו בלי לשמוע הכול, מסדרים את המקומות לפי
כמה סביר שהוא טועה שם:

  רמה א (החשודים ביותר): מקום בסרגל שבו שני שירותים חיצוניים או יותר, ממשפחות שונות (גוגל, מילאי, לוובל, יוב,
         גרוק, פורטל), כתבו אותו דבר — ושונה ממה שבסרגל. הציון: מספר המשפחות שמסכימות, ועוד תוספת כשגם התיקון
         הטוב ביותר שלנו לא מסכים לסרגל. הבדל של כתיב בלבד (גרשיים, פיסוק, אותיות סופיות, וו כפולה) — לא נכנס.
  רמה ב: מקומות בדף השמיעה שעוד לא הוכרעו (בשיעור זילברמן 156 מתוך 294) — לפי כמה נוסחים חולקים על הנפוץ.
  רמה ג: שאר המקומות שבהם השירותים החיצוניים חולקים על הסרגל אבל לא מסכימים ביניהם ("שניהם טועים").
  מקום שכבר הוכרע (יש לו החלטה בקובץ התיקונים, או שהוכרע בשמיעה) — לא בתור.

ההכרעות נשמרות רק במאגרים שכבר קיימים — אין מאגר שלישי:
  מקום בסרגל         → קובץ התיקונים (decisions.decide — אותה דרך כמו בדף ההקלטה, כולל היומן והספירה ברקע)
  מקום בדף השמיעה    → קובץ ההכרעות של התיקייה (החלטות-שמורות.json), באותה צורה שדף השמיעה כותב, כך שדף
                       השמיעה מציג אותו כמוכרע. הסימון "נענה בבדיקה" נשמר בתוך אותו קובץ (meta.quiz).
שני מכשירים בבת אחת: "הראשון קובע". כל תשובה נושאת את מה שהיה במקום כשהשאלה הוצגה; אם בינתיים הוכרע
במכשיר אחר — התשובה נדחית (409) עם ההכרעה האחרת, והטלפון מדלג הלאה ומראה הערה. אין נעילות שנתקעות.
"""
from __future__ import annotations

import difflib
import io
import json
import os
import re
import sys
import threading
import time

LAB = os.path.dirname(os.path.abspath(__file__))
HERE = os.path.dirname(os.path.dirname(LAB))
for _p in (LAB, os.path.join(HERE, "scripts"), os.path.join(HERE, "server")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import decisions  # noqa: E402
import external_compare as ec  # noqa: E402
import reference_corrections as rcorr  # noqa: E402
import replace_rules  # noqa: E402

SUPPORTED = ("zilberman", "shapira", "clean-gemara", "daf-yomi")      # shapira: נוסף 12.12.2026, בדיוק כמו זילברמן
MAX_SPAN = 6              # מקום ארוך מזה הוא בדרך כלל קטע שנוסח אחד דילג עליו — לא שאלה
CTX = 12                  # מילות הקשר לכל צד שנשלחות לשאלה
MAX_TEXT = 400

# משפחות של שירותים חיצוניים. שני נוסחים מאותה משפחה (גמיני 3 וגמיני 4) נחשבים עד אחד.
FAMILIES = (("gemini", "גוגל", re.compile(r"גוגל|גמיני|gemini|google", re.I)),
            ("milai", "מילאי", re.compile(r"מילאי|milai", re.I)),
            ("lovable", "לוובל", re.compile(r"לוובל|lovable|openai|אופן איי איי", re.I)),
            ("yoob", "יוב", re.compile(r"יוב|yoob", re.I)),
            ("groq", "גרוק", re.compile(r"גרוק|groq", re.I)),
            ("portal", "פורטל הדף היומי", re.compile(r"פורטל", re.I)))
FAMILY_HE = {k: he for k, he, _ in FAMILIES}
TIER_HE = {"a": "שירותים חיצוניים מסכימים נגד הסרגל", "b": "עוד לא הוכרע בשמיעה", "c": "שירותים חולקים על הסרגל"}
SUBMITTED = re.compile(r"\s*\(הוגש [^)]*\)\s*$")


# ====================================================================== משפחות ונרמול
def family_of(row: dict) -> str | None:
    """משפחת השירות החיצוני של נוסח, או None לנוסח שלנו (מנוע, תיקון, מעבדת ההנחיות)."""
    name = str(row.get("name") or "")
    if row.get("note") == "prompt-lab" or name.startswith("מעבדת ההנחיות"):
        return None
    if row.get("kind") == "external-submitted":
        base = SUBMITTED.sub("", name)
        return next((k for k, _he, rx in FAMILIES if rx.search(base)), "other:" + base)
    if row.get("track") == ec.CORRECTION_TRACK:          # תיקון שלנו (גם כשהוא נעזר בשירות חיצוני כעד)
        return None
    return next((k for k, _he, rx in FAMILIES if rx.search(name)), None)


def family_he(fam: str) -> str:
    return FAMILY_HE.get(fam) or fam.split(":", 1)[-1]


_FINALS = str.maketrans("ךםןףץ", "כמנפצ")


def spelling_key(text: str) -> str:
    """מפתח כתיב: בלי ניקוד, גרשיים, פיסוק ורווחים, אותיות סופיות רגילות, וו ויוד כפולות כאחת.
    שני נוסחים עם אותו מפתח שונים רק בכתיב — לא שאלה לשמיעה."""
    t = re.sub(r"[֑-ׇ\"'״׳.,:;?!()\[\]\-–—־\s]", "", text or "").translate(_FINALS)
    return t.replace("וו", "ו").replace("יי", "י")


# ====================================================================== זמנים לשיעורים בלי זמנים בסרגל
_GOLD_TIMES: dict = {}


def gold_times(item_id: str, base_ref: list[str]) -> list | None:
    """לשיעורי המבחן (11 השיעורים) אין זמני מילים בסרגל. יש קובץ זמנים ממנוע (benchmark_private/gold/times),
    ומיישרים אליו: מילה שזהה — הזמן שלה; מילה בפער — לפי השכנות."""
    path = os.path.join(ec.BP, "gold", "times", item_id + ".json")
    if not os.path.exists(path):
        return None
    key = (path, os.path.getmtime(path), len(base_ref))
    if key in _GOLD_TIMES:
        return _GOLD_TIMES[key]
    with io.open(path, encoding="utf-8") as fh:
        words = json.load(fh).get("words") or []
    toks, when = [], []
    for w in words:
        for t in ec.rc.normalise(w.get("w") or ""):
            toks.append(t)
            when.append((w.get("s"), w.get("e")))
    out: list = [None] * len(base_ref)
    for blk in difflib.SequenceMatcher(None, base_ref, toks, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            out[blk.a + k] = when[blk.b + k]
    last = None
    for i in range(len(out)):                      # פער: הזמן של המילה הקודמת שיש לה זמן
        if out[i] is None:
            out[i] = (last[1], last[1]) if last else (0.0, 0.0)
        else:
            last = out[i]
    _GOLD_TIMES.clear()
    _GOLD_TIMES[key] = out
    return out


# ====================================================================== תיקיית השמיעה של הקלטה
def listen_folder(set_id: str, item_id: str) -> str | None:
    """התיקייה שההכרעות בשמיעה שלה בונות את הסרגל (רק לזה יש משמעות לסרגל)."""
    if set_id in ec.KNOWN_LESSONS:                    # זילברמן, ושיעורים כמותו (שפירא לחנוכה)
        return ec.lesson_folder(set_id)
    if set_id == "clean-gemara":
        return os.path.join(ec.BP, item_id)
    return None


def _routes():
    import listen_compare_routes as lcr
    return lcr


def _json(path, default=None):
    try:
        with io.open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _spot_spans(set_id: str, folder: str, state: dict | None = None) -> dict:
    """{מספר מקום: (התחלה, סוף)} ברשימת המילים של הסרגל המקורי. רק בזילברמן ובשיעורים כמותו — שם המקום הוא חלק מהסרגל."""
    if set_id not in ec.KNOWN_LESSONS:
        return {}
    from relisten_rerun import known_reference_base
    spans: dict = {}
    known_reference_base(folder, ec.KNOWN_LESSONS[set_id]["until"], saved=state, spans=spans)
    return spans


def _typed_at(set_id: str, folder: str, state: dict | None = None) -> set[int]:
    """מקומות ברשימת המילים של הסרגל המקורי שהמשתמש קבע בעצמו בשמיעה: כתב מילים משלו, או סימן "ודאי".
    כלל החלפה לא נוגע בהם (10.12.2026, "שמיעה קובעת"); בחירה של נוסח של מנוע — הכלל עדיין מתקן כתיב."""
    if set_id not in ec.KNOWN_LESSONS or not folder:
        return set()
    from relisten_rerun import known_reference_base
    typed: list = []
    known_reference_base(folder, ec.KNOWN_LESSONS[set_id]["until"], saved=state, typed=typed)
    return {i for i, t in enumerate(typed) if t}


def ruler_words(set_id: str, folder: str, state: dict) -> list[str] | None:
    if set_id not in ec.KNOWN_LESSONS:
        return None
    from relisten_rerun import known_reference_base
    return [w for w, _ in known_reference_base(folder, ec.KNOWN_LESSONS[set_id]["until"], saved=state)]


# ====================================================================== בניית התור
_CACHE: dict = {}
_CACHE_LOCK = threading.Lock()


def _stamp(set_id: str, item_id: str) -> tuple:
    p = os.path.join(rcorr.folder(set_id, item_id), rcorr.FILE)
    corr = (os.path.getmtime(p), os.path.getsize(p)) if os.path.exists(p) else None
    folder = listen_folder(set_id, item_id)
    extra = []
    for name in (replace_rules.FILE, SAMPLE_FILE, replace_rules.TOPICS_FILE):   # כלל חדש, מדגם חדש או נושאים — התור נבנה מחדש
        f = os.path.join(folder, name) if folder else ""
        extra.append((os.path.getmtime(f), os.path.getsize(f)) if f and os.path.exists(f) else None)
    g = os.path.join(replace_rules.global_store(folder), replace_rules.FILE) if folder else ""       # הכללים הקבועים, לכל השיעורים
    extra.append((os.path.getmtime(g), os.path.getsize(g)) if g and os.path.exists(g) else None)
    return (ec._data_stamp(set_id, item_id), corr, tuple(extra))


def build(set_id: str, item_id: str) -> dict:
    """כל התור של הקלטה, מהחשוד ביותר. נשמר בזיכרון עד שהנתונים משתנים."""
    if set_id not in ec.SETS:
        raise KeyError("אין מבחן כזה")
    item_id = ec.resolve_item(set_id, item_id)
    if set_id not in SUPPORTED:
        return {"set": set_id, "item": item_id, "items": [], "counts": {"a": 0, "b": 0, "c": 0}, "total": 0,
                "note": "תור הבדיקה עובד בשיעור זילברמן, בשיעור שפירא לחנוכה, בשיעורי הגמרא הנקיים וב-11 השיעורים."}
    folder = listen_folder(set_id, item_id)
    # טז26 (10.12.2026): צילום עקבי. התיקונים וההכרעות נקראים בתוך הנעילה המשותפת (שבתוכה השמירה מזיזה את התיקונים),
    # ובסוף נבדק שהחותמת לא השתנתה. קודם הסרגל מהזיכרון התערבב עם קבצים שנכתבו רגע אחריו, ויצאו 227 שאלות במקום 23.
    out = None
    for _attempt in range(3):
        with rcorr.RULER_LOCK:
            stamp = _stamp(set_id, item_id)
            corrs = rcorr.corrections(set_id, item_id)
            state = _routes().read_state(folder) if folder else {}
        with _CACHE_LOCK:
            hit = _CACHE.get((set_id, item_id))
            if hit and hit[0] == stamp:
                return hit[1]
        out = _build_once(set_id, item_id, folder, corrs, state)
        if _stamp(set_id, item_id) == stamp:
            with _CACHE_LOCK:
                _CACHE[(set_id, item_id)] = (stamp, out)
            return out
    out["unstable"] = True                                          # הנתונים השתנו שוב ושוב בזמן הבנייה: לא נשמר בזיכרון
    return out


def _build_once(set_id: str, item_id: str, folder: str | None, corrs: list[dict], state: dict) -> dict:
    t0 = time.time()
    al = ec._alignments(set_id, item_id)
    sc = al["sc"]
    rows = {r["name"]: r for r in ec.all_rows(sc)}
    fams = {name: family_of(rows.get(name) or {"name": name}) for name in rows}
    stats = {"excluded": 0, "spelling": 0, "long": 0, "rule": 0, "stale": 0}
    items: list[dict] = []
    if sc.mode in ("known", "gold"):
        items += _ref_items(set_id, item_id, sc, al, rows, fams, corrs, folder, state, stats)
    if folder and sc.mode in ("known", "spots"):
        items += _listen_items(set_id, item_id, sc, al, rows, fams, corrs, folder, state, stats)
    if folder and sc.mode == "known" and PARTIAL_PLACES:
        items += _partial_items(set_id, item_id, sc, al, rows, fams, corrs, folder, state)
    # 09.12.2026 — כללי ההחלפה של ההקלטה ("כל X הוא Y"): מקום שהכלל פותר לא נשאל, והנוסחים מוצגים אחרי הכלל
    rules = replace_rules.load(folder)
    items = with_rules(items, rules, stats)
    if sc.mode == "known" and any(not replace_rules.is_sure(r) for r in rules):
        items += _suggest_items(set_id, item_id, sc, al, rows, fams, corrs, folder, state, rules, items, stats)
    # 09.12.2026 — דרגת המשמעות של ההבדל (scripts/lab/severity.py), והסדר לפי חשד ומשמעות יחד:
    # קודם כל המקומות המשמעותיים (בינוני ומעלה), לפי רמת החשד ואז לפי המשמעות; הקלים והלא-מהותיים — בסוף.
    import severity
    for q in items:
        q["severity"] = severity.classify([r.get("text") or "" for r in q.get("readings") or []] or [q.get("place") or "", ""])
        if q.get("by_rule"):                                        # שאלה שכלל פתח: קלה, כדי שלא תיחשב "משמעותית" ותדחק שאלות אמיתיות
            q["severity"] = {"level": 4, "label": severity.LEVELS[4], "why": "הצעה של כלל \"אחוזים גבוהים\"", "rank": severity.RANK[4]}
    # 09.12.2026 — "הטקסט שלנו לבד": מקומות שבהם אף מקור חזק לא כתב כמו הטקסט המתוקן שלנו. הם ראשונים בתור,
    # כי שם הכי סביר שיש טעות שהציון עוד לא רואה. ומדגם אקראי קבוע, להערכת הדיוק על כל המילים.
    best = _best_correction(sc, rows) if sc.mode == "known" else None
    sample = sample_ids(folder)
    for q in items:
        # שאלה שכלל של "אחוזים גבוהים" פתח היא שאלה קלה: היא לא "הטקסט שלנו לבד", ובאה אחרי כל השאלות האמיתיות
        q["alone"] = False if q.get("by_rule") else is_alone(q.get("readings") or [], best)
        q["sample"] = q["id"] in sample
    order = {"a": 0, "b": 1, "c": 2}
    items.sort(key=lambda q: (1 if q.get("by_rule") else 0, 0 if q["alone"] else 1, 0 if q["severity"]["level"] in severity.SIGNIFICANT else 1,
                              order[q["tier"]], -q["severity"]["rank"], -q["score"], q["t0"] if q["t0"] is not None else 1e9))
    counts = {t: sum(1 for q in items if q["tier"] == t) for t in "abc"}
    item_title = next((x["title"] for x in ec.list_items(set_id) if x["id"] == item_id), item_id)
    out = {"set": set_id, "item": item_id, "title": ec.SETS[set_id]["title"], "item_title": item_title,
           "items": items, "counts": counts,
           "total": len(items), "stats": stats, "rules": rules, "topics": replace_rules.topics_of(folder) if folder else [],
           "tier_he": TIER_HE, "built_in": round(time.time() - t0, 2), "stale": stats["stale"],
           "families": sorted({family_he(f) for f in fams.values() if f}), "timed": any(q["t0"] is not None for q in items)}
    return out


# מקורות חזקים (09.12.2026): שירות תמלול אנושי-למחצה, ומודל ששומע את ההקלטה. מנועים ממשפחת ויספר לא נספרים כאן,
# כי הם טועים באותם מקומות כמו המנוע שלנו.
STRONG_WITNESS = re.compile(r"מילאי|מתקן-שומע|ניאון")
SAMPLE_FILE = "מדגם-אקראי.json"


def ctx_fixes(corrs: list[dict], s: int, e: int, before: list[str], after: list[str], to_words, reach: int = CTX) -> list[dict]:
    """מילות ההקשר של שאלה שכבר תוקנו ביד (תיקון של מילה אחת בטקסט הנכון), כדי שהטלפון יציג אותן מתוקנות
    גם בשאלות סמוכות וגם אחרי סגירה ופתיחה. keep: המילה אושרה כמו שהיא (מוחרגת מכללי ההחלפה).
    נכנסת רק מילה שבאמת כתובה באותו מרחק בהקשר שמוצג — אחרת לא מסמנים כלום."""
    out = []
    for c in corrs:
        if c.get("spot") is not None:
            continue
        first, last = int(c["ref_start"]), int(c["ref_end"])
        old = to_words(c.get("old") or "")
        if len(old) != last - first or not old:
            continue
        keep = bool(c.get("confirmed"))
        # תיקון של כמה מילים (09.12.2026, אחרי ביקורת: ההקשר הציג את המילים הישנות): המילה הראשונה נושאת את כל הטקסט החדש,
        # והשאר מסומנות ריקות, עם אותו מזהה. כך הטלפון מציג את ההקשר כפי שהוא כתוב עכשיו, בלי שינוי בצורת הנתונים.
        for k, idx in enumerate(range(first, last)):
            if s - reach <= idx < s:
                side, d = "before", s - idx
                shown = before[-d] if d <= len(before) else None
            elif e <= idx < e + reach:
                side, d = "after", idx - e + 1
                shown = after[d - 1] if d <= len(after) else None
            else:
                continue
            if shown is None or to_words(shown) != [old[k]]:
                continue
            new = shown if keep else ((c.get("new") or "") if k == 0 or last - first == 1 else "")
            out.append({"side": side, "d": d, "old": shown, "new": new, "id": c.get("id"), "keep": keep})
    return out


def with_rules(items: list[dict], rules: list[dict], stats: dict | None = None) -> list[dict]:
    """מחיל את כללי ההחלפה של ההקלטה על התור: כל נוסח עובר דרך הכללים, ונוסחים שנעשו זהים מתאחדים.
    מקום שנשאר בו נוסח אחד בלבד — הכלל פתר אותו, והוא לא נשאל. ההקשר והמקום המודגש לא משתנים כאן."""
    if not rules:
        return items
    out = []
    unsure = any(not replace_rules.is_sure(r) for r in rules)
    for q in items:
        merged: dict = {}
        prev, nxt = (q.get("before") or [None])[-1], (q.get("after") or [None])[0]
        for r in q.get("readings") or []:
            text = replace_rules.apply_text(r.get("text") or "", rules, prev, nxt)[0]
            key = " ".join(c for c in (replace_rules.core(w) for w in text.split()) if c)     # כמו בטלפון: סימן שעומד לבד לא נספר
            g = merged.get(key)
            if g is None:
                merged[key] = {**r, "text": text, "names": list(r.get("names") or []), "families": list(r.get("families") or [])}
                continue
            g["names"] += [n for n in (r.get("names") or []) if n not in g["names"]]
            g["families"] = sorted(set(g["families"]) | set(r.get("families") or []))
            g["count"] = len(g["names"]) or int(g.get("count") or 0) + int(r.get("count") or 0)
            g["external"] = len(g["families"])
            g["is_ref"] = bool(g.get("is_ref") or r.get("is_ref"))
            g["is_main"] = bool(g.get("is_main") or r.get("is_main"))
        # רק מקום שהכלל באמת איחד בו נוסחים. שאלה על מילים שנשארו במקום שתוקן בחלקו לא יורדת גם אז: המילים שלה אינן
        # ידועות עד שאדם מכריע, ובלי השאלה הן היו נשארות שוב בלי הכרעה ובלי ספירה (נמצא בביקורת 09.12).
        if len(merged) <= 1 and len(q.get("readings") or []) > 1 and not q.get("partial"):
            if stats is not None:
                stats["rule"] = stats.get("rule", 0) + 1
            continue
        # ההקשר והמקום נשארים כפי שהם כתובים בטקסט: הטלפון מציג אותם אחרי הכלל בעצמו, ותיקון של מילה
        # נשלח חזרה לפי המילה המקורית — אחרת המחשב לא ימצא אותה.
        q = {**q, "readings": list(merged.values())}
        if unsure:
            # כלל של "אחוזים גבוהים" לא מאחד ולא סוגר: הוא רק מציע. ההצעה נשלחת עם המקום, והטלפון מציג אותה ראשונה.
            place = q.get("place") or ""
            now = replace_rules.apply_text(place, rules, prev, nxt)[0]
            then = " ".join(replace_rules.apply_words(place.split(), rules, prev, nxt, level="all"))
            if then != now:
                q["suggest"] = then
        out.append(q)
    return out


MAX_RULE_ITEMS = 40       # כמה שאלות לכל היותר כללי "אחוזים גבוהים" פותחים בבת אחת


def _suggest_items(set_id, item_id, sc, al, rows, fams, corrs, folder, state, rules, items, stats) -> list[dict]:
    """מקומות שבהם כל המנועים הסכימו (ולכן אינם בתור), אבל כלל של "אחוזים גבוהים" מציע מילה אחרת (09.12.2026).
    כל מקום כזה נשאל כשאלה רגילה, קלה: המילה שכתובה מול ההצעה של הכלל. "כן" על ההצעה הוא תיקון יד רגיל; בחירה במילה
    שכתובה מאשרת אותה, והכלל לא יציע שם שוב. מילה שאדם כבר תיקן או אישר, ומקום שכבר נשאל — לא נשאלים שוב."""
    ref, show, n = sc.base_ref, sc.base_show, len(sc.base_ref)
    busy = [not k for k in (sc.base_known or [True] * n)]
    for s, e in _spot_spans(set_id, folder, state).values():   # מקום שמיעה: פתוח — ההצעה מוצגת בתוך השאלה שלו;
        for k in (range(max(0, s - 1), min(n, s + 1)) if s == e else range(s, min(e, n))):   # הוכרע — לא שואלים שוב
            busy[k] = True
    for c in corrs:
        if c.get("spot") is None:
            for k in range(max(0, int(c["ref_start"])), min(n, int(c["ref_end"]))):
                busy[k] = True
    for q in items:
        if q.get("ref_start") is not None:
            for k in range(max(0, int(q["ref_start"])), min(n, int(q["ref_end"]))):
                busy[k] = True
    cands = [c for c in al["cands"] if c[0] in rows]
    times = sc.times
    out = []
    for i in range(n):
        if busy[i]:
            continue
        hint = replace_rules.suggest_word(show[i], rules, show[i - 1] if i else None, show[i + 1] if i + 1 < n else None)
        if not hint:
            continue
        if len(out) >= MAX_RULE_ITEMS:                              # כלל על מילה נפוצה לא מציף את התור; השאר ייפתחו כשאלה ייסגרו
            stats["rule_more"] = stats.get("rule_more", 0) + 1
            continue
        groups = _group({c[0]: _reading(c, i, i + 1) for c in cands}, fams)
        readings = _public_readings(groups, ref[i], show[i])
        hint_key = " ".join(ec._to_words(sc)(hint))
        if not any(r["key"] == hint_key for r in readings):
            readings.append({"text": hint, "key": hint_key, "count": 0, "names": [], "families": [], "external": 0,
                             "is_ref": False, "is_main": False})
        t0, t1 = (times[i][0], times[i][1]) if times and i < len(times) else (None, None)
        out.append({"id": f"r:{i}-{i + 1}", "kind": "ref", "tier": "c", "score": 0.4, "why": "כלל של \"אחוזים גבוהים\" מציע כאן מילה אחרת",
                    "ref_start": i, "ref_end": i + 1, "old_key": ref[i], "spot_id": None,
                    "t0": round(t0, 2) if t0 is not None else None, "t1": round(t1, 2) if t1 is not None else None,
                    "before": show[max(0, i - CTX):i], "place": show[i], "after": show[i + 1:i + 1 + CTX],
                    "fixed": ctx_fixes(corrs, i, i + 1, show[max(0, i - CTX):i], show[i + 1:i + 1 + CTX], ec._to_words(sc)),
                    "readings": readings, "expect": None, "suggest": hint, "by_rule": True})
    return out


def is_alone(readings: list[dict], ours: str | None) -> bool:
    """האם הטקסט המתוקן שלנו עומד לבד: יש במקום לפחות שני מקורות חזקים, ואף אחד מהם לא כתב כמונו."""
    if not ours:
        return False
    mine = next((r for r in readings if ours in (r.get("names") or [])), None)
    if mine is None:
        return False
    strong = {n for r in readings for n in (r.get("names") or []) if STRONG_WITNESS.search(n) and n != ours}
    if len(strong) < 2:
        return False
    return not any(STRONG_WITNESS.search(n) and n != ours for n in (mine.get("names") or []))


def sample_ids(folder: str | None) -> set:
    """המקומות שבמדגם האקראי של ההקלטה (ריק אם עוד לא הוגרל)."""
    data = _json(os.path.join(folder, SAMPLE_FILE), {}) if folder else {}
    return set((data or {}).get("ids") or [])


def make_sample(set_id: str, item_id: str, size: int = 30, seed: int = 9122026) -> dict:
    """מגריל פעם אחת מדגם אקראי מכל המקומות שעוד לא הוכרעו בשמיעה, ושומר אותו בתיקיית ההקלטה.

    המדגם קבוע: הוא לא משתנה כשמכריעים מקומות, כדי שההערכה תישאר הוגנת (מי שנכנס למדגם נשאר בו).
    """
    import random
    item_id = ec.resolve_item(set_id, item_id)
    folder = listen_folder(set_id, item_id)
    if not folder:
        raise KeyError("להקלטה הזאת אין דף שמיעה")
    path = os.path.join(folder, SAMPLE_FILE)
    old = _json(path, None)
    if old:
        return old
    # האוכלוסייה: מקומות השמיעה שבתור (עוד לא הוכרעו, ואפשר לשאול עליהם) — כך כל מקום במדגם באמת נשאל
    pool = sorted(q["spot_id"] for q in build(set_id, item_id)["items"] if q["kind"] == "listen")
    picked = sorted(random.Random(seed).sample(pool, min(size, len(pool))))
    out = {"created": time.strftime("%Y-%m-%d %H:%M"), "seed": seed, "population": len(pool), "ids": [f"s:{i}" for i in picked]}
    with io.open(path, "w", encoding="utf-8") as handle:
        json.dump(out, handle, ensure_ascii=False, indent=1)
    with _CACHE_LOCK:
        _CACHE.pop((set_id, item_id), None)
    return out


def _best_correction(sc, rows: dict) -> str | None:
    words = sc.total
    pool = [r for r in rows.values() if r.get("track") == ec.CORRECTION_TRACK and r.get("words") == words]
    return max(pool, key=lambda r: r["correct"])["name"] if pool else None


def _reading(c, s: int, e: int) -> tuple[str, str]:
    """(מפתח מנורמל, טקסט לתצוגה) של נוסח במקום [s, e) בסרגל המקורי."""
    _name, norm_w, surf, lo, hi = c
    a, b = min(lo[s:e]), max(hi[s:e])
    return " ".join(norm_w[a:b]), " ".join(surf[a:b])


def _group(readings: dict, fams: dict, key_of_text=None) -> list[dict]:
    """readings: {שם: (מפתח, טקסט)} → קבוצות, הנפוצה ראשונה."""
    groups: dict = {}
    for name, (key, text) in readings.items():
        g = groups.setdefault(key, {"key": key, "text": text, "names": [], "fams": set()})
        g["names"].append(name)
        if fams.get(name):
            g["fams"].add(fams[name])
    return sorted(groups.values(), key=lambda g: (-len(g["names"]), -len(g["fams"])))


def _word_alts(cands, fams, ref: list[str], i: int) -> list | None:
    """13.12.2026 (המשתמש: "שלוחץ יפתח מיד דיאלוג עם מילים שכך תומללו במנועים, רק המילה הזאת"): מה כל מנוע כתב
    במקום המילה i בטקסט הנכון — [[טקסט, כמה מנועים], ...], הנפוץ ראשון. None כשכולם כתבו כמו הטקסט הנכון (גם בכתיב)."""
    if not (0 <= i < len(ref)) or not cands:
        return None
    groups = _group({c[0]: _reading(c, i, i + 1) for c in cands}, fams)
    # נוסח של יותר משלוש מילים במקום מילה אחת הוא כמעט תמיד יישור שהשתבש (מנוע שדילג וכתב משפט שלם) — לא מציגים
    groups = [g for g in groups if len(g["key"].split()) <= 3 and len(g["text"]) <= 40]
    if not groups or all(g["key"] == ref[i] or spelling_key(g["key"]) == spelling_key(ref[i]) for g in groups):
        return None
    return [[g["text"], len(g["names"])] for g in groups][:6]


def _ctx_alts(cands, fams, ref: list[str], s: int, e: int) -> dict:
    """הנוסחים של המנועים לכל מילת הקשר שמוצגת (עד CTX לכל צד), רק במקומות שבהם מישהו כתב אחרת.
    המפתח: המרחק מהמקום המודגש (1 = המילה הצמודה) — כמו בתיקון מילת הקשר."""
    out: dict = {}
    for side, pos in (("b", lambda d: s - d), ("a", lambda d: e + d - 1)):
        got = {str(d): alts for d in range(1, CTX + 1) if (alts := _word_alts(cands, fams, ref, pos(d)))}
        if got:
            out[side] = got
    return out


def _public_readings(groups: list[dict], ref_key: str | None, ref_text: str | None, main_key: str | None = None) -> list:
    out = []
    for g in groups:
        out.append({"text": g["text"], "key": g["key"], "count": len(g["names"]), "names": g["names"],
                    "families": sorted(family_he(f) for f in g["fams"]), "external": len(g["fams"]),
                    "is_ref": ref_key is not None and g["key"] == ref_key,
                    "is_main": main_key is not None and g["key"] == main_key})
    if ref_key is not None and not any(r["is_ref"] for r in out):
        out.append({"text": ref_text or "", "key": ref_key, "count": 0, "names": [], "families": [], "external": 0,
                    "is_ref": True, "is_main": False})
    return out


def _ref_items(set_id, item_id, sc, al, rows, fams, corrs, folder, state, stats) -> list[dict]:
    ref, show, n = sc.base_ref, sc.base_show, len(sc.base_ref)
    blocked = [not k for k in (sc.base_known or [True] * n)]
    for s, e in _spot_spans(set_id, folder, state).values():   # מקום שמיעה: שייך לרמה ב, או שכבר נשמע
        # מקום שהוכרע "לא נאמר כלום" תופס אפס מילים: חוסמים את שתי השכנות, אחרת המילה שנמחקה נשאלת שוב דרכן (טז42)
        for k in (range(max(0, s - 1), min(n, s + 1)) if s == e else range(s, e)):
            blocked[k] = True
    decided = [False] * n
    lost = [False] * n                  # תיקון שלא חל (המילים שלו כבר לא שם): המקום עדיין לא נשאל, אבל נספר בנפרד
    own = [c for c in corrs if c.get("spot") is None]
    # רק בסרגל שזז (זילברמן): בשיעורים עם טקסט נכון קבוע תיקון לא יכול לאבד את מקומו
    stale_ids = {(x.get("id") if isinstance(x, dict) else x)
                 for x in rcorr.apply(ref, sc.base_known, own, ec._to_words(sc))["stale"]} if sc.mode == "known" else set()
    for c in own:
        for k in range(max(0, int(c["ref_start"])), min(n, int(c["ref_end"]))):
            if c.get("id") in stale_ids:
                lost[k] = True
            else:
                decided[k] = True
    cands = [c for c in al["cands"] if c[0] in rows]
    ext = [c for c in cands if fams.get(c[0])]
    best_name = _best_correction(sc, rows)
    best = next((c for c in cands if c[0] == best_name), None)
    times = sc.times or (gold_times(item_id, ref) if sc.mode == "gold" else None)

    ref_sp_at = [spelling_key(w) for w in ref]

    def differs(c, i):
        """הנוסח כתב במקום המילה הזאת משהו אחר — ולא רק בכתיב."""
        _name, norm_w, _surf, lo, hi = c
        if hi[i] - lo[i] == 1 and norm_w[lo[i]] == ref[i]:
            return False
        return spelling_key("".join(norm_w[lo[i]:hi[i]])) != ref_sp_at[i]

    mask = [False] * n
    for i in range(n):
        if blocked[i]:
            continue
        dis = {fams[c[0]] for c in ext if differs(c, i)}
        mask[i] = len(dis) >= 2 or (len(dis) == 1 and best is not None and differs(best, i))
        if not mask[i] and not dis and any(not (c[4][i] - c[3][i] == 1 and c[1][c[3][i]] == ref[i]) for c in ext):
            stats["spelling"] += 1                       # כתבו אחרת רק בכתיב — לא שאלה
    out = []
    spans = []
    for s0, e0 in ec._spans(mask, gap=1):
        # מילה שכבר הוכרעה בתוך הרצף (למשל תיקון מילה מתוך ההקשר של שאלה אחרת): הרצף מתפצל סביבה, והמילים שנשארו
        # נשאלות לבד (10.12.2026). רק מה שעדיין שונה בין הנוסחים — מילה שכולם כתבו זהה לא הופכת לשאלה.
        if any(decided[s0:e0]) and not all(decided[s0:e0]):
            stats["excluded"] += 1
            k = s0
            while k < e0:
                while k < e0 and (decided[k] or not mask[k]):
                    k += 1
                j = k
                while j < e0 and not decided[j]:
                    j += 1
                if j > k:
                    spans.append((k, j))
                k = j
            continue
        spans.append((s0, e0))
    for s, e in spans:
        if any(blocked[s:e]):
            continue
        if any(decided[s:e]):
            stats["excluded"] += 1
            continue
        if any(lost[s:e]):              # לא משחררים לשאלה: רשת הביטחון עוד יכולה להחזיר את ההכרעה למקומה
            stats["stale"] = stats.get("stale", 0) + 1
            continue
        if e - s > MAX_SPAN:
            stats["long"] += 1
            continue
        ref_key = " ".join(ref[s:e])
        ref_sp = spelling_key(ref_key)
        readings = {c[0]: _reading(c, s, e) for c in cands}
        groups = _group(readings, fams)
        other = [g for g in groups if g["key"] != ref_key and spelling_key(g["key"]) != ref_sp]
        if not other:
            stats["spelling"] += 1
            continue
        top = max(other, key=lambda g: (len(g["fams"]), len(g["names"])))
        ext_dis = set().union(*(g["fams"] for g in other))
        # משפחות שכתבו כמו הסרגל (משפחה שחלוקה בעצמה — גמיני 3 מול גמיני 4 — לא נספרת נגד)
        ref_fams = next((g["fams"] for g in groups if g["key"] == ref_key), set()) - top["fams"]
        best_dis = best is not None and readings[best[0]][0] != ref_key and spelling_key(readings[best[0]][0]) != ref_sp
        best_agrees = best is not None and readings[best[0]][0] == top["key"]
        if len(top["fams"]) >= 2:
            tier = "a"
            # "לא כתבו כלום" (שירותים חיצוניים משמיטים מילות מילוי בכוונה) — נשאר ברמה א, אבל אחרי החלפות של ממש
            score = len(top["fams"]) + (0.5 if best_dis else 0) + (0.25 if best_agrees else 0) - 0.5 * len(ref_fams) \
                + 0.01 * len(top["names"]) - (1.0 if not top["key"] else 0)
            why = (f"{len(top['fams'])} שירותים חיצוניים ({', '.join(sorted(family_he(f) for f in top['fams']))}) כתבו "
                   f"\"{top['text']}\" ולא כמו בסרגל" + (" — וגם התיקון הטוב ביותר שלנו" if best_agrees else
                                                         " — והתיקון הטוב ביותר שלנו כתב אחרת מהסרגל" if best_dis else ""))
        elif len(ext_dis) >= 2 or (ext_dis and best_dis):
            tier = "c"
            score = len(ext_dis) + (0.5 if best_dis else 0) - 0.5 * len(ref_fams)
            why = "שירותים חיצוניים חולקים על הסרגל, אבל לא מסכימים ביניהם" + (" (וגם התיקון שלנו)" if best_dis else "")
        else:
            stats["spelling"] += 1
            continue
        t0, t1 = (times[s][0], times[e - 1][1]) if times else (None, None)
        out.append({"id": f"r:{s}-{e}", "kind": "ref", "tier": tier, "score": round(score, 3), "why": why,
                    "ref_start": s, "ref_end": e, "old_key": ref_key, "spot_id": None,
                    "t0": round(t0, 2) if t0 is not None else None, "t1": round(t1, 2) if t1 is not None else None,
                    "before": show[max(0, s - CTX):s], "place": " ".join(show[s:e]), "after": show[e:e + CTX],
                    "fixed": ctx_fixes(corrs, s, e, show[max(0, s - CTX):s], show[e:e + CTX], ec._to_words(sc)),
                    "ctx_alts": _ctx_alts(cands, fams, ref, s, e),
                    "readings": _public_readings(groups, ref_key, " ".join(show[s:e])), "expect": None})
    return out


# 09.12.2026 (אושר בידי המשתמש: "כן תבצע את ההמלצה שלך") — מקום שמיעה פתוח שתוקנה בו רק מילה אחת ביד יצא מהתור כולו,
# ושאר המילים שלו נשארו בלי הכרעה ובלי שאלה (19 מקומות ו-73 מילים בשיעור זילברמן, והלוח הראה "הכול נבדק").
# עכשיו המילים שנשארו חוזרות לתור כשאלות רגילות של "מקום בטקסט": מקום יוצא מהתור רק כשכל המילים שלו הוכרעו.
PARTIAL_PLACES = True           # הופעל 10.12.2026 אחרי בדיקות וביקורת (אושר בידי המשתמש)


def partial_runs(set_id: str, folder: str, state: dict, corrs: list[dict], n: int, applied: list[dict] | None = None) -> list[tuple[int, int, int]]:
    """רצפי המילים שעוד לא הוכרעו בתוך מקום שמיעה פתוח שכבר תוקן חלק ממנו ביד: (מספר המקום, התחלה, סוף).
    רצף ארוך נחתך לחלקים של עד MAX_SPAN מילים. מקום פתוח בלי שום תיקון אינו כאן: הוא נשאל כמקום שמיעה שלם.
    corrs: כל תיקוני היד (לפיהם _listen_items מוציא את המקום מהתור). applied: התיקונים שבאמת חלים — רק הם "מכסים" מילים;
    תיקון שהפסיק לחול (הסרגל זז מתחתיו) אינו מכסה, והמילים שלו נשאלות."""
    decided = state.get("decisions") or {}
    every = [(int(c["ref_start"]), int(c["ref_end"])) for c in corrs if c.get("spot") is None]
    taken = every if applied is None else [(int(c["ref_start"]), int(c["ref_end"])) for c in applied if c.get("spot") is None]
    out = []
    for sid, (a, b) in sorted(_spot_spans(set_id, folder, state).items(), key=lambda x: x[1]):
        b = min(b, n)
        if decided.get(str(sid)) is not None or b <= a:
            continue
        if not any(x < b and a < y for x, y in every):
            continue                                                # מקום בלי שום תיקון: נשאל כמקום שמיעה שלם
        covered = [any(x <= k < y for x, y in taken) for k in range(a, b)]
        k = 0
        while k < len(covered):
            if covered[k]:
                k += 1
                continue
            j = k
            while j < len(covered) and not covered[j] and j - k < MAX_SPAN:
                j += 1
            out.append((sid, a + k, a + j))
            k = j
    return out


def _fixed_place(ref: list[str], a: int, b: int, applied: list[dict], to_words) -> list[tuple[str, int | None]]:
    """המילים של מקום שמיעה כפי שהן כתובות עכשיו, אחרי תיקוני היד: (מילה, המקום שלה בסרגל המקורי — או None למילה של תיקון)."""
    starts = {int(c["ref_start"]): c for c in applied if c.get("spot") is None}
    inside = [(int(c["ref_start"]), int(c["ref_end"])) for c in applied if c.get("spot") is None]
    out, k = [], a
    while k < b:
        c = starts.get(k)
        if c is not None:
            words = ref[k:int(c["ref_end"])] if c.get("confirmed") or c.get("excluded") else to_words(c.get("new") or "")
            out += [(w, None) for w in words]
            k = max(k + 1, int(c["ref_end"]))
        elif any(x <= k < y for x, y in inside):                 # תיקון שהתחיל לפני המקום
            k += 1
        else:
            out.append((ref[k], k))
            k += 1
    return out


def _reading_in_place(c, a: int, b: int, s: int, e: int, target: list[tuple[str, int | None]]) -> tuple[str, str]:
    """מה שהנוסח כתב מול הרצף [s, e) שבתוך המקום [a, b) — אחרי שהמילים שכבר תוקנו ביד במקום נלקחות בחשבון.

    בלי זה (נמצא בביקורת 09.12) המילים של הנוסח חולקו בין מילות המקום לפי מיקום בלבד, ורצף קיבל חתיכה שרירותית:
    למילה "גם" שאחרי "הרב קביעי" (שכבר תוקן ל"הרע"ק איגר") הוצע הנוסח "איגר", ובחירה בו הייתה כותבת "איגר איגר".
    כאן מיישרים את כל מה שהנוסח כתב במקום מול הטקסט המתוקן של המקום, ולוקחים רק מה שעומד מול מילות הרצף.
    נוסח שלא כתב שם כלום מוצג כ"לא נאמר"."""
    _name, norm_w, surf, lo, hi = c
    i1, i2 = min(lo[a:b]), max(hi[a:b])
    mine, shown = norm_w[i1:i2], surf[i1:i2]
    want = [w for w, _ in target]
    in_run = [o is not None and s <= o < e for _w, o in target]
    take = [False] * len(mine)
    for tag, x1, x2, y1, y2 in difflib.SequenceMatcher(None, mine, want, autojunk=False).get_opcodes():
        if tag == "equal":
            for k in range(x2 - x1):
                take[x1 + k] = in_run[y1 + k]
        elif tag == "replace":                                   # גוש שונה: מחלקים לפי מיקום יחסי, אבל רק בתוך הגוש הזה
            for k in range(x1, x2):
                y = y1 + min(y2 - y1 - 1, (k - x1) * (y2 - y1) // (x2 - x1))
                take[k] = in_run[y]
        elif tag == "delete":                                    # מילים שהנוסח הוסיף: שייכות לרצף רק כשהוא משני הצדדים שלהן
            left, right = (in_run[y1 - 1] if y1 > 0 else False), (in_run[y1] if y1 < len(want) else False)
            for k in range(x1, x2):
                take[k] = left and right
    picked = [k for k, t in enumerate(take) if t]
    return " ".join(mine[k] for k in picked), " ".join(shown[k] for k in picked)


def _partial_items(set_id, item_id, sc, al, rows, fams, corrs, folder, state) -> list[dict]:
    """שאלה רגילה ("מקום בטקסט") לכל רצף מילים שנשאר בלי הכרעה במקום שתוקן רק בחלקו. התשובה נשמרת כתיקון של הטקסט
    הנכון, כמו בכל מקום בטקסט: בחירה במה שכתוב מאשרת אותו, ונוסח אחר או כתיבה מתקנים."""
    ref, show, n = sc.base_ref, sc.base_show, len(sc.base_ref)
    cands = [c for c in al["cands"] if c[0] in rows]
    times = sc.times
    out = []
    own = [c for c in corrs if c.get("spot") is None]
    to_words = ec._to_words(sc)
    applied = rcorr.apply(ref, None, own, to_words)["applied"]
    spans = _spot_spans(set_id, folder, state)
    for sid, s, e in partial_runs(set_id, folder, state, corrs, n, applied):
        ref_key = " ".join(ref[s:e])
        a, b = spans[sid]
        target = _fixed_place(ref, a, min(b, n), applied, to_words)
        groups = _group({c[0]: _reading_in_place(c, a, min(b, n), s, e, target) for c in cands}, fams)
        readings = _public_readings(groups, ref_key, " ".join(show[s:e]))
        other = sum(len(g["names"]) for g in groups if g["key"] != ref_key)
        t0, t1 = (times[s][0], times[e - 1][1]) if times and e - 1 < len(times) else (None, None)
        out.append({"id": f"r:{s}-{e}", "kind": "ref", "tier": "b", "score": round(other - 0.001 * (e - s), 3),
                    "why": "נשאר בלי הכרעה במקום שתוקנה בו מילה אחרת",
                    "ref_start": s, "ref_end": e, "old_key": ref_key, "spot_id": None,
                    "t0": round(t0, 2) if t0 is not None else None, "t1": round(t1, 2) if t1 is not None else None,
                    "before": show[max(0, s - CTX):s], "place": " ".join(show[s:e]), "after": show[e:e + CTX],
                    "fixed": ctx_fixes(corrs, s, e, show[max(0, s - CTX):s], show[e:e + CTX], ec._to_words(sc)),
                    "readings": readings, "expect": None, "partial": sid})
    return out


def _listen_items(set_id, item_id, sc, al, rows, fams, corrs, folder, state, stats) -> list[dict]:
    data = _json(os.path.join(folder, "השוואה.json"), {}) or {}
    decided_vals = state.get("decisions") or {}
    spans = _spot_spans(set_id, folder, state)
    corr_spans = [(int(c["ref_start"]), int(c["ref_end"])) for c in corrs if c.get("spot") is None]
    corr_spots = {c["spot"] for c in corrs if c.get("spot") is not None}
    main = data.get("main")
    undecided = [spot for spot in data.get("spots") or [] if decided_vals.get(str(spot["id"])) is None]
    if sc.mode == "known":
        to_key = lambda t: " ".join(ec._to_words(sc)(t or ""))   # noqa: E731
        cands = [c for c in al["cands"] if c[0] in rows]
    else:
        to_key = ec.key_of
        cands = []
        truths = [(spot, None, None) for spot in undecided]
        ext_texts = {}
        for name, r in rows.items():                # נוסח שהוגש כאן (לוובל) — מיושר לנוסח הראשי של הדף
            if r.get("kind") == "external-submitted" and r.get("text"):
                ext_texts[name] = sc.ext_spot_texts(r["text"], truths)
    out = []
    for idx, spot in enumerate(undecided):
        sid = spot["id"]
        if sid in corr_spots:
            stats["excluded"] += 1
            continue
        span = spans.get(sid)
        if span and any(a < span[1] and span[0] < b for a, b in corr_spans):
            stats["excluded"] += 1
            continue
        readings = {}
        for v in spot.get("variants") or []:
            for name in v.get("who") or []:
                readings[name] = (to_key(v["text"]), v["text"])
        if sc.mode == "known" and span and span[1] > span[0]:
            for c in cands:
                if c[0] not in readings:
                    key, text = _reading(c, span[0], span[1])
                    readings[c[0]] = (key, text)
        elif sc.mode == "spots":
            for name, texts in ext_texts.items():
                if texts[idx] is not None:
                    readings[name] = (to_key(texts[idx]), texts[idx])
        groups = _group(readings, fams)
        if not groups:
            continue
        total = sum(len(g["names"]) for g in groups)
        disagree = total - len(groups[0]["names"])
        main_v = next((v for v in spot.get("variants") or [] if main in (v.get("who") or [])), None)
        main_key = to_key(main_v["text"]) if main_v else None
        score = disagree - 0.001 * min(len(groups[0]["key"].split()), 99)     # שווים — הקצר קודם (קל לשמוע)
        out.append({"id": f"s:{sid}", "kind": "listen", "tier": "b", "score": round(score, 3),
                    "why": f"עוד לא הוכרע בשמיעה · {disagree} מתוך {total} נוסחים כתבו אחרת מהנפוץ",
                    "spot_id": sid, "ref_start": span[0] if span else None, "ref_end": span[1] if span else None,   # טז42: לא מספור הנוסח הראשי
                    "t0": spot.get("start"), "t1": spot.get("end"),
                    "before": (spot.get("before") or "").split()[-CTX:], "place": main_v["text"] if main_v else "",
                    "after": (spot.get("after") or "").split()[:CTX],
                    "fixed": ctx_fixes(corrs, span[0], span[1], (spot.get("before") or "").split()[-CTX:],
                                       (spot.get("after") or "").split()[:CTX], ec._to_words(sc), LISTEN_NEAR) if span else [],
                    # 13.12.2026: גם בשאלת שמיעה — מה המנועים כתבו במקום כל מילת הקשר (כשיש טקסט נכון ומקום בו)
                    "ctx_alts": _ctx_alts(cands, fams, sc.base_ref, span[0], span[1]) if sc.mode == "known" and span and cands else {},
                    "readings": _public_readings(groups, None, None, main_key), "expect": None})
    return out


def queue(set_id: str, item_id: str, limit: int = 0, tier: str = "") -> dict:
    """התור לדף (קצר) — limit: כמה שאלות להחזיר (0 = הכול); tier: רק רמה אחת."""
    q = build(set_id, item_id)
    items = [x for x in q["items"] if not tier or x["tier"] == tier]
    if limit and limit > 0:
        items = items[:limit]
    return {**{k: v for k, v in q.items() if k != "items"}, "items": items, "version": ec.ref_version(set_id, q["item"]),
            "sync": sync_stamp(set_id, q["item"])}


_WARM = {"thread": None, "errors": {}}


def _warm(keys: list) -> None:
    for set_id, item_id in keys:
        try:
            build(set_id, item_id)
        except Exception as err:  # noqa: BLE001 — הקלטה אחת שנכשלה לא עוצרת את השאר
            _WARM["errors"][(set_id, item_id)] = str(err)


def overview() -> list[dict]:
    """כל ההקלטות שאפשר לבדוק בטלפון, עם כמה מקומות מחכים בכל רמה. מה שעוד לא נספר — נספר ברקע
    (building: true), כדי שהרשימה תיפתח מיד גם כשבניית תור של שיעור ארוך לוקחת כמה שניות."""
    out, missing = [], []
    for set_id in SUPPORTED:
        for it in ec.list_items(set_id):
            row = {"set": set_id, "item": it["id"], "title": it["title"], "set_title": ec.SETS[set_id]["title"]}
            try:
                stamp = _stamp(set_id, it["id"])
            except Exception as err:  # noqa: BLE001
                out.append({**row, "counts": {"a": 0, "b": 0, "c": 0}, "total": 0, "error": str(err)})
                continue
            with _CACHE_LOCK:
                hit = _CACHE.get((set_id, it["id"]))
            if hit and hit[0] == stamp:
                q = hit[1]
                out.append({**row, "counts": q["counts"], "total": q["total"], "timed": q["timed"]})
            elif (set_id, it["id"]) in _WARM["errors"] and not (_WARM["thread"] and _WARM["thread"].is_alive()):
                out.append({**row, "counts": {"a": 0, "b": 0, "c": 0}, "total": 0, "error": _WARM["errors"][(set_id, it["id"])]})
            else:
                out.append({**row, "counts": {"a": 0, "b": 0, "c": 0}, "total": 0, "building": True})
                missing.append((set_id, it["id"]))
    if missing and not (_WARM["thread"] and _WARM["thread"].is_alive()):
        _WARM["errors"].clear()
        _WARM["thread"] = threading.Thread(target=_warm, args=(missing,), daemon=True)
        _WARM["thread"].start()
    return out


def sync_stamp(set_id: str, item_id: str) -> str:
    """סימן קטן שמשתנה בכל הכרעה (בכל מכשיר): גרסת התיקונים, אורך היומן, וזמן השמירה של דף השמיעה.
    דף ההקלטה במחשב בודק אותו כל כמה שניות, וכשהוא משתנה — מושך את ההכרעות מחדש."""
    item_id = ec.resolve_item(set_id, item_id)
    parts = [str(ec.ref_version(set_id, item_id))]
    lp = decisions.log_path(set_id, item_id)
    parts.append(str(os.path.getsize(lp)) if os.path.exists(lp) else "0")
    folder = listen_folder(set_id, item_id)
    sp = os.path.join(folder, "החלטות-שמורות.json") if folder else None
    parts.append(str(int(os.path.getmtime(sp) * 1000)) if sp and os.path.exists(sp) else "0")
    return "-".join(parts)


# ====================================================================== תשובה
class Conflict(Exception):
    """המקום כבר הוכרע במכשיר אחר (או זז) — 409."""

    def __init__(self, message: str, current=None):
        super().__init__(message)
        self.current = current


VIA_HE = {"phone": "בדיקה בטלפון", "desktop": "בדיקה מהירה במחשב",
          "cloud": "נענה בטלפון (ענן)"}       # תשובה מבדיקת התמלולים באתר, שהוחלה ע"י cloud_review_sync.py


def _clean(text) -> str:
    text = re.sub(r"\s+", " ", str(text if text is not None else "")).strip()
    if len(text) > MAX_TEXT:
        raise ValueError("הנוסח ארוך מדי")
    return text


def _parse_id(qid: str) -> tuple[str, int, int]:
    m = re.fullmatch(r"r:(\d+)-(\d+)", qid or "")
    if m:
        return "ref", int(m.group(1)), int(m.group(2))
    m = re.fullmatch(r"s:(\d+)", qid or "")
    if m:
        return "listen", int(m.group(1)), 0
    raise ValueError("שאלה לא מוכרת")


def decide(body: dict, via: str = "desktop") -> dict:
    """body: set, item, id (r:התחלה-סוף או s:מקום), answer: {"text"} / {"typed"} / {"unclear": true},
    certain, session, dry_run, old_key (מילות הסרגל כשהשאלה הוצגה), names (מי כתב כך)."""
    if not isinstance(body, dict):
        raise ValueError("בקשה לא תקינה")
    set_id = str(body.get("set") or "")
    if set_id not in SUPPORTED:
        raise KeyError("אין מבחן כזה")
    item_id = ec.resolve_item(set_id, str(body.get("item") or ""))
    kind, a, b = _parse_id(str(body.get("id") or ""))
    answer = body.get("answer") if isinstance(body.get("answer"), dict) else {}
    names = [str(n)[:60] for n in (body.get("names") or [])[:8]] if isinstance(body.get("names"), list) else []
    source = (VIA_HE.get(via, VIA_HE["desktop"]) + (" · " + ", ".join(names) if names else ""))[:160]
    session = str(body.get("session") or "")[:40]
    certain = bool(body.get("certain"))
    dry = bool(body.get("dry_run"))
    if answer.get("unclear"):
        decision, text = "unclear", ""
    elif answer.get("typed") is not None:
        decision, text = "typed", _clean(answer.get("typed"))
        if not text:
            raise ValueError("צריך לכתוב מה נאמר")
    elif answer.get("text") is not None:
        decision, text = "pick", _clean(answer.get("text"))
    else:
        raise ValueError("חסרה תשובה")
    if kind == "ref":
        ctx = body.get("ctx") if isinstance(body.get("ctx"), dict) else {}
        shown_ctx = {side: [_clean(w) for w in (ctx.get(side) or [])[:3] if _clean(w)] if isinstance(ctx.get(side), list) else []
                     for side in ("before", "after")}
        return _decide_ref(set_id, item_id, a, b, decision, text, certain, source, session, via, dry,
                           str(body.get("old_key") or ""), shown_ctx)
    return _decide_listen(set_id, item_id, a, decision, text, certain, source, session, via, dry)


# ====================================================================== 09.12.2026: תיקון מילה בהקשר, וכללי החלפה
OPS_KEY = "@ops"          # שורה מיוחדת בענן לכל הקלטה: אליה הטלפון שולח תיקוני מילה וכללי החלפה
LISTEN_NEAR = 3           # בשאלה של דף השמיעה: רק שלוש המילים הקרובות לכל צד בטוחות (אחריהן אולי מקום אחר)


def fix_word(body: dict, via: str = "desktop") -> dict:
    """תיקון של מילה אחת מתוך ההקשר של שאלה (לא המקום המודגש). נשמר כתיקון של הטקסט הנכון, כמו "תיקון מילה" בדף ההקלטה.

    body: set, item, place (מזהה המקום שהוצג: r:התחלה-סוף או s:מקום), side ("before" / "after"),
    d (המרחק מהמקום המודגש: 1 = המילה הצמודה), old (המילה כפי שהוצגה), new (המילה הנכונה; ריק = לא נאמרה),
    old_key (מילות המקום כשהוצג), session, dry_run.
    """
    if not isinstance(body, dict):
        raise ValueError("בקשה לא תקינה")
    set_id = str(body.get("set") or "")
    if set_id not in SUPPORTED:
        raise KeyError("אין מבחן כזה")
    item_id = ec.resolve_item(set_id, str(body.get("item") or ""))
    kind, a, b = _parse_id(str(body.get("place") or ""))
    side = str(body.get("side") or "")
    if side not in ("before", "after"):
        raise ValueError("חסר הצד של המילה")
    try:
        d = int(body.get("d"))
    except (TypeError, ValueError):
        raise ValueError("חסר המרחק של המילה מהמקום המודגש") from None
    if d < 1 or d > CTX:
        raise ValueError("המילה רחוקה מדי מהמקום המודגש")
    sc = decisions.base_scorer(set_id, item_id)
    ref = getattr(sc, "base_ref", None)
    if not ref or sc.mode == "spots":
        raise ValueError("בהקלטה הזאת אי אפשר עדיין לתקן מילה שאינה המקום המודגש")
    to_words = ec._to_words(sc)
    old = to_words(_clean(body.get("old")))
    if len(old) != 1:
        raise ValueError("אפשר לתקן מילה אחת בכל פעם")
    new = _clean(body.get("new"))
    folder = listen_folder(set_id, item_id)
    keep = to_words(new) == old
    if keep:
        # אותה מילה בדיוק: יש לזה משמעות רק כשכלל החלפה של השיעור משנה אותה — אז זו החרגה: "כאן המילה נכונה כמו שהיא".
        # ההכרעה מסמנת את המילה כבדוקה, ולכן הכלל לא מחליף אותה (לא בסרגל ולא בתצוגה). אפשר לבטל כמו כל תיקון.
        shown = _clean(body.get("old"))
        rules = replace_rules.load(folder) if folder else []
        loose = [{**r, "after": [], "next": [], "sure": True} for r in rules]      # בלי התנאים: המקום המדויק עוד לא ידוע כאן
        if not rules or replace_rules.apply_word(shown, loose) == shown:
            raise ValueError("התיקון זהה למילה שכבר כתובה")
        new = shown
    session = str(body.get("session") or "")[:40]
    source = (VIA_HE.get(via, VIA_HE["desktop"]) + (" · נשארת כמו שהיא, למרות כלל ההחלפה" if keep else " · תיקון מילה בהקשר"))[:160]
    # 10.12.2026 (המשתמש: "למה לא יכול לתקן תוך כדי?"): מילה ששייכת לשאלה אחרת בתור מתקנים גם מכאן. השאלה האחרת
    # נשארת בתור עם המילים שלא תוקנו (_ref_items מפצל אותה סביב המילה שתוקנה) — קודם התיקון נדחה כדי שהן לא ילכו לאיבוד.
    near = body.get("near") if isinstance(body.get("near"), list) else []
    near_words = [(to_words(_clean(w)) if w else []) for w in (near + [None, None])[:2]]
    near_words = near_words if any(len(w) == 1 for w in near_words) else []
    far_idx = None
    with _ext_lock():
        spans = _spot_spans(set_id, folder, _routes().read_state(folder)) if folder else {}
        if kind == "ref":
            s, e = _relocate(ref, a, b, str(body.get("old_key") or ""))
        else:
            if a not in spans:
                raise Conflict("לא הוחל: המקום כבר הוכרע")
            s, e = spans[a]
            # 10.12.2026 (המשתמש, עם צילום: "למה????"): מילה רחוקה ממקום שמיעה מתקנים גם לבד, כשהטלפון שולח את שתי
            # המילים שלידה (near) והן נמצאות לידה גם בטקסט הנכון — כך אי אפשר לתקן בטעות מילה זהה אחרת. גרסה ישנה
            # (בלי near) — ההגבלה נשארת: רק שלוש המילים הקרובות.
            if d > LISTEN_NEAR:
                if not near_words:
                    raise ValueError("במקום כזה אפשר לתקן רק את שלוש המילים הקרובות למקום המודגש, מכל צד")
                guess = s - d if side == "before" else e + d - 1
                hits = [j for j in sorted(range(guess - 8, guess + 9), key=lambda j: abs(j - guess))
                        if 0 <= j < len(ref) and not s <= j < e and ref[j] == old[0] and _near_ok(ref, j, near_words)]
                if len(hits) != 1:
                    raise Conflict("לא הוחל: המילה לא נמצאה בבירור במקום הזה")
                far_idx = hits[0]
        guess = s - d if side == "before" else e + d - 1
        exact = 0 <= guess < len(ref) and not s <= guess < e and ref[guess] == old[0]
        if far_idx is not None:
            idx = far_idx
        elif exact:
            idx = guess
        else:
            # המילה לא במקום המחושב. אם המקום המחושב שייך למקום שמיעה אחר — שם המילה כבר הוכרעה אחרת, ולא מחפשים מילה זהה בסביבה
            if any(x <= guess < y for sid, (x, y) in spans.items() if not (kind == "listen" and sid == a)):
                raise Conflict("לא הוחל: המילה שייכת למקום אחר, שכבר הוכרע")
            hits = [j for j in range(guess - 3, guess + 4) if 0 <= j < len(ref) and not s <= j < e and ref[j] == old[0]]
            if len(hits) != 1:                                       # אין, או שיש כמה מילים זהות בסביבה: לא מנחשים איזו
                raise Conflict("לא הוחל: המילה כבר לא כתובה במקום הזה")
            idx = hits[0]
        # 10.12.2026 (המשתמש: "לקבל את התיקון... ואת השאר להשאיר כשאלה"): מילה שנמצאה בדיוק במקומה, בתוך מקום שמיעה אחר,
        # נשמרת. מקום פתוח — שאר המילים שלו נשאלות בנפרד (PARTIAL_PLACES); מקום שהוכרע — התיקון החדש גובר (כמו מהתמלול
        # המלא). קודם נדחה ב"שייכת למקום אחר, שנשאל בנפרד", ו-9 תיקונים מהטלפון אבדו ב-16:44–16:55.
        taken = [c for c in rcorr.corrections(set_id, item_id) if c.get("spot") is None and c["ref_start"] <= idx < c["ref_end"]]
        if taken:
            c = taken[0]
            raise Conflict("המילה הזאת כבר תוקנה", {"old": c.get("old"), "new": c.get("new"), "source": c.get("source"),
                                                    "at": c.get("decided_at")})
        req = {"decision": "word", "ref_start": idx, "ref_end": idx + 1, "new": new, "certain": True, "source": source,
               "session": session, "via": via}
        if body.get("dry_run"):
            return {"dry_run": True, "kind": "word", "saved": False, "index": idx}
        res = decisions.decide(set_id, item_id, req)
    entry = res.get("entry") or {}
    return {"kind": "word", "saved": True, "keep": keep, "entry": entry, "index": idx, "version": res.get("version"),
            "undo": {"kind": "ref", "entry_id": entry.get("id"), "seq": (res.get("log") or {}).get("seq")}, "rescoring": True}


def _before_ruler_change(set_id: str, item_id: str):
    """לפני שכלל משנה את הסרגל: שומרים לוח "לפני", כדי שהשינוי יירשם בהיסטוריה עם לפני ואחרי."""
    try:
        decisions.prime_board(set_id, item_id)
        return ec.ref_version(set_id, item_id), decisions._state_of(set_id, item_id)
    except Exception:  # noqa: BLE001 — רישום ההיסטוריה לא מפיל את שמירת הכלל
        return None


def _after_ruler_change(set_id: str, item_id: str, ticket, session: str, row: dict) -> None:
    """אחרי שכלל שינה את הסרגל: שורה ביומן ההכרעות, וספירה מחדש של כל הנוסחים ברקע (כמו אחרי תיקון של הטקסט הנכון)."""
    try:
        decisions.append_log(set_id, item_id, {**row, "session": session[:40]})
    except Exception:  # noqa: BLE001
        pass
    if ticket is None:
        return
    try:
        decisions._schedule(set_id, item_id, item_id, ticket[1], ticket[0], session[:40])
    except Exception:  # noqa: BLE001
        pass


TEXT_KEY = "@text"        # השורה המיוחדת בענן שנושאת את כל הטקסט של ההקלטה (לתצוגת "התמלול המלא" בטלפון)
TEXT_CHUNK = 60           # מילים בכל קטע של הטקסט המלא


def full_text(set_id: str, item_id: str) -> dict:
    """כל הטקסט הנכון של ההקלטה, מההתחלה עד הסוף, עם סימון של כל מה שתוקן (09.12.2026, בקשת המשתמש:
    "לראות את כל התמלול מתחילתו עד סופו... להציג את כל התיקונים, וכשלוחץ על מילה אוכל לתקן").

    מחזיר קטעים של TEXT_CHUNK מילים. בכל קטע: key (מספר המילה הראשונה בסרגל), t0 (הזמן בהקלטה), ו-u — היחידות:
    מילה רגילה היא מחרוזת; יחידה מיוחדת היא [הטקסט המוצג, המילים המקוריות, סוג, מזהה התיקון, כמה מילים מקוריות]:
      "f" תוקן ביד · "c" אושר ביד כמו שהוא · "u" סומן "לא ברור" · "r" הוחלף בכלל של השיעור ·
      "o" מקום שעוד לא הוכרע: כל המקום יחידה אחת, והמזהה שלה הוא המזהה של המקום בתור הבדיקה ("s:12") — כך אפשר לענות
          עליו ישר מהטקסט המלא, והתשובה נרשמת כתשובה רגילה על המקום (09.12.2026, בקשת המשתמש).
          מקום פתוח שכבר תוקנה בו מילה ביד אינו בתור (בשיעור זילברמן היו 21 כאלה): המילים שנשארו בו נשלחות אחת אחת,
          עם המזהה "w:12", ומתקנים או מאשרים כל אחת מהן מהטקסט המלא (fix_at) ·
      "h" מילה שהשתנתה בהכרעה בשמיעה, מול מה שהמנוע כתב (רק המילים שבאמת שונות; "המקוריות" = מה שהמנוע כתב שם).
    """
    item_id = ec.resolve_item(set_id, item_id)
    sc = ec.Scorer(set_id, item_id)                                 # תמיד מהקבצים: התצוגה חייבת להיות עדכנית
    ref = getattr(sc, "base_ref", None)
    if not ref or sc.mode == "spots":
        raise ValueError("להקלטה הזאת אין עדיין תצוגה של הטקסט המלא")
    show, times, n = sc.base_show, sc.times, len(ref)
    folder = listen_folder(set_id, item_id)
    state = _routes().read_state(folder) if folder else {}
    spans = _spot_spans(set_id, folder, state) if folder else {}
    typed_at = _typed_at(set_id, folder, state) if folder else set()   # מה שכתבת או סימנת ודאי בשמיעה: הכלל לא נוגע
    decided = state.get("decisions") or {}
    data = (_json(os.path.join(folder, "השוואה.json"), {}) or {}) if folder else {}
    main_text = {sp["id"]: next((v["text"] for v in sp.get("variants") or [] if data.get("main") in (v.get("who") or [])), None)
                 for sp in data.get("spots") or []}
    to_key = lambda t: " ".join(ec._to_words(sc)(str(t or "")))        # noqa: E731
    rules = replace_rules.load(folder) if folder else []
    solved_now = None                                               # אילו מילים ידועות כשמחשבים עם הכללים (מקום פתוח שכלל פתר)
    if folder and rules and set_id in ec.KNOWN_LESSONS:
        from relisten_rerun import known_reference_base, ruler_rules
        solved_now = [k for _, k in known_reference_base(folder, ec.KNOWN_LESSONS[set_id]["until"], saved=state, rules=ruler_rules(folder))]
    open_at, heard_at, open_from, open_sid = set(), {}, {}, {}
    for sid, (a, b) in spans.items():
        value = decided.get(str(sid))
        if value is None and solved_now and b > a and b <= len(solved_now) and all(solved_now[a:b]):
            continue                                                # מקום פתוח שכלל ודאי פתר: הוא לא בתור, והמילים שלו כבר ידועות
        if value is None:
            open_at.update(range(a, b))
            open_sid.update({k: sid for k in range(a, b)})
            if b > a:
                open_from[a] = (sid, b)
        elif value != "unclear" and main_text.get(sid) is not None:
            engine = to_key(main_text[sid]).split()                 # מה שהמנוע כתב במקום הזה
            for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, engine, ref[a:b], autojunk=False).get_opcodes():
                if tag in ("replace", "insert"):                    # רק המילים שההכרעה באמת שינתה
                    for k in range(j1, j2):
                        heard_at[a + k] = " ".join(engine[i1:i2]) if k == j1 else ""
    to_words = ec._to_words(sc)
    corrs = [c for c in rcorr.corrections(set_id, item_id) if c.get("spot") is None]
    live = {int(c["ref_start"]): c for c in rcorr.apply(ref, None, corrs, to_words)["applied"]}
    # רצף מילים שנשאר בלי הכרעה במקום שתוקן בחלקו: הוא שאלה בתור (r:התחלה-סוף), וכאן יחידה אחת עם אותו מזהה
    asked = {s: e for _sid, s, e in partial_runs(set_id, folder, state, corrs, n, list(live.values()))} if folder and PARTIAL_PLACES else {}
    counts = {"fixed": 0, "confirmed": 0, "unclear": 0, "rule": 0, "open": 0, "heard": 0}
    chunks, units, start, i = [], [], 0, 0

    def close(upto: int) -> None:
        nonlocal units, start
        if units:
            chunk = {"key": str(start), "t0": round(times[start][0], 1) if times and start < len(times) else None, "u": units}
            if times:
                # הזמן של כל יחידה בהקלטה (09.12.2026, בקשת המשתמש: "שלוחץ על מילה יקפוץ נגן שאוכל לשמוע את אותו קטע")
                pos, marks = start, []
                for u in units:
                    marks.append(round(times[pos][0], 1) if pos < len(times) else None)
                    pos += 1 if isinstance(u, str) else u[4]
                chunk["t"] = marks
            chunks.append(chunk)
        units, start = [], upto

    while i < n:
        if i - start >= TEXT_CHUNK and units:
            close(i)
        c = live.get(i)
        if c is not None:
            e = int(c["ref_end"])
            old = " ".join(show[i:e])
            if c.get("excluded"):
                kind, text = "u", old
            elif c.get("confirmed"):
                kind, text = "c", c.get("surface") or old
            else:
                kind, text = "f", c.get("new") or ""
            counts[{"u": "unclear", "c": "confirmed", "f": "fixed"}[kind]] += 1
            # איבר שישי (09.12.2026): 1 כשהתיקון סומן "ודאי". אפליקציה ישנה מתעלמת ממנו.
            units.append([text, old, kind, c.get("id") or "", e - i] + ([1] if c.get("certain") and kind != "u" else []))
            i = e
            continue
        word = show[i]
        run_end = asked.get(i)
        if run_end and i in open_at and not any(k in live for k in range(i, run_end)):
            raw = " ".join(show[i:run_end])
            # מוצג כמו הנוסחים של השאלה בתור: אחרי הכללים הוודאיים. המילים המקוריות נשמרות לזיהוי המקום
            text = " ".join(replace_rules.apply_words(show[i:run_end], rules, show[i - 1] if i else None, show[run_end] if run_end < n else None)) if rules else raw
            counts["open"] += 1
            units.append([text, raw, "o", f"r:{i}-{run_end}", run_end - i])
            i = run_end
            continue
        whole = open_from.get(i)
        if whole and not any(k in live for k in range(i, whole[1])) and not any(i <= x < whole[1] for x in asked):
            sid, e = whole                                          # מקום פתוח שלם: יחידה אחת, עם המזהה שלו בתור
            text = " ".join(show[i:e])
            counts["open"] += 1
            units.append([text, text, "o", f"s:{sid}", e - i])
            i = e
            continue
        around = (show[i - 1] if i else None, show[i + 1] if i + 1 < n else None)
        ruled = replace_rules.apply_word(word, rules, *around) if rules and i not in typed_at else word
        if i in open_at:
            counts["open"] += 1
            # מקום פתוח שכבר תוקן בו משהו: מילה מילה. מוצגת כמו בטקסט הנכון (אחרי כלל ודאי); המקור נשאר לזיהוי המקום
            units.append([ruled, word, "o", f"w:{open_sid[i]}", 1])
        elif i in heard_at and ruled == word:
            counts["heard"] += 1
            units.append([word, heard_at[i], "h", "", 1])
        else:
            if i in heard_at:                                       # נבחר בשמיעה נוסח של מנוע, וכלל ודאי מתקן את הכתיב: מוצג כמו בטקסט הנכון
                counts["heard"] += 1
            hint = replace_rules.suggest_word(word, rules, *around) if rules and i not in heard_at else None
            if ruled != word:
                counts["rule"] += 1
                units.append([ruled, word, "r", "", 1])
            elif hint:                                              # כלל של "אחוזים גבוהים" מציע כאן מילה אחרת
                counts["suggest"] = counts.get("suggest", 0) + 1
                units.append([word, word, "s", hint, 1])
            else:
                units.append(word)
        i += 1
    close(n)
    meta = ec.SETS[set_id]
    title = next((x["title"] for x in ec.list_items(set_id) if x["id"] == item_id), item_id)
    return {"set": set_id, "item": item_id, "title": meta["title"], "item_title": title,
            "version": ec.ref_version(set_id, item_id), "words": n, "counts": counts, "chunks": chunks}


def fix_at(body: dict, via: str = "desktop") -> dict:
    """תיקון של מילה מתוך הטקסט המלא: body.s, body.e (המקום בסרגל המקורי), old (המילים המקוריות כפי שהוצגו),
    new (הטקסט הנכון; ריק = לא נאמר). אותו מקום שכבר תוקן — התיקון החדש מחליף את הישן. new זהה למקור — התיקון מבוטל.
    confirm: "המילים נכונות כמו שהן" — נשמר כאישור ביד, והמילים נעשות ידועות (למילים של מקום פתוח שכבר אינו בתור).
    מקום שמיעה פתוח שעוד בתור (אין בו שום תיקון) לא מתקנים מכאן מילה מילה: עונים עליו כמקום שלם."""
    if not isinstance(body, dict):
        raise ValueError("בקשה לא תקינה")
    set_id = str(body.get("set") or "")
    if set_id not in SUPPORTED:
        raise KeyError("אין מבחן כזה")
    item_id = ec.resolve_item(set_id, str(body.get("item") or ""))
    try:
        s, e = int(body.get("s")), int(body.get("e"))
    except (TypeError, ValueError):
        raise ValueError("חסר המקום של המילה בטקסט") from None
    sc = decisions.base_scorer(set_id, item_id)
    ref = getattr(sc, "base_ref", None)
    if not ref or sc.mode == "spots":
        raise ValueError("בהקלטה הזאת אי אפשר עדיין לתקן מתוך הטקסט המלא")
    if not (0 <= s < e <= len(ref)) or e - s > MAX_SPAN:
        raise ValueError("המקום של המילה בטקסט אינו תקין")
    to_words = ec._to_words(sc)
    old, new = to_words(_clean(body.get("old"))), _clean(body.get("new"))
    if ref[s:e] != old:
        raise Conflict("לא הוחל: הטקסט השתנה מאז שהוצג")
    session = str(body.get("session") or "")[:40]
    folder = listen_folder(set_id, item_id)
    with _ext_lock():
        state = _routes().read_state(folder) if folder else {}
        spans = _spot_spans(set_id, folder, state) if folder else {}
        every = [c for c in rcorr.corrections(set_id, item_id) if c.get("spot") is None]
        for sid, (a, b) in spans.items():
            if a < e and s < b and (state.get("decisions") or {}).get(str(sid)) is None \
                    and not any(c["ref_start"] < b and a < c["ref_end"] for c in every):
                raise Conflict("לא הוחל: המקום הזה עוד לא הוכרע בשמיעה. ענה עליו בתור הבדיקה")
        mine = [c for c in every if c["ref_start"] < e and s < c["ref_end"]]
        confirm = bool(body.get("confirm")) and to_words(new) == old
        if confirm:
            if mine and body.get("certain"):
                # "ודאי" על מקום שכבר תוקן או אושר ביד: התיקון נשאר כמו שהוא, ומסומן ודאי (המשתמש, 09.12 20:42)
                if any(c.get("excluded") for c in mine):
                    raise ValueError("מקום שסומן \"לא ברור\" אינו יכול להיות ודאי")
                if body.get("dry_run"):
                    return {"dry_run": True, "kind": "word-at", "saved": False}
                for c in mine:
                    if not c.get("certain"):
                        decisions.certain(set_id, item_id, c["id"], True, session)
                return {"kind": "word-at", "saved": True, "certain": len(mine)}
            if mine:
                raise ValueError("המילים האלה כבר תוקנו או אושרו")
            new = " ".join(sc.base_show[s:e])                       # אותן מילים: נשמר כאישור ("הטקסט צדק")
        elif to_words(new) == old and not any(not c.get("confirmed") or c.get("excluded") for c in mine):
            raise ValueError("התיקון זהה למה שכבר כתוב")
        if body.get("dry_run"):
            return {"dry_run": True, "kind": "word-at", "saved": False}
        if to_words(new) == old and not confirm:                    # חזרה למקור: התיקונים שעל המקום מבוטלים
            for c in mine:
                decisions.decide(set_id, item_id, {"decision": "undo", "id": c["id"], "session": session, "via": via})
            return {"kind": "word-at", "saved": True, "restored": len(mine)}
        res = decisions.decide(set_id, item_id, {
            "decision": "word", "ref_start": s, "ref_end": e, "new": new, "certain": True, "session": session, "via": via,
            "source": (VIA_HE.get(via, VIA_HE["desktop"]) + (" · אושר מתוך הטקסט המלא" if confirm else " · תיקון מתוך הטקסט המלא"))[:160]})
    entry = res.get("entry") or {}
    return {"kind": "word-at", "saved": True, "entry": entry, "version": res.get("version"),
            "undo": {"kind": "ref", "entry_id": entry.get("id"), "seq": (res.get("log") or {}).get("seq")}, "rescoring": True}


def renormalize_rules(set_id: str, item_id: str, via: str = "desktop") -> list[dict]:
    """מעביר את כללי ההחלפה הקיימים דרך הניקוי הנוכחי (replace_rules.renormalize), עם רישום השינוי בסרגל."""
    item_id = ec.resolve_item(set_id, item_id)
    folder = listen_folder(set_id, item_id)
    if not folder:
        return []
    ticket = _before_ruler_change(set_id, item_id)
    changes = replace_rules.renormalize(folder)
    if changes:
        with _CACHE_LOCK:
            _CACHE.pop((set_id, item_id), None)
        _after_ruler_change(set_id, item_id, ticket, "", {"action": "rules-renormalize", "via": via, "changes": changes})
    return changes


def _rules_folder(body: dict) -> tuple[str, str, str]:
    if not isinstance(body, dict):
        raise ValueError("בקשה לא תקינה")
    set_id = str(body.get("set") or "")
    if set_id not in SUPPORTED:
        raise KeyError("אין מבחן כזה")
    item_id = ec.resolve_item(set_id, str(body.get("item") or ""))
    folder = listen_folder(set_id, item_id)
    if not folder:
        raise ValueError("להקלטה הזאת אין דף שמיעה, ולכן אין לה כללי החלפה")
    return set_id, item_id, folder


def add_rule(body: dict, via: str = "desktop") -> dict:
    """כלל החלפה להקלטה: body.from (רשימת צורות שגויות), body.to (הצורה הנכונה), prefixes (ברירת מחדל כן), id."""
    set_id, item_id, folder = _rules_folder(body)
    sources = body.get("from") if isinstance(body.get("from"), list) else []
    sources = [_clean(x) for x in sources[:20] if _clean(x)]
    target = _clean(body.get("to"))
    if any(len(x.split()) != 1 for x in sources + [target]):
        raise ValueError("כלל החלפה הוא של מילה אחת במילה אחת")
    after = body.get("after") if isinstance(body.get("after"), list) else []
    after = _cond_list(after)                                       # תנאי: רק אחרי אחת מהמילים האלה
    nxt = _cond_list(body.get("next"))                              # תנאי: רק לפני אחת מהמילים האלה
    # הרמה: מה שהמשתמש בחר; בלי בחירה (גרסה ישנה, שורת הפקודה) — "ודאי", כמו תמיד. המסכים מסמנים מראש
    # "אחוזים גבוהים" כשצורה שגויה היא מילה אמיתית בשיעור (real_words): נמדד 09.12 שכלל כזה מקלקל 29% מהמקומות.
    sure = bool(body["sure"]) if isinstance(body.get("sure"), bool) else True
    before = build(set_id, item_id)["total"]
    if body.get("dry_run"):
        clean_from, clean_to = replace_rules.normalize_pair(sources, target)
        trial = {"id": "trial", "from": clean_from, "to": clean_to, "prefixes": body.get("prefixes", True) is not False,
                 "after": [replace_rules.core(a) for a in after], "next": [replace_rules.core(a) for a in nxt], "sure": sure}
        stats: dict = {}
        with_rules(build(set_id, item_id)["items"], [trial], stats)
        return {"dry_run": True, "kind": "rule", "saved": False, "rule": trial, "resolved": stats.get("rule", 0),
                "real": real_words(set_id, item_id, clean_from, trial["prefixes"])}
    ticket = _before_ruler_change(set_id, item_id)
    rule = replace_rules.add(folder, sources, target, prefixes=body.get("prefixes", True) is not False, via=via,
                             rule_id=str(body.get("id") or "")[:60] or None, asis=bool(body.get("asis")), after=after,
                             scope="global" if body.get("scope") == "global" else "lesson", nxt=nxt, sure=sure,
                             topics=body.get("topics") if isinstance(body.get("topics"), list) else None)
    with _CACHE_LOCK:
        _CACHE.pop((set_id, item_id), None)
        if body.get("scope") == "global":
            _CACHE.clear()                                          # כלל קבוע משנה את התור של כל ההקלטות
    _after_ruler_change(set_id, item_id, ticket, str(body.get("session") or ""),
                        {"action": "rule", "via": via, "from": rule["from"], "to": rule["to"], "rule": rule["id"]})
    return {"kind": "rule", "saved": True, "rule": rule, "resolved": max(0, before - build(set_id, item_id)["total"])}


def _cond_list(words) -> list[str]:
    """מילות תנאי של כלל ("רק אחרי..." / "רק לפני..."): עד 12, מילה אחת כל אחת."""
    words = words if isinstance(words, list) else []
    return [_clean(a) for a in words[:12] if _clean(a) and len(_clean(a).split()) == 1]


def real_words(set_id: str, item_id: str, forms: list[str], prefixes: bool = True) -> list[str]:
    """אילו מהצורות ה"שגויות" הן מילים אמיתיות בשיעור — כתובות כך, כמילה ידועה, בטקסט הנכון (לבד או עם אותיות שימוש).
    כלל ודאי בלי תנאי על מילה כזאת עלול לקלקל מקום שבו היא נכונה; בשביל זה יש "אחוזים גבוהים" ותנאים."""
    item_id = ec.resolve_item(set_id, item_id)
    sc = decisions.base_scorer(set_id, item_id)
    ref = getattr(sc, "base_ref", None) or []
    known = getattr(sc, "base_known", None) or [True] * len(ref)
    # לפי הטקסט הנכון הסופי (תוקן 09.12 אחרי ביקורת): אחרי תיקוני היד, ובלי מילים שכלל ודאי כבר מחליף. קודם "צוללת"
    # ו"גדרה" נחשבו מילים אמיתיות אף שכל המופעים שלהן תוקנו.
    own = [c for c in rcorr.corrections(set_id, item_id) if c.get("spot") is None]
    got = rcorr.apply(ref, known, own, ec._to_words(sc))
    folder = listen_folder(set_id, item_id)
    sure = [r for r in (replace_rules.load(folder) if folder else []) if replace_rules.is_sure(r)]
    final = replace_rules.apply_words(got["words"], sure) if sure else got["words"]
    words = {replace_rules.core(w) for w, w0, k in zip(final, got["words"], got["known"]) if k and w == w0}
    out = []
    for form in forms:
        plain = replace_rules.core(_clean(form))
        probe = [{"id": "p", "from": [plain], "to": "\u0000", "prefixes": prefixes}]
        if plain and any(replace_rules.apply_word(w, probe) != w for w in words):
            out.append(plain)
    return out


def edit_rule(body: dict, via: str = "desktop") -> dict:
    """עריכה של כלל קיים (09.12.2026): body.id, from, to, prefixes, after, next, sure, scope. המזהה נשאר.
    מספר המילים בטקסט לא משתנה (מילה במילה), ולכן תיקוני היד וההכרעות לא זזים; הטקסט הנכון והתור מחושבים מחדש."""
    set_id, item_id, folder = _rules_folder(body)
    rule_id = str(body.get("id") or "")[:60]
    sources = body.get("from") if isinstance(body.get("from"), list) else []
    sources = [_clean(x) for x in sources[:30] if _clean(x)]
    target = _clean(body.get("to"))
    if any(len(x.split()) != 1 for x in sources + [target]):
        raise ValueError("כלל החלפה הוא של מילה אחת במילה אחת")
    if not replace_rules.find(folder, rule_id):
        raise ValueError("אין כלל כזה, או שכבר בוטל")
    scope = body.get("scope") if body.get("scope") in ("lesson", "global") else None
    if body.get("dry_run"):
        return {"dry_run": True, "kind": "rule-edit", "saved": False}
    before = build(set_id, item_id)["total"]
    ticket = _before_ruler_change(set_id, item_id)
    rule = replace_rules.update(folder, rule_id, sources, target, prefixes=body.get("prefixes", True) is not False,
                                after=_cond_list(body.get("after")), nxt=_cond_list(body.get("next")),
                                sure=body.get("sure", True) is not False, scope=scope, via=via,
                                seen=[_clean(x) for x in body["seen"] if _clean(x)] if isinstance(body.get("seen"), list) else None,
                                topics=body.get("topics") if isinstance(body.get("topics"), list) else None)
    with _CACHE_LOCK:
        _CACHE.clear()                                              # כלל קבוע (לפני או אחרי העריכה) נוגע לכל ההקלטות
    _after_ruler_change(set_id, item_id, ticket, str(body.get("session") or ""),
                        {"action": "rule-edit", "via": via, "from": rule["from"], "to": rule["to"], "rule": rule["id"]})
    return {"kind": "rule-edit", "saved": True, "rule": rule, "resolved": before - build(set_id, item_id)["total"]}


def set_topics(body: dict, via: str = "desktop") -> dict:
    """הנושאים של השיעור (10.12.2026): body.topics — רשימה. כללים "לפי נושא" חלים על שיעור שיש לו נושא משותף איתם."""
    set_id, item_id, folder = _rules_folder(body)
    if body.get("dry_run"):
        return {"dry_run": True, "kind": "topics", "saved": False}
    ticket = _before_ruler_change(set_id, item_id)
    topics = replace_rules.set_topics(folder, body.get("topics") if isinstance(body.get("topics"), list) else [])
    with _CACHE_LOCK:
        _CACHE.pop((set_id, item_id), None)
    _after_ruler_change(set_id, item_id, ticket, str(body.get("session") or ""), {"action": "topics", "via": via, "topics": topics})
    return {"kind": "topics", "saved": True, "topics": topics}


def remove_rule(body: dict, via: str = "desktop") -> dict:
    """מבטל כלל החלפה. המקומות שהוא פתר חוזרים לתור; הכרעות ידניות לא משתנות."""
    set_id, item_id, folder = _rules_folder(body)
    if body.get("dry_run"):
        return {"dry_run": True, "kind": "rule-off", "saved": False}
    ticket = _before_ruler_change(set_id, item_id)
    rule = replace_rules.remove(folder, str(body.get("id") or ""))
    if rule is None:
        raise ValueError("אין כלל כזה, או שכבר בוטל")
    with _CACHE_LOCK:
        _CACHE.pop((set_id, item_id), None)
    _after_ruler_change(set_id, item_id, ticket, str(body.get("session") or ""),
                        {"action": "rule-off", "via": via, "from": rule["from"], "to": rule["to"], "rule": rule["id"]})
    return {"kind": "rule-off", "saved": True, "rule": rule}


def _near_ok(ref: list[str], j: int, near_words: list[list[str]]) -> bool:
    """המילים שהוצגו לפני המילה ואחריה נמצאות לידה גם בסרגל (כל אחת שנשלחה כמילה אחת)."""
    before, after = near_words
    if len(before) == 1 and not (j > 0 and ref[j - 1] == before[0]):
        return False
    if len(after) == 1 and not (j + 1 < len(ref) and ref[j + 1] == after[0]):
        return False
    return True


def _relocate(ref: list[str], s: int, e: int, old_key: str, ctx: dict | None = None, skip: set | None = None) -> tuple[int, int]:
    """המקום כשהשאלה הוצגה ← המקום עכשיו (הסרגל יכול לזוז כשמקום שמיעה לפניו הוכרע).
    ctx (טז42, 10.12.2026): המילים שהוצגו לפני המקום ואחריו, מנורמלות. כשיש — מקום "זהה" רק אם גם ההקשר תואם:
    אחרי תזוזה, אותה מילה ("לשער") יכולה לשבת במקרה באותו מספר, והתשובה הייתה חלה עליה בשקט."""
    before, after = list((ctx or {}).get("before") or []), list((ctx or {}).get("after") or [])
    skip = skip or set()

    def ctx_ok(st: int, en: int, loose: bool) -> bool:
        # loose: מילת הקשר שבתוך מקום שמיעה שכבר הוכרע לא נבדקת — ההכרעה עצמה שינתה אותה, וזו לא הוכחה שהמקום זז
        b = before[len(before) - min(len(before), st):] if before else []
        a = after[:min(len(after), len(ref) - en)] if after else []
        return all(ref[st - len(b) + k] == w or (loose and st - len(b) + k in skip) for k, w in enumerate(b)) and \
            all(ref[en + k] == w or (loose and en + k in skip) for k, w in enumerate(a))

    if not old_key:
        return s, e
    words = old_key.split()
    n = len(words)
    if ref[s:e] == words and ctx_ok(s, e, False):
        return s, e
    around = [s] + [st for d in range(1, 80) for st in (s + d, s - d)]
    found = [st for st in around if 0 <= st and st + n <= len(ref) and ref[st:st + n] == words]
    # קודם התאמה מלאה של ההקשר; רק כשאין כזאת — התאמה שמתעלמת ממילים שהוכרעו בשמיעה (תוקן 10.12 בערב: ההתעלמות לבדה
    # גרמה לכמה מופעים של "יומו" להיראות מתאימים, והתשובה נדחתה אחרי שהביטול של קודמתה כבר הוחל).
    # מקום של מילה אחת שחוזרת הרבה: כשיש יותר ממופע מתאים אחד אי אפשר לדעת לאיזה התכוונה התשובה, ולכן היא לא מוחלת
    # המקום המקורי עצמו מתאים אם מתעלמים ממילים שהוכרעו בשמיעה (ביקורת 10.12.2026): מופע אחר שמתאים "במלואו" אינו
    # הוכחה שהשאלה זזה אליו — ייתכן שזו מילה זהה אחרת. במקרה כזה לא בוחרים בשקט: דוחים, והמשתמש יישאל שוב.
    orig_loose = ref[s:e] == words and ctx_ok(s, e, True)
    for loose in (False, True):
        hits = [st for st in found if ctx_ok(st, st + n, loose)]
        if not loose and orig_loose and hits and hits != [s]:
            raise Conflict("לא הוחל: המילה מופיעה גם במקום אחר עם אותו הקשר, ולא ברור לאיזה מהם התכוונת")
        if len(hits) == 1:
            return hits[0], hits[0] + n
        if len(hits) > 1:
            break
    raise Conflict("לא הוחל: המקום השתנה מאז שהוצג")


def _decide_ref(set_id, item_id, s, e, decision, text, certain, source, session, via, dry, old_key, ctx=None) -> dict:
    sc = decisions.base_scorer(set_id, item_id)
    to_words = ec._to_words(sc)
    norm_ctx = {side: to_words(" ".join((ctx or {}).get(side) or [])) for side in ("before", "after")} if ctx else None
    with _ext_lock():                     # אותו מנעול כמו החלטה בדף ההקלטה: בדיקה ושמירה ברצף אחד
        folder = listen_folder(set_id, item_id)
        state = _routes().read_state(folder) if folder else {}
        spot_spans = _spot_spans(set_id, folder, state) if folder else {}
        heard = {k for sid, (x, y) in spot_spans.items() if (state.get("decisions") or {}).get(str(sid)) is not None for k in range(x, y)}
        s, e = _relocate(sc.base_ref, s, e, old_key, norm_ctx, heard)
        # מקום בתוך מקום שמיעה שכבר הוכרע — לא המקום שנשאל: השמיעה קובעת (ביקורת 09.12). נבדק תמיד, לא רק כשהמקום זז,
        # וגם ליד מקום שהוכרע "לא נאמר כלום" (אפס מילים) — טז42, 10.12.2026
        for sid, (x, y) in spot_spans.items():
            inside = (x < e and s < y) or (x == y and s <= x <= e)
            if inside and (state.get("decisions") or {}).get(str(sid)) is not None:
                raise Conflict("לא הוחל: המקום השתנה מאז שהוצג")
        taken = [c for c in rcorr.corrections(set_id, item_id)
                 if c.get("spot") is None and c["ref_start"] < e and s < c["ref_end"]]
        req = {"decision": decision, "ref_start": s, "ref_end": e, "new": text, "certain": certain, "source": source,
               "session": session, "via": via}
        if taken:
            rest = _rest_of(sc, s, e, decision, text, taken)
            if rest is None:
                c = taken[0]
                raise Conflict("המקום הזה כבר הוכרע במכשיר אחר", {"old": c.get("old"), "new": c.get("new"),
                                                                   "decision_he": rcorr.DECISIONS.get(c.get("decision"), ""),
                                                                   "source": c.get("source"), "at": c.get("decided_at")})
            # 10.12.2026 (המשתמש: "לקבל את התיקון... ואת השאר להשאיר כשאלה"): מילה מהשאלה כבר תוקנה מתוך ההקשר של שאלה
            # אחרת, והתשובה מסכימה איתה — נשמרות רק המילים שנשארו
            s, e, text = rest
            req.update({"ref_start": s, "ref_end": e, "new": text})
        if dry:
            view = decisions.fast_view(sc, set_id, item_id)
            _store, entry, _rm = ec.build_entry(sc, view, req)
            return {"dry_run": True, "kind": "ref", "entry": entry, "saved": False}
        res = decisions.decide(set_id, item_id, req)
    entry = res.get("entry") or {}
    return {"kind": "ref", "saved": True, "entry": entry, "version": res.get("version"),
            "undo": {"kind": "ref", "entry_id": entry.get("id"), "seq": (res.get("log") or {}).get("seq")},
            "rescoring": True}


def _rest_of(sc, s: int, e: int, decision: str, text: str, taken: list[dict]) -> tuple[int, int, str] | None:
    """תשובה על שאלה שמילה ממנה כבר תוקנה בינתיים (מתוך ההקשר של שאלה אחרת): (התחלה, סוף, טקסט) של המילים שנשארו —
    רק כשזה חד-משמעי: אותו מספר מילים, כל תיקון קיים בתוך המקום ומסכים עם התשובה, ונשאר רצף אחד. אחרת None (ונדחה כמו קודם)."""
    if decision not in ("pick", "typed", "word"):
        return None
    to_words = ec._to_words(sc)
    tokens = str(text or "").split()
    words = to_words(text or "")
    if len(tokens) != e - s or len(words) != e - s:
        return None
    covered = set()
    for c in taken:
        a, b = int(c["ref_start"]), int(c["ref_end"])
        if a < s or b > e or c.get("excluded") or to_words(c.get("new") or "") != words[a - s:b - s]:
            return None
        covered.update(range(a, b))
    left = [k for k in range(s, e) if k not in covered]
    if not left or left != list(range(left[0], left[-1] + 1)):
        return None
    a, b = left[0], left[-1] + 1
    return a, b, " ".join(tokens[a - s:b - s])


def _listen_value(spot: dict, decision: str, text: str) -> tuple[object, dict | None]:
    """(הערך שנשמר בדף השמיעה, החלון של תיקון חופשי או None) — באותה צורה שדף השמיעה כותב."""
    if decision == "unclear":
        return "unclear", None
    hit = next((v["text"] for v in spot.get("variants") or [] if v["text"] == text), None)
    if hit is None:      # אותו נוסח עם הבדל ניקוד/פיסוק — בוחרים את הנוסח שבדף
        hit = next((v["text"] for v in spot.get("variants") or [] if ec.key_of(v["text"]) == ec.key_of(text)), None)
    if hit is not None:
        return hit, None
    main = next((v["text"] for v in spot.get("variants") or [] if spot.get("_main") in (v.get("who") or [])), "")
    return text, {"before": "", "mid": main, "after": ""}     # בלי הקשר: כל מה שנכתב הוא המקום עצמו


def _typed_words(set_id: str, item_id: str, spot: dict, text: str) -> list[str] | None:
    """המילים שכתבת בעצמך בתשובה על מקום שמיעה: מילים שלא הופיעו באף נוסח שהוצג לך במקום הזה — הנוסחים של
    דף השמיעה, הנוסחים של המנועים הנוספים שבתור (כפי שנכתבו, ואחרי הכללים), ומילות ההקשר. None — בחרת נוסח כמו שהוא.
    נשמר עם התשובה (meta.quiz[...].typed), וכלל החלפה לא נוגע במילים האלה (10.12.2026, "מילה שכתבתי גוברת")."""
    from relisten_rerun import reference_words
    if any(v.get("text") == text for v in spot.get("variants") or []):
        return None
    shown = {w for v in spot.get("variants") or [] for w in reference_words(str(v.get("text") or ""))}
    item = next((q for q in build(set_id, item_id)["items"] if q.get("spot_id") == spot.get("id")), None)
    if item:
        for r in item.get("readings") or []:
            shown.update(reference_words(str(r.get("text") or "")))
        for w in list(item.get("before") or []) + list(item.get("after") or []):
            shown.update(reference_words(str(w)))
    return [w for w in reference_words(text) if w not in shown]


def _decide_listen(set_id, item_id, spot_id, decision, text, certain, source, session, via, dry) -> dict:
    folder = listen_folder(set_id, item_id)
    if not folder:
        raise ValueError("להקלטה הזאת אין דף שמיעה")
    lcr = _routes()
    data = _json(os.path.join(folder, "השוואה.json"), {}) or {}
    spot = next((s for s in data.get("spots") or [] if s["id"] == spot_id), None)
    if spot is None:
        raise KeyError("אין מקום כזה בדף השמיעה")
    spot = {**spot, "_main": data.get("main")}
    key = str(spot_id)
    own = _typed_words(set_id, item_id, spot, text) if decision in ("pick", "typed") and text else None
    with lcr.STATE_LOCK:
        old = lcr.read_state(folder)
        cur = (old.get("decisions") or {}).get(key)
        if cur is not None:
            raise Conflict("המקום הזה כבר הוכרע במכשיר אחר", {"new": cur})
        value, ref_win = _listen_value(spot, decision, text)
        new = json.loads(json.dumps(old)) if old else {"audio": data.get("audio"), "folder": os.path.basename(folder),
                                                        "names": data.get("names"), "decisions": {}, "refs": {}, "times": {},
                                                        "meta": {}, "word_marks": []}
        new.setdefault("decisions", {})[key] = value
        refs = new.setdefault("refs", {})
        if ref_win:
            refs[key] = ref_win
        else:
            refs.pop(key, None)
        new.setdefault("times", {})[key] = int(time.time() * 1000)
        meta = new.setdefault("meta", {})
        meta.setdefault(lcr.QUIZ, {})[key] = {"value": value, "via": via, "certain": certain and decision != "unclear",
                                              "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                                              **({"typed": own} if own is not None else {})}
        if dry:
            return {"dry_run": True, "kind": "listen", "value": value, "ref": ref_win, "saved": False}
        version_before = ec.ref_version(set_id, item_id)
        corr_before = [dict(c) for c in rcorr.corrections(set_id, item_id)]
        decisions.prime_board(set_id, item_id)                 # הלוח "לפני" — לפני שהסרגל משתנה
        lcr.save_state(folder, new, old, protect=False, forget=False)
        main_text = spot.get("_main") and next((v["text"] for v in spot.get("variants") or []
                                                 if spot["_main"] in (v.get("who") or [])), "")
        row = decisions.append_log(set_id, item_id, {
            "action": "listen", "decision": "listen" if decision != "unclear" else "unclear",
            "decision_he": "הוכרע בשמיעה" if decision != "unclear" else "לא ברור (בשמיעה)", "item": item_id,
            "span": {"spot": spot_id}, "old": main_text or "", "new": value if value != "unclear" else None,
            "certain": certain and decision != "unclear", "source": source, "via": via, "session": session,
            "version_before": version_before, "version_after": ec.ref_version(set_id, item_id)})
    decisions._schedule(set_id, item_id, item_id, corr_before, version_before, session)
    return {"kind": "listen", "saved": True, "value": value, "rescoring": True,
            "undo": {"kind": "listen", "spot": spot_id, "value": value, "seq": row["seq"]}}


def undo(body: dict, via: str = "desktop") -> dict:
    """ביטול התשובה האחרונה מהבדיקה. רק אם המקום עדיין כמו שהתשובה השאירה אותו — אחרת 409."""
    if not isinstance(body, dict):
        raise ValueError("בקשה לא תקינה")
    set_id = str(body.get("set") or "")
    if set_id not in SUPPORTED:
        raise KeyError("אין מבחן כזה")
    item_id = ec.resolve_item(set_id, str(body.get("item") or ""))
    tok = body.get("undo") if isinstance(body.get("undo"), dict) else {}
    session = str(body.get("session") or "")[:40]
    if body.get("dry_run"):
        return {"dry_run": True, "saved": False}
    if tok.get("kind") == "ref":
        undo_stack, _ = decisions.stacks(decisions.read_log(set_id, item_id))
        if undo_stack and tok.get("seq") and undo_stack[-1]["seq"] == tok["seq"]:
            with _ext_lock():
                res = decisions.undo(set_id, item_id, session)
            return {"saved": True, "kind": "ref", "version": res.get("version")}
        if not any(c.get("id") == tok.get("entry_id") for c in rcorr.corrections(set_id, item_id)):
            raise Conflict("ההכרעה כבר השתנתה במכשיר אחר, ולכן אי אפשר לבטל אותה מכאן")
        with _ext_lock():
            res = decisions.decide(set_id, item_id, {"decision": "undo", "id": tok["entry_id"], "session": session,
                                                     "via": via})
        return {"saved": True, "kind": "ref", "version": res.get("version")}
    if tok.get("kind") == "listen":
        folder = listen_folder(set_id, item_id)
        lcr = _routes()
        key = str(int(tok.get("spot")))
        with lcr.STATE_LOCK:
            old = lcr.read_state(folder)
            if (old.get("decisions") or {}).get(key) != tok.get("value"):
                raise Conflict("המקום כבר השתנה במכשיר אחר, ולכן אי אפשר לבטל מכאן")
            new = json.loads(json.dumps(old))
            new["decisions"].pop(key, None)
            (new.get("refs") or {}).pop(key, None)
            (new.get("times") or {}).pop(key, None)
            ((new.get("meta") or {}).get(lcr.QUIZ) or {}).pop(key, None)
            version_before = ec.ref_version(set_id, item_id)
            corr_before = [dict(c) for c in rcorr.corrections(set_id, item_id)]
            decisions.prime_board(set_id, item_id)
            lcr.save_state(folder, new, old, protect=False, forget=False)
            decisions.append_log(set_id, item_id, {
                "action": "listen", "decision": "listen-undo", "decision_he": "בוטלה הכרעה בשמיעה", "item": item_id,
                "span": {"spot": int(key)}, "old": tok.get("value"), "new": None, "source": VIA_HE.get(via, ""),
                "via": via, "session": session, "version_before": version_before,
                "version_after": ec.ref_version(set_id, item_id)})
        decisions._schedule(set_id, item_id, item_id, corr_before, version_before, session)
        return {"saved": True, "kind": "listen"}
    raise ValueError("אין מה לבטל")


def _ext_lock():
    import ext_api
    return ext_api.SAVE_LOCK
