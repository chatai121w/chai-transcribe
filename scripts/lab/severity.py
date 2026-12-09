# -*- coding: utf-8 -*-
"""דרגת המשמעות של מקום שבו נוסחים שונים זה מזה (08.12.2026; חמש דרגות מ-09.12.2026) — לבקשת בעל הפרויקט.

  0 — לא מהותי: אותה מילה. פסיק, מקף, גרשיים, ניקוד, אות סופית, כתיב מלא או חסר (וו ויוד), או זוג כתיב מוכר
      מהתלמוד (talmud_spelling). לא כולל שתי צורות שהן מילים שונות (בן/בין, אמר/אומר, רבה/רבא).
  1 — הכי חמור: היפוך משמעות (לא/אין, אסור/מותר, חייב/פטור, כשר/פסול, טמא/טהור), שמות חכמים וראשי תיבות של
      ספרים ופוסקים (מהרש"ל), מספרים, או שלוש מילים ויותר שחסרות או נוספו.
  2 — מהותי: מילת תוכן אחרת (שלוש אותיות שונות ומעלה), או מילת תוכן שנשמעה רק בחלק מהנוסחים.
  3 — בינוני: שתי אותיות שונות, או מילה קטנה שנשמעה רק בחלק מהנוסחים.
  4 — קל: אות אחת שונה, מילה קטנה מול מילה קטנה, רק תחילית (ה, ו, ש, ב, ל, כ, מ, ד), או סדר מילים.

"rank" הוא אותו דבר כמספר שעולה עם המשמעות (0 לא מהותי ... 4 הכי חמור) — למיון ולסינון.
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

LEVELS = {0: "לא מהותי", 1: "הכי חמור", 2: "מהותי", 3: "בינוני", 4: "קל"}
RANK = {0: 0, 4: 1, 3: 2, 2: 3, 1: 4}          # גבוה = משמעותי יותר
SIGNIFICANT = (1, 2, 3)                         # "רק משמעותיים": בינוני ומעלה
# שתי צורות קצרות שנבדלות רק בוו או ביוד הן כמעט תמיד מילים שונות (בן/בין, דן/דין, קל/קול). אלה כן כתיב:
SHORT_SPELLING = {frozenset(("כל", "כול")), frozenset(("לא", "לוא")), frozenset(("הכל", "הכול")), frozenset(("וכל", "וכול"))}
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
# 09.12.2026: המילים נבדקות אחרי שאותיות סופיות הופכות לרגילות ("שבעים" ← "שבעימ"), אבל הרשימות נכתבו עם אותיות
# סופיות — ולכן "אין", "חייבים", "שבעים", "אם" ו"הם" לא זוהו אף פעם. מנרמלים את הרשימות באותה דרך.
FLIP, NUMBERS, SMALL, NAMES = ({w.translate(_FINALS) for w in group} for group in (FLIP, NUMBERS, SMALL, NAMES))


def _bare(w: str) -> str:
    return _MARKS.sub("", w or "").translate(_FINALS)


def _lenient(w: str) -> str:
    """מפתח מקל: בלי סימנים, אותיות סופיות רגילות, ובלי וו ויוד שבתוך המילה (כתיב מלא וחסר).
    וו או יוד בתחילת המילה נשארות — "והוא" מול "הוא" היא מילה אחרת (תחילית), לא כתיב."""
    b = _bare(w)
    return b[:1] + b[1:].replace("ו", "").replace("י", "")


def _same_spelling(a: str, b: str) -> bool:
    """אותה מילה בכתיב אחר. 09.12.2026: קודם כל שתי צורות שנבדלות רק בוו או ביוד נחשבו כתיב — גם "בן" מול
    "בין" ו"אמר" מול "אומר", שהן מילים שונות. עכשיו: הרשימה השחורה של זוגות התלמוד קודמת, וצורה קצרה
    (עד שתי אותיות) אינה כתיב אלא אם היא ברשימה מפורשת."""
    na, nb = _bare(a), _bare(b)
    if na == nb:
        return True
    try:
        from talmud_spelling import is_blacklisted, same_spelling
        if is_blacklisted(na, nb):
            return False
        if same_spelling(na, nb):
            return True
    except Exception:  # noqa: BLE001 — בלי הרשימות: רק הכלל הכללי
        pass
    if _lenient(a) != _lenient(b):
        return False
    if frozenset((na, nb)) in SHORT_SPELLING:
        return True
    core = lambda w: w[1:] if len(w) > 2 and w[0] in PREFIX else w          # noqa: E731 — "ובן" מול "ובין"
    ca, cb = core(na), core(nb)
    if min(len(ca), len(cb)) <= 2 and frozenset((ca, cb)) not in SHORT_SPELLING:
        return False
    return True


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
        return _out(0, "אותה מילה — רק פיסוק, גרשיים או כתיב")
    lens = [len(w) for w in ws]
    if max(lens) - min(lens) >= 3:
        return _out(1, f"{max(lens) - min(lens)} מילים חסרות או נוספות")
    diff = []
    for w in ws[1:]:
        diff += _diff_words(ws[0], w)
    bare = {_bare(w) for w in diff}
    stripped = {b[1:] if len(b) > 3 and b[0] in PREFIX else b for b in bare}
    if bare & FLIP:
        return _out(1, "היפוך משמעות: " + " / ".join(sorted({_MARKS.sub("", w) for w in diff if _bare(w) in FLIP})))   # המילה כמו שנכתבה
    if any(_is_acronym(w) for w in diff) or (bare | stripped) & NAMES:
        return _out(1, "שם של חכם, ספר או פוסק")
    if bare & NUMBERS or any(re.search(r"\d", w) for w in diff):
        return _out(1, "מספר")
    # מכאן: לפי כמה ההבדל גדול — משווים כל שני נוסחים, והחמור קובע
    found = None
    for i in range(len(ws)):
        for j in range(i + 1, len(ws)):
            lv, wy = _pair(ws[i], ws[j])
            if lv is not None and (found is None or RANK[lv] > RANK[found[0]]):
                found = (lv, wy)
    return _out(*found) if found else _out(4, "סדר מילים או חזרה")


def _out(level: int, why: str) -> dict:
    return {"level": level, "label": LEVELS[level], "why": why, "rank": RANK[level]}


def _small(b: str) -> bool:
    return len(b) <= 2 or b in SMALL


def _prefix_only(a: str, b: str) -> bool:
    """אותה מילה, עם או בלי אות שימוש אחת בתחילתה (הבית / בית), או עם אות שימוש אחרת (בבית / לבית)."""
    if a[1:] == b and a[:1] in PREFIX or b[1:] == a and b[:1] in PREFIX:
        return True
    return len(a) > 2 and len(a) == len(b) and a[1:] == b[1:] and a[0] in PREFIX and b[0] in PREFIX


def _letters(a: str, b: str) -> int:
    """כמה אותיות שונות בין שתי מילים (מרחק עריכה)."""
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for jj, y in enumerate(b, 1):
            cur.append(min(prev[jj] + 1, cur[jj - 1] + 1, prev[jj - 1] + (x != y)))
        prev = cur
    return prev[-1]


def _pair(a: list[str], b: list[str]):
    """דרגת ההבדל בין שני נוסחים: (דרגה, הסבר), או (None, "") כשאין הבדל שנספר."""
    import difflib
    ka, kb = [_bare(w) for w in a], [_bare(w) for w in b]
    if ka != kb and sorted(ka) == sorted(kb):
        return 4, "סדר מילים"                                    # אותן מילים, בסדר אחר
    worst, why = None, ""

    def take(level, text):
        nonlocal worst, why
        if worst is None or RANK[level] > RANK[worst]:
            worst, why = level, text

    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [_lenient(w) for w in a], [_lenient(w) for w in b], autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        xs, ys = ka[i1:i2], kb[j1:j2]
        n = min(len(xs), len(ys))
        for x, y in zip(xs[:n], ys[:n]):                         # מילה מול מילה
            if x == y or _same_spelling(x, y):
                continue
            if _prefix_only(x, y):
                take(4, "רק תחילית (ה, ו, ש, ב, ל...)")
            elif _small(x) and _small(y):
                take(4, "מילה קטנה מול מילה קטנה")
            else:
                d = _letters(x, y)
                if d >= 3:
                    take(2, f"מילה אחרת ({d} אותיות שונות)")
                elif d == 2:
                    take(3, "שתי אותיות שונות")
                else:
                    take(4, "אות אחת שונה")
        for extra in xs[n:] + ys[n:]:                            # מילה שנשמעה רק באחד הנוסחים
            if _small(extra):
                take(3, "מילה קטנה שנשמעה רק בחלק מהנוסחים")
            else:
                take(2, "מילה שנשמעה רק בחלק מהנוסחים")
    return worst, why
