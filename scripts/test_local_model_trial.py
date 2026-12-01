# -*- coding: utf-8 -*-
"""בדיקות לתור ההמתנה של ניסוי המודל המקומי. בלי כרטיס מסך ובלי מודל."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from local_model_trial import why_not_now  # noqa: E402


def test_a_free_card_and_an_empty_queue_mean_go():
    assert why_not_now({"busy_scripts": [], "gpu_free_mb": 6000}, [], 3500) == []


def test_a_running_training_or_measurement_holds_the_trial():
    reasons = why_not_now({"busy_scripts": ["train_lora.py"], "gpu_free_mb": 6000}, [], 3500)
    assert reasons and "train_lora.py" in reasons[0]


def test_the_decoding_experiment_goes_first_even_while_it_only_waits():
    reasons = why_not_now({"busy_scripts": [], "gpu_free_mb": 6000}, ["decoding_experiment.py"], 3500)
    assert reasons and "decoding_experiment.py" in reasons[0]


def test_a_card_that_another_program_fills_holds_the_trial():
    reasons = why_not_now({"busy_scripts": [], "gpu_free_mb": 1200}, [], 3500)
    assert reasons and "1200" in reasons[0]


def test_an_unreadable_card_does_not_block_forever():
    assert why_not_now({"busy_scripts": [], "gpu_free_mb": None}, [], 3500) == []


def test_the_model_is_taken_from_the_external_disk_only_when_it_is_connected():
    from local_model_trial import MODEL_IN_SHARED_STORE, MODEL_ON_EXTERNAL_DISK, default_model
    assert default_model(exists=lambda path: True) == MODEL_ON_EXTERNAL_DISK
    assert default_model(exists=lambda path: False) == MODEL_IN_SHARED_STORE


def test_the_medium_model_runs_first_through_the_runner_program_and_a_failure_does_not_stop_the_small_one():
    from local_model_trial import LESSONS, trial_command, trials
    plan = trials("קטן")
    assert [save for _, save in plan] == ["ניסוי-דיקטה-בינוני", "ניסוי-דיקטה-קטן"]
    assert plan[0][0].startswith("ollama:")                 # דרך אותה תוכנה שהאתר מתחבר אליה
    command = trial_command(*plan[0], 6000)
    assert command[command.index("--from") + 1] == "מדויק"   # אותו מקור כמו נקודות ההשוואה
    assert "--no-table" in command and "--batch" not in command
    assert [command[i + 1] for i, word in enumerate(command) if word == "--lesson"] == list(LESSONS)
