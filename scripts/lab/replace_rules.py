# -*- coding: utf-8 -*-
"""כללי החלפה לכל ההקלטה — "כמו בוורד: כל X יוחלף ב-Y" (09.12.2026).

המשתמש: "מילה שחוזרת על עצמה וכל הזמן טועה... גדרה, גדירה או הגדרה — בשיעור כזה זה תמיד קדירה. אין שום סיבה
כל פעם לעבור ולתקן את זה. לא מדבר בכל מקום" — כלומר כלל של הקלטה אחת, לא של כל המערכת.

כלל: {id, from: [צורות שגויות], to: הצורה הנכונה, prefixes: האם לשמור על אותיות שימוש בתחילת המילה}.
  * התאמה היא של מילה שלמה (בלי הפיסוק שסביבה): "גדרה" מוחלפת, "הגדרות" לא.
  * עם prefixes: "הגדרה" ← "הקדירה", "ובגדרה" ← "ובקדירה". צורה שכתובה במפורש ב-from קודמת לפירוק תחילית.
  * הפיסוק שצמוד למילה נשמר: "גדרה," ← "קדירה,".

הכללים נשמרים בתיקיית ההקלטה, בקובץ כללי-החלפה.json. מחיקת כלל לא מוחקת אותו מהקובץ אלא מסמנת removed,
כדי שאפשר יהיה לבטל את מה שהוא עשה ולראות את ההיסטוריה.
"""
from __future__ import annotations

import functools
import io
import json
import os
import re
import sys
import time
import uuid

def _lock():
    """הנעילה המשותפת לכל מי שכותב לקבצי השיעור (השרת, הסנכרון לענן, שורת הפקודה): אותה נעילה כמו של תיקוני הסרגל
    (reference_corrections.RULER_LOCK), ואותו חוט יכול לקחת אותה שוב. בלי זה שני תהליכים שקוראים, משנים וכותבים יחד
    דרסו זה את זה (נמצא בביקורת 09.12)."""
    scripts = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import reference_corrections
    return reference_corrections.RULER_LOCK


def locked(fn):
    @functools.wraps(fn)
    def inner(*args, **kwargs):
        with _lock():
            return fn(*args, **kwargs)
    return inner


FILE = "כללי-החלפה.json"
PREFIX_LETTERS = "ובכלמשה"
MAX_PREFIX = 3
MIN_STEM = 3
_HEB = "א-ת"
_EDGE = re.compile(rf"^([^{_HEB}0-9]*)(.*?)([^{_HEB}0-9]*)$", re.S)
_INNER = re.compile(r"[\"'׳״ְ-ׇ]")           # גרשיים, גרש וניקוד בתוך המילה לא משנים את ההתאמה


def core(word: str) -> str:
    """המילה כפי שמשווים אותה: בלי פיסוק בקצוות, בלי ניקוד וגרשיים."""
    return _INNER.sub("", _EDGE.match(word or "").group(2))


def edges(word: str) -> str:
    """המילה בלי פיסוק בקצוות, אבל עם הגרשיים שבתוכה — כך נשמרת הצורה הנכונה (למשל רש"י)."""
    return _EDGE.match(word or "").group(2)


def is_target(plain: str, rules: list[dict]) -> bool:
    """האם המילה כבר כתובה בצורה הנכונה של אחד הכללים (לבדה, או עם עד שלוש אותיות שימוש לפניה).
    מילה כזאת לא נוגעים בה: כך "שנה ← משנה" לא הופך "משנה" ל"ממשנה", והחלה שנייה לא משנה כלום."""
    for rule in rules:
        if rule.get("removed"):
            continue
        to = _INNER.sub("", rule.get("to") or "")
        if not to:
            continue
        if plain == to:
            return True
        if rule.get("prefixes", True) and plain.endswith(to):
            head = plain[:len(plain) - len(to)]
            if 0 < len(head) <= MAX_PREFIX and all(ch in PREFIX_LETTERS for ch in head):
                return True
    return False


def split_prefix(word: str):
    """כל הדרכים לפרק מילה לתחילית של אותיות שימוש ולגוף: מהתחילית הקצרה לארוכה."""
    for n in range(1, min(MAX_PREFIX, len(word) - MIN_STEM) + 1):
        if all(ch in PREFIX_LETTERS for ch in word[:n]):
            yield word[:n], word[n:]
        else:
            break


def shared_prefix(source: str, target: str) -> str:
    """אות שימוש אחת שגם הצורה השגויה וגם הנכונה מתחילות בה ("הגדרה" / "הקדירה" ← "ה"), או "" אם אין.
    רק הצעה למשתמש: האות היא לפעמים חלק מהמילה עצמה ("מקדש" / "מקדיש"), ולכן לא חותכים אותה לבד."""
    s, t = core(source), core(target)
    if len(s) > MIN_STEM and len(t) > MIN_STEM and s[0] == t[0] and s[0] in PREFIX_LETTERS:
        return s[0]
    return ""


AUTO_STEM = 4            # ה' הידיעה יורדת לבד רק כשנשארות לפחות ארבע אותיות ("הבין" לא הופך ל"בין")


