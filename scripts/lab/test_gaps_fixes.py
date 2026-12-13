# -*- coding: utf-8 -*-
"""בדיקות להשלמת פערים באימות הדרישות (10.12.2026): תיקון מילה בהקשר ותיקון מתוך התמלול המלא, במחשב.

  context-word-fix-reaches-computer — המטען שהטלפון בונה לתיקון מילת הקשר (op=word) עובר בענן מדומה עד לקובץ התיקונים.
  far-word-listen-rule-only-computer — בשאלה של דף השמיעה: מילה במרחק 4 נדחית בלי שמירה, במרחק 3 נשמרת.
  exclude-place-from-rule-computer — "המילה נכונה כמו שהיא" מחריגה מקום אחד מכלל ודאי; בלי כלל — נדחה.
  full-text-fix-word-desktop — "המילה לא נאמרה" (טקסט ריק) מתוך התמלול המלא: תיקון ריק, הטקסט הנכון מתקצר, מוצגת כמחוקה.

הכול על עותק זמני של שיעור זילברמן (ה-fixture zil), ושום הכרעה אמיתית לא נכתבת.
"""
from __future__ import annotations

import json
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
from test_check_queue import needs_zil, zil  # noqa: E402,F401 — ה-fixture של העותק הזמני

SET, ITEM = "zilberman", "lesson"


@pytest.fixture(autouse=True)
def _private_log(tmp_path, monkeypatch):
    """הבדיקות לא כותבות ליומן האמיתי של הסנכרון."""
    monkeypatch.setattr(crs, "LOG_PATH", str(tmp_path / "sync.log"))


def _correct_text() -> list[str]:
    """הטקסט הנכון כפי שהציון סופר אותו: אחרי תיקוני היד ואחרי כללי ההחלפה (נבנה מחדש מהקבצים)."""
    return list(ec.Scorer(SET, ITEM).ref)


def _spans(folder: str) -> dict:
    return cq._spot_spans(SET, folder, lcr.read_state(folder))


def _in_spot(idx: int, spans: dict, but=None) -> bool:
    return any(a <= idx < b for sid, (a, b) in spans.items() if sid != but)


def _phone_names(payload: dict) -> list[str]:
    """כמו opNames בטלפון (src/lib/review/rules.ts): ["@op", JSON.stringify(payload)] — מחרוזת דחוסה, עברית כמו שהיא."""
    return [crs.OPS_MARK, json.dumps(payload, ensure_ascii=False, separators=(",", ":"))]


def _unit_at(pos: int):
    """היחידה של התמלול המלא שמתחילה במילה pos בסרגל."""
    i = 0
    for c in cq.full_text(SET, ITEM)["chunks"]:
        for u in c["u"]:
            if i == pos:
                return u
            i += 1 if isinstance(u, str) else u[4]
    return None


