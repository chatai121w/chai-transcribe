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

import io
import json
import os
import re
import time
import uuid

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


def prev_ok(rule: dict, prev: str | None) -> bool:
    """כלל עם תנאי "רק אחרי המילה..." (09.12.2026, המשתמש: "כשיש יד, ואחרי זה צודדת — זה סולדת") חל רק כשהמילה
    הקודמת היא אחת ממילות התנאי, עם או בלי אותיות שימוש ("יד", "היד", "שהיד"). כלל בלי תנאי חל תמיד."""
    after = rule.get("after") or []
    if not after:
        return True
    if not prev:
        return False
    p = core(prev)
    return bool(p) and any(_prefixed(p, a) or _prefixed(a, p) for a in after)


def effective(rules: list[dict]) -> list[dict]:
    """הכללים כפי שהם חלים בפועל (09.12.2026): כלל חדש שאחת הצורות השגויות שלו היא הצורה ה"נכונה" של כלל ישן —
    הכלל הישן מוביל ליעד הסופי. המשתמש יצר "תטוא ← תתוא" ואחר כך "תתוא ← תתואה": עכשיו גם "תטוא" וגם "תתוא"
    נעשות "תתואה". (קודם "תתוא" נחשבה "כבר נכונה" בגלל הכלל הישן, ולא הוחלפה.)"""
    active = [r for r in rules if not r.get("removed")]
    by_source: dict = {}
    for r in active:
        if r.get("after"):
            continue                                                # כלל עם תנאי אינו חלק משרשרת
        for f in r.get("from") or []:
            by_source[f] = r
    out = []
    for r in active:
        final, seen = r.get("to") or "", set()
        for _ in range(0 if r.get("after") else 6):
            key = _INNER.sub("", final)
            nxt = by_source.get(key)
            if nxt is None or nxt is r or key in seen:
                break
            seen.add(key)
            final = nxt.get("to") or ""
        out.append(r if final == r.get("to") else {**r, "to": final})
    return out


def apply_word(word: str, rules: list[dict], prev: str | None = None) -> str:
    """מחיל את הכללים על מילה אחת (עם הפיסוק שלה). מחזיר את המילה כמו שהיא אם אף כלל לא תופס.
    prev: המילה שלפניה בטקסט — לכללים עם תנאי "רק אחרי המילה..."."""
    lead, body, tail = _EDGE.match(word or "").groups()
    plain = _INNER.sub("", body)
    rules = [r for r in effective(rules) if prev_ok(r, prev)]
    if not plain or is_target(plain, rules):
        return word
    for rule in rules:
        if rule.get("removed"):
            continue
        sources, to = rule.get("from") or [], rule.get("to") or ""
        if plain in sources:
            return lead + to + tail
    for rule in rules:
        if rule.get("removed") or not rule.get("prefixes", True):
            continue
        sources, to = rule.get("from") or [], rule.get("to") or ""
        for prefix, stem in split_prefix(plain):
            if stem in sources:
                # ה' הידיעה לא נכפלת: "אסיר ← הסיר" הופך "האסיר" ל"הסיר", לא ל"ההסיר"
                if prefix.endswith("ה") and to.startswith("ה"):
                    prefix = prefix[:-1]
                return lead + prefix + to + tail
    return word


def apply_text(text: str, rules: list[dict], prev: str | None = None) -> tuple[str, int]:
    """מחיל את הכללים על טקסט שלם. מחזיר (הטקסט החדש, כמה מילים הוחלפו). רווחים ושורות נשמרים."""
    active = [r for r in rules if not r.get("removed")]
    if not active or not text:
        return text, 0
    count = 0
    before = prev                                                   # המילה שלפני, לכללים עם תנאי "רק אחרי המילה..."

    def swap(match):
        nonlocal count, before
        new = apply_word(match.group(0), active, before)
        before = match.group(0)
        if new != match.group(0):
            count += 1
        return new

    return re.sub(r"\S+", swap, text), count


