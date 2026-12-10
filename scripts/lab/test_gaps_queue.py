# -*- coding: utf-8 -*-
"""בדיקות להשלמת פערים ברשימת אימות הדרישות (docs/אימות-דרישות.json), 10.12.2026 — תור הבדיקה והמעבר לענן.

  severity-no-score-change              — הדרגה לא משנה ציונים.
  queue-order-alone-severity            — סדר התור: "לבד" ראשונים, אחריהם בינוני ומעלה, הקלים, ושאלות של כלל בסוף;
                                          והעדיפות שנשלחת לענן שומרת את הסדר.
  random-sample-pc                      — המדגם האקראי: 30 כברירת מחדל, רק מקומות שמיעה שלא הוכרעו, לא מוגרל מחדש.
  alone-sample-cloud-transport          — הדרגה והסימונים נוסעים בתוך הנוסח הראשון, בלי עמודות חדשות בטבלה שבענן.
  computer-fixed-context-word-computer  — מילות ההקשר שתוקנו מגיעות לשורה בענן בשדה fixed.

שום הכרעה אמיתית לא נכתבת: הבדיקות שצריכות את שיעור זילברמן עובדות על עותק זמני (ה-fixture zil), והענן מדומה בתיקייה.
"""
from __future__ import annotations

import inspect
import os
import sys

import pytest

LAB = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(LAB))
for p in (LAB, os.path.join(ROOT, "scripts"), os.path.join(ROOT, "server")):
    if p not in sys.path:
        sys.path.insert(0, p)

import check_queue as cq  # noqa: E402
import cloud_review_sync as crs  # noqa: E402
import decisions  # noqa: E402
import external_compare as ec  # noqa: E402
import listen_compare_routes as lcr  # noqa: E402
import reference_corrections as rcorr  # noqa: E402
import severity  # noqa: E402
from test_check_queue import needs_zil, zil  # noqa: E402,F401 — ה-fixture של העותק הזמני


@pytest.fixture(autouse=True)
def _private_log(tmp_path, monkeypatch):
    """הבדיקות לא כותבות ליומן האמיתי של הסנכרון."""
    monkeypatch.setattr(crs, "LOG_PATH", str(tmp_path / "sync.log"))


def _fresh_build():
    cq._CACHE.clear()
    return cq.build("zilberman", "lesson")


def _push_to_mock(tmp_path) -> list[dict]:
    """שליחה אמיתית (push) לענן מדומה, בלי קטעי שמע. מחזיר את שורות המקומות (בלי השורות המיוחדות)."""
    cloud = crs.MockCloud(str(tmp_path / "cloud"), uid="u-1")
    crs.push(cloud, [("zilberman", "lesson")], limit=0, clips=False)
    rows = cloud.select("review_items", {})
    return [r for r in rows if r["place_key"] not in (crs.OPS_KEY, crs.TEXT_KEY)]


# ====================================================================== severity-no-score-change
@needs_zil
def test_severity_classification_does_not_change_scores(zil, monkeypatch):
    """severity-no-score-change: "הציונים הקיימים לא משתנים (סיווג בלבד)".
    לוח התוצאות של זילברמן (כל נוסח: נכונות, מילים, אחוז, מחזיק השיא) ומספר השגיאות זהים כשפונקציית הסיווג מוחלפת
    בפונקציה קבועה. גם רשימת השאלות בתור (המקומות והנוסחים) זהה — הדרגה משנה רק את הסדר."""
    before_board = ec.board("zilberman", "lesson")
    before_q = _fresh_build()
    calls = []

    def constant(texts):
        calls.append(texts)
        return {"level": 1, "label": severity.LEVELS[1], "why": "קבוע לבדיקה", "rank": severity.RANK[1]}

    monkeypatch.setattr(severity, "classify", constant)
    after_q = _fresh_build()
    after_board = ec.board("zilberman", "lesson")
    # הכלי מסוגל להיכשל: הפונקציה הקבועה באמת נקראה, והתור באמת קיבל את הדרגה הקבועה
    assert calls, "פונקציית הסיווג המוחלפת לא נקראה — הבדיקה לא בודקת כלום"
    assert after_q["items"] and all(q["severity"]["why"] == "קבוע לבדיקה" for q in after_q["items"] if not q.get("by_rule"))
    # הציונים זהים לגמרי
    assert after_board == before_board
    assert before_board["rows"], "אין ציונים בלוח"
    errors = lambda b: {r["name"]: r["words"] - r["correct"] for r in b["rows"]}       # noqa: E731
    assert errors(after_board) == errors(before_board)
    # אותן שאלות עם אותם נוסחים (רק הסדר יכול להשתנות)
    shape = lambda q: sorted((x["id"], tuple(r["text"] for r in x["readings"])) for x in q["items"])   # noqa: E731
    assert shape(after_q) == shape(before_q)
    assert after_q["total"] == before_q["total"] and after_q["counts"] == before_q["counts"]


