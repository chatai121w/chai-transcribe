# -*- coding: utf-8 -*-
"""בדיקות להתאמת התמלול השני לקטעי התמלול הראשי."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from second_witness import (MAIN_CLOSE, MAIN_OPEN, SECOND_CLOSE, SECOND_OPEN, bare, clean_answer,  # noqa: E402
                            parallel_parts, with_witness)


def test_identical_transcripts_are_cut_at_the_same_places():
    chunks = ["אמר רבי אליעזר.", "מאי טעמא דרבנן.", "תנו רבנן."]
    assert parallel_parts(chunks, " ".join(chunks)) == chunks


def test_every_word_of_the_second_transcript_lands_in_exactly_one_part():
    chunks = ["אחד שתיים שלוש ארבע.", "חמש שש שבע.", "שמונה תשע עשר."]
    second = "אחד שתיים שלושה ארבע חמש שיש שבע נוסף שמונה תשע עשר ועוד"
    parts = parallel_parts(chunks, second)
    assert " ".join(parts).split() == second.split()
    assert len(parts) == len(chunks)


def test_a_differing_word_stays_with_the_chunk_it_belongs_to():
    # "אלעזר" מול "אליעזר" הוא בדיוק המקרה שבשבילו העד השני קיים
    chunks = ["אמר רבי אליעזר הלכה.", "ורבנן סברי אחרת."]
    parts = parallel_parts(chunks, "אמר רבי אלעזר הלכה ורבנן סברי אחרת")
    assert parts == ["אמר רבי אלעזר הלכה", "ורבנן סברי אחרת"]


def test_words_that_differ_right_at_the_cut_are_not_split_between_parts():
    chunks = ["פתח ואמר שלום.", "עליכם רבותיי היום."]
    parts = parallel_parts(chunks, "פתח ואמר שלם עליכם רבותיי היום")
    assert parts[0].split()[-1] == "שלם"            # המילה החלוקה נשארה בקטע הראשון
    assert parts[1].split()[0] == "עליכם"


def test_punctuation_does_not_prevent_matching():
    assert bare("אליעזר,") == "אליעזר"
    assert bare("—") == "—"                          # מילה שכולה פיסוק לא נעלמת
    parts = parallel_parts(["אמר, רבי: אליעזר.", "תנו רבנן!"], "אמר רבי אליעזר תנו רבנן")
    assert parts == ["אמר רבי אליעזר", "תנו רבנן"]


def test_a_second_transcript_that_misses_a_whole_stretch_gives_a_short_part_not_a_shifted_one():
    chunks = ["אחד שתיים שלוש.", "ארבע חמש שש.", "שבע שמונה תשע."]
    parts = parallel_parts(chunks, "אחד שתיים שלוש שבע שמונה תשע")
    assert parts == ["אחד שתיים שלוש", "", "שבע שמונה תשע"]


def test_an_empty_second_transcript_gives_empty_parts():
    assert parallel_parts(["אחד.", "שתיים."], "") == ["", ""]
    assert parallel_parts([], "משהו") == []


def test_the_message_names_both_transcripts_and_keeps_the_main_one_first():
    message = with_witness("ראשי", "שני")
    assert message.index(MAIN_OPEN) < message.index("ראשי") < message.index(MAIN_CLOSE)
    assert message.index(MAIN_CLOSE) < message.index(SECOND_OPEN) < message.index("שני") < message.index(SECOND_CLOSE)


def test_without_a_witness_the_message_is_the_chunk_alone():
    assert with_witness("ראשי", "  ") == "ראשי"


def test_markers_the_corrector_echoed_are_removed_from_the_answer():
    assert clean_answer(f"{MAIN_OPEN}\nטקסט מתוקן\n{MAIN_CLOSE}", "מקור") == "טקסט מתוקן"
    assert clean_answer("טקסט מתוקן", "מקור") == "טקסט מתוקן"


def test_an_answer_that_includes_the_second_transcript_is_rejected():
    answer = f"טקסט מתוקן\n{SECOND_OPEN}\nהתמלול השני\n{SECOND_CLOSE}"
    assert clean_answer(answer, "מקור") == "מקור"     # אחרת מילות העד היו נספרות כתוספות


def test_an_empty_answer_returns_the_chunk():
    assert clean_answer("", "מקור") == "מקור"
