# -*- coding: utf-8 -*-
"""בדיקות לניסוי הגדרות הפענוח. אינן מפעילות שרת, מנוע או כרטיס מסך."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from decoding_experiment import (  # noqa: E402
    BASELINE, LIMITS, REPEAT, VARIANTS, judge, machine_ready, run_name, summary_text, wait_until_ready,
)

QUIET = {"ram_free_gb": 12.0, "gpu_free_mb": 6000, "gpu_busy_percent": 2, "cpu_percent": 8, "busy_scripts": []}


def test_the_baseline_is_measured_first_and_again_at_the_end():
    names = [name for name, _ in VARIANTS]
    assert names[0] == BASELINE and names[-1] == REPEAT
    assert dict(VARIANTS)[BASELINE] == {} and dict(VARIANTS)[REPEAT] == {}     # שתיהן בהגדרות של היום
    assert len(set(names)) == len(names) and len({run_name(name) for name in names}) == len(names)


def test_measuring_is_allowed_only_in_the_agreed_machine_state():
    assert machine_ready(QUIET) == []
    assert any("רץ עכשיו" in why for why in machine_ready({**QUIET, "busy_scripts": ["train_lora.py"]}))
    assert any("זיכרון" in why for why in machine_ready({**QUIET, "ram_free_gb": 2.3}))
    assert any("כרטיס המסך" in why for why in machine_ready({**QUIET, "gpu_free_mb": 900}))
    assert any("עסוק" in why for why in machine_ready({**QUIET, "gpu_busy_percent": 96}))
    assert any("המעבד" in why for why in machine_ready({**QUIET, "cpu_percent": 88}))
    assert LIMITS["ram_free_gb"] >= 4.5                              # מעל מה שכלי המדידה עצמו דורש


def test_waiting_ends_when_the_machine_is_quiet_and_plugged_in():
    states = iter([{**QUIET, "busy_scripts": ["night_train.py"], "plugged": True},
                   {**QUIET, "plugged": False}, {**QUIET, "plugged": True}])
    naps, said = [], []
    state = wait_until_ready(60, say=said.append, read=lambda: next(states), sleep=naps.append)
    assert state is not None and len(naps) == 2 and "ממתין" in said[0]
    assert wait_until_ready(0, say=lambda text: None, read=lambda: {**QUIET, "ram_free_gb": 1.0},
                            sleep=lambda seconds: None) is None


def result(correct, deletions=1294):
    return {"correct": correct, "words": 50169, "deletions": deletions}


def test_each_setting_is_judged_against_the_baseline_of_the_same_sequence_and_the_noise():
    verdict = judge({BASELINE: result(42654), "רציף-הקשר": result(43400, 900), "גושים-סף-2.8": result(42700, 1280),
                     "רציף": result(41900, 1500), REPEAT: result(42656)})
    assert verdict["stable"] is True and verdict["repeat_delta"] == 2
    rows = {row["name"]: row for row in verdict["rows"]}
    assert rows["רציף-הקשר"]["outcome"] == "שיפור מעבר לרעש" and rows["רציף-הקשר"]["missing_delta"] == -394
    assert rows["גושים-סף-2.8"]["outcome"] == "בתוך הרעש"           # 46 מילים אינן שיפור
    assert rows["רציף"]["outcome"] == "נסיגה מעבר לרעש"
    assert [row["name"] for row in verdict["rows"]][0] == "רציף-הקשר"   # הטוב ביותר ראשון


def test_a_baseline_that_moved_marks_the_whole_experiment_unreliable():
    verdict = judge({BASELINE: result(42654), "רציף-הקשר": result(43400), REPEAT: result(42300)})
    assert verdict["stable"] is False
    text = summary_text(verdict, record=42654)
    assert "אינו אמין" in text and "לא לאמץ" in text


def test_the_summary_is_in_success_percentages_and_names_the_record():
    verdict = judge({BASELINE: result(42654), "רציף-הקשר": result(43400, 900), REPEAT: result(42654)})
    text = summary_text(verdict, record=42654,
                        general={"name": "רציף-הקשר", "before": 444, "after": 441, "words": 593, "outcome": "לא נפגעה"})
    assert "85.02% הצלחה" in text and "86.51% הצלחה" in text and "+746" in text
    assert "מעל השיא" in text and "ברות השוואה" in text and "לא נפגעה" in text
    assert "שום ברירת מחדל לא שונתה" in text


def test_without_a_baseline_nothing_is_claimed():
    assert "אין למה להשוות" in summary_text(judge({"רציף": result(43000)}), record=None)
