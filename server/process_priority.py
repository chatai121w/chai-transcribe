# -*- coding: utf-8 -*-
"""עדיפות רגילה לדיסק ולזיכרון של שרת התמלול.

מה קרה (02.12.2026): השומר האוטומטי מופעל בידי שירות התזמון של חלונות, שנותן למשימות
שלו עדיפות נמוכה, והשרת יורש אותה. כל עוד המחשב פנוי לא מרגישים. כשתוכנה כבדה פתוחה,
הקריאה מהדיסק יורדת ל-13 מגה בשנייה וטעינת מנוע של 1.6 גיגה אורכת 139 עד 184 שניות.
עדיפות המעבד נשארת נמוכה: היא אינה מאטה את הטעינה, ומשאירה את המחשב נוח לעבודה.
"""
from __future__ import annotations

import sys

MEMORY_PRIORITY_NORMAL = 5
_PROCESS_MEMORY_PRIORITY = 0


def _kernel32():
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetCurrentProcess.restype = wintypes.HANDLE
    for name in ("SetProcessInformation", "GetProcessInformation"):
        getattr(k, name).argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    return k


def memory_priority() -> int | None:
    if sys.platform != "win32":
        return None
    import ctypes
    value = ctypes.c_ulong()
    k = _kernel32()
    ok = k.GetProcessInformation(k.GetCurrentProcess(), _PROCESS_MEMORY_PRIORITY, ctypes.byref(value), 4)
    return value.value if ok else None


def use_normal_disk_and_memory_priority() -> None:
    """אינו נכשל לעולם: בלי זה השרת עובד, רק טוען לאט."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        import psutil
        psutil.Process().ionice(psutil.IOPRIO_NORMAL)
        value = ctypes.c_ulong(MEMORY_PRIORITY_NORMAL)
        k = _kernel32()
        k.SetProcessInformation(k.GetCurrentProcess(), _PROCESS_MEMORY_PRIORITY, ctypes.byref(value), 4)
    except Exception as exc:
        print(f"  Could not raise disk/memory priority: {exc}")
