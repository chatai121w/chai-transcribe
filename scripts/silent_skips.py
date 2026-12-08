# -*- coding: utf-8 -*-
"""כמה דיבור המנוע מדלג עליו בשקט, בשיעורי המבחן (08.12.2026).

ההקשר: במחשב נמצא ש-31.5% מהשגיאות שנשארו בשיא הן מילים חסרות. בקוד המקור של
faster-whisper יש שני מקומות שבהם המנוע מדלג על סוף חלון בלי שום סימן בפלט (ראה
server/skip_monitor.py). הכלי הזה מתמלל כל שיעור באותן הגדרות כמו השרת, וסופר כמה
שניות של דיבור דולגו כך, ואיפה.

מה הוא לא עושה
--------------
- **לא מודד דיוק** ולא נכנס לשום היסטוריה. הוא סופר אירועים.
- **לא כולל את ההשלמה של speech_holes.py,** שהשרת מריץ אחרי הפענוח. לכן חלק מהשניות
  שדולגו אולי הושלמו אחר כך. המספר כאן הוא מה שהמפענח איבד, לפני ההשלמה.
- **ההנחיה והמילים המועדפות** נבנות באותן פונקציות של השרת, כולל רמז הדף לפי שם הקובץ
  או השדה daf_hint. אם השרת ישתנה, הכלי ישתמש בשינוי אוטומטית.

שימוש (במחשב, כשאין מדידה אחרת שרצה):
    python scripts/silent_skips.py --set daf-yomi --model ivrit-ai/whisper-large-v3-ct2 \\
        --compute-type int8_float16 --save דילוגים-ברירת-מחדל
    # אותו דבר, בתמלול רציף (כמו --field fast_mode=0 במדידת השיעורים):
    python scripts/silent_skips.py ... --field fast_mode=0 --save דילוגים-רציף
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
from typing import Callable

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
sys.path.insert(0, os.path.join(HERE, "server"))

from skip_monitor import SkipMonitor  # noqa: E402


def speech_seconds(monitor: SkipMonitor) -> float:
    """כמה שניות דיבור גלאי הדיבור מצא (כל מה שנכנס למפענח)."""
    chunks, rate = monitor._speech_chunks or [], monitor._sampling_rate or 16000
    return round(sum(chunk["end"] - chunk["start"] for chunk in chunks) / rate, 1)


def summarise(rows: list[dict]) -> dict:
    speech = sum(row["speech_seconds"] for row in rows)
    dropped = sum(row["dropped_seconds"] for row in rows)
    events = sum(len(row["events"]) for row in rows)
    return {"lessons": len(rows), "speech_seconds": round(speech, 1), "dropped_seconds": round(dropped, 1),
            "events": events, "dropped_share": round(100 * dropped / speech, 2) if speech else 0.0,
            "cap_hits": sum(row.get("cap_hits", 0) for row in rows), "chunks": sum(row.get("chunks", 0) for row in rows)}


def report(rows: list[dict], total: dict, mode: str) -> str:
    lines = [f"דילוגים שקטים של המפענח ({mode}), לפני ההשלמה של speech_holes:", ""]
    for row in sorted(rows, key=lambda r: -r["dropped_seconds"]):
        share = 100 * row["dropped_seconds"] / row["speech_seconds"] if row["speech_seconds"] else 0
        lines.append(f"  {row['lesson']:<28} דיבור {row['speech_seconds']:>7.1f} ש' · דולגו {row['dropped_seconds']:>6.1f} ש'"
                     f" ({share:4.1f}%) · {len(row['events'])} אירועים")
    lines += ["", f"סך הכול: {total['dropped_seconds']} מתוך {total['speech_seconds']} שניות דיבור"
                  f" ({total['dropped_share']}%), {total['events']} אירועים."]
    if total.get("chunks"):
        lines.append(f"במנות: {total['cap_hits']} מתוך {total['chunks']} קטעים הגיעו לתקרת 224 היחידות (סוף הקטע נחתך).")
    return "\n".join(lines)


def make_transcriber(model_name: str, device: str, compute_type: str) -> Callable[[str, dict], dict]:
    """מחזיר פונקציה: (שמע, שדות כמו בבקשה לשרת) ← דוח דילוגים. המודל נטען פעם אחת."""
    from faster_whisper import BatchedInferencePipeline, WhisperModel, decode_audio
    from transcribe_settings import STREAM_DEFAULTS, build_transcribe_kwargs, resolve_transcribe_settings
    import transcribe_server as server

    model = WhisperModel(model_name, device=device, compute_type=compute_type)

    def transcribe(audio_path: str, fields: dict) -> dict:
        form = dict(fields)
        settings = resolve_transcribe_settings(
            form, "he", presets=server.TRANSCRIPTION_PRESETS, auto_batch_size=server.auto_batch_size,
            resolve_prompt=server._resolve_prompt_and_hotwords, defaults=STREAM_DEFAULTS)
        hotwords = settings.hotwords
        hint = form.get("daf_hint") or os.path.basename(audio_path)
        try:      # בשרת רמז הדף נלקח מבקשת הרשת; כאן מוסיפים אותו באותה פונקציה
            from daf_hint import hotwords_for_text
            terms = hotwords_for_text(hint)
            if terms:
                hotwords = f"{terms}, {hotwords}" if (hotwords or "").strip() else terms
        except Exception:
            pass
        prompt, hotwords = server._fit_whisper_prompt_budget(model, settings.prompt, hotwords)
        kind, kwargs = build_transcribe_kwargs(settings, "he", prompt=prompt, hotwords=hotwords,
                                               batch_size=settings.batch_size)
        audio = decode_audio(audio_path)
        batched = kind == "batched"
        with SkipMonitor(model, word_timestamps=True, batched=batched) as monitor:
            runner = BatchedInferencePipeline(model) if batched else model
            segments, _ = runner.transcribe(audio, **kwargs)
            words = sum(len(segment.text.split()) for segment in segments)
        return {"mode": kind, "words": words, "speech_seconds": speech_seconds(monitor),
                "dropped_seconds": monitor.dropped_seconds(), "events": monitor.events,
                "cap_hits": len(monitor.cap_hits), "chunks": len(monitor.chunks)}

    return transcribe


def main(argv=None, transcriber: Callable[[str, dict], dict] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="כמה דיבור המפענח מדלג עליו בשקט, בשיעורי המבחן")
    parser.add_argument("--set", required=True, help="שם תיקיית המבחן בתוך benchmark_private, או נתיב מלא")
    parser.add_argument("--model", default="ivrit-ai/whisper-large-v3-ct2")
    parser.add_argument("--compute-type", default="int8_float16")
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--field", action="append", default=[], help="שדה כמו בבקשה לשרת, בצורת שם=ערך")
    parser.add_argument("--save", help="שם לקובץ התוצאה (benchmark_private/silent-skips/<שם>.json)")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args(argv)

    folder = args.set if os.path.isdir(args.set) else os.path.join(HERE, "benchmark_private", args.set)
    index = json.load(io.open(os.path.join(folder, "index.json"), encoding="utf-8"))
    if args.limit:
        index = index[: args.limit]
    fields = dict(item.partition("=")[::2] for item in args.field)
    from lesson_benchmark import find_audio
    transcribe = transcriber or make_transcriber(args.model, args.device, args.compute_type)

    rows, mode = [], "?"
    for item in index:
        audio = find_audio(folder, item["lesson"])
        if not audio:
            print(f"  אין קובץ שמע ל-{item['lesson']}")
            continue
        result = transcribe(audio, fields)
        mode = result["mode"]
        rows.append({"lesson": item["lesson"], **result})
        print(f"  {item['lesson']}: דולגו {result['dropped_seconds']} מתוך {result['speech_seconds']} שניות דיבור")
    total = summarise(rows)
    print()
    print(report(rows, total, "במנות" if mode == "batched" else "רציף"))
    if args.save:
        out_dir = os.path.join(HERE, "benchmark_private", "silent-skips")
        os.makedirs(out_dir, exist_ok=True)
        with io.open(os.path.join(out_dir, args.save + ".json"), "w", encoding="utf-8") as handle:
            json.dump({"fields": fields, "model": args.model, "compute_type": args.compute_type,
                       "total": total, "lessons": rows}, handle, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
