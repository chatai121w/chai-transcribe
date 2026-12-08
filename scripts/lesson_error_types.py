#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""סוגי השגיאות בתמלולי שיעורים שכבר שמורים: כמה הן כתיב, וכמה הן טעויות שמיעה.

למה זה קיים, ומה ההבדל מהכלים הקיימים
--------------------------------------
- הסרגל הרגיל סופר כל הבדל כשגיאה, גם "קרבן" מול "קורבן", שבה המנוע שמע נכון.
- הסרגל המקל (lenient_ruler.py) מתעלם מ-ו' ו-י', אבל נותן מספר אחד, ומאחד גם "אמר" עם "אומר".
- error_breakdown.py (מאוקטובר) מפרק לחמש קבוצות, אבל רק בעברית רגילה. הוא מריץ את המנוע בעצמו,
  ולכן רץ רק במחשב עם כרטיס מסך.
- הכלי הזה עובד על מדידות שיעורים שכבר שמורות, בלי מנוע ובלי תמלול מחדש. הוא מוסיף את הסוגים
  שחשובים בשיעורי גמרא: ראשי תיבות ומספרים, הדבקה ופיצול, אות אשכנזית ותחילית.
- לזיהוי כתיב הוא משתמש ברשימה סגורה של 9,626 זוגות מהתלמוד (talmud_spelling.py), ולא בכלל.
  עד 08.12.2026 הוא השתמש בכלל המשותף hebrew_spelling.same_word. בבדיקה על כל התלמוד, 39 מתוך 50
  המיזוגים הנפוצים של same_word שאינם ברשימה הם מילים שונות (חכמים/וחכמים, עשה/עושה, דרבי/דרב),
  ולכן הוא היה מסתיר טעויות שמיעה כ"כתיב".

מה הוא לא עושה
--------------
- **לא משנה שום תמלול.** הוא רק סופר. המחקר על ערבית (NADI 2026) מצא שהמרת הפלט לכתיב אחיד
  הורידה עד 1.4 נקודות.
- **לא מחליף את הסרגל הרגיל.** הרגיל נשאר הקובע, עם השיאים שלו.
- **"הסרגל ההוגן"** (נכון + כתיב) הוא מדד שלישי, עם שיא משלו. הוא לא מושווה לעולם למספר בסרגל אחר.
- **הרשימה לא נבנתה מתוך המבחן,** אלא מהתלמוד המנוקד של דיקטה, שאינו קשור לשיעורים. רשימה שנבנית
  מתוך המבחן הייתה מתאימה את עצמה אליו.

מגבלות ידועות
-------------
- **הסיווג הולך לפי אותו יישור של הסרגל הרגיל,** ולכן מספר המילים הנכונות זהה לו בדיוק. כששני
  יישורים עולים אותו דבר, הסרגל לפעמים מזווג "מילה חסרה" ו"מילה מיותרת" כהחלפה, והכלי יסווג
  אותה כ"החלפה אחרת". הסך הכולל נכון; החלוקה בין הסוגים היא קירוב.
- **הרשימה שמרנית:** היא מכסה כמחצית מהבדלי הכתיב בתלמוד. הבדל שאינו ברשימה נספר כשמיעה, ולכן
  הסרגל ההוגן הוא חסם תחתון. כך הוא לא מחמיא לעצמו.
- **same_word לא שונה,** כי טביעת האצבע של המדידות כוללת אותו. הוא עדיין מאחד אליעזר/אלעזר.

שימוש
-----
    python scripts/lesson_error_types.py --run <תיקיית מדידה> --set <תיקיית המבחן>
    python scripts/lesson_error_types.py --run ... --set ... --json פירוק.json --examples 20
    python scripts/lesson_error_types.py --run ... --set ... --source <תיקיית נוסח הדפים>

התיקיות באותו מבנה שלוח המצב קורא: בתיקיית המבחן index.json ו-<שיעור>.txt,
ובתיקיית המדידה <שיעור>.json עם השדה text.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

from rapidfuzz.distance import Levenshtein

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from talmud_spelling import same_spelling  # noqa: E402  רשימה סגורה של זוגות כתיב מהתלמוד

