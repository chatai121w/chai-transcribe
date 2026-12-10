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
import json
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
    assert crs.MARGIN == 6.0                                             # 09.12.2026: שש שניות לכל צד, כדי ש"עוד לפני / אחרי" יוכל להוסיף
    assert crs.clip_window(10.0, 12.0) == (4.0, 18.0)
    assert crs.clip_window(0.4, 1.0) == (0.0, 7.0)                       # לא לפני תחילת ההקלטה
    assert crs.clip_window(99.0, 99.8, duration=100.0) == (93.0, 100.0)  # לא אחרי הסוף
    assert crs.clip_window(None, 3.0) is None                            # מקום בלי זמן — בלי קטע
    assert crs.clip_window(5.0, None) == (0.0, 13.0)                     # בלי סוף — שתי שניות
    assert crs.clip_window(12.0, 10.0) == (4.0, 18.0)                    # הפוך — מסודר
    assert crs.clip_window(10.0, 12.0, margin=1.5) == (8.5, 13.5)        # אותו חישוב עם שוליים אחרים
    a, b = crs.clip_window(0.0, 100.0)
    assert (a, b) == (0.0, 40.0)                                         # מקום ארוך — נחתך


def test_place_in_clip_matches_phone_math():
    win = crs.clip_window(10.0, 12.0, margin=1.5)
    assert crs.place_in_clip(10.0, 12.0, *win) == (1.5, 3.5)
    assert crs.place_in_clip(10.0, 12.0, *crs.clip_window(10.0, 12.0)) == (6.0, 8.0)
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
    rows = cloud.select("review_items", {})
    assert res["zilberman/lesson"]["written"] == len(rows) > 0
    # 09.12.2026: יש גם שורה מיוחדת אחת לכל הקלטה (לתיקוני מילה ולכללי החלפה) — תמיד סגורה, ולכן לא נשאלת
    ops = [i for i in rows if i["place_key"] == crs.OPS_KEY]
    assert len(ops) == 1 and ops[0]["status"] == "closed" and ops[0]["owner_id"] == "u-1"
    # ועוד שורה מיוחדת אחת עם הטקסט המלא של ההקלטה (לתצוגת "התמלול המלא" בטלפון) — גם היא תמיד סגורה
    text = [i for i in rows if i["place_key"] == crs.TEXT_KEY]
    assert len(text) == 1 and text[0]["status"] == "closed" and sum(len(r["u"]) for r in text[0]["readings"]) > 1000
    items = [i for i in rows if i["place_key"] not in (crs.OPS_KEY, crs.TEXT_KEY)]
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
def test_pull_after_a_crash_between_applying_and_marking_in_the_cloud(zil, tmp_path):
    """טז41 (10.12.2026): התשובה הוחלה במחשב, והסבב נקטע לפני שסומנה בענן. קודם בסבב הבא "לא ברור" חזר כ"התנגשות"
    עם הערה מטעה ובלי אפשרות ביטול. עכשיו: מזהים ביומן שהתשובה כבר הוחלה — "הוחלה", לא שונה דבר, והביטול עובד."""
    import reference_corrections as rcorr
    cloud = crs.MockCloud(str(tmp_path / "cloud"), uid="u-1")
    crs.push(cloud, [("zilberman", "lesson")], limit=0)
    items = [i for i in cloud.select("review_items", {}) if i["place_key"] not in (crs.OPS_KEY, crs.TEXT_KEY)]
    a = next(i for i in items if i["kind"] == "ref")
    cloud.upsert("review_answers", [{"id": "6f1c2d3e-aaaa-bbbb-cccc-000000000001", "item_id": a["id"], "user_id": "u-1",
                                     "kind": "unclear", "status": "pending", "applied_at": None,
                                     "created_at": "2026-12-10T15:00:00"}], "id")
    real_patch, calls = cloud.patch, []

    def crash(*args, **kwargs):                                  # הסימון בענן נכשל, כמו מחשב שנכבה באמצע הסבב
        calls.append(1)
        raise crs.CloudError("החיבור נפל")

    cloud.patch = crash
    with pytest.raises(crs.CloudError):
        crs.pull(cloud)
    cloud.patch = real_patch
    assert calls and len(rcorr.corrections("zilberman", "lesson")) == 1      # הוחל במחשב, לא סומן בענן
    out = crs.pull(cloud)
    assert out["applied"] == 1 and out["conflict"] == 0
    ans = cloud.select("review_answers", {})[0]
    assert ans["status"] == "applied" and "נשארה ההכרעה הראשונה" not in (ans.get("conflict_note") or "")
    assert ans["apply_result"].get("undo") and len(rcorr.corrections("zilberman", "lesson")) == 1
    # הביטול מהטלפון עובד, כי יש אסימון ביטול
    cloud.upsert("review_answers", [{"id": "6f1c2d3e-aaaa-bbbb-cccc-000000000002", "item_id": a["id"], "user_id": "u-1",
                                     "kind": "undo", "undo_of": ans["id"], "status": "pending", "applied_at": None,
                                     "created_at": "2026-12-10T15:00:09"}], "id")
    assert crs.pull(cloud)["applied"] == 1
    assert rcorr.corrections("zilberman", "lesson") == []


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


