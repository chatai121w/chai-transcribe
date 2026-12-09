# -*- coding: utf-8 -*-
"""דרגת חומרה למקום שבו נוסחים שונים זה מזה (08.12.2026) — לבקשת בעל הפרויקט, לדף "השוואה לפי בחירה".

  0 — לא מהותי: אותה מילה. פסיק, קו, גרשיים, ניקוד, אות סופית, וו או יוד כפולה, כתיב מלא או חסר (וו ויוד),
      או זוג כתיב מוכר מהתלמוד (talmud_spelling).
  1 — הכי חמור: היפוך משמעות (לא/אין, אסור/מותר, חייב/פטור, כשר/פסול, טמא/טהור), שמות חכמים וראשי תיבות של
      ספרים ופוסקים (מהרש"ל), מספרים, או שלוש מילים ויותר שחסרות או נוספו.
  2 — מהותי: מילת תוכן אחרת.
  3 — קל: מילה קטנה (עד שתי אותיות, או מילת קישור), או רק תחילית (ה, ו, ש, ב, ל, כ, מ, ד).
סיווג בלבד: לא משנה שום טקסט ולא שום ציון. כשיש ספק בין דרגות — נבחרת החמורה יותר.
"""
from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.dirname(HERE), os.path.join(os.path.dirname(os.path.dirname(HERE)), "server")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEVELS = {0: "לא מהותי", 1: "הכי חמור", 2: "מהותי", 3: "קל"}
_FINALS = str.maketrans("ךםןףץ", "כמנפצ")
_MARKS = re.compile(r"[֑-ׇ\"'״׳.,:;?!()\[\]\-–—־…]")
FLIP = set("לא אין אינו אינה אינם אסור אסורה אסורים מותר מותרת מותרים חייב חייבת חייבים פטור פטורה פטורים "
           "כשר כשרה כשרים פסול פסולה פסולים טמא טמאה טהור טהורה ודאי ספק".split())
NUMBERS = set("אחד אחת שתים שתיים שניים שני שלוש שלושה שלשה ארבע ארבעה חמש חמשה חמישה שש ששה שישה שבע שבעה "
              "שמונה תשע תשעה עשר עשרה עשרים שלושים שלשים ארבעים חמישים שישים ששים שבעים שמונים תשעים מאה "
              "מאתיים אלף".split())
SMALL = set("זה זו זאת הוא היא הם הן את של על אז גם כי אם מה כן לו לה בו בה יש עוד כל אל מן עם או אבל רק "
            "כך כאן פה שם הכא התם נמי קא ליה להו".split())
PREFIX = "והשבלכמד"


def _names() -> set:
    try:
        from daf_hint import KNOWN_NAMES, SINGLE_NAMES
        return set(KNOWN_NAMES) | set(SINGLE_NAMES) | {"רבי", "רב", "רבן", "רבנן"}
    except Exception:  # noqa: BLE001
        return {"רבי", "רב", "רבן", "רבנן", "אביי", "רבא", "רבה"}


NAMES = _names()


def _bare(w: str) -> str:
    return _MARKS.sub("", w or "").translate(_FINALS)


def _lenient(w: str) -> str:
    """מפתח מקל: בלי סימנים, אותיות סופיות רגילות, ובלי וו ויוד שבתוך המילה (כתיב מלא וחסר).
    וו או יוד בתחילת המילה נשארות — "והוא" מול "הוא" היא מילה אחרת (תחילית), לא כתיב."""
    b = _bare(w)
    return b[:1] + b[1:].replace("ו", "").replace("י", "")


def _same_spelling(a: str, b: str) -> bool:
    if _lenient(a) == _lenient(b):
        return True
    try:
        from talmud_spelling import same_spelling
        return bool(same_spelling(_bare(a), _bare(b)))
    except Exception:  # noqa: BLE001
        return False


def _words(t: str) -> list[str]:
    return [w for w in (t or "").split() if _bare(w)]


COMMON_ACRONYMS = {"בסד", "בה", "זל", "וכו", "שליטא", "היד", "עה", "זצל", "זיע", "בעה", "יצו", "נע"}


def _is_acronym(w: str) -> bool:
    """ראשי תיבות של ספר, פוסק או חכם (ש"ך, מהרש"ל) — לא קיצורים שגורים (בס"ד, ז"ל)."""
    return bool(re.search(r"[א-ת][\"״][א-ת]", w or "")) and _bare(w) not in COMMON_ACRONYMS


def _diff_words(a: list[str], b: list[str]) -> list[str]:
    """המילים שאינן משותפות לשני הנוסחים (לפי מפתח מקל)."""
    ka, kb = [_lenient(w) for w in a], [_lenient(w) for w in b]
    out = [w for w, k in zip(a, ka) if k not in kb] + [w for w, k in zip(b, kb) if k not in ka]
    return out


def classify(texts: list[str]) -> dict:
    """texts: הנוסחים השונים במקום (לפחות שניים). מחזיר {level, label, why}."""
    texts = [t or "" for t in texts]
    ws = [_words(t) for t in texts]
    # 0 — כל הנוסחים זהים מילה מול מילה, עד כדי כתיב
    if all(len(w) == len(ws[0]) for w in ws) and all(
            all(_same_spelling(x, y) for x, y in zip(ws[0], w)) for w in ws[1:]):
        return {"level": 0, "label": LEVELS[0], "why": "אותה מילה — רק פיסוק, גרשיים או כתיב"}
    lens = [len(w) for w in ws]
    if max(lens) - min(lens) >= 3:
        return {"level": 1, "label": LEVELS[1], "why": f"{max(lens) - min(lens)} מילים חסרות או נוספות"}
    diff = []
    for w in ws[1:]:
        diff += _diff_words(ws[0], w)
    bare = {_bare(w) for w in diff}
    stripped = {b[1:] if len(b) > 3 and b[0] in PREFIX else b for b in bare}
    if bare & FLIP:
        return {"level": 1, "label": LEVELS[1], "why": "היפוך משמעות: " + " / ".join(sorted(bare & FLIP))}
    if any(_is_acronym(w) for w in diff) or (bare | stripped) & NAMES:
        return {"level": 1, "label": LEVELS[1], "why": "שם של חכם, ספר או פוסק"}
    if bare & NUMBERS or any(re.search(r"\d", w) for w in diff):
        return {"level": 1, "label": LEVELS[1], "why": "מספר"}
    if not diff:
        return {"level": 3, "label": LEVELS[3], "why": "סדר מילים או חזרה"}
    if all(len(b) <= 2 or b in SMALL for b in bare):
        return {"level": 3, "label": LEVELS[3], "why": "מילה קטנה"}
    # רק תחילית: כל מילה שונה היא מילה מהנוסח האחר עם/בלי אות אחת בתחילתה
    keys = [_bare(w) for w in ws[0]] + [_bare(x) for w in ws[1:] for x in w]
    def prefix_only(b):
        return any(b == o[1:] and o[0] in PREFIX or o == b[1:] and b[:1] in PREFIX for o in keys if o != b)
    if all(prefix_only(b) for b in bare):
        return {"level": 3, "label": LEVELS[3], "why": "רק תחילית (ה, ו, ש, ב, ל...)"}
    return {"level": 2, "label": LEVELS[2], "why": "מילה אחרת"}
