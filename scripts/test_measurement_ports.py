# -*- coding: utf-8 -*-
"""שרתי המדידה אינם יושבים בטווח השערים שהשומר האוטומטי והאתר סורקים.

ב-01.12.2026 השרת הראשי נעצר לרגע בזמן ששרת מדידה רץ בשער 3011. השומר "גילה" את שרת
המדידה, עבר לשמור עליו ולא הרים את הראשי; והאתר התחיל לשלוח אליו בקשות של המשתמש.
הבדיקה הזאת קוראת את הטווח מתוך הקבצים האמיתיים, כדי ששינוי באחד מהם לא יחזיר את התקלה.
"""
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))

import after_training  # noqa: E402
import decoding_experiment  # noqa: E402


def read(*parts):
    return io.open(os.path.join(HERE, *parts), encoding="utf-8").read()


def watchdog_range():
    text = read("scripts", "whisper-watchdog.ps1")
    start = int(re.search(r"\[int\]\$ScanFrom\s*=\s*(\d+)", text).group(1))
    end = int(re.search(r"\[int\]\$ScanTo\s*=\s*(\d+)", text).group(1))
    return range(start, end + 1)


def site_range():
    text = read("vite.config.ts")
    found = re.search(r"WHISPER_PORTS = Array\.from\(\{ length: (\d+) \}, \(_, index\) => (\d+) \+ index\)", text)
    return range(int(found.group(2)), int(found.group(2)) + int(found.group(1)))


def test_the_scanned_ranges_were_read_from_the_real_files():
    assert 3000 in watchdog_range() and 3000 in site_range()      # אחרת הבדיקה שלמטה ריקה מתוכן


def test_measurement_servers_are_invisible_to_the_watchdog_and_to_the_site():
    for name, port in (("after_training", after_training.PORT), ("decoding_experiment", decoding_experiment.PORT)):
        assert port not in watchdog_range(), f"{name} יושב בטווח שהשומר סורק"
        assert port not in site_range(), f"{name} יושב בטווח שהאתר סורק"


def test_the_two_measurement_servers_do_not_share_a_port():
    assert after_training.PORT != decoding_experiment.PORT
