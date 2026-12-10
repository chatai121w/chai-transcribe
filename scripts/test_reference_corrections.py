# -*- coding: utf-8 -*-
"""בדיקות לתיקוני הייחוס: ההלבשה, ספירה מחדש בכיוון הצפוי, "האם הכלי מסוגל להיכשל", ושומר השוויון
(בלי תיקונים — מעבדת ההנחיות, הספירה הישירה והלוח נותנים בדיוק אותו מספר).

כל השמירות לתיקייה זמנית, ויומן הלקחים נתפס כאן — שום החלטה אמיתית לא נשמרת.

בלי תלות בנתונים חיים (09.12.2026): הסרגל של שיעור זילברמן גדל בכל פעם שהמשתמש מכריע עוד מקום, ולכן אין
כאן מספרים קבועים שלו. הבדיקות רצות על עותק זמני של תיקיית השיעור (frozen_zil ב-conftest.py) ובודקות יחסים:
לפני מול אחרי, ושוויון בין דרכי חישוב. כללי הספירה במספרים קבועים — ב-test_prompt_lab, על סרגל שכתוב ביד.
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import external_compare as ec  # noqa: E402
import prompt_lab as lab  # noqa: E402
import reference_corrections as rcorr  # noqa: E402
import relisten_rerun as rr  # noqa: E402

RECORD_TXT = os.path.join(lab.OLD_DIR, "מאומן-ועוד-פייבל.txt")
needs_zil = pytest.mark.skipif(not os.path.exists(RECORD_TXT), reason="אין את נתוני שיעור זילברמן במחשב הזה")


@pytest.fixture
def sandbox(frozen_zil, monkeypatch):
    """עותק זמני של תיקיית השיעור, תיקיית תיקונים זמנית וריקה (שתיהן ב-frozen_zil), ויומן לקחים מזויף."""
    logged = []
    monkeypatch.setattr(ec.rc, "add_lesson", lambda label, fields, result=None: logged.append({"label": label, **fields}))
    monkeypatch.setattr(ec.rc, "set_last_lesson_verdict", lambda v: logged[-1].update(verdict=v))
    return logged


def _ref_text():
    import io
    return io.open(RECORD_TXT, encoding="utf-8").read()


# ------------------------------------------------------------------ ההלבשה עצמה
def test_overlay_replaces_confirms_and_excludes():
    base = ["א", "ב", "ג", "ד", "ה", "ו"]
    corrs = [rcorr.make_entry(1, 2, "ב", "בב זז", "theirs", "x"),
             rcorr.make_entry(3, 4, "ד", "ד", "unclear", "x"),
             rcorr.make_entry(4, 5, "ה", "ה", "ours", "x", confirmed=True)]
    got = rcorr.apply(base, None, corrs, str.split)
    assert got["words"] == ["א", "בב", "זז", "ג", "ד", "ה", "ו"]
    assert got["known"] == [True, True, True, True, False, True, True]
    assert got["verified"] == [False, True, True, False, False, True, False]
    assert got["origin"][1] == got["origin"][2] == (1, 2) and got["origin"][-1] == (5, 6)
    assert not got["stale"]


def test_overlay_skips_stale_and_overlapping_and_keeps_known_flags():
    base, known = ["א", "ב", "ג"], [True, False, True]
    corrs = [rcorr.make_entry(0, 2, "א ב", "אאא", "theirs", "x"),
             rcorr.make_entry(1, 2, "ב", "שגוי", "theirs", "x"),          # חופף לקודם — לא מולבש
             rcorr.make_entry(2, 3, "לא-זה", "חדש", "theirs", "x")]       # המילים הישנות לא תואמות
    got = rcorr.apply(base, known, corrs, str.split)
    assert got["words"] == ["אאא", "ג"] and got["known"] == [True, True]
    assert len(got["stale"]) == 2
    empty = rcorr.apply(base, known, [], str.split)
    assert empty["words"] == base and empty["known"] == known


def test_decide_replaces_overlapping_writes_atomically_with_backup(sandbox):
    e1 = rcorr.make_entry(0, 2, "א ב", "x", "theirs", "s")
    _, after, removed = rcorr.decide("zilberman", "lesson", e1)
    assert after["version"] == 1 and not removed
    e2 = rcorr.make_entry(1, 3, "ב ג", "y", "theirs", "s")
    _, after, removed = rcorr.decide("zilberman", "lesson", e2)
    assert after["version"] == 2 and [c["id"] for c in removed] == [e1["id"]]
    assert [c["id"] for c in rcorr.corrections("zilberman", "lesson")] == [e2["id"]]
    backups = os.listdir(os.path.join(rcorr.folder("zilberman", "lesson"), rcorr.BACKUPS))
    assert len(backups) == 1
    _, after, _ = rcorr.decide("zilberman", "lesson", None, remove_id=e2["id"])
    assert after["corrections"] == [] and after["version"] == 3
    with pytest.raises(KeyError):
        rcorr.folder("..", "x")


def test_masked_scorer_equals_project_scorer_without_exclusions():
    ref = ec.rc.normalise("אמר רבי יוחנן הלכה כרבי מאיר")
    hyp = ec.rc.normalise("אמר רבי יוחנן הלכה כרבי יהודה")
    assert ec.score_masked(ref, hyp, None)["correct"] == ec.score_words(ref, hyp)["correct"] == 5
    assert ec.count_masked(ref, hyp, [True] * 6) == ec.rc.count_correct(ref, hyp)
    masked = ec.score_masked(ref, hyp, [True] * 5 + [False])          # המילה השגויה "לא ברורה" — לא נספרת
    assert (masked["correct"], masked["words"]) == (5, 5)


# ------------------------------------------------------------------ שומר השוויון
@needs_zil
def test_parity_no_corrections_lab_direct_count_and_board_agree(sandbox):
    """בלי תיקונים: הסרגל הוא הסרגל המקורי, ושלוש דרכי חישוב נותנות לשיא בדיוק אותו מספר."""
    from listen_compare import load_versions
    folder = lab.OLD_DIR                                                # העותק הזמני
    base = rr.known_reference_base(folder, lab.UNTIL)
    assert rr.known_reference(folder, lab.UNTIL, rules=[]) == base      # בלי תיקונים ובלי כללי החלפה — בלי שום שינוי
    ruler = rr.known_reference(folder, lab.UNTIL)
    assert len(ruler) == len(base)                                      # כלל החלפה מחליף מילה במילה
    assert lab.reference() == ruler
    known = sum(k for _, k in ruler)
    s = lab.score_text(_ref_text())                                     # 1. מעבדת ההנחיות
    assert s["known"] == known > 0 and s["errors"] + s["correct"] == known
    assert s["percent"] == round(100.0 * s["correct"] / known, 2)
    version = load_versions(folder, lab.UNTIL)[0]["מאומן-ועוד-פייבל"]   # 2. הספירה הישירה, כמו --known-only
    assert rr.score_known(ruler, rr.words_norm(version)) == (s["errors"], s["known"])
    row = next(r for r in ec.board("zilberman", "lesson")["rows"] if r["name"] == "מאומן-ועוד-פייבל")   # 3. הלוח
    assert (row["correct"], row["words"]) == (s["correct"], s["known"])


# ------------------------------------------------------------------ ספירה מחדש בכיוון הצפוי
def _lovable():
    hist = ec._history_rows("zilberman", "lesson")
    return hist[0] if hist else None


needs_sub = pytest.mark.skipif(not (os.path.exists(RECORD_TXT) and _lovable()), reason="אין הגשה חיצונית לשיעור זילברמן")


@needs_sub
def test_marking_they_were_right_raises_them_and_lowers_us(sandbox):
    sub = _lovable()
    errors_at_start = lab.score_text(_ref_text())["errors"]
    v0 = ec.ref_version("zilberman", "lesson")      # גרסת הסרגל כוללת גם את מספר השינויים בכללי ההחלפה, ולכן לא תמיד 0
    res = ec.score("zilberman", "lesson", sub["text"], sub["source"], False, None, k=0)
    vs = res["examples"]["vs"]
    place = next(p for p in res["examples"]["we_right"]
                 if p["theirs_text"] and len(rr.reference_words(p["theirs_text"])) == p["ref_end"] - p["ref_start"])
    before = {r["name"]: r for r in ec.board("zilberman", "lesson")["rows"]}
    out = ec.decide_reference("zilberman", "lesson", {
        "decision": "theirs", "new": place["theirs_text"], "ref_start": place["ref_start"],
        "ref_end": place["ref_end"], "source": "השוואה חיצונית: בדיקה", "session": "t1", "certain": True})
    after = {r["name"]: r for r in out["board_after"]["rows"]}
    ext = next(n for n in after if n.startswith(sub["source"]))
    assert after[ext]["correct"] > before[ext]["correct"]               # השירות נספר עכשיו כנכון במקום הזה
    assert after[vs]["correct"] < before[vs]["correct"]                 # ואנחנו כטועים
    assert out["version"] == v0 + 1 and out["counts"]["certain"] == 1 and out["entry"]["certain"] is True
    assert out["board_before"]["rows"] == ec.board("zilberman", "lesson", {"lesson": []})["rows"]
    # מעבדת ההנחיות רואה את הסרגל המתוקן בלי שום שינוי בה (הזיכרון מתרענן)
    lab_score = lab.score_text(_ref_text())
    assert after["מאומן-ועוד-פייבל"]["correct"] == lab_score["correct"]
    hist = rcorr.read_history("zilberman", "lesson")
    assert hist[-1]["version"] == v0 + 1 and hist[-1]["board_after"]["rows"] == out["board_after"]["rows"]
    # רישום אחד ביומן הלקחים לסבב, בעברית, ולא פעמיים
    logged = ec.end_session("zilberman", "lesson", "t1")
    assert logged and sandbox[-1]["verdict"] == "לא הוכרע" and "תיקון-סרגל" in sandbox[-1]["label"]
    assert ec.end_session("zilberman", "lesson", "t1") is None and len(sandbox) == 1
    # ביטול מחזיר בדיוק את הלוח המקורי
    undo = ec.decide_reference("zilberman", "lesson", {"decision": "undo", "id": out["entry"]["id"], "session": "t2"})
    assert undo["board_after"]["rows"] == out["board_before"]["rows"] and undo["version"] == v0 + 2
    assert lab.score_text(_ref_text())["errors"] == errors_at_start


@needs_zil
def test_can_fail_wrong_correction_lowers_everyone_and_stale_is_ignored(sandbox):
    """הכלי מסוגל להיכשל: "תיקון" שגוי במילה שכל הנוסחים כתבו נכון מוריד את כולם."""
    sc = ec.Scorer("zilberman", "lesson")
    i = next(k for k in range(200, len(sc.base_ref)) if sc.base_known[k] and sc.base_known[k - 1] and sc.base_known[k + 1])
    before = {r["name"]: r["correct"] for r in ec.board("zilberman", "lesson")["rows"]}
    ec.decide_reference("zilberman", "lesson", {"decision": "both_wrong", "new": "שגויזה", "ref_start": i,
                                                "ref_end": i + 1, "source": "בדיקה", "session": "f"})
    after = {r["name"]: r["correct"] for r in ec.board("zilberman", "lesson")["rows"]}
    assert all(after[n] <= before[n] for n in before) and sum(after.values()) < sum(before.values())
    # תיקון שהמילים הישנות שלו לא תואמות — לא מולבש ומדווח
    stale = rcorr.make_entry(i + 5, i + 6, "מילה-שלא-שם", "אחרת", "theirs", "בדיקה")
    rcorr.decide("zilberman", "lesson", stale)
    sc2 = ec.Scorer("zilberman", "lesson")
    assert [c["id"] for c in sc2.stale] == [stale["id"]] and any("לא הולבשו" in n for n in sc2.notes)
    assert {r["name"]: r["correct"] for r in ec.board("zilberman", "lesson")["rows"]} == after


@needs_zil
def test_unclear_removes_words_from_scoring(sandbox):
    sc = ec.Scorer("zilberman", "lesson")
    i = next(k for k in range(300, len(sc.base_ref)) if all(sc.base_known[k:k + 3]))
    out = ec.decide_reference("zilberman", "lesson", {"decision": "unclear", "ref_start": i, "ref_end": i + 3,
                                                      "source": "בדיקה", "session": "u"})
    assert out["board_after"]["words"] == out["board_before"]["words"] - 3
    assert out["entry"]["excluded"] is True and out["entry"]["certain"] is False


@needs_zil
def test_multi_places_ordered_and_really_different(sandbox):
    names = [c["name"] for c in ec.candidates("zilberman", "lesson")[:3]]
    m = ec.multi_places("zilberman", "lesson", names)
    starts = [p["ref_start"] for p in m["places"]]
    assert m["places"] and starts == sorted(starts)
    assert all(len(p["readings"]) >= 2 for p in m["places"])
    assert all(sum(len(g["names"]) for g in p["readings"]) == 3 for p in m["places"])
    with pytest.raises(ValueError):
        ec.multi_places("zilberman", "lesson", names[:1])


CLEAN = ec._clean_gemara_folders()


@pytest.mark.skipif(not CLEAN, reason="אין שיעורי גמרא נקיים")
def test_clean_gemara_spot_correction_changes_truth(sandbox):
    item = CLEAN[0]
    sc = ec.Scorer("clean-gemara", item)
    if not sc.base_truths:
        pytest.skip("אין מקומות שהוכרעו")
    spot, _truth, mid = sc.base_truths[0]
    out = ec.decide_reference("clean-gemara", item, {"decision": "unclear", "spot_id": spot["id"], "source": "בדיקה",
                                                     "session": "c"})
    assert out["board_after"]["words"] == out["board_before"]["words"] - 1
    out = ec.decide_reference("clean-gemara", item, {"decision": "pick", "new": mid + " שגוי", "spot_id": spot["id"],
                                                     "source": "בדיקה", "session": "c"})
    assert out["board_after"]["words"] == out["board_before"]["words"] + 1
    assert len(rcorr.corrections("clean-gemara", item)) == 1          # ההחלטה הקודמת על אותו מקום הוחלפה
    assert all(a["correct"] <= b["correct"] for a, b in
               zip(sorted(out["board_after"]["rows"], key=lambda r: r["name"]),
                   sorted(ec.board("clean-gemara", item, {item: []})["rows"], key=lambda r: r["name"])))


@pytest.mark.skipif(len(ec._plain_clips()) < 2, reason="אין את 30 הקטעים")
def test_thirty_clips_correction_is_stored_on_the_clip_itself(sandbox):
    sc = ec.Scorer("plain-30", "all")
    name, (off, length) = list(sc.offsets.items())[1]
    out = ec.decide_reference("plain-30", "all", {"decision": "both_wrong", "new": "שגויזה", "ref_start": off,
                                                  "ref_end": off + 1, "source": "בדיקה", "session": "p"})
    stored = rcorr.corrections("plain-30", name)
    assert len(stored) == 1 and stored[0]["ref_start"] == 0 and out["corrections"][0]["ref_start"] == off
    single = ec.Scorer("plain-30", name)
    assert single.ref[0] == "שגויזה" and ec.Scorer("plain-30", "all").ref[off] == "שגויזה"
    with pytest.raises(ValueError):                                     # מקום שחוצה שני קטעים
        ec.decide_reference("plain-30", "all", {"decision": "unclear", "ref_start": off - 1, "ref_end": off + 1,
                                                "source": "בדיקה", "session": "p"})


@needs_sub
def test_summary_accounts_for_every_reference_word_and_third_list(sandbox):
    sub = _lovable()
    res = ec.score("zilberman", "lesson", sub["text"], sub["source"], False, None, k=0)
    ex = res["examples"]
    s = ex["summary"]
    assert s["both_right"] + s["only_them"] + s["only_us"] + s["both_wrong"] + s["not_counted"] == s["total"]
    assert s["not_counted"] == s["total"] - res["words"]                 # בלי תיקונים: לא נספר = לא ידוע
    assert ex["both_wrong_total"] == len(ex["both_wrong"]) and ex["vs_default"] is True
    # רשימת המקומות נבנית מול הסרגל המקורי (בלי כללי החלפה), כדי שכל מקום יישאר במקומו. לכן היא נבדקת מול ספירה
    # של אותו סרגל מקורי, ולא מול הסיכום — שנספר מול הסרגל הנוכחי, ויכול לכלול מקומות שכלל החלפה פתר.
    sc = ec.Scorer("zilberman", "lesson")
    ext_n = sc._words_norm([w for w in sub["text"].split() if sc._norm(w)])
    ours_n = sc._words_norm(next(r["version"] for r in sc.rows if r["name"] == ex["vs"]))
    base = ec.word_summary(sc.base_ref, ext_n, ours_n, "difflib", sc.base_known)
    assert bool(ex["both_wrong"]) == (base["both_wrong"] > 0)          # יש מילים ששניהם טעו בהן — יש גם מקומות ברשימה
    # מקומות קרובים מתאחדים (רווח של מילה אחת), ולכן המקומות מכסים לפחות את כל המילים שבהן שניהם טועים
    assert sum(p["ref_end"] - p["ref_start"] for p in ex["both_wrong"]) >= base["both_wrong"]
    other = ec.score("zilberman", "lesson", sub["text"], sub["source"], False, None, examples_vs="מאומן-ועוד-פייבל")
    o = other["examples"]["summary"]
    assert other["examples"]["vs"] == "מאומן-ועוד-פייבל" and other["examples"]["vs_default"] is False
    assert o["both_right"] + o["only_them"] + o["only_us"] + o["both_wrong"] + o["not_counted"] == o["total"] == s["total"]
    # הסיכום באמת נספר מול הנוסח שנבחר: "אנחנו צדקנו" (יחד או לבד) הוא מספר המילים הידועות שאותו נוסח כתב נכון,
    # בספירה נפרדת כאן. לכן שני נוסחים שלנו נותנים סיכום שונה כשהם שונים — בלי להניח כאן שהם שונים.
    versions = {r["name"]: r["version"] for r in sc.rows}

    def right(name):
        ok = ec._word_status(sc.ref, sc._words_norm(versions[name]), "difflib")[0]
        return sum(1 for good, known in zip(ok, sc.known) if good and known)

    assert o["both_right"] + o["only_us"] == right("מאומן-ועוד-פייבל")
    assert s["both_right"] + s["only_us"] == right(ex["vs"])
    assert (o != s) or right(ex["vs"]) == right("מאומן-ועוד-פייבל")


# ------------------------------------------------------------------ תיקון מילה בודדת והצעות
@needs_zil
def test_suggestions_cover_every_candidate_most_common_first(sandbox):
    n_cands = len(ec.candidates("zilberman", "lesson"))
    for start in (120, 500, 1500):
        s = ec.suggest("zilberman", "lesson", start, start + 1)
        counts = [g["count"] for g in s["readings"]]
        assert sum(counts) == n_cands and counts == sorted(counts, reverse=True)
        assert sum(1 for g in s["readings"] if g["is_ref"]) <= 1
        assert (s["ref_start"], s["ref_end"], s["existing"], s["exact"]) == (start, start + 1, [], None)
    with pytest.raises(ValueError):
        ec.suggest("zilberman", "lesson", 10, 40)                      # יותר מ-12 מילים


@needs_zil
def test_word_correction_outside_any_listed_place(sandbox):
    """מילה שכל הנוסחים כתבו זהה (ולכן אינה ברשימות) — עדיין אפשר לתקן אותה, והתיקון נספר לכולם."""
    sc = ec.Scorer("zilberman", "lesson")
    i = next(k for k in range(400, len(sc.base_ref)) if sc.base_known[k]
             and len(ec.suggest("zilberman", "lesson", k, k + 1)["readings"]) == 1)
    before = {r["name"]: r["correct"] for r in ec.board("zilberman", "lesson")["rows"]}
    out = ec.decide_reference("zilberman", "lesson", {"decision": "word", "new": "מילהאחרת", "ref_start": i,
                                                      "ref_end": i + 1, "source": "תיקון מילה בכרטיס", "session": "w"})
    stored = rcorr.corrections("zilberman", "lesson")
    assert [(c["ref_start"], c["ref_end"], c["decision"]) for c in stored] == [(i, i + 1, "word")]
    after = {r["name"]: r["correct"] for r in out["board_after"]["rows"]}
    assert all(after[n] < before[n] for n in before)                   # כל נוסח נספר עכשיו כטועה במילה הזאת
    s = ec.suggest("zilberman", "lesson", i, i + 1)
    assert s["current"] == "מילהאחרת" and s["exact"]["id"] == stored[0]["id"]
    assert not any(g["is_ref"] and g["text"] == "מילהאחרת" for g in s["readings"])
    # שתי מילים סמוכות, שאחת מהן כבר תוקנה: הטווח מתרחב לתיקון הקיים, והשמירה מחליפה אותו בלי לאבד את השכנה
    s2 = ec.suggest("zilberman", "lesson", i - 1, i)
    assert (s2["ref_start"], s2["ref_end"]) == (i - 1, i)               # לא חופף — לא מתרחב
    s3 = ec.suggest("zilberman", "lesson", i, i + 2)
    assert (s3["ref_start"], s3["ref_end"]) == (i, i + 2) and s3["current"].startswith("מילהאחרת ")
    ec.decide_reference("zilberman", "lesson", {"decision": "word", "new": s3["current"] + " נוספת",
                                                "ref_start": s3["ref_start"], "ref_end": s3["ref_end"],
                                                "source": "בדיקה", "session": "w"})
    stored = rcorr.corrections("zilberman", "lesson")
    assert len(stored) == 1 and (stored[0]["ref_start"], stored[0]["ref_end"]) == (i, i + 2)
    ref = [w for w, _ in rr.known_reference(lab.OLD_DIR, lab.UNTIL)]
    assert ref[i:i + 3] == ["מילהאחרת", sc.base_ref[i + 1], "נוספת"]
    # תיקון מילה שבתוך תיקון גדול יותר נפתח על כל הטווח שלו
    s4 = ec.suggest("zilberman", "lesson", i + 1, i + 2)
    assert (s4["ref_start"], s4["ref_end"]) == (i, i + 2) and s4["exact"]["id"] == stored[0]["id"]


@needs_zil
def test_cards_carry_reference_word_indices(sandbox):
    sub = _lovable()
    if not sub:
        pytest.skip("אין הגשה")
    ex = ec.score("zilberman", "lesson", sub["text"], sub["source"], False, None)["examples"]
    sc = ec.Scorer("zilberman", "lesson")
    for p in ex["they_right"] + ex["both_wrong"]:
        assert p["ctx_words"] == sc.base_show[p["ctx_start"]:p["ctx_start"] + len(p["ctx_words"])]
        assert p["ctx_start"] <= p["ref_start"] < p["ref_end"] <= p["ctx_start"] + len(p["ctx_words"])


@pytest.mark.skipif(not CLEAN, reason="אין שיעורי גמרא נקיים")
def test_clean_gemara_suggest_by_spot(sandbox):
    sc = ec.Scorer("clean-gemara", CLEAN[0])
    if not sc.base_truths:
        pytest.skip("אין מקומות שהוכרעו")
    spot, _t, mid = sc.base_truths[0]
    s = ec.suggest("clean-gemara", CLEAN[0], spot_id=spot["id"])
    assert s["old"] == mid and s["readings"] and s["spot_id"] == spot["id"]
    with pytest.raises(ValueError):
        ec.suggest("clean-gemara", CLEAN[0], spot_id=10 ** 6)
