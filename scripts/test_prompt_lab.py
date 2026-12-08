# -*- coding: utf-8 -*-
"""בדיקות למעבדת ההנחיות: ספירה זהה לכלי הקיים, שומר ההוצאות, ושהספירה מסוגלת להיכשל.

בלי פנייה לקלוד: ההרצה נבדקת עם "שרת" מזויף שמחזיר טקסט מוכן.
"""
from __future__ import annotations

import io
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import prompt_lab as lab  # noqa: E402
import relisten_rerun as rr  # noqa: E402

RECORD_TXT = os.path.join(lab.OLD_DIR, "מאומן-ועוד-פייבל.txt")
AGAIN_TXT = os.path.join(lab.HERE, "benchmark_private", "zilberman-0612", "מאומן-שני-ועוד-פייבל-שוב.txt")
needs_data = pytest.mark.skipif(not (os.path.exists(RECORD_TXT) and os.path.exists(AGAIN_TXT)),
                                reason="אין את נתוני שיעור זילברמן במחשב הזה")


@pytest.fixture(autouse=True)
def original_reference(tmp_path, monkeypatch):
    """הבדיקות כאן נועלות את המספרים של הסרגל המקורי (148 שגיאות). תיקוני ייחוס אמיתיים שהמשתמש שמר
    משנים את הסרגל בכוונה, ולכן כאן קוראים תיקייה ריקה — הבדיקות של התיקונים עצמם ב-test_reference_corrections."""
    import reference_corrections
    monkeypatch.setattr(reference_corrections, "ROOT", str(tmp_path / "no-corrections"))


def read(path):
    return io.open(path, encoding="utf-8").read()


@needs_data
def test_record_scores_exactly_like_the_board():
    s = lab.score_text(read(RECORD_TXT))
    assert (s["errors"], s["known"], s["percent"]) == (148, 2552, 94.20)
    s = lab.score_text(read(AGAIN_TXT))
    assert (s["errors"], s["known"], s["percent"]) == (166, 2552, 93.50)


@needs_data
def test_parity_with_known_only_path():
    """אותו מספר כמו המסלול של --known-only (load_versions + words_norm + score_known)."""
    from listen_compare import load_versions
    versions = load_versions(lab.OLD_DIR, lab.UNTIL)[0]
    for name in ("מאומן-ועוד-פייבל", "מאומן-ועוד-אופוס", "מילאי"):
        expected = rr.score_known(lab.reference(), rr.words_norm(versions[name]))
        s = lab.score_text(read(os.path.join(lab.OLD_DIR, name + ".txt")))
        assert (s["errors"], s["known"]) == expected


@needs_data
def test_degraded_copy_scores_lower():
    """הבדיקה מסוגלת להיכשל: נוסח שקלקלנו בכוונה חייב לקבל פחות."""
    words = read(RECORD_TXT).split()
    spoiled = " ".join("שגוי" if i % 15 == 7 else w for i, w in enumerate(words))
    dropped = " ".join(w for i, w in enumerate(words) if i % 20 != 3)
    base = lab.score_text(read(RECORD_TXT))
    for text in (spoiled, dropped):
        s = lab.score_text(text)
        assert s["errors"] > base["errors"] + 50
        assert s["percent"] < base["percent"]


@needs_data
def test_spot_lists_match_the_error_counts():
    s = lab.spots(read(AGAIN_TXT), read(RECORD_TXT))
    assert (s["errors_new"], s["errors_record"]) == (166, 148)
    assert s["השתפר"] and s["נפגע"]
    same = lab.spots(read(RECORD_TXT), read(RECORD_TXT))
    assert same["השתפר"] == [] and same["נפגע"] == []


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """ספרייה זמנית ליומן ההוצאות ולהרצות, כדי לא לגעת בנתונים האמיתיים."""
    monkeypatch.setattr(lab, "LAB", str(tmp_path))
    monkeypatch.setattr(lab, "RUNS", str(tmp_path / "zilberman"))
    monkeypatch.setattr(lab, "LEDGER", str(tmp_path / "ledger.json"))
    os.makedirs(lab.RUNS)
    return tmp_path


def write_ledger(path, entries):
    with io.open(path, "w", encoding="utf-8") as handle:
        json.dump({"entries": entries}, handle, ensure_ascii=False)