# ====================================================================== queue-order-alone-severity
def _add_unsure_rule(zil):
    """כלל של "אחוזים גבוהים" על מילה שמופיעה כמה פעמים מחוץ לשאלות, כדי שייפתחו שאלות של כלל (by_rule)."""
    sc = decisions.base_scorer("zilberman", "lesson")
    q0 = _fresh_build()
    busy = set()
    for x in q0["items"]:
        if x.get("ref_start") is not None:
            busy.update(range(x["ref_start"], x["ref_end"]))
    for a0, b0 in cq._spot_spans("zilberman", zil, lcr.read_state(zil)).values():
        busy.update(range(a0, b0))
    count = {}
    for w in sc.base_ref:
        count[w] = count.get(w, 0) + 1
    i = next(k for k, w in enumerate(sc.base_ref) if sc.base_known[k] and 2 <= count[w] <= 10 and len(w) >= 4 and k not in busy
             and k > 20 and w == cq.replace_rules.core(sc.base_show[k]) and w[0] not in cq.replace_rules.PREFIX_LETTERS)
    cq.add_rule({"set": "zilberman", "item": "lesson", "from": [sc.base_ref[i]], "to": "הצעתבדיקה", "id": "t-order",
                 "asis": True, "sure": False})


def _check_order(seq, alone, level, by_rule):
    """seq: רשימת מקומות לפי הסדר. alone/level/by_rule: פונקציות על מקום. מחזיר את המספרים של כל קבוצה."""
    rule = [k for k, x in enumerate(seq) if by_rule(x)]
    real = [x for x in seq if not by_rule(x)]
    # שאלות של כלל — בסוף
    assert rule == list(range(len(seq) - len(rule), len(seq))), "שאלה של כלל באה לפני שאלה אמיתית"
    # כל "לבד" לפני כל השאר
    flags = [bool(alone(x)) for x in real]
    assert flags == sorted(flags, reverse=True), "מקום \"לבד\" בא אחרי מקום שאינו לבד"
    # אחרי ה"לבד": בינוני ומעלה לפני הקלים והלא-מהותיים
    rest = [level(x) in severity.SIGNIFICANT for x in real if not alone(x)]
    assert rest == sorted(rest, reverse=True), "מקום קל בא לפני מקום משמעותי"
    return sum(flags), sum(rest), len(rest) - sum(rest), len(rule)


@needs_zil
def test_queue_order_alone_then_significant_then_light_and_rule_questions_last(zil):
    """queue-order-alone-severity: "התור מסודר לפי חשד ומשמעות יחד", "המקומות האלה (לבד) ראשונים בתור".
    בעותק השיעור, אחרי build: כל המקומות "לבד" לפני כל האחרים; אחריהם כל הבינוני-ומעלה לפני הקלים; שאלות שכלל פתח
    בסוף. כל קבוצה קיימת באמת בנתונים (אחרת הבדיקה ריקה)."""
    _add_unsure_rule(zil)
    q = _fresh_build()
    n_alone, n_sig, n_light, n_rule = _check_order(q["items"], lambda x: x["alone"], lambda x: x["severity"]["level"],
                                                   lambda x: x.get("by_rule"))
    assert n_alone > 0 and n_sig > 0 and n_light > 0 and n_rule > 0, (n_alone, n_sig, n_light, n_rule)
    # שאלה של כלל אף פעם לא "לבד", ותמיד קלה
    assert all(not x["alone"] and x["severity"]["level"] == 4 for x in q["items"] if x.get("by_rule"))


