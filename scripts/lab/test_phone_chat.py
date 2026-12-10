# -*- coding: utf-8 -*-
"""בדיקות להתכתבות מתוך אפליקציית הטלפון (10.12.2026): הודעה נקלטת פעם אחת עם ההקשר שלה, התשובה מגיעה לשורה
שהטלפון קורא, וכלום לא נוגע בהכרעות. בלי ענן אמיתי: ענן מדומה, ויומן בתיקייה זמנית."""
from __future__ import annotations

import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import cloud_review_sync as crs  # noqa: E402
import phone_chat  # noqa: E402


@pytest.fixture
def chat(tmp_path, monkeypatch):
    monkeypatch.setattr(phone_chat, "LOG", str(tmp_path / "phone-chat.jsonl"))
    monkeypatch.setattr(phone_chat, "MEDIA", str(tmp_path / "media"))
    monkeypatch.setattr(phone_chat, "ROOT", str(tmp_path))
    cloud = crs.MockCloud(str(tmp_path / "cloud"), uid="u-1")
    cloud.upsert("review_items", [{"id": "ops-1", "owner_id": "u-1", "set_id": "zilberman", "item_id": "lesson", "place_key": crs.OPS_KEY,
                                   "status": "closed", "readings": []}], "owner_id,set_id,item_id,place_key")
    return cloud


def note(mid: str, text: str, ctx: dict | None = None) -> dict:
    payload = {"op": "note", "id": mid, "text": text, "at": "2026-12-10T17:50:00", "ctx": ctx or {}}
    return {"id": mid, "item_id": "ops-1", "user_id": "u-1", "kind": "typed", "names": [crs.OPS_MARK, json.dumps(payload, ensure_ascii=False)],
            "status": "pending", "applied_at": None, "created_at": "2026-12-10T17:50:01"}


def test_a_note_from_the_phone_is_recorded_once_with_its_context_and_published(chat):
    """הודעה מהטלפון: נרשמת פעם אחת, עם המסך והשאלה; מסומנת כמטופלת; והשיחה נכתבת לשורה שהטלפון קורא."""
    chat.upsert("review_answers", [note("n-1", "הקודם לא חזר לשאלה", {"screen": "question", "q": "r:10-11", "place": "גדרה", "last": "pick"})], "id")
    fresh = phone_chat.poll_once(chat)
    assert [m["text"] for m in fresh] == ["הקודם לא חזר לשאלה"]
    assert fresh[0]["ctx"]["q"] == "r:10-11" and fresh[0]["from"] == "user"
    line = phone_chat.line_of(fresh[0])
    assert "הקודם לא חזר לשאלה" in line and "r:10-11" in line and "גדרה" in line
    assert chat.select("review_answers", {})[0]["status"] == "applied"
    assert phone_chat.poll_once(chat) == []                                   # לא נקלטת פעמיים
    row = next(r for r in chat.select("review_items", {}) if r["place_key"] == phone_chat.CHAT_KEY)
    assert row["status"] == "closed" and [r["text"] for r in row["readings"]] == ["הקודם לא חזר לשאלה"]
    assert row["readings"][0]["names"][0] == "user" and row["readings"][0]["is_main"] is False


def test_a_reply_from_the_computer_reaches_the_row_the_phone_reads(chat):
    chat.upsert("review_answers", [note("n-1", "שאלה")], "id")
    phone_chat.poll_once(chat)
    phone_chat.add_reply("תשובה מהמחשב")
    assert phone_chat.publish(chat) is True
    assert phone_chat.publish(chat) is False                                  # בלי שינוי — לא נכתב שוב
    row = next(r for r in chat.select("review_items", {}) if r["place_key"] == phone_chat.CHAT_KEY)
    assert [(r["text"], r["names"][0], r["is_main"]) for r in row["readings"]] == [("שאלה", "user", False), ("תשובה מהמחשב", "claude", True)]
    assert len([r for r in chat.select("review_items", {}) if r["place_key"] == phone_chat.CHAT_KEY]) == 1


def test_the_regular_sync_also_accepts_a_note_and_never_touches_decisions(chat):
    """אם הסנכרון הרגיל פוגש את ההודעה לפני המעקב — היא נרשמת באותו יומן, ומסומנת "הוחלה" בלי לגעת בתור הבדיקה."""
    class NoQueue:                                                           # כל קריאה לתור הבדיקה = כישלון
        VIA_HE: dict = {}                                                    # (רישום שם המקור מותר — הוא לא נוגע בנתונים)

        def __getattr__(self, name):
            raise AssertionError("הודעה לא אמורה לגעת בתור הבדיקה: " + name)
    ans = note("n-2", "הודעה דרך הסנכרון")
    out = crs.apply_op(ans, {"set_id": "zilberman", "item_id": "lesson", "place_key": crs.OPS_KEY}, cq=NoQueue())
    assert out["status"] == "applied" and out["result"] == {"kind": "note", "saved": True}
    assert [m["text"] for m in phone_chat.thread()] == ["הודעה דרך הסנכרון"]
    dry = crs.apply_op(note("n-3", "ניסיון"), {"set_id": "zilberman", "item_id": "lesson", "place_key": crs.OPS_KEY}, dry=True, cq=NoQueue())
    assert dry["result"]["saved"] is False and len(phone_chat.thread()) == 1


