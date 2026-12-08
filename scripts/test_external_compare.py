# -*- coding: utf-8 -*-
"""בדיקות לכלי ההשוואה החיצונית: קריאת כל סוגי הקבצים, ספירה על מקרה קטן, ו"האם הכלי מסוגל להיכשל"."""
import io
import json
import os
import sys
import zipfile

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
import external_compare as ec  # noqa: E402
import regression_check as rc  # noqa: E402
from lesson_benchmark import score_words  # noqa: E402

TEXT_A = "שלום וברכה, מסכת ערכין דף כ"
TEXT_B = "במשנה למעלה חומר בערכין מבנדרים"


# ------------------------------------------------------------------ קריאת הקלט
def test_plain_text_keeps_content():
    out = ec.parse_input(TEXT_A + "\n" + TEXT_B)
    assert out["segments"] == [TEXT_A, TEXT_B] and out["format"] == "טקסט"


def test_plain_text_strips_leading_timestamps_only():
    out = ec.parse_input("[00:01:02] " + TEXT_A + "\n00:12 - " + TEXT_B + "\nדף 20 שורה 3")
    assert out["segments"] == [TEXT_A, TEXT_B, "דף 20 שורה 3"]


def test_srt():
    srt = f"1\n00:00:01,000 --> 00:00:03,500\n{TEXT_A}\n\n2\n00:00:03,500 --> 00:00:06,000\n<i>{TEXT_B}</i>\n"
    out = ec.parse_input(srt.encode("utf-8"), "x.srt")
    assert out["segments"] == [TEXT_A, TEXT_B] and out["format"] == "כתוביות"


def test_vtt_with_note_and_settings():
    vtt = (f"WEBVTT\nKind: captions\n\nNOTE הערה\nשורת הערה\n\n00:01.000 --> 00:03.000 align:start\n{TEXT_A}\n\n"
           f"cue-2\n00:00:03.000 --> 00:00:06.000\n{TEXT_B}\n")
    out = ec.parse_input(vtt.encode("utf-8"), "x.vtt")
    assert TEXT_A in out["text"] and TEXT_B in out["text"]
    assert "הערה" not in out["text"] and "-->" not in out["text"] and "WEBVTT" not in out["text"]


def test_pasted_srt_without_file_name():
    out = ec.parse_input(f"1\n00:00:01,000 --> 00:00:03,500\n{TEXT_A}\n")
    assert out["segments"] == [TEXT_A]


def test_json_our_export_format():
    out = ec.parse_input(json.dumps({"text": TEXT_A, "wordTimings": []}, ensure_ascii=False).encode("utf-8"), "a.json")
    assert out["text"] == TEXT_A


def test_json_segments_list_and_dict():
    segs = [{"start": 0, "end": 1, "text": TEXT_A}, {"start": 1, "end": 2, "text": TEXT_B}]
    assert ec.parse_input(json.dumps(segs, ensure_ascii=False), "s.json")["segments"] == [TEXT_A, TEXT_B]
    assert ec.parse_input(json.dumps({"segments": segs}, ensure_ascii=False))["segments"] == [TEXT_A, TEXT_B]


def test_bad_json_file_is_an_error_not_silent():
    with pytest.raises(ValueError):
        ec.parse_input(b'{"foo": 1}', "x.json")


def _docx(paragraphs):
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f'<w:p><w:r><w:t xml:space="preserve">{p}</w:t></w:r></w:p>' for p in paragraphs)
    xml = f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{ns}"><w:body>{body}</w:body></w:document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def test_docx():
    out = ec.parse_input(_docx([TEXT_A, "", TEXT_B]), "x.docx")
    assert out["segments"] == [TEXT_A, TEXT_B] and out["format"] == "מסמך וורד"


def test_utf16_and_bom_text_files():
    assert ec.parse_input(("﻿" + TEXT_A).encode("utf-8"), "a.txt")["text"] == TEXT_A
    assert ec.parse_input(TEXT_A.encode("utf-16"), "a.txt")["text"] == TEXT_A


# ------------------------------------------------------------------ ספירה
def test_display_words_align_with_normalise():
    for t in ("שלום, עולם! ספר ויקרא פרק כ\"ה", "הַמֶּלֶךְ בָּא — 12:30", "abc ךםןףץ"):
        assert len(ec.display_words(t)) == len(rc.normalise(t))


def test_tiny_synthetic_score_uses_the_project_scorer():
    ref = rc.normalise("אמר רבי יוחנן הלכה כרבי מאיר")
    perfect = score_words(ref, rc.normalise("אָמַר רַבִּי יוֹחָנָן: הלכה כרבי מאיר."))
    assert perfect["correct"] == 6 and perfect["words"] == 6         # ניקוד ופיסוק אינם טעות
    one_wrong = score_words(ref, rc.normalise("אמר רבי יוחנן הלכה כרבי יהודה"))
    assert one_wrong["correct"] == 5