# ====================================================================== context-word-fix-reaches-computer
@needs_zil
def test_phone_context_word_payload_reaches_the_computer_through_the_cloud(zil, tmp_path):
    """דרישה context-word-fix-reaches-computer: המבנה המדויק שהטלפון שולח בתיקון מילת הקשר (Review.tsx, saveCtx:
    names = ["@op", JSON עם op, place, side, d, old, new, old_key], ומפתח מקום עם סיומת "~") עובר בענן מדומה —
    parse_op מפענח אותו, המשיכה מחילה אותו, והוא נשמר כתיקון של הטקסט הנכון במילה הנכונה. גם "המילה לא נאמרה"
    (new ריק) עובר כך ומקצר את הטקסט הנכון."""
    q = cq.build(SET, ITEM)
    ref = decisions.base_scorer(SET, ITEM).base_ref
    spans = _spans(zil)
    a = next(x for x in q["items"] if x["kind"] == "ref" and not x.get("partial") and not x.get("by_rule")
             and len(x["before"]) >= 2 and len(x["after"]) >= 1
             and not _in_spot(x["ref_start"] - 2, spans) and not _in_spot(x["ref_end"], spans)
             )
    before_word, after_word = a["before"][-2], a["after"][0]
    fix_payload = {"op": "word", "place": a["id"] + "~ab12", "side": "before", "d": 2, "old": before_word,
                   "new": "תיקוןמהטלפון", "old_key": a["old_key"]}
    gone_payload = {"op": "word", "place": a["id"] + "~ab12", "side": "after", "d": 1, "old": after_word,
                    "new": "", "old_key": a["old_key"]}
    # המפענח של המחשב מקבל בדיוק את המטען
    assert crs.parse_op({"names": _phone_names(fix_payload)}) == fix_payload
    # ענן מדומה: השורה המיוחדת של ההקלטה, ושתי תשובות "typed" עם המטען בשמות — כמו makeAnswer בטלפון
    cloud = crs.MockCloud(str(tmp_path / "cloud"))
    cloud.upsert("review_items", [{"set_id": SET, "item_id": ITEM, "place_key": crs.OPS_KEY, "status": "closed",
                                   "owner_id": cloud.uid}], "owner_id,set_id,item_id,place_key")
    ops_id = cloud.select("review_items", {"select": "*"})[0]["id"]
    cloud.upsert("review_answers", [
        {"id": "a1111111-0000-0000-0000-000000000001", "item_id": ops_id, "kind": "typed", "typed_text": "תיקון מילה",
         "names": _phone_names(fix_payload), "status": "pending", "applied_at": None, "created_at": "2026-12-10T10:00:00"},
        {"id": "a1111111-0000-0000-0000-000000000002", "item_id": ops_id, "kind": "typed", "typed_text": "לא נאמרה",
         "names": _phone_names(gone_payload), "status": "pending", "applied_at": None, "created_at": "2026-12-10T10:00:01"},
    ], "id")
    text_before = _correct_text()
    summary = crs.pull(cloud)
    assert summary["applied"] == 2 and summary["error"] == 0 and summary["conflict"] == 0
    answers = {r["id"]: r for r in cloud.select("review_answers", {"select": "*"})}
    for r in answers.values():
        assert r["status"] == "applied" and r["apply_result"]["saved"] is True and r["apply_result"]["undo"]["entry_id"]
    assert cloud.select("review_items", {"select": "*"})[0]["status"] == "closed"          # השורה המיוחדת נשארת סגורה
    corrs = sorted(rcorr.corrections(SET, ITEM), key=lambda c: c["ref_start"])
    assert [(c["ref_start"], c["ref_end"], c["decision"], c["new"]) for c in corrs] == [
        (a["ref_start"] - 2, a["ref_start"] - 1, "word", "תיקוןמהטלפון"),
        (a["ref_end"], a["ref_end"] + 1, "word", "")]
    assert all(cq.VIA_HE["cloud"] in c["source"] and "תיקון מילה בהקשר" in c["source"] for c in corrs)
    # הטקסט הנכון: המילה שלפני הוחלפה, והמילה שאחרי ירדה
    text_after = _correct_text()
    assert len(text_after) == len(text_before) - 1
    assert text_after[a["ref_start"] - 2] == "תיקוןמהטלפון"
    assert text_after[:a["ref_start"] - 2] == text_before[:a["ref_start"] - 2]
    assert text_after[a["ref_end"]:] == text_before[a["ref_end"] + 1:]


