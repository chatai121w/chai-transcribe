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
    assert c.get("/listen/שיעור/state?audio=הקלטה-אחרת.mp3").get_json() == {}   # הקלטה אחרת — לא מייבאים
    got = c.get("/listen/שיעור/state?audio=קטע.mp3").get_json()
    assert got["decisions"] == {"5": "כן"} and got["imported_from"]
    assert (lesson / L.STATE).is_file()                                          # הייבוא נשמר מיד במחשב


def test_newer_download_is_merged_after_state_exists(lesson, tmp_path, monkeypatch):
    home = tmp_path / "בית2"
    (home / "Downloads").mkdir(parents=True)
    monkeypatch.setattr(os.path, "expanduser", lambda p: str(home) if p == "~" else p)
    c = client()
    c.post("/listen/שיעור/state", json={"audio": "קטע.mp3", "decisions": {"1": "א", "2": "ב"}})
    import time as _t
    _t.sleep(0.05)
    with io.open(home / "Downloads" / "החלטות-השוואה (3).json", "w", encoding="utf-8") as handle:
        json.dump({"audio": "קטע.mp3", "decisions": {"2": "ב חדש", "3": "ג"}}, handle, ensure_ascii=False)
    got = c.get("/listen/שיעור/state?audio=קטע.mp3").get_json()
    assert got["decisions"] == {"1": "א", "2": "ב חדש", "3": "ג"}
    # אותה הורדה לא מתמזגת שוב אחרי שנשמרה
    c.post("/listen/שיעור/state", json={"audio": "קטע.mp3", "decisions": {"1": "א"}})
    assert c.get("/listen/שיעור/state?audio=קטע.mp3").get_json()["decisions"] == {"1": "א"}


def test_download_not_imported_into_other_lesson_with_same_audio_name(tmp_path, monkeypatch):
    """08.12.2026: הכרעות של שיעור הרב דהן יובאו לשיעור הרב סגל, כי לשניהם השמע נקרא audio.mp3."""
    monkeypatch.setattr(L, "ROOT", str(tmp_path))
    for name in ("דהן", "סגל"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / L.PAGE).write_text("<html>דף</html>", encoding="utf-8")
        (folder / "השוואה.json").write_text(json.dumps({"audio": "audio.mp3"}), encoding="utf-8")
    home = tmp_path / "בית3"
    (home / "Downloads").mkdir(parents=True)
    monkeypatch.setattr(os.path, "expanduser", lambda p: str(home) if p == "~" else p)
    path = home / "Downloads" / "החלטות-השוואה.json"
    # קובץ ישן בלי שם תיקייה: שם השמע לא ייחודי, ולכן לא מייבאים לאף אחד מהם
    path.write_text(json.dumps({"audio": "audio.mp3", "decisions": {"5": "כן"}}, ensure_ascii=False), encoding="utf-8")
    c = client()
    assert c.get("/listen/סגל/state?audio=audio.mp3").get_json() == {}
    assert not (tmp_path / "סגל" / L.STATE).exists()
    # קובץ חדש עם שם התיקייה: רק לשיעור שלו
    path.write_text(json.dumps({"audio": "audio.mp3", "folder": "דהן", "decisions": {"5": "כן"}}, ensure_ascii=False), encoding="utf-8")
    assert c.get("/listen/סגל/state?audio=audio.mp3").get_json() == {}
    assert c.get("/listen/דהן/state?audio=audio.mp3").get_json()["decisions"] == {"5": "כן"}


