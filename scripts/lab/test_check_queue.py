# -*- coding: utf-8 -*-
"""בדיקות לתור הבדיקה (09.12.2026): הסדר לפי חשד (על נתונים מלאכותיים), ההכרעות הולכות למאגר הנכון,
"הראשון קובע" בין שני מכשירים, ביטול, ושמירה מדף שמיעה ישן לא מוחקת תשובה מהטלפון.

שום הכרעה אמיתית לא נכתבת: קובץ התיקונים בתיקייה זמנית, ותיקיית השמיעה של זילברמן מועתקת לתיקייה זמנית
(בלי ההקלטה). בסוף בודקים שהקבצים האמיתיים לא השתנו בכלל.
"""
from __future__ import annotations

import glob
import io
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
needs_zil = pytest.mark.skipif(not os.path.exists(os.path.join(REAL_ZIL, "השוואה.json")),
                               reason="אין את נתוני שיעור זילברמן במחשב הזה")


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
def zil(tmp_path, monkeypatch, real_data_guard):
    """תיקיית שמיעה של זילברמן בעותק זמני (בלי השמע), תיקונים בתיקייה זמנית, ויומן הלקחים מזויף.

    10.12.2026: "לא נגענו בהכרעות האמיתיות" נבדק בשומר real_data_guard (scripts/real_data_guard.py), שחוסם ורושם כל
    ניסיון כתיבה של הבדיקות לשם. קודם הושוותה טביעת אצבע של התיקיות האמיתיות לפני ואחרי — וזה נכשל לשווא כשהמשתמש
    שמר הכרעה או כלל בזמן שהבדיקה רצה."""
    copy = tmp_path / "zilberman"
    copy.mkdir()
    for path in glob.glob(os.path.join(REAL_ZIL, "*")):
        if os.path.isfile(path) and not path.endswith(".mp3") and not path.endswith(".bak"):
            shutil.copy(path, copy / os.path.basename(path))
    # הבדיקות מתחילות בלי כללי החלפה: כלל אמיתי שהמשתמש יצר בשיעור לא משפיע עליהן (09.12.2026)
    if os.path.exists(copy / cq.replace_rules.FILE):
        os.remove(copy / cq.replace_rules.FILE)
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
    assert not real_data_guard, f"נגענו בהכרעות האמיתיות! {real_data_guard}"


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
    if os.path.exists(path):                                                # בעותק הזמני בלבד: מתחילים בלי מדגם
        os.remove(path)
        cq._CACHE.clear()
    assert cq.sample_ids(folder) == set()
    first = cq.make_sample("zilberman", "lesson", size=2)
    assert len(first["ids"]) == min(2, first["population"]) and all(i.startswith("s:") for i in first["ids"])
    assert cq.sample_ids(folder) == set(first["ids"])
    assert cq.make_sample("zilberman", "lesson", size=5) == first                                     # לא מוגרל מחדש
    items = cq.build("zilberman", "lesson")["items"]
    assert {q["id"] for q in items if q["sample"]} == set(first["ids"]) & {q["id"] for q in items}
    assert all("alone" in q for q in items)


# ====================================================================== 09.12.2026: כללי החלפה ותיקון מילה בהקשר
def _rd(text, names, is_ref=False, fams=()):
    return {"text": text, "key": text, "count": len(names), "names": list(names), "families": list(fams), "external": len(fams),
            "is_ref": is_ref, "is_main": False}


def test_rules_resolve_places_and_merge_readings():
    """כלל "גדרה / גדירה הן קדירה": מקום שכל ההבדל בו הוא הצורה הזאת לא נשאל; במקום אחר הנוסחים מתאחדים."""
    rules = [{"id": "a", "from": ["גדרה", "גדירה"], "to": "קדירה", "prefixes": True}]
    items = [
        {"id": "s:1", "readings": [_rd("על הגדרה", ["א", "ב"]), _rd("על הקדירה,", ["ג"], fams=["מילאי"]), _rd("על הגדירה", ["ד"])],
         "place": "על הגדרה", "before": ["שמו", "גדרה"], "after": ["בגדירה", "חמה"]},
        {"id": "s:2", "readings": [_rd("גדרה רותחת", ["א"], is_ref=True), _rd("קדירה רותחת", ["ב"]), _rd("קדירה רוטטת", ["ג"])],
         "place": "גדרה רותחת", "before": [], "after": []},
        {"id": "s:3", "readings": [_rd("אמר", ["א"]), _rd("אומר", ["ב"])], "place": "אמר", "before": ["הגדרה"], "after": []},
    ]
    stats = {}
    out = cq.with_rules(items, rules, stats)
    assert [q["id"] for q in out] == ["s:2", "s:3"] and stats["rule"] == 1          # s:1 נפתר בכלל
    two = out[0]
    assert [r["text"] for r in two["readings"]] == ["קדירה רותחת", "קדירה רוטטת"]
    assert two["readings"][0]["names"] == ["א", "ב"] and two["readings"][0]["count"] == 2 and two["readings"][0]["is_ref"]
    assert two["place"] == "גדרה רותחת"                                   # המקום וההקשר נשארים כפי שכתובים בטקסט
    assert out[1]["before"] == ["הגדרה"] and [r["text"] for r in out[1]["readings"]] == ["אמר", "אומר"]
    assert cq.with_rules(items, [], {}) is items                                    # בלי כללים — אותו תור בדיוק


@needs_zil
def test_rule_on_real_copy_hides_places_and_removal_brings_them_back(zil):
    """על עותק זמני של זילברמן: כלל מוריד מקומות מהתור, ומחיקת הכלל מחזירה אותם. ההכרעות האמיתיות לא נוגעות."""
    before = cq.build("zilberman", "lesson")
    target = next(q for q in before["items"] if q["kind"] == "listen" and len(q["readings"]) == 2
                  and all(len((r["text"] or "").split()) == 1 for r in q["readings"]))
    wrong, right = target["readings"][1]["text"], target["readings"][0]["text"]
    trial = cq.add_rule({"set": "zilberman", "item": "lesson", "from": [wrong], "to": right, "dry_run": True})
    assert trial["dry_run"] and trial["resolved"] >= 1 and not os.path.exists(os.path.join(zil, cq.replace_rules.FILE))
    res = cq.add_rule({"set": "zilberman", "item": "lesson", "from": [wrong], "to": right, "id": "op-77"}, via="phone")
    assert res["saved"] and res["resolved"] >= 1 and res["rule"]["id"] == "op-77"
    after = cq.build("zilberman", "lesson")
    assert target["id"] not in {q["id"] for q in after["items"]} and after["total"] == before["total"] - res["resolved"]
    assert after["stats"]["rule"] == res["resolved"] and [r["id"] for r in after["rules"]] == ["op-77"]
    with pytest.raises(ValueError):
        cq.add_rule({"set": "zilberman", "item": "lesson", "from": ["שתי מילים"], "to": "אחת"})
    gone = cq.remove_rule({"set": "zilberman", "item": "lesson", "id": "op-77"})
    assert gone["saved"] and cq.build("zilberman", "lesson")["total"] == before["total"]
    with pytest.raises(ValueError):
        cq.remove_rule({"set": "zilberman", "item": "lesson", "id": "op-77"})


@needs_zil
def test_fix_a_context_word_becomes_a_reference_correction(zil):
    """תיקון של מילה מההקשר של שאלה נשמר כתיקון של הטקסט הנכון, אפשר לבטל אותו, ומילה שלא נמצאת נדחית."""
    q = cq.build("zilberman", "lesson")
    a = next(x for x in q["items"] if x["kind"] == "ref" and len(x["before"]) >= 3)
    old = a["before"][-2]                                                   # המילה השנייה לפני המקום המודגש
    body = {"set": "zilberman", "item": "lesson", "place": a["id"], "side": "before", "d": 2, "old": old,
            "new": "תיקוןלבדיקה", "old_key": a["old_key"]}
    assert cq.fix_word({**body, "dry_run": True})["index"] == a["ref_start"] - 2
    assert rcorr.corrections("zilberman", "lesson") == []                   # ניסיון יבש לא שומר
    res = cq.fix_word(body, via="phone")
    assert res["saved"] and res["kind"] == "word" and res["index"] == a["ref_start"] - 2
    corrs = rcorr.corrections("zilberman", "lesson")
    assert len(corrs) == 1 and corrs[0]["ref_start"] == a["ref_start"] - 2 and corrs[0]["decision"] == "word"
    assert "תיקון מילה בהקשר" in corrs[0]["source"]
    with pytest.raises(cq.Conflict):                                        # אותה מילה שוב — כבר תוקנה
        cq.fix_word(body, via="phone")
    with pytest.raises(cq.Conflict):                                        # מילה שלא כתובה שם
        cq.fix_word({**body, "d": 3, "old": "מילהשאיננה"}, via="phone")
    with pytest.raises(ValueError):
        cq.fix_word({**body, "side": "middle"})
    undone = cq.undo({"set": "zilberman", "item": "lesson", "undo": res["undo"]}, via="phone")
    assert undone.get("saved") is not False and rcorr.corrections("zilberman", "lesson") == []


@needs_zil
def test_fix_word_never_guesses_between_identical_neighbours_and_keeps_the_rest_of_another_question(zil):
    """ביקורת 09.12.2026: כשהמילה לא במקום המחושב ויש כמה מילים זהות בסביבה — דחייה, לא ניחוש.
    10.12.2026 (המשתמש: "למה לא יכול לתקן תוך כדי?"): מילה שהיא חלק משאלה אחרת בתור — התיקון נשמר, והשאלה האחרת
    נשארת בתור עם המילים שעוד שונות בין הנוסחים (קודם התיקון נדחה, כדי שהשאלה לא תרד מהתור בלי תשובה)."""
    q = cq.build("zilberman", "lesson")
    ref = cq.decisions.base_scorer("zilberman", "lesson").base_ref
    refs = [x for x in q["items"] if x["kind"] == "ref" and not x.get("partial") and not x.get("by_rule")]
    base = {"set": "zilberman", "item": "lesson", "side": "before", "new": "תיקוןלבדיקה"}
    twice = None
    for a in refs:
        for d in range(1, min(cq.CTX, a["ref_start"]) + 1):
            guess = a["ref_start"] - d
            window = [ref[j] for j in range(guess - 3, guess + 4) if 0 <= j < a["ref_start"] and j != guess]
            word = next((w for w in window if window.count(w) >= 2 and w != ref[guess]), None)
            if word:
                twice = (a, d, word)
                break
        if twice:
            break
    if twice:
        a, d, word = twice
        with pytest.raises(cq.Conflict):
            cq.fix_word({**base, "place": a["id"], "d": d, "old": word, "old_key": a["old_key"]}, via="phone")
    assert rcorr.corrections("zilberman", "lesson") == []                   # שום דבר לא נשמר
    # מילה בתוך שאלה אחרת של כמה מילים: מתקנים אותה מההקשר, והשאר נשאל
    wide = [x for x in refs if x["ref_end"] - x["ref_start"] > 1]
    near = next(((a, b, a["ref_start"] - j, j) for a in refs for b in wide for j in range(b["ref_start"], b["ref_end"])
                 if b is not a and 1 <= a["ref_start"] - j <= cq.CTX), None)
    if not near:
        pytest.skip("אין בעותק שאלה של כמה מילים ליד שאלה אחרת")
    a, b, d, j = near
    res = cq.fix_word({**base, "place": a["id"], "d": d, "old": ref[j], "old_key": a["old_key"]}, via="phone")
    assert res["saved"]                                                  # נשמר — לא נדחה
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    cq._CACHE.clear()
    after = cq.build("zilberman", "lesson")["items"]
    assert not any(x.get("ref_start") is not None and x["ref_start"] <= j < x["ref_end"] for x in after)   # המילה שתוקנה לא נשאלת


