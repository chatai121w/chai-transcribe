# -*- coding: utf-8 -*-
"""הגדרות להרצת הבדיקות האוטומטיות שבתיקייה הזאת.

הקבצים שברשימה אינם בדיקות אוטומטיות אלא כלים ידניים ישנים: הם רצים מיד כשטוענים
אותם, פונים לשרת התמלול האמיתי, ויוצאים. בגלל השם שלהם (מתחיל ב-test_ או נגמר
ב-_test) כלי הבדיקות היה טוען אותם, ואז ההרצה כולה נעצרת — ואחד מהם אף מעמיס על
השרת בזמן שהוא עובד. כאן הם מוחרגים, כדי ש"להריץ את כל הבדיקות" יהיה בטוח.
"""

collect_ignore = [
    "e2e_test.py",
    "full_test.py",
    "gpu_pressure_test.py",
    "load_test.py",
    "memory_growth_test.py",
    "quick_test.py",
    "test_transcribe.py",
    # 10.12.2026: גם אלה אינם בדיקות אוטומטיות — ניסויים וכלים של מרכז הבדיקות ושל מנוע ההקראה, שרק השם שלהם
    # דומה לשם של בדיקה. אין בהם אף בדיקה, ולכן אין סיבה שכלי הבדיקות יטען אותם בכל הרצה.
    "test_bluetts.py",
    "uncertain_marks_test.py",
    "lab/elevenlabs_test.py",
    "lab/gemini_flip_test.py",
]

import glob
import os
import shutil
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

# מה שהספירה קוראת מתיקיית השיעור: תמלולים, הכרעות, כללי החלפה וההנחיה. בלי שמע, דפים וגיבויים.
ZIL_FILES = (".json", ".txt", ".meta", ".prompt")


@pytest.fixture
def real_data_guard(monkeypatch):
    """עד סוף הבדיקה, כל ניסיון של הבדיקות לכתוב לקובצי ההכרעות האמיתיים נחסם ונרשם (real_data_guard.py).
    מחזיר את רשימת הניסיונות שנחסמו — בבדיקה תקינה היא ריקה."""
    import real_data_guard as guard
    return guard.install(monkeypatch)


@pytest.fixture
def frozen_zil(tmp_path, monkeypatch, real_data_guard):
    """עותק זמני וקפוא של תיקיית שיעור זילברמן, וכל כלי הספירה מופנים אליו (09.12.2026).

    למה: הסרגל של השיעור נבנה משלושה קבצים שהמשתמש ממשיך למלא — ההכרעות בשמיעה (החלטות-שמורות.json),
    כללי ההחלפה (כללי-החלפה.json) ותיקוני הייחוס (benchmark_private/references). בדיקה שקוראת אותם ישר
    מהתיקייה האמיתית נשברת בכל פעם שהוא מכריע עוד מקום, ועלולה להישבר גם אם הוא מכריע באמצע ההרצה.

    כאן: ההכרעות וכללי ההחלפה מצולמים פעם אחת לתיקייה זמנית, ותיקוני הייחוס מתחילים ריקים. לכן הבדיקות
    לא נועלות מספרים של הסרגל (הם משתנים בכוונה), אלא יחסים: שתי דרכי חישוב שחייבות להסכים, לפני מול
    אחרי, וקלקול מכוון שחייב להוריד. שום דבר לא נכתב לתיקייה האמיתית — כל הנתיבים מוחלפים, ובנוסף
    השומר real_data_guard חוסם כל ניסיון כתיבה לשם ומכשיל את הבדיקה.

    מחזיר את נתיב העותק. במחשב שאין בו את נתוני השיעור העותק ריק, והבדיקות שצריכות אותו מדלגות לבד.
    """
    import external_compare as ec
    import prompt_lab as lab
    import reference_corrections as rcorr

    private = tmp_path / "benchmark_private"
    copy = private / "zilberman"
    copy.mkdir(parents=True)
    for path in glob.glob(os.path.join(lab.OLD_DIR, "*")):
        if os.path.isfile(path) and path.endswith(ZIL_FILES):
            shutil.copy(path, copy / os.path.basename(path))
    monkeypatch.setattr(lab, "OLD_DIR", str(copy))
    monkeypatch.setattr(lab, "ORIGINAL_PROMPT", str(copy / "prompt3.prompt"))
    monkeypatch.setattr(lab, "_REF", None)                 # הסרגל שבזיכרון נבנה מהתיקייה האמיתית
    monkeypatch.setattr(lab, "_REF_STAMP", None)
    monkeypatch.setattr(lab, "_RESCORE", {})
    monkeypatch.setattr(ec, "ZIL_OLD", str(copy))
    # תיקוני הייחוס מזוהים לפי "תיקייה בשם zilberman בתוך תיקיית הנתונים הפרטית" — גם היא מוחלפת
    monkeypatch.setattr(rcorr, "BP", str(private))
    monkeypatch.setattr(rcorr, "ROOT", str(private / "references"))
    yield str(copy)
    assert not real_data_guard, f"בדיקה ניסתה לשנות את ההכרעות האמיתיות: {real_data_guard}"
