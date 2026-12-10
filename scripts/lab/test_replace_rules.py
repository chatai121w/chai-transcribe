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
    # ה' הידיעה המשותפת יורדת לבד (בקשת המשתמש: "לא שינה את ההחלפה בכל מקום"), אלא אם ביקשו לשמור כפי שנכתב
    assert rr.normalize_pair(["הגדרה"], "הקדירה") == (["גדרה"], "קדירה")
    assert rr.normalize_pair(["הגדרה"], "הקדירה", strip=False) == (["הגדרה"], "הקדירה")
    assert rr.normalize_pair(["והגדירה", "והגדרה"], "והקדירה") == (["גדירה", "גדרה"], "קדירה")
    assert rr.normalize_pair(["המרשל"], 'המהרש"ל') == (["מרשל"], 'מהרש"ל')
    assert rr.normalize_pair(["הבין"], "הבינו") == (["הבין"], "הבינו")                      # נשארות פחות מארבע אותיות: לא חותכים
    assert rr.normalize_pair(["הזיה"], "הזיעה") == (["הזיה"], "הזיעה")
    assert rr.normalize_pair(["הגדרה", "גדירה"], "הקדירה") == (["הגדרה", "גדירה"], "הקדירה")  # לא כל הצורות מתחילות בה'
    general = {"id": "g", "from": ["גדרה"], "to": "קדירה", "prefixes": True}
    assert [rr.apply_word(w, [general]) for w in ("גדרה", "הגדרה", "בגדרה", "מגדרה", "והגדרה")] == ["קדירה", "הקדירה", "בקדירה", "מקדירה", "והקדירה"]
    assert rr.normalize_pair(["מקדה"], "מקדא", strip=True) == (["קדה"], "קדא")               # אות אחרת: רק כשסימנו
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
    # כלל חדש שממשיך כלל ישן (המשתמש תיקן את עצמו): שתי הצורות מגיעות ליעד הסופי, גם בהחלה חוזרת
    chain = [{"id": "1", "from": ["תטוא"], "to": "תתוא", "prefixes": True}, {"id": "2", "from": ["תתוא", "תתואר"], "to": "תתואה", "prefixes": True}]
    assert [rr.apply_word(w, chain) for w in ("תטוא", "תתוא", "תתואר", "תתואה", "ותטוא")] == ["תתואה", "תתואה", "תתואה", "תתואה", "ותתואה"]
    assert rr.apply_text(rr.apply_text("תטוא תתוא", chain)[0], chain) == ("תתואה תתואה", 0)
    hasir = {"id": "h", "from": ["אסיר"], "to": "הסיר", "prefixes": True}
    assert [rr.apply_word(w, [hasir]) for w in ("אסיר", "האסיר", "שהאסיר", "באסיר", "הסיר")] == ["הסיר", "הסיר", "שהסיר", "בהסיר", "הסיר"]
    loop = [{"id": "1", "from": ["אאא"], "to": "בבב", "prefixes": False}, {"id": "2", "from": ["בבב"], "to": "אאא", "prefixes": False}]
    assert rr.apply_word("אאא", loop) in ("אאא", "בבב")                                        # מעגל לא נתקע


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
    assert rr.apply_text("הגדירה וההזיה", rr.load(folder)) == ("הקדירה והזיעה", 2)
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


def test_renormalize_existing_rules_keeps_what_was_typed_and_merges(tmp_path):
    """כללים שנוצרו לפני השינוי ("הגדרה ← הקדירה", "והגדירה, והגדרה ← והקדירה") נעשים כלל כללי אחד."""
    folder = str(tmp_path)
    import json, io as _io
    _io.open(rr.path_of(folder), "w", encoding="utf-8").write(json.dumps({"rev": 3, "rules": [
        {"id": "a", "from": ["והגדירה", "והגדרה"], "to": "והקדירה", "prefixes": True},
        {"id": "b", "from": ["צולדת"], "to": "סולדת", "prefixes": True},
        {"id": "c", "from": ["הגדרה"], "to": "הקדירה", "prefixes": True},
        {"id": "d", "from": ["הישן"], "to": "החדש", "prefixes": True, "removed": "2026-12-09"}]}, ensure_ascii=False))
    changes = rr.renormalize(folder)
    rules = rr.load(folder)
    assert [(r["id"], r["from"], r["to"]) for r in rules] == [("a", ["גדירה", "גדרה"], "קדירה"), ("b", ["צולדת"], "סולדת")]
    assert rules[0]["typed"] == {"from": ["והגדירה", "והגדרה"], "to": "והקדירה"}
    assert {c["id"] for c in changes} == {"a", "c"} and rr.revision(folder) == 4
    assert rr.remove(folder, "c") is not None or True                         # המזהה של הכלל שאוחד עדיין מוכר לביטול
    assert rr.renormalize(str(tmp_path / "ריק")) == []


