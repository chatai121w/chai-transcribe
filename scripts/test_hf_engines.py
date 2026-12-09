# -*- coding: utf-8 -*-
"""בדיקות לכלי המנועים בהאגינג-פייס. הכול רץ בלי רשת ובלי הספרייה huggingface_hub:
התחליף FakeHub שומר את הרישום בזיכרון, והמנועים הם קבצים קטנים בתיקייה זמנית."""
import json
import os

import pytest

import hf_engines as he


class FakeHub:
    def __init__(self, repo="someone/engines"):
        self.repo, self.registry, self.uploads, self.commits = repo, he.empty_registry(), [], []

    def read_registry(self):
        return json.loads(json.dumps(self.registry))

    def write_registry(self, registry, message):
        self.registry = json.loads(json.dumps(registry))
        self.commits.append(message)
        self.card = he.render_card(registry)

    def upload_folder(self, folder, name):
        self.uploads.append((folder, name))

    def download(self, name):
        return f"/cache/{name}"


def make_engine(folder, content=b"weights", skip=()):
    os.makedirs(folder, exist_ok=True)
    for name, data in (("model.bin", content), ("config.json", b"{}"), ("tokenizer.json", b"{}"), ("vocabulary.json", b"[]")):
        if name not in skip:
            with open(os.path.join(folder, name), "wb") as handle:
                handle.write(data)
    return str(folder)


def test_an_incomplete_engine_is_refused_and_nothing_is_uploaded(tmp_path):
    hub, registry = FakeHub(), he.empty_registry()
    folder = make_engine(tmp_path / "e", skip=("model.bin", "vocabulary.json"))
    with pytest.raises(he.Refused) as problem:
        he.upload_engine(hub, registry, folder, "night-1")
    assert "model.bin" in str(problem.value) and "vocabulary.json או vocabulary.txt" in str(problem.value)
    assert hub.uploads == []


def test_upload_registers_the_fingerprint_and_a_second_upload_is_skipped(tmp_path):
    hub, registry = FakeHub(), he.empty_registry()
    folder = make_engine(tmp_path / "e")
    first = he.upload_engine(hub, registry, folder, "night-1", title="אימון שלישי", clips=12356)
    again = he.upload_engine(hub, registry, folder, "night-1")
    entry = registry["engines"]["night-1"]
    assert first["uploaded"] and not again["uploaded"]
    assert hub.uploads == [(folder, "night-1")]                      # הקובץ הגדול עלה פעם אחת בלבד
    assert entry["sha256"] == he.fingerprint(os.path.join(folder, "model.bin"))
    assert entry["title"] == "אימון שלישי" and entry["clips"] == 12356 and entry["size_bytes"] == 7


def test_a_changed_engine_is_uploaded_again_and_the_change_is_logged(tmp_path):
    hub, registry = FakeHub(), he.empty_registry()
    folder = make_engine(tmp_path / "e")
    he.upload_engine(hub, registry, folder, "night-1")
    make_engine(tmp_path / "e", content=b"other weights")
    row = he.upload_engine(hub, registry, folder, "night-1")
    assert row["uploaded"] and row["reason"] == "הוחלף"
    assert [line["text"] for line in registry["engines"]["night-1"]["log"]] == ["הועלה למאגר", "הוחלף בקובץ חדש"]


def test_sync_uploads_only_finished_trainings_and_survives_a_broken_one(tmp_path):
    jobs = tmp_path / "jobs"
    make_engine(jobs / "night-good" / "ct2")
    make_engine(jobs / "night-broken" / "ct2", skip=("config.json",))
    os.makedirs(jobs / "night-unfinished" / "checkpoints")           # אימון בלי מנוע מוכן
    with open(jobs / "night-good" / "progress.json", "w", encoding="utf-8") as handle:
        json.dump({"dataset_size": 12356, "base_model": "ivrit-ai/whisper-large-v3-turbo"}, handle)
    hub, registry = FakeHub(), he.empty_registry()
    results = {row["name"]: row for row in he.sync(hub, registry, str(jobs))}
    assert sorted(results) == ["night-broken", "night-good"]
    assert results["night-good"]["uploaded"] and not results["night-broken"]["uploaded"]
    assert "config.json" in results["night-broken"]["reason"]
    assert registry["engines"]["night-good"]["clips"] == 12356
    assert "sha256" not in registry["engines"].get("night-broken", {})


def test_scores_are_kept_as_history_and_the_card_shows_the_best_per_place():
    registry = he.empty_registry()
    he.describe(registry, "night-1", title="אימון שלישי", trained_on="12,356 קטעים", status="בשימוש")
    he.add_score(registry, "night-1", he.MAIN_TOPIC, "מחשב", 43000, 50169, date="2026-12-05")
    he.add_score(registry, "night-1", he.MAIN_TOPIC, "מחשב", 43839, 50169, date="2026-12-06")
    he.add_score(registry, "night-1", he.MAIN_TOPIC, "ענן", 43500, 50169, date="2026-12-09", note="מעבד, int8")
    assert len(registry["engines"]["night-1"]["scores"]) == 3        # מדידה ישנה לא נמחקת
    card = he.render_card(registry)
    summary = [line for line in card.splitlines() if line.startswith("| `night-1`")][0]
    assert "87.38%" in summary and "86.71%" in summary and "85.71%" not in summary
    assert "85.71%" in card and "מעבד, int8" in card                 # אבל בהיסטוריה היא מופיעה
    assert "לא לערוך ביד" in card


def test_an_impossible_score_and_an_unknown_engine_are_refused():
    registry = he.empty_registry()
    he.describe(registry, "night-1", title="x")
    with pytest.raises(he.Refused):
        he.add_score(registry, "night-1", he.MAIN_TOPIC, "מחשב", 60000, 50169)
    with pytest.raises(he.Refused):
        he.add_score(registry, "typo", he.MAIN_TOPIC, "מחשב", 1, 2)
    with pytest.raises(he.Refused):
        he.describe(registry, "../escape", title="x")


def test_the_repository_name_is_never_guessed(monkeypatch):
    monkeypatch.delenv(he.REPO_ENV, raising=False)
    with pytest.raises(he.Refused):
        he.repo_name(None)
    monkeypatch.setenv(he.REPO_ENV, "someone/engines")
    assert he.repo_name(None) == "someone/engines" and he.repo_name("other/place") == "other/place"


def test_the_command_line_writes_the_registry_and_the_card(tmp_path, capsys):
    hub = FakeHub()
    folder = make_engine(tmp_path / "e")
    make = lambda repo: hub
    assert he.main(["--repo", "someone/engines", "upload", "--folder", folder, "--name", "night-1", "--title", "אימון"], make) == 0
    assert he.main(["--repo", "someone/engines", "score", "--name", "night-1", "--where", "ענן", "--correct", "9", "--words", "10"], make) == 0
    assert he.main(["--repo", "someone/engines", "score", "--name", "nope", "--where", "ענן", "--correct", "9", "--words", "10"], make) == 2
    assert he.main(["--repo", "someone/engines", "list"], make) == 0
    out = capsys.readouterr().out
    assert "night-1: אימון | במחשב לא נמדד | בענן 90.00%" in out and "המנוע nope לא רשום" in out
    assert len(hub.commits) == 2 and "90.00%" in hub.card             # הפקודה שנדחתה לא כתבה כלום
