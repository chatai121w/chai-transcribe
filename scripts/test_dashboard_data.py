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
    assert plain == {"name": "מהיר", "track": "מנוע לבדו", "engine": "המהיר הרגיל", "corrector": "בלי",
                     "cost_per_hour": 0, "settings": ""}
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


# ── אחוזי הצלחה ───────────────────────────────────────────────────────
from dashboard_data import diary, real_progress, success  # noqa: E402


def test_success_is_higher_when_better_and_is_the_other_side_of_the_error():
    assert success(42654, 50169) == 85.02
    assert success(46689, 50169) > success(42654, 50169) > success(40213, 50169)
    assert success(None, 50169) is None and success(10, 0) is None


def test_every_measurement_carries_its_success_and_the_record_it_was_judged_against():
    journal = [
        {"label": "א · daf-yomi · הכול", "stamp": "2026-11-29 15:14:00", "correct": 40733, "words": 50169,
         "fields": {"model": "ivrit-ai/whisper-large-v3-ct2"}},
        {"label": "ב · daf-yomi · הכול", "stamp": "2026-12-01 11:10:09", "correct": 42654, "words": 50169,
         "fields": {"model": "lora:night"}},
    ]
    rows = lesson_measurements(journal, {"lora:night": "אחרי אימון"})
    assert rows[0]["success"] == 81.19 and rows[0]["record_success_before"] is None
    assert rows[1]["success"] == 85.02 and rows[1]["record_success_before"] == 81.19


# ── היומן לפי תאריך ───────────────────────────────────────────────────

def measured(when, track, correct, verdict, record_before=None, what="מנוע"):
    return {"when": when, "track": track, "correct": correct, "words": 50169, "verdict": verdict, "what": what,
            "success": success(correct, 50169), "record_success_before": success(record_before, 50169)}


def test_a_day_with_a_new_record_is_real_progress():
    day = [measured("2026-12-01 11:10", "מנוע לבדו", 42654, "שיא חדש", 40733, "אחרי אימון")]
    real, why, lines = real_progress(day)
    assert real == "כן" and "מנוע לבדו" in why
    assert "81.19% ← 85.02%" in lines[0] and "אחרי אימון" in lines[0]


def test_a_day_of_measurements_below_or_inside_the_record_is_not_progress():
    day = [measured("2026-12-01 11:33", "מנוע + תיקון", 43473, "מתחת לשיא", 46689),
           measured("2026-12-01 11:49", "מנוע + תיקון", 46550, "בתוך הרעש", 46689)]
    real, why, lines = real_progress(day)
    assert real == "לא" and "אף אחת לא עלתה על השיא" in why
    assert "אין שיא חדש" in lines[0] and "93.06%" in lines[0]      # השיא שמולו נשפטו


def test_the_users_example_inside_one_day_is_not_progress():
    # 80 ← 70 ← 75: המדידה האחרונה גבוהה מקודמתה, אבל השיא לא נשבר
    day = [measured("2026-12-02 10:00", "מנוע לבדו", 35000, "מתחת לשיא", 40000),
           measured("2026-12-02 11:00", "מנוע לבדו", 37500, "מתחת לשיא", 40000)]
    assert real_progress(day)[0] == "לא"


def test_a_day_without_measurements_does_not_claim_anything():
    real, why, lines = real_progress([])
    assert real == "לא נמדד" and lines == []


def test_first_measurements_are_not_called_progress_because_there_is_nothing_to_compare_to():
    day = [measured("2026-11-29 13:18", "מנוע לבדו", 40213, "מדידה ראשונה")]
    assert real_progress(day)[0] == "לא נמדד"


def test_the_diary_is_built_per_day_from_commits_lessons_and_measurements_newest_first():
    commits = [("2026-12-01", "שנייה"), ("2026-12-01", "ראשונה"), ("2026-11-30", "אתמול"), ("2026-10-25", "ישן מדי")]
    lessons = [{"stamp": "2026-12-01 12:00:00", "label": "אימון לילה", "lesson": "עובד גם בקטן", "verdict": "אומץ"},
               {"stamp": "2026-12-01 13:00:00", "label": "ריק", "lesson": ""},
               {"stamp": "2026-10-25 10:00:00", "label": "ישן", "lesson": "לא רלוונטי"}]
    rows = diary([measured("2026-12-01 11:10", "מנוע לבדו", 42654, "שיא חדש", 40733)], lessons, commits)
    assert [row["date"] for row in rows] == ["2026-12-01", "2026-11-30"]
    today = rows[0]
    assert today["real"] == "כן" and today["did"] == "ראשונה\nשנייה"          # לפי סדר הזמן
    assert today["learned"] == "אימון לילה (אומץ): עובד גם בקטן" and today["learned_count"] == 1
    assert rows[1]["real"] == "לא נמדד" and rows[1]["did"] == "אתמול"