# ─── הסוגים, לפי הסדר שבו הם נבדקים ──────────────────────────────────────────
MATRES = "matres"                 # מלא מול חסר
ABBREVIATION = "abbreviation"     # ראשי תיבות ומספרים
JOINING = "joining"               # הדבקה או פיצול של מילים
ASHKENAZI = "ashkenazi"           # אות שמתחלפת בהגייה אשכנזית
PREFIX = "prefix"                 # תחילית (ו, ה, ב, ל, מ, ש, כ) חסרה או מיותרת
OTHER = "other"                   # כל החלפה אחרת: שמיעה
MISSING = "missing"               # מילה שנאמרה ולא נכתבה
EXTRA = "extra"                   # מילה שנכתבה ולא נאמרה (לא נספרת במילים הנכונות)

LABELS = {
    MATRES: "מלא מול חסר",
    ABBREVIATION: "ראשי תיבות ומספרים",
    JOINING: "הדבקה או פיצול",
    ASHKENAZI: "אות אשכנזית",
    PREFIX: "תחילית",
    OTHER: "החלפה אחרת",
    MISSING: "מילה חסרה",
    EXTRA: "מילה מיותרת",
}

#: הסוגים שבהם המנוע שמע נכון, והשוני הוא רק בכתיב. רק הם נכנסים ל"סרגל ההוגן".
SPELLING_KINDS = (MATRES, ABBREVIATION, JOINING)

PREFIX_LETTERS = "והבלמשכ"

#: אותיות שמתחלפות בהגייה אשכנזית, בקבוצות. כל קבוצה מתקפלת לאות אחת.
#: ת רפויה = s (ס, וגם ת/ט), ח/כ/ק, א/ע (שתיהן לא נשמעות).
_ASHKENAZI_GROUPS = ("תסט", "כחק", "אע")
_ASHKENAZI_FOLD = {letter: group[0] for group in _ASHKENAZI_GROUPS for letter in group}

_GEMATRIA = {"א": 1, "ב": 2, "ג": 3, "ד": 4, "ה": 5, "ו": 6, "ז": 7, "ח": 8, "ט": 9, "י": 10,
             "כ": 20, "ל": 30, "מ": 40, "נ": 50, "ס": 60, "ע": 70, "פ": 80, "צ": 90, "ק": 100,
             "ר": 200, "ש": 300, "ת": 400}


def _ashkenazi_fold(word: str) -> str:
    """כל אות בקבוצה אשכנזית הופכת לאות הראשונה בקבוצה. ו' ו-י' לא נוגעים:
    "הוא" מול "היא" אינה החלפת אות, והיא נשארת טעות שמיעה."""
    return "".join(_ASHKENAZI_FOLD.get(letter, letter) for letter in word)


def _number_value(word: str) -> int | None:
    """הערך המספרי: ספרות, או גימטריה של עד ארבע אותיות. None אם זו לא מספר."""
    if word.isdigit():
        return int(word)
    if 1 <= len(word) <= 4 and all(letter in _GEMATRIA for letter in word):
        return sum(_GEMATRIA[letter] for letter in word)
    return None


def classify(reference: str, hypothesis: str) -> str:
    """הסוג של החלפה אחת: מילה שנאמרה (reference) ומה שנכתב במקומה (hypothesis)."""
    if reference == hypothesis:
        raise ValueError("זו לא שגיאה: המילים זהות")
    # מלא מול חסר: רק זוג מהרשימה הסגורה (דוחה אמר/אומר, חכמים/וחכמים, אליעזר/אלעזר)
    if same_spelling(reference, hypothesis):
        return MATRES
    # מספר: ספרות מול גימטריה ("33" מול "לג"). אחד הצדדים חייב להיות ספרות,
    # אחרת כל שתי מילים קצרות עם אותו ערך היו נחשבות מספר.
    if reference.isdigit() != hypothesis.isdigit():
        value_r, value_h = _number_value(reference), _number_value(hypothesis)
        if value_r is not None and value_r == value_h:
            return ABBREVIATION
    # ראשי תיבות: אחרי הנרמול "ע"ב" הוא "ע" ו-"ב". אות אחת שהיא האות הראשונה של מילה ארוכה.
    short, long_ = sorted((reference, hypothesis), key=len)
    if len(short) == 1 and len(long_) >= 3 and long_[0] == short:
        return ABBREVIATION
    # תחילית: אותה מילה עם או בלי אות אחת בהתחלה
    for a, b in ((reference, hypothesis), (hypothesis, reference)):
        if len(a) == len(b) + 1 and a[0] in PREFIX_LETTERS and a[1:] == b and len(b) >= 2:
            return PREFIX
    # אות אשכנזית: זהות אחרי איחוד ת/ס/ט, כ/ח/ק, א/ע, באורך זהה
    if len(reference) >= 3 and _ashkenazi_fold(reference) == _ashkenazi_fold(hypothesis):
        return ASHKENAZI
    return OTHER


