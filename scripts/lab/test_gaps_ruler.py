# -*- coding: utf-8 -*-
"""בדיקות לפערים שנמצאו באימות הדרישות (10.12.2026) — הסרגל, הגיבויים והסנכרון.

הדרישות (המפתחות מ-docs/אימות-דרישות.json):
  error-answer-reopens-place  — תשובה מהענן שנכשלה בשגיאה מחזירה את המקום ל"פתוח", אלא אם תשובה אחרת הכריעה אותו.
  ruler-log                   — הזזת תיקונים שנכשלה נרשמת ביומן תקלות הסרגל עם שם התיקייה.
  heal-ruler-safety-net       — רשת הביטחון רצה מתוך שמירת ההכרעות ומתוך ההעלאה לענן, ומחזירה תיקונים למקומם.
  decision-backups-300        — קובץ ההכרעות שומר בדיוק KEEP_BACKUPS גיבויים, ושתי שמירות באותה שנייה = שני גיבויים.
  server-stamp-before-build   — חותמת הנתונים נלקחת לפני בניית הסרגל: שינוי באמצע הבנייה גורם לבנייה מחדש.

שום הכרעה אמיתית לא נכתבת: הבדיקות עובדות על עותק זמני (zil) או על תיקיות זמניות, והשומר real_data_guard פעיל.
"""
from __future__ import annotations

import io
import json
import os
import sys
import time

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
import listen_compare_routes as lcr  # noqa: E402
import reference_corrections as rcorr  # noqa: E402
from test_check_queue import needs_zil, zil  # noqa: E402,F401 — ה-fixture של העותק הזמני


@pytest.fixture(autouse=True)
def _private_sync_log(tmp_path, monkeypatch):
    """הבדיקות לא כותבות ליומן האמיתי של הסנכרון."""
    monkeypatch.setattr(crs, "LOG_PATH", str(tmp_path / "sync.log"))


REAL_RULER_LOG = os.path.join(os.path.dirname(lcr.HERE), "logs", "ruler.log")


def _real_ruler_log_fingerprint():
    path = REAL_RULER_LOG
    return (os.path.getsize(path), os.path.getmtime(path)) if os.path.exists(path) else None


# ====================================================================== error-answer-reopens-place
@needs_zil
def test_failed_answer_reopens_an_answered_place_unless_another_answer_settled_it(zil, tmp_path):
    """דרישה: error-answer-reopens-place.
    בענן מדומה: מקום במצב "נענה" שהתשובה עליו נכשלה בשגיאה (מקום שלא קיים במחשב) — אחרי המשיכה הוא חוזר ל"פתוח",
    כדי שיישאל שוב. ומקום שתשובה אחרת באותה ריצה כבר הכריעה — תשובה שנייה שנכשלת לא פותחת אותו מחדש."""
    cloud = crs.MockCloud(str(tmp_path / "cloud"), uid="u-1")
    crs.push(cloud, [("zilberman", "lesson")], limit=0)
    items = [i for i in cloud.select("review_items", {}) if i["place_key"] not in (crs.OPS_KEY, crs.TEXT_KEY)]
    a = next(i for i in items if i["tier"] == "a")
    pick = next(r for r in a["readings"] if not r["is_ref"])
    # מקום "רפאים": שורה בענן על מקום שמיעה שלא קיים במחשב
    ghost = {**a, "id": "ghost-1", "place_key": "s:999999", "kind": "listen", "old_key": "מילה-שאיננה", "status": "answered",
             "content_hash": "ghost"}
    cloud.upsert("review_items", [ghost], "id")
    cloud.patch("review_items", [a["id"]], {"status": "answered"})            # הטלפון סימן "נענה" אחרי התשובות
    cloud.upsert("review_answers", [
        {"id": "ans-ghost", "item_id": "ghost-1", "user_id": "u-1", "kind": "pick", "chosen_text": "משהו",
         "status": "pending", "applied_at": None, "created_at": "2026-12-10T10:00:01"},
        {"id": "ans-ok", "item_id": a["id"], "user_id": "u-1", "kind": "pick", "chosen_text": pick["text"], "certain": True,
         "names": pick["names"], "status": "pending", "applied_at": None, "created_at": "2026-12-10T10:00:02"},
        # תשובה שנייה על אותו מקום, שנכשלת בשגיאה (הקלדה ריקה — "צריך לכתוב מה נאמר")
        {"id": "ans-bad", "item_id": a["id"], "user_id": "u-1", "kind": "typed", "typed_text": "   ",
         "status": "pending", "applied_at": None, "created_at": "2026-12-10T10:00:03"}], "id")
    out = crs.pull(cloud)
    answers = {x["id"]: x for x in cloud.select("review_answers", {})}
    assert answers["ans-ghost"]["status"] == "error", answers["ans-ghost"]
    assert answers["ans-ok"]["status"] == "applied"
    assert answers["ans-bad"]["status"] == "error", answers["ans-bad"]
    assert out["error"] == 2 and out["applied"] == 1
    now = {i["id"]: i for i in cloud.select("review_items", {})}
    assert now["ghost-1"]["status"] == "open", "מקום שהתשובה עליו נכשלה נשאר 'נענה' לתמיד"
    assert now[a["id"]]["status"] == "applied", "תשובה שנכשלה פתחה מחדש מקום שכבר הוכרע באותה ריצה"
    assert len(rcorr.corrections("zilberman", "lesson")) == 1                # ההכרעה של התשובה הטובה נשארה


