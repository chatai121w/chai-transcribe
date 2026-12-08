# -*- coding: utf-8 -*-
"""כתיב חסר ומלא בתמלול גמרא: רשימה סגורה של זוגות, ולא כלל.

למה לא הכלל המשותף (server/hebrew_spelling.same_word)
------------------------------------------------------
same_word מוחק כל ו/י (וגם א) ובודק אם מה שנשאר זהה. בתלמוד זה מאחד מילים שונות.
נבדק 08.12.2026 על כל התלמוד הבבלי (1.84 מיליון מילים): מתוך 50 המיזוגים הנפוצים
ביותר ש-same_word עושה ושאינם ברשימה כאן, 39 הם מילים שונות:
- ו החיבור: חכמים/וחכמים, כתיב/וכתיב;
- תארים ושמות: דרבי/דרב, אלעזר/אליעזר;
- זמן: עשה/עושה, נתן/נותן;
- מספר: דבר/דברי;
- מין: מינה/מיניה;
- א שנמחקה: שנה/שאינה, לכל/לאכול.
same_word נשאר כמו שהוא: טביעת האצבע של המדידות (regression_check.normalisation_fingerprint)
כוללת אותו, ושינוי שלו היה שובר את רציפות כל הסדרות.

מה כאן
------
- scripts/data/talmud_spelling_pairs.tsv: 9,626 זוגות.
  - 8,563 נראו בפועל בשתי המהדורות המקבילות של דיקטה (חסר מול מלא);
  - 1,063 נגזרו מאותו ניקוד לפי כללי האקדמיה 2017 (קרבן/קורבן, שלשה/שלושה).
  - זוג נכנס רק אם ההבדל הוא ו/י באמצע המילה, ורק אם אף אחת מהצורות אינה מילה אחרת
    בתלמוד (נבדק לפי הניקוד: לה/ליה, רב/רוב, אסור/איסור נפסלו).
- scripts/data/talmud_spelling_never_fold.tsv: 5,673 זוגות שנפסלו. הם חוסמים גם את הרחבת
  התחיליות (כיון/כיוון).
- רשימה שחורה קבועה בקוד, שגוברת על כל קובץ: אליעזר/אלעזר, רבה/רבא, הכי/היכי, אמר/אומר...
- כמה זוגות של עברית מודרנית מדוגמאות האקדמיה (ייתכן, לעיתים, אמיתי), להסברים של המגיד.
- ארבעה זוגות של "קדשים/קודשים" שנבדקו ידנית (REVIEWED_PAIRS).

מקור ורישיון: Dicta, Talmud-Bavli-with-Nikud, ברישיון CC BY-SA. "This text of the Babylonian
Talmud was vocalized by Dicta: The Israel Center for Text Analysis (www.dicta.org.il)".

מגבלות ידועות
--------------
- הרשימה שמרנית: היא מכסה 51.5% מהמופעים בתלמוד שבהם שתי המהדורות שונות בו/י. השאר
  נספר כשגיאת שמיעה. כלומר הסרגל ההוגן הוא חסם תחתון, ולא מחמיא.
- הסינון סטטיסטי (סף 5%), ולכן הומוגרף נדיר יכול לעבור (מקים/מקיים, 3%).
- זה כלי ספירה לסרגל ההוגן בלבד. הסרגל הרגיל, הקובע, לא משתמש בו.
"""
from __future__ import annotations

import functools
import os
import re
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
PAIRS_PATH = os.path.join(HERE, "data", "talmud_spelling_pairs.tsv")
NEVER_FOLD_PATH = os.path.join(HERE, "data", "talmud_spelling_never_fold.tsv")

_POINTS = re.compile(r"[֑-ׇ]")
_NON_LETTER = re.compile(r"[^א-ת]")
_FINALS = str.maketrans("ךםןףץ", "כמנפצ")
PREFIX_LETTERS = frozenset("והבכלמשד")
MAX_PREFIX = 3

# לא מאחדים לעולם, מה שלא יהיה כתוב בקבצים. נבדק גם אחרי הסרת תחילית זהה (דאמר/דאומר).
BLACKLIST = (
    ("אלעזר", "אליעזר"), ("רבה", "רבא"), ("הכי", "היכי"), ("הכא", "היכא"),
    ("אמר", "אומר"), ("ספר", "סיפר"), ("ספר", "סופר"), ("סיפר", "סופר"), ("רב", "רבי"),
)

# עברית מודרנית בהסבר של המגיד: דוגמאות מכללי הכתיב המלא של האקדמיה (2017)
MODERN_PAIRS = (("יתכן", "ייתכן"), ("לעתים", "לעיתים"), ("אמתי", "אמיתי"))

