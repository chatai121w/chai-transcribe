# -*- coding: utf-8 -*-
"""בדיקות לסנכרון בדיקת התמלולים בענן (08.12.2026).

  חלון הקטע: שוליים, גבולות ההקלטה, מקום ארוך, מקום בלי זמן — ואותו חשבון כמו בטלפון.
  תשובה ← בקשה: בחירה / הקלדה / לא ברור / ביטול הולכים לאותן פונקציות של הבדיקה המקומית.
  תכנון ההעלאה: רק חדש או שהשתנה; מקום שיצא מהתור נסגר; תשובה בדרך לא נדרסת.
  מקצה לקצה (על עותק זמני של שיעור זילברמן, ענן מדומה בתיקייה): תשובה מהטלפון נכנסת לקובץ התיקונים עם המקור
  "נענה בטלפון (ענן)"; מקום בדף השמיעה נכנס לקובץ ההכרעות; התנגשות — הראשון קובע והערה נרשמת; ביטול.
  ההנחות על ההרשאות בענן (קובץ המיגרציה): כל טבלה מוגנת, רק הבעלים, המאגר פרטי.
שום הכרעה אמיתית לא נכתבת (ה-fixture zil מוודא בסוף שהקבצים האמיתיים לא השתנו).
"""
from __future__ import annotations

import glob
import os
import re
import sys

import pytest

LAB = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(LAB))
for p in (LAB, os.path.join(ROOT, "scripts"), os.path.join(ROOT, "server")):
    if p not in sys.path:
        sys.path.insert(0, p)

import cloud_review_sync as crs  # noqa: E402
from test_check_queue import needs_zil, zil  # noqa: E402,F401 — ה-fixture של העותק הזמני


@pytest.fixture(autouse=True)
def _private_log(tmp_path, monkeypatch):
    """הבדיקות לא כותבות ליומן האמיתי של הסנכרון."""
    monkeypatch.setattr(crs, "LOG_PATH", str(tmp_path / "sync.log"))


# ====================================================================== חלון הקטע
def test_clip_window_margins_and_bounds():
    assert crs.clip_window(10.0, 12.0) == (8.5, 13.5)
    assert crs.clip_window(0.4, 1.0) == (0.0, 2.5)                       # לא לפני תחילת ההקלטה
    assert crs.clip_window(99.0, 99.8, duration=100.0) == (97.5, 100.0)  # לא אחרי הסוף
    assert crs.clip_window(None, 3.0) is None                            # מקום בלי זמן — בלי קטע
    assert crs.clip_window(5.0, None) == (3.5, 8.5)                      # בלי סוף — שתי שניות
    assert crs.clip_window(12.0, 10.0) == (8.5, 13.5)                    # הפוך — מסודר
    a, b = crs.clip_window(0.0, 100.0)
    assert (a, b) == (0.0, 40.0)                                         # מקום ארוך — נחתך


def test_place_in_clip_matches_phone_math():
    win = crs.clip_window(10.0, 12.0)
    assert crs.place_in_clip(10.0, 12.0, *win) == (1.5, 3.5)
    assert crs.place_in_clip(0.4, 1.0, *crs.clip_window(0.4, 1.0)) == (0.4, 1.0)
    assert crs.place_in_clip(None, 1.0, 0, 2) is None
    # אותם מקרים בבדיקה של הטלפון (src/lib/review/clipWindow.test.ts)
    ts = open(os.path.join(ROOT, "src", "lib", "review", "clipWindow.test.ts"), encoding="utf-8").read()
    assert "[1.5, 3.5]" in ts and "[0.4, 1]" in ts


def test_clip_path_owner_first():
    p = crs.clip_path("u-1", "zilberman", "lesson", 8.5, 13.5)
    assert p == "u-1/zilberman/lesson/850-1350.ogg"
    assert crs.clip_path("u", "x y", "א/ב", 0, 1).split("/")[0] == "u" and p.count("/") == 3


# ====================================================================== תשובה ← בקשה
ITEM = {"id": "it-1", "set_id": "zilberman", "item_id": "lesson", "place_key": "r:5-6", "old_key": "אפילו"}