# ====================================================================== ruler-log
def _fake_ruler_folder(tmp_path, monkeypatch, real_data_guard):
    """תיקיית שיעור מדומה בתוך benchmark_private מדומה: יומן הסרגל נכתב ל-tmp/logs/ruler.log ולא ליומן האמיתי."""
    fake_server = tmp_path / "server"
    fake_server.mkdir()
    folder = tmp_path / "benchmark_private" / "שיעור-בדיקה"
    folder.mkdir(parents=True)
    monkeypatch.setattr(sys, "path", list(sys.path))                          # _rcorr מוסיף נתיב לפי HERE — לא להשאיר אותו
    monkeypatch.setattr(lcr, "HERE", str(fake_server))
    monkeypatch.setattr(rcorr, "ROOT", str(tmp_path / "references"))
    monkeypatch.setattr(lcr, "_ruler_key", lambda f: ("zilberman", "lesson-fake") if os.path.normpath(f) == os.path.normpath(str(folder)) else None)
    monkeypatch.setattr(lcr, "_ruler_words", lambda f, state: list(state.get("words") or []))
    return str(folder), str(tmp_path / "logs" / "ruler.log")


def test_failed_remap_writes_a_line_with_the_folder_name_to_the_ruler_log(tmp_path, monkeypatch, real_data_guard):
    """דרישה: ruler-log.
    שמירת הכרעות שמזיזה את הסרגל, והזזת התיקונים נכשלת — נכתבת שורה ביומן תקלות הסרגל, עם שם התיקייה ועם השגיאה,
    כדי שתקלה כזאת לא תיבלע בשקט (כמו ב-09.12). השמירה עצמה מצליחה."""
    real_before = _real_ruler_log_fingerprint()
    folder, log = _fake_ruler_folder(tmp_path, monkeypatch, real_data_guard)

    def broken(*a, **k):
        raise OSError("ההזזה נכשלה בכוונה")
    monkeypatch.setattr(rcorr, "remap", broken)
    lcr.write_state(folder, {"words": ["אמר", "רבי", "יוחנן"]})
    lcr.save_state(folder, {"words": ["אמר", "לו", "רבי", "יוחנן"]})         # הסרגל זז במילה
    assert lcr.read_state(folder)["words"] == ["אמר", "לו", "רבי", "יוחנן"]    # ההכרעות נשמרו
    assert os.path.exists(log), "לא נכתב יומן תקלות הסרגל"
    with io.open(log, encoding="utf-8") as fh:
        lines = [x for x in fh.read().splitlines() if x.strip()]
    failed = [x for x in lines if "הזזת התיקונים נכשלה" in x]
    assert len(failed) == 1, lines
    assert "שיעור-בדיקה" in failed[0] and "OSError" in failed[0] and "ההזזה נכשלה בכוונה" in failed[0]
    assert _real_ruler_log_fingerprint() == real_before                      # היומן האמיתי לא נגע
    assert not real_data_guard


def test_ruler_log_skips_folders_outside_benchmark_private(tmp_path, monkeypatch, real_data_guard):
    """דרישה: ruler-log (הגבול שלה).
    היומן נכתב רק לתיקיות אמיתיות (בתוך benchmark_private). עותק זמני מחוץ לשם — לא נכתב כלום."""
    _folder, log = _fake_ruler_folder(tmp_path, monkeypatch, real_data_guard)
    outside = tmp_path / "copy" / "שיעור-בדיקה"
    outside.mkdir(parents=True)
    lcr.ruler_log(str(outside), "בדיקה")
    assert not os.path.exists(log)
    lcr.ruler_log(_folder, "בדיקה")
    assert os.path.exists(log)