@needs_zil
def test_priority_sent_to_the_cloud_keeps_the_queue_order(zil, tmp_path):
    """queue-order-alone-severity (צד הסנכרון): "הטלפון שומר על הסדר דרך מספר העדיפות".
    שליחה לענן מדומה: מיון השורות לפי priority (כמו byPriority בטלפון) נותן בדיוק את סדר התור, והסדר שנקרא מהשורות
    עצמן (הסימון alone והדרגה בתוך הנוסח הראשון) מקיים את אותם כללים."""
    _add_unsure_rule(zil)
    rows = _push_to_mock(tmp_path)
    q = cq.build("zilberman", "lesson")
    assert len(rows) == len(q["items"]) > 0
    by_priority = sorted(rows, key=lambda r: (r["priority"], r["place_key"]))
    assert [r["place_key"] for r in by_priority] == [x["id"] for x in q["items"]]
    assert len({r["priority"] for r in rows}) == len(rows)                     # אין שתי שורות עם אותה עדיפות
    flags = lambda r: (r["readings"][0].get("flags") or {}) if r["readings"] else {}   # noqa: E731
    # "שאלה שכלל פתח" לא נשלחת כסימון נפרד (גם מקום שמיעה פתוח מציג הצעה של כלל), ולכן נלקחת מהתור לפי המפתח
    rule_ids = {x["id"] for x in q["items"] if x.get("by_rule")}
    counts = _check_order(by_priority, lambda r: flags(r).get("alone"), lambda r: r["readings"][0]["sev"]["level"],
                          lambda r: r["place_key"] in rule_ids)
    assert all(c > 0 for c in counts), counts


# ====================================================================== random-sample-pc
def _clear_sample(folder):
    path = os.path.join(folder, cq.SAMPLE_FILE)
    if os.path.exists(path):                                                  # בעותק הזמני בלבד
        os.remove(path)
    cq._CACHE.clear()


@needs_zil
def test_random_sample_default_30_only_undecided_listen_places_and_never_redrawn(zil):
    """random-sample-pc: "מדגם אקראי קבוע של 30 מקומות שלא הוכרעו".
    ברירת המחדל היא 30; האוכלוסייה היא רק מקומות השמיעה שעוד לא הוכרעו (מקום שהוכרע לא נכנס); ואחרי ההגרלה המדגם לא
    מוגרל מחדש — גם כשמבקשים גודל אחר וגם אחרי שמכריעים מקום שבמדגם."""
    assert inspect.signature(cq.make_sample).parameters["size"].default == 30
    folder = cq.listen_folder("zilberman", "lesson")
    _clear_sample(folder)
    # מכריעים מקום שמיעה אחד בעותק — הוא לא יכול להיכנס למדגם
    q = _fresh_build()
    b = next(x for x in q["items"] if x["kind"] == "listen")
    pick = next(r for r in b["readings"] if r["text"])
    cq.decide({"set": "zilberman", "item": "lesson", "id": b["id"], "answer": {"text": pick["text"]}, "certain": True})
    decisions.wait_idle("zilberman", "lesson", timeout=60)
    decided = {k for k, v in (lcr.read_state(zil).get("decisions") or {}).items() if v is not None}
    assert str(b["spot_id"]) in decided
    q = _fresh_build()
    open_listen = {x["id"] for x in q["items"] if x["kind"] == "listen"}
    # 1. כל האוכלוסייה (גודל גדול מאוד): בדיוק מקומות השמיעה הפתוחים שבתור — בלי מקומות של הסרגל ובלי מקום שהוכרע
    everything = cq.make_sample("zilberman", "lesson", size=100000)
    assert everything["population"] == len(open_listen) > 0
    assert set(everything["ids"]) == open_listen
    assert b["id"] not in everything["ids"] and not any(i[2:] in decided for i in everything["ids"])
    # 2. ברירת המחדל: 30, או כל המקומות הפתוחים כשיש פחות (בעותק של היום נשארו מעט; 30 בדיוק — בבדיקה הבאה)
    _clear_sample(folder)
    first = cq.make_sample("zilberman", "lesson")
    assert len(first["ids"]) == min(30, len(open_listen)) and set(first["ids"]) <= open_listen
    assert first["population"] == len(open_listen)
    # 3. לא מוגרל מחדש: גודל אחר מחזיר אותו מדגם
    assert cq.make_sample("zilberman", "lesson", size=5) == first
    # 4. מכריעים מקום שבמדגם — המדגם נשאר כמו שהוא (מי שנכנס נשאר), והמקום יוצא מהתור
    q = _fresh_build()
    s = next(x for x in q["items"] if x["id"] in first["ids"])
    pick = next(r for r in s["readings"] if r["text"])
    cq.decide({"set": "zilberman", "item": "lesson", "id": s["id"], "answer": {"text": pick["text"]}, "certain": True})
    decisions.wait_idle("zilberman", "lesson", timeout=60)
    assert cq.make_sample("zilberman", "lesson") == first
    assert cq.sample_ids(folder) == set(first["ids"])
    q = _fresh_build()
    assert s["id"] not in {x["id"] for x in q["items"]}
    assert {x["id"] for x in q["items"] if x["sample"]} == set(first["ids"]) - {s["id"]}


