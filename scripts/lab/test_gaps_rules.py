# -*- coding: utf-8 -*-
"""בדיקות לפערים שנמצאו באימות הדרישות (10.12.2026), בנושא כללי ההחלפה:

  rule-corrects-ruler — תיקון יד של מילה לצורה השגויה מגן עליה מכלל ודאי על אותה צורה; בלי תיקון יד הכלל מחליף.
  rule-data-yad-soldet — "אחרי יד/היה: צוללת… ← סולדת" ו"היה ← היד" רק לפני סולדת וצורותיה; "שיהיה" לא נוגעים.
  spelling-unify-tatah-gavar — "תטוא/תתואה… ← תתאה" ו"אחרי תתאה: גובר… ← גבר"; "גובר" לבד נשאר.

שתי הקבוצות האחרונות לא קוראות את הכללים האמיתיים של השיעור: הכללים נבנים במנוע (replace_rules.add) בתיקייה זמנית,
כפי שהם מתוארים בדף העבודה (docs/דף-עבודה-בדיקות.md, שורות יז11, יז12, יז18, יז20).
הבדיקה הראשונה רצה על עותק זמני של שיעור זילברמן (ה-fixture zil), ושום הכרעה אמיתית לא נכתבת.
"""
from __future__ import annotations

import os
import sys
from collections import Counter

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
import replace_rules as rr  # noqa: E402
from test_check_queue import needs_zil, zil  # noqa: E402,F401 — ה-fixture של העותק הזמני


# ====================================================================== rule-corrects-ruler
@needs_zil
def test_hand_fix_to_wrong_form_is_not_replaced_by_sure_rule(zil):
    """דרישה rule-corrects-ruler: מילה שתוקנה ביד לצורה השגויה (verified) — כלל ודאי על אותה צורה לא מחליף אותה
    בטקסט הנכון (הסרגל). אותה צורה בדיוק, במקום שאדם לא תיקן — הכלל כן מחליף."""
    from relisten_rerun import known_reference as _known

    def known_reference(folder, until):
        # בעותק הזמני התיקונים לא מזוהים לפי התיקייה (היא אינה בתיקיית הנתונים הפרטית), ולכן הם נמסרים במפורש —
        # אותו קובץ תיקונים שהסרגל של השיעור קורא
        return _known(folder, until, corrections=rcorr.corrections("zilberman", "lesson"))
    sc = decisions.base_scorer("zilberman", "lesson")
    ref0 = known_reference(zil, ec.ZIL_UNTIL)
    assert [w for w, _ in ref0] == list(sc.base_ref)                               # אותו מספור מילים בסרגל ובתיקון
    spans = cq._spot_spans("zilberman", zil, lcr.read_state(zil))
    in_spot = {k for ab in spans.values() for k in range(*ab)}
    plain = lambda k: (sc.base_known[k] and k not in in_spot and k - 1 not in in_spot and k + 1 not in in_spot  # noqa: E731
                       and sc.base_ref[k] == rr.core(sc.base_show[k]))
    count = Counter(w for k, w in enumerate(sc.base_ref) if plain(k))
    wrong = next(w for w, c in count.most_common() if c >= 2 and len(w) >= 4 and w[0] not in rr.PREFIX_LETTERS)
    natural = [k for k, w in enumerate(sc.base_ref) if w == wrong and plain(k)]
    # המילה שתתוקן ביד לצורה השגויה: מילה ידועה אחרת, רחוקה מהמופעים הטבעיים
    j = next(k for k in range(40, len(sc.base_ref)) if plain(k) and sc.base_ref[k] != wrong and len(sc.base_ref[k]) >= 3
             and all(abs(k - n) > 2 for n in natural))
    shown = sc.base_show[natural[0]]
    res = cq.fix_at({"set": "zilberman", "item": "lesson", "s": j, "e": j + 1, "old": sc.base_show[j], "new": shown}, via="phone")
    assert res["saved"]
    decisions.wait_idle("zilberman", "lesson", timeout=120)
    ref1 = known_reference(zil, ec.ZIL_UNTIL)
    assert ref1[j] == (wrong, True)                                                # התיקון ביד נכנס לסרגל
    cq.add_rule({"set": "zilberman", "item": "lesson", "from": [wrong], "to": "נכונהבכלל", "id": "gap-ruler",
                 "asis": True, "sure": True})
    ref2 = known_reference(zil, ec.ZIL_UNTIL)
    assert len(ref2) == len(ref1)
    assert ref2[j][0] == wrong                                                     # תוקן ביד: הכלל לא מחליף
    assert all(ref2[n][0] == "נכונהבכלל" for n in natural)                          # בלי תיקון יד: הכלל מחליף
    cq.remove_rule({"set": "zilberman", "item": "lesson", "id": "gap-ruler"})


