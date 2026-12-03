# -*- coding: utf-8 -*-
"""רמז למנוע לפי הדף שנלמד: מזהה מסכת ודף מתוך שם הקובץ (או טקסט אחר), ומחזיר את שמונת
שמות החכמים השכיחים בדף, כרשימת מילים מועדפות לתמלול.

נמדד ב-03.12.2026 על 11 שיעורי המבחן, במנוע המאומן: 43,305 ← 43,407 (86.32% ← 86.52%), שיא
חדש למנוע לבד; כל ששת השיעורים בהגייה אשכנזית עלו. רשימה ארוכה וכללית מזיקה (נמדד בעבר),
ולכן רק שמונה שמות, ורק מהדף עצמו. כשלא זוהה דף — אין רמז, והתמלול כמו קודם.
"""
from __future__ import annotations

import re
from collections import Counter

from source_finder import TALMUD_HEBREW, _expand_abbreviations, fetch_text

MAX_TERMS = 8
SINGLE_NAMES = {"אביי", "רבא", "רבה", "רבינא", "שמואל", "עולא", "אמימר", "רבנן", "חזקיה", "לוי"}
TITLE = re.compile(r"(?<![א-ת])(רבי|רבן|רב)\s+([א-ת]{2,})(?:\s+(בר|בן|בריה דרב|בריה דרבי)\s+([א-ת]{2,}))?")
# אחרי "רב"/"רבי"/"רבן" מתקבל רק שם מוכר: בנוסח ויקיטקסט "רבי" לבדו הוא רבי יהודה הנשיא, וכך
# נכנס "רבי עצים" (מתוך "לדברי רבי עצים טעונין") — ובבדיקה הרמז נחלש מ-1,431 ל-1,421 מילים.
KNOWN_NAMES = set("""
שמעון יהודה מאיר יוחנן אליעזר אלעזר יוסי עקיבא ישמעאל טרפון גמליאל חנינא חנניה יהושע נתן דוסא
חסדא הונא נחמן פפא אשי כהנא זירא אמי אסי יוסף אחא ירמיה חייא ינאי שישא אבהו יצחק שמואל ספרא
אידי אבין חננאל המנונא ששת יהודה זביד שימי דימי אדא אחאי מרי טביומי משרשיא חמא חמא אבא אושעיא
לקיש אלעאי נחמיה יונתן ביבי אילעא פדת שמלאי אמרם חלבו הושעיא מתנה טובי רחומי ענן גידל ברונא
""".split())
HEBREW_TO_SEFARIA = {hebrew: english for english, hebrew in TALMUD_HEBREW.items()}
HEBREW_TO_SEFARIA.update({"חלין": "Chullin", "ב\"ק": "Bava Kamma", "ב\"מ": "Bava Metzia", "ב\"ב": "Bava Batra",
                          "ע\"ז": "Avodah Zarah", "ר\"ה": "Rosh Hashanah", "מו\"ק": "Moed Katan"})
LETTER_VALUES = {"א": 1, "ב": 2, "ג": 3, "ד": 4, "ה": 5, "ו": 6, "ז": 7, "ח": 8, "ט": 9, "י": 10, "כ": 20, "ך": 20,
                 "ל": 30, "מ": 40, "ם": 40, "נ": 50, "ן": 50, "ס": 60, "ע": 70, "פ": 80, "ף": 80, "צ": 90, "ץ": 90,
                 "ק": 100, "ר": 200, "ש": 300, "ת": 400}
_cache: dict[str, str] = {}


def sage_names(daf_text: str, limit: int = MAX_TERMS) -> list[str]:
    """השמות השכיחים בדף, מהשכיח לנדיר."""
    counts: Counter[str] = Counter()
    daf_text = _expand_abbreviations(daf_text or "")      # ר' ירמיה ← רבי ירמיה (נוסח ויקיטקסט מקצר)
    for title, name, joiner, father in TITLE.findall(daf_text):
        if name not in KNOWN_NAMES:
            continue
        counts[f"{title} {name}" + (f" {joiner} {father}" if joiner and father else "")] += 1
    for word in re.findall(r"[א-ת]+", daf_text or ""):
        if word in SINGLE_NAMES:
            counts[word] += 1
    return [name for name, _ in counts.most_common(limit)]


def hebrew_number(token: str) -> int:
    token = re.sub(r"[\"'״׳]", "", token)
    if token.isdigit():
        return int(token)
    return sum(LETTER_VALUES.get(letter, 0) for letter in token)


def parse_daf(text: str) -> tuple[str, int] | None:
    """("Menachot", 106) מתוך "שיעור מנחות דף קו" או "חולין כ'". None כשלא זוהה."""
    text = (text or "").replace("_", " ").replace("-", " ")
    for hebrew in sorted(HEBREW_TO_SEFARIA, key=len, reverse=True):
        found = re.search(rf"(?<![א-ת]){re.escape(hebrew)}(?![א-ת])\s*(?:דף\s*)?([א-ת\"'״׳]{{1,5}}|\d{{1,3}})", text)
        if found:
            number = hebrew_number(found.group(1))
            if 2 <= number <= 180:
                return HEBREW_TO_SEFARIA[hebrew], number
    return None


def _quick_fetch(ref: str) -> str:
    """בזמן תמלול: לא יותר מכמה שניות לפנייה, כדי שבלי רשת התמלול לא יתעכב."""
    return fetch_text(ref, timeout=5)


def hotwords_for_text(text: str, fetch=_quick_fetch) -> str:
    """רשימת הרמזים (מופרדת בפסיקים) לדף שמוזכר בטקסט, או מחרוזת ריקה."""
    parsed = parse_daf(text)
    if not parsed:
        return ""
    key = f"{parsed[0]} {parsed[1]}"
    if key not in _cache:
        tractate, daf = parsed
        page = " ".join(fetch(f"{tractate} {daf}{side}") for side in ("a", "b"))
        _cache[key] = ", ".join(sage_names(page))
    return _cache[key]
