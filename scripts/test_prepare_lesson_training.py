# -*- coding: utf-8 -*-
"""בדיקות להכנת חומר האימון משיעורים מתומללים."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from prepare_lesson_training import benchmark_lesson_ids, clean_transcript, is_held_out, usable  # noqa: E402


def test_timestamp_marks_are_removed_and_text_is_kept():
    raw = "<|1.36|> של המשכן,<|2.98|><|6.26|> קודשים נפסלים, וזבים ומצורעים.<|12.30|>"
    assert clean_transcript(raw) == "של המשכן, קודשים נפסלים, וזבים ומצורעים."


def test_text_without_marks_is_unchanged_except_for_spacing():
    assert clean_transcript("אמר  רבי   יוחנן") == "אמר רבי יוחנן"
    assert clean_transcript("") == ""
    assert clean_transcript(None) == ""


def test_quotes_abbreviations_and_niqqud_survive():
    raw = '<|0.00|> שנאמר "אשר הונף", בהלכה י"א, אָמַר.<|4.00|>'
    assert clean_transcript(raw) == 'שנאמר "אשר הונף", בהלכה י"א, אָמַר.'


def test_a_lesson_is_always_on_the_same_side():
    # אותו שיעור — אותה החלטה, בכל הרצה ובכל קטע
    for source in ("111946", "228580", "xNTrQYP0YUw"):
        first = is_held_out(source, 0.1)
        assert all(is_held_out(source, 0.1) == first for _ in range(5))


def test_holdout_share_is_close_to_what_was_asked():
    held = sum(is_held_out(str(number), 0.1) for number in range(100000, 104000))
    assert 320 <= held <= 480          # עשרה אחוזים מ-4,000, עם מרווח לאקראיות


def test_zero_holdout_keeps_everything_for_training():
    assert not any(is_held_out(str(number), 0) for number in range(1000))


def test_too_short_and_too_long_clips_are_dropped():
    assert not usable("כן")
    assert usable("אמר רבי יוחנן")
    assert not usable(" ".join(["מילה"] * 200))


def test_benchmark_lessons_are_read_from_the_index(tmp_path):
    index = [{"lesson": "general_151849", "id": 151849}, {"lesson": "israeli_UCULS2K8od0", "id": "UCULS2K8od0"}]
    (tmp_path / "index.json").write_text(json.dumps(index), encoding="utf-8")
    assert benchmark_lesson_ids(str(tmp_path)) == {"151849", "UCULS2K8od0"}


def test_missing_benchmark_folder_excludes_nothing(tmp_path):
    assert benchmark_lesson_ids(str(tmp_path / "אין-כזה")) == set()