def auto_prefix(sources: list[str], target: str) -> str:
    """ה' הידיעה (או "וה") שכל הצורות השגויות וגם הנכונה מתחילות בה — יורדת לבד (09.12.2026).

    המשתמש יצר "הגדרה ← הקדירה" וציפה שגם "גדרה", "בגדרה" ו"מגדרה" יוחלפו; הכלל נשמר כפי שנכתב, ולכן לא תפס אותן
    ("לא שינה את ההחלפה בכל מקום"). ה' הידיעה כמעט אף פעם אינה חלק מהמילה. אותיות אחרות (מ, ב, ש...) הן לעיתים
    קרובות חלק מהמילה ("מקדש"), ולכן יורדות רק כשהמשתמש מסמן."""
    words = [core(w) for w in sources if core(w)] + [core(target)]
    if len(words) < 2:
        return ""
    for prefix in ("וה", "ה"):
        if all(w.startswith(prefix) and len(w) - len(prefix) >= AUTO_STEM for w in words):
            return prefix
    return ""


def normalize_pair(sources: list[str], target: str, strip: bool | None = None) -> tuple[list[str], str]:
    """מנקה כלל שהוקלד: בלי פיסוק בקצוות, בלי כפילויות, ובלי צורה שזהה ליעד.

    strip=None (ברירת המחדל) — ה' הידיעה המשותפת יורדת לבד ("הגדרה" ← "הקדירה" נשמר כ"גדרה" ← "קדירה", וכך תופס גם
        "גדרה", "בגדרה" ו"והגדרה"); כל אות אחרת נשארת.
    strip=True — המשתמש סימן שהאות הראשונה אינה חלק מהמילה: יורדת כל אות שימוש משותפת (כשיש צורה שגויה אחת).
    strip=False — הכלל נשמר בדיוק כפי שנכתב.
    """
    to = edges(target)
    cut = "" if strip is False else auto_prefix(sources, target)
    if not cut and strip and len(sources) == 1:
        cut = shared_prefix(sources[0], target)
    to = to[len(cut):]
    out: list[str] = []
    for raw in sources:
        src = core(raw)[len(cut):]
        if src and src != core(to) and src not in out:
            out.append(src)
    return out, to


def _prefixed(longer: str, shorter: str) -> bool:
    """longer היא shorter עם עד שלוש אותיות שימוש לפניה ("והיד" / "יד")."""
    if longer == shorter:
        return True
    if len(shorter) < 2 or not longer.endswith(shorter):
        return False
    head = longer[:len(longer) - len(shorter)]
    return len(head) <= MAX_PREFIX and all(ch in PREFIX_LETTERS for ch in head)


def _cond_forms(word: str) -> list[str]:
    """מילת תנאי, וגם בלי ה' הידיעה שבראשה: תנאי "היד" (כך המילה נראית בטקסט) מתאים גם ל"יד" ול"ביד"."""
    return [word, word[1:]] if word.startswith("ה") and len(word) >= 3 else [word]


def _near(cond: list[str], forms) -> bool:
    """האם אחת הצורות של המילה השכנה היא אחת ממילות התנאי, לבדה או עם אותיות שימוש לפניה ("יד" ← "היד", "שהיד").
    רק בכיוון הזה (תוקן 09.12 אחרי ביקורת): קודם גם מילת התנאי עצמה קוצרה, ותנאי על "שמאי" נתפס אחרי "מאי",
    ועל "שלמה" אחרי "למה" ו"מה". היוצא מהכלל היחיד הוא ה' הידיעה שבראש מילת התנאי."""
    return any(f and _prefixed(f, v) for f in forms for a in cond for v in _cond_forms(a))


def prev_ok(rule: dict, prev: str | None) -> bool:
    """כלל עם תנאי "רק אחרי המילה..." (09.12.2026, המשתמש: "כשיש יד, ואחרי זה צודדת — זה סולדת") חל רק כשהמילה
    הקודמת היא אחת ממילות התנאי, עם או בלי אותיות שימוש ("יד", "היד", "שהיד"). כלל בלי תנאי חל תמיד."""
    after = rule.get("after") or []
    return True if not after else bool(prev) and _near(after, [core(prev)])


def has_condition(rule: dict) -> bool:
    """כלל עם תנאי על המילה הצמודה: "רק אחרי..." (after) או "רק לפני..." (next)."""
    return bool(rule.get("after") or rule.get("next"))


def is_sure(rule: dict) -> bool:
    """רמת הכלל (09.12.2026, בקשת המשתמש): "ודאי" — מחליף לבד (ברירת המחדל, וכל הכללים הישנים);
    "אחוזים גבוהים" (sure=False) — לא מחליף לבד, רק מציע, והמשתמש מאשר."""
    return rule.get("sure", True) is not False