# ====================================================================== far-word-listen-rule-only-computer
@needs_zil
def test_far_word_in_a_listen_question_is_refused_and_near_word_is_saved(zil):
    """דרישה far-word-listen-rule-only-computer: בשאלה של דף השמיעה (s:…) המחשב מתקן רק את שלוש המילים הקרובות.
    מילה במרחק 4 נדחית ולא נשמר דבר (גם כשהיא מגיעה מהטלפון דרך הענן), ומילה במרחק 3 נשמרת במקום הנכון.
    בשאלה של הטקסט הנכון (r:…) אותו מרחק 4 מותר — המגבלה רק במקומות שמיעה."""
    q = cq.build(SET, ITEM)
    ref = decisions.base_scorer(SET, ITEM).base_ref
    spans = _spans(zil)
    pick = None
    for x in q["items"]:
        if x["kind"] != "listen" or x.get("spot_id") not in spans:
            continue
        s, e = spans[x["spot_id"]]
        if s < 4 or e <= s or any(_in_spot(s - d, spans, but=x["spot_id"]) for d in range(1, 5)):
            continue
        near = [ref[j] for j in range(s - 6, s) if 0 <= j and j != s - 3]
        if ref[s - 3] in near:                                       # מילה זהה בסביבה — לא מתאים לבדיקה חד-משמעית
            continue
        pick = (x, s)
        break
    assert pick, "אין בעותק שאלת שמיעה עם ארבע מילים חופשיות לפניה"
    x, s = pick
    assert x["id"] == f"s:{x['spot_id']}" and cq.LISTEN_NEAR == 3
    body = {"set": SET, "item": ITEM, "place": x["id"], "side": "before", "new": "תיקוןלבדיקה"}
    with pytest.raises(ValueError, match="שלוש המילים"):
        cq.fix_word({**body, "d": 4, "old": ref[s - 4]}, via="phone")
    assert rcorr.corrections(SET, ITEM) == []                                       # לא נשמר דבר
    # אותו דבר מהטלפון דרך הענן: שגיאה עם הסבר, בלי שמירה
    far = crs.apply_op({"id": "f1", "kind": "typed", "names": _phone_names({"op": "word", "place": x["id"], "side": "before",
                                                                            "d": 4, "old": ref[s - 4], "new": "תיקוןלבדיקה",
                                                                            "old_key": ""})},
                       {"set_id": SET, "item_id": ITEM, "place_key": crs.OPS_KEY, "id": "ops"})
    assert far["status"] == "error" and "שלוש המילים" in far["note"] and rcorr.corrections(SET, ITEM) == []
    # מרחק 3: נשמר, במילה השלישית לפני המקום המודגש
    res = cq.fix_word({**body, "d": 3, "old": ref[s - 3]}, via="phone")
    assert res["saved"] and res["index"] == s - 3
    corrs = rcorr.corrections(SET, ITEM)
    assert [(c["ref_start"], c["new"]) for c in corrs] == [(s - 3, "תיקוןלבדיקה")]
    assert _correct_text()[s - 3] == "תיקוןלבדיקה"
    # בשאלה של הטקסט הנכון — מרחק 4 מותר (ניסיון יבש בלבד)
    r = next((y for y in q["items"] if y["kind"] == "ref" and not y.get("partial") and not y.get("by_rule")
              and y["ref_start"] >= 4 and len(y["before"]) >= 4 and not _in_spot(y["ref_start"] - 4, spans)
              and abs(y["ref_start"] - (s - 3)) > 8), None)
    assert r is not None, "אין בעותק שאלה של הטקסט הנכון עם ארבע מילים לפניה"
    dry = cq.fix_word({"set": SET, "item": ITEM, "place": r["id"], "side": "before", "d": 4, "old": r["before"][-4],
                       "new": "x", "old_key": r["old_key"], "dry_run": True})
    assert dry["dry_run"] and dry["index"] == r["ref_start"] - 4