def test_create_review_from_editor(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "ROOT", str(tmp_path))
    timed = lambda text: [{"word": w, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, w in enumerate(text.split())]
    timings = timed("אמר רבא הכי נמי מסתברא")
    versions = [
        {"name": "מנוע ראשי", "text": "אמר רבא הכי נמי מסתברא", "word_timings": timings},
        {"name": "מנוע שני", "text": "אמר אביי הכי נמי מסתברא", "word_timings": timed("אמר אביי הכי נמי מסתברא")},
        {"name": "דיוק מרבי", "text": "אמר רבא הכי נמי מסתברא.", "word_timings": None},
    ]
    c = client()
    form = {"versions": json.dumps(versions, ensure_ascii=False), "main": "מנוע ראשי", "base": "דיוק מרבי",
            "transcript_id": "abc-123", "title": "שיעור", "audio": (io.BytesIO(b"\xff\xfb" + b"0" * 500), "a.mp3")}
    r = c.post("/listen/create", data=form, content_type="multipart/form-data")
    assert r.status_code == 200, r.get_json()
    url = r.get_json()["url"]
    assert url == "/listen/r-abc-123/"
    assert c.get(url).status_code == 200
    data = json.loads((tmp_path / "reviews" / "r-abc-123" / "השוואה.json").read_text(encoding="utf-8"))
    assert data["base"] == "דיוק-מרבי" and data["editor"]["transcriptId"] == "abc-123" and len(data["spots"]) == 1
    # בדיקה שיש בה הכרעות — לא נבנית מחדש
    c.post("/listen/r-abc-123/state", json={"decisions": {"0": "רבא"}})
    again = c.post("/listen/create", data={**form, "audio": (io.BytesIO(b"\xff\xfb0"), "a.mp3")}, content_type="multipart/form-data")
    assert again.get_json()["existing"] is True
    # נוסח ראשי בלי זמנים — נדחה
    bad = {**form, "main": "דיוק מרבי", "transcript_id": "z", "audio": (io.BytesIO(b"\xff\xfb0"), "a.mp3")}
    assert c.post("/listen/create", data=bad, content_type="multipart/form-data").status_code == 400


def test_rerender_keeps_spots_and_decisions(tmp_path, monkeypatch):
    """09.12.2026: רענון הדף אחרי שינוי בתבנית לא נוגע בנתוני המקומות ולא בהכרעות; ובלי שינוי — לא כותב כלום."""
    import io
    import json
    import os
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
    import listen_compare as lc
    folder = tmp_path / "שיעור"
    folder.mkdir()
    data = {"audio": "a.mp3", "names": ["א", "ב"], "main": "א", "base": "א", "main_words": ["x", "y"],
            "spots": [{"id": 0, "a": 1, "b": 2, "variants": [{"text": "מנחה", "who": ["א"]}, {"text": "מלכה", "who": ["ב"]}]}]}
    (folder / "השוואה.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    (folder / "השוואה-בשמיעה.html").write_text("דף ישן", encoding="utf-8")
    (folder / "החלטות-שמורות.json").write_text('{"decisions": {"0": "y"}}', encoding="utf-8")
    page = lc.rerender(str(folder), backup_tag="בדיקה")
    assert page and "דף ישן" not in io.open(page, encoding="utf-8").read()
    assert (folder / "השוואה-בשמיעה.html.לפני-בדיקה.bak").read_text(encoding="utf-8") == "דף ישן"       # הדף הקודם נשמר
    after = json.loads((folder / "השוואה.json").read_text(encoding="utf-8"))
    assert after["spots"][0].pop("severity")["label"] == "בינוני"                                       # נוספה רק דרגת המשמעות (09.12.2026)
    assert after == data                                                                                # המקומות והמספור לא זזו
    assert json.loads((folder / "החלטות-שמורות.json").read_text(encoding="utf-8")) == {"decisions": {"0": "y"}}
    assert '"spots": [{"id": 0, "a": 1, "b": 2, ' in io.open(page, encoding="utf-8").read()
    assert lc.rerender(str(folder), backup_tag="בדיקה") is None                                         # אין שינוי — אין כתיבה
    assert lc.rerender(str(tmp_path / "אין")) is None


def test_closed_ranges_are_read_back_with_a_validity_check(tmp_path):
    """09.12.2026: קטע שהמשתמש סגר כבדוק נשמר בקובץ; אם הכרעה בתוכו בוטלה אחר כך — הוא "נפתח מחדש"."""
    import json
    import os
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
    import listen_compare as lc
    folder = tmp_path / "שיעור"
    folder.mkdir()
    times = [[i * 30.0, i * 30.0 + 1] for i in range(8)]                          # מילה כל חצי דקה
    spots = [{"id": 0, "a": 1, "b": 2}, {"id": 1, "a": 3, "b": 4}, {"id": 2, "a": 5, "b": 6}]     # 0:30, 1:30, 2:30
    (folder / "השוואה.json").write_text(json.dumps({"main_times": times, "spots": spots}), encoding="utf-8")
    assert lc.closed_ranges(str(folder)) == []                                    # אין עדיין קובץ הכרעות
    state = {"decisions": {"0": "א", "1": "ב"}, "meta": {"closed": {"0-2": {"from": 0, "to": 2, "at": 5}, "2-3": {"from": 2, "to": 3, "at": 6}}}}
    (folder / "החלטות-שמורות.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    got = lc.closed_ranges(str(folder))
    assert [(c["from"], c["to"], c["spots"], c["ok"], c["missing"]) for c in got] == [(0, 2, 2, True, 0), (2, 3, 1, False, 1)]
    state["decisions"].pop("1")                                                   # הכרעה בוטלה אחרי הסגירה
    (folder / "החלטות-שמורות.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    assert lc.closed_ranges(str(folder))[0]["ok"] is False


def test_replace_rules_route_adds_lists_and_removes(lesson):
    """09.12.2026: כללי החלפה מדף השמיעה במחשב — אותו קובץ שהטלפון ומרכז הבדיקות קוראים."""
    c = client()
    assert c.get("/listen/שיעור/rules").get_json() == {"rules": [], "topics": []}
    got = c.post("/listen/שיעור/rules", json={"from": ["גדרה", "גדירה"], "to": "קדירה"}).get_json()
    assert [(r["from"], r["to"], r["prefixes"]) for r in got["rules"]] == [(["גדרה", "גדירה"], "קדירה", True)]
    assert os.path.exists(lesson / "כללי-החלפה.json")
    # הכלל נשמר כפי שנכתב; האות המשותפת נחתכת רק כשביקשו
    kept = c.post("/listen/שיעור/rules", json={"from": ["הזיה"], "to": "הזיעה"}).get_json()["rules"]
    assert (["הזיה"], "הזיעה") in [(r["from"], r["to"]) for r in kept]
    # ה' הידיעה יורדת לבד כשנשארות ארבע אותיות; ועם strip=False הכלל נשמר כפי שנכתב
    auto = c.post("/listen/שיעור/rules", json={"from": ["המרשל"], "to": 'המהרש"ל'}).get_json()["rules"]
    assert (["מרשל"], 'מהרש"ל') in [(r["from"], r["to"]) for r in auto]
    asis = c.post("/listen/שיעור/rules", json={"from": ["הכיסוי"], "to": "הכיסויים", "strip": False}).get_json()["rules"]
    assert (["הכיסוי"], "הכיסויים") in [(r["from"], r["to"]) for r in asis]
    cut = c.post("/listen/שיעור/rules", json={"from": ["המקדה"], "to": "המקדא", "strip": True}).get_json()["rules"]
    assert (["מקדה"], "מקדא") in [(r["from"], r["to"]) for r in cut]
    assert c.post("/listen/שיעור/rules", json={"from": ["שתי מילים"], "to": "אחת"}).status_code == 400
    assert c.post("/listen/שיעור/rules", json={"from": ["זהה"], "to": "זהה"}).status_code == 400
    first = got["rules"][0]["id"]
    left = c.post("/listen/שיעור/rules", json={"remove": first}).get_json()["rules"]
    assert first not in [r["id"] for r in left] and len(left) == 4
    assert c.post("/listen/שיעור/rules", json={"remove": first}).status_code == 400
    assert client(allowed=False).get("/listen/שיעור/rules").status_code == 403
    assert c.get("/listen/אין-כזה/rules").status_code == 404
