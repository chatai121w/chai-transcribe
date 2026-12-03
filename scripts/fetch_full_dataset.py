# -*- coding: utf-8 -*-
"""מוריד את כל מאגר האימון של שיעורי הגמרא (פורטל הדף היומי, רישיון cc-by-4.0) לדיסק החיצוני.

למה לשם: המאגר המלא הוא כ-53 גיגה, והכונן הראשי כמעט מלא. הדיסק החיצוני משמש ארכיון:
ההורדה נכתבת ישירות לתיקייה שבו, בלי קיצור דרך מהמחסן הראשי (קיצור כזה תקע את
המחשב ב-29.11.2026). לאימון מכינים בכונן הראשי רק את החלק שמתאמנים עליו.

חלקים שכבר הורדו בעבר למחסן הראשי מועתקים משם ולא יורדים שוב. הרצה חוזרת ממשיכה
מאיפה שעצרה: קובץ שכבר קיים בגודל הנכון מדולג.

    python scripts/fetch_full_dataset.py
    python scripts/fetch_full_dataset.py --dest D:\\datasets\\portal-daf-yomi --limit 12
"""
from __future__ import annotations

import argparse
import io
import os
import shutil
import sys
import time

REPO = "portal-daf-yomi/portal-daf-yomi-whisper-dataset"
DEFAULT_DEST = r"D:\datasets\portal-daf-yomi"
MAIN_HUB = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")


def cached_copy(name: str) -> str | None:
    """הקובץ אם כבר ירד למחסן הראשי, אחרת None."""
    folder = os.path.join(MAIN_HUB, "datasets--" + REPO.replace("/", "--"), "snapshots")
    if not os.path.isdir(folder):
        return None
    for snapshot in os.listdir(folder):
        path = os.path.join(folder, snapshot, name)
        if os.path.exists(path):
            return path
    return None


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--dest", default=DEFAULT_DEST)
    parser.add_argument("--limit", type=int, default=0, help="כמה קבצים לכל היותר (0 = הכול)")
    args = parser.parse_args()

    from huggingface_hub import HfApi, hf_hub_download
    info = HfApi().dataset_info(REPO, files_metadata=True)
    files = sorted((s for s in info.siblings if s.rfilename.endswith(".parquet")), key=lambda s: s.rfilename)
    if args.limit:
        files = files[:args.limit]
    need = sum(s.size or 0 for s in files)
    os.makedirs(args.dest, exist_ok=True)
    free = shutil.disk_usage(args.dest).free
    print(f"{len(files)} קבצים, {need / 1e9:.1f} גיגה. פנוי ביעד: {free / 1e9:.1f} גיגה.")
    if free < need * 1.05:
        print("אין מספיק מקום ביעד")
        return 2

    began = time.time()
    done_bytes = 0
    for number, item in enumerate(files, 1):
        target = os.path.join(args.dest, item.rfilename)
        if os.path.exists(target) and os.path.getsize(target) == item.size:
            done_bytes += item.size or 0
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        cached = cached_copy(item.rfilename)
        if cached and os.path.getsize(cached) == item.size:
            shutil.copyfile(cached, target + ".part")
            os.replace(target + ".part", target)
            how = "הועתק מהמחסן"
        else:
            hf_hub_download(REPO, item.rfilename, repo_type="dataset", local_dir=args.dest)
            how = "ירד"
        if os.path.getsize(target) != item.size:
            print(f"⚠ {item.rfilename}: הגודל אינו תואם; ירד שוב בהרצה הבאה")
            os.remove(target)
            continue
        done_bytes += item.size or 0
        took = time.time() - began
        print(f"{number}/{len(files)} {how} {item.rfilename} | {done_bytes / 1e9:.1f}/{need / 1e9:.1f} גיגה | "
              f"{took / 60:.0f} דקות")
    print(f"הסתיים: {done_bytes / 1e9:.1f} גיגה ב-{args.dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
