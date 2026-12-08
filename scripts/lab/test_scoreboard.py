# -*- coding: utf-8 -*-
"""בדיקות לטבלת "איזה מנוע צדק" (scoreboard.py) — על תיקיות זמניות, בלי לגעת בהכרעות האמיתיות."""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scoreboard as sb  # noqa: E402


def _lesson(tmp, name, spots, decisions, meta=None, refs=None, audio=b"x" * 10):
    folder = tmp / name
    folder.mkdir()
    (folder / "a.mp3").write_bytes(audio)
    data = {"names": ["א", "ב", "ג"], "audio": "a.mp3", "spots": spots}
    io.open(folder / sb.DATA_FILE, "w", encoding="utf-8").write(json.dumps(data, ensure_ascii=False))
    st = {"decisions": decisions, "refs": refs or {}, "meta": meta or {}}
    io.open(folder / sb.STATE_FILE, "w", encoding="utf-8").write(json.dumps(st, ensure_ascii=False))
    return str(folder)


SPOTS = [
    {"id": 0, "variants": [{"text": "רבא", "who": ["א", "ב"]}, {"text": "רבה", "who": ["ג"]}]},
    {"id": 1, "variants": [{"text": "אמר", "who": ["א"]}, {"text": "אמרו", "who": ["ב", "ג"]}]},
    {"id": 2, "variants": [{"text": "תנן", "who": ["א", "ב", "ג"]}]},
    {"id": 3, "variants": [{"text": "x", "who": ["א"]}, {"text": "y", "who": ["ב", "ג"]}]},
]


def test_counts_right_and_alone(tmp_path):
    f = _lesson(tmp_path, "zilberman-t", SPOTS, {"0": "רבה", "1": "אמר,", "2": "unclear", "3": "y"},
                meta={"bulk": {"3": True}})
    t = sb.lesson_tally(f)
    assert t["decided"] == 2                       # 2 = לא ברור, 3 = מרוכז — לא נספרים
    assert t["per"]["ג"] == {"right": 1, "alone": 1, "seen": 2}
    assert t["per"]["א"] == {"right": 1, "alone": 1, "seen": 2}   # "אמר," = "אמר" אחרי נרמול
    assert t["per"]["ב"]["right"] == 0
    assert t["rabbi"] == "הרב זילברמן"


def test_alone_only_when_single_right(tmp_path):
    # במקום 1 שניים צדקו (ב, ג) — זה לא "צדק לבד" לאף אחד מהם
    f = _lesson(tmp_path, "l3", SPOTS, {"0": "רבה", "1": "אמרו"})
    per = sb.lesson_tally(f)["per"]
    assert per["ג"] == {"right": 2, "alone": 1, "seen": 2}
    assert per["ב"] == {"right": 1, "alone": 0, "seen": 2}


def test_context_typed_fix_is_trimmed(tmp_path):
    refs = {"1": {"before": "ואז", "after": "ליה"}}
    f = _lesson(tmp_path, "l1", SPOTS, {"1": "ואז אמרו ליה"}, refs=refs)
    assert sb.lesson_tally(f)["per"]["ב"]["right"] == 1
    f2 = _lesson(tmp_path, "l2", SPOTS, {"1": "ושוב אמרו ליה"}, refs=refs)   # שינה גם את ההקשר — לא נספר
    assert sb.lesson_tally(f2)["decided"] == 0


def test_same_recording_counted_once(tmp_path, monkeypatch):
    _lesson(tmp_path, "zilberman", SPOTS, {"0": "רבה", "1": "אמר"})
    _lesson(tmp_path, "zilberman-copy", SPOTS, {"0": "רבה"})
    monkeypatch.setattr(sb, "ROOT", str(tmp_path))
    board = sb.scoreboard()
    assert board["overall"]["lessons"] == 1 and board["overall"]["decided"] == 2
    row = next(e for e in board["overall"]["engines"] if e["name"] == "ג")
    assert (row["right"], row["of"]) == (1, 2)


def test_wilson_bounds():
    assert sb.wilson(0, 0) == (None, None)
    lo, hi = sb.wilson(83, 137)
    assert lo < 60.6 < hi