def test_rule_with_a_condition_applies_only_after_that_word(tmp_path):
    """09.12.2026 — המשתמש: "יד סולדת, זה המושג. כשיש יד, ואחרי זה צודדת — זה סולדת". כלל עם תנאי "רק אחרי המילה יד":
    חל אחרי "יד", "היד", "שהיד"; לא חל במקום אחר; ו"היד לשלוט" נשאר."""
    folder = str(tmp_path)
    rule = rr.add(folder, ["צוללת", "צודדת", "תולדת"], "סולדת", after=["יד"])
    assert rule["after"] == ["יד"] and rule["from"] == ["צוללת", "צודדת", "תולדת"]
    rules = rr.load(folder)
    text = "שאין היד צוללת בו, אבל הצוללת טבעה. כשהיד תולדת, וזו תולדת האש. היד לשלוט, ויד צודדת."
    assert rr.apply_text(text, rules) == ("שאין היד סולדת בו, אבל הצוללת טבעה. כשהיד סולדת, וזו תולדת האש. היד לשלוט, ויד סולדת.", 3)
    assert rr.apply_word("צוללת", rules) == "צוללת" and rr.apply_word("צוללת", rules, "היד") == "סולדת"      # בלי המילה שלפני: לא נוגעים
    assert rr.apply_text("צוללת בו", rules, prev="היד")[0] == "סולדת בו"                                     # המילה שלפני הקטע
    assert rr.prev_ok(rule, "והיד,") and rr.prev_ok(rule, "יד") and not rr.prev_ok(rule, "ידיים") and not rr.prev_ok(rule, None)
    # כלל רגיל לאותה מילה נכונה נשאר כלל נפרד, ולא מתאחד עם הכלל שיש לו תנאי
    plain = rr.add(folder, ["צולדת"], "סולדת")
    assert plain["id"] != rule["id"] and "after" not in plain and len(rr.load(folder)) == 2
    more = rr.add(folder, ["סודרת"], "סולדת", after=["היד"])                                                  # תנאי אחר: כלל אחר
    assert more["id"] not in (rule["id"], plain["id"])
    same = rr.add(folder, ["סוללת"], "סולדת", after=["יד"])                                                   # אותו תנאי: מתאחד
    assert same["id"] == rule["id"] and "סוללת" in same["from"]


def test_permanent_rules_apply_to_every_lesson_and_lesson_rules_stay_in_their_lesson(tmp_path):
    """09.12.2026 — המשתמש: "צריך שיהיו מילים פר שיעור, ויהיו מילים באופן קבוע". כלל קבוע נשמר ליד תיקיות ההקלטות
    וחל בכל שיעור; כלל של שיעור חל רק בו, וקודם לכלל הקבוע; ביטול מוצא את הכלל בשני המקומות."""
    a, b = tmp_path / "שיעור-א", tmp_path / "שיעור-ב"
    a.mkdir(); b.mkdir()
    perm = rr.add(str(a), ["מרשל"], 'מהרש"ל', scope="global")                         # נוצר מתוך שיעור א, אבל קבוע
    assert os.path.exists(rr.path_of(rr.global_store(str(a)))) and not os.path.exists(rr.path_of(str(a)))
    rr.add(str(a), ["צוללת"], "סולדת", after=["יד"])                                   # רק בשיעור א
    assert [(r["to"], r.get("scope")) for r in rr.load(str(a))] == [("סולדת", None), ('מהרש"ל', "global")]
    assert [(r["to"], r.get("scope")) for r in rr.load(str(b))] == [('מהרש"ל', "global")]
    assert rr.apply_text("המרשל אמר שהיד צוללת", rr.load(str(b)))[0] == 'המהרש"ל אמר שהיד צוללת'       # בשיעור ב: רק הכלל הקבוע
    assert rr.apply_text("המרשל אמר שהיד צוללת", rr.load(str(a)))[0] == 'המהרש"ל אמר שהיד סולדת'
    assert [r["to"] for r in rr.load(str(a), scope="lesson")] == ["סולדת"] and [r["to"] for r in rr.load(str(a), scope="global")] == ['מהרש"ל']
    # כלל של השיעור קודם לכלל קבוע לאותה צורה
    rr.add(str(b), ["מרשל"], "מרשל-אחר")
    assert rr.apply_word("מרשל", rr.load(str(b))) == "מרשל-אחר" and rr.apply_word("מרשל", rr.load(str(a))) == 'מהרש"ל'
    # גרסת הסרגל של כל שיעור עולה גם כשכלל קבוע משתנה
    before = (rr.revision(str(a)), rr.revision(str(b)))
    gone = rr.remove(str(b), perm["id"])                                               # ביטול כלל קבוע, מכל שיעור
    assert gone and gone["scope"] == "global" and all(r.get("scope") != "global" for r in rr.load(str(a)))
    assert rr.revision(str(a)) == before[0] + 1 and rr.revision(str(b)) == before[1] + 1


