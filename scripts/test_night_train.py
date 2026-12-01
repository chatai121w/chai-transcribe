# -*- coding: utf-8 -*-
"""בדיקות לחישובים של אימון הלילה. אף בדיקה אינה נוגעת בכרטיס המסך."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from night_train import (  # noqa: E402
    battery_needs_stop, hours_until, is_out_of_memory, next_move, parse_gpu_state, resources_ready,
    summary_text, training_budget,
)


def test_hours_until_a_time_later_tonight_and_tomorrow_morning():
    evening = dt.datetime(2026, 11, 30, 23, 0)
    assert hours_until(evening, "23:30") == 0.5
    assert hours_until(evening, "06:30") == 7.5          # עובר את חצות
    assert hours_until(evening, "23:00") == 24.0         # אותה שעה בדיוק — מחר


def test_time_is_kept_aside_for_finishing():
    assert training_budget(7.5) == 6.5
    assert training_budget(0.5) == 0.0                   # לא יוצא מספר שלילי


def test_the_card_report_is_read_into_numbers():
    state = parse_gpu_state("3480, 4431, 8151, 29.64, 1400, 69, 97")
    assert state["free_mb"] == 3480 and state["total_mb"] == 8151
    assert state["power_w"] == 29.64 and state["clock_mhz"] == 1400


def test_an_unexpected_card_report_does_not_crash():
    assert parse_gpu_state("") == {}
    assert parse_gpu_state("something else entirely") == {}
    assert parse_gpu_state("1, 2, 3, [N/A], 5, 6, 7")["power_w"] is None


def test_out_of_memory_is_recognised_and_other_errors_are_not():
    assert is_out_of_memory("torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 20 MiB")
    assert not is_out_of_memory("FileNotFoundError: train.jsonl")
    assert not is_out_of_memory(None)


def test_training_stops_only_on_a_real_low_battery_reading():
    assert battery_needs_stop(8.0, True, 12.0)
    assert not battery_needs_stop(40.0, True, 12.0)
    assert not battery_needs_stop(None, None, 12.0)      # בלי קריאה לא עוצרים לשווא


DONE = {"status": "done", "dataset_size": 2898, "eval_sample_count": 102, "current_step": 150,
        "total_steps": 543, "wer_before": 22.4, "wer_after": 15.1, "stopped_early": True,
        "ct2_model_path": "server/lora_runs/jobs/x/ct2", "adapter_path": "server/lora_runs/jobs/x/adapter"}


def test_the_morning_summary_reports_an_improvement_with_both_numbers():
    text = summary_text(DONE, (2, 8), [])
    assert "22.40%" in text and "15.10%" in text
    assert "שיפור של 7.30 נקודות" in text
    assert "נעצר בצורה מסודרת" in text
    assert "אין להחליף" in text                          # ההסתייגות תמיד מופיעה


def test_the_morning_summary_says_plainly_when_the_engine_got_worse():
    text = summary_text({**DONE, "wer_after": 25.0}, (2, 8), [])
    assert "נסיגה של 2.60 נקודות" in text and "שיפור" not in text


def test_a_tiny_difference_is_not_reported_as_an_improvement():
    text = summary_text({**DONE, "wer_after": 22.1}, (2, 8), [])
    assert "אין שינוי של ממש" in text


def test_the_morning_summary_reports_a_failure_with_its_reason():
    text = summary_text({"status": "failed", "error": "CUDA out of memory"}, (1, 16), [])
    assert "לא הסתיים כראוי" in text and "CUDA out of memory" in text and "שיפור" not in text


def test_the_summary_includes_the_card_and_battery_when_they_were_recorded():
    samples = [{"gpu": {"power_w": 30.0, "clock_mhz": 1400.0}, "battery": 80.0},
               {"gpu": {"power_w": 20.0, "clock_mhz": 1000.0}, "battery": 35.0}]
    text = summary_text(DONE, (2, 8), samples)
    assert "הספק ממוצע 25 ואט" in text and "תדר ממוצע 1200" in text
    assert "התחילה ב-80% והסתיימה ב-35%" in text


def test_the_summary_warns_when_the_card_was_throttled_all_night():
    samples = [{"gpu": {"power_w": 8.0, "clock_mhz": 180.0}, "battery": 80.0}] * 5
    text = summary_text(DONE, (1, 16), samples)
    assert "הכרטיס היה חנוק" in text and "מגבלה של המחשב" in text


def test_no_throttle_warning_when_the_card_ran_at_a_fair_speed():
    samples = [{"gpu": {"power_w": 30.0, "clock_mhz": 1400.0}, "battery": 80.0}] * 5
    assert "חנוק" not in summary_text(DONE, (2, 8), samples)


def test_training_waits_for_both_the_card_and_the_computer_memory():
    assert resources_ready(6500, 8.0, 6000, 5.0)
    assert not resources_ready(2600, 8.0, 6000, 5.0)     # הכרטיס תפוס
    assert not resources_ready(6500, 4.2, 6000, 5.0)     # הזיכרון תפוס — כך נכשלה ההפעלה הראשונה


def test_training_does_not_start_on_battery_and_starts_once_plugged_in():
    # כך נכשלה הפעלה ב-01.12: המחשב היה על סוללה, והתסריט סירב במקום להמתין
    assert not resources_ready(6500, 8.0, 6000, 5.0, plugged=False)
    assert resources_ready(6500, 8.0, 6000, 5.0, plugged=True)
    assert resources_ready(6500, 8.0, 6000, 5.0, plugged=None)      # מחשב בלי סוללה


# ── מה עושים אחרי כל ניסיון ───────────────────────────────────────────

def move(**over):
    base = dict(done=False, error="", plan_index=0, plan_count=2, resumes=0, max_resumes=8,
                hours_left=2.0, has_checkpoint=True)
    return next_move(**{**base, **over})


def test_success_ends_the_night():
    assert move(done=True) == "סיום"


def test_a_passing_crash_is_resumed_from_the_checkpoint():
    # כך נפל האימון הראשון: מחסור רגעי בזיכרון המחשב, אחרי שעה של עבודה
    assert move(error="Unable to allocate 1.83 MiB for an array") == "המשך"


def test_card_memory_shortage_moves_to_the_smaller_batch_not_to_a_blind_retry():
    assert move(error="CUDA out of memory") == "מנה קטנה"


def test_card_memory_shortage_on_the_smallest_batch_closes_what_was_learned():
    assert move(error="CUDA out of memory", plan_index=1) == "סגירה"
    assert move(error="CUDA out of memory", plan_index=1, has_checkpoint=False) == "ויתור"


def test_repeated_crashes_stop_after_the_allowed_number_and_keep_the_result():
    assert move(error="משהו", resumes=8) == "סגירה"


def test_no_time_left_closes_what_was_learned_instead_of_starting_again():
    assert move(error="משהו", hours_left=0.1) == "סגירה"
    assert move(error="משהו", hours_left=0.1, has_checkpoint=False) == "ויתור"