def test_answer_mapping():
    op, b = crs.answer_to_request({"id": "a1", "kind": "pick", "chosen_text": "ואפילו", "certain": True,
                                   "names": ["פורטל-גדול"]}, ITEM)
    assert op == "decide" and b["answer"] == {"text": "ואפילו"} and b["certain"] is True
    assert b["id"] == "r:5-6" and b["old_key"] == "אפילו" and b["names"] == ["פורטל-גדול"] and b["set"] == "zilberman"
    _, b = crs.answer_to_request({"id": "a2", "kind": "typed", "typed_text": "ואפי'"}, ITEM)
    assert b["answer"] == {"typed": "ואפי'"} and b["certain"] is False
    _, b = crs.answer_to_request({"id": "a3", "kind": "unclear"}, ITEM)
    assert b["answer"] == {"unclear": True}
    op, b = crs.answer_to_request({"id": "a4", "kind": "undo", "_target": {"status": "applied",
                                                                           "apply_result": {"undo": {"kind": "ref", "seq": "x"}}}}, ITEM)
    assert op == "undo" and b["undo"] == {"kind": "ref", "seq": "x"}
    with pytest.raises(crs.Skip):                       # ביטול של תשובה שלא הוחלה — אין מה לבטל
        crs.answer_to_request({"id": "a5", "kind": "undo", "_target": {"status": "conflict"}}, ITEM)
    with pytest.raises(ValueError):
        crs.answer_to_request({"id": "a6", "kind": "???"}, ITEM)


class FakeCq:
    """check_queue מזויף: רושם מה נקרא, ויכול לזרוק "כבר הוכרע"."""

    class Conflict(Exception):
        def __init__(self, message, current=None):
            super().__init__(message)
            self.current = current

    def __init__(self, conflict=None):
        self.calls = []
        self.conflict = conflict
        self.VIA_HE = {}

    def decide(self, body, via="desktop"):
        self.calls.append(("decide", body, via))
        if self.conflict is not None:
            raise self.Conflict("המקום הזה כבר הוכרע במכשיר אחר", self.conflict)
        return {"kind": "ref", "saved": True, "undo": {"kind": "ref", "seq": "s1"}, "entry": {"big": "x"}}

    def undo(self, body, via="desktop"):
        self.calls.append(("undo", body, via))
        return {"saved": True, "kind": "ref"}


def test_apply_answer_paths():
    fake = FakeCq()
    out = crs.apply_answer({"id": "a1", "kind": "pick", "chosen_text": "ואפילו"}, ITEM, cq=fake)
    assert out["status"] == "applied" and out["result"]["undo"] == {"kind": "ref", "seq": "s1"} and "entry" not in out["result"]
    assert fake.calls[0][2] == "cloud" and fake.VIA_HE["cloud"] == "נענה בטלפון (ענן)"
    # הוכרע אחרת במחשב — הראשון קובע
    fake = FakeCq(conflict={"new": "אפילו"})
    out = crs.apply_answer({"id": "a1", "kind": "pick", "chosen_text": "ואפילו"}, ITEM, cq=fake)
    assert out["status"] == "conflict" and "\"אפילו\"" in out["note"] and "נשארה ההכרעה הראשונה" in out["note"]
    # הוכרע במחשב בדיוק כך (גם עם הבדל פיסוק) — לא התנגשות
    fake = FakeCq(conflict={"new": "ואפילו,"})
    assert crs.apply_answer({"id": "a1", "kind": "pick", "chosen_text": "ואפילו"}, ITEM, cq=fake)["status"] == "applied"
    # ניסיון — dry_run עובר הלאה
    fake = FakeCq()
    crs.apply_answer({"id": "a1", "kind": "unclear"}, ITEM, dry=True, cq=fake)
    assert fake.calls[0][1]["dry_run"] is True
    # ביטול של תשובה שלא הוחלה — "הוחל" בלי לקרוא לכלום
    fake = FakeCq()
    out = crs.apply_answer({"id": "a9", "kind": "undo", "_target": {"status": "pending"}}, ITEM, cq=fake)
    assert out["status"] == "applied" and out["result"] == {"skipped": True} and fake.calls == []


# ====================================================================== תכנון ההעלאה
def _row(key, h="h1", clip=None):
    return {"place_key": key, "content_hash": h, "clip_path": clip}


def test_plan_push_only_new_or_changed():
    rows = [_row("r:1-2"), _row("r:3-4", "h2"), _row("s:7"), _row("r:9-10")]
    existing = {"r:1-2": {"id": "1", "content_hash": "h1", "status": "open", "clip_path": None},     # לא השתנה
                "r:3-4": {"id": "2", "content_hash": "old", "status": "answered", "clip_path": None},  # השתנה, תשובה בדרך
                "s:7": {"id": "3", "content_hash": "h1", "status": "closed", "clip_path": None},      # חזר לתור
                "r:50-51": {"id": "4", "content_hash": "x", "status": "open"},                       # יצא מהתור
                "r:60-61": {"id": "5", "content_hash": "x", "status": "answered"}}                   # יצא, אבל תשובה בדרך
    write, close = crs.plan_push(rows, existing, "owner")
    got = {w["place_key"]: w["status"] for w in write}
    assert got == {"r:3-4": "answered", "s:7": "open", "r:9-10": "open"}
    assert all(w["owner_id"] == "owner" for w in write)
    assert close == ["4"]
    # קטע חדש לאותו מקום — נכתב מחדש
    write, _ = crs.plan_push([_row("r:1-2", clip="o/a.ogg")], existing, "owner")
    assert [w["place_key"] for w in write] == ["r:1-2"]