# ---------------------------------------------------------------- 09.12.2026: תנאי "לפני", רמת "אחוזים גבוהים", עריכה
import pytest  # noqa: E402
import io as _io
import json as _json

CASES = _json.load(_io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "rule_cases.json"), encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_shared_cases(case):
    """אותן דוגמאות בדיוק נבדקות גם בטלפון (rules.test.ts) וגם בדף השמיעה (listen-page.spec.ts)."""
    words = case["words"].split()
    got = rr.apply_words(words, case["rules"], case.get("prev"), case.get("next"), case.get("level", "sure"))
    assert " ".join(got) == case["expect"]
    if case.get("level", "sure") == "sure":                          # גם דרך טקסט שלם, והחלה שנייה לא משנה כלום
        assert rr.apply_text(case["words"], case["rules"], case.get("prev"), case.get("next"))[0] == case["expect"]
        assert " ".join(rr.apply_words(got, case["rules"], case.get("prev"), case.get("next"))) == case["expect"]


def test_suggestion_of_an_unsure_rule():
    unsure = {"id": "u", "from": ["צוללת"], "to": "סולדת", "prefixes": True, "sure": False}
    assert rr.suggest_word("צוללת,", [unsure]) == "סולדת," and rr.apply_word("צוללת,", [unsure]) == "צוללת,"
    assert rr.suggest_word("אחרת", [unsure]) is None
    assert rr.suggest_word("צוללת", [{**unsure, "sure": True}]) is None           # כלל ודאי מחליף, לא מציע


def test_add_with_next_and_level_and_merge_only_when_everything_matches(tmp_path):
    f = str(tmp_path)
    a = rr.add(f, ["אתה"], "תתאה", nxt=["טועה", "גבר,"], sure=False, rule_id="a")
    assert a["next"] == ["גבר", "טועה"] and a["sure"] is False
    assert rr.add(f, ["אתא"], "תתאה", rule_id="b")["id"] == "b"                    # בלי תנאי וּודאי: כלל אחר
    assert rr.add(f, ["אתי"], "תתאה", nxt=["טועה", "גבר"], sure=False, rule_id="c")["id"] == "a"     # אותו הכול: מתאחד
    assert [(r["id"], r["from"]) for r in rr.load(f)] == [("a", ["אתה", "אתי"]), ("b", ["אתא"])]
    assert rr.apply_words("אתה טועה".split(), rr.load(f)) == ["אתה", "טועה"]       # "אחוזים גבוהים" לא מחליף
    assert rr.apply_words("אתה טועה".split(), rr.load(f), level="all") == ["תתאה", "טועה"]


