# -*- coding: utf-8 -*-
"""חיתוך הקלטה לקטעים בלי לזרוק ממנה דבר (09.12.2026).

למה: במצב מנות גלאי הדיבור קובע אילו חלקים בכלל נכנסים למנוע. דיבור שקט שהגלאי לא
מזהה נזרק לפני שהמנוע שמע אותו, והורדת הסף כמעט לא עוזרת. נמדד בענן (08.12.2026, הקלטה
ציבורית עם משפטים שהוחלשו ב-30 דציבל, במנות): כשהגלאי זורק — 14.9% מהדיבור השקט תומלל
נכון; כשההקלטה כולה נחתכת לקטעים ושום דבר לא נזרק — 42.0%; ויחד עם נרמול עוצמה דינמי —
72.9%. בפורומים (noScribe, שי אנגל על שיעורי דף יומי) דווח אותו כיוון.

מה כאן: פונקציה אחת, בלי תלות בשרת ובלי מנוע. היא מחלקת את כל ההקלטה לקטעים רצופים
של עד `high` שניות, וכל חיתוך נעשה ברגע השקט ביותר שבין `low` ל-`high` שניות מתחילת
הקטע — כדי לא לחתוך מילה באמצע. הקטעים מכסים את ההקלטה מההתחלה ועד הסוף, בלי רווחים
ובלי חפיפה.

הסיכון הידוע: בלי גלאי דיבור, המנוע מקבל גם שקט ורעש, ועלול "לשמוע" בהם מילים. בניסוי
בענן יצאה מילה אחת ב-48 שניות של רעש רקע. לכן זה מופעל רק במפורש (vad_cut_only=1),
ונמדד בנפרד: מילים חסרות ומילים מיותרות.
"""
from __future__ import annotations

from typing import Any

LOW_SECONDS = 20.0     # לא חותכים לפני זה: קטע קצר מדי מאבד הקשר
HIGH_SECONDS = 28.0    # לא חותכים אחרי זה: החלון של המנוע הוא 30 שניות
FRAME_SECONDS = 0.1    # העוצמה נמדדת בחלונות כאלה


def cut_points(audio: Any, sampling_rate: int = 16000, low: float = LOW_SECONDS,
               high: float = HIGH_SECONDS) -> list[dict[str, float]]:
    """מחזיר [{"start": שניות, "end": שניות}, ...] שמכסים את כל ההקלטה.

    audio: מערך חד-ממדי של דגימות (numpy). הקלטה שקצרה מ-`high` חוזרת כקטע אחד.
    """
    import numpy as np

    samples = np.asarray(audio, dtype="float32")
    total = len(samples) / float(sampling_rate)
    if total <= 0:
        return []
    if not 0 < low < high:
        raise ValueError("low חייב להיות קטן מ-high, ושניהם חיוביים")
    frame = max(1, int(FRAME_SECONDS * sampling_rate))
    # עוצמה ממוצעת סביב כל דגימה; סכום מצטבר במקום קונבולוציה, כדי שגם שיעור של שעה ייקח רגע
    squares = np.concatenate(([0.0], np.cumsum(samples.astype("float64") ** 2)))

    def quietest(first: int, last: int) -> int:
        """הדגימה שבמרכז החלון השקט ביותר בין first ל-last."""
        starts = np.arange(first, max(first + 1, last - frame), max(1, frame // 4))
        ends = np.minimum(starts + frame, len(samples))
        energy = squares[ends] - squares[starts]
        return int(starts[int(np.argmin(energy))] + frame // 2)

    clips: list[dict[str, float]] = []
    start = 0
    while (len(samples) - start) / sampling_rate > high:
        cut = quietest(start + int(low * sampling_rate), start + int(high * sampling_rate))
        clips.append({"start": round(start / sampling_rate, 3), "end": round(cut / sampling_rate, 3)})
        start = cut
    # הסוף מעוגל כלפי מטה, אף פעם לא למעלה: המנוע הופך כל זמן חזרה לדגימות, וקטע שנגמר
    # אחרי סוף ההקלטה מפיל אותו ("non-negative timestamp expected"). נמצא בשיעור אמיתי, 09.12.2026.
    end = int(total * 1000) / 1000.0
    while end > 0 and int(end * sampling_rate) > len(samples):
        end = round(end - 0.001, 3)
    clips.append({"start": round(start / sampling_rate, 3), "end": end})
    return clips
