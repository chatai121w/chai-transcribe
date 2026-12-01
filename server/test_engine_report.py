# -*- coding: utf-8 -*-
"""בדיקות לדיווח על דיוק החישוב שבו המנוע רץ בפועל."""
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from engine_report import actual_engine, precision_downgrade  # noqa: E402


def loaded(device, compute_type):
    return SimpleNamespace(model=SimpleNamespace(device=device, compute_type=compute_type))


def test_the_real_state_is_read_from_the_loaded_engine():
    assert actual_engine(loaded("cuda", "float16")) == {"device": "cuda", "compute_type": "float16"}


def test_an_engine_that_does_not_tell_is_reported_as_unknown_not_guessed():
    assert actual_engine(object()) == {}
    assert actual_engine(SimpleNamespace(model=None)) == {}
    assert precision_downgrade("float16", "cuda", {}) is None


def test_running_as_asked_is_not_a_downgrade():
    assert precision_downgrade("float16", "cuda", {"device": "cuda", "compute_type": "float16"}) is None
    assert precision_downgrade("int8_float16", "cuda", {"device": "cuda", "compute_type": "int8_float16"}) is None
    assert precision_downgrade(None, "cuda", {"device": "cuda", "compute_type": "int8_float16"}) is None


def test_a_different_name_for_the_same_precision_does_not_raise_a_false_alarm():
    # נמדד: מנוע שהתבקש בדיוק int8 מדווח int8_float32
    assert precision_downgrade("int8", "cpu", {"device": "cpu", "compute_type": "int8_float32"}) is None
    assert precision_downgrade("int8_float16", "cuda", {"device": "cuda", "compute_type": "int8_float32"}) is None


def test_full_precision_that_was_loaded_shortened_is_reported():
    found = precision_downgrade("float16", "cuda", {"device": "cuda", "compute_type": "int8_float32"})
    assert found == {"reason": "lower-precision", "requested": "float16", "actual": "int8_float32", "device": "cuda"}


def test_falling_back_to_the_processor_is_reported_whatever_the_precision():
    found = precision_downgrade("int8_float16", "cuda", {"device": "cpu", "compute_type": "int8_float32"})
    assert found["reason"] == "ran-on-processor"


def test_a_server_without_a_graphics_card_is_not_told_it_fell_back():
    assert precision_downgrade("int8", "cpu", {"device": "cpu", "compute_type": "int8_float32"}) is None