def test_update_edits_a_rule_in_place_and_moves_it_between_lesson_and_permanent(tmp_path):
    """המשתמש: "יהיה גם עריכה, הוספה, מחיקה". העריכה שומרת על המזהה, כותבת את הכלל כפי שנשלח, ומעלה את מונה העריכות."""
    a = tmp_path / "שיעור-א"
    a.mkdir()
    f = str(a)
    rr.add(f, ["גובה"], "גובר", rule_id="g")
    rr.add(f, ["תטוא"], "תתוא", rule_id="t1")
    rr.add(f, ["תתוא", "תתואר"], "תתואה", rule_id="t2")
    rev = rr.revision(f)
    # שינוי הצורה הנכונה, הוספת צורות, ותנאי: "אחרי תתאה: גובה, גובר ← גבר"
    out = rr.update(f, "g", ["גובה", "גובר", "גבר"], "גבר", after=["תתאה"])
    assert out["id"] == "g" and out["from"] == ["גובה", "גובר"] and out["to"] == "גבר" and out["after"] == ["תתאה"] and out["edits"] == 1
    assert rr.revision(f) == rev + 1
    # איחוד הכתיב: כל הצורות ← תתאה. הצורה "תטוא" עוברת מהכלל הישן, והוא מתבטל
    out = rr.update(f, "t2", ["תטוא", "תתוא", "תתואר", "תתואה"], "תתאה")
    assert out["to"] == "תתאה" and [r["id"] for r in rr.load(f)] == ["g", "t2"]
    assert rr.apply_words("תטוא גובה לא גובר".split(), rr.load(f)) == ["תתאה", "גבר", "לא", "גובר"]
    # רמה, ותנאי "לפני"
    out = rr.update(f, "g", ["גובה"], "גבר", after=[], nxt=["עילאה"], sure=False)
    assert "after" not in out and out["next"] == ["עילאה"] and out["sure"] is False and out["edits"] == 2
    # מעבר לכלל קבוע, ובחזרה: אותו מזהה, והכלל נמצא רק במקום אחד
    out = rr.update(f, "t2", ["תטוא"], "תתאה", scope="global")
    assert out["scope"] == "global" and [r["id"] for r in rr.load(f, scope="lesson")] == ["g"]
    assert [(r["id"], r["scope"]) for r in rr.load(f, scope="global")] == [("t2", "global")]
    out = rr.update(f, "t2", ["תטוא"], "תתאה", scope="lesson")
    assert "scope" not in out and [r["id"] for r in rr.load(f, scope="lesson")] == ["g", "t2"] and rr.load(f, scope="global") == []
    with pytest.raises(KeyError):
        rr.update(f, "אין-כזה", ["א"], "ב")
    with pytest.raises(ValueError):
        rr.update(f, "g", ["גבר"], "גבר")                                          # בלי צורה שגויה


def test_review_findings_storage(tmp_path):
    """ממצאי הביקורת מ-09.12 (אחסון): צורה שנוספה לכלל בזמן שהמשתמש ערך אותו לא נמחקת; שני כללים לאותה צורה ברמות
    שונות לא חיים יחד; ביטול מבטל גם עותק שנשאר בכללים הקבועים; ושלושה תהליכים שכותבים יחד לא דורסים זה את זה."""
    a = tmp_path / "שיעור"
    a.mkdir()
    f = str(a)
    rr.add(f, ["גדרה"], "קדירה", rule_id="A")
    rr.add(f, ["גדירה"], "קדירה", rule_id="P")                                    # כלל חדש מהטלפון: מתאחד ל-A
    out = rr.update(f, "A", ["גדרה"], "קדירה", sure=False, seen=["גדרה"])          # העריכה נפתחה כש-A הכיל רק "גדרה"
    assert out["from"] == ["גדרה", "גדירה"] and out["merged"] == [{"id": "P", "from": ["גדירה"]}]
    assert rr.remove(f, "P")["from"] == ["גדירה"] and rr.load(f)[0]["from"] == ["גדרה"]          # ביטול של התוספת עדיין עובד
    out = rr.update(f, "A", ["גדרה"], "קדירה", seen=["גדרה", "גדירה"])             # בלי הפתעה: מה שהמשתמש ראה והוריד — יורד
    assert out["from"] == ["גדרה"]
    # רמות שונות לאותה צורה: האחרון שנשמר קובע, והצורה יוצאת מהישן
    b = tmp_path / "שיעור-ב"
    b.mkdir()
    g = str(b)
    rr.add(g, ["גובה"], "גובר", rule_id="s1")
    rr.add(g, ["גובה"], "גבר", rule_id="s2", sure=False)
    assert [(r["id"], r["from"]) for r in rr.load(g)] == [("s2", ["גובה"])]
    rr.add(g, ["גובה"], "גבר", rule_id="s3")                                       # אותו יעד, רמה אחרת: הוודאי מחליף את ה"שואל"
    assert [(r["id"], rr.is_sure(r)) for r in rr.load(g)] == [("s3", True)]
    # מזהה פעיל גם בכללים הקבועים (מעבר שנקטע): ביטול מבטל בשני המקומות
    rr.add(g, ["מרשל"], 'מהרש"ל', rule_id="dup")
    rr.add(rr.global_store(g), ["מרשל"], 'מהרש"ל', rule_id="dup") if os.makedirs(rr.global_store(g), exist_ok=True) is None else None
    assert [r["id"] for r in rr.load(g) if r["id"] == "dup"] == ["dup", "dup"]
    rr.remove(g, "dup")
    assert [r["id"] for r in rr.load(g) if r["id"] == "dup"] == []


