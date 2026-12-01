# -*- coding: utf-8 -*-
"""בדיקות לשליפת נוסח הדף. אף בדיקה אינה פונה לרשת."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sefaria_daf import clean, daf_references, daf_text, fetch_amud, flatten  # noqa: E402


class Answer:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


def test_a_daf_is_both_of_its_sides_in_the_names_the_library_uses():
    assert daf_references("menachot_106") == ["Menachot.106a", "Menachot.106b"]
    assert daf_references("chulin_20") == ["Chullin.20a", "Chullin.20b"]


def test_an_unknown_tractate_or_a_broken_name_gives_nothing():
    assert daf_references("unknown_5") == [] and daf_references("menachot") == [] and daf_references("") == []


def test_markup_and_vowel_points_are_removed():
    assert clean("<b>אָמַר</b>  רַבִּי<br>יוֹחָנָן") == "אמר רבי יוחנן"


def test_nested_segments_are_flattened_in_order():
    assert flatten(["א", ["ב", ["ג"]], "ד"]) == ["א", "ב", "ג", "ד"]


def test_one_side_is_fetched_by_its_name_only_and_cleaned():
    asked = []

    def get(url, params=None, timeout=None):
        asked.append((url, params))
        return Answer({"versions": [{"text": ["<b>אָמַר</b> רבא", "תנן"]}]})

    assert fetch_amud("Menachot.106a", get) == "אמר רבא תנן"
    assert asked == [("https://www.sefaria.org/api/v3/texts/Menachot.106a", {"version": "hebrew"})]


def test_an_empty_answer_is_an_error_and_not_an_empty_text():
    try:
        fetch_amud("Menachot.106a", lambda url, params=None, timeout=None: Answer({"versions": []}))
    except RuntimeError:
        return
    raise AssertionError("תשובה ריקה התקבלה כנוסח")


def test_the_daf_is_saved_after_the_first_fetch_and_not_fetched_again(tmp_path):
    calls = []

    def get(url, params=None, timeout=None):
        calls.append(url)
        return Answer({"versions": [{"text": ["צד " + url[-1]]}]})

    first = daf_text("menachot_106", str(tmp_path), get)
    assert first == "צד a\nצד b" and len(calls) == 2
    assert daf_text("menachot_106", str(tmp_path), get) == first and len(calls) == 2


def test_a_lesson_on_an_unknown_tractate_gets_no_text_and_no_request(tmp_path):
    def get(url, params=None, timeout=None):
        raise AssertionError("לא הייתה אמורה להיות פנייה")

    assert daf_text("unknown_3", str(tmp_path), get) == ""
