# -*- coding: utf-8 -*-
"""בדיקות לבחירת המנוע בכלי המדידה של המדגם הגדול. אינן טוענות מנוע."""
import ast
import io
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def load_resolver():
    """טוען רק את הפונקציה, בלי להריץ את בדיקות הסביבה שבראש הכלי."""
    source = io.open(os.path.join(HERE, "saspeech_check.py"), encoding="utf-8").read()
    tree = ast.parse(source)
    wanted = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "resolve_model"]
    scope = {"os": os, "JOBS_DIR": "unused"}
    exec(compile(ast.Module(body=wanted, type_ignores=[]), "saspeech_check.py", "exec"), scope)
    return scope["resolve_model"]


def test_a_library_engine_is_loaded_by_its_name():
    assert load_resolver()("ivrit-ai/whisper-large-v3-turbo-ct2", jobs_dir="x") == "ivrit-ai/whisper-large-v3-turbo-ct2"


def test_an_engine_trained_here_is_loaded_from_its_own_folder(tmp_path):
    folder = tmp_path / "night-a" / "ct2"
    folder.mkdir(parents=True)
    (folder / "model.bin").write_bytes(b"x")
    assert load_resolver()("lora:night-a", jobs_dir=str(tmp_path)) == str(folder)


def test_a_trained_engine_that_does_not_exist_stops_with_a_clear_message(tmp_path):
    try:
        load_resolver()("lora:missing", jobs_dir=str(tmp_path))
    except SystemExit as stop:
        assert "אין מנוע מוכן" in str(stop)
        return
    raise AssertionError("מנוע חסר לא עצר את המדידה")
