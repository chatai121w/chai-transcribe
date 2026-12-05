# -*- coding: utf-8 -*-
"""בדיקות לשמירה האוטומטית של דפי ההשוואה בשמיעה (listen_compare_routes)."""
import io
import json
import os

import pytest
from flask import Flask

import listen_compare_routes as L


@pytest.fixture
def lesson(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "ROOT", str(tmp_path))
    folder = tmp_path / "שיעור"
    folder.mkdir()
    (folder / L.PAGE).write_text("<html>דף</html>", encoding="utf-8")
    (folder / "קטע.mp3").write_bytes(b"\xff\xfb" + b"0" * 2000)
    return folder


def client(allowed=True):
    app = Flask(__name__)
    L.register_listen_compare_routes(app, allowed=lambda req: allowed)
    return app.test_client()


def test_only_known_lesson_folders(lesson):
    assert L.lesson_dir("שיעור")
    for bad in ["", "..", "../שיעור", "שיעור/../x", ".hidden", "אין-כזה"]:
        assert L.lesson_dir(bad) is None


def test_save_and_restore_with_backups(lesson):
    c = client()
    for n in range(3):
        r = c.post("/listen/שיעור/state", json={"decisions": {"1": f"נוסח {n}"}, "refs": {}})
        assert r.status_code == 200
    state = c.get("/listen/שיעור/state").get_json()
    assert state["decisions"] == {"1": "נוסח 2"} and state["saved_at"]
    assert len(os.listdir(lesson / L.BACKUPS)) >= 1          # עותקים קודמים נשמרים


def test_rejects_bad_state_and_other_computers(lesson):
    assert client().post("/listen/שיעור/state", json={"x": 1}).status_code == 400
    blocked = client(allowed=False)
    assert blocked.get("/listen/שיעור/").status_code == 403
    assert blocked.post("/listen/שיעור/state", json={"decisions": {}}).status_code == 403


def test_serves_page_and_audio_only(lesson):
    c = client()
    assert c.get("/listen/שיעור/").status_code == 200
    part = c.get("/listen/שיעור/קטע.mp3", headers={"Range": "bytes=0-9"})
    assert part.status_code == 206 and len(part.data) == 10
    assert c.get(f"/listen/שיעור/{L.PAGE}").status_code == 404    # רק קובצי שמע בנתיב הזה
    assert c.get("/listen/שיעור/השוואה.json").status_code == 404


def test_imports_from_downloads_once(lesson, tmp_path, monkeypatch):
    home = tmp_path / "בית"
    (home / "Downloads").mkdir(parents=True)
    monkeypatch.setattr(os.path, "expanduser", lambda p: str(home) if p == "~" else p)
    with io.open(home / "Downloads" / "החלטות-השוואה.json", "w", encoding="utf-8") as handle:
        json.dump({"audio": "קטע.mp3", "decisions": {"5": "כן"}}, handle, ensure_ascii=False)
    c = client()
    got = c.get("/listen/שיעור/state?audio=קטע.mp3").get_json()
    assert got["decisions"] == {"5": "כן"} and got["imported_from"]
    assert c.get("/listen/שיעור/state?audio=הקלטה-אחרת.mp3").get_json() == {}
