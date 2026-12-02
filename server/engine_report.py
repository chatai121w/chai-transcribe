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


# מה שונה בהרצה, לפי מידת ההשפעה על הטקסט
AFFECTING = ("ran-on-processor", "lower-precision", "repair-failed", "speakers-fallback")
SLIGHT = ("smaller-batch",)          # נמדד: 7 מילים מתוך 1,960
# מנה כזו ומטה נבחרת רק כשכמעט אין מקום בכרטיס, או אחרי שהזיכרון נגמר
SMALL_BATCH = 4
# מתחת לזיכרון הזה, או מעל העומס הזה, התמלול איטי, אבל הטקסט זהה
LOW_FREE_RAM_MB = 2048
BUSY_CPU_PERCENT = 85


def machine_pressure() -> dict:
    """זיכרון פנוי ועומס מעבד ברגע זה. ריק כשאי אפשר למדוד."""
    try:
        import psutil
        return {"free_ram_mb": int(psutil.virtual_memory().available / (1024 * 1024)),
                "cpu_percent": round(psutil.cpu_percent(interval=0.1))}
    except Exception:
        return {}


def run_report(actual: dict, requested_compute: str | None, expected_device: str, *,
               batch_size: int | None = None, extra=(), pressure: dict | None = None) -> dict:
    """באילו תנאים רץ התמלול, כדי שתוצאה חלשה מעומס לא תיזקף לחובת המנוע.

    status:
      affected — התוצאה עלולה להיות שונה או חלקית, ואין להשוות לפיה מנועים
      slight   — השפעה זעירה (פחות מחצי אחוז מהמילים)
      slow     — רץ תחת עומס ולכן איטי, והטקסט זהה
      normal   — רץ כרגיל
      unknown  — המנוע לא דיווח באיזה דיוק רץ
    """
    pressure = pressure or {}
    reasons = [str(reason) for reason in extra]
    downgrade = precision_downgrade(requested_compute, expected_device, actual)
    if downgrade:
        reasons.insert(0, downgrade["reason"])
    if batch_size is not None and batch_size <= SMALL_BATCH:
        reasons.append("smaller-batch")
    reasons = list(dict.fromkeys(reasons))
    busy = (pressure.get("free_ram_mb") is not None and pressure["free_ram_mb"] < LOW_FREE_RAM_MB) or (
        pressure.get("cpu_percent") is not None and pressure["cpu_percent"] >= BUSY_CPU_PERCENT)
    if any(reason in AFFECTING for reason in reasons):
        status = "affected"
    elif any(reason in SLIGHT for reason in reasons):
        status = "slight"
    elif busy:
        status = "slow"
    elif not actual:
        status = "unknown"
    else:
        status = "normal"
    return {"status": status, "reasons": reasons, "busy": busy,
            "device": actual.get("device"), "compute_type": actual.get("compute_type"),
            "requested_compute_type": requested_compute, "batch_size": batch_size, **pressure}
