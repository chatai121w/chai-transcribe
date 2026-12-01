# -*- coding: utf-8 -*-
"""בדיקות לחישוב התקרה של בחירה בין שני תמלולים."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from witness_ceiling import disagreements, lesson_ceiling  # noqa: E402

TRUTH = "אמר רבי אליעזר הלכה כדברי חכמים בכל מקום ואין חולקים על זה כלל".split()


def swap(words, old, new):
    return [new if word == old else word for word in words]


def test_identical_transcripts_have_no_disagreement_and_nothing_to_gain():
    row = lesson_ceiling(TRUTH, TRUTH, TRUTH)
    assert row["spots"] == 0
    assert row["perfect"] == row["main"] == len(TRUTH)


def test_a_word_only_the_second_engine_got_right_is_counted_as_a_gain():
    main = swap(TRUTH, "אליעזר", "אלעזר")
    row = lesson_ceiling(TRUTH, main, TRUTH)
    assert row["main"] == len(TRUTH) - 1
    assert row["perfect"] == len(TRUTH)
    assert row["always_second"] == len(TRUTH)
    assert (row["second_right"], row["main_right"]) == (1, 0)


def test_a_word_the_second_engine_got_wrong_is_not_taken_by_a_perfect_chooser():
    second = swap(TRUTH, "חכמים", "חכם")
    row = lesson_ceiling(TRUTH, TRUTH, second)
    assert row["perfect"] == len(TRUTH)                 # הבוחר המושלם נשאר עם הראשי
    assert row["always_second"] == len(TRUTH) - 1       # מי שבוחר תמיד בשני מפסיד מילה
    assert (row["second_right"], row["main_right"]) == (0, 1)


def test_when_both_engines_are_wrong_no_chooser_can_help():
    main = swap(TRUTH, "חולקים", "חולקין")
    second = swap(TRUTH, "חולקים", "חולק")
    row = lesson_ceiling(TRUTH, main, second)
    assert row["perfect"] == row["main"] == len(TRUTH) - 1
    assert row["neither_better"] == 1


def test_each_engine_right_in_a_different_place_adds_up():
    main = swap(TRUTH, "אליעזר", "אלעזר")
    second = swap(TRUTH, "חכמים", "חכם")
    row = lesson_ceiling(TRUTH, main, second)
    assert row["perfect"] == len(TRUTH)
    assert row["always_second"] == len(TRUTH) - 1
    assert row["spots"] == 2


def test_disagreements_report_both_sides():
    assert disagreements(["א", "ב", "ג"], ["א", "ד", "ג"]) == [(1, 2, 1, 2)]