# ====================================================================== exclude-place-from-rule-computer
@needs_zil
def test_same_word_excludes_one_place_from_a_sure_rule_and_is_refused_without_a_rule(zil):
    """דרישה exclude-place-from-rule-computer: "המילה נכונה כאן כמו שהיא" (fix_word עם new == old).
    בלי כלל שמשנה אותה — נדחה "התיקון זהה" ולא נשמר דבר. עם כלל ודאי שמחליף אותה — נשמרת החרגה ("נשארת כמו שהיא,
    למרות כלל ההחלפה"), ובטקסט הנכון המילה נשארת במקום הזה, בעוד שבמקומות אחרים הכלל ממשיך להחליף."""
    q = cq.build(SET, ITEM)
    ref = decisions.base_scorer(SET, ITEM).base_ref
    spans = _spans(zil)
    text0 = _correct_text()
    pick = None
    for x in q["items"]:
        if x["kind"] != "ref" or x.get("partial") or x.get("by_rule") or not x["before"]:
            continue
        idx = x["ref_start"] - 1
        w = ref[idx]
        if _in_spot(idx, spans) or len(w) < 3 or x["before"][-1] != w:
            continue
        if ref[max(0, idx - 3):idx].count(w) or ref[idx + 1:idx + 4].count(w):
            continue
        others = [j for j, v in enumerate(ref) if v == w and j != idx and not _in_spot(j, spans) and text0[j] == w]
        if others:
            pick = (x, idx, w, others[0])
            break
    assert pick, "אין בעותק מילה מתאימה לבדיקה"
    x, idx, w, other = pick
    body = {"set": SET, "item": ITEM, "place": x["id"], "side": "before", "d": 1, "old": w, "new": w, "old_key": x["old_key"]}
    # בלי כלל: נדחה
    with pytest.raises(ValueError, match="התיקון זהה"):
        cq.fix_word(body, via="phone")
    assert rcorr.corrections(SET, ITEM) == []
    # כלל ודאי: w ← מילה אחרת. הכלל מחליף בטקסט הנכון גם כאן וגם במקום האחר
    rule = cq.add_rule({"set": SET, "item": ITEM, "from": [w], "to": "שששמילהמהכלל", "prefixes": False, "id": "op-x"})["rule"]
    assert cq.replace_rules.is_sure(rule)
    to = rule["to"]
    ruled = _correct_text()
    assert ruled[idx] == to and ruled[other] == to
    # ההחרגה
    res = cq.fix_word(body, via="phone")
    assert res["saved"] and res["keep"] is True and res["index"] == idx
    corrs = rcorr.corrections(SET, ITEM)
    assert len(corrs) == 1 and corrs[0]["ref_start"] == idx and corrs[0]["ref_end"] == idx + 1
    assert "נשארת כמו שהיא, למרות כלל ההחלפה" in corrs[0]["source"] and ec._to_words(decisions.base_scorer(SET, ITEM))(corrs[0]["new"]) == [w]
    after = _correct_text()
    assert after[idx] == w                                                          # כאן המילה נשארה
    assert after[other] == to                                                       # במקום האחר הכלל עדיין מחליף
    assert len(after) == len(ruled)


# ====================================================================== full-text-fix-word-desktop
@needs_zil
def test_full_text_word_marked_not_said_is_an_empty_fix_shortens_the_text_and_shows_deleted(zil):
    """דרישה full-text-fix-word-desktop: "המילה לא נאמרה" מתוך התמלול המלא (fix_at עם new ריק) על מילה רגילה —
    נשמר תיקון ריק, הטקסט הנכון מתקצר בדיוק במילה הזאת, והתמלול המלא מציג אותה כמחוקה (יחידה מתוקנת עם טקסט ריק,
    והמילה המקורית נשמרת לצידה)."""
    text = cq.full_text(SET, ITEM)
    sc = decisions.base_scorer(SET, ITEM)
    pos, i = None, 0
    for c in text["chunks"]:
        for u in c["u"]:
            if isinstance(u, str) and pos is None and i > 50:
                pos = i
            i += 1 if isinstance(u, str) else u[4]
    assert pos is not None
    old = sc.base_show[pos]
    before = _correct_text()
    res = cq.fix_at({"set": SET, "item": ITEM, "s": pos, "e": pos + 1, "old": old, "new": ""}, via="desktop")
    assert res["saved"] and res["kind"] == "word-at"
    corrs = rcorr.corrections(SET, ITEM)
    assert [(c["ref_start"], c["ref_end"], c["decision"], c["new"]) for c in corrs] == [(pos, pos + 1, "word", "")]
    after = _correct_text()
    assert after == before[:pos] + before[pos + 1:]                                 # בדיוק המילה הזאת ירדה
    decisions.wait_idle(SET, ITEM, timeout=120)
    full = cq.full_text(SET, ITEM)
    u = _unit_at(pos)
    assert u is not None and not isinstance(u, str)
    assert u[0] == "" and u[1] == old and u[2] == "f" and u[3] == corrs[0]["id"] and u[4] == 1   # מוצגת כמחוקה
    assert full["counts"]["fixed"] == 1 and full["words"] == text["words"]          # הסרגל המקורי לא השתנה


