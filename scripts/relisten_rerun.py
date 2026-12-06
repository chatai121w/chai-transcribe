# -*- coding: utf-8 -*-
"""תמלול חוזר של שיעור שכבר הוכרע בשמיעה, בכל המנועים, והשוואה להכרעות הקיימות (06.12.2026).

נכתב לשיעור של הרב זילברמן: אחרי עדכון (מנוע חדש, שינויים בשרת) רוצים לדעת אם התמלול השתפר,
בלי לשמוע שוב את כל המקומות. השיטה:
1. כל מנוע מתמלל שוב את אותה הקלטה, באותן הגדרות שהאתר שולח, לתיקייה חדשה. הבדיקה הישנה לא נגעת.
2. מנוע שלא השתנה צריך לתת אותו טקסט בדיוק. כל הבדל מדווח, כי הוא אומר שהשרת שינה משהו.
3. דף השוואה חדש נבנה מכל הנוסחים. מקום שקיים גם בדף הישן, עם אותם גבולות בדיוק, מקבל את ההכרעה הישנה.
   מקום חדש נשאר פתוח לשמיעה. רק הוא דורש החלטה.
4. הספירה נעשית באותו כלי כמו אתמול (listen_compare --score).

    python scripts/relisten_rerun.py --old benchmark_private/zilberman --new benchmark_private/zilberman-0612
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import shutil
import subprocess
import sys
import time

import requests

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.environ.get("WHISPER_SERVER_URL", "http://127.0.0.1:3000")
ENGINES = {
    "מהיר-רגיל": "ivrit-ai/whisper-large-v3-turbo-ct2",
    "מדויק-רגיל": "ivrit-ai/whisper-large-v3-ct2",
    "מאומן-ראשון": "lora:night-20261201-0221",
    "מאומן-שני": "lora:night-20261201-1215",
    "מאומן-שלישי": "lora:night-20261206-12k",
}


def transcribe(audio: str, model: str, batch_size: int) -> dict:
    """אותה בקשה שהאתר שולח: שפה ומנוע, ושאר ההגדרות בברירת המחדל של השרת.

    גודל המנה נקבע במפורש. בלי זה השרת בוחר אותו לפי הזיכרון הפנוי בכרטיס, ומנה של 4 במקום 8
    שינתה 20 מילים במנוע שלא השתנה כלל (נמצא ב-06.12.2026).
    """
    began = time.time()
    with open(audio, "rb") as handle:
        response = requests.post(f"{SERVER}/transcribe-stream", files={"file": (os.path.basename(audio), handle)},
                                 data={"language": "he", "model": model, "batch_size": str(batch_size)},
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
    return final


def correct(text: str, system: str, model: str) -> dict:
    """אותו תיקון כמו כפתור "תיקון שיעור תורה" באתר: אותה הנחיה, אותו מודל, בקטעים."""
    response = requests.post(f"{SERVER}/claude-edit", json={"text": text, "system": system, "model": model,
                                                            "chunked": True}, timeout=3600)
    body = response.json()
    if not response.ok:
        raise RuntimeError(body.get("error"))
    return body


def words(text: str) -> list[str]:
    sys.path.insert(0, os.path.join(HERE, "scripts"))
    from listen_compare import norm
    return [w for w in (norm(x) for x in text.split()) if w]


def carry_decisions(old_dir: str, new_dir: str) -> tuple[int, int, int]:
    """מעביר הכרעה ישנה למקום חדש רק כשהגבולות זהים והטקסט שנבחר עדיין קיים כאחד הנוסחים (או נכתב ביד)."""
    old = json.load(io.open(os.path.join(old_dir, "השוואה.json"), encoding="utf-8"))
    new = json.load(io.open(os.path.join(new_dir, "השוואה.json"), encoding="utf-8"))
    saved = json.load(io.open(os.path.join(old_dir, "החלטות-שמורות.json"), encoding="utf-8"))
    by_range = {(spot["a"], spot["b"]): spot for spot in old["spots"]}
    chosen, refs = saved.get("decisions", {}), saved.get("refs", {})
    out_decisions, out_refs, carried = {}, {}, 0
    for spot in new["spots"]:
        before = by_range.get((spot["a"], spot["b"]))
        if not before:
            continue
        key_old, key_new = str(before["id"]), str(spot["id"])
        if key_old not in chosen or chosen[key_old] is None:
            continue
        value = chosen[key_old]
        if value != "unclear" and key_old not in refs and not any(v["text"] == value for v in spot["variants"]):
            continue                      # הנוסח שנבחר כבר לא קיים כאן — המקום השתנה, צריך לשמוע מחדש
        out_decisions[key_new] = value
        if key_old in refs:
            out_refs[key_new] = refs[key_old]
        carried += 1
    state = {"audio": new.get("audio"), "names": new["names"], "decisions": out_decisions, "refs": out_refs,
             "imported_from": "העברה מהבדיקה של " + os.path.basename(old_dir)}
    with io.open(os.path.join(new_dir, "החלטות-שמורות.json"), "w", encoding="utf-8") as handle:
        json.dump(state, handle, ensure_ascii=False, indent=1)
    decided_old = sum(1 for v in chosen.values() if v is not None)
    return carried, decided_old, len(new["spots"])


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--old", required=True, help="התיקייה של הבדיקה הקיימת")
    parser.add_argument("--new", required=True, help="תיקייה חדשה לתמלול החוזר")
    parser.add_argument("--audio", default="lesson.mp3", help="ההקלטה שתומללה, בתוך התיקייה הישנה")
    parser.add_argument("--page-audio", default="זילברמן-34-דקות.mp3", help="ההקלטה שהדף משמיע")
    parser.add_argument("--until", type=float, default=2040)
    parser.add_argument("--main", default="מאומן-שני")
    parser.add_argument("--fix-from", default="מאומן-שלישי", help="איזה מנוע חדש לתקן בקלוד")
    parser.add_argument("--fix-model", default="claude-fable-5-2")
    parser.add_argument("--prompt", default="prompt3.prompt", help="ההנחיה של התיקון, בתוך התיקייה הישנה")
    parser.add_argument("--batch-size", type=int, default=8, help="גודל המנה, כמו בתמלול שמשווים אליו")
    args = parser.parse_args()

    os.makedirs(args.new, exist_ok=True)
    audio = os.path.join(args.old, args.audio)
    for name in (args.page_audio,):
        if not os.path.exists(os.path.join(args.new, name)):
            shutil.copy2(os.path.join(args.old, name), os.path.join(args.new, name))
    # נוסחים חיצוניים ותיקונים של אתמול נכנסים כמו שהם — הם לא תלויים בשרת
    for path in glob.glob(os.path.join(args.old, "*.txt")):
        shutil.copy2(path, os.path.join(args.new, os.path.basename(path)))

    print("שלב 1: תמלול חוזר בכל המנועים, באותן הגדרות כמו באתר")
    for label, model in ENGINES.items():
        target = os.path.join(args.new, f"{label}.json")
        if not os.path.exists(target):
            result = transcribe(audio, model, args.batch_size)
            with io.open(target, "w", encoding="utf-8") as handle:
                json.dump(result, handle, ensure_ascii=False)
        result = json.load(io.open(target, encoding="utf-8"))
        old_path = os.path.join(args.old, f"{label}.json")
        if os.path.exists(old_path):
            before = words(json.load(io.open(old_path, encoding="utf-8")).get("text", ""))
            after = words(result.get("text", ""))
            import difflib
            changed = sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in
                          difflib.SequenceMatcher(None, before, after, autojunk=False).get_opcodes() if tag != "equal")
            same = "זהה לאתמול מילה במילה" if not changed else f"שונה מאתמול ב-{changed} מילים"
        else:
            same = "מנוע חדש"
        print(f"  {label}: {result.get('_seconds')} שניות · {(result.get('run_report') or {}).get('status')} · {same}")

    print("שלב 2: תיקון בקלוד של המנוע החדש, כמו כפתור תיקון שיעור תורה")
    fixed_name = f"{args.fix_from}-ועוד-פייבל"
    fixed_path = os.path.join(args.new, fixed_name + ".txt")
    if not os.path.exists(fixed_path):
        source = json.load(io.open(os.path.join(args.new, f"{args.fix_from}.json"), encoding="utf-8"))["text"]
        system = io.open(os.path.join(args.old, args.prompt), encoding="utf-8").read()
        body = correct(source, system, args.fix_model)
        io.open(fixed_path, "w", encoding="utf-8").write(body["text"])
        with io.open(os.path.join(args.new, fixed_name + ".meta"), "w", encoding="utf-8") as handle:
            json.dump({k: body.get(k) for k in ("model", "dollars", "chunks", "truncated")}, handle, ensure_ascii=False)
    meta = os.path.join(args.new, fixed_name + ".meta")
    if os.path.exists(meta):
        print(f"  {fixed_name}: {json.load(io.open(meta, encoding='utf-8'))}")

    print("שלב 3: דף השוואה חדש, והעברת ההכרעות של אתמול למקומות שלא השתנו")
    subprocess.run([sys.executable, os.path.join(HERE, "scripts", "listen_compare.py"), "--dir", args.new,
                    "--main", args.main, "--audio", args.page_audio, "--until", str(args.until)], check=True)
    carried, decided_old, spots = carry_decisions(args.old, args.new)
    print(f"  הועברו {carried} הכרעות מתוך {decided_old}. בדף החדש {spots} מקומות; {spots - carried} פתוחים לשמיעה.")

    print("שלב 4: ספירה")
    subprocess.run([sys.executable, os.path.join(HERE, "scripts", "listen_compare.py"), "--dir", args.new,
                    "--score", os.path.join(args.new, "החלטות-שמורות.json")], check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
