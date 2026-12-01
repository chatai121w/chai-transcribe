# -*- coding: utf-8 -*-
"""שליפת נוסח דף הגמרא ממאגר ספריא, כדי לתת אותו למודל שמתקן תמלול של שיעור.

למה: השגיאות האמיתיות שנשארות אחרי התיקון הטוב ביותר הן ציטוטים ארמיים ושמות
חכמים ("אליעזר" מול "אלעזר"). המודל המתקן מנחש אותם מהקשר; כשנוסח הדף לפניו,
הוא יכול להשוות. ההנחיה שנמדדה כבר כוללת מקום ל"טקסט הדף" — עד עכשיו הוא נשאר ריק.

הנוסח שנשלף (מהדורת ויליאם דוידסון, ארמית מנוקדת) מותר לשימוש לא מסחרי בלבד.
הניקוד מוסר, כי התמלול אינו מנוקד. לספריא נשלח רק שם המסכת והדף.

הדף נשמר במחשב אחרי השליפה הראשונה (benchmark_private/sefaria), ואינו נשלף שוב.
"""
from __future__ import annotations

import io
import os
import re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(HERE, "benchmark_private", "sefaria")

# שמות המסכתות כפי שהם במבחן שלנו ← כפי שספריא מכירה אותם
TRACTATES = {"menachot": "Menachot", "chulin": "Chullin", "chullin": "Chullin"}

TAGS = re.compile(r"<[^>]+>")
NIKUD = re.compile(r"[֑-ׇ]")
SPACES = re.compile(r"\s+")


def daf_references(daf: str) -> list[str]:
    """ "menachot_106" ← שני עמודי הדף כפי שספריא קוראת להם. ריק כשהמסכת אינה מוכרת."""
    name, _, number = str(daf or "").rpartition("_")
    tractate = TRACTATES.get(name.lower())
    if not tractate or not number.isdigit():
        return []
    return [f"{tractate}.{int(number)}a", f"{tractate}.{int(number)}b"]


def clean(text: str) -> str:
    """הנוסח בלי סימוני עיצוב ובלי ניקוד, ברווחים רגילים."""
    return SPACES.sub(" ", NIKUD.sub("", TAGS.sub(" ", text or ""))).strip()


def flatten(value) -> list[str]:
    """ספריא מחזירה רשימה של מקטעים, ולפעמים רשימה בתוך רשימה."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [piece for item in value for piece in flatten(item)]
    return []


def fetch_amud(reference: str, get=None) -> str:
    """נוסח עמוד אחד. זורק שגיאה כשספריא לא החזירה טקסט."""
    if get is None:
        import requests
        get = requests.get
    response = get(f"https://www.sefaria.org/api/v3/texts/{reference}", params={"version": "hebrew"}, timeout=30)
    response.raise_for_status()
    versions = response.json().get("versions") or []
    text = clean(" ".join(flatten(versions[0].get("text")))) if versions else ""
    if not text:
        raise RuntimeError(f"ספריא לא החזירה טקסט עבור {reference}")
    return text


# הביאור העברי של שטיינזלץ, מאותו מאגר ובאותם תנאי שימוש (לא מסחרי). יש בו נוסח הגמרא,
# תרגום של כל ביטוי ארמי בסוגריים מרובעים, והסבר בעברית — כלומר המילים שמגיד שיעור
# אומר בפועל. ההשערה (של בעל המערכת): ביאור כזה יעזור למתקן יותר מהארמית לבדה.
KINDS = {"ארמית": ("", ""), "ביאור": ("Steinsaltz_on_", "-ביאור")}


def daf_text(daf: str, cache_dir: str = CACHE_DIR, get=None, kind: str = "ארמית") -> str:
    """נוסח הדף כולו (שני העמודים). ריק כשהמסכת אינה מוכרת — ואז המתקן עובד כמו קודם.

    kind: "ארמית" לנוסח הגמרא, "ביאור" לביאור העברי, "שניהם" לשניהם זה אחר זה.
    """
    if kind == "שניהם":
        parts = [daf_text(daf, cache_dir, get, "ארמית"), daf_text(daf, cache_dir, get, "ביאור")]
        return "\n\n".join(part for part in parts if part)
    prefix, suffix = KINDS[kind]
    references = [prefix + reference.replace(".", "_" if prefix else ".") for reference in daf_references(daf)]
    if not references:
        return ""
    os.makedirs(cache_dir, exist_ok=True)
    saved = os.path.join(cache_dir, f"{daf}{suffix}.txt")
    if os.path.exists(saved):
        with io.open(saved, encoding="utf-8") as handle:
            return handle.read()
    text = "\n".join(fetch_amud(reference, get) for reference in references)
    with io.open(saved, "w", encoding="utf-8") as handle:
        handle.write(text)
    return text
