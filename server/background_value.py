# -*- coding: utf-8 -*-
"""ערך שמחושב ברקע, כדי שחישוב שנתקע לא יתקע את מי שמבקש אותו.

למה זה קיים (29.11.2026): בדיקת התקינות של השרת סרקה את מחסן המודלים בתוך
הבקשה עצמה. חלק מהמודלים הועברו באותו יום לדיסק חיצוני, והדיסק הפסיק להגיב.
הסריקה נתקעה בלי שגיאה, כל בקשת תקינות נתקעה אחריה, שומר השרת הסיק שהשרת
לא עלה והפעיל עותק נוסף — 16 פעמים, עד שהמחשב נחנק.

קריאה מדיסק שלא מגיב אינה נכשלת ואינה ניתנת לביטול: היא פשוט לא חוזרת. לכן
אי אפשר "לתפוס שגיאה"; אפשר רק לא לחכות לה. החישוב רץ בתהליכון רקע אחד,
המבקש מחכה זמן קצר, ואם אין עדיין תשובה הוא מקבל ערך ברירת מחדל וממשיך.
תהליכון תקוע נשאר תקוע, אבל לבד — לא נפתחים תהליכונים נוספים בגללו.
"""
from __future__ import annotations

import threading
from typing import Callable, Generic, TypeVar

T = TypeVar("T")


class BackgroundValue(Generic[T]):
    def __init__(self, compute: Callable[[], T], wait_seconds: float = 3.0, name: str = "background-value"):
        self._compute = compute
        self._wait_seconds = wait_seconds
        self._name = name
        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._running = False
        self._value: T | None = None

    @property
    def ready(self) -> bool:
        """האם יש כבר ערך מחושב."""
        return self._ready.is_set()

    @property
    def running(self) -> bool:
        """האם חישוב רץ (או תקוע) כרגע."""
        return self._running

    def _run(self) -> None:
        try:
            value = self._compute()
            self._value = value
            self._ready.set()
        except Exception:
            pass        # חישוב שנכשל משאיר את הערך הקודם; הבקשה הבאה תנסה שוב
        finally:
            self._running = False

    def start(self) -> None:
        """מתחיל חישוב ברקע, אלא אם אחד כבר רץ. חישוב תקוע אינו מוכפל."""
        with self._lock:
            if self._running:
                return
            self._running = True
        threading.Thread(target=self._run, name=self._name, daemon=True).start()

    def get(self, default: T) -> T:
        """הערך אם קיים; אחרת מתחיל חישוב, מחכה מעט, ומחזיר ברירת מחדל אם עוד אין."""
        if self._ready.is_set():
            return self._value  # type: ignore[return-value]
        self.start()
        if self._ready.wait(self._wait_seconds):
            return self._value  # type: ignore[return-value]
        return default

    def refresh(self) -> None:
        """מבקש חישוב מחדש ברקע; עד שיסתיים ממשיכים להחזיר את הערך הקודם."""
        self.start()

    def set(self, value: T) -> None:
        """קובע ערך שחושב במקום אחר (למשל אחרי הורדה שהסתיימה)."""
        self._value = value
        self._ready.set()
