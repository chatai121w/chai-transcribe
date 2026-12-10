# -*- coding: utf-8 -*-
"""בדיקות למעבדת ההנחיות: ספירה זהה לכלי הקיים, שומר ההוצאות, ושהספירה מסוגלת להיכשל.

בלי פנייה לקלוד: ההרצה נבדקת עם "שרת" מזויף שמחזיר טקסט מוכן.

בלי תלות בנתונים חיים (09.12.2026): הסרגל של שיעור זילברמן גדל בכל פעם שהמשתמש מכריע עוד מקום, ולכן
הבדיקות כאן לא נועלות את המספרים שלו. הן רצות על עותק זמני של התיקייה (frozen_zil ב-conftest.py) ובודקות
יחסים: שתי דרכי חישוב שחייבות להסכים, וקלקול מכוון שחייב להוריד. המספרים הקבועים היחידים הם של סרגל קטן
שכתוב כאן ביד (test_counting_rules_on_a_small_hand_made_ruler).
"""
from __future__ import annotations

import io
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import external_compare as ec  # noqa: E402
import prompt_lab as lab  # noqa: E402
import record_judge  # noqa: E402
import relisten_rerun as rr  # noqa: E402

RECORD_TXT = os.path.join(lab.OLD_DIR, "מאומן-ועוד-פייבל.txt")
AGAIN_TXT = os.path.join(lab.HERE, "benchmark_private", "zilberman-0612", "מאומן-שני-ועוד-פייבל-שוב.txt")
needs_data = pytest.mark.skipif(not (os.path.exists(RECORD_TXT) and os.path.exists(AGAIN_TXT)),
                                reason="אין את נתוני שיעור זילברמן במחשב הזה")


@pytest.fixture(autouse=True)
def frozen_ruler(frozen_zil):
    """כל הבדיקות כאן רצות על עותק זמני של תיקיית השיעור, ובלי תיקוני ייחוס (הבדיקות של התיקונים עצמם
    ב-test_reference_corrections). ההכרעות האמיתיות של המשתמש לא נקראות באמצע בדיקה ולא נכתבות."""
    return frozen_zil


def read(path):
    return io.open(path, encoding="utf-8").read()


def spoil(text, every=8):
    """נוסח שקלקלנו בכוונה: כל מילה שמינית מוחלפת במילה שגויה."""
    return " ".join("שגוי" if i % every == 3 else w for i, w in enumerate(text.split()))


# ---------------------------------------------------------------- המספרים הקבועים: סרגל קטן שכתוב כאן
RULER = "אמר רבי יוחנן הלכה כרבי מאיר ושמואל אמר מצוה גדולה היא"


def test_counting_rules_on_a_small_hand_made_ruler(monkeypatch):
    """כללי הספירה עצמם, במספרים קבועים שלא תלויים בשום קובץ: 11 מילים, ואחת מהן ("מאיר") מקום שלא הוכרע."""
    ruler = [(w, w != "מאיר") for w in RULER.split()]
    monkeypatch.setattr(lab, "reference", lambda: ruler)
    count = lambda text: (lambda s: (s["errors"], s["known"], s["correct"], s["percent"]))(lab.score_text(text))  # noqa: E731
    assert count(RULER) == (0, 10, 10, 100.0)
    assert count(RULER.replace("יוחנן", "יונתן")) == (1, 10, 9, 90.0)            # טעות במילה ידועה
    assert count(RULER.replace("מאיר", "יהודה")) == (0, 10, 10, 100.0)           # טעות במקום שלא הוכרע — לא נספרת
    assert count(RULER.replace("הלכה", "כן הלכה")) == (1, 10, 9, 90.0)           # מילה מיותרת בין שתי מילים ידועות
    assert count(RULER.replace("מצוה ", "")) == (1, 10, 9, 90.0)                 # מילה שנשמטה
    assert count(RULER.replace("מצוה גדולה", "מצווה קטנה")) == (2, 10, 8, 80.0)  # שתי מילים שגויות ברצף
    assert count(RULER + " ועוד דברים אחרים") == (0, 10, 10, 100.0)              # אחרי סוף הקטע שנבדק — לא נספר
    assert count('אמר: רבי "יוחנן", ' + RULER.split(" ", 3)[3]) == (0, 10, 10, 100.0)   # פיסוק אינו טעות
    # ורשימות המקומות: הנוסח החדש טעה ב"יוחנן", השיא לא
    s = lab.spots(RULER.replace("יוחנן", "יונתן"), RULER)
    assert (s["errors_new"], s["errors_record"], s["השתפר"]) == (1, 0, [])
    assert [(p["truth"], p["new"], p["record"], p["at"]) for p in s["נפגע"]] == [("יוחנן", "יונתן", "יוחנן", 2)]
    back = lab.spots(RULER, RULER.replace("יוחנן", "יונתן"))
    assert (back["errors_new"], back["errors_record"], back["נפגע"]) == (0, 1, [])
    assert [(p["truth"], p["new"], p["record"]) for p in back["השתפר"]] == [("יוחנן", "יוחנן", "יונתן")]


