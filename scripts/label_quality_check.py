# -*- coding: utf-8 -*-
"""כמה מדויקות תוויות האימון שהמסנן משאיר — מול טקסט ייחוס, על שיעורים שיש להם כזה (07.12.2026).

הרעיון: לשיעורים חדשים (הר עציון, הלכה) אין טקסט נכון, ולכן מריצים את אותה שיטה בדיוק — שלושה מנועים,
תיקון קלוד, חיתוך לקטעים ומסנן ההסכמה של build_halacha_clips — על שיעורי המבחן, שיש להם טקסט ייחוס,
ומודדים:
  - דיוק התווית בקטעים שהמסנן שומר, מול דיוק המנוע הראשי באותם קטעים בדיוק (כמה התווית "מלמדת");
  - אותו דבר בקטעים שהמסנן זורק (האם הוא זורק את הקטעים הנכונים);
  - כמה דקות נשמרות.
טקסט הייחוס של 11 השיעורים הוא תמלול מכונה שתוקן בידי אדם — לא אמת מוחלטת, אבל אותו מקור לכל ההשוואות.

    python scripts/label_quality_check.py --dir D:/datasets/test11-max --refs benchmark_private/daf-yomi
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys

from rapidfuzz.distance import Levenshtein

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
import build_halacha_clips as B  # noqa: E402
from regression_check import normalise  # noqa: E402


def norm_words(text: str) -> list[str]:
    return normalise(text)


def span_score(ref: list[str], hyp: list[str], s: int, e: int) -> tuple[int, int]:
    """שגיאות ומילות ייחוס עבור hyp[s:e], לפי יישור של כל hyp מול כל ref."""
    errors = words = 0
    for tag, i1, i2, j1, j2 in Levenshtein.opcodes(ref, hyp):
        lo, hi = max(j1, s), min(j2, e)
        if tag == "equal":
            if hi > lo:
                words += hi - lo
        elif tag == "replace":
            if hi > lo:
                n = hi - lo
                errors += n; words += min(n, i2 - i1)
        elif tag == "insert":
            if hi > lo:
                errors += hi - lo
        elif tag == "delete":
            if s < j1 < e:                       # השמטה באמצע הקטע
                errors += i2 - i1; words += i2 - i1
    return errors, words


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    p = argparse.ArgumentParser()
    p.add_argument("--dir", required=True)
    p.add_argument("--refs", required=True)
    p.add_argument("--save", help="קובץ תוצאות")
    a = p.parse_args()
    B.BEST_AGREE, B.WORST_AGREE = 0.0, 0.0          # כל המועמדים; הסף האמיתי מוחל כאן
    best, worst = 0.85, 0.60
    totals = {True: [0, 0, 0, 0, 0.0, 0], False: [0, 0, 0, 0, 0.0, 0]}   # תווית: שגיאות, מילים; מנוע: שגיאות, מילים; שניות; קטעים
    per_lesson = []
    for audio in sorted(glob.glob(os.path.join(a.dir, "*.mp3"))):
        name = os.path.splitext(os.path.basename(audio))[0]
        ref_path = os.path.join(a.refs, name + ".txt")
        fixed_path = os.path.join(a.dir, name + ".מתוקן.txt")
        if not (os.path.exists(ref_path) and os.path.exists(fixed_path)):
            continue
        ref = norm_words(io.open(ref_path, encoding="utf-8").read())
        fixed = norm_words(io.open(fixed_path, encoding="utf-8").read())
        main_words = B.timed_words(os.path.join(a.dir, f"{name}.{B.MAIN}.json"))
        main_n = [norm_words(w)[0] if norm_words(w) else "" for w, _, _ in main_words]
        clips, _ = B.lesson_clips(audio)
        pos = 0
        lesson = {True: [0, 0, 0, 0, 0.0, 0], False: [0, 0, 0, 0, 0.0, 0]}
        for clip in clips:
            words = norm_words(clip["text"])
            if not words:
                continue
            for start in range(pos, len(fixed) - len(words) + 1):
                if fixed[start:start + len(words)] == words:
                    break
            else:
                continue
            pos = start + len(words)
            kept = max(clip["agree"][1:]) >= best and min(clip["agree"]) >= worst
            el, tl = span_score(ref, fixed, start, start + len(words))
            idx = [i for i, (w, s, e) in enumerate(main_words) if s >= clip["start"] and (s + e) / 2 <= clip["end"]]
            ee, te = span_score(ref, main_n, idx[0], idx[-1] + 1) if idx else (0, 0)
            for bucket in (totals[kept], lesson[kept]):
                bucket[0] += el; bucket[1] += tl; bucket[2] += ee; bucket[3] += te
                bucket[4] += clip["end"] - clip["start"]; bucket[5] += 1
        per_lesson.append((name, lesson))

    def line(title, b):
        lab = 100 * (1 - b[0] / max(1, b[1])); eng = 100 * (1 - b[2] / max(1, b[3]))
        return (f"{title}: {b[5]} קטעים, {b[4] / 60:.1f} דקות | דיוק התווית {lab:.2f}% ({b[0]} שגיאות מתוך {b[1]}) "
                f"| המנוע הראשי באותם קטעים {eng:.2f}% ({b[2]} שגיאות)")
    print(line("נשמרו לאימון", totals[True]))
    print(line("נזרקו במסנן", totals[False]))
    for name, lesson in per_lesson:
        k = lesson[True]
        print(f"   {name}: נשמרו {k[5]} קטעים · תווית {100 * (1 - k[0] / max(1, k[1])):.1f}% · מנוע {100 * (1 - k[2] / max(1, k[3])):.1f}%")
    if a.save:
        json.dump({"kept": totals[True], "dropped": totals[False],
                   "per_lesson": {n: {"kept": l[True], "dropped": l[False]} for n, l in per_lesson},
                   "fields": "תווית: שגיאות, מילים; מנוע: שגיאות, מילים; שניות; קטעים"},
                  io.open(a.save, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
