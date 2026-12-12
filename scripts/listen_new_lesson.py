# -*- coding: utf-8 -*-
"""שיעור חדש לבדיקה בשמיעה: תמלול בכל מנועי העברית שבאתר, באותן הגדרות שהאתר שולח, ובניית דף השמיעה (12.12.2026).

נכתב לשיעור של רבי משה שפירא לחנוכה. אותה שיטה כמו בשיעור זילברמן (relisten_rerun.py), עם שני הבדלים:
1. ההגדרות הן של האתר היום — ערכת "מאוזן" (ברירת המחדל): מצב מהיר, רוחב חיפוש 5 (מ-09.12.2026), בלי הקשר מהקטע
   הקודם, int8_float16. בזילברמן (05.12) נשלחו ברירות המחדל של השרת, ואז הרוחב היה 1.
2. המנועים הם אלה שהאתר מציע היום לעברית: מהיר, מדויק, פורטל הדף היומי, ושני המנועים המאומנים שעברו את שער האיכות.
   (שני מנועים שהיו על הדיסק החיצוני הוסרו מהרשימה ב-10.12 — לא מתמללים בהם.)

    python scripts/listen_new_lesson.py --dir benchmark_private/shapira-chanukah --audio שפירא-חנוכה-22-דקות.mp3
    python scripts/listen_new_lesson.py --dir ... --audio ... --page-only      # רק בניית הדף מהתמלולים שכבר יש
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import time

import requests

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.environ.get("WHISPER_SERVER_URL", "http://127.0.0.1:3000")
ENGINES = {
    "מהיר-רגיל": "ivrit-ai/whisper-large-v3-turbo-ct2",
    "מדויק-רגיל": "ivrit-ai/whisper-large-v3-ct2",
    "פורטל-גדול": "portal-daf-yomi/whisper-large-v3-ct2",
    "מאומן-שני": "lora:night-20261201-1215",
    "מאומן-שלישי": "lora:night-20261206-12k",
}
# ערכת "מאוזן" של האתר (src/hooks/useCloudPreferences.ts, src/lib/systemTranscribeOptions.ts)
SITE_FIELDS = {"language": "he", "preset": "balanced", "fast_mode": "1", "compute_type": "int8_float16",
               "beam_size": "5", "no_condition_on_previous": "1"}


def server_busy() -> bool:
    health = requests.get(f"{SERVER}/health", timeout=20).json()
    return bool(health.get("transcribe_active") or health.get("model_loading"))


def transcribe(audio: str, model: str, batch_size: int) -> dict:
    """אותה בקשה שהאתר שולח. גודל המנה קבוע (כמו ב-relisten_rerun): בלעדיו השרת בוחר לפי הזיכרון הפנוי בכרטיס."""
    began = time.time()
    with open(audio, "rb") as handle:
        response = requests.post(f"{SERVER}/transcribe-stream", files={"file": (os.path.basename(audio), handle)},
                                 data={**SITE_FIELDS, "model": model, "batch_size": str(batch_size)},
                                 stream=True, timeout=7200)
    response.raise_for_status()
    final = None
    for raw in response.iter_lines(decode_unicode=True):
        if raw and raw.startswith("data: "):
            try:
                event = json.loads(raw[6:])
            except ValueError:
                continue
            if event.get("type") == "done":
                final = event
            elif event.get("type") == "error":
                raise RuntimeError(event.get("error"))
    if not final:
        raise RuntimeError("השרת לא החזיר תוצאה")
    if final.get("model") != model:
        raise RuntimeError(f"השרת תמלל ב-{final.get('model')} ולא ב-{model}")
    final["_seconds"] = round(time.time() - began, 1)
    final["_request"] = {**SITE_FIELDS, "model": model, "batch_size": batch_size}
    return final


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help="תיקיית השיעור (בתוך benchmark_private)")
    ap.add_argument("--audio", required=True, help="ההקלטה, בתוך התיקייה")
    ap.add_argument("--main", default="מאומן-שלישי", help="הנוסח שהדף מציג כבסיס (המנוע המומלץ באתר)")
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--page-only", action="store_true")
    args = ap.parse_args()
    audio = os.path.join(args.dir, args.audio)
    if not os.path.isfile(audio):
        raise SystemExit(f"אין הקלטה: {audio}")
    if not args.page_only:
        for label, model in ENGINES.items():
            target = os.path.join(args.dir, f"{label}.json")
            if os.path.exists(target):
                print(f"  {label}: כבר קיים")
                continue
            while server_busy():                       # תמלול אחר פעיל בשרת — מחכים, לא מתחרים עליו
                print("  השרת עסוק בתמלול אחר, מחכה דקה")
                time.sleep(60)
            result = transcribe(audio, model, args.batch_size)
            with io.open(target + ".tmp", "w", encoding="utf-8") as handle:
                json.dump(result, handle, ensure_ascii=False)
            os.replace(target + ".tmp", target)
            print(f"  {label}: {result['_seconds']} שניות · {len(result.get('wordTimings') or [])} מילים · "
                  f"רוחב {result.get('beam_size')} · {(result.get('run_report') or {}).get('status')}")
    subprocess.run([sys.executable, os.path.join(HERE, "scripts", "listen_compare.py"), "--dir", args.dir,
                    "--main", args.main, "--audio", args.audio], check=True)
    # קובץ הכרעות ריק (רק אם אין): בונה הסרגל קורא אותו כבר לפני ההכרעה הראשונה. קובץ קיים — לא נוגעים בו.
    state_path = os.path.join(args.dir, "החלטות-שמורות.json")
    if not os.path.exists(state_path):
        data = json.load(io.open(os.path.join(args.dir, "השוואה.json"), encoding="utf-8"))
        with io.open(state_path, "w", encoding="utf-8") as handle:
            json.dump({"audio": data["audio"], "folder": data["folder"], "names": data["names"], "decisions": {},
                       "refs": {}, "times": {}, "meta": {}, "saved_at": time.strftime("%Y-%m-%d %H:%M:%S")},
                      handle, ensure_ascii=False, indent=1)
    print("הדף נבנה:", os.path.join(args.dir, "השוואה-בשמיעה.html"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
