# -*- coding: utf-8 -*-
"""בדיקות לכלי שבונה את מסמך המיפוי של מסך העורך."""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from editor_map_report import build, cell, drop_overlap, read_parts, sort_clusters  # noqa: E402


def row(label, file="src/a.tsx", line=10, system="העורך הרגיל", **extra):
    return {"label": label, "what": "עושה משהו", "kind": "כפתור", "system": system, "file": file, "line": line,
            "handler": "handle", "calls": ["setText"], "effect": "משנה את הטקסט", "shown_when": "תמיד", **extra}


def test_a_function_two_readers_both_saw_is_counted_once():
    rows = drop_overlap([row("שמור", line=100), row("שמור", line=101), row("ייצוא", line=100)])
    assert [r["label"] for r in rows] == ["שמור", "ייצוא"]


def test_the_same_label_in_two_real_places_is_kept_twice():
    # זו כפילות אמיתית שהמסמך צריך להראות, לא רישום כפול שצריך להעלים
    rows = drop_overlap([row("שמור", line=100), row("שמור", line=900), row("שמור", file="src/b.tsx", line=100)])
    assert len(rows) == 3


def test_parts_are_read_and_a_broken_file_is_reported_not_swallowed(tmp_path):
    json.dump([row("א"), {"what": "בלי כיתוב"}], io.open(tmp_path / "one.json", "w", encoding="utf-8"), ensure_ascii=False)
    json.dump({"functions": [row("ב")]}, io.open(tmp_path / "two.json", "w", encoding="utf-8"), ensure_ascii=False)
    io.open(tmp_path / "bad.json", "w", encoding="utf-8").write("{ לא תקין")
    io.open(tmp_path / "_ignored.json", "w", encoding="utf-8").write("[]")
    rows, broken = read_parts(str(tmp_path))
    assert sorted(r["label"] for r in rows) == ["א", "ב"]          # רשומה בלי כיתוב אינה פונקציה
    assert broken == ["bad.json"]
    assert {r["part"] for r in rows} == {"one", "two"}


def test_a_cell_cannot_break_the_table():
    assert cell("שורה\nשנייה | עם קו") == "שורה שנייה / עם קו"
    assert cell(["setText", "addVersion"]) == "setText, addVersion"
    assert cell(None) == ""


def test_the_dangerous_duplicates_come_first():
    clusters = [{"name": "ג", "verdict": "זהה לגמרי", "risk": "נמוך"},
                {"name": "ב", "verdict": "שונה בהתנהגות", "risk": "בינוני"},
                {"name": "א", "verdict": "שונה בהתנהגות", "risk": "גבוה"},
                {"name": "ד", "verdict": "אותה מטרה, מימוש שונה", "risk": "גבוה"}]
    assert [c["name"] for c in sort_clusters(clusters)] == ["א", "ב", "ד", "ג"]


def test_the_document_counts_come_from_the_data_and_missing_parts_are_stated():
    rows = [row("שמור"), row("ייצוא", line=20), row("נגן", system="נגן ושמע", line=30)]
    clusters = [{"name": "שמירה", "verdict": "שונה בהתנהגות", "risk": "גבוה", "explanation": "שני מימושים",
                 "differences": ["אחד שומר לענן"], "keep": "הראשון", "risk_reason": "גרסאות",
                 "members": [{"label": "שמור", "where": "a.tsx:10", "system": "העורך הרגיל", "handler": "save"}]},
                {"name": "דומה בשם", "verdict": "לא כפילות", "risk": "נמוך", "explanation": "דברים שונים", "members": []}]
    text = build(rows, clusters, ["bad.json"], ["TextEditor-2"])
    assert "**3 פונקציות**" in text
    assert "**1 קבוצות של כפילויות אמיתיות** (מתוך 2 שנבדקו" in text
    assert "bad.json, TextEditor-2" in text                       # חלק שחסר נאמר במפורש
    assert "| העורך הרגיל | 2 |" in text and "| נגן ושמע | 1 |" in text
    assert text.index("### 1. שמירה") < text.index("## נראו כמו כפילות") < text.index("## המלאי המלא")
    assert "אחד שומר לענן" in text
