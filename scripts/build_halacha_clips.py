# -*- coding: utf-8 -*-
"""קטעי אימון משיעורי הלכה שתומללו בדיוק מרבי (06.12.2026).

אין לשיעורי הלכה תמלול אנושי. לכן התווית של כל קטע היא הטקסט המתוקן בקלוד (שלושה מנועים + תיקון),
והקטע נכנס לאימון רק אם יש לו גיבוי מהקול: הטקסט המתוקן קרוב מאוד לפחות לאחד המנועים ששמעו את
ההקלטה, ולא רחוק מדי מאף אחד מהם. כך לא מאמנים על מקום שבו התיקון המציא, ולא על מקום שכל המנועים
טעו בו באותה טעות (שם התיקון לא היה משנה דבר, והקטע פשוט לא מלמד).

לכל שיעור:
1. הזמנים לקוחים מהמנוע הראשי (המנוע שהתיקון נבנה עליו), והטקסט המתוקן מיושר אליו מילה מול מילה.
2. ההקלטה נחתכת לקטעים של עד 28 שניות, בהפסקות בדיבור, ורק בנקודות שבהן המתוקן והמנוע מסכימים
   (כדי שהחיתוך בטקסט יהיה נקי).
3. קטע נשמר אם ההסכמה עם אחד משני המנועים העדים לפחות 85% (לא עם הראשי — המתוקן נבנה עליו),
   וההסכמה עם כל אחד מהשלושה לפחות 60%.
4. שיעור אחד מכל מקור נשמר לבדיקה בזמן האימון ואינו נכנס לאימון.

    python scripts/build_halacha_clips.py --lessons benchmark_private/halacha-train --out D:\\datasets\\halacha-train
"""
from __future__ import annotations

import argparse
import difflib
import glob
import hashlib
import io
import json
import os
import random
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from listen_compare import norm  # noqa: E402

MAIN = "מאומן-שלישי"
WITNESSES = ("מדויק-רגיל", "מאומן-שני")
MAX_SECONDS = 28.0
MIN_SECONDS = 3.0
PAUSE = 0.35
BEST_AGREE = 0.85
WORST_AGREE = 0.60


def timed_words(path: str) -> list[tuple[str, float, float]]:
    data = json.load(io.open(path, encoding="utf-8"))
    return [(w["word"].strip(), float(w["start"]), float(w["end"])) for w in data.get("wordTimings") or []
            if norm(w.get("word", ""))]


def agreement(a: list[str], b: list[str]) -> float:
    if not a and not b:
        return 1.0
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    same = sum(block.size for block in matcher.get_matching_blocks())
    return 2 * same / (len(a) + len(b))


def window(words: list[tuple[str, float, float]], start: float, end: float) -> list[str]:
    return [norm(w) for w, s, e in words if s >= start - 0.05 and (s + e) / 2 <= end + 0.05]


def stamped(chunk: list[tuple[str, float, float]], offset: float) -> str:
    """טקסט עם זמנים, באותה צורה כמו בחומר האימון של הגמרא: <|התחלה|> משפט<|סוף|>."""
    out, group = [], []
    for index, (word, start, end) in enumerate(chunk):
        group.append((word, start, end))
        last = index == len(chunk) - 1
        gap = (chunk[index + 1][1] - end) if not last else 0
        if last or word[-1:] in ".?!:," or gap > 0.6:
            s0 = max(0.0, group[0][1] - offset)
            s1 = max(s0, group[-1][2] - offset)
            out.append(f"<|{s0:.2f}|> " + " ".join(w for w, _, _ in group) + f"<|{s1:.2f}|>")
            group = []
    return "".join(out)


