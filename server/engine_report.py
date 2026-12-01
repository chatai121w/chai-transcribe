# -*- coding: utf-8 -*-
"""באיזה התקן ובאיזה דיוק חישוב המנוע רץ בפועל — ולא מה שהתבקש.

כשאין מספיק זיכרון בכרטיס המסך, השרת טוען את המנוע בדיוק חישוב נמוך יותר, ואם
גם זה לא נכנס — על המעבד. התמלול יוצא אז מעט שונה. עד 01.12.2026 זה קרה בשקט:
בסוף התמלול השרת דיווח על הדיוק ש*התבקש*, והמשתמש לא ידע שקיבל תוצאה אחרת.

עומס כשלעצמו משנה רק את המהירות. המקרה הזה הוא היוצא מן הכלל, ולכן אומרים אותו.
"""
from __future__ import annotations


def actual_engine(model) -> dict:
    """ההתקן ודיוק החישוב של מנוע טעון. ריק כשאי אפשר לקרוא אותם."""
    inner = getattr(model, "model", None)
    device = getattr(inner, "device", None)
    compute_type = getattr(inner, "compute_type", None)
    if not device or not compute_type:
        return {}
    return {"device": str(device), "compute_type": str(compute_type)}


def precision_downgrade(requested_compute: str | None, expected_device: str, actual: dict) -> dict | None:
    """האם המנוע רץ בדיוק נמוך ממה שהתבקש. None פירושו שלא, או שאי אפשר לדעת.

    נספרים רק שני מקרים, כדי לא להתריע לשווא:
      * התבקש כרטיס המסך והמנוע רץ על המעבד;
      * התבקש דיוק מלא (float) והמנוע נטען עם משקלים מקוצרים (int8).
    הספרייה מדווחת לפעמים שם אחר לאותו דיוק ("int8" נהיה "int8_float32"), ולכן
    השוואה פשוטה של שמות הייתה מתריעה גם כשהכול כשורה.
    """
    if not actual:
        return None
    device, compute = actual.get("device"), str(actual.get("compute_type") or "")
    requested = str(requested_compute or "")
    if expected_device == "cuda" and device == "cpu":
        return {"reason": "ran-on-processor", "requested": requested, "actual": compute, "device": device}
    if requested.startswith("float") and compute.startswith("int8"):
        return {"reason": "lower-precision", "requested": requested, "actual": compute, "device": device}
    return None
