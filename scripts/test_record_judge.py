# -*- coding: utf-8 -*-
"""בדיקות לשופט האחד מול השיא (record_judge) — ושכל הכלים פוסקים דרכו אותו דבר (06.12.2026)."""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import record_judge as rj  # noqa: E402


def test_eighty_seventy_seventy_five_is_below_the_record():
    rows = [{"track": "א", "correct": c, "words": 1000} for c in (800, 700, 750)]
    judged = rj.judge_against_record(rows)
    assert [j["verdict"] for j in judged] == [rj.FIRST, rj.BELOW, rj.BELOW]
    assert judged[2]["record_before"] == 800          # מול השיא, לא מול 700 שלפניו


def test_gain_inside_the_noise_is_not_a_new_record_and_does_not_move_the_record():
    rows = [{"track": "א", "correct": 47164, "words": 50169}, {"track": "א", "correct": 47182, "words": 50169},
            {"track": "א", "correct": 47170, "words": 50169}]
    judged = rj.judge_against_record(rows)
    assert judged[1]["verdict"] == rj.WITHIN_NOISE    # המקרה האמיתי מ-06.12: +18 מילים
    assert judged[2]["record_before"] == 47164        # השיא לא זז בגלל עלייה בתוך הרעש


def test_real_gain_is_a_new_record():
    judged = rj.judge_against_record([{"track": "א", "correct": 43305, "words": 50169},
                                      {"track": "א", "correct": 43839, "words": 50169}])
    assert judged[1]["verdict"] == rj.NEW_RECORD and judged[1]["is_record"]


def test_tracks_are_never_compared():
    judged = rj.judge_against_record([{"track": rj.CORRECTION_TRACK, "correct": 47000, "words": 50169},
                                      {"track": rj.ENGINE_TRACK, "correct": 43000, "words": 50169}])
    assert judged[1]["verdict"] == rj.FIRST


def test_track_of_reads_the_source_field():
    assert rj.track_of({"מקור": "חוזר-מדויק", "model": "claude-fable-5-2"}) == rj.CORRECTION_TRACK
    assert rj.track_of({"model": "lora:x", "compute_type": "int8_float16"}) == rj.ENGINE_TRACK
    assert rj.track_of(None) == rj.ENGINE_TRACK


def test_record_holder_follows_the_same_rule_as_the_dashboard():
    pool = [{"correct": 43305, "words": 50169}, {"correct": 43404, "words": 50169}]   # +99, בתוך הרעש
    assert rj.record_holder(pool)["correct"] == 43305
    assert rj.record_holder([]) is None


def test_exit_code_only_for_a_real_drop():
    assert rj.exit_code(rj.BELOW) == 1
    assert {rj.exit_code(v) for v in (rj.FIRST, rj.NEW_RECORD, rj.EQUAL, rj.WITHIN_NOISE)} == {0}


def test_paired_noise():
    assert rj.paired_noise([5]) == 0.0
    assert rj.paired_noise([10, 10, 10]) == 0.0
    assert rj.paired_noise([-20, 20, -20, 20]) > 40


def test_all_tools_agree_on_the_same_history():
    """אותה היסטוריה — אותה פסיקה בלוח המצב, בכלי השיעורים ובבודק הנסיגות."""
    import dashboard_data
    from lesson_benchmark import verdict_against_record
    assert dashboard_data.judge_against_record is rj.judge_against_record
    assert dashboard_data.noise_in_words is rj.noise_in_words
    best = {"correct": 47164, "label": "שיא", "stamp": "2026-12-03"}
    message, code = verdict_against_record(47182, 50169, best)
    assert code == 0 and "✓" not in message and "לא שיא חדש" in message and "בתוך הרעש" in message
    message, code = verdict_against_record(43839, 50169, {**best, "correct": 43305})
    assert "שיא חדש" in message
    message, code = verdict_against_record(46500, 50169, best)
    assert code == 1 and "נסיגה" in message


def test_record_and_compare_keeps_engine_and_correction_apart(tmp_path, monkeypatch, capsys):
    import lesson_benchmark
    import regression_check
    (tmp_path / "a.txt").write_text("אמר רבא", encoding="utf-8")
    benchmark = f"daf-yomi:הכול:{lesson_benchmark.reference_fingerprint(str(tmp_path), ['a'])}"
    journal = [{"label": "תיקון", "stamp": "2026-12-03", "topic": "torah-lesson", "benchmark": benchmark,
                "correct": 95, "words": 100, "fields": {"מקור": "חוזר-מדויק"}}]
    monkeypatch.setattr(regression_check, "read_journal", lambda: journal)
    monkeypatch.setattr(regression_check, "record_simple", lambda *a, **k: None)
    part = {"correct": 86, "words": 100, "percent": 86.0, "error_rate": 14.0, "lessons": 1, "speed": 1}
    summary = {"all": part, "groups": {}, "fields": {"model": "lora:x"}}
    code = lesson_benchmark.record_and_compare("מנוע", "daf-yomi", str(tmp_path), [{"lesson": "a", "set": "g"}], summary)
    out = capsys.readouterr().out
    assert code == 0 and "מדידה ראשונה במסלול" in out and "נסיגה" not in out


def test_missing_lessons():
    from lesson_benchmark import missing_lessons
    index = [{"lesson": "a"}, {"lesson": "b"}]
    assert missing_lessons(index, [{"lesson": "a"}]) == ["b"]
    assert missing_lessons(index, [{"lesson": "a"}, {"lesson": "b"}]) == []


def test_verdict_on_lessons_journal_keeps_one_line_per_lesson(tmp_path, monkeypatch):
    import regression_check
    path = tmp_path / "lessons.jsonl"
    path.write_text(json.dumps({"name": "א"}, ensure_ascii=False) + "\n" + "שורה שבורה\n"
                    + json.dumps({"name": "ב"}, ensure_ascii=False) + "\n", encoding="utf-8")
    monkeypatch.setattr(regression_check, "lessons_path", lambda: str(path))
    regression_check.set_last_lesson_verdict("נפסל")
    lines = io.open(path, encoding="utf-8").read().splitlines()
    assert len(lines) == 3 and lines[1] == "שורה שבורה"
    assert json.loads(lines[2]) == {"name": "ב", "verdict": "נפסל"}
    assert [row.get("name") for row in regression_check.read_lessons()] == ["א", "ב"]