def test_random_sample_default_draws_30_from_listen_places_only(tmp_path, monkeypatch):
    """random-sample-pc: ברירת המחדל מגרילה בדיוק 30 כשיש יותר מ-30 מקומות פתוחים, רק מתוך מקומות השמיעה שבתור
    (לא שאלות על הסרגל), עם זרע קבוע: אותה הגרלה בכל פעם, ונשמרת בקובץ המדגם."""
    listen = [{"id": f"s:{k}", "kind": "listen", "spot_id": k} for k in range(50)]
    ref = [{"id": f"r:{k}-{k + 1}", "kind": "ref", "spot_id": None} for k in range(1000, 1040)]
    monkeypatch.setattr(cq.ec, "resolve_item", lambda set_id, item_id: item_id)
    monkeypatch.setattr(cq, "build", lambda set_id, item_id: {"items": ref[:20] + listen + ref[20:]})
    draws = []
    for n in range(2):
        folder = tmp_path / f"f{n}"
        folder.mkdir()
        monkeypatch.setattr(cq, "listen_folder", lambda set_id, item_id, f=str(folder): f)
        out = cq.make_sample("x", "y")
        assert len(out["ids"]) == 30 and out["population"] == 50
        assert set(out["ids"]) <= {x["id"] for x in listen}
        assert cq.sample_ids(str(folder)) == set(out["ids"])                 # נשמר בתיקייה
        draws.append(out["ids"])
    assert draws[0] == draws[1]                                               # זרע קבוע


# ====================================================================== alone-sample-cloud-transport
Q = {"set": "zilberman", "item": "lesson", "title": "ש", "item_title": "ה", "version": 7}
SEV = {"level": 2, "label": severity.LEVELS[2], "why": "מילת תוכן אחרת", "rank": severity.RANK[2]}
FIXED = [{"side": "before", "d": 2, "old": "הרב", "new": "הרעק איגר", "id": "c1", "keep": False, "extra": "לא נשלח"},
         {"side": "after", "d": 1, "old": "בזה", "new": "בזה", "id": "c2", "keep": True}]


def _it(**extra):
    it = {"id": "r:1-2", "kind": "ref", "tier": "a", "score": 2, "why": "w", "ref_start": 1, "ref_end": 2, "old_key": "א",
          "before": ["x"], "place": "א", "after": ["y"], "t0": 1.0, "t1": 1.5,
          "readings": [{"text": "א", "key": "א", "count": 3, "names": ["n"], "families": ["גוגל"], "is_ref": True},
                       {"text": "ב", "key": "ב", "count": 1, "names": ["m"], "families": [], "is_ref": False}]}
    it.update(extra)
    return it


def test_item_row_carries_severity_and_flags_in_the_first_reading_without_new_columns():
    """alone-sample-cloud-transport: "הסימונים לבד, מדגם והדרגה מגיעים לטלפון בלי שינוי בטבלה שבענן".
    item_row עם severity, alone, sample, partial ו-fixed: readings[0]["sev"] ו-readings[0]["flags"] בדיוק הערכים,
    הנוסחים האחרים בלי תוספות, ושום עמודה בשורה אינה מחוץ לעמודות הטבלה (ITEM_COLUMNS)."""
    row = crs.item_row(Q, _it(severity=SEV, alone=True, sample=True, partial=[3, 4], fixed=FIXED), 5)
    first = row["readings"][0]
    assert first["sev"] == SEV
    assert first["flags"] == {"alone": True, "sample": True, "partial": True,
                              "fixed": [{"side": "before", "d": 2, "old": "הרב", "new": "הרעק איגר", "id": "c1", "keep": False},
                                        {"side": "after", "d": 1, "old": "בזה", "new": "בזה", "id": "c2", "keep": True}]}
    assert set(row["readings"][1]) == {"text", "key", "count", "families", "names", "is_ref", "is_main"}
    assert set(row) <= set(crs.ITEM_COLUMNS), set(row) - set(crs.ITEM_COLUMNS)
    assert row["priority"] == 5
    # הסימונים חלק מטביעת התוכן: שינוי בהם נשלח מחדש לטלפון
    assert crs.item_row(Q, _it(severity=SEV, alone=False, sample=True, partial=[3, 4], fixed=FIXED), 5)["content_hash"] != row["content_hash"]
    # בלי סימונים — אין שדה flags בכלל; בלי דרגה — אין sev; סימון "לא" לא נשלח כ"כן"
    plain = crs.item_row(Q, _it(alone=False, sample=False, partial=None, fixed=[]), 0)
    assert "flags" not in plain["readings"][0] and "sev" not in plain["readings"][0]
    only_sample = crs.item_row(Q, _it(alone=False, sample=True), 0)
    assert only_sample["readings"][0]["flags"] == {"sample": True}


