# -*- coding: utf-8 -*-
"""בדיקות לרשימת זוגות הכתיב בתלמוד (talmud_spelling.py)."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "server"))

import talmud_spelling as ts  # noqa: E402
from hebrew_spelling import same_word  # noqa: E402


@pytest.mark.parametrize("a, b", [
    ("אפלו", "אפילו"),          # הזוג הנפוץ ביותר בתלמוד, ו-same_word מפספס אותו (שלד קצר)
    ("איתמר", "אתמר"),
    ("מצוה", "מצווה"),
    ("חייב", "חיב"),
    ("קרבן", "קורבן"),          # שכבת האקדמיה: וילנא ודיקטה כותבים קרבן
    ("שלשה", "שלושה"),
    ("היתה", "הייתה"),
    ("קׇרְבָּן", "קורבן"),       # ניקוד לא משנה
    ("כלן", "כולן"),            # אותיות סופיות
    ("ייתכן", "יתכן"),          # עברית מודרנית בהסבר
    ("ובקורבן", "ובקרבן"),      # תחילית זהה לשתיהן
    ("קודשים", "קדשים"),        # נבדק ידנית: הסינון פסל בגלל הניקוד בדיקטה
    ("בקודשים", "בקדשים"),      # דרך התחילית
])
def test_spelling_pairs_are_the_same_word(a, b):
    assert ts.same_spelling(a, b)
    assert ts.same_spelling(b, a)


@pytest.mark.parametrize("a, b", ts.BLACKLIST)
def test_blacklist_never_folds(a, b):
    assert not ts.same_spelling(a, b)
    assert not ts.same_spelling("ד" + a, "ד" + b)
    assert not ts.same_spelling("ו" + a, "ו" + b)


def test_blacklist_wins_even_over_a_poisoned_list():
    poisoned = frozenset({frozenset(("אלעזר", "אליעזר")), frozenset(("אמר", "אומר"))})
    assert not ts.same_spelling("אלעזר", "אליעזר", pairs=poisoned)
    assert not ts.same_spelling("אמר", "אומר", pairs=poisoned)


@pytest.mark.parametrize("a, b", [
    ("לה", "ליה"), ("בה", "ביה"),        # לה מול לו (מין)
    ("רב", "רוב"),                        # רב מול רוב
    ("אסור", "איסור"),
    ("הקדש", "הקודש"),                    # הקדש מול הקודש
    ("חכמים", "וחכמים"),                  # ו החיבור
    ("דבר", "דברי"),                      # י בסוף
    ("עשה", "עושה"), ("נתן", "נותן"),    # זמן
    ("דרבי", "דרב"),                      # תואר
    ("שנה", "שאינה"), ("לכל", "לאכול"),  # א שנמחקה
    ("שבעה", "שבועה"),
    ("כיון", "כיוון"),                    # נפסל בתלמוד, וחסום גם דרך התחילית כ
    ("טהרות", "טהורות"), ("זבה", "זובה"), ("אהב", "אוהב"),   # נבדקו ידנית ונשארו בחוץ
])
def test_different_words_are_not_merged(a, b):
    assert not ts.same_spelling(a, b)


def test_the_check_can_fail_the_shared_rule_merges_these():
    """הוכחה שהבדיקה שלמעלה אינה ריקה: הכלל המשותף מאחד את רובן."""
    merged = [pair for pair in (("חכמים", "וחכמים"), ("עשה", "עושה"), ("נתן", "נותן"), ("דרבי", "דרב"),
                                ("שנה", "שאינה"), ("אליעזר", "אלעזר")) if same_word(*pair)]
    assert len(merged) == 6


def test_prefix_extension_can_be_turned_off():
    pairs = frozenset({frozenset(("קרבנ", "קורבנ"))})
    assert ts.same_spelling("ובקרבן", "ובקורבן", pairs=pairs, never_fold=frozenset())
    assert not ts.same_spelling("ובקרבן", "ובקורבן", pairs=pairs, allow_prefix=False)
    assert not ts.same_spelling("בקרבן", "לקורבן", pairs=pairs, never_fold=frozenset())


def test_data_file_is_sound():
    """כל זוג בקובץ: הצורה המלאה היא החסרה עם ו/י נוספות, לא בהתחלה ולא בסוף, ולא ברשימה השחורה."""
    rows = list(ts._read_tsv(ts.PAIRS_PATH))
    assert len(rows) == 9626
    for defective, full, count, tier in rows:
        a, b = ts.normalise(defective), ts.normalise(full)
        assert len(a) < len(b) and tier in ("dicta", "academy") and int(count) >= 2
        i = 0
        for j, letter in enumerate(b):
            if i < len(a) and a[i] == letter:
                i += 1
            else:
                assert letter in "וי" and 0 < j < len(b) - 1, (a, b)
        assert i == len(a)
        assert not ts.is_blacklisted(a, b)
    assert len(list(ts._read_tsv(ts.NEVER_FOLD_PATH))) == 5673
