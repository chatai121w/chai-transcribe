# -*- coding: utf-8 -*-
"""בדיקות למאגר התוצאות האחד ולייבוא (08.12.2026).

    .venv/Scripts/python.exe -m pytest scripts/lab/test_registry.py -q
"""
import io
import json
import os
import sys

import pytest

LAB = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, LAB)
sys.path.insert(0, os.path.dirname(LAB))

import import_existing as imp  # noqa: E402
import registry as reg  # noqa: E402
from record_judge import BELOW, CORRECTION_TRACK, ENGINE_TRACK, FIRST, NEW_RECORD, WITHIN_NOISE  # noqa: E402


def entry(candidate, correct, total=1000, kind="engine", created="2026-12-01T10:00:00", item="a", set_id="daf-yomi",
          ref="r1", overlap=False, text_sha=None):
    return {"set": set_id, "item": item, "candidate": candidate, "kind": kind, "created_at": created,
            "reference_version": ref, "overlap_risk": overlap, "text_sha": text_sha or candidate,
            "score": {"correct": correct, "total": total}, "text": {"path": "x.txt"}, "origin": {"location": "בדיקה"}}


@pytest.fixture
def r(tmp_path):
    return reg.Registry(str(tmp_path / "registry.jsonl"))


# ------------------------------------------------------------------ add / query
def test_add_writes_one_line_and_is_idempotent(r):
    e = r.add(entry("מדויק", 800))
    again = r.add(entry("מדויק", 800))
    assert again["id"] == e["id"]
    with io.open(r.path, encoding="utf-8") as fh:
        assert len(fh.read().strip().splitlines()) == 1
    assert e["score"]["percent"] == 80.0 and e["score"]["errors"] == 200
    assert e["track"] == ENGINE_TRACK and e["verdict"]["verdict"] == FIRST
    # נטען מחדש מהקובץ — אותו מצב
    r2 = reg.Registry(r.path)
    assert [x["id"] for x in r2.entries] == [e["id"]]


def test_add_rejects_impossible_or_incomplete_entries(r):
    with pytest.raises(ValueError):
        r.add(entry("x", 1200, 1000))
    with pytest.raises(ValueError):
        r.add({**entry("x", 10), "kind": "magic"})
    bad = entry("x", 10)
    del bad["reference_version"]
    with pytest.raises(ValueError):
        r.add(bad)
    assert r.entries == []


def test_query_filters_and_alias(r):
    r.add(entry("מדויק", 800, item="unseen_1", set_id="daf-yomi-unseen"))
    r.add(entry("תיקון", 900, kind="correction", item="unseen_1", set_id="gemara-3min"))   # כינוי לאותו מבחן
    r.add(entry("גמיני", 850, kind="external", item="unseen_2", set_id="daf-yomi-unseen"))
    assert len(r.query(set="daf-yomi-unseen")) == 3
    assert [e["candidate"] for e in r.query(set="gemara-3min", item="unseen_1", kind="correction")] == ["תיקון"]
    assert [e["candidate"] for e in r.query(kind=("external",))] == ["גמיני"]
    assert r.query(track=CORRECTION_TRACK)[0]["candidate"] == "תיקון"


# ------------------------------------------------------------------ record / board
def test_eighty_seventy_seventy_five_record_stays_at_eighty(r):
    for i, c in enumerate((800, 700, 750)):
        r.add(entry(f"ריצה-{i}", c, created=f"2026-12-0{i + 1}T10:00:00"))
    verdicts = [e["verdict"]["verdict"] for e in r.entries]
    assert verdicts == [FIRST, BELOW, BELOW]
    assert r.entries[2]["verdict"]["holder"] == "ריצה-0"        # מול השיא, לא מול הקודם
    assert r.record("daf-yomi", "a")["candidate"] == "ריצה-0"


def test_gain_inside_noise_does_not_move_the_record(r):
    r.add(entry("א", 47164, 50169, created="2026-12-01T00:00:00"))
    r.add(entry("ב", 47182, 50169, created="2026-12-02T00:00:00"))
    assert r.entries[1]["verdict"]["verdict"] == WITHIN_NOISE
    assert r.record("daf-yomi", "a")["candidate"] == "א"
    r.add(entry("ג", 47800, 50169, created="2026-12-03T00:00:00"))
    assert r.entries[2]["verdict"]["verdict"] == NEW_RECORD
    assert r.record("daf-yomi", "a")["candidate"] == "ג"


