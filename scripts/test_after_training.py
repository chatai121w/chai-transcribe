# -*- coding: utf-8 -*-
"""בדיקות למדידה האוטומטית שבסוף האימון. אף בדיקה אינה מפעילה שרת או כרטיס מסך."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from after_training import run_names, steps, summary_text  # noqa: E402

JOB = "night-20261201-1215"
ROW = {"correct": 43100, "words": 50169, "error_rate": 15.2, "record_before": 42654, "delta": 446,
       "noise": 230, "verdict": "שיא חדש", "lenient_error": 12.4, "lenient_verdict": "שיא חדש"}
GENERAL, BEFORE = {"correct": 440, "words": 593}, {"correct": 436, "words": 593}


def test_each_training_run_gets_its_own_measurement_names():
    assert run_names(JOB) != run_names("night-20261201-0221")
    assert JOB in run_names(JOB)["lessons"] and JOB in run_names(JOB)["general"]


def test_the_full_run_measures_then_asks_the_gate_then_refreshes_the_board():
    plan = steps(JOB, "py", clips=5987)
    assert [step["name"] for step in plan] == ["11 השיעורים המלאים", "המבחן הגדול (23 שיעורים)", "עברית רגילה",
                                               "שער האיכות", "נתוני לוח המצב"]
    lessons, big_test, general, gate, _ = [step["command"] for step in plan]
    assert f"lora:{JOB}" in big_test and "scripts/test24_benchmark.py" in big_test   # גם המבחן הגדול, מול השיא שלו
    assert f"lora:{JOB}" in lessons and "--limit" not in lessons
    assert f"model=lora:{JOB}" in general
    # שער האיכות מקבל את המדידות של הריצה הזאת, לא של ריצה אחרת
    assert gate[gate.index("--after") + 1] == run_names(JOB)["lessons"]
    assert gate[gate.index("--general-after") + 1] == run_names(JOB)["general"]
    assert "5,987" in gate[gate.index("--label") + 1]
    assert plan[3].get("may_refuse") is True                  # סירוב של השער הוא תוצאה, לא תקלה


def test_the_quick_check_measures_little_and_registers_nothing():
    plan = steps(JOB, "py", quick=True)
    assert len(plan) == 2 and all("--limit" in step["command"] for step in plan)
    assert not any("register_measured_model.py" in " ".join(step["command"]) for step in plan)


def test_a_new_record_is_reported_with_both_numbers():
    text = summary_text(JOB, ROW, GENERAL, BEFORE, True, "", [])
    assert "43,100" in text and "42,654" in text and "שיא חדש" in text and "+446" in text
    assert "440" in text and "436" in text
    assert "נוסף לרשימת הבחירה" in text and "לא הוחלף" in text


def test_a_result_below_the_record_is_called_a_regression_even_if_training_improved():
    below = {**ROW, "correct": 42000, "delta": -654, "verdict": "מתחת לשיא", "lenient_verdict": "מתחת לשיא"}
    text = summary_text(JOB, below, GENERAL, BEFORE, True, "", [])
    assert "נסוג מהשיא" in text and "שיא חדש" not in text


def test_a_result_inside_the_noise_is_not_presented_as_progress():
    flat = {**ROW, "correct": 42700, "delta": 46, "verdict": "בתוך הרעש"}
    assert "אי אפשר לומר" in summary_text(JOB, flat, GENERAL, BEFORE, True, "", [])


def test_a_refusal_by_the_gate_is_reported_with_its_reasons():
    output = "שער האיכות לא אישר את המנוע:\n  - independent benchmark: ordinary speech regressed\n"
    text = summary_text(JOB, ROW, GENERAL, BEFORE, False, output, [])
    assert "לא אישר" in text and "ordinary speech regressed" in text and "נוסף לרשימת" not in text


def test_a_measurement_that_did_not_finish_says_so():
    text = summary_text(JOB, None, None, None, None, "", ["שרת המדידה לא עלה תוך חמש דקות"])
    assert "לא הושלמה" in text and "לא נמדדה" in text and "שרת המדידה לא עלה" in text


# ── המתנה לזיכרון פנוי ────────────────────────────────────────────────
from after_training import enough_room, wait_for_room  # noqa: E402


def test_measuring_needs_room_in_both_the_computer_and_the_card():
    assert enough_room(6.0, 3000)
    assert not enough_room(3.1, 3000)          # כך נכשלה הבדיקה החיה: 3.1 גיגה פנויים
    assert not enough_room(6.0, 800)


def test_the_measurement_waits_until_memory_frees_up_and_then_starts():
    readings = iter([(3.1, 3000), (3.4, 3000), (6.2, 3000)])
    naps, said = [], []
    assert wait_for_room(60, read=lambda: next(readings), sleep=naps.append, say=said.append)
    assert len(naps) == 2 and "ממתין למדידה" in said[0]


def test_the_wait_gives_up_after_its_time_limit():
    assert not wait_for_room(0, read=lambda: (1.0, 100), sleep=lambda seconds: None, say=lambda text: None)


# ── המדגם הגדול של העברית הרגילה ──────────────────────────────────────
from after_training import BASE_ENGINE, big_general_steps, big_general_verdict  # noqa: E402


def test_the_new_engine_is_measured_first_then_the_baseline_and_older_engines():
    plan = big_general_steps(JOB, "py", measured=set(), other_trained=["night-20261201-0221", JOB])
    models = [step["command"][step["command"].index("--model") + 1] for step in plan]
    assert models == [f"lora:{JOB}", BASE_ENGINE, "lora:night-20261201-0221"]
    assert all(step.get("direct") for step in plan)             # נטענים ישירות, בלי שרת המדידה


def test_engines_already_measured_on_the_big_sample_are_not_measured_again():
    plan = big_general_steps(JOB, "py", measured={BASE_ENGINE, "lora:night-20261201-0221"},
                             other_trained=["night-20261201-0221"])
    assert len(plan) == 1 and f"lora:{JOB}" in plan[0]["command"]


def test_the_big_steps_run_after_the_gate_and_before_the_board_is_refreshed():
    big = big_general_steps(JOB, "py", set(), [])
    names = [step["name"] for step in steps(JOB, "py", clips=5987, big=big)]
    assert names[3] == "שער האיכות" and names[-1] == "נתוני לוח המצב" and len(names) == 5 + len(big)


def test_the_summary_says_plainly_whether_ordinary_speech_was_harmed():
    base = {"correct": 33000, "words": 35096}
    assert "לא נפגעה" in big_general_verdict({"correct": 32980, "words": 35096}, base)
    harmed = big_general_verdict({"correct": 32400, "words": 35096}, base)
    assert "העברית הרגילה נפגעה" in harmed and "-600" in harmed
    assert "השתפרה" in big_general_verdict({"correct": 33400, "words": 35096}, base)
    assert "אין למה להשוות" in big_general_verdict({"correct": 33000, "words": 35096}, None)
    assert big_general_verdict(None, base) is None
    text = summary_text(JOB, ROW, GENERAL, BEFORE, True, "", [], harmed)
    assert "העברית הרגילה נפגעה" in text
