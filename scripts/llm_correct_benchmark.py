# -*- coding: utf-8 -*-
"""מדידת תיקון תמלול בעזרת מודל שפה — על הטקסט שכבר נמדד, בלי לתמלל מחדש.

הרעיון: המנוע שומע "אברייסה" במקום "הברייתא". זו שגיאת החלפה — המילה נשמעה,
רק נכתבה לא נכון. במדידת השיא (40,733 מתוך 50,169) היו 7,883 החלפות כאלה,
לעומת 1,553 השמטות בלבד. מודל שפה שמכיר את הנושא יכול להחזיר את המילה הנכונה
בלי לשמוע את ההקלטה כלל.

לכן הכלי הזה **אינו נוגע בכרטיס המסך ואינו מתמלל**: הוא קורא את הטקסט השמור
מריצה קודמת (benchmark_private/daf-yomi/runs/<שם>/<שיעור>.json), שולח אותו
לתיקון, ומודד את התוצאה מול אותו תמלול ייחוס ובאותה שיטת יישור בדיוק.

התוצאה נשמרת בצורה זהה לריצה רגילה, ולכן כלי ההשוואה מול השיא עובד עליה כמו
על כל מדידה אחרת.

שימוש:
    # הערכת עלות בלבד, בלי לשלוח כלום
    python scripts/llm_correct_benchmark.py --from מדויק --save נסיון --dry-run

    # שיעור אחד, במודל הזול
    python scripts/llm_correct_benchmark.py --from מדויק --save תיקון-זול \\
        --model claude-haiku-5-5 --lesson general_151849

    # כל אחד עשר השיעורים
    python scripts/llm_correct_benchmark.py --from מדויק --save תיקון-חזק \\
        --model claude-opus-5-5
"""
from __future__ import annotations

import argparse
import concurrent.futures
import io
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from lesson_benchmark import score_words, summarise, record_and_compare  # noqa: E402
from regression_check import normalise  # noqa: E402

PROMPT_PATH = os.path.join(HERE, "scripts", "prompts", "תיקון_שיעור_גמרא.md")
KEY_FILE = os.path.join(HERE, ".env.anthropic.local")

# מחיר לכל מיליון יחידות טקסט, בדולר: (נכנס, יוצא). מתוך מחירון הממשק.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-fable-5-2": (8.00, 40.00),
}

SENTENCE_END = re.compile(r"(?<=[.!?])\s+")

# איך מבקשים ממודל לא לחשוב. כל דור של מודלים מצפה לצורה אחרת, והשרת אומר
# במפורש איזו — לכן מנסים לפי הסדר עד שאחת מתקבלת, וזוכרים מה עבד לכל מודל.
# זה חשוב בכסף: כשהחשיבה דלוקה, המודל הבינוני ייצר 8,000 יחידות חשיבה על
# קטע של 672 מילים והחזיר אפס טקסט. אחרי הכיבוי — 246 מילים תוקנו, במחצית המחיר.
THINKING_SHAPES_LIST = [
    {"thinking": {"type": "between_tools"}},                                    # דור חדש
    {"thinking": {"type": "adaptive"}, "output_config": {"effort": "low"}},     # חזק: רק מאמץ נמוך
    {"thinking": {"type": "disabled"}},                                         # דור ישן
]
THINKING_SHAPES: dict[str, int] = {}


def api_key() -> str:
    """המפתח מהקובץ המקומי המוסתר, או ממשתנה הסביבה. לא מוצג ולא נרשם בשום מקום."""
    if os.path.exists(KEY_FILE):
        for line in io.open(KEY_FILE, encoding="utf-8-sig"):
            name, _, value = line.partition("=")
            if name.strip() == "ANTHROPIC_API_KEY" and value.strip():
                return value.strip()
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise SystemExit("אין מפתח גישה. הרץ:  & .\\scripts\\set_anthropic_key.ps1")
    return key


TABLE_HEADING = "### 📋 Known ASR Substitution Patterns"


def drop_table(template: str) -> str:
    """מוציא מההנחיה את טבלת 68 השיבושים, ומשאיר את שאר הכללים.

    נועד למדידה: בלי זה אי אפשר לדעת אם הטבלה באמת תורמת, או שהמודל היה מגיע
    לאותה תוצאה מהכללים הכלליים לבדם.
    """
    start = template.find(TABLE_HEADING)
    if start < 0:
        return template
    end = template.find("\n---", start)
    return template[:start] + (template[end:] if end > 0 else "")