# ====================================================================== 09.12.2026: פעולות מיוחדות דרך השורה המיוחדת
class OpsCq(FakeCq):
    def __init__(self):
        super().__init__()
        self.words, self.rules, self.removed = [], [], []

    def fix_word(self, body, via="desktop"):
        if body.get("old") == "תפוס":
            raise self.Conflict("המילה הזאת כבר תוקנה", {"new": "אחר"})
        self.words.append(body)
        return {"kind": "word", "saved": True, "index": 7, "undo": {"kind": "ref", "entry_id": "e1", "seq": 3}}

    def add_rule(self, body, via="desktop"):
        if not body.get("to"):
            raise ValueError("כלל החלפה צריך צורה נכונה")
        self.rules.append(body)
        return {"kind": "rule", "saved": True, "resolved": 4, "rule": {"id": body["id"], "from": body["from"], "to": body["to"], "prefixes": True}}

    def remove_rule(self, body, via="desktop"):
        self.removed.append(body["id"])
        return {"kind": "rule-off", "saved": True, "rule": {"id": body["id"], "from": [], "to": "", "prefixes": True}}


def _op(payload, ans_id="11111111-aaaa"):
    return {"id": ans_id, "kind": "typed", "typed_text": None, "names": [crs.OPS_MARK, json.dumps(payload, ensure_ascii=False)]}


OPS_ITEM = {"set_id": "zilberman", "item_id": "lesson", "place_key": crs.OPS_KEY, "id": "ops-1"}


def test_special_ops_are_parsed_and_routed():
    """תיקון מילה, כלל החלפה, ביטול כלל וביטול תיקון — כל אחד מגיע לפונקציה שלו, ושגיאה חוזרת כהערה ולא כקריסה."""
    assert crs.parse_op({"names": ["מאומן-שני"]}) is None and crs.parse_op({"names": []}) is None
    assert crs.parse_op(_op({"op": "rule"})) == {"op": "rule"}
    cq = OpsCq()
    word = crs.apply_op(_op({"op": "word", "place": "r:10-11", "side": "before", "d": 2, "old": "גדרה", "new": "קדירה"}), OPS_ITEM, cq=cq)
    assert word["status"] == "applied" and word["result"]["undo"]["seq"] == 3 and cq.words[0]["place"] == "r:10-11"
    assert cq.words[0]["set"] == "zilberman" and cq.words[0]["session"].startswith("cloud-")
    taken = crs.apply_op(_op({"op": "word", "place": "r:10-11", "side": "after", "d": 1, "old": "תפוס", "new": "x"}), OPS_ITEM, cq=cq)
    assert taken["status"] == "conflict" and "תפוס" in taken["note"]
    rule = crs.apply_op(_op({"op": "rule", "id": "r1", "from": ["גדרה", "גדירה"], "to": "קדירה"}), OPS_ITEM, cq=cq)
    assert rule["status"] == "applied" and rule["result"]["resolved"] == 4 and rule["result"]["rule"]["to"] == "קדירה"
    assert crs.apply_op(_op({"op": "rule", "from": ["x"], "to": ""}), OPS_ITEM, cq=cq)["status"] == "error"
    assert crs.apply_op(_op({"op": "rule-off", "id": "r1"}), OPS_ITEM, cq=cq)["status"] == "applied" and cq.removed == ["r1"]
    assert crs.apply_op(_op({"op": "לא-קיים"}), OPS_ITEM, cq=cq)["status"] == "error"
    # ביטול של תיקון מילה: לפי אסימון הביטול של הפעולה המקורית
    done = {"status": "applied", "apply_result": word["result"]}
    undo = crs.apply_op(_op({"op": "undo", "of": "w1"}), OPS_ITEM, cq=cq, lookup=lambda i: done if i == "w1" else {})
    assert undo["status"] == "applied" and cq.calls[-1][0] == "undo"
    skipped = crs.apply_op(_op({"op": "undo", "of": "nope"}), OPS_ITEM, cq=cq, lookup=lambda i: {})
    assert skipped["status"] == "applied" and skipped["result"] == {"skipped": True}
    dry = crs.apply_op(_op({"op": "rule", "id": "r2", "from": ["a"], "to": "b"}), OPS_ITEM, dry=True, cq=cq)
    assert dry["status"] == "applied" and cq.rules[-1]["dry_run"] is True


