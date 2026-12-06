# -*- coding: utf-8 -*-
"""השופט האחד מול השיא — כל הכלים בפרויקט פוסקים דרכו (06.12.2026).

לפני הקובץ הזה היו ארבע הגדרות שונות לשיא ושלוש נוסחאות שונות לרעש, ולכן אותה
מדידה יכלה לקבל "שיא חדש" במסך ו"בתוך הרעש" בלוח המצב (מפת הכשלים, ממצאים 1–3).

הכללים:
1. מדידה נשפטת מול השיא של כל הזמנים באותו מסלול — לא מול המדידה הקודמת.
2. "שיא חדש" רק כשהעלייה גדולה מהרעש. עלייה קטנה ממנו היא "בתוך הרעש", ואינה מזיזה את השיא:
   אחרת סדרה של עליות מקריות קטנות נראית כהתקדמות.
3. "מנוע לבדו" ו"מנוע + תיקון" הם שני מסלולים נפרדים, ולעולם אינם מושווים זה לזה.
4. הרעש שקובע את הפסיקה הוא אחד בכל הכלים: noise_in_words. הרעש המזווג לפי שיעור
   (paired_noise) מוצג בנוסף כשיש פירוט לפי שיעור, אבל אינו משנה את הפסיקה.
"""
from __future__ import annotations

import math

ENGINE_TRACK = "מנוע לבדו"
CORRECTION_TRACK = "מנוע + תיקון"

FIRST = "מדידה ראשונה"
NEW_RECORD = "שיא חדש"
EQUAL = "שווה לשיא"
WITHIN_NOISE = "בתוך הרעש"
BELOW = "מתחת לשיא"


def noise_in_words(correct_a: float, correct_b: float, words: float) -> float:
    """כמה מילים של הפרש בין שתי מדידות על אותן מילים עדיין יכולות להיות מקרה (95%)."""
    if not words:
        return 0.0
    share = (correct_a + correct_b) / (2 * words)
    return 1.96 * math.sqrt(max(0.0, 2 * share * (1 - share) * words))


def paired_noise(diffs: list[float]) -> float:
    """רעש על סכום ההפרשים כשההשוואה מזווגת לפי שיעור (95%). מידע נוסף בלבד, לא קובע פסיקה."""
    if len(diffs) < 2:
        return 0.0
    mean = sum(diffs) / len(diffs)
    sd = math.sqrt(sum((x - mean) ** 2 for x in diffs) / (len(diffs) - 1))
    return 1.96 * sd * math.sqrt(len(diffs))


def verdict(delta: float, noise: float) -> str:
    """הפסיקה להפרש מול השיא: שיא חדש, שווה לשיא, בתוך הרעש או מתחת לשיא."""
    if delta > noise:
        return NEW_RECORD
    if delta == 0:
        return EQUAL
    if delta >= -noise:
        return WITHIN_NOISE
    return BELOW


def judge_one(correct: int, words: int, record_correct: int | None) -> dict:
    """פסיקה למדידה אחת מול השיא שהיה לפניה. record_correct=None — מדידה ראשונה."""
    if record_correct is None:
        return {"record_before": None, "delta": None, "noise": None, "verdict": FIRST}
    delta = correct - record_correct
    noise = noise_in_words(correct, record_correct, words)
    return {"record_before": record_correct, "delta": delta, "noise": round(noise), "verdict": verdict(delta, noise)}


def judge_against_record(rows: list[dict]) -> list[dict]:
    """מוסיף לכל מדידה את השיא שהיה לפניה באותו מסלול ואת הפסיקה מולו.

    rows ממוינות מהישנה לחדשה, ולכל אחת track, correct ו-words. השיא זז רק ב"שיא חדש".
    """
    best: dict[str, dict] = {}
    judged = []
    for row in rows:
        record = best.get(row["track"])
        out = dict(row)
        out.update(judge_one(row["correct"], row["words"], record["correct"] if record else None))
        if out["verdict"] in (FIRST, NEW_RECORD):
            best[row["track"]] = row
        judged.append(out)
    holders = {id(row) for row in best.values()}
    for source, out in zip(rows, judged):
        out["is_record"] = id(source) in holders
    return judged


def record_holder(pool: list[dict]) -> dict | None:
    """מי מחזיק בשיא בתוך רשימת מדידות קודמות (מהישנה לחדשה), לפי אותו כלל של judge_against_record.

    לא פשוט "הגבוה ביותר": מדידה שעלתה על השיא רק בתוך הרעש לא הפכה לשיא.
    """
    holder = None
    for row in pool:
        if holder is None or row["correct"] - holder["correct"] > noise_in_words(row["correct"], holder["correct"], row["words"]):
            holder = row
    return holder


def track_of(fields: dict | None) -> str:
    """לאיזה מסלול שייכת מדידה של השיעורים, לפי ההגדרות שנרשמו איתה.

    מדידה של תיקון נרשמת תמיד עם "מקור" — שם הריצה שהתמלול שלה תוקן.
    """
    return CORRECTION_TRACK if (fields or {}).get("מקור") else ENGINE_TRACK


def exit_code(verdict_text: str) -> int:
    """קוד יציאה: 1 רק לירידה מעבר לרעש מתחת לשיא. 3 שמור לתקלה."""
    return 1 if verdict_text == BELOW else 0
