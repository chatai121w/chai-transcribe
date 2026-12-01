# -*- coding: utf-8 -*-
"""בדיקות לנתוני לוח המצב. העיקר: כל מדידה נשפטת מול השיא ההיסטורי, לא מול הקודמת."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dashboard_data import describe_run, judge_against_record, lesson_measurements, noise_in_words  # noqa: E402


def run(correct, track="מנוע לבדו", words=50169):
    return {"track": track, "correct": correct, "words": words}


def verdicts(*scores, **kw):
    return [row["verdict"] for row in judge_against_record([run(score, **kw) for score in scores])]


def test_eighty_then_seventy_then_seventy_five_is_not_progress():
    # הדוגמה של המשתמש: 80 ← 70 ← 75. ה-75 גבוה מהקודם, אבל מתחת לשיא
    judged = judge_against_record([run(40000), run(35000), run(37500)])
    assert [row["verdict"] for row in judged] == ["מדידה ראשונה", "מתחת לשיא", "מתחת לשיא"]
    assert judged[2]["record_before"] == 40000 and judged[2]["delta"] == -2500
    assert [row["is_record"] for row in judged] == [True, False, False]


def test_only_a_gain_beyond_the_noise_becomes_the_new_record():
    noise = noise_in_words(40000, 40000, 50169)
    small = 40000 + int(noise) - 5
    judged = judge_against_record([run(40000), run(small), run(42000)])
    assert [row["verdict"] for row in judged] == ["מדידה ראשונה", "בתוך הרעש", "שיא חדש"]
    # העלייה הקטנה לא החליפה את השיא: המדידה השלישית עדיין נשפטת מול 40,000
    assert judged[2]["record_before"] == 40000
    assert [row["is_record"] for row in judged] == [False, False, True]


def test_small_random_gains_do_not_add_up_to_a_fake_record():
    # שלוש עליות קטנות ברצף, כל אחת בתוך הרעש: אף אחת אינה שיא, והשיא נשאר הראשון
    judged = judge_against_record([run(40000), run(40080), run(40160), run(40240)])
    assert [row["verdict"] for row in judged][1:] == ["בתוך הרעש"] * 3
    assert all(row["record_before"] == 40000 for row in judged[1:])


def test_the_same_result_as_the_record_says_so():
    assert verdicts(443, 443, words=593) == ["מדידה ראשונה", "שווה לשיא"]


def test_each_track_has_its_own_record():
    judged = judge_against_record([run(40000), run(46000, track="מנוע + תיקון"), run(42600), run(46100, track="מנוע + תיקון")])
    assert [row["verdict"] for row in judged] == ["מדידה ראשונה", "מדידה ראשונה", "שיא חדש", "בתוך הרעש"]
    assert judged[2]["record_before"] == 40000            # לא הושווה לשיא של המסלול עם התיקון


def test_a_run_is_described_by_engine_correction_and_cost():
    plain = describe_run("מהיר · daf-yomi · הכול", {"model": "ivrit-ai/whisper-large-v3-turbo-ct2"}, {})
    assert plain == {"name": "מהיר", "track": "מנוע לבדו", "engine": "המהיר הרגיל", "corrector": "בלי", "cost_per_hour": 0}
    fixed = describe_run("תיקון-יקר-מלא · daf-yomi · הכול", {"מקור": "מדויק", "model": "claude-fable-5-2"}, {})
    assert fixed["track"] == "מנוע + תיקון" and fixed["engine"] == "המדויק הרגיל" and fixed["corrector"] == "החזק ביותר"
    assert 6 < fixed["cost_per_hour"] < 7
    trained = describe_run("x · daf-yomi · הכול", {"model": "lora:night"}, {"lora:night": "מהיר + לשון הקודש"})
    assert trained["engine"] == "מהיר + לשון הקודש" and trained["track"] == "מנוע לבדו"


def test_only_full_lesson_measurements_enter_the_history_in_time_order():
    journal = [
        {"label": "ב · daf-yomi · הכול", "stamp": "2026-12-01 11:10:09", "correct": 42654, "words": 50169,
         "error_rate": 16.07, "fields": {"model": "lora:night"}},
        {"label": "ב · daf-yomi · general", "stamp": "2026-12-01 11:10:09", "correct": 18600, "words": 23241, "fields": {}},
        {"label": "קצר", "stamp": "2026-10-25 00:00:00", "correct": 272, "words": 349, "fields": {}},
        {"label": "א · daf-yomi · הכול", "stamp": "2026-11-29 15:14:00", "correct": 40733, "words": 50169,
         "error_rate": 19.82, "fields": {"model": "ivrit-ai/whisper-large-v3-ct2"}},
    ]
    rows = lesson_measurements(journal, {"lora:night": "אחרי אימון"})
    assert [row["what"] for row in rows] == ["המדויק הרגיל", "אחרי אימון"]
    assert [row["order"] for row in rows] == [1, 2]
    assert rows[1]["verdict"] == "שיא חדש" and rows[1]["delta"] == 1921


def test_the_same_engine_has_the_same_name_with_and_without_correction():
    journal = [
        {"label": "אחרי-אימון · daf-yomi · הכול", "stamp": "2026-12-01 11:10:09", "correct": 42654, "words": 50169,
         "fields": {"model": "lora:night"}},
        {"label": "אימון-ותיקון · daf-yomi · הכול", "stamp": "2026-12-01 11:33:29", "correct": 43473, "words": 50169,
         "fields": {"מקור": "אחרי-אימון", "model": "claude-haiku-5-5"}},
    ]
    rows = lesson_measurements(journal, {"lora:night": "מהיר + לשון הקודש"})
    assert rows[0]["what"] == "מהיר + לשון הקודש"
    assert rows[1]["what"] == "מהיר + לשון הקודש + תיקון זול"