def _region(reference: list[str], hypothesis: list[str], add, start: int = 0) -> None:
    """אזור שבו המילים לא תואמות. מזווג מילה מול מילה, ומזהה הדבקה ופיצול.

    add(סוג, מילה שנאמרה, מה שנכתב, מקום מילת הייחוס או None למילה מיותרת).
    """
    i = j = 0
    while i < len(reference) and j < len(hypothesis):
        r, h = reference[i], hypothesis[j]
        if j + 1 < len(hypothesis) and r == h + hypothesis[j + 1]:             # מילה אחת נכתבה כשתיים
            add(JOINING, r, h + " " + hypothesis[j + 1], start + i)
            i, j = i + 1, j + 2
        elif i + 1 < len(reference) and r + reference[i + 1] == h:            # שתי מילים נכתבו כאחת
            add(JOINING, r, h, start + i)
            add(JOINING, reference[i + 1], h, start + i + 1)
            i, j = i + 2, j + 1
        else:
            add(classify(r, h), r, h, start + i)
            i, j = i + 1, j + 1
    for offset, r in enumerate(reference[i:]):
        add(MISSING, r, "", start + i + offset)
    for h in hypothesis[j:]:
        add(EXTRA, "", h, None)


CORRECT = "correct"


def word_kinds(reference: list[str], hypothesis: list[str]) -> tuple[list[str], list]:
    """לכל מילה שנאמרה: "correct" או סוג השגיאה שלה. בנוסף: רשימת (סוג, נאמר, נכתב) לכל שגיאה.

    אותו יישור מילה מול מילה כמו הסרגל הרגיל (score_words), ולכן מספר הנכונות זהה לו.
    """
    kinds: list[str] = [CORRECT] * len(reference)
    events: list = []

    def add(kind, r, h, position):
        events.append((kind, r, h))
        if position is not None:
            kinds[position] = kind

    pending_r, pending_h, pending_start = [], [], 0
    for tag, r0, r1, h0, h1 in Levenshtein.opcodes(reference, hypothesis):
        if tag == "equal":
            if pending_r or pending_h:
                _region(pending_r, pending_h, add, pending_start)
                pending_r, pending_h = [], []
        else:
            if not pending_r and not pending_h:
                pending_start = r0
            pending_r += reference[r0:r1]
            pending_h += hypothesis[h0:h1]
    if pending_r or pending_h:
        _region(pending_r, pending_h, add, pending_start)
    return kinds, events


def breakdown(reference: list[str], hypothesis: list[str], examples: int = 10) -> dict:
    """פירוק השגיאות של תמלול אחד, על אותו יישור מילה מול מילה כמו הסרגל הרגיל.

    הקלט כבר מנורמל למילים (regression_check.normalise).
    """
    counts = {kind: 0 for kind in LABELS}
    samples = {kind: [] for kind in LABELS}
    kinds, events = word_kinds(reference, hypothesis)
    for kind, r, h in events:
        counts[kind] += 1
        if len(samples[kind]) < examples:
            samples[kind].append([r, h])
    correct = kinds.count(CORRECT)
    words = len(reference)
    spelling = sum(counts[kind] for kind in SPELLING_KINDS)
    return {
        "words": words,
        "correct": correct,
        "spelling": spelling,
        "fair_correct": correct + spelling,
        "counts": counts,
        "examples": samples,
    }


# ─── ציטוט מול הסבר ─────────────────────────────────────────────────────────
# ─── מילים חסרות: חורים או מילים בודדות, ומאיפה הן נעלמו ───────────────────────
# נוסף 08.12.2026: במחשב נמצא ש-31.5% מהשגיאות שנשארו בשיא (מנוע + תיקון) הן מילים חסרות.
# שתי שאלות קובעות מה עושים איתן:
# 1. האם הן באות ברצפים ארוכים (חור: המנוע דילג על קטע, ואז עוזרים הגלאי וההשלמה של
#    speech_holes.py), או בודדות (מילה קצרה שנבלעה, ואז עוזרים פענוח או עד נוסף)?
# 2. האם המנוע איבד אותן, או שהתיקון מחק מילה שהמנוע כתב נכון?
MISSING_RUN_BUCKETS = ((1, 1), (2, 3), (4, 10), (11, None))


