# -*- coding: utf-8 -*-
"""בדיקות לדיווח על דיוק החישוב שבו המנוע רץ בפועל."""
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from engine_report import SMALL_BATCH, actual_engine, precision_downgrade, run_report  # noqa: E402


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


GPU = {"device": "cuda", "compute_type": "float16"}


def test_load_alone_is_slow_and_never_blamed_for_the_text():
    for pressure in ({"free_ram_mb": 500, "cpu_percent": 10}, {"free_ram_mb": 9000, "cpu_percent": 97}):
        report = run_report(GPU, "float16", "cuda", batch_size=SMALL_BATCH + 1, pressure=pressure)
        assert (report["status"], report["reasons"], report["busy"]) == ("slow", [], True)


def test_a_quiet_machine_is_normal():
    report = run_report(GPU, "float16", "cuda", pressure={"free_ram_mb": 9000, "cpu_percent": 5})
    assert report["status"] == "normal"


def test_a_weakened_engine_is_marked_affected_with_the_reason():
    report = run_report({"device": "cpu", "compute_type": "int8_float32"}, "float16", "cuda")
    assert (report["status"], report["reasons"]) == ("affected", ["ran-on-processor"])
    report = run_report({"device": "cuda", "compute_type": "int8_float16"}, "float16", "cuda")
    assert (report["status"], report["reasons"]) == ("affected", ["lower-precision"])


def test_a_step_that_failed_is_marked_affected():
    assert run_report(GPU, None, "cuda", extra=["repair-failed"])["status"] == "affected"
    assert run_report(GPU, None, "cuda", extra=["speakers-fallback"])["status"] == "affected"


def test_a_smaller_batch_is_only_slight_and_does_not_hide_a_real_cause():
    assert run_report(GPU, None, "cuda", batch_size=SMALL_BATCH)["status"] == "slight"
    both = run_report(GPU, None, "cuda", batch_size=2, extra=["repair-failed"])
    assert (both["status"], both["reasons"]) == ("affected", ["repair-failed", "smaller-batch"])


def test_an_engine_that_does_not_tell_is_unknown_not_clean():
    assert run_report({}, "float16", "cuda")["status"] == "unknown"