# ── השוואת המנועים: שיעורי תורה מול עברית רגילה ──────────────────────
from dashboard_data import engines_table, general_checks_by_engine  # noqa: E402


def lesson_row(engine, correct, corrector="בלי"):
    return {"engine": engine, "corrector": corrector, "correct": correct, "words": 50169,
            "success": success(correct, 50169)}


LESSONS = [lesson_row("המהיר הרגיל", 40213), lesson_row("המדויק הרגיל", 40733),
           lesson_row("המדויק הרגיל", 46689, corrector="החזק ביותר"), lesson_row("מהיר + לשון הקודש", 42654)]
GENERAL = {"המהיר הרגיל": {"correct": 436, "words": 593, "model": "x"},
           "המדויק הרגיל": {"correct": 443, "words": 593, "model": "y"},
           "מהיר + לשון הקודש": {"correct": 444, "words": 593, "model": "lora:night"}}


def table(lessons=LESSONS, general=GENERAL, approved=("מהיר + לשון הקודש",)):
    return {row["engine"]: row for row in engines_table(lessons, general, set(approved), "המהיר הרגיל")}


def test_each_engine_shows_both_kinds_of_speech_with_the_default_first():
    rows = engines_table(LESSONS, GENERAL, {"מהיר + לשון הקודש"}, "המהיר הרגיל")
    assert rows[0]["engine"] == "המהיר הרגיל" and rows[0]["status"] == "ברירת המחדל באתר"
    trained = table()["מהיר + לשון הקודש"]
    assert trained["lessons_success"] == 85.02 and trained["general_success"] == 74.87
    assert trained["kind"] == "אומן אצלנו" and table()["המדויק הרגיל"]["kind"] == "רגיל"


def test_a_measurement_with_correction_does_not_stand_in_for_the_engine_alone():
    assert table()["המדויק הרגיל"]["lessons_correct"] == 40733       # לא 46,689 של המנוע עם התיקון


def test_ordinary_speech_within_the_noise_is_reported_as_not_harmed():
    trained = table()["מהיר + לשון הקודש"]
    assert trained["general_delta"] == 8 and trained["general_verdict"].startswith("כמו ברירת המחדל")
    assert trained["general_noise"] > 8                               # 8 מילים מתוך 593 אינן הוכחה לשיפור


def test_an_engine_that_lost_ordinary_speech_is_flagged():
    worse = {**GENERAL, "מהיר + לשון הקודש": {"correct": 380, "words": 593, "model": "lora:night"}}
    assert table(general=worse)["מהיר + לשון הקודש"]["general_verdict"] == "נמוכה מברירת המחדל"


def test_an_engine_without_an_ordinary_speech_measurement_says_so():
    missing = {name: value for name, value in GENERAL.items() if name != "מהיר + לשון הקודש"}
    row = table(general=missing)["מהיר + לשון הקודש"]
    assert row["general_verdict"] == "לא נמדדה" and row["general_success"] is None


def test_a_trained_engine_that_did_not_pass_the_gate_is_not_shown_as_available():
    assert table(approved=())["מהיר + לשון הקודש"]["status"] == "עוד לא אושר"
    assert table()["מהיר + לשון הקודש"]["status"] == "זמין לבחירה"
    assert table(approved=())["המדויק הרגיל"]["status"] == "זמין לבחירה"     # מנוע רגיל אינו צריך אישור


def test_only_full_plain_checks_count_and_the_latest_one_wins(tmp_path):
    import json
    import os
    def check(name, model, correct, words=593, extra=None, age=0):
        path = tmp_path / (name + ".json")
        path.write_text(json.dumps({"fields": {"language": "he", "model": model, "compute_type": "c", **(extra or {})},
                                    "correct": correct, "words": words}), encoding="utf-8")
        os.utime(path, (1_000_000 + age, 1_000_000 + age))
    check("ישן", "ivrit-ai/whisper-large-v3-turbo-ct2", 430, age=1)
    check("חדש", "ivrit-ai/whisper-large-v3-turbo-ct2", 436, age=2)
    check("חלקי", "ivrit-ai/whisper-large-v3-turbo-ct2", 43, words=52, age=3)
    check("ניסוי", "ivrit-ai/whisper-large-v3-turbo-ct2", 500, extra={"preset": "accurate"}, age=4)
    check("אומן", "lora:night", 444, age=5)
    found = general_checks_by_engine(str(tmp_path), {"lora:night": "מהיר + לשון הקודש"})
    assert found["המהיר הרגיל"]["correct"] == 436
    assert found["מהיר + לשון הקודש"]["correct"] == 444 and len(found) == 2