def build_prompt(topic: str, reference_text: str, with_table: bool = True,
                 path: str | None = None) -> str:
    """ההנחיה, עם נושא השיעור וטקסט הדף במקומם. ההנחיה עצמה נשמרת בקובץ נפרד.

    אפשר להצביע על קובץ הנחיה אחר, כדי למדוד נוסח חלופי מול הנוסח שנמדד.
    """
    template = io.open(path or PROMPT_PATH, encoding="utf-8").read()
    template = template.split("-->", 1)[1].lstrip() if "-->" in template else template
    if not with_table:
        template = drop_table(template)
    first, _, rest = template.partition("{}")
    second, _, tail = rest.partition("{}")
    return first + (topic or "לא ידוע") + second + (reference_text or "לא ידוע") + tail


def split_into_chunks(text: str, target_words: int) -> list[str]:
    """חותך את התמלול לקטעים בגבול משפט, בגודל מבוקש בערך.

    חיתוך באמצע משפט היה גורם למודל להשלים או לקצץ בקצוות, וכל תוספת או השמטה
    נספרת כשגיאה. לכן החיתוך תמיד אחרי נקודה, סימן שאלה או קריאה.
    """
    sentences: list[str] = []
    for part in SENTENCE_END.split(text.strip()):
        if not part.strip():
            continue
        # הגנה: שיעור בלי פיסוק היה נשאר קטע אחד ענק, התשובה הייתה נחתכת באמצע,
        # ומאות מילים היו נספרות כהשמטות. משפט שחורג פי שניים נחתך לפי מילים.
        words = part.split()
        if len(words) > target_words * 2:
            for start in range(0, len(words), target_words):
                sentences.append(" ".join(words[start:start + target_words]))
        else:
            sentences.append(part)

    chunks: list[str] = []
    current: list[str] = []
    count = 0
    for sentence in sentences:
        words = len(sentence.split())
        if current and count + words > target_words:
            chunks.append(" ".join(current))
            current, count = [], 0
        current.append(sentence)
        count += words
    if current:
        chunks.append(" ".join(current))
    return chunks or [text]


def correct_chunk(client, model: str, system: str, chunk: str, max_tokens: int) -> tuple[str, int, int]:
    """שולח קטע אחד לתיקון ומחזיר (הטקסט המתוקן, יחידות נכנסות, יחידות יוצאות).

    התשובה מתקבלת בזרימה, כי קטע ארוך עלול לחרוג מזמן ההמתנה של בקשה רגילה.

    שתי הגדרות נקבעו אחרי מדידה, לא מראש:

    1. החשיבה הפנימית מכובה. זו משימה מכנית — להחליף מילה משובשת במילה הנכונה —
       ולא דורשת הסקה. כשהיא הייתה דלוקה, המודל הבינוני ייצר 8,000 יחידות חשיבה
       על קטע של 672 מילים והוציא אפס טקסט: שלושת הקטעים נקטעו והתוצאה הייתה
       אפס שיפור, בעלות של דולר.

    2. ההנחיה נשמרת בזיכרון השרת. היא זהה בכל הקטעים (כ-1,500 יחידות), ושמירה
       בזיכרון מוזילה את הקריאות החוזרות בכ-90 אחוז.
    """
    pieces: list[str] = []
    cached_system = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
    final = None
    for index in range(THINKING_SHAPES.get(model, 0), len(THINKING_SHAPES_LIST)):
        shape = THINKING_SHAPES_LIST[index]
        try:
            with client.messages.stream(model=model, max_tokens=max_tokens, system=cached_system,
                                        messages=[{"role": "user", "content": chunk}], **shape) as stream:
                for text in stream.text_stream:
                    pieces.append(text)
                final = stream.get_final_message()
            THINKING_SHAPES[model] = index          # נזכר מה עבד, כדי לא לנסות שוב לשווא
            break
        except Exception as error:
            if "thinking" not in str(error) or index == len(THINKING_SHAPES_LIST) - 1:
                raise
            pieces.clear()
    if final is None:
        raise RuntimeError("לא התקבלה תשובה")
    usage = final.usage
    fixed = "".join(pieces).strip()
    # תשובה שנקטעה בגלל תקרת האורך חסרה את סופה. להשתמש בה היה נספר כמאות
    # השמטות ונראה כאילו התיקון הרע. במקרה כזה מחזירים את המקור ומתריעים.
    if getattr(final, "stop_reason", None) == "max_tokens":
        print(f"  ⚠ תשובה נקטעה בגלל תקרת האורך — הקטע הזה נשאר ללא תיקון "
              f"({len(chunk.split())} מילים נכנסו). כדאי להקטין את --chunk-words.")
        return chunk, usage.input_tokens, usage.output_tokens
    return fixed, usage.input_tokens, usage.output_tokens


