# -*- coding: utf-8 -*-
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gold_review import differing, word_times  # noqa: E402


def test_a_changed_word_is_found_with_the_other_version():
    spots = differing("אמר רבי אליעזר מותר".split(), "אמר רבי אלעזר מותר".split())
    assert spots == [(2, 3, "אלעזר")]


def test_punctuation_and_quotes_are_not_a_difference():
    assert differing('רש"י אומר, כך.'.split(), "רש״י אומר כך".split()) == []


def test_an_extra_word_in_the_other_version_is_attached_to_a_real_word():
    spots = differing("אמר רבי מותר".split(), "אמר רבי יוחנן מותר".split())
    assert spots and spots[0][0] < spots[0][1]
    assert "יוחנן" in spots[0][2]


def test_times_are_filled_between_known_words():
    timed = [{"w": "אמר", "s": 1.0}, {"w": "מותר", "s": 3.0}]
    times = word_times("אמר רבי מותר".split(), timed)
    assert times[0] == 1.0 and times[2] == 3.0 and 1.0 < times[1] < 3.0
