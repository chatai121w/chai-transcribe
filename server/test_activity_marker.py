# -*- coding: utf-8 -*-
"""בדיקות לאות החיים של השרת."""
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from activity_marker import describe, loading, loading_now, marker_path, start_beating, write_beat  # noqa: E402


def test_the_file_sits_in_the_logs_folder_with_the_port_in_its_name():
    assert marker_path(3000, environ={}, default_dir="X").replace("\\", "/") == "X/whisper-activity-3000.json"


def test_the_watchdog_can_point_the_server_at_its_own_folder():
    path = marker_path(3950, environ={"WHISPER_ACTIVITY_DIR": "T"}, default_dir="X")
    assert path.replace("\\", "/") == "T/whisper-activity-3950.json"


def test_an_idle_server_says_it_is_not_busy():
    assert describe(False, []) == (False, "")


def test_a_working_server_says_what_it_is_doing():
    assert describe(True, []) == (True, "transcribing")
    assert describe(False, ["ivrit-ai/whisper-large-v3-ct2"]) == (True, "loading ivrit-ai/whisper-large-v3-ct2")
    busy, what = describe(True, ["a", "b"])
    assert busy and "transcribing" in what and "loading a, b" in what


def test_loading_is_marked_only_while_it_lasts_even_when_it_fails():
    assert loading_now() == []
    with loading("big"):
        assert loading_now() == ["big"]
    assert loading_now() == []
    try:
        with loading("broken"):
            raise RuntimeError("הטעינה נכשלה")
    except RuntimeError:
        pass
    assert loading_now() == []                      # טעינה שנכשלה לא נשארת מסומנת לנצח


def test_two_loads_at_once_are_both_marked():
    with loading("a"):
        with loading("b"):
            assert sorted(loading_now()) == ["a", "b"]
        assert loading_now() == ["a"]


def test_the_beat_is_written_whole_and_names_the_process(tmp_path):
    path = str(tmp_path / "logs" / "whisper-activity-3000.json")
    assert write_beat(path, True, "transcribing", now=1234.5, pid=77)
    assert json.load(open(path, encoding="utf-8")) == {"pid": 77, "beat": 1234.5, "busy": True, "what": "transcribing"}
    assert [name for name in os.listdir(tmp_path / "logs") if name.endswith(".tmp")] == []


def test_a_failed_write_does_not_raise(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert write_beat(str(blocker / "sub" / "beat.json"), False, "", now=1.0, pid=1) is False


def wait_until(read, condition, timeout=10.0):
    """מחכה לתנאי עם תקרת זמן, במקום המתנה קבועה שנכשלת סתם כשהמחשב עמוס (מפת הכשלים, ממצא 18)."""
    deadline = time.time() + timeout
    while True:
        try:
            value = read()
            if condition(value):
                return value
        except (OSError, ValueError):
            pass
        if time.time() > deadline:
            raise AssertionError("התנאי לא התקיים בזמן")
        time.sleep(0.02)


def test_the_background_beat_keeps_the_time_fresh_and_follows_the_state(tmp_path):
    path = str(tmp_path / "beat.json")
    state = {"value": (False, "")}
    start_beating(path, lambda: state["value"], interval=0.05)
    read = lambda: json.load(open(path, encoding="utf-8"))  # noqa: E731
    first = wait_until(read, lambda beat: True)
    assert first["pid"] == os.getpid() and first["busy"] is False
    state["value"] = (True, "transcribing")
    second = wait_until(read, lambda beat: beat["busy"] is True)
    assert second["beat"] > first["beat"]


def test_a_state_reader_that_crashes_does_not_stop_the_beat(tmp_path):
    path = str(tmp_path / "beat.json")

    def broken():
        raise RuntimeError("תקלה בקריאת המצב")

    thread = start_beating(path, broken, interval=0.05)
    beat = wait_until(lambda: json.load(open(path, encoding="utf-8")), lambda value: True)
    assert thread.is_alive() and beat["busy"] is False
    assert isinstance(thread, threading.Thread)
