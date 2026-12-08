# -*- coding: utf-8 -*-
"""מבחן הגמרא הנקי (08.12.2026): 5 שיעורים שהועלו אחרי 03.12.2026, בכמה מנועים, ודף שמיעה לכל שיעור.

אין לשיעורים האלה טקסט נכון. כמו בשיעור זילברמן: כל מנוע מתמלל, ובדף השמיעה מוצגים רק המקומות שבהם
הנוסחים חלוקים; המשתמש מכריע, ואז כל מנוע נספר מול ההכרעות. השיעורים והמקור: benchmark_private/clean-gemara-2026-12/מקור.json
המנוע הגדול של הפורטל לא יכול היה לראות אותם (פורסם 03.12.2026), ולכן כאן נבחן אם היתרון שלו בגמרא אמיתי.

    python scripts/clean_gemara_transcribe.py            (שרת התמלול המקומי, פתחה 3000)
"""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from relisten_rerun import transcribe  # noqa: E402

BASE = os.path.join(HERE, "benchmark_private", "clean-gemara-2026-12")
ENGINES = [("lora:night-20261206-12k", "מאומן-שלישי"),
           ("portal-daf-yomi/whisper-large-v3-ct2", "פורטל-גדול"),
           ("ivrit-ai/whisper-large-v3-ct2", "מדויק-רגיל")]
BATCH = 4   # מנה קטנה: שני מנועים גדולים, ובעבר מנה של 5 במנוע גדול תקעה את המחשב


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    lessons = [x["קובץ"][:-4] for x in json.load(io.open(os.path.join(BASE, "מקור.json"), encoding="utf-8"))["שיעורים"]]
    for lesson in lessons:
        # ישירות בתוך benchmark_private: השרת מגיש דף שמיעה (/listen/<שם>/) רק מתיקייה ברמה הזו
        folder = os.path.join(HERE, "benchmark_private", "clean-gemara-" + lesson)
        os.makedirs(folder, exist_ok=True)
        audio = os.path.join(folder, "audio.mp3")
        if not os.path.exists(audio):
            # המרה לקצב קבוע: בקובץ בקצב משתנה הדפדפן קופץ לנקודה בקירוב בלבד, ובדף השמיעה
            # נשמע קטע אחר מהמילים (נתפס בשיעור הרב דהן, 08.12.2026). הזמנים של המנועים לא משתנים.
            src = os.path.join(BASE, "audio", lesson + ".mp3")
            if shutil.which("ffmpeg"):
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src,
                                "-c:a", "libmp3lame", "-b:a", "128k", audio], check=True)
            else:
                shutil.copyfile(src, audio)
        for model, label in ENGINES:
            target = os.path.join(folder, label + ".json")
            if os.path.exists(target):
                continue
            result = transcribe(audio, model, BATCH)
            json.dump(result, io.open(target, "w", encoding="utf-8"), ensure_ascii=False)
            print(f"{lesson} · {label}: {len((result.get('text') or '').split())} מילים, {result.get('_seconds')} שניות", flush=True)
        subprocess.call([sys.executable, os.path.join(HERE, "scripts", "listen_compare.py"),
                         "--dir", folder, "--main", ENGINES[0][1], "--audio", "audio.mp3"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
