# -*- coding: utf-8 -*-
"""בדיקות לכלי תיקון התמלול בעזרת מודל שפה — רק לחלקים שאינם פונים לממשק.

הבדיקה החשובה ביותר כאן היא שהחיתוך לקטעים אינו מאבד ואינו משכפל אף מילה.
כל מילה שנעלמת בחיתוך נספרת כהשמטה במדידה, וזה היה נראה כאילו התיקון הרע —
בעוד שהאשם הוא הכלי ולא המודל.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from llm_correct_benchmark import (  # noqa: E402
    build_prompt, cost_in_dollars, split_into_chunks,
)


def test_short_text_stays_one_chunk():
    assert split_into_chunks("אמר רבי יוחנן. וכן הלכה.", 700) == ["אמר רבי יוחנן. וכן הלכה."]


def test_no_word_is_lost_or_duplicated():
    text = " ".join(f"מילה{number} ועוד אחת." for number in range(400))
    chunks = split_into_chunks(text, 50)
    assert len(chunks) > 5                       # באמת נחתך, אחרת הבדיקה לא בודקת כלום
    assert " ".join(chunks).split() == text.split()


def test_cut_is_always_after_a_full_sentence():
    text = " ".join(f"משפט מספר {number} כאן." for number in range(60))
    for chunk in split_into_chunks(text, 20):
        assert chunk.rstrip().endswith(".")


def test_chunks_are_close_to_the_requested_size():
    text = " ".join("אחת שתיים שלוש ארבע חמש." for _ in range(200))
    for chunk in split_into_chunks(text, 40):
        assert len(chunk.split()) <= 45          # משפט שלם עלול לחרוג מעט, לא הרבה


def test_a_single_endless_sentence_is_not_dropped():
    text = " ".join(["מילה"] * 500)              # בלי שום נקודה
    chunks = split_into_chunks(text, 50)
    assert " ".join(chunks).split() == text.split()


def test_empty_text_does_not_crash():
    assert split_into_chunks("", 700) == [""]


def test_price_is_counted_for_both_directions():
    # מודל חזק: 4 דולר לכל מיליון נכנסות, 20 לכל מיליון יוצאות
    assert round(cost_in_dollars("claude-opus-5-5", 1_000_000, 0), 4) == 4.0
    assert round(cost_in_dollars("claude-opus-5-5", 0, 1_000_000), 4) == 20.0
    assert round(cost_in_dollars("claude-haiku-5-5", 1_000_000, 1_000_000), 4) == 0.6


def test_unknown_model_is_counted_as_zero_and_does_not_crash():
    assert cost_in_dollars("אין-כזה", 999, 999) == 0.0


def test_the_prompt_has_no_leftover_placeholders():
    filled = build_prompt("נושא כלשהו", "טקסט הדף")
    assert "{}" not in filled
    assert "נושא כלשהו" in filled and "טקסט הדף" in filled
    assert "<!--" not in filled                  # הערת המקור בעברית אינה נשלחת למודל


def test_the_prompt_keeps_the_corruption_table():
    filled = build_prompt("", "")
    assert "הברייתא" in filled or "תוספות" in filled
    assert "לא ידוע" in filled                   # כשאין נושא וטקסט דף