@needs_zil
def test_an_answer_on_a_question_whose_word_was_already_fixed_saves_only_the_rest(zil):
    """10.12.2026 (המשתמש: "לקבל את התיקון ולהראות אותו מיד... ואת השאר להשאיר כשאלה"): מילה מתוך שאלה של שתי מילים
    תוקנה מההקשר של שאלה אחרת. הטלפון מציג אותה מתוקנת בשאלה, והתשובה עליה נשמרת רק על המילים שנשארו.
    תשובה שסותרת את התיקון, או "לא ברור" — נדחות כמו קודם."""
    sc = decisions.base_scorer("zilberman", "lesson")
    q = next(x for x in cq.build("zilberman", "lesson")["items"]
             if x["kind"] == "ref" and x["ref_end"] - x["ref_start"] == 2 and not x.get("partial") and not x.get("by_rule"))
    a, b = q["ref_start"], q["ref_end"]
    rcorr.decide("zilberman", "lesson", rcorr.make_entry(b - 1, b, sc.base_show[b - 1], "מתוקנתמההקשר", "word", "בדיקה", certain=True))
    body = {"set": "zilberman", "item": "lesson", "id": q["id"], "old_key": q["old_key"]}
    with pytest.raises(cq.Conflict):                                           # סותרת את התיקון
        cq.decide({**body, "answer": {"typed": "ראשונהחדשה מילהאחרת"}}, via="phone")
    with pytest.raises(cq.Conflict):                                           # "לא ברור" על המקום כולו
        cq.decide({**body, "answer": {"unclear": True}}, via="phone")
    res = cq.decide({**body, "answer": {"typed": "ראשונהחדשה מתוקנתמההקשר"}}, via="phone")
    assert res["saved"] and res["undo"]["entry_id"]
    corrs = sorted(rcorr.corrections("zilberman", "lesson"), key=lambda c: c["ref_start"])
    assert [(c["ref_start"], c["ref_end"], c["new"]) for c in corrs] == [(a, b - 1, "ראשונהחדשה"), (b - 1, b, "מתוקנתמההקשר")]
    decisions.wait_idle("zilberman", "lesson", timeout=120)


@needs_zil
def test_a_context_word_inside_a_listen_place_is_saved_and_the_rest_of_the_place_is_still_asked(zil):
    """10.12.2026: בין 16:44 ל-16:55 נדחו 9 תיקונים מהטלפון ("שח", "תתאי", "המרשל"...) ב"המילה שייכת למקום אחר,
    שנשאל בנפרד" — מילת הקשר שנמצאת בתוך מקום שמיעה. עכשיו היא נשמרת: במקום פתוח שאר המילים נשאלות בנפרד,
    ובמקום שהוכרע התיקון החדש גובר. מילה שלא נמצאה במקומה המדויק עדיין נדחית (אי אפשר לדעת איזו התכוונת)."""
    sc = decisions.base_scorer("zilberman", "lesson")
    ref = sc.base_ref
    state = lcr.read_state(zil)
    spans = cq._spot_spans("zilberman", zil, state)
    open_spans = {sid: ab for sid, ab in spans.items() if (state.get("decisions") or {}).get(str(sid)) is None and ab[1] - ab[0] >= 2}
    found = None
    for q in cq.build("zilberman", "lesson")["items"]:
        if q["kind"] != "ref" or q.get("partial") or q.get("by_rule"):
            continue
        for d in range(1, cq.CTX + 1):
            j = q["ref_end"] + d - 1
            hit = next((sid for sid, (x, y) in open_spans.items() if x <= j < y), None)
            if hit is not None and j < len(ref):
                found = (q, d, j, hit)
                break
        if found:
            break
    if not found:
        pytest.skip("אין בעותק שאלה שמילת הקשר שלה בתוך מקום שמיעה פתוח")
    q, d, j, sid = found
    res = cq.fix_word({"set": "zilberman", "item": "lesson", "place": q["id"], "side": "after", "d": d, "old": sc.base_show[j],
                       "new": "מתוקנתבמקוםשמיעה", "old_key": q["old_key"]}, via="phone")
    assert res["saved"]
    corrs = [c for c in rcorr.corrections("zilberman", "lesson") if c["ref_start"] == j]
    assert len(corrs) == 1 and corrs[0]["new"] == "מתוקנתבמקוםשמיעה"
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    cq._CACHE.clear()
    after = cq.build("zilberman", "lesson")["items"]
    assert not any(x["kind"] == "listen" and x.get("spot_id") == sid for x in after)          # המקום כולו כבר לא נשאל
    x, y = spans[sid]
    assert any(x2.get("partial") == sid for x2 in after) or all(k == j for k in range(x, y))  # שאר המילים שלו — כן
    # מילה שלא נמצאה בדיוק במקומה, ושהמקום המחושב שלה בתוך מקום שמיעה — עדיין נדחית
    with pytest.raises(cq.Conflict):
        cq.fix_word({"set": "zilberman", "item": "lesson", "place": q["id"], "side": "after", "d": d, "old": "מילהשלאשם",
                     "new": "x", "old_key": q["old_key"]}, via="phone")


def test_a_question_with_one_decided_word_keeps_asking_the_other_words():
    """10.12.2026: שאלה של שתי מילים ששונות בין הנוסחים ("יוחנן הלכה" מול "יונתן הלכתא"), ומילה אחת ממנה תוקנה
    (למשל מתוך ההקשר של שאלה אחרת). קודם כל השאלה ירדה מהתור, והמילה השנייה לא נשאלה לעולם; עכשיו היא נשאלת לבד."""
    v = _versions()
    for k in ("gem3", "milai", "lovable"):
        v[k][3] = "הלכתא"
    sc, al, fams = _fake(REF, v, ROWS)
    stats = {"excluded": 0, "spelling": 0, "long": 0}
    before = cq._ref_items("daf-yomi", "x", sc, al, ROWS, fams, [], None, {}, dict(stats))
    assert any(x["ref_start"] <= 2 and 3 < x["ref_end"] for x in before)          # שאלה אחת על שתי המילים
    corr = {"id": "x", "ref_start": 2, "ref_end": 3, "old": "יוחנן", "new": "יונתן", "decision": "word"}
    after = cq._ref_items("daf-yomi", "x", sc, al, ROWS, fams, [corr], None, {}, stats)
    assert not any(x["ref_start"] <= 2 < x["ref_end"] for x in after)              # המילה שתוקנה — לא נשאלת
    assert any((x["ref_start"], x["ref_end"]) == (3, 4) for x in after)            # השנייה — נשאלת לבד


def test_rules_merge_ignores_a_lone_punctuation_mark_and_keeps_single_reading_places():
    """כמו בטלפון: סימן שעומד לבד לא מונע איחוד; ומקום עם נוסח אחד מלכתחילה לא נעלם בגלל כלל."""
    rule = {"id": "k", "from": ["גדרה"], "to": "קדירה", "prefixes": True}
    r = lambda text, name: {"text": text, "names": [name], "families": [], "count": 1}   # noqa: E731
    two = {"id": "s:1", "readings": [r("גדרה — רותחת", "המנוע"), r("קדירה רותחת", "מילאי")]}
    one = {"id": "s:2", "readings": [r("גדרה", "המנוע")]}
    stats: dict = {}
    out = cq.with_rules([two, one], [rule], stats)
    assert [x["id"] for x in out] == ["s:2"] and stats["rule"] == 1


@needs_zil
def test_rule_also_corrects_the_ruler_and_removal_restores_it(zil):
    """09.12.2026 (אושר): כלל החלפה מתקן גם את הסרגל — מקום פתוח שהכלל פותר נעשה ידוע, ומילה ידועה בצורה השגויה
    מוחלפת. מחיקת הכלל מחזירה את הסרגל בדיוק למה שהיה, וגרסת הסרגל עולה בכל שינוי."""
    from relisten_rerun import known_reference
    before_ref = known_reference(zil, ec.ZIL_UNTIL)
    before_version = ec.ref_version("zilberman", "lesson")
    q = cq.build("zilberman", "lesson")
    target = next(x for x in q["items"] if x["kind"] == "listen" and len(x["readings"]) == 2
                  and all(len((r["text"] or "").split()) == 1 for r in x["readings"]))
    wrong, right = target["readings"][1]["text"], target["readings"][0]["text"]
    cq.add_rule({"set": "zilberman", "item": "lesson", "from": [wrong], "to": right, "id": "op-88"})
    after_ref = known_reference(zil, ec.ZIL_UNTIL)
    assert len(after_ref) == len(before_ref)                                        # מספר המילים לא משתנה
    assert sum(k for _, k in after_ref) > sum(k for _, k in before_ref)             # המקום שנפתר נעשה ידוע
    s, e = target["ref_start"], target["ref_end"]
    from relisten_rerun import reference_words
    assert [w for w, _ in after_ref[s:e]] == reference_words(right) and all(k for _, k in after_ref[s:e])
    wrong_n = reference_words(wrong)[0]
    assert all(w != wrong_n for w, k in after_ref if k)                             # אין יותר מילה ידועה בצורה השגויה
    assert ec.ref_version("zilberman", "lesson") > before_version
    assert known_reference(zil, ec.ZIL_UNTIL, rules=[]) == before_ref               # בלי כללים: הסרגל המקורי
    cq.remove_rule({"set": "zilberman", "item": "lesson", "id": "op-88"})
    assert known_reference(zil, ec.ZIL_UNTIL) == before_ref
    assert ec.ref_version("zilberman", "lesson") > before_version + 1


