# -*- coding: utf-8 -*-
"""בדיקות לשני השלבים של מעבדת ההנחיות (ניסוי ואישור) — בלי שום פנייה בתשלום ובלי לכתוב לתיקיות האמיתיות."""
from __future__ import annotations

import io
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in (os.path.join(HERE, "scripts"), os.path.join(HERE, "scripts", "lab")):
    if p not in sys.path:
        sys.path.insert(0, p)

import external_compare as ec  # noqa: E402
import prompt_api  # noqa: E402
import prompt_lab as lab  # noqa: E402
import record_judge as rj  # noqa: E402

# בדיקת שילוב: מספרים מדויקים מול שיעור אמיתי, שיש רק במחשב (בגיטהאב אין benchmark_private)
needs_gemara = pytest.mark.skipif(
    not os.path.exists(os.path.join(HERE, "benchmark_private", "daf-yomi-unseen", "unseen_166834.txt")),
    reason="אין את שיעורי הגמרא (3 דקות) במחשב הזה")


@pytest.fixture
def temp_lab(tmp_path, monkeypatch):
    monkeypatch.setattr(lab, "LAB", str(tmp_path))
    monkeypatch.setattr(lab, "LEDGER", str(tmp_path / "ledger.json"))
    monkeypatch.setattr(lab, "CONFIRM", str(tmp_path / "confirm"))
    monkeypatch.setattr(lab, "STAGES", str(tmp_path / "stages.jsonl"))
    monkeypatch.setattr(ec, "CONFIRM_DIR", str(tmp_path / "confirm"))
    return tmp_path


def test_status_rules():
    B, N, W = rj.BELOW, rj.NEW_RECORD, rj.WITHIN_NOISE
    assert lab.version_status([], [], False)["status"] == "לא נבדק"
    assert lab.version_status([B, B], [], False)["status"] == "נפסל"
    assert lab.version_status([B, W], [], False)["status"] == "עבר ניסוי"
    assert lab.version_status([N], [W], False)["status"] == "עבר אישור"
    assert lab.version_status([N], [B], False)["status"] == "נפסל"
    assert lab.version_status([N], [W], True)["status"] == "נפסל"           # סימון ידני גובר
    assert lab.version_status([], [W], False)["status"] == "לא נבדק"        # אישור בלי ניסוי — עוד לא עבר


@needs_gemara
def test_confirmation_run_with_fake_poster(temp_lab):
    calls = []

    def poster(text, prompt, model):
        calls.append((len(text.split()), prompt[:10], model))
        return {"text": text, "dollars": 0.0, "model": model}                 # "תיקון" שלא משנה כלום

    bases = lab.confirm_bases("gemara-3min", "unseen_166834")
    base = next(b for b in bases["bases"] if b["name"] == "שרת-מהיר")
    assert (base["correct"], base["words"]) == (356, 409)
    r = lab.run_confirmation("הנחיה לבדיקה", "gemara-3min", "unseen_166834", "שרת-מהיר", label="בדיקה",
                             poster=poster, check_spend=False, register=False)
    assert calls and r["score"]["correct"] == 356 and r["score"]["words"] == 409
    j = r["judgement"]
    rec = bases["correction_record"]
    if rec:                                                                    # נשפט מול השיא של התיקון בהקלטה
        assert j["against"] == rec["name"] and j["delta"] == 356 - rec["correct"]
    assert os.path.exists(os.path.join(r["folder"], "output.txt"))
    assert r["folder"].startswith(str(temp_lab))
    ledger = json.load(io.open(lab.LEDGER, encoding="utf-8"))
    assert ledger["entries"][-1]["label"] == "בדיקה (אישור)"
    # הגרסה מופיעה עם הרצת האישור, ואותה ספירה נכנסת ללוח של ההקלטה
    v = next(x for x in lab.versions([]) if x["version"] == lab.prompt_sha("הנחיה לבדיקה"))
    assert v["confirm"][0]["percent"] == r["score"]["percent"]
    board = ec.board("gemara-3min", "unseen_166834")
    assert any(x["name"].startswith("מעבדת ההנחיות: ") and x["correct"] == 356 for x in board["rows"])


def test_start_run_confirm_respects_spend_guard(temp_lab, monkeypatch):
    # מה שנבדק כאן הוא שומר ההוצאות, ולא הנתונים: תמלול בסיס מדומה, כדי שהבדיקה תרוץ גם בלי נתוני המבחן
    monkeypatch.setattr(lab, "confirm_bases", lambda set_id, item_id: {
        "bases": [{"name": "שרת-מהיר", "text_words": 409, "correct": 356, "words": 409}], "correction_record": None})
    monkeypatch.setattr(lab, "confirm_cost", lambda base_words: 0.10)     # 4.99 שכבר הוצאו + 0.10 > תקרה של 5
    io.open(lab.LEDGER, "w", encoding="utf-8").write(json.dumps({"entries": [
        {"date": lab._today(), "dollars": 4.99, "label": "x", "folder": "x"}]}))
    launched = []
    body = {"stage": "confirm", "target": {"set": "gemara-3min", "item": "unseen_166834", "base": "שרת-מהיר"},
            "additions": "משהו", "label": "ב"}
    code, payload = prompt_api.start_run(body, launch=lambda *a: launched.append(a))
    assert code == 402 and not launched and "תקרה" in payload["error"]
    code, payload = prompt_api.start_run({**body, "target": {"set": "zilberman", "item": "lesson", "base": "x"}},
                                         launch=lambda *a: launched.append(a))
    assert code == 400 and not launched


def test_mark_rejected(temp_lab):
    with pytest.raises(ValueError):
        lab.mark_stage("not-a-version", "נפסל")
    with pytest.raises(ValueError):
        lab.mark_stage("0123456789ab", "עבר אישור")
    row = lab.mark_stage("0123456789ab", "נפסל", "סיבה")
    assert row["manual"] and lab.read_stages()[-1]["version"] == "0123456789ab"
