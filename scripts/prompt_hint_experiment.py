# -*- coding: utf-8 -*-
"""ניסוי: הנחיה פתוחה ומונחים מהמילון למנוע התמלול שלנו, על שיעור זילברמן (08.12.2026).

הרקע: לאבבל (מנוע אחר) קיבל הנחיה + 151 מונחים מהמילון של המשתמש ותפס מילים שאף מנוע שלנו לא תפס.
במנועים שלנו ההנחיה והמונחים נכנסים לפני הפענוח כטקסט, ונמדד בעבר שרשימה ארוכה מזיקה (ראה
MAX_EFFECTIVE_HOTWORDS בשרת). לכן ארבע הרצות של אותו מנוע, באותה מנה:
  א. בלי הנחיה (כמו היום)          ב. ההנחיה של לאבבל
  ג. ההנחיה + 12 מונחים מהמילון שמופיעים בתמלול א (שני מעברים — לא משתמשים בטקסט הנכון)
  ד. ההנחיה + כל המילון (השרת שומר רק 12 ראשונים)
הספירה: מילים ידועות מול הכרעות השמיעה (prompt_lab.score_text — אותו סרגל של השיא).

    python scripts/prompt_hint_experiment.py --glossary "%USERPROFILE%\\Downloads\\המילון-שלי.json"
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time

import requests

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from prompt_lab import score_text  # noqa: E402

SERVER = os.environ.get("WHISPER_SERVER_URL", "http://127.0.0.1:3000")
AUDIO = os.path.join(HERE, "benchmark_private", "zilberman", "lesson.mp3")
OUT = os.path.join(HERE, "benchmark_private", "prompt-hints", "zilberman")
MODEL = "lora:night-20261201-1215"     # מאומן-שני — המנוע הטוב ביותר לבד בשיעור הזה
LOVABLE_PROMPT = "שיעור גמרא בלשון הקודש ובארמית, הגייה אשכנזית־ליטאית."


def transcribe(extra: dict) -> dict:
    began = time.time()
    with open(AUDIO, "rb") as handle:
        response = requests.post(f"{SERVER}/transcribe-stream", files={"file": ("lesson.mp3", handle)},
                                 data={"language": "he", "model": MODEL, "batch_size": "8", **extra},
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
    final["_seconds"] = round(time.time() - began, 1)
    return final


def terms_in(text: str, glossary: list[dict], limit: int = 12) -> list[str]:
    """מונחים מהמילון שמופיעים בתמלול עצמו (המונח או אחד הכתיבים שלו), לפי מספר ההופעות."""
    words = text.replace("\"", "").split()
    joined = " " + " ".join(words) + " "
    counts = []
    for entry in glossary:
        forms = [entry["term"]] + list(entry.get("variants") or [])
        n = sum(joined.count(" " + f.replace("\"", "") + " ") for f in forms if f)
        if n:
            counts.append((n, entry["term"]))
    counts.sort(key=lambda x: -x[0])
    return [t for _, t in counts[:limit]]


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--glossary", required=True)
    args = parser.parse_args()
    glossary = json.load(io.open(args.glossary, encoding="utf-8"))
    os.makedirs(OUT, exist_ok=True)

    def run(label: str, extra: dict) -> dict:
        path = os.path.join(OUT, label + ".json")
        if not os.path.exists(path):
            result = transcribe(extra)
            result["_sent"] = extra
            json.dump(result, io.open(path, "w", encoding="utf-8"), ensure_ascii=False)
        result = json.load(io.open(path, encoding="utf-8"))
        s = score_text(result["text"])
        print(f"  {label}: {s['correct']:,} מתוך {s['known']:,} = {s['percent']}% · שגיאות {s['errors']} · "
              f"{result.get('_seconds')} שניות")
        return {"label": label, **s, "sent": extra}

    rows = [run("א-בלי-הנחיה", {})]
    rows.append(run("ב-הנחיה-של-לאבבל", {"initial_prompt": LOVABLE_PROMPT}))
    first = json.load(io.open(os.path.join(OUT, "א-בלי-הנחיה.json"), encoding="utf-8"))["text"]
    found = terms_in(first, glossary)
    print("  מונחים שנמצאו בתמלול א:", ", ".join(found))
    rows.append(run("ג-הנחיה-ו-12-מונחים-מהתמלול", {"initial_prompt": LOVABLE_PROMPT, "hotwords": ", ".join(found)}))
    rows.append(run("ד-הנחיה-וכל-המילון", {"initial_prompt": LOVABLE_PROMPT,
                                          "hotwords": ", ".join(e["term"] for e in glossary)}))
    json.dump(rows, io.open(os.path.join(OUT, "סיכום.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