# ====================================================================== כללי השיעור כפי שתוארו
SOLDET_FORMS = ["צוללת", "צודדת", "סודרת", "סוללת", "תולדת"]
TATAH_FORMS = ["תטוא", "תתוא", "תתואה"]
GAVAR_FORMS = ["גובה", "גובר", "גרובה", "גרבא"]


@pytest.fixture
def lesson_rules(tmp_path, real_data_guard):
    """תיקיית שיעור זמנית עם הכללים כפי שתוארו בדף העבודה, דרך המנוע עצמו (replace_rules.add), ובלי הקובץ האמיתי."""
    folder = tmp_path / "lesson"
    folder.mkdir()
    f = str(folder)
    rr.add(f, SOLDET_FORMS, "סולדת", after=["יד", "היה"], rule_id="soldet")
    rr.add(f, ["היה"], "היד", nxt=["סולדת"] + SOLDET_FORMS, rule_id="hayad")
    rr.add(f, TATAH_FORMS, "תתאה", rule_id="tatah")
    rr.add(f, GAVAR_FORMS, "גבר", after=["תתאה"], rule_id="gavar")
    rules = rr.load(f)
    assert {r["id"] for r in rules} == {"soldet", "hayad", "tatah", "gavar"}
    return rules


def _apply(text: str, rules: list[dict]) -> str:
    return rr.apply_text(text, rules)[0]


def test_yad_soldet_rule_fixes_haya_tsolelet(lesson_rules):
    """דרישה rule-data-yad-soldet: "היה צוללת" ← "היד סולדת" (שני הכללים יחד: המילה השנייה אחרי "היה", והראשונה לפני
    צורה של סולדת). גם "יד צודדת" ← "יד סולדת", וגם כשהמילה כבר כתובה "סולדת" — "היה" לפניה נעשית "היד"."""
    assert _apply("היה צוללת", lesson_rules) == "היד סולדת"
    assert _apply("אמר היה צוללת כאן", lesson_rules) == "אמר היד סולדת כאן"
    assert _apply("יד צודדת", lesson_rules) == "יד סולדת"
    assert _apply("היה סולדת", lesson_rules) == "היד סולדת"


def test_yad_soldet_rule_leaves_haya_alone(lesson_rules):
    """דרישה rule-data-yad-soldet: "היה" בלי סולדת (או צורה שלה) אחריה נשארת "היה"; וצוללת בלי "יד/היה" לפניה נשארת."""
    assert _apply("היה", lesson_rules) == "היה"
    assert _apply("היה גדול מאוד", lesson_rules) == "היה גדול מאוד"
    assert _apply("הוא היה", lesson_rules) == "הוא היה"
    assert _apply("ראה צוללת", lesson_rules) == "ראה צוללת"


def test_yad_soldet_rule_does_not_touch_sheyihye(lesson_rules):
    """דרישה rule-data-yad-soldet: "שיהיה" לא משתנה — לא לבד, ולא כשאחריה צורה של סולדת (וגם הצורה שאחריה לא
    מוחלפת, כי "שיהיה" אינה "יד" או "היה" עם אותיות שימוש)."""
    assert _apply("שיהיה", lesson_rules) == "שיהיה"
    assert _apply("כדי שיהיה טוב", lesson_rules) == "כדי שיהיה טוב"
    assert _apply("שיהיה צוללת", lesson_rules) == "שיהיה צוללת"
    assert _apply("שיהיה סולדת", lesson_rules) == "שיהיה סולדת"


def test_tatah_gavar_unified_spelling(lesson_rules):
    """דרישה spelling-unify-tatah-gavar: "תטוא גובר" ← "תתאה גבר" (הכלל של גבר חל גם כשהמילה שלפניו עצמה תוקנה
    לתתאה); כל צורות תתאה מתאחדות לתתאה."""
    assert _apply("תטוא גובר", lesson_rules) == "תתאה גבר"
    assert _apply("תתואה גובה", lesson_rules) == "תתאה גבר"
    assert _apply("תתאה גרבא", lesson_rules) == "תתאה גבר"
    assert _apply("תטוא", lesson_rules) == "תתאה"
    assert _apply("תתוא", lesson_rules) == "תתאה"


def test_gover_alone_is_left(lesson_rules):
    """דרישה spelling-unify-tatah-gavar: "גובר" בלי תתאה לפניה נשארת "גובר" (רק גובר, או רק תתאה — לא מחליפים)."""
    assert _apply("גובר", lesson_rules) == "גובר"
    assert _apply("הוא גובר על יצרו", lesson_rules) == "הוא גובר על יצרו"
    assert _apply("גובר תתאה", lesson_rules) == "גובר תתאה"