@needs_zil
def test_far_word_in_a_listen_question_is_saved_when_its_neighbours_are_sent(zil):
    """10.12.2026 (המשתמש, עם צילום: "למה????"): מילה רחוקה ממקום שמיעה נדחתה תמיד ("רק ככלל לכל השיעור"). מגרסה 1.0.27
    הטלפון שולח את שתי המילים שלידה, והמחשב מתקן אותה כשהן נמצאות לידה גם בטקסט הנכון. שכנות שלא תואמות — לא מוחל."""
    import check_queue as cq
    import decisions
    import reference_corrections as rcorr
    sc = decisions.base_scorer("zilberman", "lesson")
    ref, show = sc.base_ref, sc.base_show
    spans = cq._spot_spans("zilberman", zil, cq._routes().read_state(zil))
    taken = {k for a, b in spans.values() for k in range(a, b)}
    q = next(x for x in cq.build("zilberman", "lesson")["items"] if x["kind"] == "listen" and x["ref_end"] + 6 < len(ref)
             and not any(k in taken for k in range(x["ref_end"], x["ref_end"] + 7))
             and ref[x["ref_end"] + 4] not in ref[x["ref_end"] - 6:x["ref_end"] + 4] + ref[x["ref_end"] + 5:x["ref_end"] + 14])
    j = q["ref_end"] + 4                                                       # המילה החמישית אחרי המקום (d=5)
    body = {"set": "zilberman", "item": "lesson", "place": q["id"], "side": "after", "d": 5, "old": show[j], "new": "רחוקהשתוקנה"}
    with pytest.raises(ValueError):                                            # גרסה ישנה, בלי השכנות: עדיין נדחה
        cq.fix_word(body, via="phone")
    with pytest.raises(cq.Conflict):                                           # שכנות שלא שם: לא מוחל
        cq.fix_word({**body, "near": ["מילהשאיננה", "וגםזו"]}, via="phone")
    assert rcorr.corrections("zilberman", "lesson") == []
    res = cq.fix_word({**body, "near": [show[j - 1], show[j + 1]]}, via="phone")
    assert res["saved"]
    corrs = rcorr.corrections("zilberman", "lesson")
    assert [(c["ref_start"], c["new"]) for c in corrs] == [(j, "רחוקהשתוקנה")]
    decisions.wait_idle("zilberman", "lesson", timeout=120)


def test_several_words_typed_for_one_word_are_saved_and_undone_together(zil):
    """13.12.2026: בחלונית המילה אפשר לכתוב כמה מילים ("בעולם הזה") — למשל כדי להוסיף מילה שחסרה. נשמר כתיקון אחד, וביטול אחד מחזיר."""
    import check_queue as cq
    import decisions
    import reference_corrections as rcorr
    sc = decisions.base_scorer("zilberman", "lesson")
    show = sc.base_show
    q = next(x for x in cq.build("zilberman", "lesson")["items"] if x["kind"] == "ref" and x["ref_end"] + 2 < len(show))
    j = q["ref_end"]
    before = decisions.base_scorer("zilberman", "lesson").base_ref[:]
    res = cq.fix_word({"set": "zilberman", "item": "lesson", "place": q["id"], "side": "after", "d": 1, "old": show[j],
                       "new": show[j] + " נוספה"}, via="phone")
    assert res["saved"]
    assert [(c["ref_start"], c["new"]) for c in rcorr.corrections("zilberman", "lesson")] == [(j, show[j] + " נוספה")]
    import external_compare as ec
    sc2 = decisions.base_scorer("zilberman", "lesson")
    own = [c for c in rcorr.corrections("zilberman", "lesson") if c.get("spot") is None]
    got = rcorr.apply(sc2.base_ref, sc2.base_known, own, ec._to_words(sc2))
    words = got.get("words") or got.get("ref") or []
    assert len(words) == len(before) + 1 and "נוספה" in words[j:j + 3]       # הטקסט קיבל מילה נוספת, במקום הנכון
    cq.undo({"set": "zilberman", "item": "lesson", "undo": res["undo"]}, via="phone")
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    assert rcorr.corrections("zilberman", "lesson") == []                     # ביטול אחד מחזיר הכול
