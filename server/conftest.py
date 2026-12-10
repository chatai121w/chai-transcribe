# -*- coding: utf-8 -*-
"""הגדרות משותפות לבדיקות השרת.

מגביל הקצב של השרת (30 בקשות POST בדקה לכל כתובת) הוא מצב גלובלי, ובבדיקות כל הבקשות באות
מאותה כתובת. בלי איפוס, בדיקה שרצה אחרי הרבה בדיקות אחרות מקבלת 429 בלי קשר למה שהיא בודקת.
כך נכשלה בדיקת מיזוג הכתוביות ב-08.12.2026, כשנוספו בדיקות לפניה.

האיפוס נעשה רק אם השרת כבר נטען: בדיקות שלא צריכות אותו לא טוענות אותו בגלל הקובץ הזה.
"""
import os
import sys

import pytest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")


@pytest.fixture
def real_data_guard(monkeypatch):
    """עד סוף הבדיקה, כל ניסיון של הבדיקות לכתוב לקובצי ההכרעות האמיתיים של המשתמש נחסם ונרשם
    (scripts/real_data_guard.py). מחזיר את רשימת הניסיונות שנחסמו — בבדיקה תקינה היא ריקה."""
    if SCRIPTS not in sys.path:
        sys.path.insert(0, SCRIPTS)
    import real_data_guard as guard
    return guard.install(monkeypatch)


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    server = sys.modules.get("transcribe_server")
    if server is not None:
        server._rate_limit_store.clear()
    yield
    server = sys.modules.get("transcribe_server")
    if server is not None:
        server._rate_limit_store.clear()
