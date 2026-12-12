# -*- coding: utf-8 -*-
"""בדיקות לשיעור רבי משה שפירא לחנוכה (12.12.2026): הוא נכנס כשיחה בדיוק כמו שיעור זילברמן — דף שמיעה ברשימת
השיחות, תור בדיקה עם שאלות, תמלול מלא, וסנכרון לענן לטלפון. וזילברמן עצמו לא השתנה (בדיקות התור והסנכרון שלו
רצות כמו קודם, על עותק).

שום הכרעה אמיתית לא נכתבת: בדיקה שכותבת עובדת על עותק זמני של תיקיית השיעור, והשומר real_data_guard חוסם כל
כתיבה לתיקיות האמיתיות (גם של השיעור החדש).
"""
from __future__ import annotations

import glob
import os
import shutil
import sys

import pytest

LAB = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(LAB))
for p in (LAB, os.path.join(ROOT, "scripts"), os.path.join(ROOT, "server")):
    if p not in sys.path:
        sys.path.insert(0, p)

import check_queue as cq  # noqa: E402
import cloud_review_sync as crs  # noqa: E402
import decisions  # noqa: E402
import external_compare as ec  # noqa: E402
import hub  # noqa: E402
import listen_compare_routes as lcr  # noqa: E402
import reference_corrections as rcorr  # noqa: E402
import registry as reg  # noqa: E402

REAL = ec.KNOWN_LESSONS["shapira"]["folder"]
needs_real = pytest.mark.skipif(not os.path.exists(os.path.join(REAL, "השוואה.json")),
                                reason="אין את נתוני שיעור שפירא במחשב הזה")


# ====================================================================== רישום — בכל המקומות שזילברמן רשום בהם
def test_registered_everywhere_like_zilberman():
    assert "shapira" in ec.SETS and ec.SETS["shapira"]["unit"] == ec.SETS["zilberman"]["unit"]
    assert [x["id"] for x in ec.list_items("shapira")] == ["lesson"]
    assert "shapira" in cq.SUPPORTED
    assert os.path.normcase(cq.listen_folder("shapira", "lesson")) == os.path.normcase(REAL)
    assert ("shapira", "lesson") in crs.DEFAULT_TARGETS and ("zilberman", "lesson") in crs.DEFAULT_TARGETS
    assert hub.item_of_folder("shapira-chanukah") == ("shapira", "lesson")
    assert hub.LIVE_SETS.get("shapira") == "lesson" and hub.EC_OF_SET.get("shapira") == "shapira"
    assert "shapira" in reg.SETS
    assert rcorr.FOLDER_KEYS.get("shapira-chanukah") == ("shapira", "lesson")
    assert os.path.normcase(ec.lesson_folder("zilberman")) == os.path.normcase(ec.ZIL_OLD)


def test_zilberman_folder_is_read_at_call_time(monkeypatch, tmp_path):
    """הבדיקות של זילברמן מפנות את ZIL_OLD לעותק זמני; הרשימה החדשה חייבת לעקוב אחריו, אחרת הן יכתבו לתיקייה האמיתית."""
    monkeypatch.setattr(ec, "ZIL_OLD", str(tmp_path))
    assert cq.listen_folder("zilberman", "lesson") == str(tmp_path)
    assert ec.lesson_of_folder(str(tmp_path)) == "zilberman"
    assert ec.lesson_until(str(tmp_path)) == ec.ZIL_UNTIL
    assert ec.lesson_until(REAL) == ec.KNOWN_LESSONS["shapira"]["until"]


# ====================================================================== על הנתונים האמיתיים — קריאה בלבד
@needs_real
def test_listen_list_shows_the_new_lesson_with_a_hebrew_title(real_data_guard):
    row = next(p for p in hub.listen_all() if p["name"] == "shapira-chanukah")
    assert "שפירא" in row["title"] and row["item"] == {"set": "shapira", "item": "lesson"}
    assert row["total"] > 0 and row["url"] == "/listen/shapira-chanukah/"
    assert any(p["name"] == "zilberman" for p in hub.listen_all())          # זילברמן עדיין ברשימה
    assert not real_data_guard