def test_item_row_hash():
    q = {"set": "zilberman", "item": "lesson", "title": "ש", "item_title": "ה", "version": 7}
    it = {"id": "r:1-2", "kind": "ref", "tier": "a", "score": 2, "why": "w", "ref_start": 1, "ref_end": 2, "old_key": "א",
          "before": ["x"], "place": "א", "after": ["y"], "t0": 1.0, "t1": 1.5,
          "readings": [{"text": "א", "key": "א", "count": 3, "names": ["n"], "families": ["גוגל"], "is_ref": True}]}
    a = crs.item_row(q, it, 0)
    assert a["readings"][0] == {"text": "א", "key": "א", "count": 3, "families": ["גוגל"], "names": ["n"], "is_ref": True, "is_main": False}
    assert crs.item_row(q, it, 0)["content_hash"] == a["content_hash"]
    assert crs.item_row(q, {**it, "place": "ב"}, 0)["content_hash"] != a["content_hash"]
    assert crs.item_row({**q, "version": 8}, it, 0)["content_hash"] == a["content_hash"]   # גרסה בלבד — לא "השתנה"


# ====================================================================== מקצה לקצה על עותק זמני
@needs_zil
def test_end_to_end_with_mock_cloud(zil, tmp_path):
    import check_queue as cq
    import decisions
    import listen_compare_routes as lcr
    import reference_corrections as rcorr
    cloud = crs.MockCloud(str(tmp_path / "cloud"), uid="u-1")
    res = crs.push(cloud, [("zilberman", "lesson")], limit=0)
    items = cloud.select("review_items", {})
    assert res["zilberman/lesson"]["written"] == len(items) > 0
    assert all(i["owner_id"] == "u-1" and i["status"] == "open" for i in items)
    # בלי שינוי — לא נכתב שוב
    assert crs.push(cloud, [("zilberman", "lesson")])["zilberman/lesson"]["written"] == 0

    a = next(i for i in items if i["tier"] == "a")
    pick = next(r for r in a["readings"] if not r["is_ref"])
    b = next(i for i in items if i["kind"] == "listen")
    b_pick = b["readings"][0]
    cloud.upsert("review_answers", [
        {"id": "ans-1", "item_id": a["id"], "user_id": "u-1", "kind": "pick", "chosen_text": pick["text"], "certain": True,
         "names": pick["names"], "status": "pending", "applied_at": None, "created_at": "2026-12-08T10:00:01"},
        {"id": "ans-2", "item_id": a["id"], "user_id": "u-1", "kind": "unclear", "status": "pending", "applied_at": None,
         "created_at": "2026-12-08T10:00:02"},                                 # מכשיר שני על אותו מקום — אחרי
        {"id": "ans-3", "item_id": b["id"], "user_id": "u-1", "kind": "pick", "chosen_text": b_pick["text"],
         "status": "pending", "applied_at": None, "created_at": "2026-12-08T10:00:03"}], "id")
    out = crs.pull(cloud)
    assert out["applied"] == 2 and out["conflict"] == 1
    corrs = rcorr.corrections("zilberman", "lesson")
    assert len(corrs) == 1 and corrs[0]["new"] == pick["text"] and corrs[0]["certain"]
    assert abs(corrs[0]["ref_start"] - a["ref_start"]) <= 6        # זז יחד עם הסרגל אחרי ההכרעה בשמיעה שלפניו
    assert corrs[0]["source"].startswith("נענה בטלפון (ענן)")
    row = next(r for r in decisions.read_log("zilberman", "lesson") if r.get("action") == "decide")
    assert row["via"] == "cloud" and decisions.log_view("zilberman", "lesson")["entries"][-1]["via_he"] == "נענה בטלפון (ענן)"
    st = lcr.read_state(zil)
    assert st["decisions"][str(b["spot_id"])] is not None and st["meta"][lcr.QUIZ][str(b["spot_id"])]["via"] == "cloud"
    answers = {x["id"]: x for x in cloud.select("review_answers", {})}
    assert answers["ans-1"]["status"] == "applied" and answers["ans-1"]["applied_at"]
    assert answers["ans-2"]["status"] == "conflict" and "נשארה ההכרעה הראשונה" in answers["ans-2"]["conflict_note"]
    items_now = {i["id"]: i for i in cloud.select("review_items", {})}
    assert items_now[a["id"]]["status"] in ("applied", "conflict")
    # משיכה שנייה — אין מה להחיל
    assert crs.pull(cloud)["total"] == 0
    # העלאה: שני המקומות יצאו מהתור במחשב — נשארים מסומנים (לא open), ולא חוזרים לטלפון
    cq._CACHE.clear()
    crs.push(cloud, [("zilberman", "lesson")])
    items_now = {i["id"]: i for i in cloud.select("review_items", {})}
    assert items_now[a["id"]]["status"] != "open" and items_now[b["id"]]["status"] != "open"
    # ביטול מהטלפון של התשובה הראשונה — התיקון יורד, והמקום חוזר לתור
    cloud.upsert("review_answers", [{"id": "ans-4", "item_id": a["id"], "user_id": "u-1", "kind": "undo", "undo_of": "ans-1",
                                     "status": "pending", "applied_at": None, "created_at": "2026-12-08T10:00:09"}], "id")
    assert crs.pull(cloud)["applied"] == 1
    assert rcorr.corrections("zilberman", "lesson") == []
    cq._CACHE.clear()
    crs.push(cloud, [("zilberman", "lesson")])
    # (המקום יכול לקבל מזהה חדש אם הסרגל זז בגלל ההכרעה בשמיעה — מחפשים לפי המילים)
    assert any(i["status"] == "open" and i["old_key"] == a["old_key"] and i["tier"] == a["tier"]
               for i in cloud.select("review_items", {}))


