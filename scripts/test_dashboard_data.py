# -*- coding: utf-8 -*-
"""בדיקות לנתוני לוח המצב. העיקר: כל מדידה נשפטת מול השיא ההיסטורי, לא מול הקודמת."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dashboard_data import (  # noqa: E402
    add_lenient_ruler, describe_run, judge_against_record, lesson_measurements, noise_in_words, training_runs,
)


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


def test_the_lenient_ruler_has_its_own_record_and_is_never_mixed_with_the_strict_one():
    rows = [{"name": "א", "track": "מנוע לבדו", "correct": 40000, "words": 50169},
            {"name": "ב", "track": "מנוע לבדו", "correct": 39000, "words": 50169},
            {"name": "ג", "track": "מנוע לבדו", "correct": 39500, "words": 50169}]
    lenient = {"א": 41000, "ב": 40100, "ג": 40600}
    add_lenient_ruler(rows, lenient.get)
    assert [row["lenient_verdict"] for row in rows] == ["מדידה ראשונה", "מתחת לשיא", "מתחת לשיא"]
    assert rows[2]["lenient_delta"] == -400                 # מול 41,000 של אותו סרגל, לא מול 40,000
    assert rows[0]["correct"] == 40000                      # הסרגל הרגיל לא השתנה


def test_a_run_whose_saved_text_is_missing_is_marked_and_does_not_shift_the_others():
    rows = [{"name": "א", "track": "מנוע לבדו", "correct": 40000, "words": 50169},
            {"name": "חסר", "track": "מנוע לבדו", "correct": 41000, "words": 50169},
            {"name": "ג", "track": "מנוע לבדו", "correct": 42000, "words": 50169}]
    add_lenient_ruler(rows, {"א": 41000, "ג": 43000}.get)
    assert rows[1]["lenient_verdict"] == "לא חושב" and rows[1]["lenient_correct"] is None
    assert rows[2]["lenient_verdict"] == "שיא חדש" and rows[2]["lenient_correct"] == 43000


def test_training_runs_show_progress_and_a_run_that_is_still_waiting(tmp_path):
    import json
    done = tmp_path / "night-20261201-0221"
    done.mkdir()
    (done / "progress.json").write_text(json.dumps({
        "status": "training", "current_step": 273, "total_steps": 546, "dataset_size": 2898,
        "wer_before": 29.77, "updated_at": 1796090000}), encoding="utf-8")
    waiting = tmp_path / "night-20261201-1215"
    waiting.mkdir()
    (waiting / "night_status.json").write_text(json.dumps({"time": 1796120000, "text": "ממתין: המחשב אינו מחובר לחשמל"}),
                                              encoding="utf-8")
    (tmp_path / "night-empty").mkdir()                       # תיקייה ריקה אינה ריצה
    rows = training_runs(str(tmp_path), {})
    assert [row["job"] for row in rows] == ["night-20261201-0221", "night-20261201-1215"]
    assert rows[0]["percent"] == 50 and rows[0]["status"] == "מאמן עכשיו" and rows[0]["started"] == "2026-12-01 02:21"
    assert rows[0]["lessons_after"] is None                  # עוד לא נמדד על שיעורים מלאים
    assert rows[1]["status"] == "ממתין להתחלה" and rows[1]["percent"] == 0
    assert "חשמל" in rows[1]["note"]