@needs_zil
def test_listening_decides_typed_or_sure_words_beat_rules_engine_variant_does_not(zil):
    """10.12.2026, החלטת המשתמש ("שמיעה קובעת"): מילה שכתבת בעצמך בשמיעה (שאף מנוע לא כתב בשיעור), או מקום שסימנת
    "ודאי" — כלל החלפה לא נוגע בהם, לא בטקסט הנכון ולא בתמלול המלא. כשבחרת נוסח של מנוע כמו שהוא, הכלל עדיין מתקן
    את הכתיב (כך 12 מילים בזילברמן, כמו "היה צוללת" ← "היד סולדת", נשארות מתוקנות)."""
    from relisten_rerun import known_reference, reference_words
    data = json.load(io.open(os.path.join(zil, "השוואה.json"), encoding="utf-8"))
    spots = {sp["id"]: sp for sp in data["spots"]}
    q = cq.build("zilberman", "lesson")
    singles = [x for x in q["items"] if x["kind"] == "listen" and x.get("spot_id") in spots
               and len(spots[x["spot_id"]]["variants"]) >= 2
               and all(len(str(v["text"]).split()) == 1 for v in spots[x["spot_id"]]["variants"])]
    assert len(singles) >= 3
    a, b, c = singles[:3]
    d = next(x for x in q["items"] if x["kind"] == "listen" and x.get("spot_id") in spots and x not in (a, b, c))
    pick = lambda x: spots[x["spot_id"]]["variants"][-1]["text"]                    # noqa: E731
    say = lambda x, text, certain=False: cq.decide({"set": "zilberman", "item": "lesson", "id": x["id"],   # noqa: E731
                                                    "answer": {"text": text}, "certain": certain}, via="phone")
    say(a, pick(a))                                                 # נוסח של מנוע, בלי "ודאי"
    say(b, pick(b), certain=True)                                   # נוסח של מנוע, עם "ודאי"
    say(c, "מילהשכתבתי")                                            # מילה שכתבת בעצמך
    # מילה שכתבת, שמנוע כתב במקום אחר בשיעור (לא באף נוסח שהוצג במקום הזה): נרשמת עם התשובה ומוגנת (אחרי ביקורת:
    # ההגדרה "מילה שאף מנוע לא כתב בשיעור" לא הגנה בדיוק על הצורות שכללים מחליפים)
    shown_d = {w for r in d["readings"] for w in reference_words(r.get("text") or "")}
    other = next(w for sp in data["spots"] if sp["id"] != d["spot_id"] for v in sp["variants"]
                 for w in reference_words(str(v["text"])) if w not in shown_d and len(w) > 2)
    say(d, other)
    assert lcr.read_state(zil)["meta"][lcr.QUIZ][str(d["spot_id"])]["typed"] == [other]
    wa, wb = reference_words(pick(a))[0], reference_words(pick(b))[0]
    cq.add_rule({"set": "zilberman", "item": "lesson", "from": [wa, wb, "מילהשכתבתי", other], "to": "מתוקנתבכלל", "id": "op-typed"})
    spans = cq._spot_spans("zilberman", zil, lcr.read_state(zil))
    ref = known_reference(zil, ec.ZIL_UNTIL)
    at = {x["id"]: spans[x["spot_id"]][0] for x in (a, b, c, d)}
    assert ref[at[a["id"]]][0] == "מתוקנתבכלל"                      # נוסח של מנוע: הכלל מתקן
    assert ref[at[b["id"]]][0] == wb                                 # "ודאי": הכלל לא נוגע
    assert ref[at[c["id"]]][0] == "מילהשכתבתי"                      # מה שכתבת: הכלל לא נוגע
    assert ref[at[d["id"]]][0] == other                              # גם מילה שמנוע כתב במקום אחר
    # הכרעה ישנה, בלי רישום של מה שנכתב: לפי מילון השיעור — המילה של מנוע אינה מוגנת (כמו לפני השינוי)
    from relisten_rerun import known_reference_base
    legacy = json.loads(json.dumps(lcr.read_state(zil)))
    legacy["meta"][lcr.QUIZ][str(d["spot_id"])].pop("typed")
    flags: list = []
    known_reference_base(zil, ec.ZIL_UNTIL, saved=legacy, typed=flags)
    assert flags[at[d["id"]]] is False and flags[at[c["id"]]] is True
    # התמלול המלא (מה שהטלפון מציג) — אותו דבר
    decisions.wait_idle("zilberman", "lesson", timeout=120)          # הסרגל נבנה מחדש ברקע אחרי ההכרעות
    shown, pos = {}, 0
    for chunk in cq.full_text("zilberman", "lesson")["chunks"]:
        for u in chunk["u"]:
            shown[pos] = u if isinstance(u, str) else u[0]
            pos += 1 if isinstance(u, str) else u[4]
    assert shown[at[a["id"]]] == "מתוקנתבכלל" and shown[at[c["id"]]] == "מילהשכתבתי"
    assert reference_words(shown[at[b["id"]]]) == [wb]
    # בלי הכלל — הכול חוזר; ההכרעות עצמן לא השתנו
    cq.remove_rule({"set": "zilberman", "item": "lesson", "id": "op-typed"})
    ref = known_reference(zil, ec.ZIL_UNTIL)
    assert [ref[at[x["id"]]][0] for x in (a, b, c)] == [wa, wb, "מילהשכתבתי"]


def _shift_ruler(zil):
    """מזיז את הסרגל: מקום שמיעה שעוד לא הוכרע מוכרע בנוסח באורך אחר מהנוסח הראשי. מחזיר (הסוף שלו, ההזזה)."""
    q = cq.build("zilberman", "lesson")
    b = next(x for x in q["items"] if x["kind"] == "listen" and len({len(r["key"].split()) for r in x["readings"]}) > 1)
    main_len = len(next(r for r in b["readings"] if r["is_main"])["key"].split())
    pick = next(r for r in b["readings"] if len(r["key"].split()) != main_len)
    cq.decide({"set": "zilberman", "item": "lesson", "id": b["id"], "answer": {"text": pick["text"]}}, via="phone")
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    return b["ref_end"], len(pick["key"].split()) - main_len


@needs_zil
def test_recording_page_decision_on_a_shifted_ruler_is_refused(zil):
    """טז22 (10.12.2026): דף ההקלטה שולח עם ההחלטה את המילים שהכרטיס הציג. אם הסרגל זז מאז שהדף נטען, במספר
    הזה יש מילה אחרת — וההחלטה הייתה נשמרת עליה בשקט. עכשיו היא נדחית ושום דבר לא נכתב; עם המילים הנכונות — נשמרת."""
    sc0 = decisions.base_scorer("zilberman", "lesson")
    # בלי דחיות בטעות: בכל מקום בשיעור, המילה שהכרטיס מציג (כתיב התצוגה) היא בדיוק המילה של הסרגל
    to_words = ec._to_words(sc0)
    assert all(to_words(w) == [r] for w, r in zip(sc0.base_show, sc0.base_ref))
    end, delta = _shift_ruler(zil)
    assert delta != 0
    sc1 = decisions.base_scorer("zilberman", "lesson")
    pos = next(i for i in range(end + 10, len(sc0.base_ref) - 5)
               if sc0.base_ref[i] != sc1.base_ref[i] and sc0.base_known[i] and sc1.base_known[i])
    seen_then = sc0.base_show[pos]                                   # מה שהכרטיס הציג לפני ההזזה
    before = rcorr.corrections("zilberman", "lesson")
    body = {"decision": "word", "ref_start": pos, "ref_end": pos + 1, "new": "תיקוןשלי"}
    with pytest.raises(ValueError, match="זז"):
        decisions.decide("zilberman", "lesson", {**body, "seen": seen_then})
    assert rcorr.corrections("zilberman", "lesson") == before            # שום דבר לא נכתב
    res = decisions.decide("zilberman", "lesson", {**body, "seen": sc1.base_show[pos]})   # אחרי רענון: נשמר
    assert res["entry"]["old"] == sc1.base_show[pos]
    decisions.wait_idle("zilberman", "lesson", timeout=120)


@needs_zil
def test_undo_and_redo_after_the_ruler_moved_are_refused(zil):
    """טז23 (10.12.2026): ביטול / ביצוע שוב מחזירים תיקון כפי שנרשם ביומן. אם הסרגל זז בינתיים, התיקון היה חוזר
    למספר הישן — "לא תואם", או על מילה אחרת. עכשיו נדחה, והתיקונים לא משתנים. בלי תזוזה — עובד כרגיל."""
    sc0 = decisions.base_scorer("zilberman", "lesson")
    q = cq.build("zilberman", "lesson")
    first = min(x["ref_start"] for x in q["items"] if x["kind"] == "listen")
    pos = next(i for i in range(len(sc0.base_ref) - 1, first, -1) if sc0.base_known[i] and sc0.base_ref[i] != sc0.base_ref[i - 1])
    body = {"decision": "word", "ref_start": pos, "ref_end": pos + 1, "new": "תיקוןלביטול", "seen": sc0.base_show[pos]}
    decisions.decide("zilberman", "lesson", body)
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    decisions.undo("zilberman", "lesson")                             # בלי תזוזה: ביטול רגיל
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    assert rcorr.corrections("zilberman", "lesson") == []
    end, delta = _shift_ruler(zil)
    assert delta != 0 and end <= pos
    with pytest.raises(ValueError, match="זז"):
        decisions.redo("zilberman", "lesson")
    assert rcorr.corrections("zilberman", "lesson") == []                # לא חזר למספר הישן


@needs_zil
def test_queue_is_built_from_one_consistent_snapshot_even_if_the_ruler_moves_mid_build(zil, monkeypatch):
    """טז26 (10.12.2026): הכרעה בשמיעה נשמרה בדיוק באמצע בניית התור (הטלפון ענה בזמן שהסנכרון בנה). קודם הסרגל
    מהזיכרון התערבב עם תיקונים שכבר זזו, ויצאו 227 שאלות במקום 23, עם מילים שלא תואמות לסרגל. עכשיו הבנייה
    רואה שהנתונים השתנו ובונה שוב — כל שאלה תואמת לסרגל, והתור זהה לבנייה נקייה."""
    q0 = cq.build("zilberman", "lesson")                             # הסרגל נשמר בזיכרון
    target = next(x for x in q0["items"] if x["kind"] == "listen" and len({len(r["key"].split()) for r in x["readings"]}) > 1)
    main_len = len(next(r for r in target["readings"] if r["is_main"])["key"].split())
    pick = next(r for r in target["readings"] if len(r["key"].split()) != main_len)
    real, fired = ec._alignments, []

    def alignments_while_someone_answers(set_id, item_id, *a, **k):
        # היישור הישן מהזיכרון, ובדיוק אז נשמרת הכרעה (מחוץ לנעילה — כמו הטלפון שעונה דרך השרת בזמן הבנייה)
        got = real(set_id, item_id, *a, **k)
        if not fired:
            fired.append(1)
            cq.decide({"set": "zilberman", "item": "lesson", "id": target["id"], "answer": {"text": pick["text"]}}, via="phone")
        return got

    monkeypatch.setattr(ec, "_alignments", alignments_while_someone_answers)
    cq._CACHE.clear()
    mixed = cq.build("zilberman", "lesson")
    monkeypatch.setattr(ec, "_alignments", real)
    assert fired
    ruler = ec.Scorer("zilberman", "lesson").base_ref
    for q in mixed["items"]:
        if q["kind"] == "ref":
            assert " ".join(ruler[q["ref_start"]:q["ref_end"]]) == q["old_key"], q["id"]
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    cq._CACHE.clear()
    clean = cq.build("zilberman", "lesson")
    assert sorted(q["id"] for q in mixed["items"]) == sorted(q["id"] for q in clean["items"])
    assert not mixed.get("unstable")