def _bucket_name(low: int, high: int | None) -> str:
    return f"{low}" if high == low else (f"{low}+" if high is None else f"{low}-{high}")


def missing_profile(reference: list[str], kinds: list[str], top: int = 20) -> dict:
    """רצפים של מילים חסרות לפי אורך, והמילים שחסרות הכי הרבה פעמים."""
    runs: list[int] = []
    length = 0
    for kind in kinds + [CORRECT]:
        if kind == MISSING:
            length += 1
        elif length:
            runs.append(length)
            length = 0
    buckets = {}
    for low, high in MISSING_RUN_BUCKETS:
        inside = [run for run in runs if run >= low and (high is None or run <= high)]
        buckets[_bucket_name(low, high)] = {"runs": len(inside), "words": sum(inside)}
    frequent: dict[str, int] = {}
    for word, kind in zip(reference, kinds):
        if kind == MISSING:
            frequent[word] = frequent.get(word, 0) + 1
    ranked = sorted(frequent.items(), key=lambda item: (-item[1], item[0]))[:top]
    return {"missing": sum(runs), "runs": buckets, "words": [[word, count] for word, count in ranked]}


ORIGINS = ("engine_missing", "engine_wrong", "removed_by_correction", "restored_by_correction")


def missing_origin(reference: list[str], engine: list[str], final: list[str]) -> dict:
    """לכל מילה שחסרה בתמלול הסופי: האם המנוע כבר איבד אותה, או שהתיקון מחק אותה.

    engine_missing: חסרה כבר אצל המנוע. engine_wrong: המנוע כתב משהו אחר, והתיקון מחק.
    removed_by_correction: המנוע כתב אותה נכון, והתיקון מחק. restored_by_correction: חסרה אצל
    המנוע, והתיקון החזיר אותה נכון (לא נספרת בחסרות, אבל מראה מה התיקון כן מצליח).
    """
    engine_kinds, _ = word_kinds(reference, engine)
    final_kinds, _ = word_kinds(reference, final)
    out = {origin: 0 for origin in ORIGINS}
    removed: list[str] = []
    for word, before, after in zip(reference, engine_kinds, final_kinds):
        if after == MISSING:
            if before == MISSING:
                out["engine_missing"] += 1
            elif before == CORRECT:
                out["removed_by_correction"] += 1
                removed.append(word)
            else:
                out["engine_wrong"] += 1
        elif after == CORRECT and before == MISSING:
            out["restored_by_correction"] += 1
    out["removed_examples"] = removed[:20]
    return out


QUOTE_NGRAM = 5     # רצף של 5 מילים זהות לנוסח הדף נחשב ציטוט (כמו בפרויקט GIRSA ובמנגנון של ספריא)


def quote_positions(reference: list[str], source: list[str], n: int = QUOTE_NGRAM) -> list[bool]:
    """אילו מילים בטקסט הנכון הן חלק מציטוט: רצף של n מילים לפחות שמופיע גם בנוסח הדף."""
    grams = {tuple(source[k:k + n]) for k in range(len(source) - n + 1)}
    inside = [False] * len(reference)
    for k in range(len(reference) - n + 1):
        if tuple(reference[k:k + n]) in grams:
            for m in range(k, k + n):
                inside[m] = True
    return inside


def zones(reference: list[str], hypothesis: list[str], source: list[str]) -> dict:
    """דיוק בנפרד בציטוטים מהדף ובהסבר: איפה המנוע טועה יותר."""
    kinds, _ = word_kinds(reference, hypothesis)
    inside = quote_positions(reference, source)
    out = {}
    for zone, flag in (("quote", True), ("explanation", False)):
        picked = [kind for kind, here in zip(kinds, inside) if here == flag]
        out[zone] = {
            "words": len(picked),
            "correct": picked.count(CORRECT),
            "spelling": sum(picked.count(kind) for kind in SPELLING_KINDS),
            "ashkenazi": picked.count(ASHKENAZI),
        }
    return out


def merge(results: list[dict], examples: int = 10) -> dict:
    """סיכום של כמה שיעורים."""
    total = {"words": 0, "correct": 0, "spelling": 0, "fair_correct": 0,
             "counts": {kind: 0 for kind in LABELS}, "examples": {kind: [] for kind in LABELS}}
    for result in results:
        for key in ("words", "correct", "spelling", "fair_correct"):
            total[key] += result[key]
        for kind in LABELS:
            total["counts"][kind] += result["counts"][kind]
            room = examples - len(total["examples"][kind])
            total["examples"][kind] += result["examples"][kind][:max(0, room)]
    return total