def test_overlap_and_other_reference_versions_never_hold_the_record(r):
    r.add(entry("שלנו", 700))
    r.add(entry("פורטל", 990, overlap=True, created="2026-12-02T00:00:00"))
    r.add(entry("ייחוס-ישן", 999, ref="r0", created="2026-11-01T00:00:00"))
    r.add(entry("שלנו-שוב", 701, created="2026-12-03T00:00:00"))     # גרסת הייחוס העדכנית היא r1
    assert r.record("daf-yomi", "a")["candidate"] == "שלנו"
    board = r.board("daf-yomi", "a")
    assert [e["candidate"] for e in board] == ["פורטל", "שלנו-שוב", "שלנו"]   # הישן (r0) לא בלוח
    assert [e["is_record"] for e in board] == [False, False, True]
    assert board[0]["vs_record"]["delta"] == 290


def test_tracks_are_judged_separately(r):
    r.add(entry("מנוע", 800))
    e = r.add(entry("תיקון", 700, kind="correction", created="2026-12-02T00:00:00"))
    assert e["verdict"]["verdict"] == FIRST                           # לא מושווה למנוע לבדו
    assert r.record("daf-yomi", "a", CORRECTION_TRACK)["candidate"] == "תיקון"


def test_board_for_whole_set_sums_only_full_coverage(r):
    r.add(entry("מלא", 80, 100, item="a"))
    r.add(entry("מלא", 90, 100, item="b"))
    r.add(entry("חלקי", 99, 100, item="a"))
    board = r.board("daf-yomi")
    assert [(e["candidate"], e["score"]["correct"], e["score"]["total"]) for e in board] == [("מלא", 170, 200)]
    assert r.record("daf-yomi")["candidate"] == "מלא"


def test_load_text_follows_pointers(tmp_path):
    p = tmp_path / "run.json"
    p.write_text(json.dumps({"text": "שלום עולם", "clips": [{"name": "c1", "text": "קטע"}]}, ensure_ascii=False), encoding="utf-8")
    assert reg.load_text({"text": {"path": str(p)}}) == "שלום עולם"
    assert reg.load_text({"text": {"path": str(p), "clip": "c1"}}) == "קטע"
    assert reg.load_text({"text": {"parts": [str(p), str(p)]}}) == "שלום עולם שלום עולם"


# ------------------------------------------------------------------ ייבוא על נתונים מלאכותיים
def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8") as fh:
        if isinstance(data, str):
            fh.write(data)
        else:
            json.dump(data, fh, ensure_ascii=False)


REF_A = "אמר רבא הלכה כרבי יהודה בזה ובזה"
REF_B = "תנו רבנן מנחה של עשרונים"


def make_fixture(bp, wrong_stored=False):
    from scorers import Scorers
    _write(os.path.join(bp, "daf-yomi", "index.json"),
           [{"lesson": "general_1", "set": "general"}, {"lesson": "israeli_2", "set": "israeli"}])
    _write(os.path.join(bp, "daf-yomi", "general_1.txt"), REF_A)
    _write(os.path.join(bp, "daf-yomi", "israeli_2.txt"), REF_B)
    sc = Scorers(bp)
    hyps = {"general_1": "אמר רבה הלכה כרבי יהודה בזה", "israeli_2": "תנו רבנן מנחה של עשרון"}
    total = words = 0
    for lesson, hyp in hyps.items():
        s = sc.score_gold("daf-yomi", lesson, hyp)
        stored = s["correct"] + (1 if wrong_stored and lesson == "general_1" else 0)
        total += stored
        words += s["total"]
        _write(os.path.join(bp, "daf-yomi", "runs", "מדויק", lesson + ".json"),
               {"lesson": lesson, "fields": {"model": "בדיקה"}, "text": hyp,
                "score": {"correct": stored, "words": s["total"]}})
    _write(os.path.join(bp, "daf-yomi", "runs", "מדויק", "summary.json"),
           {"label": "מדויק", "all": {"correct": total, "words": words},
            "lessons": [{"lesson": "general_1"}, {"lesson": "israeli_2"}]})
    # עברית רגילה: שני קטעים ובדיקת שרת אחת
    _write(os.path.join(bp, "approved", "c1.json"), {"name": "c1", "text": "הנמל היה האתר"})
    _write(os.path.join(bp, "approved", "c2.json"), {"name": "c2", "text": "ועדת בחירות זמנית"})
    _write(os.path.join(bp, "server-checks", "שרת.json"),
           {"fields": {"model": "בדיקה"}, "correct": 5, "words": 6,
            "clips": [{"name": "c1", "correct": 3, "words": 3, "text": "הנמל היה האתר."},
                      {"name": "c2", "correct": 2, "words": 3, "text": "ועדה בחירות זמנית"}]})
    return hyps