@needs_zil
def test_a_decision_that_lost_its_place_is_counted_apart_and_not_as_decided(zil):
    """טז26 חלק ב (10.12.2026): תיקון שלא חל (המילים שלו כבר לא במקום) נספר כ"איבד את מקומו", ולא כמקום שהוכרע.
    המקום עצמו לא משתחרר לשאלה, כדי שרשת הביטחון תוכל להחזיר את ההכרעה של המשתמש למקומה."""
    q0 = cq.build("zilberman", "lesson")
    target = next(x for x in q0["items"] if x["kind"] == "ref" and not x.get("partial") and not x.get("by_rule"))
    excluded = q0["stats"]["excluded"]
    assert q0.get("stale") == 0
    rcorr.decide("zilberman", "lesson", rcorr.make_entry(target["ref_start"], target["ref_end"], "מילהשלאכתובהכאן", "משהו",
                                                         "word", "בדיקה"))
    assert any(c.get("stale") for c in decisions.fast_view(decisions.base_scorer("zilberman", "lesson"), "zilberman", "lesson")["corrections"])
    cq._CACHE.clear()
    q1 = cq.build("zilberman", "lesson")
    assert not any(x["id"] == target["id"] for x in q1["items"])
    assert q1["stats"]["stale"] == 1 and q1["stale"] == 1 and q1["stats"]["excluded"] == excluded


def test_answer_after_a_shift_lands_on_the_shown_place_not_on_a_twin_word():
    """טז42 מקרה ב (10.12.2026): אחרי שהסרגל התקצר, במספר הישן של השאלה יושבת במקרה אותה מילה ("לשער" השנייה).
    בלי ההקשר — התשובה הייתה חלה עליה בשקט. עם ההקשר שהוצג — המקום הנכון נמצא; כשההקשר לא נמצא — לא מוחלים."""
    ruler = "בו חלל מגוב המטע מהשולחון יצטרך לשער נגד כל הכיסוי אם צריך לשער כנגד כל הכיסוי".split()
    assert ruler[6] == ruler[12] == "לשער"
    shown = {"before": ["מהשולחון", "יצטרך"], "after": ["נגד", "כל"]}
    assert cq._relocate(ruler, 12, 13, "לשער") == (12, 13)                  # בלי הקשר: כמו קודם (המילה הלא נכונה)
    assert cq._relocate(ruler, 12, 13, "לשער", shown) == (6, 7)              # עם ההקשר: המקום שהמשתמש שמע
    assert cq._relocate(ruler, 6, 7, "לשער", shown) == (6, 7)                # לא זז: נשאר
    with pytest.raises(cq.Conflict):
        cq._relocate(ruler, 12, 13, "לשער", {"before": ["אין", "כזה"], "after": []})
    assert cq._relocate(ruler, 0, 1, "בו", {"before": ["משהו", "שלפני"], "after": ["חלל"]}) == (0, 1)   # בקצה הטקסט


def test_context_words_changed_by_a_listening_decision_do_not_count_as_a_move():
    """ביקורת 10.12.2026: שאלה צמודה למקום שמיעה. בטלפון עונים קודם על מקום השמיעה (בנוסח אחר), ואז על השאלה הצמודה —
    ההקשר שנשלח עם התשובה השנייה עוד מכיל את המילים הישנות של מקום השמיעה. זו לא תזוזה: התשובה חלה במקום."""
    shown = {"before": ["אלף", "בית"], "after": []}
    same_len = "אלף דלת גימל הא וו".split()                         # "בית" הוכרעה בשמיעה ל"דלת" (מקום 1)
    with pytest.raises(cq.Conflict):
        cq._relocate(same_len, 2, 3, "גימל", shown)                   # בלי לדעת על ההכרעה — נדחה
    assert cq._relocate(same_len, 2, 3, "גימל", shown, {1}) == (2, 3)
    longer = "אלף דלת זין גימל הא וו".split()                        # "בית" הוכרעה ל"דלת זין" (מקומות 1–2)
    assert cq._relocate(longer, 2, 3, "גימל", shown, {1, 2}) == (3, 4)
    twin = "אלף בית גימל הא גימל וו".split()                          # מילה זהה במקום אחר, הקשר אחר: עדיין לא חלה עליה
    with pytest.raises(cq.Conflict):
        cq._relocate(twin, 4, 5, "גימל", {"before": ["דלת", "זין"], "after": []}, {1})


def test_the_original_place_is_not_silently_swapped_for_an_identical_word_elsewhere():
    """ביקורת 10.12.2026: הסרגל לא זז, אבל מילת הקשר לפני השאלה הוכרעה בשמיעה ("בן" ← "בר"). מופע אחר של "יומו" מתאים
    "במלואו" להקשר שהוצג — אסור להעביר אליו את התשובה בשקט. דוחים (והמשתמש יישאל שוב), ולא שומרים על המילה הלא נכונה."""
    ruler = "הכיסוי היה לא בר יומו אם הכיסוי היה לא בן יומו אם הכיסוי".split()
    shown = {"before": ["לא", "בן"], "after": ["אם", "הכיסוי"]}
    with pytest.raises(cq.Conflict):
        cq._relocate(ruler, 4, 5, "יומו", shown, {3})
    # בלי המופע השני — המקום המקורי נשאר (ההכרעה בשמיעה היא שהזיזה את ההקשר)
    alone = "הכיסוי היה לא בר יומו אם הכיסוי היה לא בן מחר אם הכיסוי".split()
    assert cq._relocate(alone, 4, 5, "יומו", shown, {3}) == (4, 5)


def test_an_exact_context_match_wins_over_look_alikes_next_to_heard_places():
    """10.12.2026, 17:55 — תשובה אמיתית שאבדה: "יומו" שבע פעמים באותו אזור, הסרגל זז בשתי מילים, וליד המופעים האחרים
    מקומות שהוכרעו בשמיעה. ההתעלמות ממילים שהוכרעו גרמה לכמה מופעים להיראות מתאימים — והתשובה נדחתה. התאמה מלאה
    של ההקשר קודמת: המופע שלפניו "לא בן" ואחריו "אם הכיסוי" הוא היחיד."""
    ruler = "הכיסוי היה לא בן יומו אם הכיסוי היה לא בן יומו והקדירה הייתה בן יומו הקדירה".split()
    shown = {"before": ["לא", "בן"], "after": ["אם", "הכיסוי"]}
    heard = {3} | set(range(9, 16))                                   # "בן" (מקום שמיעה), וכל המקום הארוך שאחריו
    assert ruler[4] == ruler[10] == ruler[14] == "יומו"
    assert cq._relocate(ruler, 6, 7, "יומו", shown, heard) == (4, 5)   # השאלה הוצגה כשהמילה הייתה במקום 6
    assert cq._relocate(ruler, 4, 5, "יומו", shown, heard) == (4, 5)
    # בלי התאמה מלאה, ושני מופעים שמתאימים רק בהתעלמות — לא מנחשים
    with pytest.raises(cq.Conflict):
        cq._relocate(ruler, 6, 7, "יומו", {"before": ["משהו", "אחר"], "after": []}, set(range(0, 16)))


@needs_zil
def test_the_shown_context_reaches_the_relocation_and_a_wrong_one_is_refused(zil):
    """טז42: ההקשר שנשלח עם התשובה (מהדף במחשב, או מהשורה בענן) עובר ניקוי ומגיע לאיתור המקום."""
    q = next(x for x in cq.build("zilberman", "lesson")["items"] if x["kind"] == "ref" and x.get("before") and x.get("after"))
    body = {"set": "zilberman", "item": "lesson", "id": q["id"], "answer": {"text": q["place"]}, "old_key": q["old_key"], "dry_run": True}
    assert cq.decide({**body, "ctx": {"before": q["before"][-2:], "after": q["after"][:2]}})["dry_run"]
    with pytest.raises(cq.Conflict):
        cq.decide({**body, "ctx": {"before": ["מילהשלאשם", "בכלל"], "after": []}})
    assert cq.decide(body)["dry_run"]                                        # בלי הקשר (גרסה ישנה): כמו קודם
    item = {"set_id": "zilberman", "item_id": "lesson", "place_key": q["id"], "old_key": q["old_key"],
            "context_before": q["before"], "context_after": q["after"]}
    sent = crs_answer = __import__("cloud_review_sync").answer_to_request({"id": "b" * 8, "kind": "pick", "chosen_text": q["place"],
                                                                           "old_key": q["old_key"]}, item)[1]
    assert sent["ctx"] == {"before": q["before"][-2:], "after": q["after"][:2]} and crs_answer is sent


@needs_zil
def test_a_place_decided_as_nothing_said_blocks_its_neighbours(zil):
    """טז42 מקרה א: מקום שמיעה שהוכרע "לא נאמר כלום" תופס אפס מילים בסרגל. קודם המילה שנמחקה נשאלה שוב דרך המילה
    השכנה ("מקופל, אז" מול "מקופל,"), ובחירה בנוסח המוביל הייתה מחזירה אותה. עכשיו השכנות לא נשאלות."""
    state = lcr.read_state(zil)
    spans = cq._spot_spans("zilberman", zil, state)
    empty = [a for sid, (a, b) in spans.items() if a == b and (state.get("decisions") or {}).get(str(sid)) not in (None, "unclear")]
    assert empty                                                     # בשיעור יש מקום כזה (49)
    for q in cq.build("zilberman", "lesson")["items"]:
        if q["kind"] == "ref" and q.get("ref_start") is not None:
            assert not any(q["ref_start"] <= a <= q["ref_end"] for a in empty), q["id"]


@needs_zil
def test_a_listen_question_without_a_place_on_the_ruler_has_no_ruler_numbers(zil, monkeypatch):
    """טז42 מקרה ג: שאלת שמיעה שאין לה מקום בסרגל קיבלה מספרים של הנוסח הראשי — מערכת מספור אחרת."""
    monkeypatch.setattr(cq, "_spot_spans", lambda *a, **k: {})
    cq._CACHE.clear()
    listen = [q for q in cq.build("zilberman", "lesson")["items"] if q["kind"] == "listen"]
    assert listen and all(q["ref_start"] is None and q["ref_end"] is None for q in listen)