@needs_real
def test_the_new_lesson_is_in_the_queue_with_questions(real_data_guard):
    cq._CACHE.pop(("shapira", "lesson"), None)
    q = cq.queue("shapira", "lesson")
    assert q["total"] > 0 and q["items"], "אין שאלות לשיעור החדש"
    assert q["item_title"] == ec.KNOWN_LESSONS["shapira"]["title"]
    first = q["items"][0]
    assert len(first["readings"]) >= 2 and first["t0"] is not None        # שאלה אמיתית, עם זמן להשמעה
    assert any(it["kind"] == "listen" for it in q["items"])               # מקומות שעוד לא הוכרעו בשמיעה
    rows = {(r["set"], r["item"]): r for r in cq.overview()}
    assert rows[("shapira", "lesson")]["total"] == q["total"]
    assert not real_data_guard


@needs_real
def test_full_text_of_the_new_lesson(real_data_guard):
    t = cq.full_text("shapira", "lesson")
    units = sum(len(c["u"]) for c in t["chunks"])
    assert units > 1000 and all(c.get("t") for c in t["chunks"])           # כל הטקסט, עם זמנים להשמעה בלחיצה על מילה
    assert t["counts"]["open"] > 0                                         # המקומות הפתוחים מסומנים בתוך הטקסט
    assert not real_data_guard


# ====================================================================== הכרעות וענן — על עותק זמני
@pytest.fixture
def shap(tmp_path, monkeypatch, real_data_guard):
    if not os.path.exists(os.path.join(REAL, "השוואה.json")):
        pytest.skip("אין את נתוני שיעור שפירא במחשב הזה")
    copy = tmp_path / "shapira-chanukah"
    copy.mkdir()
    for path in glob.glob(os.path.join(REAL, "*")):
        if os.path.isfile(path) and not path.endswith(".mp3") and not path.endswith(".bak"):
            shutil.copy(path, copy / os.path.basename(path))
    monkeypatch.setitem(ec.KNOWN_LESSONS["shapira"], "folder", str(copy))
    monkeypatch.setattr(rcorr, "ROOT", str(tmp_path / "references"))
    monkeypatch.setattr(crs, "LOG_PATH", str(tmp_path / "sync.log"))   # לא ביומן האמיתי: שם "ans-1" נראה כמו תשובה אמיתית
    monkeypatch.setattr(ec.rc, "add_lesson", lambda *a, **k: None)
    monkeypatch.setattr(ec.rc, "set_last_lesson_verdict", lambda *a, **k: None)
    monkeypatch.setattr(lcr, "_ruler_key", lambda folder: ("shapira", "lesson") if os.path.normpath(folder) == os.path.normpath(str(copy)) else None)
    cq._CACHE.clear()
    with decisions._BASE_LOCK:
        decisions._BASE.clear()
    yield str(copy)
    decisions.wait_idle("shapira", "lesson", timeout=60)
    cq._CACHE.clear()
    with decisions._BASE_LOCK:
        decisions._BASE.clear()
    assert not real_data_guard, f"נגענו בהכרעות האמיתיות! {real_data_guard}"


def test_phone_round_trip_on_a_copy(shap, tmp_path):
    """העלאה לענן מדומה → תשובה מהטלפון על מקום פתוח → משיכה: ההכרעה נכתבת בדף השמיעה של השיעור (כמו בזילברמן),
    והמקום לא חוזר לטלפון כפתוח."""
    cloud = crs.MockCloud(str(tmp_path / "cloud"), uid="u-1")
    res = crs.push(cloud, [("shapira", "lesson")], limit=0)
    rows = cloud.select("review_items", {})
    assert res["shapira/lesson"]["written"] == len(rows) > 0
    text = [i for i in rows if i["place_key"] == crs.TEXT_KEY]
    assert len(text) == 1 and sum(len(r["u"]) for r in text[0]["readings"]) > 1000
    assert all(i["set_title"] == ec.SETS["shapira"]["title"] for i in rows)
    items = [i for i in rows if i["place_key"] not in (crs.OPS_KEY, crs.TEXT_KEY)]
    b = next(i for i in items if i["kind"] == "listen")
    cloud.upsert("review_answers", [{"id": "ans-1", "item_id": b["id"], "user_id": "u-1", "kind": "pick",
                                     "chosen_text": b["readings"][0]["text"], "status": "pending", "applied_at": None,
                                     "created_at": "2026-12-12T18:00:00"}], "id")
    out = crs.pull(cloud)
    assert out["applied"] == 1
    st = lcr.read_state(shap)
    assert st["decisions"][str(b["spot_id"])] is not None and st["meta"][lcr.QUIZ][str(b["spot_id"])]["via"] == "cloud"
    cq._CACHE.clear()
    crs.push(cloud, [("shapira", "lesson")])
    assert {i["id"]: i for i in cloud.select("review_items", {})}[b["id"]]["status"] != "open"
