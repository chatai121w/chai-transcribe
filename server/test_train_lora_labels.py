# -*- coding: utf-8 -*-
"""בדיקות לבחירת מה שהמנוע לומד להפיק: טקסט נקי, או טקסט עם סימוני זמן."""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from train_lora import (  # noqa: E402
    MAX_LABEL_TOKENS, label_ids, latest_checkpoint, planned_warmup_steps, retry_on_memory_error,
    should_stop_now, wants_timestamps,
)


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


# ── חימום ─────────────────────────────────────────────────────────────

def test_warmup_is_a_tenth_of_the_update_steps_not_of_the_clips():
    # 2,898 קטעים במנה של 2 עם צבירה של 8 הם 182 צעדי עדכון. החישוב הישן נתן 144
    # צעדי חימום — 80 אחוז מהאימון. הנכון: עשירית.
    assert planned_warmup_steps(2898, 2, 8, 1) == 18
    assert planned_warmup_steps(2898, 2, 8, 2) == 36


def test_warmup_is_never_zero_and_never_crashes_on_odd_input():
    assert planned_warmup_steps(4, 2, 2, 1) == 1
    assert planned_warmup_steps(0, 2, 8, 1) == 1
    assert planned_warmup_steps(100, 0, 0, 0) == 10


# ── עצירה מסודרת ──────────────────────────────────────────────────────

def test_training_runs_freely_when_no_limit_was_set():
    assert not should_stop_now(started_at=0, now=999_999, max_hours=0, stop_file_exists=False)


def test_training_stops_once_the_time_budget_is_used_up():
    assert not should_stop_now(started_at=0, now=3599, max_hours=1, stop_file_exists=False)
    assert should_stop_now(started_at=0, now=3600, max_hours=1, stop_file_exists=False)


def test_a_stop_request_wins_even_with_time_left():
    assert should_stop_now(started_at=0, now=10, max_hours=8, stop_file_exists=True)


# ── מחסור רגעי בזיכרון ────────────────────────────────────────────────

def test_a_passing_memory_shortage_does_not_kill_the_training():
    calls, waits = [], []

    def action():
        calls.append(1)
        if len(calls) < 3:
            raise MemoryError("Unable to allocate 1.83 MiB")     # כך נפל האימון הראשון
        return "קטע"

    assert retry_on_memory_error(action, wait_seconds=20, sleep=waits.append) == "קטע"
    assert len(calls) == 3 and waits == [20, 20]


def test_a_lasting_memory_shortage_is_still_reported():
    def action():
        raise MemoryError("אין זיכרון")
    try:
        retry_on_memory_error(action, attempts=3, sleep=lambda _: None)
    except MemoryError:
        return
    raise AssertionError("מחסור מתמשך חייב לעלות כשגיאה")


def test_other_errors_are_not_retried():
    calls = []

    def action():
        calls.append(1)
        raise FileNotFoundError("אין קובץ")
    try:
        retry_on_memory_error(action, sleep=lambda _: None)
    except FileNotFoundError:
        assert len(calls) == 1
        return
    raise AssertionError


# ── המשך מנקודת ביניים ────────────────────────────────────────────────

def test_the_most_advanced_complete_checkpoint_is_chosen(tmp_path):
    for step in (25, 182, 100):
        folder = tmp_path / f"checkpoint-{step}"
        folder.mkdir()
        (folder / "trainer_state.json").write_text("{}")
    assert latest_checkpoint(tmp_path).endswith("checkpoint-182")     # לפי מספר, לא לפי סדר אותיות


def test_a_half_written_checkpoint_is_skipped(tmp_path):
    good = tmp_path / "checkpoint-50"
    good.mkdir()
    (good / "trainer_state.json").write_text("{}")
    (tmp_path / "checkpoint-75").mkdir()                              # נקטע באמצע השמירה
    assert latest_checkpoint(tmp_path).endswith("checkpoint-50")


def test_no_checkpoint_means_start_from_the_beginning(tmp_path):
    assert latest_checkpoint(tmp_path) is None
    assert latest_checkpoint(tmp_path / "אין-כזו") is None


# ── השהיה באמצע האימון ────────────────────────────────────────────────
from train_lora import should_pause_now  # noqa: E402


def test_training_pauses_once_when_asked_and_not_otherwise():
    assert should_pause_now(pause_file_exists=True, already_pausing=False)
    assert not should_pause_now(pause_file_exists=False, already_pausing=False)
    assert not should_pause_now(pause_file_exists=True, already_pausing=True)     # לא שומרים פעמיים


def test_the_end_of_pass_measurement_is_skipped_only_when_stopping_in_the_middle():
    from train_lora import skip_epoch_end_work
    assert skip_epoch_end_work(pausing=True, stopping_early=False)       # השהיה: לפנות את הכרטיס מיד
    assert skip_epoch_end_work(pausing=False, stopping_early=True)       # עצירה: מדידה סופית באה מיד אחר כך
    assert not skip_epoch_end_work(pausing=False, stopping_early=False)  # סוף מעבר רגיל: מודדים כרגיל