def test_ops_row_is_closed_shape_and_carries_the_rules():
    q = {"set": "zilberman", "item": "lesson", "title": "שיעור זילברמן", "item_title": "34 דקות", "version": 5,
         "rules": [{"id": "r1", "from": ["גדרה", "גדירה"], "to": "קדירה", "prefixes": True}]}
    row = crs.ops_row(q)
    assert row["place_key"] == crs.OPS_KEY and row["kind"] == "ref" and row["tier"] == "c" and row["t0"] is None
    assert row["readings"] == [{"text": "קדירה", "key": "r1", "count": 2, "families": [], "names": ["גדרה", "גדירה"],
                                "is_ref": False, "is_main": True}]
    assert set(crs.ITEM_COLUMNS) - {"status", "owner_id"} <= set(row)
    assert crs.ops_row({**q, "rules": []})["content_hash"] != row["content_hash"]           # שינוי בכללים = שורה שמתעדכנת
    # 09.12.2026 — כלל קבוע (לכל השיעורים) וכלל עם תנאי מגיעים לטלפון מסומנים
    perm = crs.ops_row({**q, "rules": [{"id": "g1", "from": ["מרשל"], "to": 'מהרש"ל', "prefixes": True, "scope": "global"},
                                        {"id": "y1", "from": ["צוללת"], "to": "סולדת", "prefixes": True, "after": ["יד"]}]})
    assert [(r.get("scope"), r.get("after")) for r in perm["readings"]] == [("global", None), (None, ["יד"])]
    # כלל עם תנאי "לפני" או ברמת "אחוזים גבוהים" נוסע עם text ריק והיעד ב-to (אפליקציה ישנה מתעלמת ממנו), ועם מונה העריכות
    new = crs.ops_row({**q, "rules": [{"id": "a", "from": ["אתה"], "to": "תתאה", "prefixes": True, "next": ["טועה"], "sure": False, "edits": 2},
                                       {"id": "y1", "from": ["צוללת"], "to": "סולדת", "prefixes": True, "after": ["יד"]}]})
    assert [(r["text"], r.get("to"), r.get("next"), r.get("sure"), r.get("edits")) for r in new["readings"]] ==         [("", "תתאה", ["טועה"], False, 2), ("סולדת", None, None, None, None)]
    # כלל "לפי נושא" נושא את הנושאים, והשורה נושאת את נושאי השיעור ("נוסח" בלי text ובלי to — אפליקציה ישנה מתעלמת)
    topic = crs.ops_row({**q, "topics": ["גמרא", "הלכה"], "rules": [{"id": "h", "from": ["חומרה"], "to": "חומרא", "prefixes": True,
                                                                    "scope": "global", "topics": ["גמרא", "הלכה"]}]})
    assert topic["readings"][0]["topics"] == ["גמרא", "הלכה"] and topic["readings"][0]["scope"] == "global"
    assert topic["readings"][-1] == {"text": "", "key": "@topics", "count": 0, "families": [], "names": ["גמרא", "הלכה"], "is_ref": False, "is_main": False}


