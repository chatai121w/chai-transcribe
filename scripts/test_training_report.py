# -*- coding: utf-8 -*-
"""בדיקות לדוח ההתקדמות של האימון. הדוח נבנה מנתונים בלבד, בלי כרטיס ובלי רשת."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from training_report import (  # noqa: E402
    build_report, explain_error, finish_estimate, measurements, parse_log, script_note,
    seconds_per_step, translate,
)

LOG = """
  0%|          | 0/102 [00:00<?, ?it/s]PROGRESS [02:26:56] eval_loss=0.5555 eval_wer=29.77 eval_cer=13.29
PROGRESS [02:26:56] Baseline  WER=29.77%  CER=13.30%
PROGRESS [02:26:57] Training started — 546 steps planned
PROGRESS [02:29:21] loss=0.61 learning_rate=1.8e-05
PROGRESS [02:31:41] loss=0.52 learning_rate=3.7e-05
PROGRESS [03:14:36] eval_loss=0.3050 eval_wer=27.25 eval_cer=12.12
PROGRESS [03:21:47] ❌ FAILED: Unable to allocate 1.83 MiB for an array with shape (480000,)
"""
NOW = dt.datetime(2026, 12, 1, 3, 30)


def test_progress_lines_are_found_even_after_a_progress_bar():
    lines = parse_log(LOG)
    assert lines[0] == ("02:26:56", "eval_loss=0.5555 eval_wer=29.77 eval_cer=13.29")
    assert len(lines) == 7


def test_measurements_are_named_in_order_and_compared_to_the_start():
    rows = measurements(parse_log(LOG))
    assert [row["name"] for row in rows] == ["לפני האימון", "אחרי מעבר 1"]
    assert rows[0]["wer"] == 29.77 and rows[1]["wer"] == 27.25


def test_the_final_measurement_that_repeats_the_last_one_is_not_listed_twice():
    doubled = LOG + "PROGRESS [03:20:00] eval_loss=0.3050 eval_wer=27.25 eval_cer=12.12\n"
    assert len(measurements(parse_log(doubled))) == 2


def test_the_pace_is_measured_between_reports_ten_steps_apart():
    assert seconds_per_step(parse_log(LOG)) == 14.0          # 140 שניות בין שני דיווחים


def test_the_pace_is_not_measured_across_a_crash_and_a_restart():
    restarted = LOG + ("PROGRESS [03:45:00] Resuming from checkpoint-200 — kept\n"
                       "PROGRESS [03:47:00] loss=0.3 learning_rate=1e-5\n")
    assert seconds_per_step(parse_log(restarted)) is None    # דיווח יחיד אחרי ההמשך — אין עדיין קצב


def test_log_messages_are_shown_in_hebrew_and_unknown_ones_are_dropped():
    assert translate("Baseline  WER=29.77%  CER=13.30%") == "שיעור השגיאה לפני האימון: 29.77%"
    assert translate("Resuming from checkpoint-182 — the baseline measured earlier is kept") \
        == "ממשיך מנקודת הביניים של צעד 182"
    assert "הזיכרון של המחשב אזל" in translate("❌ FAILED: Unable to allocate 1.83 MiB for an array")
    assert translate("loss=0.61 learning_rate=1.8e-05") == ""


def test_errors_are_explained_in_plain_words():
    assert "כרטיס המסך" in explain_error("CUDA out of memory. Tried to allocate")
    assert "הכונן מלא" in explain_error("OSError: [Errno 28] No space left on device")


def test_finish_time_is_estimated_only_while_training():
    training = {"status": "training", "current_step": 246, "total_steps": 546}
    assert finish_estimate(training, 12.0, NOW) == "04:30"   # 300 צעדים × 12 שניות = שעה
    assert finish_estimate({**training, "status": "failed"}, 12.0, NOW) == ""
    assert finish_estimate(training, None, NOW) == ""


def test_the_page_is_hebrew_right_to_left_with_the_numbers_that_matter():
    page = build_report("night-x", {"status": "training", "current_step": 212, "total_steps": 546,
                                    "current_epoch": 1.17}, LOG, {"disk_free_gb": 11.0}, NOW)
    assert 'dir="rtl"' in page and 'lang="he"' in page
    assert "212 מתוך 546" in page and "29.77%" in page and "27.25%" in page
    assert "-2.52 נקודות" in page
    assert "בכונן הראשי נשארו" not in page                   # יש מספיק מקום — בלי אזהרה


def test_a_nearly_full_disk_is_warned_about():
    page = build_report("night-x", {"status": "training"}, LOG, {"disk_free_gb": 1.9}, NOW)
    assert "בכונן הראשי נשארו 1.9 גיגה" in page


def test_a_waiting_script_is_shown_as_waiting_and_not_as_a_crash():
    page = build_report("night-x", {"status": "failed", "error": "Unable to allocate"}, LOG,
                        {"disk_free_gb": 8.0}, NOW, note="ממתין: בכרטיס 1993 מגה פנויים (נדרשים 3300)")
    assert "ממתין שיתפנה מקום" in page and "האימון נפל" not in page
    assert "1993 מגה" in page


def test_a_crash_with_no_live_script_is_shown_as_a_crash():
    page = build_report("night-x", {"status": "failed", "error": "Unable to allocate"}, LOG,
                        {"disk_free_gb": 8.0}, NOW)
    assert "האימון נפל" in page


def test_an_old_note_from_a_script_that_stopped_is_not_shown():
    assert script_note({"time": 1000.0, "text": "ממתין"}, now_ts=1100.0) == "ממתין"
    assert script_note({"time": 1000.0, "text": "ממתין"}, now_ts=5000.0) == ""
    assert script_note(None, now_ts=5000.0) == ""
