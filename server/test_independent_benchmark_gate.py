# -*- coding: utf-8 -*-
"""בדיקות למסלול הראיה החיצונית בשער האיכות, ולרישום מנוע בלי להחליף את המנוע שבשימוש."""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from training_routes import (  # noqa: E402
    _model_quality_gate, independent_benchmark_reasons, register_trained_model, resolve_trained_model,
)
from register_measured_model import build_evidence  # noqa: E402

# המספרים של אימון הלילה מ-01.12.2026
EVIDENCE = {
    "label_source": "portal-daf-yomi/portal-daf-yomi-whisper-dataset",
    "words": 50169, "correct_before": 40213, "correct_after": 42654,
    "train_recordings": 1232, "shared_recordings": 0,
    "general_words": 593, "general_correct_before": 436, "general_correct_after": 444,
}
# אימון על מאגר ציבורי: המדדים קיימים, תיעוד הכיתוב של האתר חסר
PROGRESS = {
    "wer_before": 29.77, "wer_after": 27.25, "cer_before": 13.3, "cer_after": 11.92,
    "eval_sample_count": 102, "eval_fingerprint": "abc",
    "quality_counts": None, "label_source_counts": None, "recording_groups": 0,
}


def test_a_public_dataset_engine_is_blocked_without_independent_evidence():
    passed, reasons = _model_quality_gate(PROGRESS)
    assert not passed and "training label provenance is missing" in reasons


def test_strong_independent_evidence_opens_the_gate():
    assert independent_benchmark_reasons(EVIDENCE) == []
    assert _model_quality_gate({**PROGRESS, "independent_benchmark": EVIDENCE}) == (True, [])


def test_an_improvement_inside_the_noise_does_not_open_the_gate():
    weak = {**EVIDENCE, "correct_after": 40300}             # 87 מילים מתוך 50,169 — בתוך הרעש
    assert "no improvement beyond noise on the benchmark" in independent_benchmark_reasons(weak)
    passed, reasons = _model_quality_gate({**PROGRESS, "independent_benchmark": weak})
    assert not passed and any("noise" in reason for reason in reasons)


def test_a_benchmark_that_was_part_of_training_does_not_count():
    leaked = {**EVIDENCE, "shared_recordings": 2}
    assert "benchmark recordings were part of the training data" in independent_benchmark_reasons(leaked)
    unchecked = {key: value for key, value in EVIDENCE.items() if key != "shared_recordings"}
    assert any("not checked" in reason for reason in independent_benchmark_reasons(unchecked))


def test_a_small_benchmark_does_not_count():
    small = {**EVIDENCE, "words": 1969, "correct_before": 1195, "correct_after": 1360}
    assert any("too small" in reason for reason in independent_benchmark_reasons(small))


def test_an_engine_that_broke_ordinary_speech_stays_blocked():
    broken = {**EVIDENCE, "general_correct_after": 380}
    assert "ordinary speech regressed" in independent_benchmark_reasons(broken)
    unmeasured = {key: value for key, value in EVIDENCE.items() if not key.startswith("general")}
    assert "ordinary speech was not measured" in independent_benchmark_reasons(unmeasured)


def test_a_small_drop_in_ordinary_speech_inside_the_noise_is_tolerated():
    assert independent_benchmark_reasons({**EVIDENCE, "general_correct_after": 430}) == []


def test_a_saved_passed_flag_is_ignored_and_the_numbers_decide():
    forged = {"passed": True, "ok": True}
    assert independent_benchmark_reasons(forged) != []
    assert not _model_quality_gate({**PROGRESS, "independent_benchmark": forged})[0]


def test_independent_evidence_does_not_excuse_a_holdout_regression():
    passed, reasons = _model_quality_gate({**PROGRESS, "wer_after": 31.0, "independent_benchmark": EVIDENCE})
    assert not passed and "holdout WER regressed" in reasons


def test_registering_adds_the_engine_with_its_name_and_it_then_loads():
    with tempfile.TemporaryDirectory() as root:
        ct2 = Path(root) / "ct2"
        ct2.mkdir()
        registry = Path(root) / "trained_models.json"
        registry.write_text(json.dumps([{"model_id": "lora:older", "ct2_path": str(ct2)}]), encoding="utf-8")
        with patch("training_routes.TRAINED_MODELS_FILE", registry):
            progress = {**PROGRESS, "independent_benchmark": EVIDENCE}
            assert register_trained_model("night", str(ct2), progress, label="מהיר + לשון הקודש") == "lora:night"
            saved = json.loads(registry.read_text(encoding="utf-8"))
            assert [item["model_id"] for item in saved] == ["lora:older", "lora:night"]
            assert saved[1]["label"] == "מהיר + לשון הקודש"
            assert os.path.samefile(resolve_trained_model("lora:night"), ct2)
            # רישום חוזר בלי שם שומר על השם הקודם ואינו מכפיל את השורה
            register_trained_model("night", str(ct2), progress)
            saved = json.loads(registry.read_text(encoding="utf-8"))
            assert len(saved) == 2 and saved[1]["label"] == "מהיר + לשון הקודש"


