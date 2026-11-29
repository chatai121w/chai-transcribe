# -*- coding: utf-8 -*-
"""בדיקות לבחירת מה שהמנוע לומד להפיק: טקסט נקי, או טקסט עם סימוני זמן."""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from train_lora import MAX_LABEL_TOKENS, label_ids, wants_timestamps  # noqa: E402


def plain(text):
    return [1, *range(100, 100 + len(text.split())), 2]      # 1 = פתיחה, 2 = סיום


def timed(text):
    words = re.sub(r"<\|[^|>]*\|>", " ", text).split()
    return [1, 9, *range(100, 100 + len(words)), 9, 2]         # 9 = סימון זמן


def test_zero_share_never_uses_time_marks():
    assert not any(wants_timestamps(f"clip-{number}", 0) for number in range(500))


def test_full_share_always_uses_time_marks():
    assert all(wants_timestamps(f"clip-{number}", 1) for number in range(500))


def test_the_same_clip_always_gets_the_same_decision():
    first = wants_timestamps("clips/abc.mp3", 0.5)
    assert all(wants_timestamps("clips/abc.mp3", 0.5) == first for _ in range(5))


def test_the_share_is_close_to_what_was_asked():
    chosen = sum(wants_timestamps(f"clip-{number}", 0.5) for number in range(4000))
    assert 1850 <= chosen <= 2150


def test_a_chosen_clip_is_learned_with_its_time_marks():
    assert label_ids("אמר רבי", "<|0.00|> אמר רבי<|2.00|>", "a", 1.0, plain, timed) == [1, 9, 100, 101, 9, 2]


def test_a_clip_without_a_timed_version_is_learned_plain():
    assert label_ids("אמר רבי", "", "a", 1.0, plain, timed) == [1, 100, 101, 2]


def test_without_the_option_everything_stays_as_before():
    assert label_ids("אמר רבי", "<|0.00|> אמר רבי<|2.00|>", "a", 0.0, plain, timed) == [1, 100, 101, 2]


def test_a_timed_version_that_is_too_long_falls_back_to_plain():
    text = " ".join(["מילה"] * (MAX_LABEL_TOKENS - 3))           # עם הסימונים חורג, בלעדיהם נכנס
    ids = label_ids(text, text, "a", 1.0, plain, timed)
    assert 9 not in ids and len(ids) == MAX_LABEL_TOKENS - 1


def test_a_plain_version_that_is_too_long_is_cut_but_keeps_the_end_mark():
    text = " ".join(["מילה"] * 600)
    ids = label_ids(text, "", "a", 0.0, plain, timed)
    assert len(ids) == MAX_LABEL_TOKENS and ids[0] == 1 and ids[-1] == 2