def test_only_the_last_messages_travel_and_empty_or_long_text_is_handled(chat):
    for i in range(phone_chat.KEEP + 5):
        phone_chat.record_note({"id": f"m{i}"}, {"op": "note", "id": f"m{i}", "text": f"הודעה {i}"})
    assert phone_chat.record_note({"id": "e"}, {"op": "note", "id": "e", "text": "   "}) is None
    long = phone_chat.record_note({"id": "L"}, {"op": "note", "id": "L", "text": "א" * 5000})
    assert len(long["text"]) == phone_chat.MAX_TEXT
    assert len(phone_chat.chat_row(phone_chat.thread())["readings"]) == phone_chat.KEEP


# ------------------------------------------------------------------ 10.12.2026: צילום עם סימון, והקלטה קולית
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 40


def media_note(mid: str, text: str = "", **more) -> dict:
    import base64
    ans = note(mid, text)
    payload = json.loads(ans["names"][1])
    if more.pop("img", False):
        payload["img"] = "data:image/jpeg;base64," + base64.b64encode(JPEG).decode()
    payload.update(more)
    ans["names"] = [crs.OPS_MARK, json.dumps(payload, ensure_ascii=False)]
    return ans


def test_a_note_carries_a_marked_screenshot_and_a_voice_recording_that_is_transcribed(chat, tmp_path, monkeypatch):
    """בקשת המשתמש: "שאוכל גם להקליט... זה אוטומטית מצלם את התמונה ויהיה סימון שאני יכול לסמן מה הנקודה".
    הצילום נשמר כקובץ ונמחק מהענן; הסימון נרשם עם מה שנמצא מתחתיו; ההקלטה יורדת, מתומללת, והתמלול חוזר לטלפון."""
    chat.upload("u-1/chat/v-1.webm", b"voice-bytes")
    heard = []
    monkeypatch.setattr(phone_chat, "transcribe", lambda path: heard.append(open(path, "rb").read()) or "המילה הזאת לא נכונה")
    chat.upsert("review_answers", [media_note("v-1", "", img=True, mark={"x": 0.25, "y": 0.5, "el": {"id": "rv-pw", "text": "לחיים."}},
                                              voice={"path": "u-1/chat/v-1.webm", "secs": 7, "bytes": 11})], "id")
    fresh = phone_chat.poll_once(chat)
    assert len(fresh) == 1 and heard == [b"voice-bytes"]
    msg = fresh[0]
    assert msg["voice"]["text"] == "המילה הזאת לא נכונה" and msg["voice"]["secs"] == 7
    assert msg["mark"] == {"x": 0.25, "y": 0.5, "el": "rv-pw", "text": "לחיים."}
    assert open(os.path.join(str(tmp_path), msg["img"]), "rb").read() == JPEG
    line = phone_chat.line_of(msg)
    assert "המילה הזאת לא נכונה" in line and "rv-pw" in line and "לחיים." in line and msg["img"] in line
    saved = chat.select("review_answers", {})[0]
    assert "base64" not in saved["names"][1] and json.loads(saved["names"][1])["img_saved"] is True      # התמונה לא נשארת בענן
    row = next(r for r in chat.select("review_items", {}) if r["place_key"] == phone_chat.CHAT_KEY)["readings"][0]
    assert row["text"] == "הקלטה: המילה הזאת לא נכונה" and row["count"] == 7 and row["families"] == ["img", "mark"]
    assert phone_chat.poll_once(chat) == [] and len(heard) == 1                # לא מתומלל פעמיים


def test_a_busy_transcription_server_does_not_lose_the_recording(chat, monkeypatch):
    """השרת עסוק: ההודעה נרשמת מיד בלי תמלול, והתמלול מגיע בסיבוב הבא — בלי שהמתנה תיספר כניסיון שנכשל."""
    chat.upload("u-1/chat/v-2.webm", b"x")
    answers = [None, None, "עכשיו שמעתי"]
    monkeypatch.setattr(phone_chat, "transcribe", lambda path: answers.pop(0))
    chat.upsert("review_answers", [media_note("v-2", "תסתכל", voice={"path": "u-1/chat/v-2.webm", "secs": 3})], "id")
    first = phone_chat.poll_once(chat)
    assert first[0]["voice"]["text"] is None and "עוד לא תומללה" in phone_chat.line_of(first[0])
    assert phone_chat.shown_text(first[0]) == "תסתכל\nהקלטה (מתמלל...)"
    assert phone_chat.poll_once(chat) == []
    later = phone_chat.poll_once(chat)
    assert [m["voice"]["text"] for m in later] == ["עכשיו שמעתי"] and later[0]["voice"]["tries"] == 0
    assert phone_chat.shown_text(later[0]) == "תסתכל\nהקלטה: עכשיו שמעתי"


