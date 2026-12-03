# -*- coding: utf-8 -*-
"""נוסח מאוחד לשיעורי המבחן, מכל התמלולים שיש לנו, כטיוטה ל"טקסט נכון" שאדם יבדוק.

למה: "הטקסט הנכון" של שיעורי המבחן נוצר אצל בונה המאגר במכונה (מנוע, ואחריו תיקון
במודל שפה), ולא בידי אדם. מדידה מולו מודדת במידה מסוימת דמיון לסגנון שלו. כאן נבנית
טיוטה טובה יותר: מודל שפה חזק מקבל שישה תמלולים עצמאיים של אותו קטע ומחליט מה נאמר.
מודל שפה לא שומע — ולכן זו רק טיוטה. המקומות שבהם התמלולים או שני המודלים חלוקים
מסומנים (gold_review.py), ואדם מכריע בהם בשמיעה.

התמלולים: טקסט המאגר, המנוע המדויק, המהיר, שני המאומנים, והתיקון הטוב ביותר שלנו.
הם מוצגים למודל בשמות ניטרליים (נוסח 1 עד 6), כדי שלא יעדיף מקור לפי שמו.

    python scripts/gold_merge.py --model claude-fable-5-2 --dry-run
    python scripts/gold_merge.py --model claude-fable-5-2
    python scripts/gold_merge.py --model claude-opus-5-5 --lesson general_151849
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "server"))
from text_correction import (  # noqa: E402
    MissingKey, api_key, correct_chunk, correct_in_batch, cost_in_dollars, make_client, split_into_chunks,
)
from second_witness import parallel_parts  # noqa: E402

LESSONS = os.path.join(HERE, "benchmark_private", "daf-yomi")
OUT = os.path.join(HERE, "benchmark_private", "gold", "merge")
BASE_RUN = "תיקון-שלושה-עדים-עם-ביאור"           # הבסיס לחיתוך: הנוסח הקרוב ביותר לנכון כרגע
WITNESS_RUNS = ["חוזר-מדויק", "מהיר", "חוזר-מאומן-ראשון", "חוזר-מאומן-שני"]
CHUNK_WORDS = 600
MAX_TOKENS = 16000
UNSURE = re.compile(r"⟦([^⟧]*)⟧")

SYSTEM = """אתה מתמלל מומחה לשיעורי גמרא בעברית, עם ציטוטים בארמית ובלשון חכמים.

תקבל כמה תמלולים עצמאיים של אותו קטע מתוך הקלטה של שיעור דף יומי. כל תמלול נעשה בשיטה
אחרת, ולכל אחד טעויות משלו: מילים ששמע לא נכון, מילים שהשמיט, ולפעמים ניסוח "מתוקן".
המטרה: לכתוב מה הרב אמר בפועל, מילה במילה.

כללים:
1. מילה במילה. לשמור חזרות, התחלות שנקטעו, "אז", "נו", "כן" — אם רוב התמלולים שמעו אותן.
   לא לנסח מחדש, לא לקצר, לא לתקן דקדוק.
2. ציטוט מהגמרא: לכתוב כפי שהרב אמר, גם אם הנוסח הכתוב בגמרא שונה. לא "להשלים" ציטוט.
3. כשהתמלולים חלוקים: להכריע לפי הרוב, ולפי מה שסביר שנשמע (מילים בעלות צליל דומה),
   ולפי ההקשר התלמודי (שמות תנאים ואמוראים, מונחים).
4. מילה שנמצאת רק בתמלול אחד: להשמיט, אלא אם ההקשר מחייב אותה.
5. כתיב מלא ועקבי בעברית. מונחים בארמית בכתיב המקובל בגמרא. פיסוק רגיל.
6. מילה או צירוף שאינך בטוח בהם באמת (התמלולים חלוקים ואין הכרעה ברורה): לעטוף כך ⟦מילה⟧.
   לא לעטוף מילים שרוב התמלולים מסכימים עליהן.