def test_pull_routes_ops_and_never_reopens_or_closes_the_ops_item(tmp_path):
    """משיכה: פעולה שנשלחה אל השורה המיוחדת מוחלת, שורת התשובה מסומנת, והשורה המיוחדת נשארת סגורה."""
    cloud = crs.MockCloud(str(tmp_path))
    cloud.upsert("review_items", [{"set_id": "zilberman", "item_id": "lesson", "place_key": crs.OPS_KEY, "status": "closed", "owner_id": cloud.uid}],
                 "owner_id,set_id,item_id,place_key")
    ops_id = cloud.select("review_items", {"select": "*"})[0]["id"]
    cloud.upsert("review_answers", [{"id": "a1", "item_id": ops_id, "status": "pending", "applied_at": None, "created_at": "2026-12-09T15:00:00",
                                     **{k: v for k, v in _op({"op": "rule", "id": "r9", "from": ["גדרה"], "to": "קדירה"}).items() if k != "id"}}], "id")
    cq = OpsCq()
    cq.wait = None
    summary = crs.pull(cloud, cq=cq)
    assert summary["applied"] == 1 and cq.rules[0]["id"] == "r9"
    ans = cloud.select("review_answers", {"select": "*"})[0]
    assert ans["status"] == "applied" and ans["apply_result"]["rule"]["to"] == "קדירה"
    assert cloud.select("review_items", {"select": "*"})[0]["status"] == "closed"


def test_new_place_never_overwrites_a_row_the_user_already_answered():
    """09.12.2026 — מפתח של מקום בסרגל הוא מספרי מילים, והסרגל זז. מקום אחר שנופל על אותם מספרים לא נכתב על
    שורה שכבר נענתה (כך תשובה ישנה נשארה מחוברת למילה אחרת: "יומו. ← אפילו"), אלא מקבל שורה חדשה."""
    def row(key, old_key, t0, kind="ref"):
        return {"place_key": key, "kind": kind, "old_key": old_key, "t0": t0, "content_hash": old_key}
    existing = {
        "r:10-11": {"id": "A", "place_key": "r:10-11", "status": "applied", "old_key": "אפילו", "t0": 100.0},   # נענה; המקום עצמו זז הלאה
        "r:20-21": {"id": "B", "place_key": "r:20-21", "status": "applied", "old_key": "סיר", "t0": 200.0},     # נענה, וחזר לתור (אותו מקום)
        "r:30-31": {"id": "C", "place_key": "r:30-31", "status": "closed", "old_key": "ישן", "t0": 300.0},      # נסגר בלי תשובה
        "r:40-41": {"id": "D", "place_key": "r:40-41", "status": "open", "old_key": "פתוח", "t0": 400.0},
        "s:5": {"id": "E", "place_key": "s:5", "status": "applied", "old_key": "", "t0": 50.0},
    }
    rows = [row("r:10-11", "יומו", 1725.0), row("r:20-21", "סיר", 200.4), row("r:30-31", "חדש", 310.0), row("r:40-41", "אחר", 410.0),
            row("s:5", "", 50.0, "listen"), row("r:50-51", "לגמרי-חדש", 500.0)]
    crs.assign_keys(rows, existing)
    keys = [r["place_key"] for r in rows]
    assert keys[0].startswith("r:10-11~") and len(keys[0]) > len("r:10-11~")       # מקום אחר על שורה שנענתה: שורה חדשה
    assert keys[1:] == ["r:20-21", "r:30-31", "r:40-41", "s:5", "r:50-51"]          # אותו מקום / בלי תשובה / פתוח / שמיעה / חדש
    assert crs.base_key(keys[0]) == "r:10-11" and crs.base_key("s:5") == "s:5"
    write, close = crs.plan_push(rows, existing, "u")
    assert "A" not in close and not any(w["place_key"] == "r:10-11" for w in write)  # השורה הישנה, עם התשובה שלה, לא נגעו בה
    # בסיבוב הבא השורה החדשה כבר קיימת בענן: אותו מקום ממשיך בה, ולא נפתחת עוד אחת
    existing[keys[0]] = {"id": "A2", "place_key": keys[0], "status": "open", "old_key": "יומו", "t0": 1725.0}
    again = [row("r:10-11", "יומו", 1725.2)]
    crs.assign_keys(again, existing)
    assert again[0]["place_key"] == keys[0]
    # גם אחרי שענו עליה, ומקום שלישי נופל על אותם מספרים: עוד שורה חדשה, שונה משתי הקודמות
    existing[keys[0]]["status"] = "applied"
    third = [row("r:10-11", "שלישי", 900.0)]
    crs.assign_keys(third, existing)
    assert third[0]["place_key"].startswith("r:10-11~") and third[0]["place_key"] != keys[0]


