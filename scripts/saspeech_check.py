# -*- coding: utf-8 -*-
"""מודד את המנוע על מדגם ההקראה saspeech.

למה המדגם הזה
--------------
מדגם הבדיקה שלנו היה 349 מילים — שלוש דקות. בגודל כזה טווח
אי-הוודאות הוא כ-4.5 נקודות, ושני קטעים נושאים שליש מהשגיאות.
אי אפשר לקבוע ממנו דבר.

saspeech נותן כ-4 שעות, 2,986 אמירות, בדובר אחד. הוא פתוח לגמרי
והמודל לא אומן עליו.

שלוש הסתייגויות, וכולן כתובות בתיאור המדגם עצמו
-----------------------------------------------
1. **ההפניה מעוגנת בתמלול מכונה.** התמלולים נוצרו בתיקון ידני של
   פלט Whisper large-v2. המודל שלנו הוא נגזרת של ויספר, ולכן
   ייתכן שהוא "מסכים" עם ההפניה יותר ממה שמגיע לו. המספר שיוצא
   מכאן אופטימי במידה לא ידועה.

2. **מוסכמת מספרים מפורשת.** מספרים קטנים מעשר נכתבו במילים,
   גדולים יותר בספרות. אצלנו המנוע כותב לפי שיקולו, וזה בדיוק
   מקור השגיאות שזוהה במדידות קודמות. לכן נמדד גם בלי המוסכמה.

3. **דובר אחד באולפן.** הגייה נקייה מדי. המספר כאן טוב יותר ממה
   שיתקבל על הקלטה אמיתית, והוא מתאים לתפיסת נסיגות — לא לקביעת
   "כמה אנחנו טובים בשטח".

שימוש
-----
    python scripts/saspeech_check.py --limit 200 --save בסיס-saspeech
"""
from __future__ import annotations

import argparse
import io
import os
import re
import sys
import time

sys.path.insert(0, "scripts")
sys.path.insert(0, "server")
import regression_check as rc  # noqa: E402

rc.require_project_python()
rc.add_gpu_dll_dirs()

# 07.12.2026: הועבר לכונן החיצוני כשהכונן הראשי התמלא (קובץ הזיכרון הזמני של חלונות גדל ל-30 גיגה).
# אם יוחזר לכונן הראשי — ייקרא משם קודם.
DATA_DIR = next((d for d in (os.path.join("benchmark_private", "saspeech"), "D:/archive-from-c/saspeech")
                 if os.path.isdir(d)), os.path.join("benchmark_private", "saspeech"))

# מילות המילוי שהמדגם מסמן במפורש. המנוע שלנו לרוב אינו מתמלל
# אותן כלל, וספירתן כשגיאה מודדת מוסכמת סימון ולא איכות תמלול.
FILLERS = {"אה", "אהמ", "אמ", "המ"}

NUM_WORDS = {
    "אפס": 0, "אחת": 1, "אחד": 1, "שתיים": 2, "שניים": 2, "שתי": 2, "שני": 2,
    "שלוש": 3, "שלושה": 3, "ארבע": 4, "ארבעה": 4, "חמש": 5, "חמישה": 5,
    "שש": 6, "שישה": 6, "שבע": 7, "שבעה": 7, "שמונה": 8, "תשע": 9, "תשעה": 9,
    "עשר": 10, "עשרה": 10,
}


def fold_numbers(tokens):
    """מאחד מספר בספרות ומספר במילים לצורה אחת.

    המדגם כותב מתחת לעשר במילים ומעליו בספרות. המנוע אינו מכיר
    את המוסכמה הזאת, וכל פער כזה נספר כשגיאה אף שהתמלול נכון.
    """
    out = []
    for t in tokens:
        if t.isdigit():
            out.append("<מספר:%d>" % int(t))
        elif t in NUM_WORDS:
            out.append("<מספר:%d>" % NUM_WORDS[t])
        else:
            out.append(t)
    return out


def drop_fillers(tokens):
    return [t for t in tokens if t not in FILLERS]


DEFAULT_MODEL, DEFAULT_COMPUTE = "ivrit-ai/whisper-large-v3-ct2", "float16"
JOBS_DIR = os.path.join("server", "lora_runs", "jobs")


def resolve_model(model, jobs_dir=JOBS_DIR):
    """מה לטעון בפועל. שם של מנוע שאומן אצלנו (lora:שם-הריצה) הופך לתיקייה שלו.

    עד 01.12.2026 הכלי מדד רק את המנוע המדויק. כדי לדעת אם אימון פגע בעברית
    רגילה צריך למדוד באותו כלי גם את המנוע המהיר ואת המנועים שאומנו ממנו.
    """
    if model.startswith("lora:"):
        folder = os.path.join(jobs_dir, model[5:], "ct2")
        if not os.path.isfile(os.path.join(folder, "model.bin")):
            raise SystemExit("אין מנוע מוכן בתיקייה %s" % folder)
        return folder
    return model


