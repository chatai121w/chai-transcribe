# -*- coding: utf-8 -*-
"""בדיקות לסרגל המקל. המילים כתובות כמו אחרי הנרמול: בלי אותיות סופיות."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lenient_ruler import count_correct, lenient_correct, soften  # noqa: E402


def test_full_and_short_spelling_of_the_same_word_become_equal():
    assert soften("קורבנ") == soften("קרבנ")
    assert soften("קודשימ") == soften("קדשימ")
    assert soften("עישרונ") == soften("עשרונ")
    assert soften("דריסה") == soften("דרסה")


def test_short_words_are_left_alone_so_he_and_she_stay_different():
    assert soften("הוא") != soften("היא")
    assert soften("זו") == "זו" and soften("כי") == "כי"


def test_a_word_made_only_of_these_letters_is_not_emptied():
    assert soften("יויו") == "יויו"


def test_a_really_different_word_stays_an_error():
    assert soften("הגמרא") != soften("הגמורה")
    assert soften("הברייתא") != soften("אברייסה")
    assert soften("עשרונימ") != soften("יסרונימ")


def test_the_known_weakness_is_documented_by_a_test():
    # הכלל מקל מדי בכוונה: שתי אלה טעויות אמיתיות שהוא מאחד. לכן הוא גבול מקל ולא האמת
    assert soften("אומר") == soften("אמר")
    assert soften("אליעזר") == soften("אלעזר")


def test_lenient_count_is_never_below_the_strict_count():
    reference = "שנינו קורבנ עולה של שישימ עשרונימ אמר רבי".split()
    hypothesis = "שנינו קרבנ עולה של 60 יסרונימ אמר רבי".split()
    strict, lenient = count_correct(reference, hypothesis), lenient_correct(reference, hypothesis)
    assert strict == 5 and lenient == 6                           # רק "קרבן" נוסף; "60" ו"יסרונים" נשארו שגיאות
    assert lenient >= strict


def test_identical_texts_score_the_same_on_both_rulers():
    words = "אמר רבי יוחננ משומ רבי שמעונ בנ יוחאי".split()
    assert count_correct(words, words) == lenient_correct(words, words) == len(words)
