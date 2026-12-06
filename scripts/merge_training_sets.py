# -*- coding: utf-8 -*-
"""מאחד כמה תיקיות של חומר אימון לתיקייה אחת: train.jsonl ו-dev.jsonl (06.12.2026).

הקטעים עצמם לא מועתקים — כל שורה מצביעה על הקובץ במקומו (בדיסק החיצוני). קטע שהקובץ שלו חסר נזרק.

    python scripts/merge_training_sets.py --out D:\\datasets\\daf-halacha-train D:\\datasets\\daf-yomi-train-12k D:\\datasets\\halacha-train
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("sources", nargs="+")
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    summary = {}
    for split in ("train", "dev"):
        rows, missing = [], 0
        for source in args.sources:
            path = os.path.join(source, f"{split}.jsonl")
            if not os.path.exists(path):
                continue
            count = 0
            for line in io.open(path, encoding="utf-8"):
                item = json.loads(line)
                if not os.path.exists(item["audio"]):
                    missing += 1
                    continue
                item.setdefault("source", os.path.basename(source.rstrip("\\/")))
                rows.append(item)
                count += 1
            summary[f"{split}:{os.path.basename(source.rstrip(chr(92) + '/'))}"] = count
        with io.open(os.path.join(args.out, f"{split}.jsonl"), "w", encoding="utf-8") as handle:
            for item in rows:
                handle.write(json.dumps(item, ensure_ascii=False) + "\n")
        summary[split] = len(rows)
        summary[f"{split}:missing"] = missing
    with io.open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8") as handle:
        json.dump({**summary, "sources": args.sources}, handle, ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
