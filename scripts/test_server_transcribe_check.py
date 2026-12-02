# -*- coding: utf-8 -*-
"""מדידה שרצה מוחלשת אינה נזקפת לחובת המנוע."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from server_transcribe_check import run_status, weakened  # noqa: E402


def clip(name, status=None):
    return {"name": name, "run_report": {"status": status} if status else None}


def test_only_a_weakened_clip_is_named():
    rows = [clip("a", "normal"), clip("b", "affected"), clip("c", "slow"), clip("d", "slight"), clip("e")]
    assert weakened(rows) == ["b"]


def test_an_old_measurement_is_unknown_not_clean():
    assert run_status(clip("e")) == "unknown"
    assert run_status({}) == "unknown"


def test_lessons_are_named_by_their_own_key():
    assert weakened([{"lesson": "שיעור", "run_report": {"status": "affected"}}], "lesson") == ["שיעור"]