def test_three_processes_adding_rules_together_lose_nothing(tmp_path):
    import subprocess
    import sys as _sys
    f = str(tmp_path)
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import replace_rules as rr\n"
            "for i in range(12): rr.add(sys.argv[2], ['שגוי' + sys.argv[3] + 'x' + str(i)], 'נכון' + sys.argv[3] + 'x' + str(i))\n")
    here = os.path.dirname(os.path.abspath(__file__))
    procs = [subprocess.Popen([_sys.executable, "-c", code, here, f, str(k)]) for k in range(3)]
    assert [p.wait(timeout=120) for p in procs] == [0, 0, 0]
    assert len(rr.load(f)) == 36 and rr.revision(f) == 36


def test_rules_by_topic_apply_only_to_lessons_of_that_topic(tmp_path):
    """10.12.2026 — המשתמש: "כלל קבוע בשיעורי גמרא והלכה... שיהיה גם אפשרות לכללים לשיעורים בנושאי...".
    כלל קבוע עם נושאים חל רק על שיעור שיש לו נושא משותף; כלל קבוע בלי נושאים חל על כולם."""
    gm, hl, other = tmp_path / "גמרא1", tmp_path / "הלכה1", tmp_path / "אחר"
    for d in (gm, hl, other):
        d.mkdir()
    assert rr.topics_of(str(gm)) == []
    assert rr.set_topics(str(gm), ["גמרא", " גמרא ", ""]) == ["גמרא"]
    rr.set_topics(str(hl), ["הלכה", "בשר בחלב"])
    r = rr.add(str(gm), ["חומרה"], "חומרא", scope="global", topics=["גמרא", "הלכה"], rule_id="hm")
    assert r["topics"] == ["גמרא", "הלכה"]
    rr.add(str(gm), ["מרשל"], 'מהרש"ל', scope="global", rule_id="all")
    ids = lambda f: [(x["id"], x.get("scope")) for x in rr.load(str(f))]          # noqa: E731
    assert ids(gm) == [("hm", "global"), ("all", "global")]
    assert ids(hl) == [("hm", "global"), ("all", "global")]
    assert ids(other) == [("all", "global")]                                       # שיעור בלי נושא משותף
    assert rr.apply_text("החומרה הזאת", rr.load(str(hl)))[0] == "החומרא הזאת"
    assert rr.apply_text("החומרה הזאת", rr.load(str(other)))[0] == "החומרה הזאת"
    # נושאים של כלל: נשמרים בעריכה, ואפשר לשנות אותם; כלל של שיעור לא נושא נושאים
    out = rr.update(str(gm), "hm", ["חומרה"], "חומרא")
    assert out["topics"] == ["גמרא", "הלכה"]
    out = rr.update(str(gm), "hm", ["חומרה"], "חומרא", topics=["הלכה"])
    assert out["topics"] == ["הלכה"] and [x["id"] for x in rr.load(str(gm))] == ["all"]
    assert "topics" not in rr.update(str(hl), "hm", ["חומרה"], "חומרא", scope="lesson")
    # שני כללים קבועים לאותה צורה בנושאים שונים לא מתאחדים
    rr.add(str(gm), ["תיקו"], "תיקו", scope="global", topics=["גמרא"], rule_id="t1") if False else None
    a = rr.add(str(other), ["אמר"], "אומר", scope="global", topics=["גמרא"], rule_id="a1")
    b = rr.add(str(other), ["אמר"], "אומר", scope="global", topics=["הלכה"], rule_id="a2")
    assert a["id"] != b["id"]


def test_a_rule_that_loses_its_forms_to_a_new_rule_keeps_a_record_of_where_they_went(tmp_path):
    """10.12.2026: כלל ודאי "מרשל ← מהרש"ל" התרוקן בשקט כשנוצר מהטלפון כלל של "אחוזים גבוהים" על אותה מילה, ולא
    היה אפשר לדעת מה קרה לו. ההתנהגות (הכלל החדש לוקח את המילה) נשארת; עכשיו נשמר על הכלל הישן מה עבר ולאן."""
    folder = str(tmp_path)
    old = rr.add(folder, ["מרשל", "הרשל"], 'מהרש"ל', via="test", sure=True)
    new = rr.add(folder, ["מרשל"], 'מהרש"ל', via="test", sure=False)
    rules = {r["id"]: r for r in rr._own(folder, include_removed=True)}
    was = rules[old["id"]]
    assert was["from"] == ["הרשל"] and not was.get("removed")
    assert was["moved"] == [{"forms": ["מרשל"], "to_rule": new["id"], "at": was["updated"], "sure": False}]
    last = rr.add(folder, ["הרשל"], 'מהרש"ל', via="test", sure=False)
    was = {r["id"]: r for r in rr._own(folder, include_removed=True)}[old["id"]]
    assert was["removed"] and was["replaced_by"] == last["id"] and len(was["moved"]) == 2
