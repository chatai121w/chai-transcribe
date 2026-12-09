# -*- coding: utf-8 -*-
"""בדיקות לתור הבדיקה (09.12.2026): הסדר לפי חשד (על נתונים מלאכותיים), ההכרעות הולכות למאגר הנכון,
"הראשון קובע" בין שני מכשירים, ביטול, ושמירה מדף שמיעה ישן לא מוחקת תשובה מהטלפון.

שום הכרעה אמיתית לא נכתבת: קובץ התיקונים בתיקייה זמנית, ותיקיית השמיעה של זילברמן מועתקת לתיקייה זמנית
(בלי ההקלטה). בסוף בודקים שהקבצים האמיתיים לא השתנו בכלל.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import shutil
import sys

import pytest

LAB = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(LAB))
for p in (LAB, os.path.join(ROOT, "scripts"), os.path.join(ROOT, "server")):
    if p not in sys.path:
        sys.path.insert(0, p)

import check_queue as cq  # noqa: E402
import decisions  # noqa: E402
import external_compare as ec  # noqa: E402
import listen_compare_routes as lcr  # noqa: E402
import reference_corrections as rcorr  # noqa: E402

REAL_ZIL = ec.ZIL_OLD
REAL_REFS = os.path.join(ROOT, "benchmark_private", "references")
needs_zil = pytest.mark.skipif(not os.path.exists(os.path.join(REAL_ZIL, "השוואה.json")),
                               reason="אין את נתוני שיעור זילברמן במחשב הזה")


def tree_hash(root, pattern="**/*"):
    h = hashlib.sha1()
    for path in sorted(glob.glob(os.path.join(root, pattern), recursive=True)):
        if os.path.isfile(path) and not path.endswith(".mp3"):
            h.update(path.encode("utf-8"))
            with open(path, "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()


# ====================================================================== משפחות וכתיב
def test_families():
    assert cq.family_of({"name": "גוגל-גמיני-3-מהיר", "kind": "external-before", "track": "מנוע לבדו"}) == "gemini"
    assert cq.family_of({"name": "גוגל-גמיני-4-מימן", "kind": "external-before", "track": "מנוע לבדו"}) == "gemini"
    assert cq.family_of({"name": "מילאי", "kind": "external-before", "track": "מנוע לבדו"}) == "milai"
    assert cq.family_of({"name": "לוובל (הוגש 2026-12-08 16:55:37)", "kind": "external-submitted"}) == "lovable"
    assert cq.family_of({"name": "שירות חדש (הוגש 2026-12-09 10:00:00)", "kind": "external-submitted"}) == "other:שירות חדש"
    assert cq.family_of({"name": "מאומן-שלישי", "kind": "ours", "track": "מנוע לבדו"}) is None
    # תיקון שלנו שנעזר בגרוק כעד — שלנו, לא שירות חיצוני
    assert cq.family_of({"name": "ניסוי-עד-שלישי-גרוק-0712", "kind": "external-before", "track": ec.CORRECTION_TRACK}) is None
    assert cq.family_of({"name": "מעבדת ההנחיות: x", "kind": "ours", "note": "prompt-lab"}) is None


def test_spelling_only_is_the_same():
    assert cq.spelling_key("מצוה") == cq.spelling_key("מצווה")
    assert cq.spelling_key('צ"ג,') == cq.spelling_key("צג")
    assert cq.spelling_key("שלום") == cq.spelling_key("שלומ")
    assert cq.spelling_key("אמר") != cq.spelling_key("אומר")       # הבדל של ממש נשאר


# ====================================================================== סדר החשד — נתונים מלאכותיים
class FakeSc:
    def __init__(self, ref):
        self.base_ref = ref
        self.base_show = list(ref)
        self.base_known = [True] * len(ref)
        self.times = [(float(i), float(i) + 0.5) for i in range(len(ref))]
        self.mode = "gold"
        self.total = len(ref)


def _cand(name, ref, words):
    ok, lo, hi = ec._word_status(ref, words, "lev")
    return (name, words, list(words), lo, hi)


def _fake(ref, versions, rows):
    sc = FakeSc(ref)
    al = {"sc": sc, "cands": [_cand(n, ref, w) for n, w in versions.items()]}
    fams = {n: cq.family_of(r) for n, r in rows.items()}
    return sc, al, fams


EXT = "מנוע לבדו"
REF = "אמר רבי יוחנן הלכה כרבי מאיר ושמואל אמר מצוה גדולה היא".split()


def _versions():
    v = {k: list(REF) for k in ("ours1", "ours2", "fix", "gem3", "gem4", "milai", "lovable", "groq")}
    for k in ("gem3", "milai", "lovable"):                 # שלוש משפחות: "יונתן" במקום "יוחנן"
        v[k][2] = "יונתן"
    v["fix"][2] = "יונתן"                                  # והתיקון הטוב שלנו מסכים איתן
    for k in ("gem3", "gem4"):                             # שתי גרסאות של גוגל: משפחה אחת בלבד — לא רמה א
        v[k][5] = "יאיר"
    v["groq"][5] = "מאיר"
    v["milai"][8], v["lovable"][8] = "מצווה", "מצווה"     # כתיב בלבד — לא נכנס
    v["groq"][10], v["lovable"][10] = "הוא", "זו"           # שתי משפחות חולקות, אבל לא מסכימות — רמה ג
    return v


ROWS = {"ours1": {"name": "ours1", "kind": "ours", "track": EXT, "correct": 9, "words": 11},
        "ours2": {"name": "ours2", "kind": "ours", "track": EXT, "correct": 9, "words": 11},
        "fix": {"name": "fix", "kind": "ours", "track": ec.CORRECTION_TRACK, "correct": 10, "words": 11},
        "gem3": {"name": "גוגל-גמיני-3-מהיר", "kind": "external-before", "track": EXT},
        "gem4": {"name": "גוגל-גמיני-4-מימן", "kind": "external-before", "track": EXT},
        "milai": {"name": "מילאי", "kind": "external-before", "track": EXT},
        "lovable": {"name": "לוובל (הוגש 2026-12-08)", "kind": "external-submitted", "track": EXT},
        "groq": {"name": "גרוק-ויספר-גדול", "kind": "external-before", "track": EXT}}


def _items(corrs=()):
    sc, al, fams = _fake(REF, _versions(), ROWS)
    stats = {"excluded": 0, "spelling": 0, "long": 0}
    return cq._ref_items("daf-yomi", "x", sc, al, ROWS, fams, list(corrs), None, {}, stats), stats


def test_ranking_three_families_first_spelling_dropped_and_both_wrong_is_tier_c():
    items, stats = _items()
    by = {(x["ref_start"], x["ref_end"]): x for x in items}
    top = by[(2, 3)]
    assert top["tier"] == "a"
    assert "יונתן" in top["why"] and "גם התיקון" in top["why"]
    assert top["score"] > 3                                 # 3 משפחות + תוספת על התיקון שלנו
    yonatan = next(r for r in top["readings"] if r["text"] == "יונתן")
    assert yonatan["count"] == 4 and set(yonatan["families"]) == {"גוגל", "מילאי", "לוובל"}
    assert any(r["is_ref"] and r["text"] == "יוחנן" for r in top["readings"])
    assert (8, 9) not in by and stats["spelling"] >= 1      # מצוה / מצווה — כתיב בלבד
    assert by.get((5, 6), {}).get("tier") != "a"             # שתי גרסאות של גוגל — משפחה אחת
    assert by[(10, 11)]["tier"] == "c"
    assert by[(2, 3)]["t0"] == 2.0 and by[(2, 3)]["t1"] == 2.5


def test_more_agreeing_families_rank_higher():
    v = _versions()
    v["groq"][5] = "יאיר"                                    # עכשיו גוגל + גרוק מסכימים על "יאיר": שתי משפחות
    sc, al, fams = _fake(REF, v, ROWS)
    items = cq._ref_items("daf-yomi", "x", sc, al, ROWS, fams, [], None, {}, {"excluded": 0, "spelling": 0, "long": 0})
    a = [x for x in items if x["tier"] == "a"]
    assert [(x["ref_start"]) for x in sorted(a, key=lambda x: -x["score"])][:2] == [2, 5]


def test_decided_places_are_not_in_the_queue():
    corr = {"id": "x", "ref_start": 2, "ref_end": 3, "old": "יוחנן", "new": "יונתן", "decision": "pick"}
    items, stats = _items([corr])
    assert not any(x["ref_start"] == 2 for x in items) and stats["excluded"] == 1


# ====================================================================== הכרעות — על עותק זמני
@pytest.fixture
def zil(tmp_path, monkeypatch):
    """תיקיית שמיעה של זילברמן בעותק זמני (בלי השמע), תיקונים בתיקייה זמנית, ויומן הלקחים מזויף."""
    real_hash = (tree_hash(REAL_ZIL, "*.json"), tree_hash(REAL_REFS))
    copy = tmp_path / "zilberman"
    copy.mkdir()
    for path in glob.glob(os.path.join(REAL_ZIL, "*")):
        if os.path.isfile(path) and not path.endswith(".mp3") and not path.endswith(".bak"):
            shutil.copy(path, copy / os.path.basename(path))
    monkeypatch.setattr(ec, "ZIL_OLD", str(copy))
    monkeypatch.setattr(rcorr, "ROOT", str(tmp_path / "references"))
    monkeypatch.setattr(ec.rc, "add_lesson", lambda *a, **k: None)
    monkeypatch.setattr(ec.rc, "set_last_lesson_verdict", lambda *a, **k: None)
    monkeypatch.setattr(lcr, "_ruler_key", lambda folder: ("zilberman", "lesson") if os.path.normpath(folder) == os.path.normpath(str(copy)) else None)
    cq._CACHE.clear()
    with decisions._BASE_LOCK:
        decisions._BASE.clear()
    with decisions._JOBS_LOCK:
        decisions._JOBS.clear()
    yield str(copy)
    decisions.wait_idle("zilberman", "lesson", timeout=60)
    cq._CACHE.clear()
    with decisions._BASE_LOCK:
        decisions._BASE.clear()
    with decisions._JOBS_LOCK:
        decisions._JOBS.clear()
    assert (tree_hash(REAL_ZIL, "*.json"), tree_hash(REAL_REFS)) == real_hash, "נגענו בהכרעות האמיתיות!"


@needs_zil
def test_reference_span_goes_to_corrections_store_tagged_phone(zil):
    q = cq.build("zilberman", "lesson")
    quiz_before = dict((lcr.read_state(zil).get("meta") or {}).get(lcr.QUIZ) or {})   # תשובות אמיתיות שכבר היו בעותק
    a = next(x for x in q["items"] if x["tier"] == "a")
    pick = next(r for r in a["readings"] if not r["is_ref"])
    res = cq.decide({"set": "zilberman", "item": "lesson", "id": a["id"], "answer": {"text": pick["text"]},
                     "certain": True, "old_key": a["old_key"], "names": pick["names"]}, via="phone")
    assert res["saved"] and res["kind"] == "ref"
    corrs = rcorr.corrections("zilberman", "lesson")
    assert len(corrs) == 1 and corrs[0]["ref_start"] == a["ref_start"] and corrs[0]["certain"]
    assert corrs[0]["source"].startswith("בדיקה בטלפון")
    row = decisions.read_log("zilberman", "lesson")[-1]
    assert row["via"] == "phone" and decisions.log_view("zilberman", "lesson")["entries"][0]["via_he"] == "נענה בטלפון"
    # שום דבר לא נכתב בדף השמיעה
    assert dict((lcr.read_state(zil).get("meta") or {}).get(lcr.QUIZ) or {}) == quiz_before
    # מכשיר שני עונה על אותו מקום — "כבר הוכרע"
    with pytest.raises(cq.Conflict):
        cq.decide({"set": "zilberman", "item": "lesson", "id": a["id"], "answer": {"unclear": True}, "old_key": a["old_key"]})
    # המקום יצא מהתור
    cq._CACHE.clear()
    assert not any(x["id"] == a["id"] for x in cq.build("zilberman", "lesson")["items"])
    # ביטול מהטלפון
    cq.undo({"set": "zilberman", "item": "lesson", "undo": res["undo"]}, via="phone")
    assert rcorr.corrections("zilberman", "lesson") == []


@needs_zil
def test_undecided_listen_spot_goes_to_listen_state_and_moves_corrections(zil):
    q = cq.build("zilberman", "lesson")
    b = next(x for x in q["items"] if x["tier"] == "b" and len({len(r["key"].split()) for r in x["readings"]}) > 1)
    # תיקון קיים אחרי המקום — חייב לזוז יחד עם הסרגל, ולא להפוך ל"לא תואם"
    sc = decisions.base_scorer("zilberman", "lesson")
    later = next(i for i in range(b["ref_end"] + 5, len(sc.base_ref)) if sc.base_known[i])
    rcorr.decide("zilberman", "lesson", rcorr.make_entry(later, later + 1, sc.base_show[later], sc.base_show[later], "ref",
                                                          "בדיקה", True))
    main_len = len(next(r for r in b["readings"] if r["is_main"])["key"].split())
    pick = next(r for r in b["readings"] if len(r["key"].split()) != main_len)
    dry = cq.decide({"set": "zilberman", "item": "lesson", "id": b["id"], "answer": {"text": pick["text"]}, "dry_run": True})
    assert dry["dry_run"] and not (lcr.read_state(zil).get("decisions") or {}).get(str(b["spot_id"]))
    res = cq.decide({"set": "zilberman", "item": "lesson", "id": b["id"], "answer": {"text": pick["text"]}, "certain": True},
                    via="phone")
    st = lcr.read_state(zil)
    key = str(b["spot_id"])
    assert st["decisions"][key] is not None and st["meta"][lcr.QUIZ][key]["via"] == "phone"
    moved = rcorr.corrections("zilberman", "lesson")[0]
    assert moved["ref_start"] == later + len(pick["key"].split()) - main_len
    sc2 = ec.Scorer("zilberman", "lesson")
    assert not sc2.stale, "התיקון שאחרי המקום הפך ל'לא תואם'"
    # דף שמיעה ישן (שנפתח לפני התשובה) שומר בלי המקום — התשובה נשארת
    stale_page = json.loads(json.dumps(st))
    stale_page["decisions"].pop(key)
    stale_page["meta"] = {k: v for k, v in stale_page["meta"].items() if k != lcr.QUIZ}
    lcr.save_state(zil, stale_page)
    assert lcr.read_state(zil)["decisions"][key] == st["decisions"][key]
    # מכשיר שני — כבר הוכרע
    with pytest.raises(cq.Conflict):
        cq.decide({"set": "zilberman", "item": "lesson", "id": b["id"], "answer": {"unclear": True}})
    # ביטול: המקום חוזר להיות פתוח, והתיקון חוזר למקומו
    cq.undo({"set": "zilberman", "item": "lesson", "undo": res["undo"]}, via="phone")
    assert lcr.read_state(zil)["decisions"].get(key) is None
    assert rcorr.corrections("zilberman", "lesson")[0]["ref_start"] == later
    log = decisions.read_log("zilberman", "lesson")
    assert [r["decision"] for r in log if r["action"] == "listen"] == ["listen", "listen-undo"]
    assert decisions.stacks(log)[0] == [] or all(r["action"] != "listen" for r in decisions.stacks(log)[0])


def test_keep_quiz_answers_rules():
    old = {"decisions": {"1": "א", "2": "ב"}, "refs": {"1": {"mid": "x"}}, "times": {"1": 5},
           "meta": {lcr.QUIZ: {"1": {"value": "א"}, "2": {"value": "ב"}}}}
    page = {"decisions": {"2": "ג"}, "meta": {"bulk": {}}}       # לא יודע על 1; שינה את 2
    out = lcr.keep_quiz_answers(old, page)
    assert out["decisions"] == {"1": "א", "2": "ג"} and out["refs"]["1"] == {"mid": "x"} and out["times"]["1"] == 5
    assert set(out["meta"][lcr.QUIZ]) == {"1"}                  # 2 — הדף קבע, הסימון ירד


def test_unsupported_set_returns_note():
    q = cq.build("plain-30", "all")
    assert q["items"] == [] and q["note"]


def test_our_text_alone_needs_two_strong_witnesses_and_none_agreeing():
    """09.12.2026: 'הטקסט שלנו לבד' — יש שני מקורות חזקים לפחות, ואף אחד מהם לא כתב כמו הטקסט המתוקן שלנו."""
    ours = "מאומן-ועוד-פייבל"
    rd = lambda *groups: [{"names": list(g)} for g in groups]                                  # noqa: E731
    assert cq.is_alone(rd([ours, "מאומן-שני"], ["מילאי", "גמיני-4-ניאון-בדף-לבד"]), ours) is True
    assert cq.is_alone(rd([ours], ["מילאי"], ["גמיני-4-ניאון-בדף-מתקן-שומע"]), ours) is True          # חלוקים ביניהם, ועדיין לא כמונו
    assert cq.is_alone(rd([ours, "מילאי"], ["גמיני-4-ניאון-בדף-לבד"]), ours) is False                 # מקור חזק אחד כמונו
    assert cq.is_alone(rd([ours], ["מילאי"]), ours) is False                                         # רק מקור חזק אחד במקום
    assert cq.is_alone(rd([ours], ["פורטל-גדול", "גוגל-גמיני-3-מהיר"]), ours) is False                # אין מקורות חזקים
    assert cq.is_alone(rd(["מילאי", "גמיני-4-ניאון-בדף-לבד"]), ours) is False                         # הטקסט שלנו לא במקום
    assert cq.is_alone(rd([ours], ["מילאי", "ניאון"]), None) is False


def test_random_sample_is_drawn_once_and_stays_fixed(zil, monkeypatch):
    """המדגם האקראי מוגרל פעם אחת מהמקומות שלא הוכרעו, נשמר בתיקייה, ולא משתנה בקריאה חוזרת."""
    folder = cq.listen_folder("zilberman", "lesson")
    path = os.path.join(folder, cq.SAMPLE_FILE)
    assert not os.path.exists(path) and cq.sample_ids(folder) == set()
    first = cq.make_sample("zilberman", "lesson", size=2)
    assert len(first["ids"]) == min(2, first["population"]) and all(i.startswith("s:") for i in first["ids"])
    assert cq.sample_ids(folder) == set(first["ids"])
    assert cq.make_sample("zilberman", "lesson", size=5) == first                                     # לא מוגרל מחדש
    items = cq.build("zilberman", "lesson")["items"]
    assert {q["id"] for q in items if q["sample"]} == set(first["ids"]) & {q["id"] for q in items}
    assert all("alone" in q for q in items)