7. להחזיר רק את הטקסט של הקטע. בלי הסברים, בלי כותרות, בלי מספרי נוסחים."""


def load_text(path: str) -> str:
    if path.endswith(".txt"):
        return io.open(path, encoding="utf-8-sig").read().strip()
    return (json.load(io.open(path, encoding="utf-8")).get("text") or "").strip()


def versions_for(lesson: str) -> tuple[str, list[str]]:
    """הבסיס, והעדים לפי הסדר: טקסט המאגר ואחריו ריצות המנועים."""
    base = load_text(os.path.join(LESSONS, "runs", BASE_RUN, lesson + ".json"))
    others = [load_text(os.path.join(LESSONS, lesson + ".txt"))]
    others += [load_text(os.path.join(LESSONS, "runs", run, lesson + ".json")) for run in WITNESS_RUNS]
    return base, others


def message(parts: list[str]) -> str:
    return "\n\n".join(f"<נוסח_{n}>\n{text}\n</נוסח_{n}>" for n, text in enumerate(parts, 1))


def build_jobs(lesson: str) -> list[tuple[str, str]]:
    base, others = versions_for(lesson)
    chunks = split_into_chunks(base, CHUNK_WORDS)
    aligned = [parallel_parts(chunks, other) for other in others]
    jobs = []
    for number, chunk in enumerate(chunks):
        # הסדר קבוע אך מעורבב: הבסיס (התיקון שלנו) אינו ראשון, כדי שלא ייראה "הנוסח הראשי".
        parts = [aligned[0][number], aligned[1][number], chunk, aligned[2][number],
                 aligned[3][number], aligned[4][number]]
        jobs.append((f"{lesson}--{number}", message(parts)))
    return jobs


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="claude-fable-5-2")
    parser.add_argument("--lesson")
    parser.add_argument("--dry-run", action="store_true", help="רק לספור ולהעריך עלות, בלי לשלוח")
    args = parser.parse_args()

    lessons = sorted(f[:-4] for f in os.listdir(LESSONS) if f.endswith(".txt"))
    if args.lesson:
        lessons = [args.lesson]
    out_dir = os.path.join(OUT, args.model)
    os.makedirs(out_dir, exist_ok=True)
    lessons = [name for name in lessons if not os.path.exists(os.path.join(out_dir, name + ".json"))]
    jobs = {lesson: build_jobs(lesson) for lesson in lessons}
    every = [(key, SYSTEM, text) for lesson in lessons for key, text in jobs[lesson]]
    if not every:
        print("הכול כבר קיים")
        return 0
    # הערכה: עברית יוצאת בערך 2.2 יחידות למילה; התשובה כשישית מהקלט
    words_in = sum(len(text.split()) for _, _, text in every)
    estimate = cost_in_dollars(args.model, words_in * 2.2, words_in * 2.2 / 6 * 1.3) / 2
    print(f"{len(lessons)} שיעורים, {len(every)} קטעים, {words_in:,} מילים נכנסות. הערכה בחצי מחיר: {estimate:.2f} דולר")
    if args.dry_run:
        return 0

    try:
        client = make_client(api_key())
    except MissingKey as error:
        raise SystemExit(str(error))
    done = {}
    first_key, first_system, first_text = every[0]
    text, went_in, came_out, cut = correct_chunk(client, args.model, first_system, first_text, MAX_TOKENS)
    done[first_key] = {"text": text, "tokens_in": went_in, "tokens_out": came_out, "truncated": cut,
                       "dollars": cost_in_dollars(args.model, went_in, came_out)}
    if len(every) > 1:
        print(f"נשלחים {len(every) - 1} קטעים לעיבוד לא דחוף...")
        done.update(correct_in_batch(client, args.model, every[1:], MAX_TOKENS, say=lambda t: print("  " + t)))

    total = 0.0
    for lesson in lessons:
        parts = [done[key] for key, _ in jobs[lesson]]
        bad = [n for n, part in enumerate(parts) if part["truncated"] or "<נוסח_" in (part["text"] or "")]
        raw = " ".join((part["text"] or "").strip() for part in parts)
        unsure = UNSURE.findall(raw)
        clean = re.sub(r"\s+", " ", UNSURE.sub(r"\1", raw)).strip()
        dollars = sum(part["dollars"] for part in parts)
        total += dollars
        json.dump({"lesson": lesson, "model": args.model, "text": clean, "marked": raw, "unsure": unsure,
                   "bad_chunks": bad, "chunks": len(parts), "dollars": round(dollars, 4),
                   "tokens": {"in": sum(p["tokens_in"] for p in parts), "out": sum(p["tokens_out"] for p in parts)}},
                  io.open(os.path.join(out_dir, lesson + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"{lesson}: {len(clean.split())} מילים, {len(unsure)} ספקות, קטעים פגומים {bad}, {dollars:.2f} דולר")
    print(f"סך הכול: {total:.2f} דולר")
    return 0


if __name__ == "__main__":
    sys.exit(main())