def report(result: dict) -> str:
    """הדוח לקריאה: אחוזי הצלחה (גבוה = טוב), והשגיאות לפי סוג."""
    words = result["words"] or 1
    errors = words - result["correct"]
    lines = [
        f"מילים: {result['words']:,}",
        f"הסרגל הרגיל (הקובע): {100 * result['correct'] / words:.2f}%  ({result['correct']:,} נכונות)",
        f"הסרגל ההוגן (נכון + כתיב בלבד): {100 * result['fair_correct'] / words:.2f}%",
        f"שגיאות במילים שנאמרו: {errors:,}, מהן כתיב בלבד {result['spelling']:,}"
        f" ({100 * result['spelling'] / max(errors, 1):.1f}%)",
        "",
        "לפי סוג:",
    ]
    for kind, label in LABELS.items():
        count = result["counts"][kind]
        share = "" if kind == EXTRA else f" ({100 * count / max(errors, 1):.1f}% מהשגיאות)"
        hearing = "כתיב" if kind in SPELLING_KINDS else ("לא נספר" if kind == EXTRA else "שמיעה")
        lines.append(f"  {label:<22} {count:>6,}{share}  [{hearing}]")
        for r, h in result["examples"][kind][:5]:
            lines.append(f"      נאמר: {r or '—'}  ·  נכתב: {h or '—'}")
    if result.get("zones"):
        lines += ["", "ציטוט מהדף מול הסבר (רצף של 5 מילים זהות לנוסח = ציטוט):"]
        labels = {"quote": "ציטוט מהדף", "explanation": "הסבר"}
        for zone, values in result["zones"].items():
            n = values["words"] or 1
            lines.append(f"  {labels[zone]:<12} {values['words']:>7,} מילים · רגיל {100 * values['correct'] / n:6.2f}%"
                         f" · הוגן {100 * (values['correct'] + values['spelling']) / n:6.2f}%"
                         f" · אות אשכנזית {values['ashkenazi']:,}")
    profile = result.get("missing_profile")
    if profile:
        missing = sum(values["words"] for values in profile["runs"].values())
        lines += ["", f"מילים חסרות ({missing:,}): בודדות או חורים?"]
        for name, values in profile["runs"].items():
            lines.append(f"  רצף של {name:<5} מילים: {values['runs']:>6,} פעמים · {values['words']:>6,} מילים"
                         f" ({100 * values['words'] / max(missing, 1):.1f}%)")
        if profile["words"]:
            lines.append("  חסרות הכי הרבה: " + ", ".join(f"{word} ({count})" for word, count in profile["words"][:15]))
    origin = result.get("missing_origin")
    if origin:
        lost = origin["engine_missing"] + origin["engine_wrong"] + origin["removed_by_correction"]
        lines += ["", "מאיפה נעלמו המילים החסרות (מול מדידת המנוע לבד):",
                  f"  חסרה כבר אצל המנוע:           {origin['engine_missing']:>6,} ({100 * origin['engine_missing'] / max(lost, 1):.1f}%)",
                  f"  המנוע כתב אחרת, והתיקון מחק:   {origin['engine_wrong']:>6,} ({100 * origin['engine_wrong'] / max(lost, 1):.1f}%)",
                  f"  המנוע כתב נכון, והתיקון מחק:   {origin['removed_by_correction']:>6,} ({100 * origin['removed_by_correction'] / max(lost, 1):.1f}%)",
                  f"  (חסרה אצל המנוע, והתיקון החזיר: {origin['restored_by_correction']:,})"]
        if origin["removed_examples"]:
            lines.append("  דוגמאות למילים שהתיקון מחק: " + ", ".join(origin["removed_examples"][:15]))
    if result.get("lessons"):
        lines += ["", "לפי שיעור (מהחלש לחזק, בסרגל הרגיל):"]
        for row in sorted(result["lessons"], key=lambda r: r["correct"] / max(r["words"], 1)):
            n = row["words"] or 1
            lines.append(f"  {row['lesson']:<28} {row['words']:>7,} מילים · רגיל {100 * row['correct'] / n:6.2f}%"
                         f" · הוגן {100 * row['fair_correct'] / n:6.2f}%")
    return "\n".join(lines)