def effective(rules: list[dict]) -> list[dict]:
    """הכללים כפי שהם חלים בפועל (09.12.2026): כלל חדש שאחת הצורות השגויות שלו היא הצורה ה"נכונה" של כלל ישן —
    הכלל הישן מוביל ליעד הסופי. המשתמש יצר "תטוא ← תתוא" ואחר כך "תתוא ← תתואה": עכשיו גם "תטוא" וגם "תתוא"
    נעשות "תתואה". (קודם "תתוא" נחשבה "כבר נכונה" בגלל הכלל הישן, ולא הוחלפה.) כלל עם תנאי אינו חלק משרשרת."""
    active = [r for r in rules if not r.get("removed")]
    by_source: dict = {}
    for r in active:
        if has_condition(r):
            continue
        for f in r.get("from") or []:
            by_source.setdefault(f, r)                              # הכלל הראשון קובע, כמו בהחלפה ישירה (שיעור לפני קבוע)
    out = []
    for r in active:
        final, seen = r.get("to") or "", set()
        for _ in range(0 if has_condition(r) else 6):
            key = _INNER.sub("", final)
            nxt = by_source.get(key)
            if nxt is None or nxt is r or key in seen:
                break
            seen.add(key)
            final = nxt.get("to") or ""
        out.append(r if final == r.get("to") else {**r, "to": final})
    return out


def _match(plain: str, rules: list[dict]) -> str | None:
    """המילה (בלי פיסוק) אחרי הכלל הראשון שתופס אותה, או None. צורה שכתובה במפורש קודמת לפירוק אותיות שימוש."""
    for rule in rules:
        if plain in (rule.get("from") or []):
            return rule.get("to") or ""
    for rule in rules:
        if not rule.get("prefixes", True):
            continue
        sources, to = rule.get("from") or [], rule.get("to") or ""
        for prefix, stem in split_prefix(plain):
            if stem in sources:
                # ה' הידיעה לא נכפלת: "אסיר ← הסיר" הופך "האסיר" ל"הסיר", לא ל"ההסיר"
                if prefix.endswith("ה") and to.startswith("ה"):
                    prefix = prefix[:-1]
                return prefix + to
    return None


def _plain(word: str | None) -> str:
    return _INNER.sub("", _EDGE.match(word or "").group(2))


def _basic(plain: str, basic: list[dict]) -> str:
    """שלב א: הכללים בלי תנאי. מילה שכבר כתובה בצורה הנכונה של אחד מהם לא משתנה — אלא אם היא כתובה במפורש
    כצורה שגויה ("מצווה ← צווה": "מצווה" נראית כמו "מ" + הצורה הנכונה, אבל המשתמש כתב אותה בעצמו כשגויה)."""
    if not plain or (is_target(plain, basic) and not any(plain in (r.get("from") or []) for r in basic)):
        return plain
    hit = _match(plain, basic)
    return plain if hit is None else hit


def apply_word(word: str, rules: list[dict], prev: str | None = None, nxt: str | None = None, level: str = "sure") -> str:
    """מחיל את הכללים על מילה אחת (עם הפיסוק שלה). מחזיר את המילה כמו שהיא אם אף כלל לא תופס.

    prev, nxt: המילה שלפניה והמילה שאחריה בטקסט, כפי שהן כתובות — לכללים עם תנאי.
    level: "sure" — רק כללים ודאיים (כך נכתב הטקסט); "all" — גם כללים של "אחוזים גבוהים" (כך מחשבים מה להציע).

    שני שלבים (09.12.2026, אחרי מדידה על השיעור): קודם כלל עם תנאי, ואחריו הכללים בלי תנאי. בכלל עם תנאי, גם המילה
    וגם השכנה נבדקות פעמיים: כפי שנכתבו, ואחרי הכללים בלי תנאי. כך "אחרי תתאה: גובה ← גבר" תופס גם כשכתוב
    "תתאי גובה" (ויש כלל "תתאי ← תתאה"); בלי זה הוא תפס 0 מתוך 58. הצורה ה"נכונה" של כלל בלי תנאי אינה חוסמת כלל עם תנאי.
    """
    lead, body, tail = _EDGE.match(word or "").groups()
    plain = _INNER.sub("", body)
    if not plain:
        return word
    active = [r for r in rules if not r.get("removed") and (level == "all" or is_sure(r))]
    basic = effective([r for r in active if not has_condition(r)])
    fixed = _basic(plain, basic)
    cond = [r for r in active if has_condition(r)]
    if cond:
        p, n = _plain(prev), _plain(nxt)
        before = [p, _basic(p, basic)] if p else []
        behind = [n, _basic(n, basic)] if n else []
        ok = [r for r in cond if (not r.get("after") or _near(r["after"], before)) and (not r.get("next") or _near(r["next"], behind))]
        ok.sort(key=lambda r: -(bool(r.get("after")) + bool(r.get("next"))))        # שני תנאים קודמים לתנאי אחד
        for form in dict.fromkeys([plain, fixed]):
            # מילה שכבר כתובה בצורה הנכונה של הכלל לא משתנה ("שנה ← משנה" לא הופך "משנה" ל"ממשנה"), אלא אם נכתבה במפורש כשגויה
            hit = _match(form, [r for r in ok if form in (r.get("from") or []) or not is_target(form, [r])])
            if hit is not None:
                return lead + hit + tail
    return word if fixed == plain else lead + fixed + tail