def test_spending_guard_refuses_over_daily_cap(sandbox):
    today = lab._today()
    write_ledger(lab.LEDGER, [{"date": today, "dollars": 4.5}, {"date": "2000-01-01", "dollars": 99}])
    assert lab.spent_today() == 4.5                      # רק היום נספר
    with pytest.raises(lab.SpendingRefused):
        lab.check_spending(1)                            # 4.5 + 0.8 > 5
    with pytest.raises(lab.SpendingRefused):
        lab.check_spending(1, raised_cap=None)
    assert lab.check_spending(1, raised_cap=8)["cap"] == 8   # תקרה שהוגדלה במפורש
    with pytest.raises(lab.SpendingRefused):
        lab.check_spending(5, raised_cap=8)               # גם תקרה מוגדלת נאכפת


def test_spending_guard_allows_under_cap_and_twice(sandbox):
    write_ledger(lab.LEDGER, [{"date": lab._today(), "dollars": 3.0}])
    assert lab.check_spending(2)["planned"] == pytest.approx(1.6)
    write_ledger(lab.LEDGER, [{"date": lab._today(), "dollars": 3.5}])
    with pytest.raises(lab.SpendingRefused):
        lab.check_spending(2)                            # 3.5 + 1.6 > 5


@needs_data
def test_run_variant_refused_does_not_call_server(sandbox):
    write_ledger(lab.LEDGER, [{"date": lab._today(), "dollars": 4.9}])
    calls = []
    with pytest.raises(lab.SpendingRefused):
        lab.run_variant("הנחיה", poster=lambda *a: calls.append(a) or {})
    assert calls == []


@needs_data
def test_run_variant_saves_scores_and_ledgers(sandbox):
    sent = {}

    def fake(text, system, model):
        sent.update(text=text, system=system, model=model)
        return {"text": read(RECORD_TXT), "model": model, "dollars": 0.5, "chunks": 6, "truncated": 0}

    r = lab.run_variant(lab.build_prompt("original", "תוספת לבדיקה"), label="בדיקה", poster=fake)
    assert sent["model"] == lab.DEFAULT_MODEL
    assert sent["system"].rstrip().endswith("תוספת לבדיקה")
    assert len(sent["text"].split()) == len(lab.base_text().split())   # 34 הדקות, כמו בשיא
    for name in ("prompt.txt", "output.txt", "meta.json", "score.json"):
        assert os.path.exists(os.path.join(r["folder"], name))
    assert r["score"]["errors"] == 148
    assert r["judgement"]["verdict"] == "מדידה ראשונה"   # בארגז החול אין שיא קודם
    assert lab.spent_today() == 0.5
    # הרצה שנייה נשפטת מול הראשונה, עם הרעש שנמדד
    r2 = lab.run_variant(lab.build_prompt(), label="בדיקה2",
                         poster=lambda *a: {"text": read(AGAIN_TXT), "dollars": 0.5, "chunks": 7, "truncated": 0})
    assert r2["judgement"]["verdict"] == "בתוך הרעש"
    assert r2["judgement"]["measured_noise"] == 18
    assert lab.spent_today() == 1.0


def test_build_prompt_variants(tmp_path, monkeypatch):
    # ההנחיות האמיתיות שמורות רק במחשב (benchmark_private). כאן הן בקבצים זמניים, כדי שהבדיקה
    # תרוץ גם בגיטהאב ולא רק במחשב שיש בו את נתוני המבחן.
    original, translation = tmp_path / "prompt3.prompt", tmp_path / "translation.md"
    original.write_text("You are a verbatim editor.\n", encoding="utf-8")
    translation.write_text("# הנחיית מערכת: עורך מילה במילה\n", encoding="utf-8")
    monkeypatch.setattr(lab, "ORIGINAL_PROMPT", str(original))
    monkeypatch.setattr(lab, "TRANSLATION", str(translation))
    assert lab.build_prompt("original") == lab.original_prompt().rstrip() + "\n"
    assert lab.build_prompt("hebrew").startswith("# הנחיית מערכת")
    p = lab.build_prompt("original", "  כלל חדש  ")
    assert p.endswith(lab.ADDITIONS_HEADER + "כלל חדש\n")
    assert lab.build_prompt("original", "", "הנחיה מלאה") == "הנחיה מלאה\n"


def test_journal_verdict():
    assert lab.journal_verdict(["מתחת לשיא", "מתחת לשיא"]) == "נפסל"
    assert lab.journal_verdict(["מתחת לשיא", "בתוך הרעש"]) == "לא הוכרע"
    assert lab.journal_verdict(["שיא חדש"]) == "לא הוכרע"