def count_in(words, rules: list[dict]) -> int:
    """כמה מהמילים האלה יוחלפו."""
    return sum(1 for w in words if apply_word(w, rules) != w)


# ---------------------------------------------------------------- שמירה בתיקיית ההקלטה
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


def load(folder: str | None, include_removed: bool = False, scope: str = "all") -> list[dict]:
    """הכללים שחלים על ההקלטה: קודם הכללים של השיעור, ואחריהם הכללים הקבועים (מסומנים scope="global").
    כלל של השיעור קודם לכלל קבוע לאותה צורה שגויה. scope: "all" / "lesson" / "global"."""
    if not folder:
        return []
    own = _own(folder, include_removed)
    if scope == "lesson" or _is_global(folder):
        return own
    shared = [{**r, "scope": "global"} for r in _own(global_store(folder), include_removed)]
    return shared if scope == "global" else own + shared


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
        key = (r.get("to"), bool(r.get("prefixes", True)), tuple(sorted(r.get("after") or [])))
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
    tmp = path_of(folder) + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as handle:
        json.dump({"rules": rules, "rev": _own_revision(folder) + 1, "saved": time.strftime("%Y-%m-%d %H:%M:%S")},
                  handle, ensure_ascii=False, indent=1)
    os.replace(tmp, path_of(folder))


def add(folder: str, sources: list[str], target: str, prefixes: bool = True, via: str = "desktop",
        rule_id: str | None = None, asis: bool = False, after: list[str] | None = None, scope: str = "lesson") -> dict:
    """מוסיף כלל. כלל עם אותו מזהה (שליחה חוזרת מהטלפון) לא נוסף שוב. צורות שכבר בכלל אחר עם אותו יעד מתאחדות אליו."""
    # asis: מי ששלח כבר החליט (הטלפון או דף השמיעה, שבהם המשתמש רואה מתג) — הכלל נשמר כפי שהגיע.
    # בלי asis (גרסה ישנה של האפליקציה, או שורת הפקודה): ה' הידיעה המשותפת יורדת לבד.
    sources, target = normalize_pair(list(sources or []), target, strip=False if (asis or not prefixes) else None)
    if not sources or not target:
        raise ValueError("כלל החלפה צריך לפחות צורה שגויה אחת, וצורה נכונה ששונה ממנה")
    after = sorted({core(a) for a in (after or []) if core(a)})     # תנאי: רק אחרי אחת מהמילים האלה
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
    for other in rules:
        if other.get("removed") or other.get("to") == target or sorted(other.get("after") or []) != after:
            continue
        left = [s for s in other.get("from") or [] if s not in sources]
        if len(left) != len(other.get("from") or []):
            other["from"], other["updated"] = left, now
            if not left:
                other["removed"] = now
    same = next((r for r in rules if not r.get("removed") and r.get("to") == target and bool(r.get("prefixes", True)) == prefixes
                 and sorted(r.get("after") or []) == after), None)
    if same:
        added = [s for s in sources if s not in same["from"]]
        same["from"] = same["from"] + added
        same["updated"] = now
        if rule_id:                                                # כדי שביטול מהטלפון, לפי המזהה שלו, ימצא את מה שהוסיף
            same.setdefault("merged", []).append({"id": rule_id, "from": added})
        _save(folder, rules)
        return same
    rule = {"id": rule_id or uuid.uuid4().hex[:12], "from": sources, "to": target, "prefixes": bool(prefixes),
            "via": via, "created": time.strftime("%Y-%m-%d %H:%M:%S")}
    if after:
        rule["after"] = after
    rules.append(rule)
    _save(folder, rules)
    return rule


def remove(folder: str, rule_id: str) -> dict | None:
    """מסמן כלל כמבוטל (לא מוחק אותו מהקובץ). מחזיר את הכלל, או None אם אין כזה. מחפש בשיעור, ואחר כך בכללים הקבועים."""
    rules = _own(folder, include_removed=True)
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    hit = next((r for r in rules if r.get("id") == rule_id and not r.get("removed")), None)
    if hit:
        hit["removed"] = now
        _save(folder, rules)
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