def suggest_word(word: str, rules: list[dict], prev: str | None = None, nxt: str | None = None) -> str | None:
    """מה כלל של "אחוזים גבוהים" מציע לכתוב במקום המילה (None אם אין הצעה). הכלל לא מחליף לבד."""
    if all(is_sure(r) for r in rules if not r.get("removed")):
        return None
    now = apply_word(word, rules, prev, nxt)
    then = apply_word(word, rules, prev, nxt, level="all")
    return then if then != now else None


def apply_words(words: list[str], rules: list[dict], prev: str | None = None, nxt: str | None = None, level: str = "sure") -> list[str]:
    """מחיל את הכללים על רשימת מילים. כל מילה רואה את שכנותיה כפי שנכתבו (לפני ההחלפה)."""
    last = len(words) - 1
    return [apply_word(w, rules, words[i - 1] if i else prev, words[i + 1] if i < last else nxt, level) for i, w in enumerate(words)]


def apply_text(text: str, rules: list[dict], prev: str | None = None, nxt: str | None = None) -> tuple[str, int]:
    """מחיל את הכללים על טקסט שלם. מחזיר (הטקסט החדש, כמה מילים הוחלפו). רווחים ושורות נשמרים."""
    active = [r for r in rules if not r.get("removed")]
    if not active or not text:
        return text, 0
    parts = re.split(r"(\s+)", text)                                # מילים במקומות הזוגיים, רווחים באי-זוגיים
    at = [i for i, x in enumerate(parts) if x and not x.isspace()]
    new = apply_words([parts[i] for i in at], active, prev, nxt)
    count = 0
    for i, w in zip(at, new):
        if w != parts[i]:
            count += 1
            parts[i] = w
    return "".join(parts), count


def count_in(words, rules: list[dict]) -> int:
    """כמה מהמילים האלה יוחלפו (המילים לפי הסדר שלהן בטקסט, כדי שגם כלל עם תנאי ייספר)."""
    words = list(words)
    return sum(1 for a, b in zip(words, apply_words(words, rules)) if a != b)


def path_of(folder: str) -> str:
    return os.path.join(folder, FILE)


GLOBAL_DIR = "כללים-קבועים"        # ליד תיקיות ההקלטות: כללים שחלים בכל השיעורים (09.12.2026, המשתמש: "מילים פר שיעור, ומילים באופן קבוע")


def global_store(folder: str) -> str:
    """התיקייה של הכללים הקבועים: אחות של תיקיית ההקלטה. (בבדיקות על עותק זמני זו תיקייה זמנית, בלי הכללים האמיתיים.)
    תיקיית בדיקה מלאכותית (auto-test-...) יושבת ליד השיעורים האמיתיים, ולכן הכללים ה"קבועים" שלה נשמרים בתוכה."""
    folder = os.path.normpath(folder)
    if os.path.basename(folder).startswith("auto-test"):
        return os.path.join(folder, GLOBAL_DIR)
    return os.path.join(os.path.dirname(folder), GLOBAL_DIR)


def _is_global(folder: str) -> bool:
    return os.path.basename(os.path.normpath(folder)) == GLOBAL_DIR


def _own(folder: str | None, include_removed: bool = False) -> list[dict]:
    """הכללים שבקובץ של התיקייה הזאת בלבד."""
    if not folder:
        return []
    try:
        with io.open(path_of(folder), encoding="utf-8") as handle:
            rules = (json.load(handle) or {}).get("rules") or []
    except (OSError, ValueError):
        return []
    return rules if include_removed else [r for r in rules if not r.get("removed")]


TOPICS_FILE = "נושאים.json"        # בתיקיית השיעור: הנושאים שלו (גמרא, הלכה...) — לכללים "לפי נושא" (10.12.2026)


def clean_topics(topics) -> list[str]:
    """רשימת נושאים נקייה: בלי רווחים מיותרים, בלי כפילויות, עד 8."""
    out: list[str] = []
    for t in topics if isinstance(topics, list) else []:
        t = re.sub(r"\s+", " ", str(t or "")).strip()[:30]
        if t and t not in out:
            out.append(t)
    return out[:8]


def topics_of(folder: str | None) -> list[str]:
    """הנושאים של השיעור (מהקובץ נושאים.json בתיקייה שלו), או רשימה ריקה."""
    if not folder or _is_global(folder):
        return []
    try:
        with io.open(os.path.join(folder, TOPICS_FILE), encoding="utf-8") as handle:
            return clean_topics((json.load(handle) or {}).get("topics"))
    except (OSError, ValueError):
        return []


