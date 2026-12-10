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