def test_a_stuck_audio_tool_keeps_the_full_audio_that_is_already_in_the_cloud(tmp_path, monkeypatch):
    """ביקורת 10.12.2026: תוכנת השמע נתקעה, אורך ההקלטה לא ידוע — והשורה של התמלול המלא נכתבה מחדש בלי שמע, ובטלפון
    נעלמה ההשמעה. עכשיו נשאר השמע שכבר בענן; וכל סבב חדש מנסה שוב את תוכנת השמע."""
    src = tmp_path / "audio.mp3"
    src.write_bytes(b"x" * 1000)
    cloud = crs.MockCloud(str(tmp_path / "cloud"), uid="u-1")
    q = {"set": "zilberman", "item": "lesson"}
    base = crs.full_audio_base("u-1", "zilberman", "lesson", str(src))
    assert crs.full_audio(cloud, q, str(src), None, base, False, 2040.0) == {"path": base, "duration": 2040.0}
    assert crs.full_audio(cloud, q, str(src), None, "u-1/ישן/full-9", False, 2040.0) == {"path": "u-1/ישן/full-9", "duration": 2040.0}
    assert crs.full_audio(cloud, q, None, None, None, False, None) is None                      # אין כלום — אין שמע
    monkeypatch.setattr(crs, "cut_clip", lambda *a, **k: (_ for _ in ()).throw(crs.subprocess.TimeoutExpired("ffmpeg", 1)))
    assert crs.full_audio(cloud, q, str(src), 600.0, "u-1/ישן/full-9", False, 2040.0)["path"] == "u-1/ישן/full-9"
    monkeypatch.setattr(crs, "_MEDIA", {"broken": True})
    monkeypatch.setattr(crs, "pull", lambda *a, **k: {})
    crs.run_once(cloud, "pull", [], 0, True)
    assert crs._MEDIA["broken"] is False                                                        # סבב חדש — מנסים שוב


def test_a_lock_left_by_a_process_that_is_gone_is_taken(tmp_path, monkeypatch):
    """10.12.2026: סבב שנתקע ונעצר השאיר נעילה, והסבב הבא יצא ("סנכרון אחר כבר רץ"). נעילה של תהליך שלא קיים נלקחת;
    נעילה של תהליך חי — לא."""
    lock = tmp_path / "sync.lock"
    monkeypatch.setattr(crs, "LOCK_PATH", str(lock))
    lock.write_text("999999999")                                   # תהליך שלא קיים
    assert crs._lock() and lock.read_text() == str(os.getpid())
    assert not crs._lock()                                         # התהליך הזה חי: הנעילה שלו לא נלקחת
    crs._unlock()
    assert not lock.exists()


def test_the_context_the_phone_showed_travels_with_the_answer_and_wins_over_the_row():
    """יט6 (10.12.2026): מגרסה 1.0.26 הטלפון שולח עם התשובה את שתי המילים לכל צד שהוא הציג (ברשימת השמות, "@ctx:").
    הן קובעות — גם כשהשורה בענן קיבלה בינתיים הקשר של מקום אחר. השמות של הנוסח נשארים נקיים מהסימון."""
    item = {"set_id": "zilberman", "item_id": "lesson", "place_key": "r:40-41", "old_key": "לשער",
            "context_before": ["אם", "צריך"], "context_after": ["כנגד", "כל"]}                 # השורה כבר של מקום אחר
    shown = json.dumps({"b": ["מהשולחון", "יצטרך"], "a": ["נגד", "כל"]}, ensure_ascii=False)
    ans = {"id": "c" * 8, "kind": "pick", "chosen_text": "לשער", "old_key": "לשער", "names": ["מילאי", "גמיני", "@ctx:" + shown]}
    body = crs.answer_to_request(ans, item)[1]
    assert body["ctx"] == {"before": ["מהשולחון", "יצטרך"], "after": ["נגד", "כל"]}
    assert body["names"] == ["מילאי", "גמיני"]
    # גרסה ישנה, בלי הסימון: ההקשר מהשורה, כמו קודם
    old = crs.answer_to_request({**ans, "names": ["מילאי"]}, item)[1]
    assert old["ctx"] == {"before": ["אם", "צריך"], "after": ["כנגד", "כל"]} and old["names"] == ["מילאי"]
    # סימון שבור — לא מפיל: חוזרים להקשר מהשורה
    bad = crs.answer_to_request({**ans, "names": ["@ctx:{לא תקין"]}, item)[1]
    assert bad["ctx"]["before"] == ["אם", "צריך"] and bad["names"] == []


