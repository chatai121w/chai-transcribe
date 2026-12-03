# -*- coding: utf-8 -*-
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import daf_hint  # noqa: E402

PAGE = "אמר רב חסדא במותר להכניס חולין לעזרה קמיפלגי אמר רב חסדא ועוד אביי אמר אביי רבה אמר רבי אליעזר בן יעקב"


def test_daf_is_found_in_a_file_name():
    assert daf_hint.parse_daf("שיעור מנחות דף קו.mp3") == ("Menachot", 106)
    assert daf_hint.parse_daf('חולין כ"א - הרב כהן') == ("Chullin", 21)
    assert daf_hint.parse_daf("bava_metzia ב\"מ 15") == ("Bava Metzia", 15)
    assert daf_hint.parse_daf("הרצאה על כלכלה") is None


def test_the_most_common_sages_first():
    names = daf_hint.sage_names(PAGE)
    assert names[:2] == ["רב חסדא", "אביי"]
    assert "רבי אליעזר בן יעקב" in names


def test_hotwords_use_both_sides_of_the_page_and_are_cached():
    calls = []
    def fetch(ref):
        calls.append(ref)
        return PAGE
    daf_hint._cache.clear()
    assert daf_hint.hotwords_for_text("מנחות קו", fetch).startswith("רב חסדא")
    daf_hint.hotwords_for_text("מנחות דף קו", fetch)
    assert calls == ["Menachot 106a", "Menachot 106b"]
    assert daf_hint.hotwords_for_text("סתם הקלטה", fetch) == ""