def iter_rows(limit=None):
    """קורא את המדגם במנות קטנות ומחזיר אמירה אחת בכל פעם.

    הגרסה הראשונה קראה קובץ שלם לזיכרון וקרסה. קובץ אחד הוא 366
    מגה של שמע דחוס, ופריסתו לאובייקטים בפייתון תופסת כמה ג'יגה —
    המחשב נגמר לו הזיכרון והתהליך מת.

    כאן הקריאה היא במנות של 16 אמירות, ואין רגע שבו יותר מהן
    נמצאות בזיכרון. זה גם מאפשר להריץ את כל 2,986 האמירות בלי
    לדאוג לגודל.
    """
    import pyarrow.parquet as pq
    files = sorted(f for f in os.listdir(DATA_DIR) if f.endswith(".parquet"))
    if not files:
        raise SystemExit("אין קובצי מדגם ב-%s" % DATA_DIR)
    seen = 0
    for name in files:
        pf = pq.ParquetFile(os.path.join(DATA_DIR, name))
        for batch in pf.iter_batches(batch_size=16):
            for row in batch.to_pylist():
                yield row
                seen += 1
                if limit and seen >= limit:
                    return


def count_rows():
    import pyarrow.parquet as pq
    total = 0
    for name in sorted(f for f in os.listdir(DATA_DIR) if f.endswith(".parquet")):
        total += pq.ParquetFile(os.path.join(DATA_DIR, name)).metadata.num_rows
    return total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None,
                    help="כמה אמירות למדוד. בלי זה — כל המדגם")
    ap.add_argument("--save", default=None, help="שם לרישום ביומן")
    ap.add_argument("--model", default=DEFAULT_MODEL,
                    help="איזה מנוע למדוד: שם מהמאגר, או lora:שם-הריצה למנוע שאומן אצלנו")
    ap.add_argument("--compute-type", default=DEFAULT_COMPUTE)
    ap.add_argument("--device", default="cuda")
    args = ap.parse_args()

    total = count_rows()
    planned = min(args.limit, total) if args.limit else total
    print("המדגם מכיל %d אמירות · נמדדות %d" % (total, planned))

    import numpy as np
    import soundfile as sf
    from faster_whisper import WhisperModel

    print("טוען את המנוע...")
    model = WhisperModel(resolve_model(args.model), device=args.device, compute_type=args.compute_type)
    print("נטען.")
    print()

    strict = {"c": 0, "n": 0}
    folded = {"c": 0, "n": 0}
    audio_s = 0.0
    t0 = time.time()
    tmp = os.path.join(DATA_DIR, "_current.wav")

    for i, row in enumerate(iter_rows(args.limit), 1):
        a = row["audio"]
        # המדגם שומר את השמע כבתים בתוך הטבלה
        if isinstance(a, dict) and a.get("bytes"):
            data, sr = sf.read(io.BytesIO(a["bytes"]), dtype="float32")
        elif isinstance(a, dict) and a.get("array") is not None:
            data, sr = np.asarray(a["array"], dtype="float32"), a.get("sampling_rate", 44100)
        else:
            continue
        if data.ndim > 1:
            data = data.mean(axis=1)
        audio_s += len(data) / float(sr)
        sf.write(tmp, data, sr)

        segs, _ = model.transcribe(tmp, language="he")
        heard = " ".join(s.text.strip() for s in segs)

        ref = drop_fillers(rc.normalise(row["text"]))
        hyp = drop_fillers(rc.normalise(heard))
        strict["c"] += rc.count_correct(ref, hyp)
        strict["n"] += len(ref)

        rf, hf = fold_numbers(ref), fold_numbers(hyp)
        folded["c"] += rc.count_correct(rf, hf)
        folded["n"] += len(rf)

        if i % 50 == 0:
            print("   %d/%d · %d מתוך 100"
                  % (i, planned, round(100.0 * strict["c"] / max(1, strict["n"]))))

    elapsed = time.time() - t0
    if os.path.exists(tmp):
        os.unlink(tmp)

    def pct(d):
        return 100.0 * d["c"] / d["n"] if d["n"] else 0.0

    print()
    print("=" * 70)
    print("כמה מילים יצאו נכון")
    print("=" * 70)
    print("  אמירות:        %d" % planned)
    print("  שמע:           %.1f דקות" % (audio_s / 60))
    print("  מילים במבחן:   %d" % strict["n"])
    print()
    print("  כפי שהוא:                  %d מתוך %d = %.0f מתוך 100"
          % (strict["c"], strict["n"], pct(strict)))
    print("  אחרי איחוד צורת מספרים:    %d מתוך %d = %.0f מתוך 100"
          % (folded["c"], folded["n"], pct(folded)))
    print()
    lo, hi = rc.wilson(strict["c"], strict["n"])[1:]
    print("  טווח אי-ודאות: %.1f עד %.1f" % (lo, hi))
    print("  זמן עיבוד: %.1f דקות · יחס %.3f"
          % (elapsed / 60, elapsed / audio_s if audio_s else 0))
    print()
    print("  לשם השוואה, הרף למדגם מהסוג הזה (הקראת ספר): 94 מתוך 100.")
    print("  שימו לב: ההפניה כאן נוצרה בתיקון ידני של תמלול מכונה")
    print("  מוויספר, והמודל שלנו הוא נגזרת של ויספר — ייתכן שהמספר")
    print("  מחמיא לנו במידה שאי אפשר לכמת.")

    if args.save:
        rc.record_simple(
            label=args.save, topic="modern-hebrew",
            correct=strict["c"], total=strict["n"],
            benchmark="saspeech-%d" % planned,
            extra={
                "fields": {"model": args.model, "compute_type": args.compute_type},
                "utterances": planned,
                "audio_seconds": round(audio_s, 1),
                "realtime_factor": round(elapsed / audio_s, 3) if audio_s else None,
                "folded_numbers_correct": folded["c"],
                "normalisation": rc.normalisation_fingerprint(),
                "note": "ההפניה נוצרה בתיקון ידני של תמלול מכונה מוויספר",
            },
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