# ── המדגם הגדול של העברית הרגילה ──────────────────────────────────────
from dashboard_data import against_default, big_general_by_engine  # noqa: E402

BIG = {"המהיר הרגיל": {"correct": 33000, "words": 35096}, "המדויק הרגיל": {"correct": 33396, "words": 35096},
       "מהיר + לשון הקודש": {"correct": 32980, "words": 35096}}


def test_the_big_sample_is_read_per_engine_and_old_rows_count_as_the_accurate_engine():
    journal = [{"benchmark": "saspeech-2986", "correct": 33396, "words": 35096, "stamp": "2026-10-25 19:59:12"},
               {"benchmark": "saspeech-200", "correct": 1900, "words": 2000, "stamp": "2026-10-25 18:00:00"},
               {"benchmark": "saspeech-2986", "correct": 33000, "words": 35096, "stamp": "2026-12-01 19:00:00",
                "fields": {"model": "ivrit-ai/whisper-large-v3-turbo-ct2"}},
               {"benchmark": "saspeech-2986", "correct": 32980, "words": 35096, "stamp": "2026-12-01 19:30:00",
                "fields": {"model": "lora:night"}}]
    found = big_general_by_engine(journal, {"lora:night": "מהיר + לשון הקודש"})
    assert found["המדויק הרגיל"]["correct"] == 33396           # שורה ישנה בלי שם מנוע
    assert found["המהיר הרגיל"]["correct"] == 33000 and found["מהיר + לשון הקודש"]["correct"] == 32980
    assert len(found) == 3                                      # מדידה חלקית של 200 אמירות אינה נספרת


def test_on_the_big_sample_a_small_gap_is_inside_the_noise_and_a_real_drop_is_flagged():
    verdict, delta, noise = against_default(BIG["מהיר + לשון הקודש"], BIG["המהיר הרגיל"], False)
    assert delta == -20 and 100 < noise < 130 and verdict.startswith("כמו ברירת המחדל")
    dropped = {"correct": 32500, "words": 35096}
    assert against_default(dropped, BIG["המהיר הרגיל"], False)[0] == "נמוכה מברירת המחדל"
    # אותו הפרש של חמש מאות מילים היה נבלע ברעש של המדגם הקטן; כאן הוא נתפס
    assert against_default(BIG["המדויק הרגיל"], BIG["המהיר הרגיל"], False)[0] == "גבוהה מברירת המחדל"


def test_missing_big_measurements_are_named_and_not_guessed():
    assert against_default(None, BIG["המהיר הרגיל"], False)[0] == "עוד לא נמדדה"
    assert against_default(BIG["המדויק הרגיל"], None, False)[0] == "ברירת המחדל עוד לא נמדדה"
    assert against_default(None, None, True)[0] == "עוד לא נמדדה"
    assert against_default(BIG["המהיר הרגיל"], BIG["המהיר הרגיל"], True)[0] == "נקודת הייחוס"


def test_the_engines_table_carries_the_big_sample_next_to_the_small_one():
    rows = {row["engine"]: row for row in engines_table(LESSONS, GENERAL, {"מהיר + לשון הקודש"}, "המהיר הרגיל", BIG)}
    trained = rows["מהיר + לשון הקודש"]
    assert trained["big_success"] == success(32980, 35096) and trained["big_delta"] == -20
    assert trained["general_delta"] == 8                        # המדגם הקטן נשאר לצדו
    only_small = {row["engine"]: row for row in engines_table(LESSONS, GENERAL, set(), "המהיר הרגיל")}
    assert only_small["מהיר + לשון הקודש"]["big_verdict"] == "עוד לא נמדדה"


# ── הגדרות פענוח שאינן ברירת המחדל ────────────────────────────────────
from dashboard_data import settings_note  # noqa: E402


