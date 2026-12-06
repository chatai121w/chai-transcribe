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


def submit_batch(main: str, second: str, third: str, system: str, model: str) -> str:
    """תיקון בעיבוד לא דחוף, בחצי מחיר: מחזיר מזהה עבודה. השרת שומר אותה גם אם יופעל מחדש."""
    response = requests.post(f"{SERVER}/claude-edit", json={
        "text": main, "second_text": second, "third_text": third, "system": system, "model": model,
        "chunked": True, "batch": True}, timeout=600)
    body = response.json()
    if response.status_code != 202:
        raise RuntimeError(body.get("error"))
    return body["job"]


def job_state(job: str) -> dict:
    return requests.get(f"{SERVER}/claude-edit/job/{job}", timeout=60).json()


def lessons(root: str, recursive: bool) -> list[str]:
    pattern = os.path.join(root, "**", "*.mp3") if recursive else os.path.join(root, "*.mp3")
    return sorted(glob.glob(pattern, recursive=recursive))


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", required=True)
    parser.add_argument("--teacher", default="", help="שם המגיד, נכנס לנושא השיעור בהנחיה")
    parser.add_argument("--model", default="claude-fable-5-2")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--recursive", action="store_true", help="גם הקלטות בתתי־תיקיות")
    parser.add_argument("--half-price", action="store_true",
                        help="התיקון בעיבוד לא דחוף, בחצי מחיר: קודם כל התמלולים, אחר כך כל התיקונים יחד")
    args = parser.parse_args()

    template = io.open(PROMPT, encoding="utf-8").read()
    spent = 0.0
    pending: dict[str, str] = {}          # קובץ התיקון ← מזהה העבודה
    for audio in lessons(args.dir, args.recursive):
        folder = os.path.dirname(audio)
        name = os.path.splitext(os.path.basename(audio))[0]
        print(f"== {os.path.relpath(audio, args.dir)}")
        texts = {}
        for label, model in ENGINES.items():
            path = os.path.join(folder, f"{name}.{label}.json")
            if not os.path.exists(path):
                result = transcribe(audio, model, args.batch_size)
                with io.open(path, "w", encoding="utf-8") as handle:
                    json.dump(result, handle, ensure_ascii=False)
                print(f"  {label}: {result.get('_seconds')} שניות, {round(result.get('duration', 0) / 60)} דקות שמע, "
                      f"{(result.get('run_report') or {}).get('status')}")
            texts[label] = json.load(io.open(path, encoding="utf-8")).get("text", "")
        fixed_path = os.path.join(folder, f"{name}.מתוקן.txt")
        if os.path.exists(fixed_path):
            continue
        teacher = args.teacher or (os.path.basename(folder) if args.recursive else "")
        topic = f"שיעור של {teacher}: {name.split('-', 1)[-1].replace('-', ' ')}" if teacher else "לא ידוע"
        system = template.replace("**Lecture Topic:** \nלא ידוע", f"**Lecture Topic:** \n{topic}", 1)
        main_label, second, third = list(ENGINES)
        if args.half_price:
            job_path = fixed_path + ".job"
            job = io.open(job_path, encoding="utf-8").read().strip() if os.path.exists(job_path) else ""
            if not job:
                job = submit_batch(texts[main_label], texts[second], texts[third], system, args.model)
                io.open(job_path, "w", encoding="utf-8").write(job)
                print(f"  התיקון נשלח בחצי מחיר (עבודה {job[:8]})")
            pending[fixed_path] = job
            continue
        began = time.time()
        body = correct_with_witnesses(texts[main_label], texts[second], texts[third], system, args.model)
        io.open(fixed_path, "w", encoding="utf-8").write(body["text"])
        with io.open(fixed_path.replace(".txt", ".meta"), "w", encoding="utf-8") as handle:
            json.dump({k: body.get(k) for k in ("model", "dollars", "chunks", "truncated")}, handle, ensure_ascii=False)
        spent += body.get("dollars") or 0
        print(f"  תיקון בקלוד: {body.get('chunks')} קטעים, {body.get('truncated')} נקטעו, "
              f"{body.get('dollars')} דולר, {time.time() - began:.0f} שניות")

    if pending:
        print(f"ממתין ל-{len(pending)} תיקונים בחצי מחיר (דקות עד שעה)...")
    while pending:
        for fixed_path, job in list(pending.items()):
            state = job_state(job)
            if state.get("status") == "running":
                continue
            del pending[fixed_path]
            if state.get("status") != "done":
                print(f"  ⚠ התיקון נכשל: {os.path.basename(fixed_path)} — {state.get('error')}")
                continue
            io.open(fixed_path, "w", encoding="utf-8").write(state["text"])
            with io.open(fixed_path.replace(".txt", ".meta"), "w", encoding="utf-8") as handle:
                json.dump({k: state.get(k) for k in ("model", "dollars", "chunks", "truncated")}, handle, ensure_ascii=False)
            spent += state.get("dollars") or 0
            print(f"  נשמר: {os.path.basename(os.path.dirname(fixed_path))}/{os.path.basename(fixed_path)} · "
                  f"{state.get('chunks')} קטעים, {state.get('truncated')} נקטעו, {state.get('dollars')} דולר "
                  f"· נשארו {len(pending)}")
        if pending:
            time.sleep(30)
    print(f"סך הכול עלות התיקון בהרצה הזאת: {spent:.2f} דולר")
    return 0


if __name__ == "__main__":
    sys.exit(main())