def test_importer_parity_identical_on_synthetic_fixture(tmp_path):
    bp = str(tmp_path / "bp")
    make_fixture(bp)
    res = imp.run(str(tmp_path / "lab" / "registry.jsonl"), str(tmp_path / "lab" / "parity-report.md"), bp,
                  include_clean=False)
    par = res["parity"]
    assert len(par["items"]) == 4 and all(x["same"] for x in par["items"])
    assert [a["status"] for a in par["aggregates"]] == ["זהה", "זהה"]       # סיכום הריצה ובדיקת השרת
    r = reg.Registry(str(tmp_path / "lab" / "registry.jsonl"))
    assert len(r.entries) == 4
    assert r.board("daf-yomi")[0]["score"]["total"] == 12
    assert "100.00% זהות" in res["report"]
    # הרצה שנייה לא מוסיפה דבר (המאגר רק גדל, בלי כפילויות)
    res2 = imp.run(str(tmp_path / "lab" / "registry.jsonl"), str(tmp_path / "lab" / "parity-report.md"), bp,
                   include_clean=False)
    assert res2["added"] == 0 and res2["existed"] == 4


def test_importer_can_fail_wrong_stored_score_is_reported_not_hidden(tmp_path):
    """בדיקה שמסוגלת להיכשל: ציון שמור שגוי (בכוונה) חייב להופיע בדוח כהבדל, עם הסבר."""
    bp = str(tmp_path / "bp")
    make_fixture(bp, wrong_stored=True)
    # אחרי השמירה הטקסט הנכון "השתנה" — ההסבר צריך לזהות את זה
    ref = os.path.join(bp, "daf-yomi", "general_1.txt")
    later = os.path.getmtime(ref) + 100
    os.utime(ref, (later, later))
    res = imp.run(str(tmp_path / "lab" / "registry.jsonl"), None, bp, dry_run=True, include_clean=False)
    diff = [x for x in res["parity"]["items"] if not x["same"]]
    assert len(diff) == 1 and diff[0]["item"] == "general_1"
    assert diff[0]["stored_correct"] == diff[0]["correct"] + 1
    assert "השתנה" in diff[0]["why"]
    agg = [a for a in res["parity"]["aggregates"] if a["kind"] == "סיכום ריצה"][0]
    assert agg["status"] == "שונה" and "general_1" in agg["why"]
    assert "**שונים:** 1" in res["report"]


def test_scorer_is_not_constant(tmp_path):
    """הסרגל עצמו מבחין בין טקסט נכון לשגוי (אחרת זהות 100% לא אומרת כלום).

    שיעור מבחן קטן בתיקייה זמנית, באותו מבנה כמו benchmark_private/daf-yomi, כדי שהבדיקה תרוץ גם
    בגיטהאב, שבו אין את נתוני המבחן.
    """
    from scorers import Scorers
    folder = tmp_path / "daf-yomi"
    folder.mkdir()
    (folder / "index.json").write_text(json.dumps([{"lesson": "שיעור-א"}]), encoding="utf-8")
    (folder / "שיעור-א.txt").write_text("אמר רבי יוחנן הלכה כרבי מאיר בשבת ובחול ואמר רב פפא", encoding="utf-8")
    sc = Scorers(str(tmp_path))
    item = sc.items("daf-yomi")[0]
    words, _ = sc.gold("daf-yomi", item)
    good = sc.score_gold("daf-yomi", item, " ".join(words))
    bad = sc.score_gold("daf-yomi", item, " ".join(words[: len(words) // 2]))
    assert good["correct"] == good["total"] and bad["correct"] < good["correct"]


def test_classify_and_overlap_rules():
    assert imp.classify("מדויק", {"model": "ivrit-ai/whisper-large-v3-ct2"}) == "engine"
    assert imp.classify("תיקון-זול-מלא", {"מקור": "מדויק"}) == "correction"
    assert imp.classify("תיקון-שלושה-עדים", {"מקור": "מדויק", "עד שני": "x"}) == "combo"
    assert imp.classify("גוגל-גמיני-3-מהיר") == "external"
    assert imp.classify("מאומן-ועוד-פייבל") == "correction"
    assert imp.overlap_of("daf-yomi", "פורטל-גדול", "engine")[0] is True
    assert imp.overlap_of("daf-yomi", "תיקון", "correction", {"עד שלישי": "פורטל-גדול"})[0] is True
    assert imp.overlap_of("zilberman", "פורטל-גדול", "engine")[0] is False
    assert imp.overlap_of("plain-30", "יוב-פרו", "external")[0] is True


def test_not_for_record_entries_are_shown_but_never_hold_the_record(r):
    r.add({**entry("מוחלש", 990), "not_for_record": "מדידה מוחלשת"})
    e = r.add(entry("שרת", 800, created="2026-12-02T00:00:00"))
    assert e["verdict"]["verdict"] == FIRST                     # המוחלש לא נחשב שיא קודם
    assert r.record("daf-yomi", "a")["candidate"] == "שרת"
    assert [x["candidate"] for x in r.board("daf-yomi", "a")] == ["מוחלש", "שרת"]
    assert [x["candidate"] for x in r.board("daf-yomi", "a", include_overlap=False)] == ["שרת"]