def test_a_registered_engine_without_valid_evidence_still_does_not_load():
    with tempfile.TemporaryDirectory() as root:
        ct2 = Path(root) / "ct2"
        ct2.mkdir()
        registry = Path(root) / "trained_models.json"
        with patch("training_routes.TRAINED_MODELS_FILE", registry):
            register_trained_model("night", str(ct2), PROGRESS)
            assert resolve_trained_model("lora:night") is None


# ── בניית הראיה מהמדידות השמורות ───────────────────────────────────────

def run(model, correct):
    return {"label": "x", "set": "daf-yomi", "fields": {"model": model},
            "all": {"words": 300, "correct": correct},
            "lessons": [{"lesson": "a", "score": {"words": 100}}, {"lesson": "b", "score": {"words": 200}}]}


def general(model, correct):
    return {"fields": {"model": model}, "words": 50, "correct": correct}


def evidence(**over):
    base = dict(model_id="lora:night", before=run("base", 200), after=run("lora:night", 240),
                general_before=general("base", 40), general_after=general("lora:night", 41),
                benchmark_ids={"1", "2"}, train_ids={"10", "11"}, eval_ids={"12"},
                label_source="public", today="2026-12-01")
    return build_evidence(**{**base, **over})


def test_evidence_is_taken_from_the_saved_measurements():
    built = evidence()
    assert built["correct_before"] == 200 and built["correct_after"] == 240 and built["words"] == 300
    assert built["shared_recordings"] == 0 and built["train_recordings"] == 2
    assert built["general_correct_before"] == 40 and built["general_correct_after"] == 41


def test_a_benchmark_lesson_found_in_the_training_or_holdout_data_is_counted():
    assert evidence(train_ids={"1", "10"})["shared_recordings"] == 1
    assert evidence(eval_ids={"2"})["shared_recordings"] == 1


def test_a_measurement_of_another_engine_is_refused_as_evidence():
    for wrong in (dict(after=run("lora:other", 240)), dict(general_after=general("base", 41)),
                  dict(before=run("lora:night", 200))):
        try:
            evidence(**wrong)
        except ValueError:
            continue
        raise AssertionError(f"ראיה של מנוע אחר התקבלה: {list(wrong)}")


def test_measurements_on_different_lessons_are_refused():
    shorter = run("base", 200)
    shorter["lessons"] = shorter["lessons"][:1]
    try:
        evidence(before=shorter)
    except ValueError:
        return
    raise AssertionError("מדידות על שיעורים שונים התקבלו כראיה")


# ── הנתיב שהאתר פונה אליו ───────────────────────────────────────────────

def test_adding_to_the_list_does_not_replace_the_engine_in_use():
    from flask import Flask
    from training_routes import register_training_routes
    with tempfile.TemporaryDirectory() as root:
        jobs = Path(root) / "jobs"
        ct2 = jobs / "night" / "ct2"
        ct2.mkdir(parents=True)
        (jobs / "night" / "progress.json").write_text(
            json.dumps({**PROGRESS, "independent_benchmark": EVIDENCE}), encoding="utf-8")
        registry, active = Path(root) / "trained_models.json", Path(root) / "active_model.json"
        with patch("training_routes.JOBS_DIR", jobs), patch("training_routes.TRAINED_MODELS_FILE", registry), \
                patch("training_routes.ACTIVE_MODEL_FILE", active):
            app = Flask(__name__)
            register_training_routes(app)
            client = app.test_client()
            answer = client.post("/training/set-active-model", json={
                "ct2_path": str(ct2), "job_id": "night", "register_only": True, "label": "מהיר + לשון הקודש"})
            assert answer.status_code == 200 and answer.get_json()["model_id"] == "lora:night"
            assert not active.exists()                       # המנוע שבשימוש לא הוחלף
            listed = client.get("/training/models").get_json()["models"]
            assert listed[0]["label"] == "מהיר + לשון הקודש" and listed[0]["quality_gate"] is True
            # בלי הדגל — ההתנהגות הקודמת: נרשם וגם נבחר
            client.post("/training/set-active-model", json={"ct2_path": str(ct2), "job_id": "night"})
            assert json.loads(active.read_text(encoding="utf-8"))["active"] == "lora:night"