def test_default_settings_have_no_note_and_changed_ones_are_named_in_hebrew():
    assert settings_note({"language": "he", "model": "m", "compute_type": "c"}) == ""
    note = settings_note({"model": "m", "fast_mode": "0", "no_condition_on_previous": "0",
                          "compression_ratio_threshold": "2.8", "vad_filter": "0", "beam_size": "5"})
    assert note == "תמלול רציף, עם הקשר מהקטע הקודם, סף דחיסה 2.8, בלי גלאי הדיבור, רוחב חיפוש 5"
    assert "preset=accurate" in settings_note({"preset": "accurate"})         # הגדרה לא מוכרת אינה נעלמת


def test_a_measurement_with_other_settings_is_labelled_and_does_not_replace_the_engines_row():
    journal = [
        {"label": "א · daf-yomi · הכול", "stamp": "2026-12-01 11:10:09", "correct": 42654, "words": 50169,
         "fields": {"model": "lora:night"}},
        {"label": "פענוח-רציף · daf-yomi · הכול", "stamp": "2026-12-01 21:00:00", "correct": 43100, "words": 50169,
         "fields": {"model": "lora:night", "fast_mode": "0"}},
    ]
    rows = lesson_measurements(journal, {"lora:night": "מהיר + לשון הקודש"})
    assert rows[1]["what"] == "מהיר + לשון הקודש · תמלול רציף" and rows[1]["verdict"] == "שיא חדש"
    table = {row["engine"]: row for row in engines_table(rows, {}, set(), "המהיר הרגיל")}
    assert table["מהיר + לשון הקודש"]["lessons_correct"] == 42654              # השורה של המנוע: בהגדרות הרגילות


def test_a_correction_with_a_second_witness_is_not_shown_under_the_old_record_name():
    names = {"מהיר-אחרי-אימון-לילה": "מהיר + לשון הקודש"}
    alone = describe_run("א · daf-yomi · הכול", {"מקור": "מדויק", "model": "claude-fable-5-2"}, names)
    both = describe_run("ב · daf-yomi · הכול", {"מקור": "מדויק", "model": "claude-fable-5-2",
                                               "עד שני": "מהיר-אחרי-אימון-לילה"}, names)
    assert both["engine"] != alone["engine"]              # אחרת שתי שיטות שונות נראות בלוח כאותה מדידה
    assert "המדויק הרגיל" in both["engine"] and "מהיר + לשון הקודש" in both["engine"]
    assert both["corrector"] == alone["corrector"] and both["track"] == alone["track"]


def test_slow_processing_is_shown_at_half_the_cost():
    now = describe_run("א · daf-yomi · הכול", {"מקור": "מדויק", "model": "claude-fable-5-2"}, {})
    later = describe_run("ב · daf-yomi · הכול", {"מקור": "מדויק", "model": "claude-fable-5-2",
                                                "עיבוד": "לא דחוף"}, {})
    assert later["cost_per_hour"] == round(now["cost_per_hour"] / 2, 2)
    assert "חצי מחיר" in later["settings"] and now["settings"] == ""


def test_big_test_judges_against_the_record_not_the_previous_run(tmp_path):
    """80 ← 70 ← 75: המדידה השלישית עלתה על הקודמת, אבל היא מתחת לשיא — ולא התקדמות."""
    import json as _json
    from dashboard_data import big_test_measurements
    for name, when, correct in (("א", "2026-12-06 01:00", 8000), ("ב", "2026-12-06 02:00", 7000), ("ג", "2026-12-06 03:00", 7500)):
        (tmp_path / f"{name}.json").write_text(_json.dumps({"label": name, "when": when, "words": 10000, "correct": correct,
                                                             "lenient": correct, "lessons": 23}, ensure_ascii=False), encoding="utf-8")
    rows = big_test_measurements(str(tmp_path))
    assert [row["verdict"] for row in rows] == ["מדידה ראשונה", "מתחת לשיא", "מתחת לשיא"]
    assert rows[2]["record_success_before"] == 80.0 and rows[0]["is_record"]


def test_the_first_day_of_a_new_test_is_a_baseline_not_progress():
    day = [{"track": "המבחן הגדול · מנוע לבדו", "verdict": "מדידה ראשונה", "correct": 80, "success": 80.0, "what": "א",
            "record_success_before": None},
           {"track": "המבחן הגדול · מנוע לבדו", "verdict": "שיא חדש", "correct": 85, "success": 85.0, "what": "ב",
            "record_success_before": 80.0}]
    real, why, lines = real_progress(day)
    assert real != "כן" and "נקודת הפתיחה" in lines[0]