# נבדקו ידנית (08.12.2026) מתוך 31 זוגות שהסינון פסל אולי בטעות. בדיקטה "קדשים" מנוקד לרוב
# בקמץ רגיל ולא בקמץ קטן, ולכן הסינון חשב שזו מילה אחרת. שאר ה-31 נשארו בחוץ, כי רובם
# מילים שונות באמת: טהרות/טהורות, זבה/זובה, אהב/אוהב, חל/חול, מקרבן (מקרב) מול מקורבן.
REVIEWED_PAIRS = (("קדשים", "קודשים"), ("וקדשים", "וקודשים"), ("הקדשים", "הקודשים"), ("לקדשים", "לקודשים"))


def normalise(word: str) -> str:
    """NFC, בלי ניקוד, טעמים ופיסוק, ואותיות סופיות כרגילות."""
    w = unicodedata.normalize("NFC", word or "")
    w = _POINTS.sub("", w)
    w = _NON_LETTER.sub("", w)
    return w.translate(_FINALS)


_BLACKLIST_N = frozenset(frozenset(normalise(x) for x in pair) for pair in BLACKLIST)
_REVIEWED_N = frozenset(frozenset(normalise(x) for x in pair) for pair in REVIEWED_PAIRS)


def _final_ha_alef(a: str, b: str) -> bool:
    """ה מול א בסוף מילה (רבה/רבא): אף פעם לא כתיב."""
    return len(a) == len(b) and a[:-1] == b[:-1] and {a[-1:], b[-1:]} == {"ה", "א"}


def _cores(a: str, b: str):
    """הזוג עצמו, ואחריו הזוג בלי 1 עד 3 אותיות תחילית זהות."""
    yield a, b
    k = 0
    while k < MAX_PREFIX and k < min(len(a), len(b)) - 1 and a[k] == b[k] and a[k] in PREFIX_LETTERS:
        k += 1
        yield a[k:], b[k:]


def is_blacklisted(a: str, b: str) -> bool:
    a, b = normalise(a), normalise(b)
    return any(frozenset(pair) in _BLACKLIST_N or _final_ha_alef(*pair) for pair in _cores(a, b))


def _read_tsv(path: str):
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("#") or not line.strip():
                continue
            yield line.rstrip("\n").split("\t")


@functools.lru_cache(maxsize=None)
def load_pairs(path: str = PAIRS_PATH, tiers: tuple = ("dicta", "academy")) -> frozenset:
    """הרשימה, כקבוצה של זוגות מנורמלים. dicta: נראה בשתי המהדורות; academy: נגזר מכללי 2017."""
    out = {frozenset(normalise(x) for x in pair) for pair in MODERN_PAIRS + REVIEWED_PAIRS}
    for defective, full, _count, tier in _read_tsv(path):
        if tier not in tiers:
            continue
        a, b = normalise(defective), normalise(full)
        if a != b and not is_blacklisted(a, b):
            out.add(frozenset((a, b)))
    return frozenset(out)


@functools.lru_cache(maxsize=None)
def load_never_fold(path: str = NEVER_FOLD_PATH) -> frozenset:
    return frozenset(frozenset((normalise(row[0]), normalise(row[1]))) for row in _read_tsv(path))


def same_spelling(reference: str, hypothesis: str, *, pairs: frozenset | None = None,
                  never_fold: frozenset | None = None, allow_prefix: bool = True) -> bool:
    """האם שתי המילים הן אותה מילה בכתיב אחר: זהות אחרי נרמול, או זוג מהרשימה.

    allow_prefix: גם כשלשתיהן אותה תחילית (ו, ה, ב, כ, ל, מ, ש, ד) והשאר זוג מהרשימה
    (ובקורבן/ובקרבן), אלא אם הזוג המלא נפסל בתלמוד. הרשימה השחורה תמיד גוברת.
    """
    a, b = normalise(reference), normalise(hypothesis)
    if a == b:
        return True
    if is_blacklisted(a, b):
        return False
    pairs = load_pairs() if pairs is None else pairs
    key = frozenset((a, b))
    if key in pairs:
        return True
    if not allow_prefix:
        return False
    cores = list(_cores(a, b))[1:]
    # זוג שנבדק ידנית גובר על הפסילה הסטטיסטית, גם עם תחילית (בקודשים/בקדשים)
    if any(frozenset(core) in _REVIEWED_N for core in cores):
        return True
    never_fold = load_never_fold() if never_fold is None else never_fold
    if key in never_fold:
        return False
    for core_a, core_b in cores:
        if len(core_a) >= 3 and len(core_b) >= 3 and frozenset((core_a, core_b)) in pairs:
            return True
    return False