@needs_zil
def test_pull_dry_run_writes_nothing(zil, tmp_path):
    import reference_corrections as rcorr
    cloud = crs.MockCloud(str(tmp_path / "cloud"), uid="u-1")
    crs.push(cloud, [("zilberman", "lesson")], limit=5)
    a = cloud.select("review_items", {})[0]
    cloud.upsert("review_answers", [{"id": "d-1", "item_id": a["id"], "kind": "unclear", "status": "pending",
                                     "applied_at": None, "created_at": "2026-12-08T10:00:01"}], "id")
    out = crs.pull(cloud, dry=True)
    assert out["applied"] == 1 and rcorr.corrections("zilberman", "lesson") == []
    assert cloud.select("review_answers", {})[0]["status"] == "pending"


# ====================================================================== ההנחות על ההרשאות בענן
MIGRATION = sorted(glob.glob(os.path.join(ROOT, "supabase", "migrations", "*_cloud_review.sql")))


def test_migration_rls_assumptions():
    """מה שהסנכרון והטלפון מניחים על הענן — כתוב במיגרציה:
    1. שתי הטבלאות מוגנות (RLS), ולמשתמש שלא התחבר אין שום הרשאה.
    2. כל מדיניות שייכת למשתמש המחובר ובודקת auth.uid() (הבעלים בלבד).
    3. תשובה אפשר לכתוב רק על מקום של אותו משתמש; למחוק — רק לפני שהמחשב החיל אותה.
    4. מאגר הקטעים פרטי, והתיקייה הראשונה בנתיב היא מזהה המשתמש (כמו clip_path).
    5. אין BEGIN/COMMIT ואין סודות; הכול ניתן להרצה חוזרת."""
    assert MIGRATION, "חסר קובץ המיגרציה"
    sql = open(MIGRATION[-1], encoding="utf-8").read()
    code = "\n".join(line.split("--", 1)[0] for line in sql.splitlines())
    for table in ("review_items", "review_answers"):
        assert f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY" in code
        assert f"REVOKE ALL ON public.{table} FROM anon" in code
        assert f"CREATE TABLE IF NOT EXISTS public.{table}" in code
    policies = re.findall(r"CREATE POLICY[^;]+;", code)
    assert len(policies) == 12          # 4 לכל טבלה + 4 למאגר
    for pol in policies:
        assert "TO authenticated" in pol and "auth.uid()" in pol, pol
        name = re.search(r'CREATE POLICY "([^"]+)"', pol).group(1)
        assert f'DROP POLICY IF EXISTS "{name}"' in code
    insert_ans = next(p for p in policies if "review_answers owner insert" in p)
    assert "i.owner_id = auth.uid()" in insert_ans
    assert "applied_at IS NULL" in next(p for p in policies if "delete unapplied" in p)
    assert re.search(r"VALUES \('review-clips', 'review-clips', false", code)
    assert code.count("(storage.foldername(name))[1] = auth.uid()::text") >= 4
    assert not re.search(r"^\s*(BEGIN|COMMIT)\s*;", code, re.M | re.I)
    assert "SECURITY DEFINER" not in code
    assert not re.search(r"password|sb_secret|service_role", code, re.I)
    # עמודות שהסנכרון כותב — קיימות בטבלה
    for col in crs.ITEM_COLUMNS + ("conflict_note",):
        assert re.search(rf"^\s+{col}\s", code, re.M), col
