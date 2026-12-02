# -*- coding: utf-8 -*-
"""קריאת קובץ המנוע לזיכרון לפני שהוא נטען.

מה קרה (02.12.2026): טעינת המנוע קוראת את הקובץ במנות קטנות. כשהזיכרון דחוק חלונות
לא מקדים לקרוא, והקריאה ירדה ל-13 מגה בשנייה בדיסק שקורא 2,000. טעינה של 1.6 גיגה
ארכה 139 עד 184 שניות. קריאה רצופה אחת במנות גדולות לוקחת כשנייה, ואחריה הטעינה
מוצאת את הקובץ בזיכרון: 11 שניות.
"""
from __future__ import annotations

import os

CHUNK = 8 << 20
# קובץ שלא נכנס בזיכרון הפנוי היה נדחק החוצה עוד לפני הטעינה, ורק מעמיס
MAX_SHARE_OF_FREE = 0.8


def preread(path: str, free_bytes: int | None) -> int:
    """קורא את הקובץ כולו. מחזיר כמה בתים נקראו, 0 אם דילג. אינו נכשל לעולם."""
    try:
        size = os.path.getsize(path)
        if free_bytes is not None and size > free_bytes * MAX_SHARE_OF_FREE:
            return 0
        total = 0
        with open(path, "rb", buffering=0) as handle:
            while chunk := handle.read(CHUNK):
                total += len(chunk)
        return total
    except OSError:
        return 0
