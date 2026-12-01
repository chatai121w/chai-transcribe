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
