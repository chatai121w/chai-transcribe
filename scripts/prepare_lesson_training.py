# -*- coding: utf-8 -*-
"""מכין חומר אימון משיעורים מתומללים: מקובצי המאגר לקטעי שמע ולרשימות אימון.

מקור החומר: מאגר שיעורי הגמרא של פורטל הדף היומי (רישיון cc-by-4.0), שמגיע כקובצי
טבלה גדולים. כל שורה היא קטע של עד 30 שניות: שמע, תמלול עם סימוני זמן, ומזהה השיעור.
כלי האימון (server/train_lora.py) מקבל רשימה של קובצי שמע עם טקסט, ולכן כאן:

  1. שיעורים שנמצאים במבחן (benchmark_private/daf-yomi) מוצאים מהחומר — אימון על
     חומר המבחן היה נותן ציון מנופח שאינו אומר דבר.
  2. חלק מהשיעורים מופרש לבדיקה פנימית, לפי שיעור שלם ולא לפי קטע: קטעים מאותו
     שיעור בשני הצדדים היו מדליפים את הקול ואת הנושא.
  3. סימוני הזמן מוסרים מהטקסט.

הקריאה מהקבצים נעשית במנות קטנות, כדי לא לתפוס זיכרון.

שימוש:
    python scripts/prepare_lesson_training.py --out benchmark_private/daf-yomi-train --limit 3000
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATASET_CACHE = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub",
                             "datasets--portal-daf-yomi--portal-daf-yomi-whisper-dataset")
TIMESTAMP_TOKEN = re.compile(r"<\|[^|>]*\|>")
TIMESTAMP_VALUE = re.compile(r"<\|(\d{1,2}\.\d\d)\|>")


def clean_transcript(text: str) -> str:
    """מסיר סימוני זמן (‎<|1.36|>‎) ורווחים כפולים. הטקסט עצמו אינו משתנה."""
    return " ".join(TIMESTAMP_TOKEN.sub(" ", text or "").split())


def timed_transcript(text: str) -> str:
    """הנוסח עם סימוני הזמן — או ריק, אם הסימונים אינם בצורה שהמנוע מכיר.

    המנוע מסמן זמנים בין 0 ל-30 שניות, בקפיצות של שתי מאיות, ובסדר עולה. אימון רק
    על טקסט בלי סימונים מקלקל את סימון הזמנים בהקלטות ארוכות (arXiv 2412.15726),
    ולכן הנוסח הזה נשמר לצד הנוסח הנקי, וכלי האימון מלמד חלק מהקטעים איתו.
    """
    raw = " ".join((text or "").split())
    marks = TIMESTAMP_TOKEN.findall(raw)
    if not marks or not raw.startswith("<|"):
        return ""
    values = []
    for mark in marks:
        match = TIMESTAMP_VALUE.fullmatch(mark)
        if not match:
            return ""
        hundredths = round(float(match.group(1)) * 100)
        if not 0 <= hundredths <= 3000 or hundredths % 2:
            return ""
        values.append(hundredths)
    if any(later < earlier for earlier, later in zip(values, values[1:])):
        return ""
    return raw


def is_held_out(source: str, fraction: float) -> bool:
    """האם השיעור כולו שייך לבדיקה הפנימית. נקבע לפי מזהה השיעור, ולכן יציב בין הרצות."""
    if fraction <= 0:
        return False
    bucket = int(hashlib.sha256(str(source).encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF
    return bucket < fraction


def benchmark_lesson_ids(folder: str) -> set[str]:
    """מזהי השיעורים שבמבחן — אסור שיופיעו בחומר האימון."""
    path = os.path.join(folder, "index.json")
    if not os.path.exists(path):
        return set()
    # במבחן השיעורים המלאים המזהה הוא id; ב-27 השיעורים החדשים מזהה השיעור במאגר נשמר כ-teacher
    return {str(item.get("id") or item.get("teacher")) for item in json.load(io.open(path, encoding="utf-8"))}


def usable(text: str, min_words: int = 3, max_words: int = 110) -> bool:
    """קטע קצר מדי אינו מלמד דבר; ארוך מדי חורג ממה שהמנוע מסוגל להפיק בקטע אחד."""
    return min_words <= len(text.split()) <= max_words


def main() -> int:
    import pyarrow.parquet as pq

    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, help="תיקיית היעד (בתוך benchmark_private)")
    parser.add_argument("--limit", type=int, default=0, help="כמה קטעים לכל היותר (0 = הכול)")
    parser.add_argument("--holdout", type=float, default=0.04, help="חלק השיעורים שמופרש לבדיקה פנימית")
    parser.add_argument("--min-quality", type=float, default=0.0,
                        help="לדלג על קטעים שציון האיכות שלהם במאגר נמוך מזה (תמלול שאינו תואם לשמע)")
    parser.add_argument("--benchmark", default=os.path.join(HERE, "benchmark_private", "daf-yomi"))
    parser.add_argument("--also-exclude", default=os.path.join(HERE, "benchmark_private", "daf-yomi-unseen"),
                        help="ערכת מבחן נוספת שהשיעורים שלה אינם נכנסים לאימון (27 השיעורים החדשים)")
    parser.add_argument("--shards-dir", default="",
                        help="תיקייה שבה קובצי המאגר (למשל בדיסק החיצוני). בלי זה: המחסן המשותף")
    parser.add_argument("--max-shards", type=int, default=0, help="כמה קובצי מאגר לקרוא לכל היותר (0 = הכול)")
    args = parser.parse_args()

    out = args.out if os.path.isabs(args.out) else os.path.join(HERE, args.out)
    clips_dir = os.path.join(out, "clips")
    os.makedirs(clips_dir, exist_ok=True)
    excluded_ids = benchmark_lesson_ids(args.benchmark)
    if args.also_exclude and os.path.isdir(args.also_exclude):
        excluded_ids |= benchmark_lesson_ids(args.also_exclude)
    if args.shards_dir:
        shards = sorted(glob.glob(os.path.join(args.shards_dir, "data", "train-*.parquet")))
    else:
        shards = sorted(glob.glob(os.path.join(DATASET_CACHE, "snapshots", "*", "data", "train-*.parquet")))
    if args.max_shards:
        shards = shards[:args.max_shards]
    if not shards:
        print("לא נמצאו קובצי מאגר במחסן המשותף")
        return 2

    counts = {"train": 0, "dev": 0, "in_benchmark": 0, "unusable": 0, "with_timestamps": 0, "low_quality": 0}
    sources: dict[str, set[str]] = {"train": set(), "dev": set()}
    seconds = 0.0
    handles = {name: io.open(os.path.join(out, f"{name}.jsonl"), "w", encoding="utf-8") for name in ("train", "dev")}
    try:
        for shard in shards:
            reader = pq.ParquetFile(shard)
            for batch in reader.iter_batches(batch_size=32, columns=["audio", "transcript", "metadata"]):
                for row in batch.to_pylist():
                    if args.limit and counts["train"] + counts["dev"] >= args.limit:
                        break
                    meta = row.get("metadata") or {}
                    source = str(meta.get("source"))
                    if source in excluded_ids or str(meta.get("entry_id")) in excluded_ids:
                        counts["in_benchmark"] += 1
                        continue
                    quality = meta.get("quality_score")
                    if quality is not None and quality < args.min_quality:
                        counts["low_quality"] += 1
                        continue
                    raw_text = row.get("transcript") or ""
                    text = clean_transcript(raw_text)
                    if not usable(text):
                        counts["unusable"] += 1
                        continue
                    audio = (row.get("audio") or {}).get("bytes")
                    if not audio:
                        counts["unusable"] += 1
                        continue
                    split = "dev" if is_held_out(source, args.holdout) else "train"
                    digest = hashlib.sha256(audio).hexdigest()
                    path = os.path.join(clips_dir, digest[:16] + ".mp3")
                    if not os.path.exists(path):
                        with open(path, "wb") as handle:
                            handle.write(audio)
                    timed = timed_transcript(raw_text)
                    handles[split].write(json.dumps({"audio": path, "text": text, "text_timestamps": timed,
                                                      "quality": quality, "group_id": source,
                                                      "audio_sha256": digest}, ensure_ascii=False) + "\n")
                    counts[split] += 1
                    counts["with_timestamps"] += bool(timed)
                    sources[split].add(source)
                if args.limit and counts["train"] + counts["dev"] >= args.limit:
                    break
            if args.limit and counts["train"] + counts["dev"] >= args.limit:
                break
    finally:
        for handle in handles.values():
            handle.close()

    overlap = sources["train"] & sources["dev"]
    summary = {**counts, "train_lessons": len(sources["train"]), "dev_lessons": len(sources["dev"]),
               "lessons_in_both": len(overlap), "shards": [os.path.basename(shard) for shard in shards],
               "excluded_benchmark_ids": sorted(excluded_ids)}
    with io.open(os.path.join(out, "summary.json"), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=1)
    print(f"אימון: {counts['train']} קטעים מ-{len(sources['train'])} שיעורים | בדיקה פנימית: {counts['dev']} קטעים מ-"
          f"{len(sources['dev'])} שיעורים | הוצאו כי הם במבחן: {counts['in_benchmark']} | לא שמישים: {counts['unusable']}"
          f" | עם סימוני זמן תקינים: {counts['with_timestamps']} | דולגו בגלל איכות נמוכה: {counts['low_quality']}")
    if overlap:
        print(f"⚠ {len(overlap)} שיעורים מופיעים גם באימון וגם בבדיקה — יש דליפה")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