def test_a_stuck_audio_tool_does_not_freeze_the_sync(monkeypatch):
    """10.12.2026: תוכנת השמע נתקעה במחשב, והסנכרון נתקע איתה מ-14:44 (התשובות מהטלפון לא נקלטו). עכשיו: אחרי הזמן
    הקצוב ממשיכים, ובאותו סבב לא מפעילים אותה שוב — וגם מדידת האורך מחזירה "לא ידוע" במקום להיתקע."""
    import subprocess
    import time
    monkeypatch.setattr(crs, "_MEDIA", {"broken": False})
    slow = [sys.executable, "-c", "import time; time.sleep(60)"]
    t0 = time.time()
    with pytest.raises(subprocess.TimeoutExpired):
        crs._run_media(slow, 1)
    assert time.time() - t0 < 10 and crs._MEDIA["broken"]
    t1 = time.time()
    with pytest.raises(subprocess.TimeoutExpired):
        crs._run_media([sys.executable, "-c", "print(1)"], 30)       # באותו סבב: לא מנסים שוב
    assert time.time() - t1 < 1
    assert crs._audio_duration("לא-קיים.mp3") is None
    monkeypatch.setattr(crs, "_MEDIA", {"broken": False})
    assert crs._run_media([sys.executable, "-c", "print(1)"], 30) == 0       # תוכנה שעובדת: כרגיל


def test_answer_goes_to_the_words_the_user_saw_even_if_the_row_got_another_place():
    """טז25/טז31 (10.12.2026): הסרגל זז במילה, והשורה בענן שהטלפון הציג עליה "פתוח" קיבלה את התוכן של "אחר".
    התשובה נשלחה עם המילים שהמשתמש ראה ("פתוח") — והן קובעות לאן היא הולכת, ולא המילים שבשורה עכשיו."""
    import check_queue as cq
    item = {"set_id": "zilberman", "item_id": "lesson", "place_key": "r:40-41", "old_key": "אחר"}
    ans = {"id": "a" * 8, "kind": "pick", "chosen_text": "פתוחה", "old_key": "פתוח"}
    body = crs.answer_to_request(ans, item)[1]
    assert body["old_key"] == "פתוח" and body["id"] == "r:40-41"
    # ובסרגל: "פתוח" זזה ממקום 40 ל-39, ו"אחר" במקום 40 — המקום שהתשובה חלה עליו הוא של "פתוח"
    ruler = [f"מילה{i}" for i in range(39)] + ["פתוח", "אחר"] + [f"עוד{i}" for i in range(20)]
    assert cq._relocate(ruler, 40, 41, body["old_key"]) == (39, 40)
    # מילה שמופיעה יותר מפעם אחת בסביבה: לא מנחשים — התשובה לא מוחלת, והמקום יישאל שוב
    twice = ruler[:30] + ["פתוח"] + ruler[31:]
    with pytest.raises(cq.Conflict):
        cq._relocate(twice, 40, 41, "פתוח")
    # תשובה בלי מילים (גרסה ישנה של האפליקציה): מילות השורה, כמו קודם
    assert crs.answer_to_request({**ans, "old_key": None}, item)[1]["old_key"] == "אחר"


def test_answer_on_a_suffixed_row_goes_to_the_plain_place():
    item = {"set_id": "zilberman", "item_id": "lesson", "place_key": "r:10-11~ab12cd", "old_key": "יומו"}
    op, body = crs.answer_to_request({"id": "x" * 8, "kind": "pick", "chosen_text": "יומו"}, item)
    assert op == "decide" and body["id"] == "r:10-11" and body["old_key"] == "יומו"


