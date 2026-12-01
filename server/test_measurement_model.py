# -*- coding: utf-8 -*-
"""בדיקות למנוע שנטען למדידה בלבד. הוא לא עוקף את שער האיכות של רשימת המנועים."""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from training_routes import measurement_model, resolve_trained_model  # noqa: E402


def engine_folder(root: str) -> str:
    folder = Path(root) / "ct2"
    folder.mkdir()
    (folder / "model.bin").write_bytes(b"x")
    return str(folder)


def test_without_the_setting_no_engine_is_accepted():
    assert measurement_model("lora:night", environ={}) is None


def test_only_the_exact_name_that_was_set_is_accepted():
    with tempfile.TemporaryDirectory() as root:
        folder = engine_folder(root)
        environ = {"CHAI_MEASURE_MODEL": f"lora:night={folder}"}
        assert measurement_model("lora:night", environ=environ) == folder
        assert measurement_model("lora:other", environ=environ) is None
        assert measurement_model(folder, environ=environ) is None      # נתיב גולמי אינו שם של מנוע


def test_a_name_that_is_not_a_trained_engine_name_is_refused():
    with tempfile.TemporaryDirectory() as root:
        folder = engine_folder(root)
        environ = {"CHAI_MEASURE_MODEL": f"small={folder}"}             # אסור להסתיר מנוע רגיל
        assert measurement_model("small", environ=environ) is None


def test_a_folder_without_an_engine_file_is_refused():
    with tempfile.TemporaryDirectory() as root:
        environ = {"CHAI_MEASURE_MODEL": f"lora:night={root}"}
        assert measurement_model("lora:night", environ=environ) is None


def test_the_server_resolves_the_measurement_engine_and_nothing_else():
    with tempfile.TemporaryDirectory() as root:
        folder = engine_folder(root)
        with patch.dict(os.environ, {"CHAI_MEASURE_MODEL": f"lora:night={folder}"}):
            assert resolve_trained_model("lora:night") == folder
            assert resolve_trained_model("lora:other") is None
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("CHAI_MEASURE_MODEL", None)
        assert resolve_trained_model("lora:night") is None
