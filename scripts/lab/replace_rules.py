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


def split_prefix(word: str):
    """כל הדרכים לפרק מילה לתחילית של אותיות שימוש ולגוף: מהתחילית הקצרה לארוכה."""
    for n in range(1, min(MAX_PREFIX, len(word) - MIN_STEM) + 1):
        if all(ch in PREFIX_LETTERS for ch in word[:n]):
            yield word[:n], word[n:]
        else:
            break


def normalize_pair(sources: list[str], target: str) -> tuple[list[str], str]:
    """מנקה כלל שהוקלד: בלי פיסוק, בלי כפילויות, ובלי צורה שזהה ליעד.

    אם הצורה השגויה והיעד מתחילים באותה אות שימוש ("הגדרה" ← "הקדירה"), האות מוסרת משניהם ("גדרה" ← "קדירה"),
    כדי שהכלל יתפוס גם "בגדרה" ו"שהגדרה".
    """
    to = core(target)
    out: list[str] = []
    for raw in sources:
        src = core(raw)
        if not src:
            continue
        s, t = src, to
        while (len(s) > MIN_STEM and len(t) > MIN_STEM and s[0] == t[0] and s[0] in PREFIX_LETTERS and len(sources) == 1):
            s, t = s[1:], t[1:]
        if len(sources) == 1:
            to = t
        if s and s != to and s not in out:
            out.append(s)
    return out, to


def apply_word(word: str, rules: list[dict]) -> str:
    """מחיל את הכללים על מילה אחת (עם הפיסוק שלה). מחזיר את המילה כמו שהיא אם אף כלל לא תופס."""
    lead, body, tail = _EDGE.match(word or "").groups()
    plain = _INNER.sub("", body)
    if not plain:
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
                return lead + prefix + to + tail
    return word


def apply_text(text: str, rules: list[dict]) -> tuple[str, int]:
    """מחיל את הכללים על טקסט שלם. מחזיר (הטקסט החדש, כמה מילים הוחלפו). רווחים ושורות נשמרים."""
    active = [r for r in rules if not r.get("removed")]
    if not active or not text:
        return text, 0
    count = 0

    def swap(match):
        nonlocal count
        new = apply_word(match.group(0), active)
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


def load(folder: str | None, include_removed: bool = False) -> list[dict]:
    if not folder:
        return []
    try:
        with io.open(path_of(folder), encoding="utf-8") as handle:
            rules = (json.load(handle) or {}).get("rules") or []
    except (OSError, ValueError):
        return []
    return rules if include_removed else [r for r in rules if not r.get("removed")]


def _save(folder: str, rules: list[dict]) -> None:
    tmp = path_of(folder) + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as handle:
        json.dump({"rules": rules, "saved": time.strftime("%Y-%m-%d %H:%M:%S")}, handle, ensure_ascii=False, indent=1)
    os.replace(tmp, path_of(folder))


def add(folder: str, sources: list[str], target: str, prefixes: bool = True, via: str = "desktop",
        rule_id: str | None = None) -> dict:
    """מוסיף כלל. כלל עם אותו מזהה (שליחה חוזרת מהטלפון) לא נוסף שוב. צורות שכבר בכלל אחר עם אותו יעד מתאחדות אליו."""
    sources, target = normalize_pair(list(sources or []), target)
    if not sources or not target:
        raise ValueError("כלל החלפה צריך לפחות צורה שגויה אחת, וצורה נכונה ששונה ממנה")
    rules = load(folder, include_removed=True)
    if rule_id:
        hit = next((r for r in rules if r.get("id") == rule_id), None)
        if hit:
            return hit
    same = next((r for r in rules if not r.get("removed") and r.get("to") == target and bool(r.get("prefixes", True)) == prefixes), None)
    if same:
        same["from"] = same["from"] + [s for s in sources if s not in same["from"]]
        same["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
        _save(folder, rules)
        return same
    rule = {"id": rule_id or uuid.uuid4().hex[:12], "from": sources, "to": target, "prefixes": bool(prefixes),
            "via": via, "created": time.strftime("%Y-%m-%d %H:%M:%S")}
    rules.append(rule)
    _save(folder, rules)
    return rule


def remove(folder: str, rule_id: str) -> dict | None:
    """מסמן כלל כמבוטל (לא מוחק אותו מהקובץ). מחזיר את הכלל, או None אם אין כזה."""
    rules = load(folder, include_removed=True)
    hit = next((r for r in rules if r.get("id") == rule_id and not r.get("removed")), None)
    if not hit:
        return None
    hit["removed"] = time.strftime("%Y-%m-%d %H:%M:%S")
    _save(folder, rules)
    return hit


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
    parser.add_argument("--remove", metavar="מזהה", help="לבטל כלל")
    parser.add_argument("--apply", metavar="קובץ", help="להחיל את הכללים על קובץ טקסט ולהדפיס כמה מילים הוחלפו")
    parser.add_argument("--out", metavar="קובץ", help="עם --apply: לשמור את הטקסט החדש כאן (הקובץ המקורי לא משתנה)")
    args = parser.parse_args(argv)
    if not os.path.isdir(args.folder):
        print("אין תיקייה כזאת:", args.folder)
        return 2
    if args.add:
        rule = add(args.folder, [w.strip() for w in args.add[0].split(",") if w.strip()], args.add[1], prefixes=not args.no_prefixes)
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
            print(f"  {r['id']}: {', '.join(r['from'])} ← {r['to']}" + ("" if r.get("prefixes", True) else "  (בלי אותיות שימוש)")
                  + f"  · {r.get('via', '')} · {r.get('created', '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