def run_directory(run_dir: str, set_dir: str, examples: int = 10, source_dir: str | None = None,
                  engine_run_dir: str | None = None) -> dict:
    """פירוק של מדידה שמורה, באותו מבנה שלוח המצב קורא.

    source_dir: תיקייה עם <שיעור>.txt של נוסח הדף. אם יש, הדוח מפצל גם בין ציטוט להסבר.
    engine_run_dir: מדידה של המנוע לבד על אותם שיעורים. אם יש, הדוח אומר על כל מילה שחסרה
    בתמלול הסופי אם המנוע איבד אותה או שהתיקון מחק אותה.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    from regression_check import normalise
    index = json.load(io.open(os.path.join(set_dir, "index.json"), encoding="utf-8"))
    results, per_lesson = [], []
    zone_total = {zone: {"words": 0, "correct": 0, "spelling": 0, "ashkenazi": 0} for zone in ("quote", "explanation")}
    zones_found = False
    runs_total = {_bucket_name(low, high): {"runs": 0, "words": 0} for low, high in MISSING_RUN_BUCKETS}
    missing_words: dict[str, int] = {}
    origin_total = {origin: 0 for origin in ORIGINS}
    removed_examples: list[str] = []
    origin_found = False
    for item in index:
        saved = json.load(io.open(os.path.join(run_dir, item["lesson"] + ".json"), encoding="utf-8"))
        reference = normalise(io.open(os.path.join(set_dir, item["lesson"] + ".txt"), encoding="utf-8").read())
        hypothesis = normalise(saved.get("text", ""))
        result = breakdown(reference, hypothesis, examples)
        results.append(result)
        profile = missing_profile(reference, word_kinds(reference, hypothesis)[0], top=10**6)
        for name, values in profile["runs"].items():
            runs_total[name]["runs"] += values["runs"]
            runs_total[name]["words"] += values["words"]
        for word, count in profile["words"]:
            missing_words[word] = missing_words.get(word, 0) + count
        engine_path = os.path.join(engine_run_dir, item["lesson"] + ".json") if engine_run_dir else None
        if engine_path and os.path.isfile(engine_path):
            origin_found = True
            engine = normalise(json.load(io.open(engine_path, encoding="utf-8")).get("text", ""))
            origin = missing_origin(reference, engine, hypothesis)
            for key in ORIGINS:
                origin_total[key] += origin[key]
            removed_examples += origin["removed_examples"][: max(0, 20 - len(removed_examples))]
        per_lesson.append({"lesson": item["lesson"], "words": result["words"], "correct": result["correct"],
                           "fair_correct": result["fair_correct"]})
        source_path = os.path.join(source_dir, item["lesson"] + ".txt") if source_dir else None
        if source_path and os.path.isfile(source_path):
            zones_found = True
            source = normalise(io.open(source_path, encoding="utf-8").read())
            for zone, values in zones(reference, hypothesis, source).items():
                for key, value in values.items():
                    zone_total[zone][key] += value
    total = merge(results, examples)
    total["lessons"] = per_lesson
    ranked = sorted(missing_words.items(), key=lambda item: (-item[1], item[0]))[:20]
    total["missing_profile"] = {"runs": runs_total, "words": [[word, count] for word, count in ranked]}
    if origin_found:
        total["missing_origin"] = {**origin_total, "removed_examples": removed_examples}
    if zones_found:
        total["zones"] = zone_total
    return total


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="פירוק שגיאות לפי סוג: כתיב מול שמיעה")
    parser.add_argument("--run", required=True, help="תיקיית המדידה (<שיעור>.json)")
    parser.add_argument("--set", required=True, help="תיקיית המבחן (index.json ו-<שיעור>.txt)")
    parser.add_argument("--examples", type=int, default=10, help="כמה דוגמאות לשמור מכל סוג")
    parser.add_argument("--json", help="לשמור את התוצאה המלאה לקובץ")
    parser.add_argument("--source", help="תיקייה עם <שיעור>.txt של נוסח הדף: מפצל גם בין ציטוט להסבר")
    parser.add_argument("--engine-run", help="מדידה של המנוע לבד על אותם שיעורים: מאיפה נעלמו המילים החסרות")
    args = parser.parse_args(argv)
    result = run_directory(args.run, args.set, args.examples, args.source, args.engine_run)
    print(report(result))
    if args.json:
        with io.open(args.json, "w", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