# ====================================================================== heal-ruler-safety-net
def _setup_three_corrections_after_a_listen_spot(zil):
    q = cq.build("zilberman", "lesson")
    b = next(x for x in q["items"] if x["tier"] == "b" and len({len(r["key"].split()) for r in x["readings"]}) > 1)
    sc = decisions.base_scorer("zilberman", "lesson")
    known = [i for i in range(b["ref_end"] + 5, len(sc.base_ref)) if sc.base_known[i]]
    spots = [known[10], known[60], known[150]]
    for i in spots:
        rcorr.decide("zilberman", "lesson", rcorr.make_entry(i, i + 1, sc.base_show[i], sc.base_show[i], "ref", "בדיקה", True))
    olds = [c["old"] for c in rcorr.corrections("zilberman", "lesson")]
    main_len = len(next(r for r in b["readings"] if r["is_main"])["key"].split())
    pick = next(r for r in b["readings"] if len(r["key"].split()) != main_len)
    return b, pick, spots, olds, len(pick["key"].split()) - main_len


@needs_zil
def test_save_state_runs_the_safety_net_when_remap_fails(zil, monkeypatch):
    """דרישה: heal-ruler-safety-net (דרך שמירת ההכרעות).
    הזזת התיקונים (remap) שבורה, ורשת הביטחון האמיתית לא מוחלפת: הכרעה בשמיעה שמזיזה את הסרגל נשמרת דרך
    save_state — והתיקונים שאחרי המקום חוזרים למקומם החדש לפי המילים שלהם, בלי "לא תואמים"."""
    b, pick, spots, olds, step = _setup_three_corrections_after_a_listen_spot(zil)
    assert step != 0

    calls = []

    def broken(*a, **k):
        calls.append(1)
        raise OSError("ההזזה נכשלה (כמו כשהמחשב נתקע)")
    monkeypatch.setattr(rcorr, "remap", broken)
    cq.decide({"set": "zilberman", "item": "lesson", "id": b["id"], "answer": {"text": pick["text"]}}, via="phone")
    assert calls, "ההכרעה לא עברה דרך הזזת התיקונים — הבדיקה לא שחזרה את התקלה"
    after = rcorr.corrections("zilberman", "lesson")
    assert [c["ref_start"] for c in after] == [i + step for i in spots] and [c["old"] for c in after] == olds
    assert not ec.Scorer("zilberman", "lesson").stale
    assert any(h.get("action") == "reanchor" for h in rcorr.read_history("zilberman", "lesson"))


@needs_zil
def test_push_runs_the_safety_net_before_uploading(zil, monkeypatch, tmp_path):
    """דרישה: heal-ruler-safety-net (דרך ההעלאה לענן).
    משחזרים את התקלה (גם ההזזה וגם הרשת כבויות בזמן ההכרעה), ואז העלאה לענן מדומה — התיקונים חוזרים למקומם
    לפני ההעלאה, ולכן המקומות שכבר הוכרעו לא עולים לטלפון כ"פתוחים"."""
    b, pick, spots, olds, step = _setup_three_corrections_after_a_listen_spot(zil)

    def broken(*a, **k):
        raise OSError("ההזזה נכשלה")
    real_remap, real_heal = rcorr.remap, lcr.heal_ruler
    monkeypatch.setattr(rcorr, "remap", broken)
    monkeypatch.setattr(lcr, "heal_ruler", lambda *a, **k: None)
    cq.decide({"set": "zilberman", "item": "lesson", "id": b["id"], "answer": {"text": pick["text"]}}, via="phone")
    assert len(ec.Scorer("zilberman", "lesson").stale) == 3                   # התקלה שוחזרה
    monkeypatch.setattr(rcorr, "remap", real_remap)
    monkeypatch.setattr(lcr, "heal_ruler", real_heal)
    cq._CACHE.clear()
    cloud = crs.MockCloud(str(tmp_path / "cloud"), uid="u-1")
    crs.push(cloud, [("zilberman", "lesson")], limit=0)
    after = rcorr.corrections("zilberman", "lesson")
    assert [c["ref_start"] for c in after] == [i + step for i in spots] and [c["old"] for c in after] == olds
    assert not ec.Scorer("zilberman", "lesson").stale
    rows = cloud.select("review_items", {})
    moved = {i + step for i in spots}
    assert not [r for r in rows if r.get("kind") == "ref" and r.get("status") == "open" and r.get("ref_start") in moved], \
        "מקום שיש עליו הכרעה עלה לענן כפתוח"


# ====================================================================== decision-backups-300
class _FakeClock:
    """שעון מדומה למודול השמירה: שולטים בשנייה ובאלפיות שלה."""

    def __init__(self, t: float):
        self.t = t

    def time(self) -> float:
        return self.t

    def strftime(self, fmt, *a):
        return time.strftime(fmt, time.localtime(self.t))