@needs_data
def test_counting_reads_the_frozen_copy_and_never_the_live_folder(frozen_zil):
    """שומר על הבידוד עצמו: אם מחר יתווסף לקוד נתיב נוסף לתיקיית השיעור האמיתית, הבדיקות יחזרו בשקט להיות תלויות
    בנתונים חיים. כאן משנים את ההכרעות ואת כללי ההחלפה בעותק בלבד, והסרגל של כל הכלים חייב להשתנות בהתאם."""
    real = os.path.join(lab.HERE, "benchmark_private", "zilberman")
    assert os.path.normcase(os.path.abspath(real)) != os.path.normcase(os.path.abspath(frozen_zil))
    assert lab.OLD_DIR == ec.ZIL_OLD == frozen_zil
    copy = os.path.join(frozen_zil, "החלטות-שמורות.json")
    saved = json.load(io.open(copy, encoding="utf-8"))
    rules = os.path.join(frozen_zil, "כללי-החלפה.json")
    if os.path.exists(rules):
        os.remove(rules)                                  # בעותק הזמני בלבד
    with_decisions = sum(k for _, k in rr.known_reference(frozen_zil, lab.UNTIL))
    assert sum(k for _, k in lab.reference()) == with_decisions == ec.board("zilberman", "lesson")["words"]
    json.dump({**saved, "decisions": {}}, io.open(copy, "w", encoding="utf-8"), ensure_ascii=False)
    lab._REF, lab._REF_STAMP = None, None                  # הסרגל שבזיכרון של המעבדה מתרענן רק לפי תיקונים וכללים
    without = sum(k for _, k in lab.reference())
    assert without == sum(k for _, k in rr.known_reference(frozen_zil, lab.UNTIL)) == ec.board("zilberman", "lesson")["words"]
    bulk = set(((saved.get("meta") or {}).get("bulk") or {}).keys())
    decided = sum(1 for k, v in (saved.get("decisions") or {}).items() if v not in (None, "unclear") and k not in bulk)
    assert without <= with_decisions and (without < with_decisions or decided == 0)


