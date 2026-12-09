# -*- coding: utf-8 -*-
"""דרגת המשמעות של הבדל בין נוסחים — הכללים שבעל הפרויקט ביקש (09.12.2026), אחד אחד."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import severity as sv  # noqa: E402

L = {v: k for k, v in sv.LEVELS.items()}


def level(*texts):
    return sv.classify(list(texts))["label"]


@pytest.mark.parametrize("a,b", [
    ("בשרי,", "בשרי –"), ("נאסר.", "נאסר"), ('ש"ך', "שך"), ("קורבן", "קרבן"), ("עישרון", "עשרון"),
    ("הלך", "הלכ"), ("כל", "כול"), ("ובקורבן", "ובקרבן"),
])
def test_punctuation_and_spelling_are_not_significant(a, b):
    assert level(a, b) == "לא מהותי"


@pytest.mark.parametrize("a,b", [("בן", "בין"), ("אמר", "אומר"), ("דן", "דין"), ("קל", "קול"), ("ובן", "ובין")])
def test_two_different_words_are_never_just_spelling(a, b):
    # 09.12.2026: "בן" מול "בין" סווג "לא מהותי", כאילו זה רק כתיב
    assert level(a, b) != "לא מהותי"


def test_more_different_letters_is_more_significant():
    one, two, three = sv.classify(["בשרים", "בשרית"]), sv.classify(["מנחה", "מלכה"]), sv.classify(["תנור", "שולחן"])
    assert (one["label"], two["label"], three["label"]) == ("קל", "בינוני", "מהותי")
    assert one["rank"] < two["rank"] < three["rank"]
    assert "אות אחת" in one["why"] and "שתי אותיות" in two["why"] and "אותיות שונות" in three["why"]


def test_a_word_only_some_engines_heard_is_significant():
    assert level("בא התבשיל לקדירה", "בא לקדירה") == "מהותי"            # מילת תוכן
    assert level("כי זה המחייב", "כי המחייב") == "בינוני"               # מילה קטנה
    assert level("מתבשל", "") == "מהותי"
    assert sv.classify(["של", ""])["rank"] > sv.classify(["של", "שלי"])["rank"]


@pytest.mark.parametrize("a,b,why", [
    ("שהוא לא", "שהוא", "היפוך"), ("אסור", "מותר", "היפוך"), ("רבא", "רבה", "שם"), ('המהרש"ל', 'המהרי"ל', "שם"), ("אין", "יש", "היפוך"), ("חייבים", "פטורים", "היפוך"),
    ("שישים", "שבעים", "מספר"), ("בשר", "בשר שנפל לתוך הקדירה", "מילים חסרות"),
])
def test_the_most_severe_cases(a, b, why):
    out = sv.classify([a, b])
    assert out["label"] == "הכי חמור" and why in out["why"]


@pytest.mark.parametrize("a,b", [("הבית", "בית"), ("וכל", "כל"), ("בבית", "לבית"), ("זה", "זו"), ("הוא אמר", "אמר הוא")])
def test_light_cases(a, b):
    assert level(a, b) == "קל"


def test_the_worst_pair_decides_and_the_order_is_consistent():
    assert level("מנחה", "מנחה,", "מלכה") == "בינוני"                   # שלושה נוסחים: שניים זהים ואחד שונה
    assert level("בשרים", "בשרית", "שולחן") == "מהותי"
    assert [sv.RANK[L[x]] for x in ("לא מהותי", "קל", "בינוני", "מהותי", "הכי חמור")] == [0, 1, 2, 3, 4]
    assert set(sv.SIGNIFICANT) == {L["בינוני"], L["מהותי"], L["הכי חמור"]}
    for t in (["א", "ב"], ["", "מילה"], ["x", "x"]):
        out = sv.classify(t)
        assert set(out) == {"level", "label", "why", "rank"} and out["label"] == sv.LEVELS[out["level"]]
