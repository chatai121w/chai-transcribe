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


# ── השהיה והמשך ───────────────────────────────────────────────────────
import json  # noqa: E402

from night_train import (  # noqa: E402
    latest_job, pause_file, request_continue, request_pause, script_is_alive, wait_while_paused,
)


def test_a_pause_is_not_a_crash_and_is_not_counted_as_one():
    assert move(paused=True) == "השהיה"
    assert move(paused=True, resumes=8, hours_left=0.0, error="משהו") == "השהיה"   # גם בלי ניסיונות ובלי זמן
    assert move(paused=True, error="CUDA out of memory") == "השהיה"               # ואינה מקטינה את המנה


def make_job(root, name, status=None, alive=True, now=1000.0):
    job = root / name
    job.mkdir()
    if status:
        (job / "progress.json").write_text(json.dumps({"status": status}), encoding="utf-8")
    (job / "night_status.json").write_text(json.dumps({"time": now if alive else now - 5000, "text": "x"}),
                                           encoding="utf-8")
    return str(job)


def test_the_latest_run_is_chosen_by_its_date_in_the_name(tmp_path):
    make_job(tmp_path, "night-20261201-0221")
    newest = make_job(tmp_path, "night-20261201-1215")
    (tmp_path / "psalm_other").mkdir()
    assert latest_job(str(tmp_path)) == newest
    assert latest_job(str(tmp_path / "missing")) is None


def test_asking_to_pause_leaves_a_request_the_training_sees(tmp_path):
    job = make_job(tmp_path, "night-a", status="training")
    answer = request_pause(job, now=1000.0)
    assert os.path.exists(pause_file(job)) and "נשמר" in answer and "כרטיס המסך מתפנה" in answer


def test_a_finished_training_is_not_paused(tmp_path):
    job = make_job(tmp_path, "night-a", status="done")
    assert "כבר הסתיים" in request_pause(job, now=1000.0)
    assert not os.path.exists(pause_file(job))


def test_asking_to_continue_removes_the_request(tmp_path):
    job = make_job(tmp_path, "night-a", status="paused")
    request_pause(job, now=1000.0)
    answer = request_continue(job, now=1000.0)
    assert not os.path.exists(pause_file(job)) and "מאותה נקודה" in answer
    assert "אינו מושהה" in request_continue(job, now=1000.0)          # בקשה שנייה אינה מבטיחה דבר


def test_the_user_is_told_when_the_script_itself_is_not_running(tmp_path):
    # אחרי הפעלה מחדש של המחשב התסריט אינו רץ: "המשך" לבדו לא יעשה דבר, וצריך לומר זאת
    job = make_job(tmp_path, "night-a", status="paused", alive=False)
    assert not script_is_alive(job, now=1000.0)
    assert "אינו פועל" in request_pause(job, now=1000.0)
    answer = request_continue(job, now=1000.0)
    assert "אינו פועל" in answer and "לא מההתחלה" in answer


def test_waiting_ends_when_the_request_is_removed_and_keeps_the_status_fresh(tmp_path):
    job = make_job(tmp_path, "night-a", status="paused")
    request_pause(job, now=1000.0)
    ticks, naps = [], []

    def nap(seconds):
        naps.append(seconds)
        if len(naps) == 3:
            os.remove(pause_file(job))          # המשתמש ביקש להמשיך

    wait_while_paused(job, sleep=nap, on_tick=lambda: ticks.append(1), tick_seconds=30)
    assert len(naps) == 3 and len(ticks) == 3


def test_waiting_returns_at_once_when_nothing_was_paused(tmp_path):
    job = make_job(tmp_path, "night-a", status="training")
    wait_while_paused(job, sleep=lambda seconds: (_ for _ in ()).throw(AssertionError("לא היה צריך להמתין")))


def test_the_pause_and_continue_commands_act_on_the_latest_run_and_tell_the_user(tmp_path, monkeypatch):
    import night_train
    job = make_job(tmp_path, "night-20261201-1215", status="training", now=__import__("time").time())
    said = []
    monkeypatch.setattr(night_train, "JOBS_DIR", str(tmp_path))
    monkeypatch.setattr(night_train, "tell_user", said.append)
    monkeypatch.setattr(sys, "argv", ["night_train.py", "--pause"])
    assert night_train.main() == 0
    assert os.path.exists(pause_file(job)) and "נשמר" in said[-1]
    monkeypatch.setattr(sys, "argv", ["night_train.py", "--continue"])
    assert night_train.main() == 0
    assert not os.path.exists(pause_file(job)) and "מאותה נקודה" in said[-1]


def test_the_commands_say_so_when_there_is_no_run_at_all(tmp_path, monkeypatch):
    import night_train
    said = []
    monkeypatch.setattr(night_train, "JOBS_DIR", str(tmp_path))
    monkeypatch.setattr(night_train, "tell_user", said.append)
    monkeypatch.setattr(sys, "argv", ["night_train.py", "--pause"])
    assert night_train.main() == 2 and "לא נמצאה" in said[-1]


