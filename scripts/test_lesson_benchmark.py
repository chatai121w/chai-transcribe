# -*- coding: utf-8 -*-
"""בדיקות לניקוד של מבחן השיעורים המלאים."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lesson_benchmark import score_words, summarise  # noqa: E402
from regression_check import count_correct, normalise  # noqa: E402


def words(text):
    return normalise(text)


def test_identical_text_is_all_correct():
    score = score_words(words("אמר רבי יוחנן משום רבי שמעון"), words("אמר רבי יוחנן משום רבי שמעון"))
    assert score == {"words": 6, "correct": 6, "substitutions": 0, "deletions": 0, "insertions": 0, "error_rate": 0.0}


def test_each_kind_of_error_is_counted():
    reference = words("מתחילים בסייעתא דשמיא דף קו")
    assert score_words(reference, words("מתחילים בסיעתא דשמיא דף קו"))["substitutions"] == 1
    assert score_words(reference, words("מתחילים דשמיא דף קו"))["deletions"] == 1
    assert score_words(reference, words("מתחילים היום בסייעתא דשמיא דף קו"))["insertions"] == 1


def test_error_rate_is_errors_over_reference_words():
    score = score_words(words("א ב ג ד"), words("א ב ה"))      # החלפה אחת והשמטה אחת
    assert score["correct"] == 2
    assert score["error_rate"] == 50.0


def test_word_in_wrong_place_is_not_counted_as_correct():
    # אותן מילים בסדר הפוך: ספירת מילים משותפות הייתה נותנת 2, יישור נותן 1
    assert score_words(words("רבא אביי"), words("אביי רבא"))["correct"] == 1


def test_niqqud_punctuation_and_final_letters_do_not_matter():
    score = score_words(words("אָמַר רַבִּי, שלום!"), words("אמר רבי שלומ"))
    assert score["correct"] == 3


def test_agrees_with_the_short_benchmark_scorer():
    # אותו יישור כמו במבחן הקטעים הקצרים, על דוגמאות שבהן אין שתי דרכים שוות ליישר
    pairs = [
        ("ראינו במשנה אדם שנידב מנחה", "ראינו במשנה אדם שנדב מנחה"),
        ("הוא צריך להביא את חמשת הסוגים", "הוא צריך להביא חמשת הסוגים"),
        ("מקשה הגמרא אמר ליה רב כהנא לרב אשי", "מקשה הגמרא אמר לי רב כהנא לרב אשי כן"),
    ]
    for reference, hypothesis in pairs:
        assert score_words(words(reference), words(hypothesis))["correct"] == count_correct(words(reference), words(hypothesis))


def test_empty_hypothesis_and_empty_reference():
    assert score_words(words("אחת שתיים"), [])["correct"] == 0
    assert score_words(words("אחת שתיים"), [])["error_rate"] == 100.0
    assert score_words([], words("משהו"))["error_rate"] == 0.0


def test_summary_adds_lessons_and_weights_by_words():
    rows = [
        {"score": score_words(words("א ב ג ד"), words("א ב ג ד")), "audio_seconds": 60, "seconds": 10},
        {"score": score_words(words("א ב"), words("ג ד")), "audio_seconds": 30, "seconds": 5},
    ]
    summary = summarise(rows)
    assert summary["words"] == 6 and summary["correct"] == 4
    assert summary["error_rate"] == 33.33
    assert summary["lessons"] == 2
    assert summary["speed"] == 6.0