def set_topics(folder: str, topics) -> list[str]:
    """קובע את הנושאים של השיעור. כלל "לפי נושא" חל על שיעור שיש לו לפחות נושא אחד משותף איתו."""
    topics = clean_topics(topics)
    path = os.path.join(folder, TOPICS_FILE)
    tmp = f"{path}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp"
    with io.open(tmp, "w", encoding="utf-8") as handle:
        json.dump({"topics": topics, "saved": time.strftime("%Y-%m-%d %H:%M:%S")}, handle, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return topics


def applies_to(rule: dict, topics: list[str]) -> bool:
    """כלל מהכללים הקבועים חל על שיעור: כלל בלי נושאים — על כולם; כלל עם נושאים — רק על שיעור עם נושא משותף."""
    want = rule.get("topics") or []
    return not want or bool(set(want) & set(topics))


def load(folder: str | None, include_removed: bool = False, scope: str = "all") -> list[dict]:
    """הכללים שחלים על ההקלטה: קודם הכללים של השיעור, ואחריהם הכללים הקבועים (מסומנים scope="global").
    כלל קבוע "לפי נושא" (עם topics) נכלל רק כשלשיעור יש נושא משותף איתו.
    כלל של השיעור קודם לכלל קבוע לאותה צורה שגויה. scope: "all" / "lesson" / "global"."""
    if not folder:
        return []
    own = _own(folder, include_removed)
    if scope == "lesson" or _is_global(folder):
        return own
    mine = topics_of(folder)
    shared = [{**r, "scope": "global"} for r in _own(global_store(folder), include_removed) if applies_to(r, mine)]
    return shared if scope == "global" else own + shared


@locked
def renormalize(folder: str) -> list[dict]:
    """מעביר את הכללים הקיימים דרך הניקוי הנוכחי (ה' הידיעה יורדת), ומאחד כללים שנעשו אותו כלל.
    מחזיר את מה שהשתנה: [{id, before: [from, to], after: [from, to], merged_into}]. כותב רק אם משהו השתנה."""
    rules = _own(folder, include_removed=True)
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    changes = []
    for r in rules:
        if r.get("removed"):
            continue
        if not r.get("prefixes", True):
            continue                                                # כלל "בלי אות בתחילת המילה" נשאר כפי שנכתב
        src, to = normalize_pair(list(r.get("from") or []), r.get("to") or "")
        if src and to and (src != r.get("from") or to != r.get("to")):
            changes.append({"id": r.get("id"), "before": [list(r.get("from") or []), r.get("to")], "after": [src, to]})
            r.setdefault("typed", {"from": list(r.get("from") or []), "to": r.get("to")})     # מה שהמשתמש הקליד נשמר
            r["from"], r["to"], r["updated"] = src, to, now
    seen: dict = {}
    for r in rules:
        if r.get("removed"):
            continue
        key = merge_key(r)
        first = seen.get(key)
        if first is None:
            seen[key] = r
            continue
        added = [s for s in r.get("from") or [] if s not in first["from"]]
        first["from"] += added
        first.setdefault("merged", []).append({"id": r.get("id"), "from": added})
        first["updated"] = now
        r["removed"], r["merged_into"] = now, first.get("id")
        changes.append({"id": r.get("id"), "merged_into": first.get("id"), "before": [list(r.get("from") or []), r.get("to")]})
    if changes:
        _save(folder, rules)
    return changes


def revision(folder: str | None) -> int:
    """מספר שעולה בכל שינוי בכללים (הוספה, איחוד, ביטול) — כדי שהסרגל והלוחות יידעו שצריך לספור מחדש."""
    if not folder:
        return 0
    own = _own_revision(folder)
    return own if _is_global(folder) else own + _own_revision(global_store(folder))      # גם כלל קבוע משנה את הסרגל


def _own_revision(folder: str) -> int:
    try:
        with io.open(path_of(folder), encoding="utf-8") as handle:
            return int((json.load(handle) or {}).get("rev") or 0)
    except (OSError, ValueError):
        return 0


def _save(folder: str, rules: list[dict]) -> None:
    tmp = f"{path_of(folder)}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp"            # שם משלו לכל כתיבה
    with io.open(tmp, "w", encoding="utf-8") as handle:
        json.dump({"rules": rules, "rev": _own_revision(folder) + 1, "saved": time.strftime("%Y-%m-%d %H:%M:%S")},
                  handle, ensure_ascii=False, indent=1)
    for attempt in range(8):                                        # בחלונות ההחלפה נכשלת כשמישהו קורא את הקובץ באותו רגע
        try:
            os.replace(tmp, path_of(folder))
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.05 * (attempt + 1))


def merge_key(rule: dict) -> tuple:
    """שני כללים הם "אותו כלל" (ומתאחדים) רק כשהכול שווה חוץ מהצורות השגויות: היעד, אותיות השימוש, התנאים, הנושאים
    והרמה. (merge_key(...)[:5] — הכול חוץ מהרמה.)"""
    return (rule.get("to"), bool(rule.get("prefixes", True)), tuple(sorted(rule.get("after") or [])),
            tuple(sorted(rule.get("next") or [])), tuple(sorted(rule.get("topics") or [])), is_sure(rule))


def _cond_words(words) -> list[str]:
    return sorted({core(a) for a in (words or []) if core(a)})