def test_key_of_matches_listen_page():
    assert ec.key_of("עֶרְכִּין, דף כ'.") == "ערכין דף כ"
    assert ec.key_of("  א   ב ") == "א ב"


def test_decided_mid_strips_context_like_the_page():
    spot = {"variants": [{"text": "לשוות", "who": ["x"]}]}
    ref = {"before": "אי אפשר", "mid": "לשוות", "after": "את שוויו"}
    assert ec.decided_mid(spot, "אי אפשר לשום את שוויו", ref) == "לשום"
    assert ec.decided_mid(spot, "לשוות", ref) == "לשוות"
    assert ec.decided_mid(spot, "unclear", ref) is None
    assert ec.decided_mid(spot, "משהו אחר לגמרי", ref) is None          # שינה גם את ההקשר — לא נספר


def test_examples_find_both_directions():
    ref = rc.normalise("א ב ג ד ה ו ז ח ט י")
    ext = rc.normalise("א ב ג ד ה ו ז ח ט שגוי")
    ours = rc.normalise("א שגוי ג ד ה ו ז ח ט י")
    ex = ec.word_examples(ref, ext, ours)
    assert [p["truth"] for p in ex["they_right"]] == ["ב"]
    assert [p["truth"] for p in ex["we_right"]] == ["י"]
    assert ex["they_right"][0]["ours"] == "שגוי"


# ------------------------------------------------------------------ על נתוני המבחן האמיתיים (מדלג אם אינם)
THREE_MIN = os.path.join(ec.BP, "daf-yomi-unseen", "runs", "שרת-מהיר", "unseen_166834.json")


@pytest.mark.skipif(not os.path.exists(THREE_MIN), reason="אין את נתוני המבחן במחשב הזה")
def test_our_own_output_scores_exactly_as_stored_and_a_broken_copy_scores_lower():
    stored = json.load(io.open(THREE_MIN, encoding="utf-8"))
    same = ec.score("gemara-3min", "unseen_166834", stored["text"], "בדיקה")
    assert (same["correct"], same["words"]) == (stored["score"]["correct"], stored["score"]["words"])
    words = stored["text"].split()
    broken = " ".join(w if i % 4 else "שגוי" for i, w in enumerate(words))        # כל מילה רביעית מוחלפת
    worse = ec.score("gemara-3min", "unseen_166834", broken, "בדיקה")
    assert worse["correct"] < same["correct"] - 50                                   # הכלי מסוגל להיכשל
    assert worse["verdict"]["verdict"] == "מתחת לשיא"


@pytest.mark.skipif(not os.path.exists(os.path.join(ec.BP, "server-checks", "יוב-פרו.json")), reason="אין נתונים")
def test_thirty_clips_one_line_per_clip_matches_per_clip_scoring():
    run = json.load(io.open(os.path.join(ec.BP, "server-checks", "יוב-פרו.json"), encoding="utf-8"))
    res = ec.score("plain-30", "all", "\n".join(c["text"] for c in run["clips"]), "בדיקה")
    assert res["split"] is True and res["correct"] == sum(c["correct"] for c in run["clips"]) and res["words"] == 593


def test_unknown_item_is_rejected():
    with pytest.raises(KeyError):
        ec.resolve_item("daf-yomi", "../../etc")
    with pytest.raises(KeyError):
        ec.resolve_item("nope", "x")


@pytest.mark.skipif(not os.path.exists(THREE_MIN), reason="אין את נתוני המבחן במחשב הזה")
def test_save_writes_history_and_a_hebrew_lesson(tmp_path, monkeypatch):
    """שמירה לתיקייה זמנית, ורישום הלקח נתפס כאן — היומן האמיתי לא נוגע."""
    logged = {}
    monkeypatch.setattr(ec, "STORE", str(tmp_path))
    monkeypatch.setattr(ec.rc, "add_lesson", lambda label, fields, result: logged.update(label=label, **fields))
    monkeypatch.setattr(ec.rc, "set_last_lesson_verdict", lambda v: logged.update(verdict=v))
    text = json.load(io.open(THREE_MIN, encoding="utf-8"))["text"]
    res = ec.score("gemara-3min", "unseen_166834", text, "שירות לבדיקה", True)
    path = ec.save("gemara-3min", "unseen_166834", text, "שירות לבדיקה", True, res, "טקסט")
    saved = json.load(io.open(path, encoding="utf-8"))
    assert saved["overlap"] is True and saved["text"] == text and saved["result"]["correct"] == res["correct"]
    assert os.path.dirname(path) == os.path.join(str(tmp_path), "gemara-3min", "unseen_166834")
    assert logged["verdict"] == "לא הוכרע" and "שירות לבדיקה" in logged["label"] and "מתוך 409" in logged["outcome"]
    assert "בסיכון לחפיפה" in logged["lesson"]
    again = ec.score("gemara-3min", "unseen_166834", text, "שני", False)       # הגשה קודמת מופיעה בטבלה
    assert any(r["kind"] == "external-submitted" for r in again["engines"])
