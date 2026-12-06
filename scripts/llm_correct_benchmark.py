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
import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
sys.path.insert(0, os.path.join(HERE, "server"))
from lesson_benchmark import score_words, summarise, record_and_compare, missing_lessons  # noqa: E402
from regression_check import normalise  # noqa: E402
from lesson_benchmark import summary_file_name  # noqa: E402
# הליבה — חיתוך לקטעים, פנייה לממשק ומחירון — נמצאת בשרת, כדי שמה שנמדד כאן
# יהיה בדיוק מה שרץ כשלוחצים על הכפתור באתר.
from text_correction import (  # noqa: E402,F401
    MissingKey, PRICES, api_key as _server_api_key, correct_chunk, correct_text,
    correct_in_batch, cost_in_dollars, make_client, split_into_chunks,
    clean_answer, witness_messages, retry_cut, CHUNK_MAX_TOKENS, WITNESS_MAX_TOKENS,
)
from second_witness import parallel_parts, with_witnesses  # noqa: E402

PROMPT_PATH = os.path.join(HERE, "scripts", "prompts", "תיקון_שיעור_גמרא.md")


def api_key() -> str:
    """המפתח מהקובץ המקומי המוסתר. בכלי שורת הפקודה — עוצרים עם הודעה ברורה."""
    try:
        return _server_api_key()
    except MissingKey as error:
        raise SystemExit(str(error))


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
    parser.add_argument("--max-tokens", type=int, default=0,
                        help="תקרת התשובה לקטע. ברירת מחדל: כמו באתר — 8,000 בלי עדים, 16,000 עם עדים")
    parser.add_argument("--prompt", help="קובץ הנחיה חלופי, למדידת נוסח אחר")
    parser.add_argument("--no-table", action="store_true",
                        help="להריץ בלי טבלת השיבושים — כדי למדוד כמה היא תורמת")
    parser.add_argument("--daf-text", action="store_true",
                        help="להוסיף להנחיה את נוסח הדף הנלמד, ממאגר ספריא (לפי השדה daf של כל שיעור)")
    parser.add_argument("--daf-source", choices=("ארמית", "ביאור", "שניהם"), default="ארמית",
                        help="איזה נוסח של הדף להוסיף: הגמרא עצמה, הביאור העברי, או שניהם")
    parser.add_argument("--local-model",
                        help="מודל שפה מקומי ממחסן המודלים של המחשב, במקום מודל בענן (חינם, קטע אחרי קטע)")
    parser.add_argument("--local-device", choices=("cuda", "cpu"), help="איפה להריץ את המודל המקומי")
    parser.add_argument("--third-from", dest="third",
                        help="שם ריצה שמורה של מנוע שלישי: עד נוסף לצד השני (רק עם --second-from)")
    parser.add_argument("--second-from", dest="second",
                        help="שם ריצה שמורה של מנוע אחר: התמלול שלה ניתן למתקן כעד נוסף (רק עם --batch)")
    parser.add_argument("--batch", action="store_true",
                        help="עיבוד לא דחוף בחצי מחיר: התשובות מגיעות אחרי דקות עד שעה")
    parser.add_argument("--dry-run", action="store_true",
                        help="רק להראות כמה קטעים ומה ההערכה — בלי לשלוח ובלי לשלם")
    args = parser.parse_args()
    if not args.max_tokens:
        # אותה תקרה כמו באתר (06.12.2026): עם עדים התשובה ארוכה יותר, ובתקרה של 8,000 קטעים נקטעו
        args.max_tokens = WITNESS_MAX_TOKENS if args.second else CHUNK_MAX_TOKENS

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

    if args.local_model:
        if args.batch:
            print("--local-model אינו עובד עם --batch: מודל מקומי רץ כאן, קטע אחרי קטע")
            return 2
        args.model = "local:" + args.local_model      # כך המדידה נרשמת בשם המודל המקומי, ובעלות אפס
        args.workers = 1
    fields = {"מקור": args.source, "model": args.model, "chunk_words": str(args.chunk_words)}
    if args.max_tokens != 8000:
        fields["תקרת תשובה"] = str(args.max_tokens)
    if not args.local_model:
        fields["קטע שנקטע"] = "נשלח שוב"     # מ-06.12.2026; מדידות קודמות השאירו קטע שנקטע בלי תיקון
    if args.no_table:
        fields["טבלה"] = "בלי"
    if args.prompt:
        fields["הנחיה"] = os.path.basename(args.prompt)
    # גם תוכן ההנחיה נחתם: שינוי בנוסח בלי שינוי בשם הקובץ אסור שייראה כאותה מדידה (מפת הכשלים, ממצא 6)
    import hashlib
    fields["חתימת ההנחיה"] = hashlib.sha256(io.open(args.prompt or PROMPT_PATH, encoding="utf-8").read()
                                            .encode("utf-8")).hexdigest()[:10]
    if args.daf_text:
        # המדידה הראשונה נרשמה כ"ספריא" לפני שנוספה הבחירה, ולכן הארמית שומרת על השם הזה
        fields["טקסט הדף"] = "ספריא" if args.daf_source == "ארמית" else f"ספריא, {args.daf_source}"
    if args.batch:
        fields["עיבוד"] = "לא דחוף"
    if args.second:
        if not args.batch:
            print("--second-from עובד רק יחד עם --batch")
            return 2
        if not os.path.isdir(os.path.join(folder, "runs", args.second)):
            print(f"אין ריצה שמורה בשם '{args.second}'")
            return 2
        fields["עד שני"] = args.second
        if args.third:
            if not os.path.isdir(os.path.join(folder, "runs", args.third)):
                print(f"אין ריצה שמורה בשם '{args.third}'")
                return 2
            fields["עד שלישי"] = args.third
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

    if args.local_model:
        from local_corrector import LocalClient, load_generator, ollama_generator
        if args.local_model.startswith("ollama:"):
            # מודל שרשום בתוכנת ההרצה המקומית — אותה תוכנה שהאתר מתחבר אליה
            print(f"  פונה לתוכנת ההרצה המקומית, מודל {args.local_model[7:]}...")
            generate = ollama_generator(args.local_model[7:])
        else:
            print(f"  טוען את המודל המקומי {args.local_model}...")
            generate = load_generator(args.local_model, args.local_device)
        client = LocalClient(generate, answer_limit=args.max_tokens)
    else:
        client = make_client(api_key())
    os.makedirs(out_dir, exist_ok=True)

    def system_for(item) -> str:
        source = ""
        if args.daf_text:
            from sefaria_daf import daf_text
            source = daf_text(item.get("daf") or "", kind=args.daf_source)
            if not source:
                print(f"  אין נוסח דף ל-{item['lesson']} ({item.get('daf')}); השיעור הזה יתוקן בלי נוסח")
        return build_prompt(item.get("teacher") or "", source, with_table=not args.no_table, path=args.prompt)

    batched: dict[str, dict] = {}
    if args.batch:
        # כל הקטעים של כל השיעורים שעוד לא נמדדו נשלחים יחד, ונאספים כשהעיבוד מסתיים
        jobs, plan, plain = [], {}, {}
        for item in index:
            lesson = item["lesson"]
            saved = os.path.join(out_dir, lesson + ".json")
            origin = os.path.join(source_dir, lesson + ".json")
            if os.path.exists(saved) and json.load(io.open(saved, encoding="utf-8")).get("fields") == fields:
                continue
            if not os.path.exists(origin):
                continue
            chunks = split_into_chunks(json.load(io.open(origin, encoding="utf-8")).get("text", ""), args.chunk_words)
            system = system_for(item)
            plan[lesson] = len(chunks)
            messages = chunks
            if args.second:
                # לכל קטע מצורף הקטע המקביל מהתמלול של המנוע השני
                other = os.path.join(folder, "runs", args.second, lesson + ".json")
                if os.path.exists(other):
                    messages = witness_messages(chunks, json.load(io.open(other, encoding="utf-8")).get("text", ""))
                    third = os.path.join(folder, "runs", args.third, lesson + ".json") if args.third else ""
                    if third and os.path.exists(third):
                        seconds = parallel_parts(chunks, json.load(io.open(other, encoding="utf-8")).get("text", ""))
                        thirds = parallel_parts(chunks, json.load(io.open(third, encoding="utf-8")).get("text", ""))
                        messages = [with_witnesses(c, s, t) for c, s, t in zip(chunks, seconds, thirds)]
                else:
                    print(f"  אין תמלול שני ל-{lesson}; השיעור הזה יתוקן בלי עד נוסף")
            for number, (chunk, message) in enumerate(zip(chunks, messages)):
                key = f"{lesson}--{number}"
                plain[key] = chunk
                jobs.append((key, system, message))
        if jobs:
            # קטע אחד נשלח קודם במסלול הרגיל: כך נקבעת צורת הבקשה שהמודל הזה מקבל
            first_key, first_system, first_chunk = jobs[0]
            text, went_in, came_out, cut = correct_chunk(client, args.model, first_system, first_chunk, args.max_tokens)
            batched[first_key] = {"text": text or first_chunk, "tokens_in": went_in, "tokens_out": came_out,
                                  "truncated": cut, "dollars": cost_in_dollars(args.model, went_in, came_out)}
            print(f"  נשלחים {len(jobs) - 1} קטעים לעיבוד לא דחוף...")
            batched.update(correct_in_batch(client, args.model, jobs[1:], args.max_tokens,
                                            say=lambda text: print("  " + text)))
            for key, _system, message in jobs:
                part = batched[key]
                if part["truncated"] and not part.get("failed") and not args.local_model:
                    try:
                        fixed, more_in, more_out, cut = retry_cut(client, args.model, _system, message, args.max_tokens)
                    except Exception as error:      # ניסיון חוזר שנכשל לא מפיל את כל המדידה שכבר שולמה
                        print(f"  קטע {key}: הניסיון החוזר נכשל ({error}); נשאר בלי תיקון")
                        continue
                    print(f"  קטע {key} נקטע בתקרת האורך — נשלח שוב עם תקרה כפולה: {'עדיין נקטע' if cut else 'תוקן'}")
                    part.update(text=fixed, truncated=cut, tokens_in=part["tokens_in"] + more_in,
                                tokens_out=part["tokens_out"] + more_out,
                                dollars=part["dollars"] + cost_in_dollars(args.model, more_in, more_out))
            if args.second:
                # קטע שנקטע או שנכשל חוזר מהשרת כמו שנשלח, כלומר עם שני התמלולים.
                # כאן הוא מוחלף בקטע הראשי לבדו, וסימוני הקטעים מוסרים מכל תשובה.
                for key, chunk in plain.items():
                    part = batched[key]
                    part["text"] = chunk if part["truncated"] else clean_answer(part["text"], chunk)
        for lesson, count in plan.items():
            parts = [batched[f"{lesson}--{number}"] for number in range(count)]
            batched[lesson] = {"text": " ".join(part["text"] for part in parts if part["text"]),
                               "tokens_in": sum(part["tokens_in"] for part in parts),
                               "tokens_out": sum(part["tokens_out"] for part in parts), "chunks": count,
                               "truncated": sum(bool(part["truncated"]) for part in parts),
                               "dollars": sum(part["dollars"] for part in parts)}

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
        began = time.time()
        if args.batch:
            if lesson not in batched:
                continue
            outcome = batched[lesson]
        else:
            outcome = correct_text(client, args.model, system_for(item), before.get("text", ""),
                                   args.chunk_words, args.workers, args.max_tokens)
        fixed, went_in, came_out, chunks = (outcome["text"], outcome["tokens_in"],
                                            outcome["tokens_out"], outcome["chunks"])
        if outcome["truncated"]:
            print(f"  ⚠ {outcome['truncated']} קטעים נקטעו בגלל תקרת האורך ונשארו ללא תיקון. "
                  f"כדאי להקטין את --chunk-words.")
        took = time.time() - began
        money = outcome["dollars"] if args.batch else cost_in_dollars(args.model, went_in, came_out)
        spent += money

        row = {"lesson": lesson, "set": item.get("set"), "teacher": item.get("teacher"),
               "fields": fields, "score": score_words(reference, normalise(fixed)),
               "audio_seconds": before.get("audio_seconds", 0.0), "seconds": round(took, 1),
               "repair": None, "gpu": "לא נעשה שימוש בכרטיס המסך",
               "before": before.get("score"), "chunks": chunks,
               "tokens": {"in": went_in, "out": came_out}, "dollars": round(money, 4),
               "truncated": outcome.get("truncated", 0), "text": fixed}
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

    summary_path = os.path.join(out_dir, summary_file_name(bool(args.limit or args.lesson)))
    stamp = time.strftime("%Y-%m-%d %H:%M")
    if os.path.isfile(summary_path):
        try:     # הרצה חוזרת אינה מזיזה את זמן המדידה (נמצא בסקירה, 06.12.2026)
            old = json.load(io.open(summary_path, encoding="utf-8"))
            stamp = old.get("stamp") or stamp if old.get("fields") == fields else stamp
        except (OSError, ValueError):
            pass
    summary = {"label": args.save, "set": args.set, "stamp": stamp, "fields": fields, "all": summarise(rows),
               "groups": {group: summarise([row for row in rows if row.get("set") == group])
                          for group in sorted({str(row.get("set")) for row in rows})},
               "lessons": [{key: row[key] for key in ("lesson", "set", "teacher", "score",
                                                      "audio_seconds", "seconds")} for row in rows]}
    with io.open(os.path.join(out_dir, summary_file_name(bool(args.limit or args.lesson))), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=1)

    for name, part in [("הכול", summary["all"]), *summary["groups"].items()]:
        print(f"{args.save} · {name}: {part['correct']}/{part['words']} מילים נכונות ({part['percent']}%, "
              f"רווח סמך {part['ci'][0]} עד {part['ci'][1]}), שיעור שגיאה {part['error_rate']}%, "
              f"{part['lessons']} שיעורים")
    print(f"עלות ההרצה בפועל: {spent:.3f} דולר (כ-{spent * 3.7:.2f} שקלים)")

    if args.limit or args.lesson:
        print("מדידה חלקית — לא נרשמת בהיסטוריה ולא מושווית מול השיא.")
        return 0
    missing = missing_lessons(index, rows)
    if missing:
        print(f"⚠ חסרים {len(missing)} שיעורים ({', '.join(missing[:5])}). מדידה חלקית לא נרשמת בהיסטוריה — "
              "היא הייתה נראית כחומר חדש וכ'מדידה ראשונה'.")
        return 3
    return record_and_compare(args.save, args.set, folder, rows, summary)


if __name__ == "__main__":
    sys.exit(main())