@locked
def add(folder: str, sources: list[str], target: str, prefixes: bool = True, via: str = "desktop",
        rule_id: str | None = None, asis: bool = False, after: list[str] | None = None, scope: str = "lesson",
        nxt: list[str] | None = None, sure: bool = True, topics: list[str] | None = None) -> dict:
    """מוסיף כלל. כלל עם אותו מזהה (שליחה חוזרת מהטלפון) לא נוסף שוב. צורות שכבר בכלל אחר עם אותו יעד מתאחדות אליו.
    after / nxt: תנאי על המילה שלפני / שאחרי. sure=False: כלל של "אחוזים גבוהים" (מציע, לא מחליף לבד)."""
    # asis: מי ששלח כבר החליט (הטלפון או דף השמיעה, שבהם המשתמש רואה מתג) — הכלל נשמר כפי שהגיע.
    # בלי asis (גרסה ישנה של האפליקציה, או שורת הפקודה): ה' הידיעה המשותפת יורדת לבד.
    sources, target = normalize_pair(list(sources or []), target, strip=False if (asis or not prefixes) else None)
    if not sources or not target:
        raise ValueError("כלל החלפה צריך לפחות צורה שגויה אחת, וצורה נכונה ששונה ממנה")
    after = _cond_words(after)                                      # תנאי: רק אחרי אחת מהמילים האלה
    nxt = _cond_words(nxt)                                          # תנאי: רק לפני אחת מהמילים האלה
    topics = clean_topics(topics) if scope == "global" else []    # כלל קבוע "לפי נושא": רק בשיעורים עם הנושאים האלה
    probe = {"to": target, "prefixes": bool(prefixes), "after": after, "next": nxt, "sure": bool(sure), "topics": topics}
    if scope == "global" and not _is_global(folder):                # כלל קבוע: נשמר בתיקיית הכללים הקבועים, ולא בשיעור
        folder = global_store(folder)
        os.makedirs(folder, exist_ok=True)
    rules = _own(folder, include_removed=True)
    if rule_id:
        hit = next((r for r in rules if r.get("id") == rule_id or any(m.get("id") == rule_id for m in r.get("merged") or [])), None)
        if hit:
            return hit
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    # צורה שגויה שכבר שייכת לכלל אחר עם צורה נכונה אחרת: הכלל החדש קובע, והצורה יוצאת מהישן
    # (בלי להתחשב ברמה: שני כללים לאותה צורה, אחד "ודאי" ואחד "אחוזים גבוהים", הם סתירה שקטה — האחרון שנשמר קובע.)
    losers: list = []
    for other in rules:
        if other.get("removed") or (other.get("to") == target and is_sure(other) == bool(sure)):
            continue                                                # אותו יעד ואותה רמה: מתאחדים (או שני כללים שחיים יחד)
        if merge_key({**other, "to": target, "prefixes": prefixes})[:5] != merge_key(probe)[:5]:
            continue                                                # תנאים אחרים: כלל אחר
        left = [s for s in other.get("from") or [] if s not in sources]
        if len(left) != len(other.get("from") or []):
            losers.append((other, [s for s in other.get("from") or [] if s not in left]))
            other["from"], other["updated"] = left, now
            if not left:
                other["removed"] = now

    def record(final_id: str) -> None:
        # מה עבר, ולאיזה כלל — נשמר על הכלל הישן (10.12.2026: כלל ודאי "מרשל" התרוקן בשקט כשנוצר מהטלפון כלל של
        # "אחוזים גבוהים" על אותה מילה, ואי אפשר היה לדעת מה קרה לו)
        for other, moved in losers:
            other.setdefault("moved", []).append({"forms": moved, "to_rule": final_id, "at": now, "sure": bool(sure)})
            if other.get("removed"):
                other["replaced_by"] = final_id
    same = next((r for r in rules if not r.get("removed") and merge_key(r) == merge_key(probe)), None)
    if same:
        added = [s for s in sources if s not in same["from"]]
        same["from"] = same["from"] + added
        same["updated"] = now
        if rule_id:                                                # כדי שביטול מהטלפון, לפי המזהה שלו, ימצא את מה שהוסיף
            same.setdefault("merged", []).append({"id": rule_id, "from": added})
        record(same["id"])
        _save(folder, rules)
        return same
    rule = {"id": rule_id or uuid.uuid4().hex[:12], "from": sources, "to": target, "prefixes": bool(prefixes),
            "via": via, "created": time.strftime("%Y-%m-%d %H:%M:%S")}
    if after:
        rule["after"] = after
    if nxt:
        rule["next"] = nxt
    if not sure:
        rule["sure"] = False
    if topics:
        rule["topics"] = topics
    rules.append(rule)
    record(rule["id"])
    _save(folder, rules)
    return rule


def find(folder: str, rule_id: str) -> tuple[str, dict] | None:
    """הכלל הפעיל עם המזהה הזה, והתיקייה שבה הוא שמור (השיעור, או הכללים הקבועים)."""
    stores = [folder] if _is_global(folder) else [folder, global_store(folder)]
    for store in stores:
        hit = next((r for r in _own(store) if r.get("id") == rule_id), None)
        if hit:
            return store, hit
    return None


