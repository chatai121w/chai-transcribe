# -*- coding: utf-8 -*-
"""שומר לבדיקות: שום בדיקה לא כותבת לקובצי ההכרעות האמיתיים של המשתמש (10.12.2026).

למה לא "טביעת אצבע של התיקייה לפני ואחרי": המשתמש ממשיך להכריע בזמן שהבדיקות רצות. ב-10.12.2026 נשמרה עריכה
אמיתית של כלל החלפה בדיוק באמצע בדיקה, והבדיקה נכשלה ב"נגענו בהכרעות האמיתיות" — בלי שנגעה בדבר. השוואת
לפני ואחרי תלויה בנתונים חיים, ולכן אינה יכולה להבחין בין המשתמש לבין הבדיקה.

כאן בודקים את הדבר עצמו: כל ניסיון של תהליך הבדיקות לכתוב, להחליף, להעביר או למחוק קובץ בתוך התיקיות השמורות
נחסם (שגיאת הרשאה) ונרשם. כתיבה של המשתמש, מתהליך אחר, לא נחסמת ולא נספרת. קריאה מותרת.

שימוש: רכיב הבדיקה real_data_guard (ב-conftest.py של scripts ושל server). בסוף הבדיקה: assert not real_data_guard.
מה לא נתפס: כתיבה מתהליך בן שהבדיקה מפעילה, וכתיבה בלי הפעולות הרגילות של פייתון (אין כאלה בכלים שלנו).
"""
from __future__ import annotations

import builtins
import io
import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRIVATE = os.path.join(HERE, "benchmark_private")
# תיקיות השמיעה של שיעור זילברמן ושל שיעור שפירא לחנוכה (ההכרעות, כללי ההחלפה, המדגם) וכל תיקוני הייחוס
PROTECTED = (os.path.join(PRIVATE, "zilberman"), os.path.join(PRIVATE, "shapira-chanukah"), os.path.join(PRIVATE, "references"))


def _inside(path, roots) -> bool:
    try:
        p = os.path.normcase(os.path.abspath(os.fspath(path)))
    except (TypeError, ValueError):
        return False
    return any(p == r or p.startswith(r + os.sep) for r in roots)


def install(monkeypatch, protected=PROTECTED) -> list:
    """מתקין את השומר עד סוף הבדיקה (monkeypatch מחזיר הכול). מחזיר רשימה שמתמלאת בכל ניסיון שנחסם."""
    roots = [os.path.normcase(os.path.abspath(r)) for r in protected]
    hits: list = []

    def refuse(what, path):
        hits.append((what, str(path)))
        raise PermissionError(f"בדיקה ניסתה לשנות קובץ אמיתי של המשתמש ({what}): {path}")

    real_open = builtins.open

    def guarded_open(file, mode="r", *args, **kwargs):
        if not isinstance(file, int) and any(c in str(mode) for c in "wax+") and _inside(file, roots):
            refuse("כתיבה", file)
        return real_open(file, mode, *args, **kwargs)

    def one_path(name, what):
        real = getattr(os, name)

        def guarded(path, *args, **kwargs):
            if _inside(path, roots):
                refuse(what, path)
            return real(path, *args, **kwargs)
        return guarded

    def two_paths(name, what):
        real = getattr(os, name)

        def guarded(src, dst, *args, **kwargs):
            for path in (src, dst):
                if _inside(path, roots):
                    refuse(what, path)
            return real(src, dst, *args, **kwargs)
        return guarded

    monkeypatch.setattr(builtins, "open", guarded_open)
    monkeypatch.setattr(io, "open", guarded_open)
    for name in ("remove", "unlink", "rmdir"):
        monkeypatch.setattr(os, name, one_path(name, "מחיקה"))
    for name in ("replace", "rename"):
        monkeypatch.setattr(os, name, two_paths(name, "החלפה או העברה"))
    return hits