@needs_zil
def test_line_view_word_marks_reach_the_ruler_on_the_computer(zil):
    """יח8 (10.12.2026): תיקון או "ודאי" על מילה שכל המנועים כתבו זהה, מתצוגת "שורה מול שורה" בדף השמיעה, נכנסו עד
    היום רק לטקסט הסופי של הדף — לא לטקסט הנכון במחשב, לציונים ולטלפון. עכשיו גם לשם, על אותה מילה בדיוק."""
    from relisten_rerun import known_reference, known_reference_base, reference_words
    data = json.load(io.open(os.path.join(zil, "השוואה.json"), encoding="utf-8"))
    state = lcr.read_state(zil)
    inside = {k for sp in data["spots"] for k in range(sp["base"][0], sp["base"][1])}
    b = next(i for i in range(len(data["base_words"]) // 2, len(data["base_words"]))
             if i not in inside and len(reference_words(data["base_words"][i])) == 1 and len(reference_words(data["base_words"][i])[0]) > 2)
    word = reference_words(data["base_words"][b])[0]

    def ruler(mark, with_typed=False):
        st = json.loads(json.dumps(state))
        st.setdefault("meta", {})["words"] = {str(b): mark} if mark else {}
        flags: list = []
        got = known_reference_base(zil, ec.ZIL_UNTIL, saved=st, typed=flags)
        return ([w for w, _ in got], flags) if with_typed else [w for w, _ in got]

    plain, plain_flags = ruler(None, True)
    fixed = ruler({"v": "fix", "word": data["base_words"][b], "fix": "מילהשתוקנה"})
    diff = [k for k, (x, y) in enumerate(zip(plain, fixed)) if x != y]
    assert len(fixed) == len(plain) and len(diff) == 1 and plain[diff[0]] == word and fixed[diff[0]] == "מילהשתוקנה"
    p = diff[0]
    gone = ruler({"v": "fix", "word": data["base_words"][b], "fix": ""})                  # מחיקה
    assert len(gone) == len(plain) - 1 and gone[:p] == plain[:p] and gone[p:] == plain[p + 1:]
    two = ruler({"v": "fix", "word": data["base_words"][b], "fix": "שתי מילים"})
    assert len(two) == len(plain) + 1 and two[p:p + 2] == ["שתי", "מילים"]
    sure, sure_flags = ruler({"v": "sure", "word": data["base_words"][b]}, True)
    assert sure == plain and sure_flags[p] and not plain_flags[p]
    assert ruler({"v": "fix", "word": "מילהאחרת", "fix": "x"}) == plain                  # הטקסט השתנה מאז הסימון — לא חל
    assert ruler({"v": "yes", "word": data["base_words"][b]}) == plain == ruler({"v": "no", "word": data["base_words"][b]})
    st = json.loads(json.dumps(state))
    st.setdefault("meta", {})["words"] = {str(b): {"v": "fix", "word": data["base_words"][b], "fix": "שתי מילים"}}
    words_t, times_t = known_reference_base(zil, ec.ZIL_UNTIL, saved=st, with_times=True)
    assert len(words_t) == len(times_t)
    # "ודאי" על המילה מגן עליה מכלל ודאי — בטקסט הנכון, כמו בטקסט הסופי של הדף
    st = json.loads(json.dumps(state))
    st.setdefault("meta", {})["words"] = {str(b): {"v": "sure", "word": data["base_words"][b]}}
    json.dump(st, io.open(os.path.join(zil, "החלטות-שמורות.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rule = [{"id": "t", "from": [word], "to": "אחרת", "prefixes": False}]
    assert [w for w, _ in known_reference(zil, ec.ZIL_UNTIL, corrections=[], rules=rule)][p] == word


@needs_zil
def test_open_place_that_left_the_queue_is_fixed_and_confirmed_word_by_word(zil, monkeypatch):
    """09.12.2026 — נמצא בשיעור האמיתי: מקום שמיעה פתוח שתוקנה בו מילה אחת יוצא מהתור, ושאר המילים שלו נשארות
    "לא הוכרעו" בלי דרך לסיים. מהטקסט המלא מתקנים או מאשרים כל מילה שלו; המילים נעשות ידועות. מקום פתוח שעוד בתור
    לא מתקנים מילה מילה (עונים עליו כמקום שלם)."""
    # המסלול הישן (מילים בודדות "w:"), כשהתיקון "מקום שתוקן בחלקו חוזר לתור" כבוי. כשהוא דלוק — ראו
    # test_a_partly_fixed_place_keeps_asking_about_the_words_that_are_left.
    monkeypatch.setattr(cq, "PARTIAL_PLACES", False)
    state = lcr.read_state(zil)
    spans = cq._spot_spans("zilberman", zil, state)
    sid, (a, b) = next((sid, ab) for sid, ab in sorted(spans.items(), key=lambda x: x[1])
                       if (state.get("decisions") or {}).get(str(sid)) is None and ab[1] - ab[0] >= 3)
    sc = decisions.base_scorer("zilberman", "lesson")
    base = {"set": "zilberman", "item": "lesson"}
    word = lambda i: {**base, "s": i, "e": i + 1, "old": sc.base_show[i]}          # noqa: E731
    with pytest.raises(cq.Conflict):                                               # עוד בתור: לא מכאן
        cq.fix_at({**word(a), "new": "משהואחר"})
    assert f"s:{sid}" in {q["id"] for q in cq.build("zilberman", "lesson")["items"]}
    # תיקון של מילה בתוכו, כמו שנעשה במחשב ב-08.12 ("תיקון מילה בכרטיס"): המקום יוצא מהתור
    decisions.decide("zilberman", "lesson", {"decision": "word", "ref_start": a + 1, "ref_end": a + 2, "new": "תוקנהבמחשב", "certain": False})
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    assert f"s:{sid}" not in {q["id"] for q in cq.build("zilberman", "lesson")["items"]}
    units, pos, mine = [u for c in cq.full_text("zilberman", "lesson")["chunks"] for u in c["u"]], 0, {}
    for u in units:
        if a <= pos < b:
            mine[pos] = u
        pos += 1 if isinstance(u, str) else u[4]
    assert mine[a][2:4] == ["o", f"w:{sid}"] and mine[a + 1][2] == "f" and mine[a + 2][2:4] == ["o", f"w:{sid}"]
    def known_now():                                                               # כמה מילים נספרות בציון של המנועים
        fresh = ec.Scorer("zilberman", "lesson")
        own = [c for c in rcorr.corrections("zilberman", "lesson") if c.get("spot") is None]
        return sum(rcorr.apply(fresh.base_ref, fresh.base_known, own, ec._to_words(fresh))["known"])
    known_before = known_now()
    # תיקון של מילה פתוחה, ואישור של מילה פתוחה
    assert cq.fix_at({**word(a), "new": "תוקנהמהטלפון"}, via="phone")["saved"]
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    with pytest.raises(ValueError):                                                # בלי "אישור": אותה מילה אינה תיקון
        cq.fix_at({**word(a + 2), "new": sc.base_show[a + 2]})
    res = cq.fix_at({**word(a + 2), "new": sc.base_show[a + 2], "confirm": True}, via="phone")
    assert res["saved"]
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    corrs = {c["ref_start"]: c for c in rcorr.corrections("zilberman", "lesson")}
    assert corrs[a]["new"] == "תוקנהמהטלפון" and corrs[a + 2]["confirmed"] and "אושר מתוך הטקסט המלא" in corrs[a + 2]["source"]
    assert known_now() == known_before + 2                                         # שתי המילים נעשו ידועות
    after = {}
    pos = 0
    for u in [u for c in cq.full_text("zilberman", "lesson")["chunks"] for u in c["u"]]:
        if a <= pos < a + 3:
            after[pos] = u
        pos += 1 if isinstance(u, str) else u[4]
    assert [after[a][2], after[a + 1][2], after[a + 2][2]] == ["f", "f", "c"]
    with pytest.raises(ValueError):                                                # אישור שני על אותה מילה
        cq.fix_at({**word(a + 2), "new": sc.base_show[a + 2], "confirm": True})


@needs_zil
def test_rule_is_edited_in_place_and_an_unsure_rule_only_asks(zil):
    """09.12.2026 — המשתמש: "יהיה גם עריכה, הוספה, מחיקה... ואני אומר: ודאי, או אחוזים גבוהים". עריכה שומרת על המזהה
    ומחשבת מחדש את הטקסט הנכון. כלל של "אחוזים גבוהים" לא משנה את הטקסט הנכון ולא סוגר מקומות: הוא פותח שאלה קלה
    בכל מקום שהוא מציע בו מילה אחרת, והטקסט המלא מסמן את המקום."""
    from relisten_rerun import known_reference
    before_ref = known_reference(zil, ec.ZIL_UNTIL)
    sc = decisions.base_scorer("zilberman", "lesson")
    base = {"set": "zilberman", "item": "lesson"}
    q0 = cq.build("zilberman", "lesson")
    asked = set()
    for x in q0["items"]:
        if x.get("ref_start") is not None:
            asked.update(range(x["ref_start"], x["ref_end"]))
    spans = cq._spot_spans("zilberman", zil, lcr.read_state(zil))
    in_spot = {k for a0, b0 in spans.values() for k in range(a0, b0)}
    # מילה ידועה, ארוכה, שמופיעה פעם אחת, לא במקום שמיעה ולא בשאלה קיימת
    count = {}
    for w in sc.base_ref:
        count[w] = count.get(w, 0) + 1
    i = next(k for k, w in enumerate(sc.base_ref) if sc.base_known[k] and count[w] == 1 and len(w) >= 5 and k not in in_spot
             and k not in asked and k > 20 and w == cq.replace_rules.core(sc.base_show[k]) and w[0] not in cq.replace_rules.PREFIX_LETTERS)
    word = sc.base_ref[i]
    assert cq.real_words("zilberman", "lesson", [word, "מילהשאיןבשיעור"]) == [word]
    # כלל ודאי: המילה מוחלפת בטקסט הנכון
    cq.add_rule({**base, "from": [word], "to": "מוחלפתודאי", "id": "e1", "asis": True, "sure": True})
    assert known_reference(zil, ec.ZIL_UNTIL)[i][0] == "מוחלפתודאי"
    # עריכה: יעד אחר, באותו מזהה
    out = cq.edit_rule({**base, "id": "e1", "from": [word], "to": "מוחלפתאחרת"})
    assert out["saved"] and out["rule"]["id"] == "e1" and out["rule"]["edits"] == 1
    assert known_reference(zil, ec.ZIL_UNTIL)[i][0] == "מוחלפתאחרת"
    assert [(r["id"], r["to"]) for r in cq.build("zilberman", "lesson")["rules"]] == [("e1", "מוחלפתאחרת")]
    # עריכה: תנאי שאינו מתקיים — הכלל כבר לא תופס; תנאי שמתקיים ("רק לפני" המילה הבאה) — תופס
    cq.edit_rule({**base, "id": "e1", "from": [word], "to": "מוחלפתאחרת", "after": ["מילהשאיןבשיעור"]})
    assert known_reference(zil, ec.ZIL_UNTIL) == before_ref
    cq.edit_rule({**base, "id": "e1", "from": [word], "to": "מוחלפתאחרת", "next": [sc.base_show[i + 1]]})
    assert known_reference(zil, ec.ZIL_UNTIL)[i][0] == "מוחלפתאחרת"
    # "אחוזים גבוהים": הטקסט הנכון חוזר למקור, ונפתחת שאלה קלה במקום הזה, עם ההצעה של הכלל
    version = ec.ref_version("zilberman", "lesson")
    cq.edit_rule({**base, "id": "e1", "from": [word], "to": "מוחלפתאחרת", "sure": False})
    assert known_reference(zil, ec.ZIL_UNTIL) == before_ref
    assert ec.ref_version("zilberman", "lesson") > version
    q = cq.build("zilberman", "lesson")
    hit = next(x for x in q["items"] if x["id"] == f"r:{i}-{i + 1}")
    hint = sc.base_show[i].replace(word, "מוחלפתאחרת")                             # הפיסוק שצמוד למילה נשמר
    assert hit["tier"] == "c" and hit["suggest"] == hint and hit["place"] == sc.base_show[i]
    assert {r["text"] for r in hit["readings"]} >= {hint} and any(r["is_ref"] for r in hit["readings"])
    assert q["total"] == q0["total"] + 1                                           # שום מקום לא נסגר, ואחד נפתח
    units, pos, mine = [u for c in cq.full_text("zilberman", "lesson")["chunks"] for u in c["u"]], 0, None
    for u in units:
        if pos == i:
            mine = u
        pos += 1 if isinstance(u, str) else u[4]
    assert mine == [sc.base_show[i], sc.base_show[i], "s", hint, 1]
    # "לא כאן": אישור של המילה כמו שהיא — הכלל לא מציע שם שוב
    cq.fix_at({**base, "s": i, "e": i + 1, "old": sc.base_show[i], "new": sc.base_show[i], "confirm": True}, via="phone")
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    assert f"r:{i}-{i + 1}" not in {x["id"] for x in cq.build("zilberman", "lesson")["items"]}
    with pytest.raises(ValueError):
        cq.edit_rule({**base, "id": "אין-כזה", "from": ["א"], "to": "ב"})


def test_readings_of_a_leftover_run_are_aligned_to_the_fixed_place():
    """ממצא הביקורת מ-09.12: למילה "גם" שאחרי "הרב קביעי" (שכבר תוקן ל"הרע"ק איגר") הוצע הנוסח "איגר" של מנוע שכתב
    "הרב עקיבא איגר", ובחירה בו הייתה כותבת "איגר איגר". הנוסח של כל מנוע מיושר מול הטקסט המתוקן של המקום."""
    words = lambda t: t.split()                                                    # noqa: E731
    ref = "אז הרב קביעי גם מאוד".split()                                            # המקום: מילים 1 עד 4
    applied = [{"ref_start": 1, "ref_end": 3, "new": "הרעק איגר", "spot": None}]
    target = cq._fixed_place(ref, 1, 4, applied, words)
    assert target == [("הרעק", None), ("איגר", None), ("גם", 3)]

    def cand(text, lo, hi):
        w = text.split()
        return ("מנוע", w, w, lo, hi)
    # מנוע שכתב "אז הרב עקיבא איגר מאוד" (בלי "גם"): מול הרצף "גם" הוא לא כתב כלום
    eng = cand("אז הרב עקיבא איגר מאוד", [0, 1, 2, 3, 4], [1, 2, 3, 4, 5])
    assert cq._reading_in_place(eng, 1, 4, 3, 4, target) == ("", "")
    assert cq._reading(eng, 3, 4) == ("איגר", "איגר")                              # החיתוך הישן: המילה של השכן
    # מנוע שכתב כמו הטקסט המתוקן, ומנוע שכתב מילה אחרת במקום "גם"
    assert cq._reading_in_place(cand("אז הרעק איגר גם מאוד", [0, 1, 2, 3, 4], [1, 2, 3, 4, 5]), 1, 4, 3, 4, target) == ("גם", "גם")
    assert cq._reading_in_place(cand("אז הרעק איגר עוד מאוד", [0, 1, 2, 3, 4], [1, 2, 3, 4, 5]), 1, 4, 3, 4, target) == ("עוד", "עוד")
    # תיקון אושר כמו שהוא: המילים המקוריות נשארות ביעד
    assert cq._fixed_place(ref, 1, 4, [{"ref_start": 1, "ref_end": 2, "new": "הרב", "confirmed": True, "spot": None}], words)[0] == ("הרב", None)


def test_context_shows_a_multi_word_fix_as_it_is_written_now():
    """ממצא הביקורת מ-09.12: ההקשר של שאלה הציג את המילים הישנות של תיקון יד כשהתיקון היה של כמה מילים."""
    words = lambda t: t.split()                                                    # noqa: E731
    corrs = [{"id": "c1", "ref_start": 2, "ref_end": 4, "old": "הרב קביעי", "new": "הרעק איגר", "spot": None},
             {"id": "c2", "ref_start": 6, "ref_end": 7, "old": "בזה", "new": "בזה", "confirmed": True, "spot": None}]
    fx = cq.ctx_fixes(corrs, 4, 5, ["נבילה", "אז", "הרב", "קביעי"], ["מאוד", "בזה", "על"], words)
    assert fx == [{"side": "before", "d": 2, "old": "הרב", "new": "הרעק איגר", "id": "c1", "keep": False},
                  {"side": "before", "d": 1, "old": "קביעי", "new": "", "id": "c1", "keep": False},
                  {"side": "after", "d": 2, "old": "בזה", "new": "בזה", "id": "c2", "keep": True}]


def test_a_moved_place_is_found_only_when_there_is_one_candidate():
    """ממצא הביקורת מ-09.12: כשהטקסט זז, תשובה על מקום של מילה אחת נרשמה על המופע הקרוב של אותה מילה — גם כשיש כמה.
    עכשיו מקום של מילה אחת מועבר רק כשיש בסביבה מופע אחד; אחרת התשובה לא מוחלת, והשאלה תוצג שוב."""
    ref = "א ב יומו ג ד יומו ה ו ז".split()
    assert cq._relocate(ref, 2, 3, "יומו") == (2, 3)                               # לא זז
    with pytest.raises(cq.Conflict):
        cq._relocate(ref, 3, 4, "יומו")                                            # זז, ויש שני מופעים בסביבה
    assert cq._relocate("א ב ג יומו ד".split(), 2, 3, "יומו") == (3, 4)             # זז, ויש רק אחד
    assert cq._relocate(ref, 4, 6, "ד יומו") == (4, 6) and cq._relocate(ref, 3, 5, "ד יומו") == (4, 6)       # כמה מילים, מועמד אחד
    with pytest.raises(cq.Conflict):                                               # כמה מילים ושני מועמדים: גם כאן לא מנחשים
        cq._relocate("א ד יומו ב ג ד יומו ה".split(), 3, 5, "ד יומו")
    with pytest.raises(cq.Conflict):
        cq._relocate(ref, 3, 4, "איננה")


@needs_zil
def test_review_findings_in_the_queue_and_the_full_text(zil):
    """ממצאי הביקורת מ-09.12 (תור ותמלול מלא): מקום פתוח שכלל ודאי פתר אינו מוצג כפתוח; מילה שהוכרעה בשמיעה וכלל ודאי
    מחליף מוצגת כמו בטקסט הנכון; כלל "אחוזים גבוהים" לא שואל על מילה בתוך מקום שמיעה שהוכרע; שאלות של כלל הן קלות,
    אחרונות בתור, לא "לבד" ומוגבלות במספר; ו"מילה אמיתית" נקבעת לפי הטקסט הנכון הסופי."""
    from relisten_rerun import known_reference
    base = {"set": "zilberman", "item": "lesson"}
    state = lcr.read_state(zil)
    spans = cq._spot_spans("zilberman", zil, state)
    sc = decisions.base_scorer("zilberman", "lesson")
    units_at = lambda: {p: u for p, u in _positions(cq.full_text("zilberman", "lesson"))}      # noqa: E731

    # --- מקום פתוח של מילה אחת עם שני נוסחים: כלל ודאי פותר אותו
    q0 = cq.build("zilberman", "lesson")
    target = next(x for x in q0["items"] if x["kind"] == "listen" and len(x["readings"]) == 2
                  and all(len((r["text"] or "").split()) == 1 for r in x["readings"]))
    sid = int(target["id"].split(":")[1])
    a0, b0 = spans[sid]
    assert units_at()[a0][2:4] == ["o", f"s:{sid}"]
    open_before = cq.full_text("zilberman", "lesson")["counts"]["open"]
    wrong, right = target["readings"][1]["text"], target["readings"][0]["text"]
    cq.add_rule({**base, "from": [wrong], "to": right, "id": "q4", "asis": True})
    text = cq.full_text("zilberman", "lesson")
    unit = dict(_positions(text))[a0]
    assert isinstance(unit, str) or unit[2] in ("r", "")                           # כבר לא "פתוח"
    assert text["counts"]["open"] == open_before - 1
    assert target["id"] not in {x["id"] for x in cq.build("zilberman", "lesson")["items"]}
    cq.remove_rule({**base, "id": "q4"})

    # --- מילה שהוכרעה בשמיעה: כלל ודאי מחליף אותה בטקסט הנכון, וכך היא מוצגת
    decided = {s for s2, ab in spans.items() if (state.get("decisions") or {}).get(str(s2)) not in (None, "unclear") for s in range(*ab)}
    corrected = {k for c in rcorr.corrections("zilberman", "lesson") for k in range(c["ref_start"], c["ref_end"])}
    count = {}
    for w in sc.base_ref:
        count[w] = count.get(w, 0) + 1
    h = next(k for k in sorted(decided) if k not in corrected and count[sc.base_ref[k]] == 1 and len(sc.base_ref[k]) >= 5
             and sc.base_ref[k] == cq.replace_rules.core(sc.base_show[k]) and sc.base_ref[k][0] not in cq.replace_rules.PREFIX_LETTERS)
    word = sc.base_ref[h]
    cq.add_rule({**base, "from": [word], "to": "הוחלפהבכלל", "id": "q5", "asis": True})
    assert known_reference(zil, ec.ZIL_UNTIL)[h][0] == "הוחלפהבכלל"
    assert units_at()[h][:3] == [sc.base_show[h].replace(word, "הוחלפהבכלל"), sc.base_show[h], "r"]
    # --- אותו כלל ברמת "אחוזים גבוהים": לא שואל על מילה שבתוך מקום שמיעה שהוכרע, ולא מסמן אותה בתמלול המלא
    cq.edit_rule({**base, "id": "q5", "from": [word], "to": "הוחלפהבכלל", "sure": False})
    assert f"r:{h}-{h + 1}" not in {x["id"] for x in cq.build("zilberman", "lesson")["items"]}
    assert isinstance(units_at()[h], str) or units_at()[h][2] != "s"
    cq.remove_rule({**base, "id": "q5"})

    # --- כלל "אחוזים גבוהים" על מילה נפוצה: שאלות קלות, אחרונות, לא "לבד", ולכל היותר MAX_RULE_ITEMS
    in_spot = {k for ab in spans.values() for k in range(*ab)}
    common = max((w for k, w in enumerate(sc.base_ref) if sc.base_known[k] and k not in in_spot and len(w) >= 2), key=lambda w: count[w])
    assert count[common] > cq.MAX_RULE_ITEMS
    cq.add_rule({**base, "from": [common], "to": "הצעהשלכלל", "id": "q6", "asis": True, "sure": False})
    q = cq.build("zilberman", "lesson")
    ruled = [x for x in q["items"] if x.get("by_rule")]
    assert len(ruled) == cq.MAX_RULE_ITEMS and q["stats"]["rule_more"] > 0
    assert all(not x["alone"] and x["severity"]["level"] == 4 and x["tier"] == "c" for x in ruled)
    assert all(x.get("by_rule") for x in q["items"][-len(ruled):]) and not any(x.get("by_rule") for x in q["items"][:-len(ruled)])
    cq.remove_rule({**base, "id": "q6"})

    # --- "מילה אמיתית": מילה שכל המופעים שלה תוקנו ביד אינה מילה אמיתית
    lone = next(k for k, w in enumerate(sc.base_ref) if sc.base_known[k] and k not in in_spot and count[w] == 1 and len(w) >= 5
                and w == cq.replace_rules.core(sc.base_show[k]) and w[0] not in cq.replace_rules.PREFIX_LETTERS and k > 30)
    assert cq.real_words("zilberman", "lesson", [sc.base_ref[lone]]) == [sc.base_ref[lone]]
    cq.fix_at({**base, "s": lone, "e": lone + 1, "old": sc.base_show[lone], "new": "תוקנהביד"}, via="phone")
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    assert cq.real_words("zilberman", "lesson", [sc.base_ref[lone]]) == []


@needs_zil
def test_missing_words_are_added_next_to_a_word_from_the_full_text(zil):
    """09.12.2026 — המשתמש: "אם חסר מילים ואני רוצה להוסיף מילים שבכלל לא נכנסו". מהטקסט המלא: המילה שליד החסר נשמרת
    יחד עם המילים החסרות, כתיקון אחד. הטקסט הנכון מתארך, והמילים החדשות ידועות."""
    sc = decisions.base_scorer("zilberman", "lesson")
    spans = cq._spot_spans("zilberman", zil, lcr.read_state(zil))
    in_spot = {k for ab in spans.values() for k in range(*ab)}
    i = next(k for k in range(40, len(sc.base_ref)) if sc.base_known[k] and not ({k - 1, k, k + 1} & in_spot))

    def final():                                                                   # הטקסט הנכון אחרי תיקוני היד: (מילים, ידועות)
        fresh = ec.Scorer("zilberman", "lesson")
        own = [c for c in rcorr.corrections("zilberman", "lesson") if c.get("spot") is None]
        got = rcorr.apply(fresh.base_ref, fresh.base_known, own, ec._to_words(fresh))
        return got["words"], got["known"]
    before, _ = final()
    old = sc.base_show[i]
    res = cq.fix_at({"set": "zilberman", "item": "lesson", "s": i, "e": i + 1, "old": old, "new": old + " חסרהאחת חסרהשתיים"}, via="phone")
    assert res["saved"]
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    after, known = final()
    assert len(after) == len(before) + 2
    assert after[i:i + 3] == [before[i], "חסרהאחת", "חסרהשתיים"] and all(known[i:i + 3])
    assert after[i + 3:] == before[i + 1:]                                         # שאר הטקסט לא השתנה
    unit = dict(_positions(cq.full_text("zilberman", "lesson")))[i]
    assert unit[:3] == [old + " חסרהאחת חסרהשתיים", old, "f"] and unit[4] == 1


@needs_zil
def test_a_partly_fixed_place_keeps_asking_about_the_words_that_are_left(zil, monkeypatch):
    """09.12.2026 (אושר: "כן תבצע את ההמלצה שלך") — מקום שמיעה פתוח שתוקנה בו רק מילה אחת יצא מהתור כולו, ושאר המילים
    שלו נשארו בלי הכרעה ובלי שאלה. עכשיו כל רצף שנשאר הוא שאלה רגילה בתור; המקום יוצא רק כשכל המילים שלו הוכרעו.
    התמלול המלא מציג כל רצף כזה כיחידה אחת עם המזהה של השאלה שלו, כדי שאפשר יהיה לענות עליו גם משם."""
    monkeypatch.setattr(cq, "PARTIAL_PLACES", True)
    state = lcr.read_state(zil)
    spans = cq._spot_spans("zilberman", zil, state)
    sc = decisions.base_scorer("zilberman", "lesson")
    base = {"set": "zilberman", "item": "lesson"}
    opened = sorted((ab, sid) for sid, ab in spans.items() if (state.get("decisions") or {}).get(str(sid)) is None)
    (a, b), sid = next(x for x in opened if x[0][1] - x[0][0] >= 4)                # מקום פתוח של ארבע מילים לפחות
    ids = lambda: {x["id"]: x for x in cq.build("zilberman", "lesson")["items"]}   # noqa: E731
    total0 = cq.build("zilberman", "lesson")["total"]
    assert f"s:{sid}" in ids() and not any(x.get("partial") for x in ids().values())           # בלי תיקון: נשאל כמקום שלם
    assert cq.partial_runs("zilberman", zil, state, [], len(sc.base_ref)) == []
    # תיקון של המילה השנייה בלבד (כמו שנעשה במחשב ב-08.12)
    decisions.decide("zilberman", "lesson", {"decision": "word", "ref_start": a + 1, "ref_end": a + 2, "new": "תוקנהבמחשב", "certain": False})
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    now = ids()
    assert f"s:{sid}" not in now                                                   # המקום השלם כבר לא נשאל...
    left = [(a, a + 1)] + [(k, min(k + cq.MAX_SPAN, b)) for k in range(a + 2, b, cq.MAX_SPAN)]
    assert all(f"r:{s}-{e}" in now for s, e in left)                               # ...אבל כל רצף שנשאר נשאל
    q = now[f"r:{a}-{a + 1}"]
    assert q["kind"] == "ref" and q["tier"] == "b" and q["partial"] == sid and q["place"] == sc.base_show[a] and q["old_key"] == sc.base_ref[a]
    assert any(r["is_ref"] for r in q["readings"]) and q["t0"] is not None
    assert cq.build("zilberman", "lesson")["total"] == total0 - 1 + len(left)
    # בתמלול המלא: כל רצף הוא יחידה אחת, עם אותו מזהה כמו בתור
    units = dict(_positions(cq.full_text("zilberman", "lesson")))
    for s, e in left:
        assert units[s] == [" ".join(sc.base_show[s:e]), " ".join(sc.base_show[s:e]), "o", f"r:{s}-{e}", e - s]
    assert units[a + 1][2] == "f"
    # ממצא הביקורת: כלל החלפה ודאי שמאחד את כל הנוסחים של רצף לא מעלים את השאלה (המילים עדיין לא ידועות)
    one = now[f"r:{a}-{a + 1}"]
    others = sorted({cq.replace_rules.core(r["text"]) for r in one["readings"] if r["text"] and cq.replace_rules.core(r["text"]) != sc.base_ref[a]})
    if others and all(" " not in r["text"].strip() for r in one["readings"]):
        cq.add_rule({**base, "from": others, "to": sc.base_show[a], "id": "unify", "asis": True})
        again = ids()
        assert f"r:{a}-{a + 1}" in again and len(again[f"r:{a}-{a + 1}"]["readings"]) >= 1
        cq.remove_rule({**base, "id": "unify"})
    # עונים על הרצפים, כמו מהטלפון: "כך נכון" על הראשון, ותיקון על השאר
    res = cq.decide({**base, "id": f"r:{a}-{a + 1}", "answer": {"text": sc.base_show[a]}, "old_key": sc.base_ref[a]}, via="phone")
    assert res["saved"]
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    assert f"r:{a}-{a + 1}" not in ids() and all(f"r:{s}-{e}" in ids() for s, e in left[1:])
    for s, e in left[1:]:
        cq.decide({**base, "id": f"r:{s}-{e}", "answer": {"typed": "תוקן מהתור"}, "old_key": " ".join(sc.base_ref[s:e])}, via="phone")
        decisions.wait_idle("zilberman", "lesson", timeout=120)
    after = ids()
    assert not any(x.get("partial") == sid for x in after.values()) and f"s:{sid}" not in after     # עכשיו המקום באמת גמור
    fresh = ec.Scorer("zilberman", "lesson")
    own = [c for c in rcorr.corrections("zilberman", "lesson") if c.get("spot") is None]
    got = rcorr.apply(fresh.base_ref, fresh.base_known, own, ec._to_words(fresh))
    origin_known = [k for k, (s0, _e0) in zip(got["known"], got["origin"]) if a <= s0 < b]
    assert origin_known and all(origin_known)                                      # כל המילים של המקום ידועות ונספרות
    assert not any(not isinstance(u, str) and u[2] == "o" for p, u in _positions(cq.full_text("zilberman", "lesson")) if a <= p < b)
    # הכלל כבוי: ההתנהגות הישנה (לבדיקת נסיגה)
    monkeypatch.setattr(cq, "PARTIAL_PLACES", False)
    cq._CACHE.clear()
    assert not any(x.get("partial") for x in ids().values())


def _positions(text):
    for c in text["chunks"]:
        pos = int(c["key"])
        for u in c["u"]:
            yield pos, u
            pos += 1 if isinstance(u, str) else u[4]


@needs_zil
def test_permanent_rule_is_kept_outside_the_lesson_and_still_corrects_its_ruler(zil):
    """09.12.2026 — "יהיו מילים פר שיעור, ויהיו מילים באופן קבוע": כלל קבוע נשמר ליד תיקיות השיעורים ולא בתוך השיעור,
    מתקן את הסרגל של השיעור כמו כלל רגיל, מופיע בתור מסומן "קבוע", וביטול מחזיר הכול."""
    from relisten_rerun import known_reference
    before_ref = known_reference(zil, ec.ZIL_UNTIL)
    before_version = ec.ref_version("zilberman", "lesson")
    q = cq.build("zilberman", "lesson")
    target = next(x for x in q["items"] if x["kind"] == "listen" and len(x["readings"]) == 2
                  and all(len((r["text"] or "").split()) == 1 for r in x["readings"]))
    wrong, right = target["readings"][1]["text"], target["readings"][0]["text"]
    out = cq.add_rule({"set": "zilberman", "item": "lesson", "from": [wrong], "to": right, "id": "op-perm", "scope": "global"})
    store = cq.replace_rules.global_store(zil)
    assert os.path.exists(cq.replace_rules.path_of(store)) and not os.path.exists(cq.replace_rules.path_of(zil))
    assert out["rule"]["id"] == "op-perm"
    after_ref = known_reference(zil, ec.ZIL_UNTIL)
    assert sum(k for _, k in after_ref) > sum(k for _, k in before_ref)             # המקום שנפתר נעשה ידוע
    assert ec.ref_version("zilberman", "lesson") > before_version
    rules = cq.build("zilberman", "lesson")["rules"]
    assert [(r["id"], r.get("scope")) for r in rules] == [("op-perm", "global")]
    gone = cq.remove_rule({"set": "zilberman", "item": "lesson", "id": "op-perm"})
    assert gone["rule"]["scope"] == "global" and known_reference(zil, ec.ZIL_UNTIL) == before_ref
    assert cq.build("zilberman", "lesson")["rules"] == []


@needs_zil
def test_failed_remap_is_healed_and_corrections_return_to_their_words(zil, monkeypatch):
    """09.12.2026 — התקלה האמיתית: ההכרעה בשמיעה נכתבה, הזזת התיקונים נכשלה, ו-19 הכרעות נשארו מילה ליד המקום.
    עכשיו כל שמירה (וכל העלאה לענן) מחזירה תיקונים כאלה למקומם לפי המילים שלהם."""
    q = cq.build("zilberman", "lesson")
    b = next(x for x in q["items"] if x["tier"] == "b" and len({len(r["key"].split()) for r in x["readings"]}) > 1)
    sc = decisions.base_scorer("zilberman", "lesson")
    known = [i for i in range(b["ref_end"] + 5, len(sc.base_ref)) if sc.base_known[i]]
    spots = [known[10], known[60], known[150]]                                # שלושה תיקונים אחרי המקום
    for i in spots:
        rcorr.decide("zilberman", "lesson", rcorr.make_entry(i, i + 1, sc.base_show[i], sc.base_show[i], "ref", "בדיקה", True))
    olds = [c["old"] for c in rcorr.corrections("zilberman", "lesson")]
    main_len = len(next(r for r in b["readings"] if r["is_main"])["key"].split())
    pick = next(r for r in b["readings"] if len(r["key"].split()) != main_len)
    step = len(pick["key"].split()) - main_len

    def broken(*a, **k):
        raise OSError("ההזזה נכשלה (כמו כשהמחשב נתקע)")
    real_remap, real_heal = rcorr.remap, lcr.heal_ruler
    monkeypatch.setattr(rcorr, "remap", broken)
    monkeypatch.setattr(lcr, "heal_ruler", lambda *a, **k: None)             # קודם משחזרים את התקלה, בלי הרשת
    cq.decide({"set": "zilberman", "item": "lesson", "id": b["id"], "answer": {"text": pick["text"]}}, via="phone")
    assert len(ec.Scorer("zilberman", "lesson").stale) == 3                   # כך זה נראה אצל המשתמש: ההכרעות לא חלות
    cq._CACHE.clear()
    back = [x for x in cq.build("zilberman", "lesson")["items"] if x["kind"] == "ref" and x["ref_start"] in [i + step for i in spots]]
    monkeypatch.setattr(lcr, "heal_ruler", real_heal)                         # ועכשיו הרשת: שמירה כלשהי מתקנת
    monkeypatch.setattr(rcorr, "remap", real_remap)
    healed = lcr.heal_ruler(zil)
    assert healed and len(healed["moves"]) == 3 and all(m["delta"] == step for m in healed["moves"])
    after = rcorr.corrections("zilberman", "lesson")
    assert [c["ref_start"] for c in after] == [i + step for i in spots] and [c["old"] for c in after] == olds
    assert not ec.Scorer("zilberman", "lesson").stale
    assert lcr.heal_ruler(zil) is None                                        # אין מה לתקן פעם שנייה
    cq._CACHE.clear()
    still = [x for x in cq.build("zilberman", "lesson")["items"] if x["kind"] == "ref" and x["ref_start"] in [i + step for i in spots]]
    assert not still, "מקום שיש עליו הכרעה חזר לתור"
    assert any(h.get("action") == "reanchor" for h in rcorr.read_history("zilberman", "lesson"))
    del back


@needs_zil
def test_full_text_shows_every_correction_and_fix_at_changes_one_word(zil):
    """09.12.2026 — "התמלול המלא": כל הטקסט מההתחלה עד הסוף, עם סימון של מה שתוקן; תיקון של מילה מתוכו נשמר
    כתיקון של הטקסט הנכון, תיקון שני מחליף את הראשון, וחזרה למקור מבטלת."""
    text = cq.full_text("zilberman", "lesson")
    sc = decisions.base_scorer("zilberman", "lesson")
    units = [u for c in text["chunks"] for u in c["u"]]
    assert text["words"] == len(sc.base_ref) and sum(1 if isinstance(u, str) else u[4] for u in units) == text["words"]
    assert [int(c["key"]) for c in text["chunks"]] == sorted(int(c["key"]) for c in text["chunks"]) and text["chunks"][0]["key"] == "0"
    assert text["counts"]["open"] > 0 and text["counts"]["fixed"] == 0            # בעותק אין עדיין תיקונים
    # 09.12.2026 — מקום שעוד לא הוכרע הוא יחידה אחת, עם המזהה של המקום בתור הבדיקה: כך עונים עליו מהטקסט המלא
    state = lcr.read_state(zil)
    spans = {sid: ab for sid, ab in cq._spot_spans("zilberman", zil, state).items()
             if (state.get("decisions") or {}).get(str(sid)) is None and ab[1] > ab[0]}
    opened = {u[3]: u for u in units if not isinstance(u, str) and u[2] == "o" and u[3]}
    assert spans and set(opened) == {f"s:{sid}" for sid in spans} and text["counts"]["open"] >= len(spans)
    queue_ids = {q["id"] for q in cq.build("zilberman", "lesson")["items"]}
    for sid, (a0, b0) in spans.items():
        u = opened[f"s:{sid}"]
        assert u[4] == b0 - a0 and u[0] == " ".join(sc.base_show[a0:b0]) == u[1]
    assert set(opened) & queue_ids                                                # אותם מזהים שבתור
    # מילה רגילה (לא במקום פתוח): מתקנים אותה
    pos, i = None, 0
    for u in units:
        if isinstance(u, str) and pos is None and i > 50:
            pos = i
        i += 1 if isinstance(u, str) else u[4]
    old = sc.base_show[pos]
    body = {"set": "zilberman", "item": "lesson", "s": pos, "e": pos + 1, "old": old}
    assert cq.fix_at({**body, "new": "תיקוןמהטקסט", "dry_run": True})["dry_run"] and rcorr.corrections("zilberman", "lesson") == []
    res = cq.fix_at({**body, "new": "תיקוןמהטקסט"}, via="phone")
    assert res["saved"] and res["kind"] == "word-at"
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    after = [u for c in cq.full_text("zilberman", "lesson")["chunks"] for u in c["u"]]
    fixed = [u for u in after if not isinstance(u, str) and u[2] == "f"]
    assert [(u[0], u[1]) for u in fixed] == [("תיקוןמהטקסט", old)]
    # 09.12.2026 — לכל יחידה יש זמן בהקלטה (לנגן של התמלול המלא), ו"ודאי" על מקום שכבר תוקן מסמן את התיקון ודאי
    for c in text["chunks"]:
        assert len(c["t"]) == len(c["u"]) and c["t"][0] == c["t0"] and c["t"] == sorted(c["t"])
    rcorr.set_certain("zilberman", "lesson", rcorr.corrections("zilberman", "lesson")[0]["id"], False)
    unit = lambda: next(u for c in cq.full_text("zilberman", "lesson")["chunks"] for u in c["u"] if not isinstance(u, str) and u[2] == "f")   # noqa: E731
    assert len(unit()) == 5                                                        # עוד לא ודאי
    sure = cq.fix_at({**body, "new": old, "confirm": True, "certain": True}, via="phone")
    assert sure["saved"] and sure["certain"] == 1 and rcorr.corrections("zilberman", "lesson")[0]["certain"] is True
    assert rcorr.corrections("zilberman", "lesson")[0]["new"] == "תיקוןמהטקסט" and unit()[5] == 1      # התיקון עצמו לא השתנה
    cq.fix_at({**body, "new": "תיקוןשני"}, via="phone")                             # תיקון שני על אותו מקום מחליף
    corrs = rcorr.corrections("zilberman", "lesson")
    assert len(corrs) == 1 and corrs[0]["new"] == "תיקוןשני" and "הטקסט המלא" in corrs[0]["source"]
    # 10.12.2026 — "ודאי" על מילה שהכלל מציג אחרת שולח תיקון (לא אישור). תיקון מתוך הטקסט המלא נשמר תמיד ודאי,
    # עם הדגל ובלעדיו — כך הוודאות לא הולכת לאיבוד (החשש שעלה בבדיקת הסתירות)
    assert corrs[0]["certain"] is True
    cq.fix_at({**body, "new": "תיקוןשלישי", "certain": True}, via="phone")
    assert rcorr.corrections("zilberman", "lesson")[0]["certain"] is True
    cq.fix_at({**body, "new": old}, via="phone")                                   # חזרה למקור: התיקון מבוטל
    assert rcorr.corrections("zilberman", "lesson") == []
    with pytest.raises(ValueError):
        cq.fix_at({**body, "new": old})                                            # אין מה לשנות
    with pytest.raises(cq.Conflict):
        cq.fix_at({**body, "old": "מילהאחרת", "new": "משהו"})                       # הטקסט השתנה מאז שהוצג
    # מקום שעוד לא הוכרע בשמיעה: עונים עליו בתור, לא מתקנים מכאן
    i = 0
    for u in units:
        if not isinstance(u, str) and u[2] == "o":
            with pytest.raises(cq.Conflict):
                cq.fix_at({"set": "zilberman", "item": "lesson", "s": i, "e": i + 1, "old": sc.base_show[i], "new": "משהו"})
            break
        i += 1 if isinstance(u, str) else u[4]
    decisions.wait_idle("zilberman", "lesson", timeout=120)


def test_word_alternatives_for_context_words_come_from_what_each_engine_wrote_there():
    """13.12.2026 (המשתמש: "יפתח מיד דיאלוג עם מילים שכך תומללו במנועים, רק המילה הזאת")."""
    ref = "א ב ג ד ה".split()
    same = ("מנוע1", ref[:], ref[:], [0, 1, 2, 3, 4], [1, 2, 3, 4, 5])
    other = ("מנוע2", ["א", "בב", "ג", "ד", "ה"], ["א", "בב", "ג", "ד", "ה"], [0, 1, 2, 3, 4], [1, 2, 3, 4, 5])
    third = ("מנוע3", ["א", "בב", "ג", "ד", "ה"], ["א", "בב", "ג", "ד", "ה"], [0, 1, 2, 3, 4], [1, 2, 3, 4, 5])
    alts = cq._ctx_alts([same, other, third], {}, ref, 2, 3)
    assert alts == {"b": {"1": [["בב", 2], ["ב", 1]]}}                        # רק המילה שמישהו כתב אחרת; הנפוץ ראשון
    assert cq._word_alts([same], {}, ref, 1) is None                          # כולם כמו הטקסט הנכון — אין מה להציג


def test_word_alternatives_skip_a_whole_sentence_written_in_place_of_one_word():
    """13.12.2026 (נמצא בשיעור שפירא): מנוע שדילג וכתב משפט שלם מול מילה אחת — לא מוצג כחלופה."""
    ref = "א ב ג".split()
    same = ("מנוע1", ref[:], ref[:], [0, 1, 2], [1, 2, 3])
    long = ("מנוע2", ["א", "ד", "ה", "ו", "ז", "ג"], ["א", "ד", "ה", "ו", "ז", "ג"], [0, 1, 5], [1, 5, 6])
    short = ("מנוע3", ["א", "בב", "ג"], ["א", "בב", "ג"], [0, 1, 2], [1, 2, 3])
    assert cq._word_alts([same, long, short], {}, ref, 1) == [["ב", 1], ["בב", 1]]
    assert cq._word_alts([same, long], {}, ref, 1) is None