@locked
def update(folder: str, rule_id: str, sources: list[str], target: str, prefixes: bool = True, after: list[str] | None = None,
           nxt: list[str] | None = None, sure: bool = True, scope: str | None = None, via: str = "desktop",
           seen: list[str] | None = None, topics: list[str] | None = None) -> dict:
    """עריכה של כלל קיים (09.12.2026, בקשת המשתמש: "יהיה גם עריכה, הוספה, מחיקה"): הצורות השגויות, הצורה הנכונה,
    התנאים, הרמה, והאם הוא קבוע. המזהה נשאר, והכלל נכתב כפי שנשלח (מה שהמשתמש רואה במסך העריכה הוא מה שנשמר).
    scope: "lesson" / "global" מעביר את הכלל בין השיעור לכללים הקבועים; None משאיר אותו במקומו.
    צורה שגויה שהייתה שייכת לכלל אחר עם אותם תנאים עוברת לכלל הזה. מחזיר את הכלל, עם scope.
    seen: הצורות שהמסך הציג כשהעריכה התחילה (מהטלפון). צורה שנוספה לכלל בינתיים (כלל חדש שהתאחד אליו באותו סנכרון)
    ואינה ב-seen לא נמחקת: המשתמש לא ראה אותה, ולכן לא הוריד אותה."""
    found = find(folder, rule_id)
    if not found:
        raise KeyError("אין כלל כזה")
    store, _old = found
    to = edges(target)
    src: list[str] = []
    for raw in sources or []:
        w = core(raw)
        if w and w != core(to) and w not in src:
            src.append(w)
    if not src or not to:
        raise ValueError("כלל החלפה צריך לפחות צורה שגויה אחת, וצורה נכונה ששונה ממנה")
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    target_store = store
    if scope in ("lesson", "global") and not _is_global(folder):
        target_store = global_store(folder) if scope == "global" else folder
    rules = _own(store, include_removed=True)
    rule = next(r for r in rules if r.get("id") == rule_id and not r.get("removed"))
    if seen is not None:
        shown = {core(x) for x in seen}
        src += [f for f in rule.get("from") or [] if f not in shown and f not in src and f != core(to)]
    fresh = {"id": rule_id, "from": src, "to": to, "prefixes": bool(prefixes), "via": rule.get("via", via),
             "created": rule.get("created", now), "updated": now, "edits": int(rule.get("edits") or 0) + 1}
    if _cond_words(after):
        fresh["after"] = _cond_words(after)
    if _cond_words(nxt):
        fresh["next"] = _cond_words(nxt)
    if not sure:
        fresh["sure"] = False
    lands_global = _is_global(target_store)
    keep_topics = clean_topics(topics) if topics is not None else list(rule.get("topics") or [])
    if lands_global and keep_topics:                              # הנושאים נשמרים רק בכלל קבוע
        fresh["topics"] = keep_topics
    # תוספות שאוחדו לכלל (לפי מזהה, לביטול מהטלפון): נשארות רק צורות שעדיין בכלל
    merged = [{**m, "from": [f for f in m.get("from") or [] if f in src]} for m in rule.get("merged") or []]
    merged = [m for m in merged if m["from"]]
    if merged:
        fresh["merged"] = merged
    if target_store == store:
        rules[rules.index(rule)] = fresh
    else:                                                           # מעבר שיעור ↔ קבוע: קודם כותבים ביעד, ואז מסמנים במקור
        os.makedirs(target_store, exist_ok=True)
        there = [r for r in _own(target_store, include_removed=True) if r.get("id") != rule_id]
        _steal(there, fresh, now)
        there.append(fresh)
        _save(target_store, there)
        rule["removed"], rule["moved_to"] = now, "global" if _is_global(target_store) else "lesson"
        _save(store, rules)
        return {**fresh, **({"scope": "global"} if _is_global(target_store) else {})}
    _steal(rules, fresh, now)
    _save(store, rules)
    return {**fresh, **({"scope": "global"} if _is_global(store) else {})}


def _steal(rules: list[dict], mine: dict, now: str) -> None:
    """צורה שגויה שכלל אחר (עם אותם תנאים ואותה רמה) מחזיק — עוברת לכלל הזה. כלל שהתרוקן מבוטל."""
    for other in rules:
        if other is mine or other.get("removed") or other.get("id") == mine.get("id"):
            continue
        if merge_key({**other, "to": mine["to"], "prefixes": mine["prefixes"]})[:5] != merge_key(mine)[:5]:
            continue                                                # אותם תנאים; הרמה לא משנה (ראו add)
        left = [f for f in other.get("from") or [] if f not in mine["from"]]
        if len(left) != len(other.get("from") or []):
            # מה עבר, ולאיזה כלל — נשמר על הכלל הישן (10.12.2026: כלל ודאי "מרשל" התרוקן בשקט כשנוצר כלל של "אחוזים
            # גבוהים" על אותה מילה, ואי אפשר היה לדעת מה קרה לו)
            moved = [f for f in other.get("from") or [] if f not in left]
            other.setdefault("moved", []).append({"forms": moved, "to_rule": mine.get("id"), "at": now, "sure": is_sure(mine)})
            other["from"], other["updated"] = left, now
            if not left:
                other["removed"] = now
                other["replaced_by"] = mine.get("id")