def test_only_the_users_own_chat_folder_is_read_and_a_broken_image_is_ignored(chat, monkeypatch):
    monkeypatch.setattr(phone_chat, "transcribe", lambda path: (_ for _ in ()).throw(AssertionError("לא אמור לתמלל קובץ זר")))
    for path in ("u-2/chat/x.webm", "u-1/chat/../../x.webm", "u-1/clips/x.webm"):
        mid = "bad-" + str(abs(hash(path)))
        assert phone_chat.record_note({"id": mid}, {"op": "note", "id": mid, "text": "", "voice": {"path": path, "secs": 2}})
    assert phone_chat.fill_media(chat) == []
    assert all(m["voice"]["tries"] == phone_chat.VOICE_TRIES and m["voice"]["text"] is None for m in phone_chat.thread())
    only_mark = phone_chat.record_note({"id": "m-1"}, {"op": "note", "id": "m-1", "text": "", "img": "data:image/jpeg;base64,!!!", "mark": {"x": 2, "y": -1}})
    assert only_mark and "img" not in only_mark and only_mark["mark"]["x"] == 1.0 and only_mark["mark"]["y"] == 0.0
    assert phone_chat.shown_text(only_mark) == "סימון על התמונה"
    assert phone_chat.record_note({"id": "e-2"}, {"op": "note", "id": "e-2", "text": "", "img": "x"}) is None      # בלי טקסט, סימון או הקלטה


# ------------------------------------------------------------------ ביקורת 10.12.2026 (ערב)
def test_a_note_the_regular_sync_recorded_is_still_shown_by_the_watcher_and_published(chat):
    """הסנכרון הקבוע קלט את ההודעה לפני המעקב: המעקב עדיין מציג אותה (פעם אחת), והשיחה בטלפון מתעדכנת כבר בסנכרון."""
    chat.upsert("review_answers", [note("s-1", "דרך הסנכרון")], "id")
    ans = chat.select("review_answers", {})[0]
    out = crs.apply_op(ans, {"set_id": "zilberman", "item_id": "lesson", "place_key": crs.OPS_KEY})
    assert out["status"] == "applied"
    chat.patch("review_answers", ["s-1"], {"status": "applied", "applied_at": "x"})
    shown = phone_chat.poll_once(chat)
    assert [m["text"] for m in shown] == ["דרך הסנכרון"]
    assert phone_chat.poll_once(chat) == []                                   # רק פעם אחת


def test_a_duplicate_record_keeps_the_first_copy_and_updates_reach_it(chat, monkeypatch):
    phone_chat._append({"id": "d-1", "from": "user", "text": "א", "at": "", "voice": {"path": "u-1/chat/d-1.webm", "secs": 2, "text": None, "tries": 0}})
    phone_chat._append({"id": "d-1", "from": "user", "text": "א", "at": "", "voice": {"path": "u-1/chat/d-1.webm", "secs": 2, "text": None, "tries": 0}})
    chat.upload("u-1/chat/d-1.webm", b"x")
    calls = []
    monkeypatch.setattr(phone_chat, "transcribe", lambda path: calls.append(path) or "שמעתי")
    phone_chat.fill_media(chat)
    phone_chat.fill_media(chat)
    assert len(calls) == 1                                                    # לא מתמלל שוב ושוב
    assert [m["voice"]["text"] for m in phone_chat.thread()] == ["שמעתי"]


def test_a_busy_server_is_not_counted_as_a_failed_try(chat, monkeypatch):
    import urllib.error
    monkeypatch.setattr(phone_chat, "_health", lambda: {"transcribe_active": False, "model_loading": False})
    def busy(*a, **k):
        raise urllib.error.HTTPError("http://x", 503, "busy", {}, None)
    monkeypatch.setattr(phone_chat.urllib.request, "urlopen", busy)
    tmp = os.path.join(phone_chat.MEDIA, "b.webm")
    os.makedirs(phone_chat.MEDIA, exist_ok=True)
    open(tmp, "wb").write(b"x")
    assert phone_chat.transcribe(tmp) is None


def test_a_note_that_cannot_be_written_does_not_block_the_other_answers(chat, monkeypatch):
    def full(*a, **k):
        raise OSError("אין מקום בכונן")
    monkeypatch.setattr(phone_chat, "record_note", full)
    out = crs.apply_op(note("f-1", "x"), {"set_id": "zilberman", "item_id": "lesson", "place_key": crs.OPS_KEY})
    assert out["status"] == "skipped" and out["result"] is None and "אין מקום" in out["note"]
