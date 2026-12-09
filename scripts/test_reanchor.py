# -*- coding: utf-8 -*-
"""החזרת תיקוני סרגל למקומם אחרי שהסרגל זז מתחתם בלי שהם זזו (09.12.2026).

התקלה שנמצאה על הנתונים האמיתיים: הסרגל התקצר במילה אחת, 19 הכרעות של המשתמש נשארו מילה אחת ליד המקום,
הפסיקו לחול, והמקומות שלהן חזרו לתור כפתוחים. הבדיקות כאן רצות על רשימות מילים מלאכותיות ועל תיקייה זמנית.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reference_corrections as rcorr  # noqa: E402

W = lambda text: text.split()                                          # noqa: E731
BASE = W("א1 א2 א3 א4 א5 א6 א7 א8 א9 א10 א11 א12 א13 א14 א15 א16 א17 א18 א19 א20")


def corr(cid, start, old, new=None, **extra):
    n = len(old.split())
    return {"id": cid, "ref_start": start, "ref_end": start + n, "old": old, "new": new if new is not None else old,
            "decision": "pick", "confirmed": new is None, **extra}


def test_nothing_to_do_when_everything_matches():
    corrs = [corr("a", 3, "א4"), corr("b", 10, "א11 א12")]
    assert rcorr.reanchor_plan(BASE, corrs, W) == {"moves": [], "left": []}


def test_all_corrections_after_the_change_move_back_by_the_same_step():
    """המקרה האמיתי: מילה אחת ירדה מהסרגל, וכל התיקונים שאחריה נשארו גבוהים באחת."""
    shorter = [w for w in BASE if w != "א6"]                           # הסרגל התקצר במילה אחת
    corrs = [corr("before", 2, "א3"), corr("x", 9, "א10", "תיקון"), corr("y", 12, "א13 א14"), corr("z", 18, "א19")]
    plan = rcorr.reanchor_plan(shorter, corrs, W)
    assert [(m["id"], m["from"], m["to"], m["delta"]) for m in plan["moves"]] == [
        ("x", [9, 10], [8, 9], -1), ("y", [12, 14], [11, 13], -1), ("z", [18, 19], [17, 18], -1)]
    assert plan["left"] == []


def test_two_changes_give_two_steps():
    shorter = [w for w in BASE if w not in ("א3", "א12")]
    corrs = [corr("p", 5, "א6"), corr("q", 8, "א9"), corr("r", 14, "א15"), corr("s", 17, "א18")]
    plan = rcorr.reanchor_plan(shorter, corrs, W)
    assert [(m["id"], m["delta"]) for m in plan["moves"]] == [("p", -1), ("q", -1), ("r", -2), ("s", -2)]


def test_a_lone_correction_with_several_possible_places_is_left_alone():
    """מילה נפוצה שכתובה כמה פעמים בסביבה, ואין תיקון שכן שמאשר את ההזזה: לא מנחשים."""
    words = W("זה מה שאמר מה שהוא מה שכתב ועוד")
    plan = rcorr.reanchor_plan(words, [corr("m", 2, "מה")], W)          # במקום 2 כתוב "שאמר"; "מה" נמצא ב-1, 4, 6
    assert plan["moves"] == [] and plan["left"][0]["id"] == "m" and "כמה מקומות" in plan["left"][0]["why"]
    plan = rcorr.reanchor_plan(W("זה מה שאמר והוא הלך"), [corr("m", 2, "מה")], W)     # מקום אחד ויחיד: מותר
    assert [(m["id"], m["delta"]) for m in plan["moves"]] == [("m", -1)]


def test_does_not_land_on_a_newer_decision():
    """המשתמש כבר ענה שוב על המקום (במקום הנכון): התיקון הישן לא נדרס על החדש, ונשאר מדווח."""
    shorter = [w for w in BASE if w != "א6"]
    corrs = [corr("old1", 9, "א10", "ישן"), corr("new1", 8, "א10", "חדש"), corr("old2", 12, "א13")]
    plan = rcorr.reanchor_plan(shorter, corrs, W)
    assert [m["id"] for m in plan["moves"]] == ["old2"]
    assert plan["left"][0]["id"] == "old1" and "הכרעה אחרת" in plan["left"][0]["why"]


def test_words_that_are_gone_stay_reported():
    plan = rcorr.reanchor_plan(BASE, [corr("g", 4, "מילהשאיננה")], W)
    assert plan["moves"] == [] and plan["left"][0]["why"] == "המילים הישנות לא נמצאות בסביבה"


def test_reanchor_writes_once_with_backup_history_and_version(tmp_path, monkeypatch):
    monkeypatch.setattr(rcorr, "ROOT", str(tmp_path))
    shorter = [w for w in BASE if w != "א6"]
    for c in (corr("x", 9, "א10", "תיקון", certain=True, source="נענה בטלפון"), corr("y", 12, "א13 א14")):
        rcorr.decide("zilberman", "lesson", c)
    before = rcorr.load("zilberman", "lesson")
    assert len(rcorr.apply(shorter, None, before["corrections"], W)["stale"]) == 2
    dry = rcorr.reanchor("zilberman", "lesson", shorter, W, dry=True)
    assert dry["written"] is False and len(dry["moves"]) == 2 and rcorr.load("zilberman", "lesson") == before      # ניסיון יבש לא כותב
    got = rcorr.reanchor("zilberman", "lesson", shorter, W)
    after = rcorr.load("zilberman", "lesson")
    assert got["written"] and after["version"] == before["version"] + 1
    assert rcorr.apply(shorter, None, after["corrections"], W)["stale"] == []                                       # הכול חל שוב
    x = next(c for c in after["corrections"] if c["id"] == "x")
    assert (x["ref_start"], x["ref_end"], x["new"], x["certain"], x["source"]) == (8, 9, "תיקון", True, "נענה בטלפון")   # ההכרעה עצמה לא השתנתה
    applied = rcorr.apply(shorter, None, after["corrections"], W)
    assert applied["words"][8] == "תיקון" and applied["verified"][8]
    hist = rcorr.read_history("zilberman", "lesson")
    assert hist[-1]["action"] == "reanchor" and len(hist[-1]["moved"]) == 2
    assert os.listdir(os.path.join(rcorr.folder("zilberman", "lesson"), rcorr.BACKUPS))                              # נשמר עותק קודם
    again = rcorr.reanchor("zilberman", "lesson", shorter, W)                                                        # הרצה שנייה: אין מה לעשות
    assert again["written"] is False and rcorr.load("zilberman", "lesson")["version"] == after["version"]


def test_write_survives_a_reader_holding_the_file_and_the_file_never_disappears(tmp_path, monkeypatch):
    """הגורם לתקלה של 09.12: בחלונות החלפת הקובץ נכשלת כשתהליך אחר קורא אותו. עכשיו יש ניסיון חוזר,
    והגיבוי נעשה בהעתקה, כך שאין רגע שבו הקובץ חסר."""
    monkeypatch.setattr(rcorr, "ROOT", str(tmp_path))
    rcorr.decide("zilberman", "lesson", corr("x", 3, "א4"))
    path = os.path.join(rcorr.folder("zilberman", "lesson"), rcorr.FILE)
    real, calls, seen = os.replace, {"n": 0}, []

    def flaky(src, dst):
        seen.append(os.path.exists(path))                             # בכל ניסיון החלפה הקובץ הקיים עדיין במקומו
        calls["n"] += 1
        if calls["n"] <= 3:
            raise PermissionError("הקובץ תפוס")
        return real(src, dst)
    monkeypatch.setattr(os, "replace", flaky)
    monkeypatch.setattr(rcorr.time, "sleep", lambda s: None)
    rcorr.decide("zilberman", "lesson", corr("y", 8, "א9"))
    assert calls["n"] == 4 and all(seen)
    assert [c["id"] for c in rcorr.corrections("zilberman", "lesson")] == ["x", "y"]
    monkeypatch.setattr(os, "replace", lambda s, d: (_ for _ in ()).throw(PermissionError("תפוס לתמיד")))
    with pytest.raises(PermissionError):                              # כישלון אמיתי לא נבלע
        rcorr.decide("zilberman", "lesson", corr("z", 12, "א13"))
    assert [c["id"] for c in rcorr.corrections("zilberman", "lesson")] == ["x", "y"]      # והקובץ הקודם שלם


def test_read_retries_when_the_file_is_half_written(tmp_path, monkeypatch):
    path = tmp_path / "f.json"
    path.write_text('{"a": 1', encoding="utf-8")
    monkeypatch.setattr(rcorr.time, "sleep", lambda s: path.write_text('{"a": 1}', encoding="utf-8"))
    assert rcorr.read_json(str(path)) == {"a": 1}