@locked
def remove(folder: str, rule_id: str) -> dict | None:
    """מסמן כלל כמבוטל (לא מוחק אותו מהקובץ). מחזיר את הכלל, או None אם אין כזה. מחפש בשיעור, ואחר כך בכללים הקבועים."""
    rules = _own(folder, include_removed=True)
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    hit = next((r for r in rules if r.get("id") == rule_id and not r.get("removed")), None)
    if hit:
        hit["removed"] = now
        _save(folder, rules)
        # אותו מזהה פעיל גם בכללים הקבועים (מעבר שיעור ↔ קבוע שנקטע באמצע): מבטלים גם שם
        if not _is_global(folder) and os.path.isdir(global_store(folder)):
            there = _own(global_store(folder), include_removed=True)
            twin = next((r for r in there if r.get("id") == rule_id and not r.get("removed")), None)
            if twin:
                twin["removed"] = now
                _save(global_store(folder), there)
        return hit
    # מזהה של תוספת שאוחדה לכלל קיים: מורידים רק את הצורות שהיא הוסיפה
    for rule in rules:
        part = next((m for m in rule.get("merged") or [] if m.get("id") == rule_id), None)
        if part is None or rule.get("removed"):
            continue
        rule["from"] = [s for s in rule["from"] if s not in (part.get("from") or [])]
        rule["merged"] = [m for m in rule["merged"] if m.get("id") != rule_id]
        rule["updated"] = now
        if not rule["from"]:
            rule["removed"] = now
        _save(folder, rules)
        return {**rule, "from": list(part.get("from") or [])}
    if not _is_global(folder) and os.path.isdir(global_store(folder)):
        gone = remove(global_store(folder), rule_id)
        return {**gone, "scope": "global"} if gone else None
    return None


# ---------------------------------------------------------------- שימוש מהמחשב
def main(argv: list[str] | None = None) -> int:
    """ניהול הכללים של הקלטה מהמחשב, והפקת טקסט אחרי ההחלפות.

        python scripts/lab/replace_rules.py --folder <תיקיית ההקלטה> --list
        python scripts/lab/replace_rules.py --folder <תיקייה> --add "גדרה,גדירה" "קדירה"
        python scripts/lab/replace_rules.py --folder <תיקייה> --remove <מזהה>
        python scripts/lab/replace_rules.py --folder <תיקייה> --apply <קובץ טקסט> [--out <קובץ חדש>]
    """
    import argparse
    parser = argparse.ArgumentParser(description="כללי החלפה לכל ההקלטה")
    parser.add_argument("--folder", required=True, help="תיקיית ההקלטה (זו שבה דף השמיעה)")
    parser.add_argument("--list", action="store_true", help="להציג את הכללים")
    parser.add_argument("--add", nargs=2, metavar=("שגויות", "נכונה"), help="כלל חדש: צורות שגויות (עם פסיק ביניהן), והצורה הנכונה")
    parser.add_argument("--no-prefixes", action="store_true", help="עם --add: בלי אותיות שימוש בתחילת המילה")
    parser.add_argument("--global", dest="glob", action="store_true", help="עם --add: כלל קבוע, לכל השיעורים")
    parser.add_argument("--after", metavar="מילה", help="עם --add: רק אחרי המילה הזאת")
    parser.add_argument("--remove", metavar="מזהה", help="לבטל כלל")
    parser.add_argument("--apply", metavar="קובץ", help="להחיל את הכללים על קובץ טקסט ולהדפיס כמה מילים הוחלפו")
    parser.add_argument("--out", metavar="קובץ", help="עם --apply: לשמור את הטקסט החדש כאן (הקובץ המקורי לא משתנה)")
    args = parser.parse_args(argv)
    if not os.path.isdir(args.folder):
        print("אין תיקייה כזאת:", args.folder)
        return 2
    if args.add:
        rule = add(args.folder, [w.strip() for w in args.add[0].split(",") if w.strip()], args.add[1], prefixes=not args.no_prefixes,
                   after=[args.after] if args.after else None, scope="global" if args.glob else "lesson")
        print(f"נוסף: {', '.join(rule['from'])} ← {rule['to']}  (מזהה {rule['id']})")
    if args.remove:
        gone = remove(args.folder, args.remove)
        print("בוטל:" if gone else "אין כלל כזה:", (", ".join(gone["from"]) + " ← " + gone["to"]) if gone else args.remove)
    if args.apply:
        with io.open(args.apply, encoding="utf-8") as handle:
            text = handle.read()
        new, count = apply_text(text, load(args.folder))
        print(f"הוחלפו {count} מילים מתוך {len(text.split())}")
        if args.out:
            with io.open(args.out, "w", encoding="utf-8") as handle:
                handle.write(new)
            print("נשמר:", args.out)
    if args.list or not (args.add or args.remove or args.apply):
        rules = load(args.folder)
        print(f"כללים בתוקף: {len(rules)}")
        for r in rules:
            print(f"  {r['id']}: " + (f"אחרי {', '.join(r['after'])}: " if r.get("after") else "") + f"{', '.join(r['from'])} ← {r['to']}"
                  + ("  (קבוע)" if r.get("scope") == "global" else "") + ("" if r.get("prefixes", True) else "  (בלי אותיות שימוש)")
                  + f"  · {r.get('via', '')} · {r.get('created', '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
