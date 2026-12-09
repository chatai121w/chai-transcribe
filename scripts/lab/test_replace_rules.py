# -*- coding: utf-8 -*-
"""בדיקות לכללי ההחלפה של הקלטה ("כל X יוחלף ב-Y"), 09.12.2026."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import replace_rules as rr  # noqa: E402

KEDERA = {"id": "a", "from": ["גדרה", "גדירה", "קדרה"], "to": "קדירה", "prefixes": True}
ZEA = {"id": "b", "from": ["זיה", "זייה"], "to": "זיעה", "prefixes": True}


def test_whole_word_only_and_all_listed_forms():
    """הדוגמה של המשתמש: גדרה, גדירה וקדרה הן תמיד קדירה; מילה אחרת שמכילה את האותיות לא נוגעים בה."""
    for wrong in ("גדרה", "גדירה", "קדרה"):
        assert rr.apply_word(wrong, [KEDERA]) == "קדירה"
    assert rr.apply_word("קדירה", [KEDERA]) == "קדירה"
    assert rr.apply_word("הגדרות", [KEDERA]) == "הגדרות"          # לא מילה שלמה
    assert rr.apply_word("גדר", [KEDERA]) == "גדר"


def test_prefix_letters_are_kept():
    """"הגדרה" ← "הקדירה", "ובגדירה" ← "ובקדירה"; "ההזיה" ← "ההזיעה"."""
    assert rr.apply_word("הגדרה", [KEDERA]) == "הקדירה"
    assert rr.apply_word("ובגדירה", [KEDERA]) == "ובקדירה"
    assert rr.apply_word("שהקדרה", [KEDERA]) == "שהקדירה"
    assert rr.apply_word("הזיה", [ZEA]) == "הזיעה"
    assert rr.apply_word("ההזייה", [ZEA]) == "ההזיעה"
    off = dict(KEDERA, prefixes=False)
    assert rr.apply_word("הגדרה", [off]) == "הגדרה"               # בלי תחיליות: רק המילה עצמה
    assert rr.apply_word("גדרה", [off]) == "קדירה"


def test_explicit_form_wins_over_prefix_split():
    """צורה שנכתבה במפורש קודמת: אם המשתמש אמר ש"הגדרה" היא "קדירה", לא מוסיפים ה' בעצמנו."""
    rule = {"id": "x", "from": ["גדרה", "הגדרה"], "to": "קדירה", "prefixes": True}
    assert rr.apply_word("הגדרה", [rule]) == "קדירה"
    assert rr.apply_word("בגדרה", [rule]) == "בקדירה"


def test_punctuation_and_marks_are_kept():
    assert rr.apply_word("גדרה,", [KEDERA]) == "קדירה,"
    assert rr.apply_word("(הגדרה).", [KEDERA]) == "(הקדירה)."
    assert rr.apply_word("...", [KEDERA]) == "..."
    assert rr.apply_word("", [KEDERA]) == ""


def test_text_keeps_spacing_and_counts():
    text = "שמו את הגדרה על האש.\nוהגדירה רתחה, והזיה עלתה  מהקדרה"
    new, n = rr.apply_text(text, [KEDERA, ZEA])
    assert new == "שמו את הקדירה על האש.\nוהקדירה רתחה, והזיעה עלתה  מהקדירה"
    assert n == 4
    assert rr.apply_text(text, []) == (text, 0)
    assert rr.count_in(text.split(), [KEDERA]) == 3


def test_removed_rule_does_nothing():
    gone = dict(KEDERA, removed="2026-12-09 15:00:00")
    assert rr.apply_word("גדרה", [gone]) == "גדרה"
    assert rr.apply_text("גדרה גדרה", [gone]) == ("גדרה גדרה", 0)


def test_typed_pair_with_a_shared_prefix_is_generalised():
    """המשתמש תיקן "הגדרה" ל"הקדירה": הכלל נשמר כ"גדרה" ← "קדירה", כדי לתפוס גם "בגדרה"."""
    assert rr.normalize_pair(["הגדרה"], "הקדירה") == (["גדרה"], "קדירה")
    assert rr.normalize_pair(["גדרה,"], "קדירה.") == (["גדרה"], "קדירה")
    assert rr.normalize_pair(["הזיה"], "הזיעה") == (["זיה"], "זיעה")
    assert rr.normalize_pair(["אמר"], "אומר") == (["אמר"], "אומר")           # א' אינה אות שימוש
    assert rr.normalize_pair(["בין"], "בן") == (["בין"], "בן")               # קצר מדי לפירוק
    assert rr.normalize_pair(["גדרה", "גדירה", "קדירה", "גדרה"], "קדירה") == (["גדרה", "גדירה"], "קדירה")


def test_store_add_merge_idempotent_and_remove(tmp_path):
    folder = str(tmp_path)
    assert rr.load(folder) == [] and rr.load(None) == []
    first = rr.add(folder, ["גדרה"], "קדירה", via="phone", rule_id="op-1")
    assert first["from"] == ["גדרה"] and first["to"] == "קדירה" and first["via"] == "phone"
    assert rr.add(folder, ["גדרה"], "קדירה", rule_id="op-1") == first            # אותה שליחה פעמיים
    merged = rr.add(folder, ["גדירה", "גדרה"], "קדירה")                           # עוד צורה לאותו יעד: מתאחד
    assert merged["id"] == "op-1" and merged["from"] == ["גדרה", "גדירה"] and len(rr.load(folder)) == 1
    other = rr.add(folder, ["הזיה"], "הזיעה")
    assert other["from"] == ["זיה"] and other["to"] == "זיעה" and len(rr.load(folder)) == 2
    assert rr.apply_text("הגדירה וההזיה", rr.load(folder)) == ("הקדירה וההזיעה", 2)
    assert rr.remove(folder, "op-1")["removed"] and rr.remove(folder, "op-1") is None
    assert [r["id"] for r in rr.load(folder)] == [other["id"]]
    assert len(rr.load(folder, include_removed=True)) == 2                         # ההיסטוריה נשמרת
    try:
        rr.add(folder, ["קדירה"], "קדירה")
        raise AssertionError("כלל ריק היה צריך להידחות")
    except ValueError:
        pass


def test_command_line_add_list_apply_remove(tmp_path, capsys):
    folder = str(tmp_path)
    assert rr.main(["--folder", folder, "--add", "גדרה, גדירה", "קדירה"]) == 0
    rule_id = rr.load(folder)[0]["id"]
    src = tmp_path / "טקסט.txt"
    src.write_text("שמו את הגדרה על האש, והגדירה רתחה", encoding="utf-8")
    out = tmp_path / "חדש.txt"
    assert rr.main(["--folder", folder, "--apply", str(src), "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == "שמו את הקדירה על האש, והקדירה רתחה"
    assert src.read_text(encoding="utf-8") == "שמו את הגדרה על האש, והגדירה רתחה"        # המקור לא משתנה
    assert "הוחלפו 2 מילים" in capsys.readouterr().out
    assert rr.main(["--folder", folder, "--remove", rule_id]) == 0 and rr.load(folder) == []
    assert rr.main(["--folder", str(tmp_path / "אין")]) == 2