def test_the_script_counts_as_alive_during_a_long_silent_training(tmp_path):
    # כך נכשלה הבדיקה החיה: בזמן אימון התסריט לא כתב דבר, ונחשב "לא פועל"
    from night_train import keep_status_fresh
    job = make_job(tmp_path, "night-a", status="training", alive=False, now=1000.0)
    assert not script_is_alive(job, now=1000.0)
    keep_status_fresh(os.path.join(job, "night_status.json"), now=1000.0)
    assert script_is_alive(job, now=1000.0)
    saved = json.load(open(os.path.join(job, "night_status.json"), encoding="utf-8"))
    assert saved["text"] == "x"                               # המשפט עצמו לא השתנה
    assert "כחצי דקה" in request_pause(job, now=1000.0)       # וההודעה למשתמש היא הנכונה


def test_refreshing_a_missing_status_file_does_nothing(tmp_path):
    from night_train import keep_status_fresh
    keep_status_fresh(str(tmp_path / "missing.json"), now=1.0)
    assert not (tmp_path / "missing.json").exists()


# ── פינוי אוטומטי של כרטיס המסך ──────────────────────────────────────
from night_train import (  # noqa: E402
    YIELD_MARGIN_MB, can_take_card_back, pause_is_automatic, should_yield_card, with_measurement,
)


def test_the_card_is_given_up_only_after_two_low_readings_in_a_row():
    assert should_yield_card([250, 180], floor_mb=400)
    assert not should_yield_card([180], floor_mb=400)               # קריאה בודדת יכולה להיות רגעית
    assert not should_yield_card([250, 900], floor_mb=400)          # התאושש
    assert not should_yield_card([900, 250], floor_mb=400)
    assert not should_yield_card([None, 100], floor_mb=400)         # קריאה שנכשלה אינה "נמוכה"


def test_giving_up_the_card_can_be_switched_off():
    assert not should_yield_card([10, 10], floor_mb=0)


def test_training_returns_only_with_room_to_spare_so_it_does_not_flap():
    assert not can_take_card_back(3300, need_mb=3300)               # בדיוק מה שנדרש: יחזור ויושהה מיד
    assert can_take_card_back(3300 + YIELD_MARGIN_MB, need_mb=3300)


def test_an_automatic_pause_is_told_apart_from_one_the_user_asked_for(tmp_path):
    job = make_job(tmp_path, "night-a", status="training")
    assert not pause_is_automatic(job)                              # אין השהיה בכלל
    request_pause(job, now=1000.0)
    assert not pause_is_automatic(job)                              # המשתמש ביקש: לא תסתיים לבד
    with open(pause_file(job), "w", encoding="utf-8") as handle:
        handle.write("auto")
    assert pause_is_automatic(job)


def test_the_measurement_replaces_the_not_measured_yet_sentence():
    summary = summary_text(DONE, (2, 8), [])
    assert "עדיין לא נבדק" in summary
    joined = with_measurement(summary, "מדידת המנוע אחרי האימון\nהפסיקה: שיא חדש")
    assert "עדיין לא נבדק" not in joined and "הפסיקה: שיא חדש" in joined
    assert "22.40%" in joined                                       # שאר הסיכום נשאר


# ── המנוע הבסיסי יכול לשבת בדיסק החיצוני ──────────────────────────────

def _store(tmp_path, name, repo="ivrit-ai/whisper-large-v3-turbo", weights=True):
    hub = tmp_path / name
    snap = hub / ("models--" + repo.replace("/", "--")) / "snapshots" / "abc"
    snap.mkdir(parents=True)
    if weights:
        (snap / "model.safetensors").write_bytes(b"x")
    return str(hub), str(snap)


def test_a_base_model_in_the_main_store_is_passed_by_its_name(tmp_path):
    from night_train import resolve_base_model
    main, _ = _store(tmp_path, "main")
    outside, _ = _store(tmp_path, "outside")
    assert resolve_base_model("ivrit-ai/whisper-large-v3-turbo", (main, outside)) == "ivrit-ai/whisper-large-v3-turbo"


def test_a_base_model_that_was_moved_to_the_external_disk_is_passed_by_its_path(tmp_path):
    from night_train import resolve_base_model
    main = str(tmp_path / "empty")
    outside, snap = _store(tmp_path, "outside")
    assert resolve_base_model("ivrit-ai/whisper-large-v3-turbo", (main, outside)) == snap


def test_a_missing_base_model_stops_the_training_instead_of_downloading(tmp_path):
    from night_train import resolve_base_model
    main = str(tmp_path / "empty")
    no_weights, _ = _store(tmp_path, "outside", weights=False)     # תיקייה בלי המשקלים אינה נחשבת
    assert resolve_base_model("ivrit-ai/whisper-large-v3-turbo", (main, no_weights)) == ""


def test_an_explicit_folder_is_used_as_it_is(tmp_path):
    from night_train import resolve_base_model
    assert resolve_base_model(str(tmp_path), ()) == str(tmp_path)
