# -*- coding: utf-8 -*-
"""כמה אפשר להרוויח מבחירה בין שני תמלולים של אותה הקלטה — בלי מודל בתשלום.

השאלה: יש לנו שני מנועים שתמללו את אותם שיעורים. בכל מקום שהם חלוקים בו יש שתי
הצעות. אילו היה לנו "בוחר מושלם" שתמיד בוחר את ההצעה הנכונה מבין השתיים — כמה מילים
נכונות היינו מקבלים? זו התקרה של כל מנוע זיהוי מקומי וחינמי שרק בוחר בין מועמדים
(למשל מודל עברי שממלא מילה חסרה), ולכן כדאי לדעת אותה לפני שמורידים ובונים משהו.

הכלי רק קורא תמלולים שמורים ומחשב. הוא אינו שולח דבר ואינו משתמש בכרטיס המסך.

בדיקת שפיות מובנית: "לבחור תמיד את המנוע השני" חייב לתת בערך את הציון הידוע של
המנוע השני. אם לא — שיטת החישוב שבורה, והתקרה אינה אמינה.
"""
from __future__ import annotations

import argparse
import difflib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from lenient_ruler import count_correct  # noqa: E402
from regression_check import normalise  # noqa: E402

CONTEXT = 3        # כמה מילים מוסכמות לוקחים מכל צד כדי לעגן את ההשוואה לתמלול הנכון


def matches(left: list[str], right: list[str]) -> int:
    """כמה מילים משותפות לשתי הרשימות, לפי הסדר."""
    return sum(block.size for block in
               difflib.SequenceMatcher(None, left, right, autojunk=False).get_matching_blocks())


def low(blocks, place: int) -> int:
    """המקום המוקדם ביותר בתמלול הנכון שיכול להתאים למקום place בתמלול הראשי."""
    answer = 0
    for block in blocks:
        if block.a > place:
            break
        answer = block.b + min(block.size, place - block.a)
    return answer


def high(blocks, place: int) -> int:
    """המקום המאוחר ביותר בתמלול הנכון שיכול להתאים למקום place בתמלול הראשי."""
    for block in blocks:
        if place < block.a + block.size:
            return block.b + max(0, place - block.a)
    return blocks[-1].b if blocks else 0


def disagreements(main: list[str], second: list[str]) -> list[tuple[int, int, int, int]]:
    """המקומות שבהם שני התמלולים חלוקים: (התחלה וסוף בראשי, התחלה וסוף בשני)."""
    matcher = difflib.SequenceMatcher(None, main, second, autojunk=False)
    return [(i1, i2, j1, j2) for tag, i1, i2, j1, j2 in matcher.get_opcodes() if tag != "equal"]


def lesson_ceiling(reference: list[str], main: list[str], second: list[str]) -> dict:
    """מה שווה כל מדיניות בחירה בשיעור אחד, במילים נכונות מעבר לתמלול הראשי."""
    blocks = difflib.SequenceMatcher(None, main, reference, autojunk=False).get_matching_blocks()
    perfect = always_second = helped = harmed = same = words_in_dispute = 0
    spots = disagreements(main, second)
    for i1, i2, j1, j2 in spots:
        before = main[max(0, i1 - CONTEXT):i1]
        after = main[i2:i2 + CONTEXT]
        truth = reference[low(blocks, max(0, i1 - CONTEXT)):high(blocks, min(len(main), i2 + CONTEXT))]
        score_main = matches(before + main[i1:i2] + after, truth)
        score_second = matches(before + second[j1:j2] + after, truth)
        gain = score_second - score_main
        always_second += gain
        perfect += max(0, gain)
        helped += gain > 0
        harmed += gain < 0
        same += gain == 0
        words_in_dispute += max(i2 - i1, j2 - j1)
    base = count_correct(reference, main)
    return {"words": len(reference), "main": base, "second": count_correct(reference, second),
            "spots": len(spots), "words_in_dispute": words_in_dispute,
            "second_right": helped, "main_right": harmed, "neither_better": same,
            "always_second": base + always_second, "perfect": base + perfect}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", default="daf-yomi")
    parser.add_argument("--main", default="מדויק", help="הריצה שממנה התמלול הראשי")
    parser.add_argument("--second", default="מהיר-אחרי-אימון-לילה", help="הריצה של המנוע השני")
    args = parser.parse_args()

    folder = os.path.join(HERE, "benchmark_private", args.set)
    index = json.load(io.open(os.path.join(folder, "index.json"), encoding="utf-8"))
    total: dict[str, int] = {}
    for item in index:
        lesson = item["lesson"]
        try:
            reference = normalise(io.open(os.path.join(folder, lesson + ".txt"), encoding="utf-8").read())
            texts = [normalise(json.load(io.open(os.path.join(folder, "runs", run, lesson + ".json"),
                                                 encoding="utf-8")).get("text", ""))
                     for run in (args.main, args.second)]
        except OSError:
            print(f"  חסר תמלול ל-{lesson}; מדלג")
            continue
        row = lesson_ceiling(reference, *texts)
        for key, value in row.items():
            total[key] = total.get(key, 0) + value
        print(f"  {lesson}: ראשי {row['main']}, שני {row['second']}, בוחר מושלם {row['perfect']} "
              f"מתוך {row['words']} | {row['spots']} מחלוקות")

    if not total:
        print("לא נמצא אף שיעור")
        return 2
    words = total["words"]

    def line(name: str, value: int) -> str:
        return f"  {name}: {value:,} מילים נכונות ({100 * value / words:.2f} אחוזי הצלחה)"

    print(f"\nסך הכול {words:,} מילים ב-{len(index)} שיעורים")
    print(line(f"התמלול הראשי ({args.main})", total["main"]))
    print(line(f"התמלול השני ({args.second})", total["second"]))
    print(line("בדיקת שפיות — תמיד השני, לפי שיטת החישוב כאן", total["always_second"]))
    print(line("בוחר מושלם בין השניים (התקרה)", total["perfect"]))
    print(f"\n  מקומות מחלוקת: {total['spots']:,}, ובהם {total['words_in_dispute']:,} מילים "
          f"({100 * total['words_in_dispute'] / words:.1f} אחוז מהטקסט)")
    print(f"  השני צודק יותר: {total['second_right']:,} | הראשי צודק יותר: {total['main_right']:,} | "
          f"אין הבדל (שניהם טועים או שניהם סבירים): {total['neither_better']:,}")
    drift = abs(total["always_second"] - total["second"])
    print(f"\n  סטייה של בדיקת השפיות: {drift} מילים "
          + ("— השיטה אמינה." if drift <= 0.01 * words else "— גדולה מדי, אין לסמוך על התקרה!"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
