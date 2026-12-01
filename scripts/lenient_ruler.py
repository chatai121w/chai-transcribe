# -*- coding: utf-8 -*-
"""סרגל מקל: מדידה שאינה סופרת הבדלי כתיב מלא וחסר כשגיאה.

למה זה קיים
-----------
הסרגל הרגיל משווה מילה למילה בדיוק. אחרי התיקון הטוב ביותר נשארו 3,781 שגיאות
על 11 השיעורים, ו-906 מהן היו "קרבן" מול "קורבן", "קדשים" מול "קודשים" וכדומה —
אותה מילה בכתיב אחר. זה מסתיר שיפורים אמיתיים מתחת לרף מסוים.

מה הסרגל הזה עושה, ומה הוא לא
-------------------------------
הוא מתעלם מהאותיות ו' ו-י' במילים של ארבע אותיות ומעלה. זה כלל, לא רשימת
מילים: רשימה שנבנית מתוך המבחן הייתה מתאימה את עצמה אליו.

הכלל מקל מדי בכוונה: הוא מאחד גם "אמר" עם "אומר" ו"אליעזר" עם "אלעזר", שהן
טעויות אמיתיות. לכן שני הסרגלים מוצגים תמיד יחד — הרגיל הוא הגבול המחמיר,
המקל הוא הגבול המקל, והאמת ביניהם. מספר בסרגל אחד אינו מושווה לעולם למספר
בסרגל האחר, ולכל סרגל יש שיא היסטורי משלו.
"""
from __future__ import annotations

from rapidfuzz.distance import Levenshtein

MATRES = ("ו", "י")
MIN_LENGTH = 4          # מילים קצרות נשארות כמו שהן: "הוא" ו"היא" אינן אותה מילה


def soften(word: str) -> str:
    """המילה בלי ו' ו-י', אם היא ארוכה מספיק ונשאר ממנה משהו."""
    if len(word) < MIN_LENGTH:
        return word
    bare = "".join(letter for letter in word if letter not in MATRES)
    return bare if len(bare) >= 2 else word


def count_correct(reference: list[str], hypothesis: list[str]) -> int:
    """כמה מילות ייחוס הופיעו במקומן, ביישור מילה מול מילה — כמו בסרגל הרגיל."""
    return sum(end - start for tag, start, end, _, _ in Levenshtein.opcodes(reference, hypothesis) if tag == "equal")


def lenient_correct(reference: list[str], hypothesis: list[str]) -> int:
    """כמה מילים נכונות כשהבדלי כתיב מלא וחסר אינם נספרים. הקלט כבר מנורמל למילים."""
    return count_correct([soften(word) for word in reference], [soften(word) for word in hypothesis])
