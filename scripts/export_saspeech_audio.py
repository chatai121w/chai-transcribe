# -*- coding: utf-8 -*-
"""מייצא את 2,986 משפטי המדגם הגדול של עברית רגילה לקבצי שמע קטנים, כדי למדוד מנועי ענן (07.12.2026).

המדגם שמור בטבלאות (benchmark_private/saspeech/*.parquet) עם השמע בפנים. מנוע בענן (גרוק) מקבל קובץ,
ולכן כל משפט נשמר כקובץ שמע דחוס (16 אלף, ערוץ אחד) בכונן החיצוני, יחד עם רשימת טקסט הייחוס.
הסדר זהה לסדר שבו saspeech_check.py עובר על המדגם, כדי שהניקוד יהיה על אותם משפטים בדיוק.

    python scripts/export_saspeech_audio.py --out D:/datasets/saspeech-mp3
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
os.chdir(HERE)
from saspeech_check import iter_rows  # noqa: E402


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    a = p.parse_args()
    os.makedirs(a.out, exist_ok=True)
    refs = []
    for i, row in enumerate(iter_rows(), 1):
        name = f"s{i:04d}.mp3"
        refs.append({"file": name, "uuid": row["uuid"], "text": row["text"]})
        target = os.path.join(a.out, name)
        if not os.path.exists(target):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", "pipe:0", "-ac", "1", "-ar", "16000", "-b:a", "48k", target],
                           input=row["audio"]["bytes"], check=True)
        if i % 500 == 0:
            print(i, flush=True)
    json.dump(refs, open(os.path.join(a.out, "refs.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print("סיום:", len(refs), "משפטים")
    return 0


if __name__ == "__main__":
    sys.exit(main())
