# -*- coding: utf-8 -*-
"""בדיקות לכלי שמשווה מנועים על השיעורים שלא נראו."""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from unseen_report import collapse_loop_text, common_lessons, compare, load_run, render, sign_test_p  # noqa: E402


def run(**lessons):
    return {name: {"correct": correct, "words": words} for name, (correct, words) in lessons.items()}


def test_only_lessons_measured_in_every_run_are_compared():
    runs = {"א": run(s1=(80, 100), s2=(40, 50)), "ב": run(s1=(90, 100))}
    assert common_lessons(runs) == ["s1"]
    report = compare(runs, "א")
    assert report["lessons"] == 1 and report["words"] == 100


def test_a_lesson_whose_reference_differs_between_runs_is_left_out():
    # אותו שם שיעור עם מספר מילים אחר פירושו ייחוס אחר — ההשוואה לא תהיה על אותן מילים
    runs = {"א": run(s1=(80, 100), s2=(40, 50)), "ב": run(s1=(90, 100), s2=(45, 60))}
    assert common_lessons(runs) == ["s1"]


def test_wins_losses_and_ties_are_counted_lesson_by_lesson():
    runs = {"בסיס": run(a=(50, 100), b=(50, 100), c=(50, 100)), "חדש": run(a=(60, 100), b=(40, 100), c=(50, 100))}
    row = next(r for r in compare(runs, "בסיס")["rows"] if r["name"] == "חדש")
    assert (row["wins"], row["losses"], row["ties"]) == (1, 1, 1)
    assert row["delta"] == 0 and row["verdict"] == "בתוך הרעש"


def test_a_large_gain_is_beyond_the_noise_and_a_large_loss_is_a_regression():
    base = {f"s{i}": (700, 1000) for i in range(5)}
    better = {f"s{i}": (800, 1000) for i in range(5)}
    worse = {f"s{i}": (600, 1000) for i in range(5)}
    report = compare({"בסיס": run(**base), "טוב": run(**better), "רע": run(**worse)}, "בסיס")
    verdicts = {row["name"]: row["verdict"] for row in report["rows"]}
    assert verdicts == {"בסיס": "נקודת הייחוס", "טוב": "שיפור מעבר לרעש", "רע": "נסיגה מעבר לרעש"}


def test_sign_test_is_strict_for_one_sided_splits_and_lenient_for_even_ones():
    assert sign_test_p(10, 0) < 0.01          # עלה בכל עשרת השיעורים: לא מקרה
    assert sign_test_p(5, 5) == 1.0           # חצי-חצי: אין שום ראיה
    assert sign_test_p(0, 0) == 1.0
    assert 0.3 < sign_test_p(6, 4) < 0.8      # הפרש קטן במספר שיעורים קטן אינו ראיה


def test_runs_are_read_from_saved_lesson_files(tmp_path):
    folder = tmp_path / "runs" / "מנוע"
    folder.mkdir(parents=True)
    json.dump({"lesson": "unseen_1", "score": {"correct": 70, "words": 90}},
              io.open(folder / "unseen_1.json", "w", encoding="utf-8"))
    json.dump({"note": "לא שיעור"}, io.open(folder / "summary.json", "w", encoding="utf-8"))
    assert load_run("מנוע", str(tmp_path)) == {"unseen_1": {"correct": 70, "words": 90}}


def test_the_report_is_in_hebrew_and_states_the_verdict():
    runs = {"בסיס": run(a=(50, 100)), "חדש": run(a=(60, 100))}
    text = render(compare(runs, "בסיס"), "בסיס")
    assert "1 שיעורים, 100 מילים" in text
    assert "+10 מילים" in text and "עלה ב-1, ירד ב-0" in text


def test_a_stuck_loop_is_collapsed_like_the_site_server_does():
    text = "אומרת עכשיו רק בראשון " + "שני " * 40 + "שלישי ולא ברביעי"
    collapsed = collapse_loop_text(text)
    assert collapsed.count("שני") == 2                       # השרת משאיר את שתי החזרות הראשונות
    assert collapsed.startswith("אומרת עכשיו רק בראשון") and collapsed.endswith("שלישי ולא ברביעי")


def test_ordinary_text_is_not_touched_by_the_loop_repair():
    text = "אמר רבי מאיר אמר רבי יהודה שני שני"
    assert collapse_loop_text(text) == text


def test_repair_rescores_against_the_reference(tmp_path):
    folder = tmp_path / "runs" / "מנוע"
    folder.mkdir(parents=True)
    (tmp_path / "unseen_1.txt").write_text("ראשון שני שלישי", encoding="utf-8")
    json.dump({"lesson": "unseen_1", "text": "ראשון " + "שני " * 30 + "שלישי",
               "score": {"correct": 2, "words": 3}},
              io.open(folder / "unseen_1.json", "w", encoding="utf-8"), ensure_ascii=False)
    raw = load_run("מנוע", str(tmp_path))
    repaired = load_run("מנוע", str(tmp_path), repair_loops=True)
    assert raw["unseen_1"] == {"correct": 2, "words": 3}      # בלי הדגל: הציון השמור, כמו שהוא
    assert repaired["unseen_1"]["words"] == 3 and repaired["unseen_1"]["correct"] == 3