def correct_text(client, model: str, system: str, text: str, target_words: int,
                 workers: int, max_tokens: int) -> tuple[str, int, int, int]:
    """מתקן תמלול שלם. מחזיר (הטקסט, יחידות נכנסות, יחידות יוצאות, מספר הקטעים)."""
    chunks = split_into_chunks(text, target_words)
    results: list[str] = [""] * len(chunks)
    totals = [0, 0]
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        jobs = {pool.submit(correct_chunk, client, model, system, chunk, max_tokens): index
                for index, chunk in enumerate(chunks)}
        for job in concurrent.futures.as_completed(jobs):
            index = jobs[job]
            fixed, went_in, came_out = job.result()
            results[index] = fixed or chunks[index]
            totals[0] += went_in
            totals[1] += came_out
    return " ".join(part for part in results if part), totals[0], totals[1], len(chunks)


def cost_in_dollars(model: str, went_in: int, came_out: int) -> float:
    price_in, price_out = PRICES.get(model, (0.0, 0.0))
    return went_in / 1_000_000 * price_in + came_out / 1_000_000 * price_out


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", default="daf-yomi", help="שם תיקיית המבחן בתוך benchmark_private")
    parser.add_argument("--from", dest="source", required=True,
                        help="שם הריצה השמורה שממנה לוקחים את הטקסט (למשל: מדויק)")
    parser.add_argument("--save", required=True, help="שם המדידה החדשה")
    parser.add_argument("--model", default="claude-opus-5-5", help="איזה מודל מתקן")
    parser.add_argument("--lesson", action="append", default=[], help="רק שיעור מסוים (אפשר לחזור)")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--chunk-words", type=int, default=700, help="גודל קטע מבוקש, במילים")
    parser.add_argument("--workers", type=int, default=4, help="כמה קטעים נשלחים במקביל")
    parser.add_argument("--max-tokens", type=int, default=8000)
    parser.add_argument("--prompt", help="קובץ הנחיה חלופי, למדידת נוסח אחר")
    parser.add_argument("--no-table", action="store_true",
                        help="להריץ בלי טבלת השיבושים — כדי למדוד כמה היא תורמת")
    parser.add_argument("--dry-run", action="store_true",
                        help="רק להראות כמה קטעים ומה ההערכה — בלי לשלוח ובלי לשלם")
    args = parser.parse_args()

    folder = os.path.join(HERE, "benchmark_private", args.set)
    source_dir = os.path.join(folder, "runs", args.source)
    if not os.path.isdir(source_dir):
        print(f"אין ריצה שמורה בשם '{args.source}' בתוך {source_dir}")
        return 2

    index = json.load(io.open(os.path.join(folder, "index.json"), encoding="utf-8"))
    index.sort(key=lambda item: item.get("ref_words", 0))
    if args.lesson:
        index = [item for item in index if item["lesson"] in args.lesson]
    if args.limit:
        index = index[:args.limit]
    if not index:
        print("לא נבחר אף שיעור")
        return 2

    fields = {"מקור": args.source, "model": args.model, "chunk_words": str(args.chunk_words)}
    if args.no_table:
        fields["טבלה"] = "בלי"
    if args.prompt:
        fields["הנחיה"] = os.path.basename(args.prompt)
    out_dir = os.path.join(folder, "runs", args.save)

    if args.dry_run:
        total_words = total_chunks = 0
        for item in index:
            saved = os.path.join(source_dir, item["lesson"] + ".json")
            if not os.path.exists(saved):
                print(f"  אין טקסט שמור ל-{item['lesson']}")
                continue
            text = json.load(io.open(saved, encoding="utf-8")).get("text", "")
            chunks = split_into_chunks(text, args.chunk_words)
            words = len(text.split())
            total_words += words
            total_chunks += len(chunks)
            print(f"  {item['lesson']}: {words} מילים, {len(chunks)} קטעים")
        # הערכה גסה: מילה בעברית היא כשתי יחידות טקסט; ההנחיה נשלחת לכל קטע מחדש
        prompt_units = len(build_prompt("", "").split()) * 2
        went_in = total_words * 2 + total_chunks * prompt_units
        came_out = total_words * 2
        money = cost_in_dollars(args.model, went_in, came_out)
        print(f"\nסך הכול: {total_words} מילים ב-{total_chunks} קטעים.")
        print(f"הערכה גסה: {went_in:,} יחידות נכנסות, {came_out:,} יוצאות.")
        print(f"עלות משוערת במודל {args.model}: {money:.2f} דולר (כ-{money * 3.7:.1f} שקלים).")
        print("זו הערכה בלבד. המספר האמיתי נמדד בהרצה ונרשם בתוצאה.")
        return 0

    import anthropic
    client = anthropic.Anthropic(api_key=api_key())
    os.makedirs(out_dir, exist_ok=True)

    rows = []
    spent = 0.0
    for item in index:
        lesson = item["lesson"]
        saved = os.path.join(out_dir, lesson + ".json")
        if os.path.exists(saved):
            row = json.load(io.open(saved, encoding="utf-8"))
            if row.get("fields") == fields:
                rows.append(row)
                print(f"  (כבר נמדד) {lesson}: {row['score']['correct']}/{row['score']['words']}")
                continue
        origin = os.path.join(source_dir, lesson + ".json")
        if not os.path.exists(origin):
            print(f"  אין טקסט שמור ל-{lesson} בריצה '{args.source}'")
            continue
        before = json.load(io.open(origin, encoding="utf-8"))
        reference = normalise(io.open(os.path.join(folder, lesson + ".txt"), encoding="utf-8").read())
        system = build_prompt(item.get("teacher") or "", "", with_table=not args.no_table,
                              path=args.prompt)

        began = time.time()
        fixed, went_in, came_out, chunks = correct_text(
            client, args.model, system, before.get("text", ""),
            args.chunk_words, args.workers, args.max_tokens)
        took = time.time() - began
        money = cost_in_dollars(args.model, went_in, came_out)
        spent += money

        row = {"lesson": lesson, "set": item.get("set"), "teacher": item.get("teacher"),
               "fields": fields, "score": score_words(reference, normalise(fixed)),
               "audio_seconds": before.get("audio_seconds", 0.0), "seconds": round(took, 1),
               "repair": None, "gpu": "לא נעשה שימוש בכרטיס המסך",
               "before": before.get("score"), "chunks": chunks,
               "tokens": {"in": went_in, "out": came_out}, "dollars": round(money, 4),
               "text": fixed}
        with io.open(saved, "w", encoding="utf-8") as handle:
            json.dump(row, handle, ensure_ascii=False, indent=1)
        rows.append(row)

        was = before.get("score") or {}
        gained = row["score"]["correct"] - (was.get("correct") or 0)
        print(f"  {lesson} ({item.get('teacher')}): {was.get('correct')}/{was.get('words')} ← "
              f"{row['score']['correct']}/{row['score']['words']} ({gained:+d} מילים), "
              f"שגיאה {was.get('error_rate')}% ← {row['score']['error_rate']}% | "
              f"{chunks} קטעים ב-{took:.0f} שניות | {money:.3f} דולר")

    if not rows:
        print("לא נמדד אף שיעור")
        return 2

    summary = {"label": args.save, "set": args.set, "fields": fields, "all": summarise(rows),
               "groups": {group: summarise([row for row in rows if row.get("set") == group])
                          for group in sorted({str(row.get("set")) for row in rows})},
               "lessons": [{key: row[key] for key in ("lesson", "set", "teacher", "score",
                                                      "audio_seconds", "seconds")} for row in rows]}
    with io.open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=1)

    for name, part in [("הכול", summary["all"]), *summary["groups"].items()]:
        print(f"{args.save} · {name}: {part['correct']}/{part['words']} מילים נכונות ({part['percent']}%, "
              f"רווח סמך {part['ci'][0]} עד {part['ci'][1]}), שיעור שגיאה {part['error_rate']}%, "
              f"{part['lessons']} שיעורים")
    print(f"עלות ההרצה בפועל: {spent:.3f} דולר (כ-{spent * 3.7:.2f} שקלים)")

    if args.limit or args.lesson:
        print("מדידה חלקית — לא נרשמת בהיסטוריה ולא מושווית מול השיא.")
        return 0
    return record_and_compare(args.save, args.set, folder, rows, summary)


if __name__ == "__main__":
    sys.exit(main())
