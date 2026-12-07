# -*- coding: utf-8 -*-
"""מחלק קבצי שמע לקטעים של עד N שניות, בנקודת השקט הקרובה ביותר לפני הגבול (07.12.2026).

למה: במסלול החינמי של גוגל המגבלה היא 10,000 יחידות שמע לדקה (25 לשנייה, כלומר כ-400 שניות).
קובץ ארוך יותר חוזר "completed" עם תמלול ריק, בלי שגיאה. חיתוך בשקט מונע חיתוך באמצע מילה.

    python scripts/split_at_silence.py --src benchmark_private/gemini35/audio --out benchmark_private/gemini35/parts --max 290
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys


def silences(path: str) -> list[float]:
    """אמצע כל שקט של 0.3 שניות ומעלה."""
    err = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-af", "silencedetect=noise=-32dB:d=0.3", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    return [(s + e) / 2 for s, e in zip(starts, ends)]


def duration(path: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                                capture_output=True, text=True).stdout.strip())


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--src", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--max", type=float, default=290)
    p.add_argument("--only", nargs="*")
    a = p.parse_args()
    os.makedirs(a.out, exist_ok=True)
    plan = {}
    for name in sorted(os.listdir(a.src)):
        if not name.endswith(".mp3") or name.startswith("probe") or (a.only and name[:-4] not in a.only):
            continue
        path = os.path.join(a.src, name)
        total, quiet = duration(path), silences(path)
        cuts, pos = [0.0], 0.0
        while total - pos > a.max:
            options = [q for q in quiet if pos + a.max * 0.6 < q <= pos + a.max]
            pos = max(options) if options else pos + a.max
            cuts.append(pos)
        cuts.append(total)
        parts = []
        for k in range(len(cuts) - 1):
            part = f"{name[:-4]}--{k:02d}.mp3"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{cuts[k]:.3f}", "-to", f"{cuts[k + 1]:.3f}", "-i", path,
                            "-c:a", "libmp3lame", "-q:a", "4", os.path.join(a.out, part)], check=True)
            parts.append({"file": part, "start": round(cuts[k], 3), "end": round(cuts[k + 1], 3)})
        plan[name[:-4]] = parts
        print(f"{name}: {total / 60:.1f} דקות ← {len(parts)} קטעים")
    json.dump(plan, open(os.path.join(a.out, "plan.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
