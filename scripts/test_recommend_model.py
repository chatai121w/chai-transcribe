# -*- coding: utf-8 -*-
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from recommend_model import mark  # noqa: E402

PASS = lambda entry: (entry.get("ok", True), [] if entry.get("ok", True) else ["נכשל"])  # noqa: E731
MODELS = [{"model_id": "lora:a", "recommended": True}, {"model_id": "lora:b"}, {"model_id": "lora:c", "ok": False}]


def test_only_one_model_is_recommended():
    marked = mark(MODELS, "lora:b", PASS)
    assert [m["model_id"] for m in marked if m.get("recommended")] == ["lora:b"]


def test_clearing_leaves_none():
    assert not any(m.get("recommended") for m in mark(MODELS, None, PASS))


def test_a_model_that_failed_the_gate_or_does_not_exist_is_refused():
    with pytest.raises(ValueError):
        mark(MODELS, "lora:c", PASS)
    with pytest.raises(ValueError):
        mark(MODELS, "lora:missing", PASS)
