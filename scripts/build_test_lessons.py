# -*- coding: utf-8 -*-
"""מבחן גדול: כל השיעורים שבחלקי המבחן של מאגר הדף היומי, כשיעורים שלמים (06.12.2026).

המבחנים הקודמים קטנים: 11 שיעורים (שעליהם גם כוונננו) ו-27 שיעורים חדשים של 5,100 מילים בלבד — הבדל של
אחוז אחד בלע ברעש. בחלקי המבחן של המאגר (test-*.parquet) יש 24 שיעורים, כ-9.5 שעות, שלא נכנסו לאף אימון.

לכל שיעור: מחברים את הקטעים לפי המיקום שלהם בשיעור (שקט במקום הפערים), ושומרים את תמלול המאגר כנקודת
השוואה. תמלול המאגר נוצר במכונה ותוקן — לא בידי אדם; מתאים להשוואה בין מנועים, לא כ"אמת" מוחלטת.

    python scripts/build_test_lessons.py --data D:/datasets/portal-daf-yomi/data --out benchmark_private/daf-yomi-test24
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import defaultdict

import pyarrow.parquet as pq

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from prepare_lesson_training import benchmark_lesson_ids  # noqa: E402

TIMESTAMP = re.compile(r"<\|[^|>]*\|>")


def clean(text: str) -> str:
    return " ".join(TIMESTAMP.sub(" ", text or "").split())


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True, help="התיקייה של קובצי המאגר (בה test-*.parquet)")
    parser.add_argument("--out", required=True)
    parser.add_argument("--train", default="", help="רשימת אימון לבדיקת חפיפה (train.jsonl)")
    args = parser.parse_args()

    lessons: dict[str, list[dict]] = defaultdict(list)
    for path in sorted(glob.glob(os.path.join(args.data, "test-*.parquet"))):
        for batch in pq.ParquetFile(path).iter_batches(batch_size=128, columns=["audio", "transcript", "metadata"]):
            for row in batch.to_pylist():
                lessons[str((row["metadata"] or {}).get("source"))].append(row)

    # אף שיעור מבחן לא היה באימון ולא באחד המבחנים הקודמים
    taken = benchmark_lesson_ids(os.path.join(HERE, "benchmark_private", "daf-yomi")) | \
        benchmark_lesson_ids(os.path.join(HERE, "benchmark_private", "daf-yomi-unseen"))
    if args.train and os.path.isfile(args.train):
        with io.open(args.train, encoding="utf-8") as handle:
            taken |= {str(json.loads(line).get("group_id")) for line in handle if line.strip()}
    overlap = sorted(set(lessons) & taken)
    if overlap:
        print("⚠ שיעורים שכבר היו באימון או במבחן — מוצאים:", overlap)

    os.makedirs(args.out, exist_ok=True)
    total = 0.0
    for source, rows in sorted(lessons.items()):
        if source in overlap:
            continue
        rows.sort(key=lambda r: float(r["metadata"]["seek"]))
        folder = os.path.join(args.out, source)
        audio_out = os.path.join(folder, "audio.mp3")
        os.makedirs(folder, exist_ok=True)
        if not os.path.isfile(audio_out):
            with tempfile.TemporaryDirectory() as tmp:
                parts, end = [], 0.0
                for i, row in enumerate(rows):
                    meta = row["metadata"]; seek = float(meta["seek"]); dur = float(meta["duration"])
                    if seek - end > 0.05:
                        gap = os.path.join(tmp, f"g{i:04d}.wav")
                        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono",
                                        "-t", f"{seek - end:.3f}", gap], check=True)
                        parts.append(gap)
                    src = os.path.join(tmp, f"c{i:04d}.mp3")
                    with open(src, "wb") as handle:
                        handle.write(row["audio"]["bytes"])
                    wav = os.path.join(tmp, f"c{i:04d}.wav")
                    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-ar", "16000", "-ac", "1", wav], check=True)
                    parts.append(wav)
                    end = seek + dur
                listing = os.path.join(tmp, "list.txt")
                with io.open(listing, "w", encoding="utf-8") as handle:
                    handle.writelines(f"file '{p}'\n" for p in parts)
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing,
                                "-c:a", "libmp3lame", "-b:a", "64k", audio_out], check=True)
        reference = " ".join(clean(r["transcript"]) for r in rows)
        with io.open(os.path.join(folder, "reference.txt"), "w", encoding="utf-8") as handle:
            handle.write(reference)
        quality = [r["metadata"].get("quality_score") or 0 for r in rows]
        seconds = float(rows[-1]["metadata"]["seek"]) + float(rows[-1]["metadata"]["duration"])
        meta = {"source": source, "clips": len(rows), "seconds": round(seconds, 1), "words": len(reference.split()),
                "quality": round(sum(quality) / len(quality), 3)}
        with io.open(os.path.join(folder, "meta.json"), "w", encoding="utf-8") as handle:
            json.dump(meta, handle, ensure_ascii=False)
        total += seconds
        print(f"{source}: {seconds / 60:.1f} דקות, {meta['words']} מילים, איכות {meta['quality']}")
    print(f"סה\"כ: {len(lessons) - len(overlap)} שיעורים, {total / 3600:.2f} שעות")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