def test_text_row_carries_the_whole_text_and_word_at_is_routed():
    text = {"set": "zilberman", "item": "lesson", "title": "ש", "item_title": "ה", "version": 9, "words": 4,
            "chunks": [{"key": "0", "t0": 1.5, "u": ["אחת", ["קדירה", "גדרה", "f", "c1", 1], "שלוש"]}, {"key": "3", "t0": 9.0, "u": ["ארבע"]}]}
    row = crs.text_row(text)
    assert row["place_key"] == crs.TEXT_KEY == "@text" and row["source_version"] == "9"
    assert [r["key"] for r in row["readings"]] == ["0", "3"] and row["readings"][0]["u"][1] == ["קדירה", "גדרה", "f", "c1", 1]
    assert row["readings"][0]["t0"] == 1.5 and crs.text_row(text)["content_hash"] == row["content_hash"]
    changed = {**text, "chunks": [{"key": "0", "t0": 1.5, "u": ["אחת", "גדרה", "שלוש"]}, text["chunks"][1]]}
    assert crs.text_row(changed)["content_hash"] != row["content_hash"]

    class Cq:
        class Conflict(Exception):
            pass
        VIA_HE: dict = {}
        seen = []

        def fix_at(self, body, via="desktop"):
            Cq.seen.append((body, via))
            return {"kind": "word-at", "saved": True, "undo": {"kind": "ref", "entry_id": "e1"}}
    ans = {"id": "a" * 8, "kind": "typed", "names": [crs.OPS_MARK, json.dumps({"op": "word-at", "s": 5, "e": 6, "old": "גדרה", "new": "קדירה"}, ensure_ascii=False)]}
    out = crs.apply_op(ans, {"set_id": "zilberman", "item_id": "lesson", "place_key": crs.OPS_KEY}, cq=Cq())
    assert out["status"] == "applied" and out["result"]["undo"]["entry_id"] == "e1"
    body, via = Cq.seen[0]
    assert (body["s"], body["e"], body["old"], body["new"], body["set"]) == (5, 6, "גדרה", "קדירה", "zilberman")


def test_full_audio_goes_up_in_five_minute_pieces_and_the_text_row_points_to_it():
    """09.12.2026 — המשתמש: "שלוחץ על מילה יקפוץ למעלה נגן... שאוכל לשמוע את אותו קטע". השמע המלא עולה בקטעים של חמש
    דקות עם חפיפה (קובץ במאגר מוגבל ל-2 מגה), ושורת הטקסט נושאת את התיקייה, את אורך ההקלטה ואת הזמן של כל מילה."""
    segs = crs.full_segments(2040.0)                                               # 34 דקות
    assert len(segs) == 7 and segs[0] == (0, 0.0, 315.0) and segs[1] == (1, 285.0, 615.0) and segs[-1] == (6, 1785.0, 2040.0)
    assert all(b - a <= crs.SEG_LEN + 2 * crs.SEG_PAD for _k, a, b in segs)        # 330 שניות ב-24 קילוביט: כמגה אחד
    assert crs.full_segments(300.0) == [(0, 0.0, 300.0)] and crs.full_segments(0) == []
    text = {"set": "zilberman", "item": "lesson", "title": "ש", "item_title": "ל", "version": 3,
            "chunks": [{"key": "0", "t0": 0.5, "u": ["א", ["ב ג", "ב ג", "o", "s:1", 2]], "t": [0.5, 1.2]}]}
    plain = crs.text_row(text)
    assert plain["clip_path"] is None and plain["readings"][0]["t"] == [0.5, 1.2] and "audio" not in plain["readings"][0]
    row = crs.text_row(text, {"path": "u1/zilberman/lesson/full-123", "duration": 2040.04})
    assert (row["clip_path"], row["clip_t0"], row["clip_t1"]) == ("u1/zilberman/lesson/full-123", 0.0, 2040.04)
    assert row["readings"][0]["audio"] == {"seg": crs.SEG_LEN, "pad": crs.SEG_PAD}

    class Cloud:
        uid, sent = "u1", []
        def upload(self, path, data, content_type="audio/ogg"):
            self.sent.append(path)
    cloud = Cloud()
    q = {"set": "zilberman", "item": "lesson"}
    assert crs.full_audio(cloud, q, None, None, None, False) is None               # אין שמע
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as fh:
        fh.write(b"x" * 77)
    try:
        base = crs.full_audio_base("u1", "zilberman", "lesson", fh.name)
        assert base == "u1/zilberman/lesson/full-77"
        assert crs.full_audio(cloud, q, fh.name, 2040.0, base, False) == {"path": base, "duration": 2040.0} and cloud.sent == []     # כבר הועלה
        assert crs.full_audio(cloud, q, fh.name, 2040.0, None, True) == {"path": base, "duration": 2040.0} and cloud.sent == []      # ניסיון יבש
    finally:
        os.remove(fh.name)
