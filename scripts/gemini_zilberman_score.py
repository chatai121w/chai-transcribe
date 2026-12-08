# -*- coding: utf-8 -*-
"""מנועי גוגל על שיעור ההלכה של הרב זילברמן (המבחן הנקי, 34 דקות), ועלות לשעת שמע — 08.12.2026.

לכל מנוע שכל 8 הקטעים שלו קיימים ב-benchmark_private/gemini35/raw-<מנוע>:
  1. מחבר את הקטעים לטקסט אחד ושומר אותו ב-benchmark_private/zilberman-0612/<שם>.txt;
  2. מחשב עלות לפי היחידות שגוגל החזירה בכל קטע (usageMetadata) ולפי המחירון שבאתר
     (src/lib/geminiPricing.ts, מועתק כאן למנועים האלה), ומכפיל לשעת שמע.
אחר כך מריץ את הדירוג הרגיל מול הטקסט שהמשתמש אישר בשמיעה: relisten_rerun.py --known-only.

    python scripts/gemini_zilberman_score.py
    python scripts/gemini_zilberman_score.py --parts 4     (רק 4 הקטעים הראשונים, 19.2 דקות — לכל המנועים
                                                           ובאותו חלון, כי ליוב בחשבון החינמי אין יותר)
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(HERE, "benchmark_private", "gemini35")
ZIL = os.path.join(HERE, "benchmark_private", "zilberman-0612")

# דולר למיליון יחידות: (קלט שמע, פלט כולל חשיבה). מקור: דף המחירים של גוגל, 08.12.2026.
# 3.8: מחיר מבצע עד 31.12.2026 (0.75/3.75); כאן המחיר הרגיל מ-2027, כמו באתר.
PRICES = {
    "gemini-3-flash-preview": (1.00, 3.00),
    "gemini-3.6-flash": (1.50, 7.50),
    "gemini-3.8-flash": (1.50, 7.50),
    "gemini-4-hydrogen": (1.50, 7.50),
    "gemini-3.1-pro-preview": (2.00, 12.00),
    "gemini-4-neon": (3.00, 15.00),
    "gemini-4-carbon": (4.00, 20.00),
}
LABELS = {
    "raw-gemini3flash": "גוגל-גמיני-3-מהיר",
    "raw-gemini36flash": "גוגל-גמיני-3.6-מהיר",
    "raw-gemini-3.8-flash": "גוגל-גמיני-3.8-מהיר",
    "raw-gemini-4-hydrogen": "גוגל-גמיני-4-מימן",
    "raw-gemini-3.1-pro-preview": "גוגל-גמיני-3.1-פרו",
    "raw-gemini-4-neon": "גוגל-גמיני-4-ניאון",
    "raw-gemini-3.5-transcribe": "גוגל-תמלול-ייעודי-3.5",
    "raw-yoob-pro": "יוב-פרו",
}
# המנוע הייעודי מתומחר לפי זמן (5 דולר לאלף דקות, לפי מחירון ניתוח עצמאי) ולא לפי יחידות
TRANSCRIBE_PER_HOUR = 0.30


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--parts", type=int, default=0, help="רק N הקטעים הראשונים (0 = כל השיעור)")
    args = parser.parse_args()
    plan = json.load(io.open(os.path.join(BASE, "parts", "plan.json"), encoding="utf-8"))["zilberman"]
    if args.parts:
        plan = plan[:args.parts]
    suffix = f"-{args.parts}-קטעים" if args.parts else ""
    hours = plan[-1]["end"] / 3600
    print(f"שיעור זילברמן: {len(plan)} קטעים, {hours * 60:.1f} דקות\n")
    print(f"{'מנוע':26} {'דולר לשיעור':>12} {'דולר לשעה':>10} {'שניות לקטע':>11}")
    for raw, label in LABELS.items():
        parts = []
        for part in plan:
            path = os.path.join(BASE, raw, part["file"][:-4] + ".json")
            if not os.path.exists(path):
                parts = None
                break
            parts.append(json.load(io.open(path, encoding="utf-8")))
        if not parts:
            continue
        label = label + suffix
        with io.open(os.path.join(ZIL, label + ".txt"), "w", encoding="utf-8") as handle:
            handle.write(" ".join((p.get("text") or "").strip() for p in parts))
        model = parts[0].get("model") or ""
        if raw.endswith("3.5-transcribe"):
            dollars = TRANSCRIBE_PER_HOUR * hours
        elif raw.endswith("yoob-pro"):
            dollars = 0.30 * hours      # יוב: כ-30 סנט לשעת שמע במסלול בתשלום (המדידה עצמה בחשבון החינמי)
        else:
            audio_in, out = PRICES.get(model, (3.00, 15.00))
            dollars = 0.0
            for p in parts:
                u = p.get("usage") or {}
                prompt = u.get("promptTokenCount") or 0
                completion = max(0, (u.get("totalTokenCount") or 0) - prompt)
                dollars += prompt / 1e6 * audio_in + completion / 1e6 * out
        seconds = [p.get("seconds") for p in parts if p.get("seconds")]
        speed = f"{sum(seconds) / len(seconds):.0f}" if seconds else "—"
        print(f"{label:26} {dollars:>11.3f}$ {dollars / hours:>9.2f}$ {speed:>11}")
    print()
    return subprocess.call([sys.executable, os.path.join(HERE, "scripts", "relisten_rerun.py"),
                            "--old", os.path.join(HERE, "benchmark_private", "zilberman"),
                            "--new", ZIL, "--known-only"]
                           + (["--until", str(plan[-1]["end"])] if args.parts else []))


if __name__ == "__main__":
    sys.exit(main())