def lesson_clips(audio: str) -> tuple[list[dict], dict]:
    folder, name = os.path.dirname(audio), os.path.splitext(os.path.basename(audio))[0]
    main_path = os.path.join(folder, f"{name}.{MAIN}.json")
    fixed_path = os.path.join(folder, f"{name}.מתוקן.txt")
    if not (os.path.exists(main_path) and os.path.exists(fixed_path)):
        return [], {"skipped": "חסר תמלול או תיקון"}
    main = timed_words(main_path)
    witnesses = {label: timed_words(os.path.join(folder, f"{name}.{label}.json")) for label in WITNESSES}
    fixed = [w for w in io.open(fixed_path, encoding="utf-8").read().split() if norm(w)]
    # יישור המתוקן למנוע הראשי: לכל מילה של המנוע — איזו מילה במתוקן מתאימה לה בדיוק (או אין)
    matcher = difflib.SequenceMatcher(None, [norm(w) for w, _, _ in main], [norm(w) for w in fixed], autojunk=False)
    anchor = {}                                   # מילה במנוע ← מילה זהה במתוקן
    for block in matcher.get_matching_blocks():
        for k in range(block.size):
            anchor[block.a + k] = block.b + k
    clips, stats = [], {"candidates": 0, "kept": 0, "seconds_kept": 0.0}
    start_i = 0
    while start_i < len(main):
        if start_i not in anchor:
            start_i += 1
            continue
        # הקטע מסתיים במילה מעוגנת, בהפסקה בדיבור, לפני תקרת האורך
        best_end = None
        j = start_i
        while j < len(main) and main[j][2] - main[start_i][1] <= MAX_SECONDS:
            pause = (main[j + 1][1] - main[j][2]) if j + 1 < len(main) else 9.0
            if j in anchor and pause >= PAUSE and main[j][2] - main[start_i][1] >= MIN_SECONDS:
                best_end = j
            j += 1
        if best_end is None:
            start_i = j if j > start_i else start_i + 1
            continue
        t0, t1 = main[start_i][1], main[best_end][2]
        label_words = fixed[anchor[start_i]:anchor[best_end] + 1]
        label = [norm(w) for w in label_words]
        agree = [agreement(label, [norm(w) for w, _, _ in main[start_i:best_end + 1]])]
        agree += [agreement(label, window(words, t0, t1)) for words in witnesses.values()]
        stats["candidates"] += 1
        # הגיבוי חייב לבוא ממנוע עד: המתוקן נבנה על המנוע הראשי, ולכן ההסכמה איתו כמעט תמיד גבוהה
        if len(label) >= 3 and max(agree[1:]) >= BEST_AGREE and min(agree) >= WORST_AGREE:
            # זמני המילים של התווית: לפי המנוע, כשהיא מעוגנת; אחרת לפי השכנה הקודמת
            reverse = {v: k for k, v in anchor.items()}
            timeline, last = [], (t0, t0)
            for offset, word in enumerate(label_words):
                m = reverse.get(anchor[start_i] + offset)
                last = (main[m][1], main[m][2]) if m is not None else (last[1], last[1])
                timeline.append((word, last[0], last[1]))
            clips.append({"lesson": f"{os.path.basename(folder)}/{name}", "start": round(max(0.0, t0 - 0.15), 2),
                          "end": round(t1 + 0.25, 2), "text": " ".join(label_words),
                          "text_timestamps": stamped(timeline, max(0.0, t0 - 0.15)),
                          "quality": round(sum(agree) / len(agree), 4), "agree": [round(a, 3) for a in agree]})
            stats["kept"] += 1
            stats["seconds_kept"] += t1 - t0
        start_i = best_end + 1
    return clips, stats


def cut(audio: str, start: float, end: float, target: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{start:.2f}", "-t", f"{end - start:.2f}",
                    "-i", audio, "-ac", "1", "-ar", "16000", "-b:a", "48k", target], check=True)


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--lessons", required=True, nargs="+", help="תיקייה אחת או יותר של שיעורים")
    parser.add_argument("--out", required=True)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    os.makedirs(os.path.join(args.out, "clips"), exist_ok=True)
    audios = sorted(a for root in args.lessons for a in glob.glob(os.path.join(root, "**", "*.mp3"), recursive=True))
    common = os.path.commonpath([os.path.abspath(r) for r in args.lessons]) if len(args.lessons) > 1 else args.lessons[0]
    sources = sorted({os.path.dirname(a) for a in audios})
    rng = random.Random(args.seed)
    held_out = {rng.choice([a for a in audios if os.path.dirname(a) == s]) for s in sources}   # שיעור אחד מכל מקור
    rows = {"train": [], "dev": []}
    report = []
    for audio in audios:
        clips, stats = lesson_clips(audio)
        split = "dev" if audio in held_out else "train"
        for clip in clips:
            digest = hashlib.sha256(f"{clip['lesson']}|{clip['start']}".encode("utf-8")).hexdigest()[:16]
            target = os.path.join(args.out, "clips", digest + ".mp3")
            if not os.path.exists(target):
                cut(audio, clip["start"], clip["end"], target)
            rows[split].append({"audio": target, "text": clip["text"], "text_timestamps": clip["text_timestamps"],
                                "quality": clip["quality"], "group_id": clip["lesson"], "source": "halacha-pseudo"})
        report.append({"lesson": os.path.relpath(audio, common), "split": split, **stats})
        print(f"  {os.path.relpath(audio, common)} ({split}): {stats.get('kept', 0)}/{stats.get('candidates', 0)} קטעים, "
              f"{stats.get('seconds_kept', 0) / 60:.1f} דקות {stats.get('skipped', '')}")
    for split, items in rows.items():
        with io.open(os.path.join(args.out, f"{split}.jsonl"), "w", encoding="utf-8") as handle:
            for item in items:
                handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    kept = sum(r.get("seconds_kept", 0) for r in report)
    summary = {"train": len(rows["train"]), "dev": len(rows["dev"]), "hours_kept": round(kept / 3600, 2),
               "held_out": sorted(os.path.relpath(a, common) for a in held_out), "lessons": report,
               "filter": {"best_agree": BEST_AGREE, "worst_agree": WORST_AGREE, "max_seconds": MAX_SECONDS}}
    with io.open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=1)
    print(f"קטעי אימון: {len(rows['train'])}, קטעי בדיקה: {len(rows['dev'])}, {kept / 3600:.1f} שעות שנשמרו")
    return 0


if __name__ == "__main__":
    sys.exit(main())