def _backups(folder):
    d = os.path.join(folder, lcr.BACKUPS)
    return sorted(os.listdir(d)) if os.path.isdir(d) else []


def test_decision_backups_keep_exactly_keep_backups_newest(tmp_path, monkeypatch, real_data_guard):
    """דרישה: decision-backups-300.
    המגבלה מוקטנת ל-5 בבדיקה; אחרי 12 שמירות (11 גיבויים) נשארים בדיוק 5 — החמישה החדשים. וגם: הקבוע בקוד הוא 300."""
    assert lcr.KEEP_BACKUPS == 300
    folder = str(tmp_path / "lesson")
    os.makedirs(folder)
    clock = _FakeClock(1_800_000_000.0)
    monkeypatch.setattr(lcr, "time", clock)
    monkeypatch.setattr(lcr, "KEEP_BACKUPS", 5)
    for n in range(12):
        lcr.write_state(folder, {"n": n})
        clock.t += 1.0
    names = _backups(folder)
    assert len(names) == 5, names
    got = [json.load(io.open(os.path.join(folder, lcr.BACKUPS, x), encoding="utf-8"))["n"] for x in names]
    assert got == [6, 7, 8, 9, 10]                                            # החדשים נשארו, הישנים נמחקו
    assert lcr.read_state(folder)["n"] == 11
    assert not real_data_guard


def test_two_saves_in_the_same_second_make_two_backups(tmp_path, monkeypatch, real_data_guard):
    """דרישה: decision-backups-300 (שם עם חלקי שנייה).
    שלוש שמירות באותה שנייה בדיוק (באלפיות שונות) — שני גיבויים נפרדים, ואף אחד לא דורס את השני."""
    folder = str(tmp_path / "lesson")
    os.makedirs(folder)
    clock = _FakeClock(1_800_000_000.0)
    monkeypatch.setattr(lcr, "time", clock)
    for n, ms in enumerate((0.100, 0.400, 0.700)):
        clock.t = 1_800_000_000.0 + ms
        lcr.write_state(folder, {"n": n})
    names = _backups(folder)
    assert len(names) == 2 and len({x[:15] for x in names}) == 1, names       # אותה שנייה, שני קבצים
    got = sorted(json.load(io.open(os.path.join(folder, lcr.BACKUPS, x), encoding="utf-8"))["n"] for x in names)
    assert got == [0, 1]


# ====================================================================== server-stamp-before-build
@needs_zil
def test_stamp_is_taken_before_build_so_a_change_during_build_rebuilds_next_time(zil, monkeypatch):
    """דרישה: server-stamp-before-build (scripts/lab/ext_api.py: item_payload).
    בזמן שהסרגל נבנה, קובץ בתיקיית השיעור משתנה. החותמת שנשמרת עם הסרגל היא הישנה (מלפני הבנייה) — ולכן בקריאה
    הבאה הסרגל נבנה מחדש, ולא מוגש סרגל שנבנה מנתונים ישנים כאילו הוא עדכני."""
    import ext_api
    real_scorer = ec.Scorer
    state_file = os.path.join(zil, lcr.STATE)
    changed = []

    def scorer_that_changes_a_file(*a, **k):
        sc = real_scorer(*a, **k)
        if not changed:                                                       # רק בבנייה הראשונה
            st = os.stat(state_file)
            os.utime(state_file, (st.st_atime + 100, st.st_mtime + 100))
            changed.append(1)
        return sc
    monkeypatch.setattr(ec, "Scorer", scorer_that_changes_a_file)
    stamp_before = ec._data_stamp("zilberman", "lesson")
    ext_api.item_payload("zilberman", "lesson")
    assert changed
    with decisions._BASE_LOCK:
        saved_stamp, built = decisions._BASE[("zilberman", "lesson")]
    current = ec._data_stamp("zilberman", "lesson")
    assert current != stamp_before                                            # הקובץ אכן השתנה באמצע
    assert saved_stamp == stamp_before, "נשמרה החותמת שאחרי הבנייה — הסרגל הישן ייחשב עדכני"
    again = decisions.base_scorer("zilberman", "lesson")
    assert again is not built, "הסרגל לא נבנה מחדש אחרי שקובץ השתנה באמצע הבנייה"
    with decisions._BASE_LOCK:
        assert decisions._BASE[("zilberman", "lesson")][0] == current
    assert decisions.base_scorer("zilberman", "lesson") is again              # ועכשיו — מהזיכרון, בלי בנייה נוספת
