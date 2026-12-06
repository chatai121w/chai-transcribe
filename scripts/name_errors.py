# -*- coding: utf-8 -*-
"""כמה מהשגיאות בתמלול הן שמות של מפרשים, ספרים ותנאים או אמוראים (06.12.2026).

השלב הראשון בתוכנית שבדוח "מונחים וטקסטים תורניים לשיפור התמלול": לפני שבונים רשימות שמות,
לבדוק כמה מילים בכלל אפשר להרוויח מהן. מיישר כל שיעור מילה מול מילה (אותו יישור של הציון),
וסופר לכל קבוצת שמות: כמה פעמים השמות מופיעים בתמלול הייחוס, כמה מהם יצאו שגויים, ואיזה חלק
הם מכלל מילות הייחוס השגויות. זו התקרה: גם רשימת שמות מושלמת לא תחזיר יותר מזה.

    python scripts/name_errors.py --label מאומן-שני
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import os
import sys

from rapidfuzz.distance import Levenshtein

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from regression_check import normalise  # noqa: E402

ROOT = os.path.join(HERE, "benchmark_private", "daf-yomi-test24")
PREFIXES = "והבלמשכד"

COMMENTATORS = """רש"י תוספות תוס' רמב"ם רמב"ן רשב"א ריטב"א ר"ן רא"ש רי"ף מהרש"א מהר"ם מהרש"ל רמ"א ש"ך ט"ז מג"א
משנה_ברורה משנ"ב מ"ב שולחן_ערוך שו"ע טור בית_יוסף ב"י קצות_החושן קצוה"ח נתיבות_המשפט נתה"מ פני_יהושע רע"א
חתם_סופר חת"ס שערי_יושר קובץ_שיעורים אבי_עזרי חזון_איש חזו"א גר"א הגר"א ערוך_השולחן מאירי ר"ח רבנו_חננאל
נמוקי_יוסף נמו"י מרדכי מנחת_חינוך שיטה_מקובצת אור_שמח משנה_למלך מגיד_משנה כסף_משנה לחם_משנה ראב"ד
ירושלמי תוספתא מכילתא זוהר בה"ג רבנו_תם ר"ת ריב"א ריצב"א מהרי"ט פנ"י שטמ"ק רשב"ם""".split()

SAGES = """רבא אביי שמואל יוחנן לקיש הונא חסדא נחמן פפא אשי זירא אמי אסי יהודה מאיר עקיבא ישמעאל טרפון אליעזר
יהושע גמליאל שמעון יוסי חייא אושעיא ששת יוסף כהנא אלעזר חנינא ינאי שמאי הלל דימי רבין אבהו זביד מרימר רבינא
אחא אידי יצחק ירמיה אבין ספרא חמא שישא מנשיא עולא רמי רחבה טביומי אמימר יהושע ברונא ביבי""".split()


def lexicon(entries: list[str]) -> set[tuple[str, ...]]:
    """כל שם כרצף מילים אחרי נרמול (רש"י הופך לשתי מילים, ולכן מחפשים את הרצף כולו)."""
    return {tuple(normalise(entry.replace("_", " "))) for entry in entries} - {()}


def name_positions(ref: list[str], groups: dict[str, set[tuple[str, ...]]]) -> dict[int, str]:
    """המקומות בתמלול הייחוס שבהם מופיע שם, ולאיזו קבוצה הוא שייך. מותרת אות שימוש לפני השם."""
    found: dict[int, str] = {}
    longest = max(len(t) for words in groups.values() for t in words)
    for i in range(len(ref)):
        for size in range(longest, 0, -1):
            window = ref[i:i + size]
            if len(window) < size:
                continue
            for name, words in groups.items():
                hit = tuple(window) in words
                if not hit:
                    for cut in (1, 2):           # "והרמב"ם", "שהתוספות"
                        first = window[0]
                        if len(first) > cut + 1 and all(c in PREFIXES for c in first[:cut])                                 and (first[cut:], *window[1:]) in words:
                            hit = True
                            break
                if hit:
                    for j in range(i, i + size):
                        found.setdefault(j, name)
                    break
            else:
                continue
            break
    return found


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="מאומן-שני")
    args = parser.parse_args()
    groups = {"מפרשים וספרים": lexicon(COMMENTATORS), "תנאים ואמוראים": lexicon(SAGES)}
    seen = collections.Counter(); wrong = collections.Counter(); missed = collections.Counter()
    total_words = total_wrong = 0
    for lesson in sorted(os.listdir(ROOT)):
        folder = os.path.join(ROOT, lesson)
        saved = os.path.join(folder, f"{args.label}.json")
        if not os.path.isfile(saved) or not os.path.isfile(os.path.join(folder, "reference.txt")):
            continue
        ref = normalise(io.open(os.path.join(folder, "reference.txt"), encoding="utf-8").read())
        hyp = normalise(json.load(io.open(saved, encoding="utf-8")).get("text", ""))
        ok = [False] * len(ref)
        for tag, r0, r1, _h0, _h1 in Levenshtein.opcodes(ref, hyp):
            if tag == "equal":
                for i in range(r0, r1):
                    ok[i] = True
        total_words += len(ref); total_wrong += ok.count(False)
        positions = name_positions(ref, groups)
        for i, name in positions.items():
            seen[name] += 1
            if not ok[i]:
                wrong[name] += 1; missed[(name, ref[i])] += 1
    print(f"{args.label}: {total_words:,} מילות ייחוס, {total_wrong:,} מהן שגויות "
          f"({100 * (total_words - total_wrong) / total_words:.2f}% הצלחה)")
    for name in groups:
        share = 100 * wrong[name] / max(1, total_wrong)
        print(f"  {name}: מופיעים {seen[name]:,} פעמים, {wrong[name]:,} שגויים "
              f"({100 * (seen[name] - wrong[name]) / max(1, seen[name]):.1f}% הצלחה בשמות) · "
              f"{share:.2f}% מכלל השגיאות · תקרת הרווח: {100 * wrong[name] / total_words:.2f} נקודות")
        top = [f"{word} ×{n}" for (group, word), n in missed.most_common() if group == name][:15]
        print("    השגויים הנפוצים:", ", ".join(top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
