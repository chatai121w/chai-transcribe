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


# ── ההשוואה מול השיא ההיסטורי ──────────────────────────────────────────────

from lesson_benchmark import reference_fingerprint, verdict_against_record  # noqa: E402
from regression_check import best_ever, significant  # noqa: E402


def entry(label, correct, words=50000, benchmark="daf-yomi:הכול:abc"):
    return {"label": label, "stamp": "2026-11-29 12:00:00", "topic": "torah-lesson", "benchmark": benchmark,
            "correct": correct, "words": words}


def test_first_measurement_is_the_record():
    message, code = verdict_against_record(40000, 50000, None, significant)
    assert code == 0 and "ראשונה" in message


def test_eighty_then_seventy_then_seventy_five_is_a_regression_not_progress():
    # בדיוק המקרה שממנו נזהרים: 80, אחר כך 70, אחר כך 75. מול המדידה הקודמת זו
    # "התקדמות" של 5; מול ההיסטוריה זו נסיגה של 5.
    journal = [entry("ראשון", 40000), entry("שני", 35000)]
    best = best_ever(journal, 50000, "daf-yomi:הכול:abc", "torah-lesson")
    assert best["label"] == "ראשון"
    message, code = verdict_against_record(37500, 50000, best, significant)
    assert code == 1
    assert "נסיגה" in message and "ראשון" in message


def test_new_record_is_reported_with_the_old_one():
    best = entry("קודם", 40000)
    message, code = verdict_against_record(41000, 50000, best, significant)
    assert code == 0 and "שיא חדש" in message and "+1000" in message


def test_small_drop_inside_the_noise_is_not_called_a_regression():
    best = entry("קודם", 40000)
    message, code = verdict_against_record(39950, 50000, best, significant)
    assert code == 0 and "בתוך הרעש" in message


def test_small_gain_inside_the_noise_is_flagged_as_not_conclusive():
    best = entry("קודם", 40000)
    message, code = verdict_against_record(40050, 50000, best, significant)
    assert code == 0 and "לא להסיק" in message


def test_measurements_on_different_material_are_not_compared():
    journal = [entry("חומר אחר", 49000, benchmark="daf-yomi:הכול:zzz"), entry("מספר מילים אחר", 900, words=1000)]
    assert best_ever(journal, 50000, "daf-yomi:הכול:abc", "torah-lesson") is None


def test_fingerprint_changes_when_a_reference_text_changes(tmp_path):
    (tmp_path / "a.txt").write_text("אמר רבא", encoding="utf-8")
    (tmp_path / "b.txt").write_text("אמר אביי", encoding="utf-8")
    first = reference_fingerprint(str(tmp_path), ["a", "b"])
    assert first == reference_fingerprint(str(tmp_path), ["b", "a"])      # הסדר אינו משנה
    (tmp_path / "b.txt").write_text("אמר אביי תיקון", encoding="utf-8")
    assert first != reference_fingerprint(str(tmp_path), ["a", "b"])


# ── הבלם: לא מתחילים שיעור נוסף כשאין זיכרון פנוי ─────────────────────────

from lesson_benchmark import MIN_FREE_GPU_MB, MIN_FREE_RAM_GB, reason_to_stop  # noqa: E402


def test_enough_memory_means_go():
    assert reason_to_stop(12.0, 4000) is None
    assert reason_to_stop(MIN_FREE_RAM_GB, MIN_FREE_GPU_MB) is None


def test_low_computer_memory_stops_the_run():
    reason = reason_to_stop(MIN_FREE_RAM_GB - 0.1, 4000)
    assert reason and "זיכרון פנוי" in reason


def test_low_graphics_memory_stops_the_run():
    reason = reason_to_stop(12.0, MIN_FREE_GPU_MB - 1)
    assert reason and "כרטיס המסך" in reason


def test_what_cannot_be_measured_does_not_stop_the_run():
    assert reason_to_stop(None, None) is None
    assert reason_to_stop(None, 4000) is None
    assert reason_to_stop(12.0, None) is None


# ── מדידה חלקית אינה דורסת את הסיכום המלא ─────────────────────────────
from lesson_benchmark import summary_file_name  # noqa: E402


def test_a_partial_run_writes_its_summary_to_a_separate_file():
    # בדיקה של שיעור אחד דרסה פעם את סיכום 11 השיעורים, והכלים שקוראים אותו טעו
    assert summary_file_name(False) == "summary.json"
    assert summary_file_name(True) == "summary-partial.json"