@needs_data
def test_record_scores_exactly_like_the_board():
    """שלוש דרכי חישוב, אותה תשובה: מעבדת ההנחיות, הספירה הישירה (המסלול של --known-only: load_versions +
    words_norm + score_known), והלוח של ההשוואה החיצונית שבונה את השורות בעצמו."""
    from listen_compare import load_versions
    rows = {r["name"]: r for r in ec.board("zilberman", "lesson")["rows"]}
    known = sum(k for _, k in lab.reference())
    assert known > 0
    on_board = [os.path.join(lab.OLD_DIR, os.path.basename(RECORD_TXT)), AGAIN_TXT]
    others = [os.path.join(lab.OLD_DIR, name + ".txt") for name in ("מאומן-ועוד-אופוס", "מילאי")]
    for path in on_board + others:
        name = os.path.splitext(os.path.basename(path))[0]
        s = lab.score_text(read(path))
        assert s["known"] == known and s["errors"] + s["correct"] == known and 0 <= s["errors"] <= known
        assert s["percent"] == round(100.0 * s["correct"] / known, 2)
        version = load_versions(os.path.dirname(path), lab.UNTIL)[0][name]
        assert rr.score_known(lab.reference(), rr.words_norm(version)) == (s["errors"], s["known"])
        if path in on_board:
            assert (rows[name]["correct"], rows[name]["words"]) == (s["correct"], s["known"])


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
    """הרשימות נספרות בדרך משלהן, וחייבות להגיע לאותו מספר שגיאות כמו הספירה הרגילה."""
    new, record = read(AGAIN_TXT), read(RECORD_TXT)
    s = lab.spots(new, record)
    assert (s["errors_new"], s["errors_record"]) == (lab.score_text(new)["errors"], lab.score_text(record)["errors"])
    same = lab.spots(record, record)
    assert same["השתפר"] == [] and same["נפגע"] == [] and same["errors_new"] == same["errors_record"]
    # הרשימות מסוגלות להתמלא, ובצד הנכון: נוסח שקלקלנו בכוונה מול השיא, ואחר כך בכיוון ההפוך
    spoiled = spoil(record)
    worse = lab.spots(spoiled, record)
    assert worse["נפגע"] and worse["errors_new"] > worse["errors_record"]
    assert worse["errors_new"] == lab.score_text(spoiled)["errors"]
    assert len(worse["נפגע"]) > len(worse["השתפר"])
    better = lab.spots(record, spoiled)
    assert better["השתפר"] and len(better["השתפר"]) > len(better["נפגע"])
    assert (better["errors_new"], better["errors_record"]) == (worse["errors_record"], worse["errors_new"])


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
    assert r["score"] == lab.score_text(read(RECORD_TXT))   # הציון של ההרצה הוא הספירה הרגילה של אותו טקסט
    assert json.load(io.open(os.path.join(r["folder"], "score.json"), encoding="utf-8")) == r["score"]
    assert r["judgement"]["verdict"] == record_judge.FIRST   # בארגז החול אין שיא קודם
    assert lab.spent_today() == 0.5
    # הרצה שנייה נשפטת מול הראשונה, לפי השופט מול השיא ועם הרעש שנמדד
    r2 = lab.run_variant(lab.build_prompt(), label="בדיקה2",
                         poster=lambda *a: {"text": read(AGAIN_TXT), "dollars": 0.5, "chunks": 7, "truncated": 0})
    j2 = r2["judgement"]
    assert r2["score"] == lab.score_text(read(AGAIN_TXT))
    assert (j2["record_id"], j2["record_errors"], j2["record_percent"]) == (r["id"], r["score"]["errors"], r["score"]["percent"])
    expected = record_judge.judge_one(r2["score"]["correct"], r2["score"]["known"], r["score"]["correct"])
    assert {k: j2[k] for k in expected} == expected and j2["delta"] == r2["score"]["correct"] - r["score"]["correct"]
    assert j2["verdict"] != record_judge.FIRST
    assert j2["measured_noise"] == lab.MEASURED_NOISE["errors"]
    assert lab.spent_today() == 1.0
    # אותו טקסט בדיוק כמו ההרצה הראשונה: אף פעם לא שיא חדש
    r3 = lab.run_variant(lab.build_prompt(), label="בדיקה3",
                         poster=lambda *a: {"text": read(RECORD_TXT), "dollars": 0.5, "chunks": 6, "truncated": 0})
    assert r3["score"] == r["score"] and r3["judgement"]["verdict"] in (record_judge.EQUAL, record_judge.WITHIN_NOISE,
                                                                       record_judge.BELOW)
    # הפסיקה מסוגלת להיכשל: נוסח שקלקלנו בכוונה נפסק "מתחת לשיא"
    r4 = lab.run_variant(lab.build_prompt(), label="בדיקה4",
                         poster=lambda *a: {"text": spoil(read(RECORD_TXT)), "dollars": 0.5, "chunks": 6, "truncated": 0})
    assert r4["judgement"]["verdict"] == record_judge.BELOW and r4["judgement"]["delta"] < 0
    assert lab.spent_today() == 2.0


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