def test_quick_runs_judged_by_method_and_rerun_repairs_the_cut_lesson(tmp_path):
    """ניסוי מהיר: שיטה עם עד אחד אינה מושווית לשיא של שני עדים, והרצה חוזרת מחליפה שיעור שנקטע."""
    import json as _json
    from dashboard_data import QUICK_LESSONS, quick_measurements

    def save(label, scores, fields, cut=()):
        folder = tmp_path / label
        folder.mkdir()
        for name in scores:
            (folder / f"{name}.json").write_text(_json.dumps({"truncated": int(name in cut)}), encoding="utf-8")
        (folder / "summary-partial.json").write_text(_json.dumps({
            "label": label, "fields": fields, "all": {"words": 300},
            "lessons": [{"lesson": name, "score": {"correct": value}} for name, value in scores.items()]},
            ensure_ascii=False), encoding="utf-8")
    one = {}
    two = {"עד שני": "x"}
    save("בסיס", dict.fromkeys(QUICK_LESSONS, 90), one)
    save("שני-עדים", dict.fromkeys(QUICK_LESSONS, 95), two)
    save("ניסוי", {QUICK_LESSONS[0]: 10, QUICK_LESSONS[1]: 92, QUICK_LESSONS[2]: 92}, one, cut={QUICK_LESSONS[0]})
    save("ניסוי-חוזר", {QUICK_LESSONS[0]: 92}, one)
    # שיעור שלא נקטע, או הרצה חוזרת בהגדרות אחרות — לא מחליפים: זו הייתה בחירה של התוצאה הטובה
    save("אחר", {QUICK_LESSONS[0]: 80, QUICK_LESSONS[1]: 80, QUICK_LESSONS[2]: 80}, one)
    save("אחר-חוזר", {QUICK_LESSONS[0]: 99}, one)
    rows = {row["name"]: row for row in quick_measurements(str(tmp_path))}
    assert rows["ניסוי"]["correct"] == 276 and "הורץ שוב" in rows["ניסוי"]["note"]
    assert rows["שני-עדים"]["verdict"] == "מדידה ראשונה"
    assert "ניסוי-חוזר" not in rows
    assert rows["אחר"]["correct"] == 240 and not rows["אחר"]["note"]


# ── שיעורים שהמנוע לא ראה (06.12.2026) ──────────────────────────────────────

def _unseen_run(root, name, model, engine, stamp, per_lesson):
    import json as _json
    folder = root / name
    folder.mkdir(parents=True)
    lessons = [{"lesson": lesson, "score": {"correct": correct, "words": 100}} for lesson, correct in per_lesson.items()]
    total = {"correct": sum(per_lesson.values()), "words": 100 * len(per_lesson), "lessons": len(per_lesson), "speed": 5.0}
    (folder / "summary.json").write_text(_json.dumps({"label": name, "stamp": stamp, "all": total, "lessons": lessons,
                                                      "fields": {"model": model, "engine": engine}}, ensure_ascii=False),
                                         encoding="utf-8")


def test_unseen_counts_only_server_runs_and_compares_lesson_by_lesson(tmp_path):
    from dashboard_data import UNSEEN_TRACK, unseen_measurements
    _unseen_run(tmp_path, "ישיר", "x", "direct", "2026-12-02 10:00", {"a": 99, "b": 99, "c": 99})
    _unseen_run(tmp_path, "שרת-ישן", "lora:a", "server", "2026-12-03 10:00", {"a": 80, "b": 80, "c": 80})
    _unseen_run(tmp_path, "שרת-חדש", "lora:b", "server", "2026-12-06 10:00", {"a": 90, "b": 85, "c": 79})
    rows = unseen_measurements(str(tmp_path), {"lora:a": "מאומן א", "lora:b": "מאומן ב"})
    assert [row["name"] for row in rows] == ["שרת-ישן", "שרת-חדש"]          # המדידה הישירה רצה מוחלשת — לא נספרת
    assert rows[0]["verdict"] == "מדידה ראשונה" and rows[0]["track"] == UNSEEN_TRACK
    newer = rows[1]
    assert newer["record_name"] == "מאומן א" and newer["lessons_up"] == 2 and newer["lessons_down"] == 1
    assert newer["delta"] == 14 and "per_lesson" not in newer
