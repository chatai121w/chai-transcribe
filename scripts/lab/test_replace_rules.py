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


def test_rule_is_saved_as_typed_and_first_letter_is_cut_only_on_request():
    """הכלל נשמר בדיוק כפי שנכתב. האות הראשונה נחתכת רק כשהמשתמש ביקש — כי לפעמים היא חלק מהמילה ("מקדש")."""
    assert rr.normalize_pair(["הגדרה"], "הקדירה") == (["הגדרה"], "הקדירה")
    assert rr.normalize_pair(["הגדרה"], "הקדירה", strip=True) == (["גדרה"], "קדירה")
    assert rr.shared_prefix("הגדרה", "הקדירה") == "ה" and rr.shared_prefix("מקדש", "מקדיש") == "מ"
    assert rr.shared_prefix("אמר", "אומר") == "" and rr.shared_prefix("בין", "בן") == ""     # לא אות שימוש / קצר מדי
    assert rr.normalize_pair(["מקדש"], "מקדיש") == (["מקדש"], "מקדיש")
    rule = {"id": "m", "from": ["מקדש"], "to": "מקדיש", "prefixes": True}
    assert rr.apply_word("המקדש", [rule]) == "המקדיש" and rr.apply_word("הקדש", [rule]) == "הקדש" and rr.apply_word("קדש", [rule]) == "קדש"
    assert rr.normalize_pair(["גדרה,"], "קדירה.") == (["גדרה"], "קדירה")
    assert rr.normalize_pair(["גדרה", "גדירה", "קדירה", "גדרה"], "קדירה", strip=True) == (["גדרה", "גדירה"], "קדירה")   # כמה צורות: לא חותכים
    assert rr.normalize_pair(["ראשי"], 'רש"י,') == (["ראשי"], 'רש"י')                       # הגרשיים של הצורה הנכונה נשמרים
    quoted = {"id": "q", "from": ["ראשי"], "to": 'רש"י', "prefixes": True}
    assert rr.apply_word("ראשי.", [quoted]) == 'רש"י.' and rr.apply_word("בראשי", [quoted]) == 'ברש"י'
    assert rr.apply_word('ברש"י', [quoted]) == 'ברש"י'                                      # כבר נכון: לא נוגעים
    assert rr.normalize_pair(["רשי"], 'רש"י') == ([], 'רש"י')                               # הבדל של גרשיים בלבד אינו כלל


def test_a_word_already_right_is_never_touched_and_applying_twice_changes_nothing():
    """"שנה ← משנה": "שנה" מתוקנת, אבל "משנה" ו"המשנה" נשארות. החלה שנייה של אותם כללים לא משנה דבר."""
    rule = {"id": "s", "from": ["שנה"], "to": "משנה", "prefixes": True}
    assert rr.apply_word("שנה", [rule]) == "משנה"
    assert rr.apply_word("משנה", [rule]) == "משנה" and rr.apply_word("המשנה", [rule]) == "המשנה"
    assert rr.apply_word("בשנה", [rule]) == "במשנה"
    text = "שנה אחת, המשנה אומרת ובשנה השנייה"
    once = rr.apply_text(text, [rule, KEDERA])[0]
    assert rr.apply_text(once, [rule, KEDERA]) == (once, 0)
    chain = [{"id": "1", "from": ["א1"], "to": "בבב", "prefixes": False}, {"id": "2", "from": ["בבב"], "to": "גגג", "prefixes": False}]
    assert rr.apply_word("א1", chain) == "בבב"                                                # שרשרת לא מתגלגלת הלאה


def test_store_add_merge_idempotent_and_remove(tmp_path):
    folder = str(tmp_path)
    assert rr.load(folder) == [] and rr.load(None) == []
    first = rr.add(folder, ["גדרה"], "קדירה", via="phone", rule_id="op-1")
    assert first["from"] == ["גדרה"] and first["to"] == "קדירה" and first["via"] == "phone"
    assert rr.add(folder, ["גדרה"], "קדירה", rule_id="op-1") == first            # אותה שליחה פעמיים
    merged = rr.add(folder, ["גדירה", "גדרה"], "קדירה")                           # עוד צורה לאותו יעד: מתאחד
    assert merged["id"] == "op-1" and merged["from"] == ["גדרה", "גדירה"] and len(rr.load(folder)) == 1
    other = rr.add(folder, ["הזיה"], "הזיעה")
    assert other["from"] == ["הזיה"] and other["to"] == "הזיעה" and len(rr.load(folder)) == 2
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


def test_merged_addition_can_be_removed_by_its_own_id_and_a_moved_form_leaves_the_old_rule(tmp_path):
    """הטלפון מוסיף צורה לכלל קיים: המחשב מאחד, וביטול לפי המזהה של התוספת מוריד רק אותה.
    צורה שגויה שעוברת לכלל עם צורה נכונה אחרת יוצאת מהכלל הישן (האחרון קובע)."""
    folder = str(tmp_path)
    rr.add(folder, ["גדרה"], "קדירה", rule_id="a1")
    merged = rr.add(folder, ["גדירה"], "קדירה", rule_id="a2")
    assert merged["id"] == "a1" and merged["from"] == ["גדרה", "גדירה"]
    assert rr.add(folder, ["גדירה"], "קדירה", rule_id="a2")["id"] == "a1"                      # שליחה חוזרת של התוספת
    gone = rr.remove(folder, "a2")
    assert gone["from"] == ["גדירה"] and rr.load(folder)[0]["from"] == ["גדרה"]
    assert rr.remove(folder, "a2") is None
    moved = rr.add(folder, ["גדרה"], "גדר", rule_id="a3")                                      # אותה צורה, יעד אחר
    assert moved["to"] == "גדר" and [r["id"] for r in rr.load(folder)] == ["a3"]               # הכלל הישן התרוקן ובוטל
    assert rr.revision(folder) == 4                                                       # כל שינוי מעלה את המספר
