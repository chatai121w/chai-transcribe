# -*- coding: utf-8 -*-
"""תמלול "דיוק מרבי" לכל ההקלטות בתיקייה — כמו הכפתור באתר, בלי לפתוח את האתר (06.12.2026).

לכל הקלטה:
1. שלושה מנועים דרך השרת: המומלץ (הבסיס), המדויק הרגיל והמאומן השני — אותם עדים כמו בכפתור.
2. תיקון בקלוד במודל החזק ביותר, עם שלושת התמלולים, באותה הנחיה כמו בכפתור.
3. הטקסט המתוקן נשמר ליד ההקלטה, וגם התמלולים הגולמיים (לבדיקה ולאימון בהמשך).
כל שלב שכבר נעשה נשמר ואינו חוזר — הרצה חוזרת ממשיכה מאיפה שעצרה ואינה משלמת שוב.

    python scripts/transcribe_folder_max.py --dir benchmark_private/rav-moshe-shapira --teacher "הרב משה שפירא"
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys
import time

import requests

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from relisten_rerun import SERVER, transcribe  # noqa: E402

ENGINES = {                       # הבסיס ראשון; השניים האחרים הם העדים
    "מאומן-שלישי": "lora:night-20261206-12k",
    "מדויק-רגיל": "ivrit-ai/whisper-large-v3-ct2",
    "מאומן-שני": "lora:night-20261201-1215",
}
PROMPT = os.path.join(HERE, "benchmark_private", "zilberman", "prompt3.prompt")


def correct_with_witnesses(main: str, second: str, third: str, system: str, model: str) -> dict:
    response = requests.post(f"{SERVER}/claude-edit", json={
        "text": main, "second_text": second, "third_text": third, "system": system, "model": model,
        "chunked": True}, timeout=7200)
    body = response.json()
    if not response.ok:
        raise RuntimeError(body.get("error"))
    return body


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", required=True)
    parser.add_argument("--teacher", default="", help="שם המגיד, נכנס לנושא השיעור בהנחיה")
    parser.add_argument("--model", default="claude-fable-5-2")
    parser.add_argument("--batch-size", type=int, default=8)
    args = parser.parse_args()

    template = io.open(PROMPT, encoding="utf-8").read()
    spent = 0.0
    for audio in sorted(glob.glob(os.path.join(args.dir, "*.mp3"))):
        name = os.path.splitext(os.path.basename(audio))[0]
        print(f"== {name}")
        texts = {}
        for label, model in ENGINES.items():
            path = os.path.join(args.dir, f"{name}.{label}.json")
            if not os.path.exists(path):
                result = transcribe(audio, model, args.batch_size)
                with io.open(path, "w", encoding="utf-8") as handle:
                    json.dump(result, handle, ensure_ascii=False)
                print(f"  {label}: {result.get('_seconds')} שניות, {round(result.get('duration', 0) / 60)} דקות שמע, "
                      f"{(result.get('run_report') or {}).get('status')}")
            texts[label] = json.load(io.open(path, encoding="utf-8")).get("text", "")
        fixed_path = os.path.join(args.dir, f"{name}.מתוקן.txt")
        if not os.path.exists(fixed_path):
            topic = f"שיעור של {args.teacher}: {name.split('-', 1)[-1].replace('-', ' ')}" if args.teacher else "לא ידוע"
            system = template.replace("**Lecture Topic:** \nלא ידוע", f"**Lecture Topic:** \n{topic}", 1)
            main_label, second, third = list(ENGINES)
            began = time.time()
            body = correct_with_witnesses(texts[main_label], texts[second], texts[third], system, args.model)
            io.open(fixed_path, "w", encoding="utf-8").write(body["text"])
            with io.open(os.path.join(args.dir, f"{name}.מתוקן.meta"), "w", encoding="utf-8") as handle:
                json.dump({k: body.get(k) for k in ("model", "dollars", "chunks", "truncated")}, handle, ensure_ascii=False)
            spent += body.get("dollars") or 0
            print(f"  תיקון בקלוד: {body.get('chunks')} קטעים, {body.get('truncated')} נקטעו, "
                  f"{body.get('dollars')} דולר, {time.time() - began:.0f} שניות")
        print(f"  נשמר: {fixed_path} ({len(io.open(fixed_path, encoding='utf-8').read().split()):,} מילים)")
    print(f"סך הכול עלות התיקון בהרצה הזאת: {spent:.2f} דולר")
    return 0


if __name__ == "__main__":
    sys.exit(main())