@needs_zil
def test_real_queue_flags_and_severity_reach_the_mock_cloud_unchanged(zil, tmp_path):
    """alone-sample-cloud-transport (מקצה לקצה): בעותק השיעור, עם מדגם קטן — כל שורה בענן המדומה נושאת בנוסח הראשון
    את הדרגה של המקום בתור ואת הסימונים alone / sample כמו בתור, והשורה שנשמרה בענן לא כוללת עמודה מחוץ לטבלה."""
    folder = cq.listen_folder("zilberman", "lesson")
    _clear_sample(folder)
    cq.make_sample("zilberman", "lesson", size=5)
    rows = {r["place_key"]: r for r in _push_to_mock(tmp_path)}
    q = cq.build("zilberman", "lesson")
    assert any(x["alone"] for x in q["items"]) and sum(1 for x in q["items"] if x["sample"]) == 5
    for x in q["items"]:
        r = rows[x["id"]]
        first = r["readings"][0]
        assert first["sev"] == {k: x["severity"][k] for k in ("level", "label", "why", "rank")}
        fl = first.get("flags") or {}
        assert bool(fl.get("alone")) == bool(x["alone"]) and bool(fl.get("sample")) == bool(x["sample"])
        # id ו-created_at נוצרים בידי מסד הנתונים עצמו (גם בענן המדומה); conflict_note ו-clip_path הן עמודות קיימות
        assert set(r) <= set(crs.ITEM_COLUMNS) | {"id", "created_at", "conflict_note", "clip_path"}, set(r) - set(crs.ITEM_COLUMNS)


# ====================================================================== computer-fixed-context-word-computer
@needs_zil
def test_context_word_fixed_on_the_computer_reaches_the_cloud_row(zil, tmp_path):
    """computer-fixed-context-word-computer: "המחשב מצרף לכל שאלה את מילות ההקשר שתוקנו".
    בעותק השיעור: תיקון מילה בהקשר של שאלה (fix_word), ואז שליחה לענן המדומה — בשורה של השאלה,
    readings[0]["flags"]["fixed"] מכיל את המילה המתוקנת עם השדות side, d, old, new, id, keep בדיוק."""
    q = _fresh_build()
    a = next(x for x in q["items"] if x["kind"] == "ref" and len(x["before"]) >= 3 and not x.get("fixed"))
    old = a["before"][-2]
    res = cq.fix_word({"set": "zilberman", "item": "lesson", "place": a["id"], "side": "before", "d": 2, "old": old,
                       "new": "תיקוןלבדיקה", "old_key": a["old_key"]}, via="desktop")
    assert res["saved"]
    decisions.wait_idle("zilberman", "lesson", timeout=60)
    cid = next(c["id"] for c in rcorr.corrections("zilberman", "lesson") if c["new"] == "תיקוןלבדיקה")
    q = _fresh_build()
    item = next(x for x in q["items"] if x["id"] == a["id"])
    want = {"side": "before", "d": 2, "old": old, "new": "תיקוןלבדיקה", "id": cid, "keep": False}
    assert want in item["fixed"]
    rows = {r["place_key"]: r for r in _push_to_mock(tmp_path)}
    fixed = rows[a["id"]]["readings"][0]["flags"]["fixed"]
    assert want in fixed
    assert all(set(f) == {"side", "d", "old", "new", "id", "keep"} for f in fixed)
    # כל שאלה בתור שיש לה מילות הקשר מתוקנות — מגיעה לענן עם אותן מילים בדיוק
    for x in q["items"]:
        if x.get("fixed"):
            got = (rows[x["id"]]["readings"][0].get("flags") or {}).get("fixed")
            assert got == [{k: f.get(k) for k in ("side", "d", "old", "new", "id", "keep")} for f in x["fixed"]][:24]
