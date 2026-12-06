#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""בדיקת רגרסיה — מודד את המערכת כולה לפני ואחרי שינוי.

למה זה קיים:
    שינוי בסביבה — החלפת ספרייה, עדכון גרסה — יכול לשבור דברים
    רחוק מהמקום שנגעו בו. הדרך היחידה לדעת היא למדוד את אותם
    דברים בדיוק לפני ואחרי, ולהשוות מספרים.

    בלי מדידת "לפני" אי אפשר להוכיח שלא הייתה רגרסיה. אפשר רק
    לקוות.

מה נמדד:
    1. תמלול עברית רגילה — ספירת מילים נכונות מול תמלול מאומת.
    2. מהירות התמלול.
    3. מהירות ההקראה.
    4. הניקוד האוטומטי.
    5. שכפול הקול.
    6. מה רץ על כרטיס המסך ומה על המעבד.

ההשוואה היא מול השיא ההיסטורי, ולא מול המדידה הקודמת:
    אם היינו ב-60, ירדנו ל-50 והגענו ל-55 — ההשוואה לקודמת מראה
    שיפור, אבל אנחנו חמש מילים מתחת למה שכבר הושג. זאת רגרסיה,
    והיא חייבת להיות מדווחת ככזאת.

    python scripts/regression_check.py --save לפני
    python scripts/regression_check.py --save אחרי
    python scripts/regression_check.py --compare אחרי
    python scripts/regression_check.py --history
"""
import argparse
import glob
import hashlib
import io
import json
import os
import re
import sys
import time
import unicodedata

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "server"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np  # noqa: E402

sys.path.insert(0, os.path.join(HERE, "scripts"))
try:
    import machine_state as ms
except ImportError:
    ms = None

BENCH_DIR = os.path.join(HERE, "benchmark_private", "approved")
AUDIO_DIR = os.path.join(HERE, "benchmark_private", "audio")
RESULTS_DIR = os.path.join(HERE, "benchmark_private", "regression")

#: יומן כל המדידות, לפי הסדר. שורה אחת לכל מדידה.
#:
#: למה יומן ולא שתי תמונות מצב: השוואה בין שתי מדידות סמוכות
#: מסתירה את הטעות המסוכנת ביותר. אם היינו ב-60, ירדנו ל-50
#: והגענו ל-55 — ההשוואה האחרונה מראה שיפור, בעוד שבפועל אנחנו
#: 5 מילים מתחת למה שכבר היה לנו.
#:
#: לכן ההשוואה כאן היא תמיד **מול השיא ההיסטורי**, ולא מול הקודם.
JOURNAL = os.path.join(RESULTS_DIR, "journal.jsonl")

#: הנושאים הנמדדים.
#:
#: השמות אינם חדשים: ששת הראשונים הם החיתוכים שכבר מוגדרים
#: ב-benchmarks/README.md ומשמשים את מערך המבחן הקפוא. שני
#: האחרונים הם יכולות אחרות שאינן תמלול.
#:
#: למה לא להמציא שמות משלנו: שתי רשימות נושאים לאותו דבר פירושן
#: שתי מערכות מדידה מקבילות, ואי אפשר להצליב ביניהן. מדידה
#: שנרשמה תחת שם אחד לא תימצא לעולם תחת השני.
#:
#: ולמה בכלל להפריד: מדידה של הגייה אשכנזית ומדידה של עברית
#: מודרנית נראות ביומן זהות לחלוטין — שתיהן "כך מילים נכונות
#: מתוך כך" — והן נמדדות על חומר אחר ומול רף אחר לגמרי.
TOPICS = {
    "modern-hebrew": "עברית מודרנית",
    "torah-lesson": "שיעור תורה",
    "gemara-aramaic": "גמרא וארמית",
    "ashkenazi-pronunciation": "הגייה אשכנזית",
    "noisy-audio": "שמע רועש",
    "long-form": "הקלטה ארוכה",
    "speaker-id": "זיהוי מי מדבר",
    "tts": "הקראת טקסט בקול",
}
DEFAULT_TOPIC = "modern-hebrew"

NIKUD = re.compile(r"[֑-ׇ]")
FINALS = {"ך": "כ", "ם": "מ", "ן": "נ",
          "ף": "פ", "ץ": "צ"}


def normalise(text):
    """משווה בלי ניקוד, בלי פיסוק ובלי הבדל באותיות סופיות."""
    text = unicodedata.normalize("NFC", text or "")
    text = NIKUD.sub("", text)
    text = re.sub(r"[^א-תA-Za-z0-9\s]", " ", text)
    text = "".join(FINALS.get(c, c) for c in text)
    return [w for w in text.lower().split() if w]


def count_correct(ref, hyp):
    """כמה מילים נכונות, לפי יישור מילה-למילה.

    ספירה פשוטה של מילים משותפות אינה מספיקה: היא סופרת מילה
    שהופיעה במקום הלא נכון כנכונה.
    """
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if ref[i - 1] == hyp[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
    # מהלך אחורה כדי לספור התאמות מדויקות
    i, j, correct = n, m, 0
    while i > 0 and j > 0:
        if ref[i - 1] == hyp[j - 1] and d[i][j] == d[i - 1][j - 1]:
            correct += 1
            i -= 1
            j -= 1
        elif d[i][j] == d[i - 1][j - 1] + 1:
            i -= 1
            j -= 1
        elif d[i][j] == d[i - 1][j] + 1:
            i -= 1
        else:
            j -= 1
    return correct


def wilson(c, n, z=1.96):
    if not n:
        return 0.0, 0.0, 0.0
    import math
    p = c / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p * 100, max(0.0, centre - half) * 100, min(1.0, centre + half) * 100


# ------------------------------------------------------------------ המדידות

#: קובץ רשימת החבילות המלאה, לנקודת חזרה.
#:
#: למה זה נחוץ: התקנת חבילה אחת משדרגת תלויות **בשקט**. בניסיון
#: אחד התקנה של מנוע הגרפים שדרגה את numpy מ-2.4.4 ל-2.5, מה
#: ששבר את numba, ששבר את librosa, ששבר את שכפול הקול.
#:
#: החזרה לא הייתה שלמה: הוחזר מה שהותקן ביודעין, אבל לא מה
#: שהשתנה כנזק צדדי. בלי רשימה מלאה אי אפשר לדעת מה זז.
FREEZE_DIR = os.path.join(RESULTS_DIR, "freeze")


def freeze_packages(label):
    """שומר את רשימת החבילות המלאה."""
    import subprocess
    os.makedirs(FREEZE_DIR, exist_ok=True)
    path = os.path.join(FREEZE_DIR, f"{label}.txt")
    try:
        r = subprocess.run([sys.executable, "-m", "pip", "freeze"],
                           capture_output=True, text=True, timeout=120,
                           encoding="utf-8", errors="replace")
        if r.returncode == 0:
            io.open(path, "w", encoding="utf-8").write(r.stdout)
            return path
    except Exception:
        pass
    return None


def compare_packages(label_a, label_b):
    """מה השתנה בין שתי רשימות חבילות."""
    pa = os.path.join(FREEZE_DIR, f"{label_a}.txt")
    pb = os.path.join(FREEZE_DIR, f"{label_b}.txt")
    if not (os.path.exists(pa) and os.path.exists(pb)):
        return None

    def read(p):
        out = {}
        for line in io.open(p, encoding="utf-8"):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "==" in line:
                n, v = line.split("==", 1)
                out[n.lower()] = v
        return out

    a, b = read(pa), read(pb)
    changed = [(n, a[n], b[n]) for n in a if n in b and a[n] != b[n]]
    added = [n for n in b if n not in a]
    removed = [n for n in a if n not in b]
    return {"changed": changed, "added": added, "removed": removed}


def measure_environment():
    import importlib.metadata as md
    out = {}
    for n in ("torch", "faster-whisper", "ctranslate2", "onnxruntime",
              "onnxruntime-gpu", "transformers", "numpy"):
        try:
            out[n] = md.version(n)
        except Exception:
            out[n] = None
    try:
        import onnxruntime as ort
        out["onnx_providers"] = ort.get_available_providers()
    except Exception as e:
        out["onnx_providers"] = [f"שגיאה: {type(e).__name__}"]
    try:
        import torch
        out["cuda_available"] = bool(torch.cuda.is_available())
        out["cuda_version"] = torch.version.cuda
    except Exception:
        out["cuda_available"] = False
        out["cuda_version"] = None
    try:
        import ctranslate2 as ct2
        out["ct2_cuda_devices"] = ct2.get_cuda_device_count()
    except Exception:
        out["ct2_cuda_devices"] = 0
    return out


def normalisation_fingerprint():
    """טביעת אצבע של כלל הנרמול עצמו.

    זאת המלכודת המסוכנת ביותר במדידת תמלול, והיא מתועדת במחקר:
    שינוי בכלל הנרמול לבדו הזיז את שיעור השגיאה ב-10 עד 34 נקודות
    בשפות עם ניקוד — בלי ששום דבר במנוע השתנה. הסיבה: נרמול
    שמפרק מילים מנפח את מספר מילות ההתייחסות, והמכנה גדל.

    בעברית זה חמור במיוחד: ניקוד, כתיב מלא וחסר, גרשיים בקיצורים
    ואותיות סופיות — כל אחד מהם יכול לשנות את הציון יותר מכל
    שיפור אמיתי שנעשה אי פעם במנוע.

    לכן כלל הנרמול נחתם, והחתימה נשמרת לצד כל מדידה. שינוי בכלל
    שובר את רציפות הסדרה בדיוק כמו שינוי בנתוני המבחן.
    """
    import inspect
    src = inspect.getsource(normalise)
    try:
        import hebrew_spelling
        src += inspect.getsource(hebrew_spelling.same_word)
        src += hebrew_spelling.MATRES + str(hebrew_spelling.MIN_SKELETON)
    except Exception:
        pass
    return hashlib.sha256(src.encode("utf-8")).hexdigest()[:12]


def benchmark_fingerprint(clips):
    """טביעת אצבע של נתוני המבחן עצמם.

    למה זה הכרחי: ההשוואה בין מדידות נעשתה עד כה לפי מספר המילים
    בלבד. זה הספיק כל עוד נתוני המבחן קבועים — אבל ברגע שמתקנים
    טקסט הפניה שגוי, מספר המילים עשוי להישאר זהה והציון יעלה,
    ואז תיקון בנתונים נראה בדיוק כמו שיפור במנוע.

    זה קרה בפועל: בהפניה היה כתוב "ארה ב" — שתי מילים שבורות,
    שריד של ארה"ב שהגרשיים שלו נמחקו. המנוע כתב "ארצות הברית",
    שזה מה שנאמר בשמע, וקיבל שתי שגיאות על תמלול נכון. תיקון
    ההפניה מעלה את הציון בארבע מילים בלי שהמנוע השתנה במאום.

    לכן כל מדידה נושאת טביעת אצבע של הטקסטים שהיא נמדדה מולם,
    ומדידות עם טביעות שונות אינן מושוות זו לזו. עדיף להתחיל
    סדרה חדשה מאשר לרשום שיפור שלא היה.
    """
    h = hashlib.sha256()
    for path in clips:
        try:
            meta = json.load(io.open(path, encoding="utf-8"))
        except Exception:
            continue
        h.update(("%s%s" % (meta.get("audio", ""),
                                     meta.get("text", ""))).encode("utf-8"))
    return h.hexdigest()[:12]


def measure_transcription(model_name, device, compute_type, limit=None):
    """תמלול עברית רגילה מול תמלול מאומת."""
    from faster_whisper import WhisperModel

    clips = sorted(glob.glob(os.path.join(BENCH_DIR, "*.json")))
    if limit:
        clips = clips[:limit]
    if not clips:
        return {"error": "אין קטעי בדיקה"}

    t0 = time.time()
    model = WhisperModel(model_name, device=device, compute_type=compute_type)
    load_s = time.time() - t0

    correct = total = 0
    audio_s = 0.0
    work_s = 0.0
    per_clip = []

    for path in clips:
        meta = json.load(io.open(path, encoding="utf-8"))
        audio = os.path.join(AUDIO_DIR, meta["audio"])
        if not os.path.exists(audio):
            # קובץ חסר משנה את מספר המילים, והמדידה הייתה נרשמת כ"נקודת בסיס חדשה" (מפת הכשלים, ממצא 4)
            return {"error": f"חסר קובץ שמע: {meta['audio']}. מדידה חלקית אינה נרשמת."}
        ref = normalise(meta["text"])
        t0 = time.time()
        segments, _info = model.transcribe(audio, language="he", beam_size=5,
                                           vad_filter=False)
        heard = " ".join(s.text.strip() for s in segments)
        work_s += time.time() - t0
        audio_s += float(meta.get("seconds", 0) or 0)

        c = count_correct(ref, normalise(heard))
        correct += c
        total += len(ref)
        per_clip.append({"name": meta["name"], "correct": c, "words": len(ref)})

    pct, lo, hi = wilson(correct, total)
    return {
        "model": model_name, "device": device, "compute_type": compute_type,
        "benchmark": benchmark_fingerprint(clips),
        "normalisation": normalisation_fingerprint(),
        "clips": len(per_clip), "correct": correct, "words": total,
        "percent": round(pct, 2), "ci_low": round(lo, 2), "ci_high": round(hi, 2),
        "load_seconds": round(load_s, 1),
        "transcribe_seconds": round(work_s, 1),
        "audio_seconds": round(audio_s, 1),
        "realtime_factor": round(work_s / audio_s, 3) if audio_s else None,
        "per_clip": per_clip,
    }


def measure_tts(runs=3):
    try:
        import bluetts_engine as be
        import hebrew_phonemes as hp
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
    engine = be.get_engine()
    if not engine.available():
        return {"error": "מנוע ההקראה אינו מותקן"}
    engine.load()
    ipa = hp.phonemize("בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ",
                       "ashkenazi").ipa
    engine.synthesize(ipa, voice="female", steps=8, seed=1)   # חימום
    times, secs = [], 0.0
    for _ in range(runs):
        t0 = time.time()
        wav, sr = engine.synthesize(ipa, voice="female", steps=16, seed=1)
        times.append(time.time() - t0)
        secs = len(wav) / sr
    avg = sum(times) / len(times)
    return {
        "providers": engine.providers(),
        "audio_seconds": round(secs, 2),
        "seconds_per_run": round(avg, 2),
        "realtime_factor": round(avg / secs, 2) if secs else None,
        "ipa": ipa,
    }


def measure_nikud():
    try:
        from hebrew_nikud import get_nikud, strip_helpers, coverage
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
    n = get_nikud()
    if not n.available():
        return {"error": "המנקד אינו מותקן"}
    t0 = time.time()
    n.load()
    load_s = time.time() - t0
    text = "הגמרא אומרת שהדבר תלוי במחלוקת רבי יוחנן ורבי שמעון"
    t0 = time.time()
    out = strip_helpers(n.add_nikud(text))
    work_s = time.time() - t0
    return {
        "load_seconds": round(load_s, 2),
        "seconds": round(work_s, 2),
        "coverage": coverage(out)[2],
        "output": out,
    }


def measure_cloning():
    try:
        import voice_cloning as vc
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
    c = vc.get_cloner()
    if not c.available():
        return {"error": "שכפול הקול אינו מותקן"}
    rng = np.random.default_rng(3)
    wav = (rng.standard_normal(int(6 * vc.SAMPLE_RATE)) * 0.1).astype(np.float32)
    t0 = time.time()
    z = c.encode(wav)
    ttl, dp = c.style_from_latent(z)
    work_s = time.time() - t0
    return {
        "seconds": round(work_s, 2),
        "frames": int(z.shape[-1]),
        "identity_std": round(float(np.std(ttl)), 5),
        "problems": c._sanity_check(ttl, dp),
    }


def measure_phonemes():
    """ממיר הצלילים אינו תלוי בספריות חיצוניות, ולכן חייב להיות זהה.

    שינוי כאן פירושו שמשהו אחר נשבר.
    """
    try:
        import hebrew_phonemes as hp
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
    words = ["תּוֹרָה", "שַׁבָּת", "אֱמֶת", "קוֹלוֹת", "מַלְכוּת", "גְּמָרָא"]
    return {w: hp.phonemize(w, "ashkenazi").ipa for w in words}


# ------------------------------------------------------------------- הרצה

def require_project_python():
    """עוצר אם הכלי רץ עם תקן פייתון שאינו של הפרויקט.

    למה זה קריטי: לפרויקט יש סביבה נפרדת, ושם מותקנות החבילות
    האמיתיות. רשימת החבילות שהכלי שומר היא של התקן שמריץ אותו —
    ולכן מדידה שנלקחה עם התקן הכללי של המחשב נשמרת כאילו היא
    מתארת את הפרויקט.

    מה זה עשה בפועל: השוואה אחת דיווחה 45 חבילות שנעלמו, 112
    שנוספו ו-20 ששינו גרסה — כולל שינוי בספריית החישוב הראשית
    ובמנוע הניקוד. נראה כמו הרס מוחלט. בפועל לא נגעו בכלום:
    פשוט נמדדו שתי סביבות שונות.

    זאת התקלה הגרועה שיכולה להיות בכלי מדידה — לא כשל, אלא דיווח
    מדויק על הדבר הלא נכון. לכן הכלי עוצר, ואינו מסתפק באזהרה.
    """
    candidates = [
        os.path.join(HERE, ".venv", "Scripts", "python.exe"),
        os.path.join(HERE, ".venv", "bin", "python"),
    ]
    venv = next((c for c in candidates if os.path.exists(c)), None)
    if venv is None:
        return  # אין סביבה נפרדת, ואז אין מה לבדוק

    def same(a, b):
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))

    if same(sys.executable, venv):
        return
    print("הכלי רץ עם תקן פייתון שאינו של הפרויקט.")
    print("  רץ עכשיו:  " + sys.executable)
    print("  נדרש:      " + venv)
    print("")
    print("רשימת החבילות שתישמר תתאר סביבה אחרת, וההשוואה תדווח על")
    print("עשרות שינויים שלא קרו. להריץ כך:")
    print("")
    print('  "' + venv + '" scripts/regression_check.py ...')
    sys.exit(2)


def add_gpu_dll_dirs():
    """מוסיף את נתיבי ספריות החישוב של כרטיס המסך.

    למה זה כאן: הספריות האלה מגיעות כחבילות נפרדות, והן אינן
    בנתיב החיפוש של חלונות. בלעדיהן העבודה על כרטיס המסך נכשלת
    בהודעה "cublas64_12.dll לא נמצאה" — למרות שהקובץ קיים.

    זה עבד עד כה במקרה: ייבוא של ספריית החישוב הראשית מוסיף את
    הנתיבים כתופעת לוואי, ולכן הכל תלוי בסדר הייבוא. סדר ייבוא
    אינו דבר שכלי מדידה יכול להישען עליו — מדידה שנכשלת בגלל
    נתיב אינה מדידה, והיא עלולה להיראות כמו רגרסיה אמיתית.

    השרת עושה את אותו דבר. כאן זה משוכפל בכוונה: הכלי חייב לעבוד
    גם בלי שהשרת רץ.
    """
    if sys.platform != "win32":
        return []
    added = []
    # שני סידורים שונים ושניהם קיימים כאן: בסביבה אחת
    # הספריות הן חבילות נפרדות, ובשנייה הן בתוך חבילת
    # החישוב הראשית. מכסים את שתיהן ולא מניחים כלום.
    for pkg in ("torch", "nvidia.cublas", "nvidia.cudnn",
                "nvidia.cusparse", "nvidia.cusparselt"):
        try:
            mod = __import__(pkg, fromlist=[""])
            sub = "lib" if pkg == "torch" else "bin"
            d = os.path.join(mod.__path__[0], sub)
            if os.path.isdir(d):
                os.add_dll_directory(d)
                os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
                added.append(d)
        except Exception:
            pass
    return added


def run_all(args):
    require_project_python()
    add_gpu_dll_dirs()
    print("=" * 74)
    print("בדיקת רגרסיה")
    print("=" * 74)

    # הניטור עוטף את כל המדידה. בלי זה אי אפשר לדעת אם מספר מהירות
    # מתאר את המערכת או את מה שרץ במקביל — ואותה עבודה בדיוק כבר
    # נמדדה פי שלושה עשר לאט יותר רק בגלל עומס.
    monitor = ms.Monitor() if ms else None
    if monitor:
        monitor.__enter__()
        before = monitor.before
        c = before.get("cpu") or {}
        m = before.get("memory") or {}
        g = before.get("gpu") or {}
        print(f"\nמצב המחשב בהתחלה:")
        if c:
            print(f"  מעבד {c['percent']}% · {c['cores']} ליבות")
        if m:
            print(f"  זיכרון {m['free_gb']} ג׳יגה פנוי מתוך {m['total_gb']}")
        if g and g.get("mem_total"):
            print(f"  כרטיס: {g['mem_used']:.0f} מתוך {g['mem_total']:.0f} מגה "
                  f"· חום {g['temp']:.0f} · תדר {g['clock']:.0f}")
        heavy = [n for n in before.get("neighbours", []) if n["cpu_pct"] >= 10]
        if heavy:
            print("  תוכנות כבדות שרצות במקביל:")
            for n in heavy[:5]:
                print(f"     {n['name']:26} מעבד {n['cpu_pct']}% · "
                      f"זיכרון {n['mem_mb']} מגה")

    result = {"environment": measure_environment()}
    env = result["environment"]
    print("\nסביבה:")
    for k in ("torch", "ctranslate2", "onnxruntime", "onnxruntime-gpu", "faster-whisper"):
        print(f"  {k:20} {env.get(k) or 'לא מותקן'}")
    print(f"  {'כרטיס מסך':20} {'זמין' if env['cuda_available'] else 'אינו זמין'}")
    print(f"  {'מנוע הגרפים על':20} {', '.join(env['onnx_providers'])}")

    print("\n" + "-" * 74)
    print("תמלול עברית רגילה")
    print("-" * 74)
    result["transcription"] = measure_transcription(
        args.model, args.device, args.compute_type, args.limit)
    t = result["transcription"]
    if "error" in t:
        print("  שגיאה:", t["error"])
    else:
        print(f"  {t['correct']} מתוך {t['words']} מילים = {t['percent']}%")
        print(f"  רווח סמך: {t['ci_low']}% עד {t['ci_high']}%")
        print(f"  {t['clips']} קטעים · {t['audio_seconds']} שניות שמע "
              f"תומללו ב-{t['transcribe_seconds']} שניות (יחס {t['realtime_factor']})")

    print("\n" + "-" * 74)
    print("הקראה")
    print("-" * 74)
    result["tts"] = measure_tts()
    s = result["tts"]
    if "error" in s:
        print("  שגיאה:", s["error"])
    else:
        print(f"  רץ על: {', '.join(s['providers'])}")
        print(f"  {s['audio_seconds']} שניות קול ב-{s['seconds_per_run']} שניות "
              f"(יחס {s['realtime_factor']})")

    print("\n" + "-" * 74)
    print("ניקוד אוטומטי")
    print("-" * 74)
    result["nikud"] = measure_nikud()
    k = result["nikud"]
    print("  שגיאה: " + k["error"] if "error" in k
          else f"  {k['seconds']} שניות · כיסוי {k['coverage']}%\n  {k['output']}")

    print("\n" + "-" * 74)
    print("שכפול קול")
    print("-" * 74)
    result["cloning"] = measure_cloning()
    cl = result["cloning"]
    print("  שגיאה: " + cl["error"] if "error" in cl
          else f"  {cl['seconds']} שניות · {cl['frames']} מסגרות · "
               f"פיזור {cl['identity_std']} · בעיות: {cl['problems'] or 'אין'}")

    print("\n" + "-" * 74)
    print("ממיר הצלילים (חייב להיות זהה)")
    print("-" * 74)
    result["phonemes"] = measure_phonemes()
    for w, ipa in result["phonemes"].items():
        if w != "error":
            print(f"  {w:12} {ipa}")

    # סוגרים את הניטור ומסכמים את מצב המחשב לאורך המדידה.
    if monitor:
        monitor.__exit__(None, None, None)
        mstate = monitor.summary()
        result["machine"] = mstate
        v, problems = ms.verdict(mstate)
        result["machine_verdict"] = v
        result["machine_problems"] = problems

        print("\n" + "-" * 74)
        print("מצב המחשב לאורך המדידה")
        print("-" * 74)
        for label, key in (("מעבד", "cpu"), ("זיכרון פנוי", "free_gb"),
                           ("ניצול הכרטיס", "gpu_util"),
                           ("זיכרון הכרטיס", "gpu_mem"),
                           ("חום הכרטיס", "gpu_temp"),
                           ("תדר הכרטיס", "gpu_clock")):
            st = (mstate or {}).get(key)
            if st:
                print(f"  {label:16} ממוצע {st['avg']:8} · "
                      f"מ-{st['min']} עד {st['max']}")
        if (mstate or {}).get("cpu_busy_pct_of_time") is not None:
            print(f"  {'מעבד מעל 60%':16} {mstate['cpu_busy_pct_of_time']}% מהזמן")

        print(f"\n  מצב המדידה: {v}")
        for pr in problems:
            print("     - " + pr)
        if v == "תחת עומס":
            print()
            print("  !! מספרי המהירות במדידה הזאת אינם ניתנים להשוואה.")
            print("     הדיוק עדיין תקף — הוא אינו מושפע מעומס.")

    if args.save:
        os.makedirs(RESULTS_DIR, exist_ok=True)
        path = os.path.join(RESULTS_DIR, f"{args.save}.json")
        json.dump(result, io.open(path, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        append_journal(args.save, result, getattr(args, "topic", DEFAULT_TOPIC))
        fp = freeze_packages(args.save)
        if fp:
            print(f"רשימת החבילות נשמרה: {fp}")
        print(f"\nנשמר: {path}")
        print(f"נרשם ביומן המדידות: {JOURNAL}")

        # הלקח — מה ניסינו ולמה. בלעדיו המדידה היא מספר בלי הקשר,
        # ונחזור על אותו ניסיון כעבור חודשיים.
        fields = {"hypothesis": args.hypothesis, "change": args.change,
                  "outcome": args.outcome, "lesson": args.learned}
        if any(fields.values()) or args.verdict:
            add_lesson(args.save, fields, result)
            if args.verdict:
                set_last_lesson_verdict(args.verdict)
            print(f"נרשם ביומן הלקחים: {lessons_path()}")
        else:
            print()
            print("  !! לא נרשם לקח למדידה הזאת.")
            print("     מספר בלי הסבר מה ניסינו ולמה אינו שווה הרבה —")
            print("     כעבור חודשיים לא נזכור מה עשינו כאן.")
    return 0



# ===================================================================
#  קישור בין מדידה למצב הקוד
# ===================================================================
#
# הבעיה שזה פותר: מספר לבדו אינו שימושי. לדעת ש"לפני עשרה ימים
# היינו ב-280 מילים ועכשיו ב-265" אינו עוזר אם אי אפשר לדעת **מה
# השתנה בינתיים** ואיך לחזור.
#
# לכן כל מדידה נקשרת לנקודת שמירה בגיט. השיא אינו רק מספר — הוא
# מצביע על מצב קוד מדויק. מזה נובעות שלוש יכולות:
#
#   1. לראות בדיוק אילו קבצים השתנו מאז השיא.
#   2. לחזור לאותו מצב בפקודה אחת.
#   3. לדעת אם המדידה בכלל ניתנת לשחזור — מדידה שנלקחה כשהיו
#      שינויים לא שמורים אינה ניתנת לשחזור, והיא מסומנת ככזאת.


def git(*args):
    """מריץ פקודת גיט ומחזיר את הפלט, או None אם נכשל."""
    import subprocess
    try:
        # קידוד מפורש: בחלונות בעברית ברירת המחדל היא קידוד
        # שאינו יודע לקרוא שמות קבצים בעברית, והקריאה נשברת —
        # כלומר מצב הגיט שנרשם במדידה יוצא שגוי בשקט.
        r = subprocess.run(["git"] + list(args), capture_output=True,
                           text=True, cwd=HERE, timeout=20,
                           encoding="utf-8", errors="replace")
        if r.returncode != 0:
            return None
        # חיתוך מימין בלבד. חיתוך משני הצדדים היה מוריד את
        # הרווח שבתחילת הפלט — ובפלט של status הרווח הזה הוא
        # חלק מסימון המצב, כך שהקובץ הראשון ברשימה היה מאבד
        # את האות הראשונה בשמו, והמסננים היו מפספסים אותו.
        return r.stdout.rstrip()
    except Exception:
        return None


def git_state():
    """מצב הקוד ברגע המדידה."""
    commit = git("rev-parse", "--short=12", "HEAD")
    if not commit:
        return {"available": False}
    status = git("status", "--porcelain") or ""
    # שתי אותיות מצב, רווח, ואז הנתיב. קובץ ששמו שונה מדווח
    # כ"ישן -> חדש", ואז מה שמעניין הוא החדש.
    dirty_files = []
    for line in status.split("\n"):
        if not line.strip():
            continue
        path = line[3:] if len(line) > 3 else line.strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        dirty_files.append(path.strip('"'))
    # קבצים שאינם משפיעים על התוצאה אינם הופכים מדידה ללא ניתנת
    # לשחזור. תוצאות מדידה, יומנים וקבצים זמניים הם כאלה.
    relevant = [f for f in dirty_files
                if not f.startswith(("benchmark_private/", "docs/"))
                and not f.endswith((".log", ".md"))]
    return {
        "available": True,
        "commit": commit,
        "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "subject": git("log", "-1", "--format=%s"),
        "date": git("log", "-1", "--format=%cI"),
        "dirty": bool(relevant),
        "dirty_files": relevant[:30],
        "dirty_count": len(relevant),
    }


def describe_changes(from_commit, to_commit="HEAD"):
    """מה השתנה בין שתי נקודות שמירה."""
    if not from_commit:
        return None
    stat = git("diff", "--stat", f"{from_commit}..{to_commit}")
    names = git("diff", "--name-status", f"{from_commit}..{to_commit}")
    log = git("log", "--oneline", f"{from_commit}..{to_commit}")
    if stat is None and names is None:
        return None
    return {
        "files": [l for l in (names or "").split("\n") if l.strip()],
        "commits": [l for l in (log or "").split("\n") if l.strip()],
        "stat_tail": (stat or "").split("\n")[-1] if stat else "",
    }


def print_rollback_help(entry):
    """איך חוזרים למצב של מדידה מסוימת."""
    g = entry.get("git") or {}
    if not g.get("commit"):
        print("     אין נקודת שמירה למדידה הזאת — אי אפשר לחזור אליה אוטומטית.")
        return
    print(f"     נקודת השמירה: {g['commit']}  ({g.get('subject', '')[:50]})")
    if g.get("dirty"):
        print(f"     !! במדידה הזאת היו {g['dirty_count']} קבצים לא שמורים,")
        print("        ולכן היא אינה ניתנת לשחזור מדויק.")
    print()
    print("     לראות מה השתנה מאז:")
    print(f"        git diff {g['commit']}..HEAD --stat")
    print("     לחזור לשם בענף נפרד, בלי לאבד את מה שיש עכשיו:")
    print(f"        git switch -c חזרה-{g['commit'][:7]} {g['commit']}")


def record_simple(label, topic, correct, total, benchmark=None, extra=None):
    """רושם ביומן מדידה שנעשתה בכלי אחר.

    למה זה קיים: זיהוי הדוברים והקובץ הארוך נמדדים בכלים נפרדים,
    ועד כה התוצאות שלהם נשארו על המסך ונעלמו. מספר שלא נרשם אינו
    מדידה — אי אפשר לדעת כעבור חודש אם השתפרנו או נסוגנו.

    correct ו-total אינם חייבים להיות מילים. בזיהוי דוברים אלה
    דוברים, ובקובץ ארוך אלה קטעים שעברו בלי דילוג ובלי לולאה.
    מה שחשוב הוא שהיחידה תהיה קבועה בתוך הנושא, אחרת ההשוואה
    חסרת משמעות.

    benchmark הוא טביעת אצבע של החומר שנמדד. שתי מדידות על קבצים
    שונים אינן בנות השוואה, בדיוק כמו בתמלול.
    """
    os.makedirs(RESULTS_DIR, exist_ok=True)
    pct = round(100.0 * correct / total, 2) if total else None
    entry = {
        "label": label,
        "stamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "git": git_state(),
        "topic": topic,
        "benchmark": benchmark,
        "correct": correct,
        "words": total,
        "percent": pct,
    }
    if extra:
        entry.update(extra)
    with io.open(JOURNAL, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + chr(10))
    print("נרשם ביומן: %s · %s · %s מתוך %s = %s מתוך 100"
          % (label, TOPICS.get(topic, topic), correct, total, round(pct or 0)))
    return entry


def append_journal(label, result, topic=DEFAULT_TOPIC):
    """מוסיף מדידה ליומן. שורה אחת לכל מדידה, לפי הסדר."""
    os.makedirs(RESULTS_DIR, exist_ok=True)
    t = result.get("transcription", {})
    entry = {
        "label": label,
        "stamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        # בלי זה המספר חסר משמעות: אי אפשר לדעת מה השתנה ואיך לחזור.
        "git": git_state(),
        # בלי זה מדידות מנושאים שונים מתערבבות לסדרה אחת.
        "topic": topic,
        # בלי זה תיקון בנתוני המבחן נראה כמו שיפור במנוע.
        "benchmark": t.get("benchmark"),
        # ובלי זה שינוי בכלל הנרמול נראה כך — והוא מזיז את הציון
        # יותר מכל שיפור אמיתי שנעשה אי פעם.
        "normalisation": t.get("normalisation"),
        "correct": t.get("correct"),
        "words": t.get("words"),
        "percent": t.get("percent"),
        "clips": t.get("clips"),
        "model": t.get("model"),
        "device": t.get("device"),
        "compute_type": t.get("compute_type"),
        "realtime_factor": t.get("realtime_factor"),
        "tts_factor": (result.get("tts") or {}).get("realtime_factor"),
        "tts_providers": (result.get("tts") or {}).get("providers"),
        # בלי המצב הזה אי אפשר לדעת אם מספר מהירות מתאר את המערכת
        # או את מה שרץ במקביל.
        "machine_verdict": result.get("machine_verdict"),
        "machine_problems": result.get("machine_problems", []),
        "cpu_avg": ((result.get("machine") or {}).get("cpu") or {}).get("avg"),
        "cpu_busy_pct": (result.get("machine") or {}).get("cpu_busy_pct_of_time"),
        "free_gb_min": ((result.get("machine") or {}).get("free_gb") or {}).get("min"),
        "gpu_mem_max": ((result.get("machine") or {}).get("gpu_mem") or {}).get("max"),
        "onnx_providers": (result.get("environment") or {}).get("onnx_providers"),
        "versions": {k: v for k, v in (result.get("environment") or {}).items()
                     if k in ("torch", "ctranslate2", "onnxruntime",
                              "onnxruntime-gpu", "faster-whisper", "transformers")},
    }
    with io.open(JOURNAL, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def read_journal():
    if not os.path.exists(JOURNAL):
        return []
    rows = []
    for line in io.open(JOURNAL, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def comparable(rows, words, benchmark=None, topic=None, normalisation=None):
    """רק מדידות על אותם נתונים ממש ניתנות להשוואה.

    שני תנאים, ושניהם נדרשים:

      אותו מספר מילים   השוואה בין מדידה על 349 מילים למדידה על
                        100 חסרת משמעות: אפשר לקבל אחוז גבוה
                        יותר פשוט בגלל קטעים קלים יותר.

      אותה טביעת אצבע   אותם טקסטי הפניה בדיוק. אם תוקן טקסט
                        שגוי, הציון עולה בלי שהמנוע השתנה, וזה
                        היה נרשם כשיפור.

      אותו נושא         עברית רגילה ולשון קודש נראות ביומן זהות
                        לגמרי, ונמדדות מול רפים שונים לחלוטין.

    מדידה שאינה עומדת בשניהם נרשמת ביומן אך אינה נכנסת לחישוב
    השיא. רישומים ישנים שנשמרו לפני שהטביעה הוכנסה נחשבים
    להשוואה רק מול רישומים ישנים אחרים.
    """
    return [r for r in rows
            if r.get("words") == words
            and r.get("correct") is not None
            and r.get("benchmark") == benchmark
            and (r.get("topic") or DEFAULT_TOPIC) == (topic or DEFAULT_TOPIC)
            and r.get("normalisation") == normalisation]


def best_ever(rows, words, benchmark=None, topic=None, normalisation=None):
    pool = comparable(rows, words, benchmark, topic, normalisation)
    return max(pool, key=lambda r: r["correct"]) if pool else None


def significant(c1, n1, c2, n2, z=1.96):
    """האם ההפרש חורג מהרעש, או שהוא בתוכו.

    במדגם קטן, הפרש של כמה מילים אינו אומר כלום. בלי הבדיקה הזאת
    כל תנודה אקראית נראית כשיפור או כרגרסיה.
    """
    import math
    if not n1 or not n2:
        return False, 0.0, 0.0
    p1, p2 = c1 / n1, c2 / n2
    se = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    noise = z * se * 100
    diff = (p2 - p1) * 100
    return abs(diff) > noise, diff, noise



# ===================================================================
#  יומן הלקחים — מה ניסינו, למה, ומה למדנו
# ===================================================================
#
# למה זה חייב להיות כאן ולא רק מספרים:
#
#     מספר אומר **שמשהו קרה**. הוא אינו אומר **מה ניסינו ולמה**.
#     בלי זה, כעבור חודשיים נחזור על ניסיון שכבר נכשל, כי אף אחד
#     לא יזכור שהוא נוסה.
#
#     "ניסינו להוסיף מנוע יידיש כי הוא קרוב פונטית לאשכנזית. יצא
#     פי שלושה עד חמישה גרוע יותר — הוא מחליף מילים עבריות במילים
#     ביידיש ונכנס ללולאות. לא להחזיר בלי מדידה חדשה."
#
#     זה שווה יותר מהמספר עצמו, כי הוא מונע את הניסיון הבא.
#
# ארבעה שדות, וכל אחד עונה על שאלה אחרת:
#
#     השערה   מה ציפינו שיקרה, ולמה חשבנו כך
#     שינוי   מה בדיוק שונה
#     תוצאה   מה קרה בפועל
#     לקח     מה למדנו — ובעיקר, מה לא לנסות שוב

LESSON_FIELDS = ("hypothesis", "change", "outcome", "lesson")

LESSON_LABELS = {
    "hypothesis": "השערה",
    "change": "שינוי",
    "outcome": "תוצאה",
    "lesson": "לקח",
}


def lessons_path():
    return os.path.join(RESULTS_DIR, "lessons.jsonl")


def add_lesson(label, fields, result=None):
    """רושם מה ניסינו, למה, ומה למדנו."""
    os.makedirs(RESULTS_DIR, exist_ok=True)
    t = (result or {}).get("transcription", {})
    entry = {
        "label": label,
        "stamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "git": git_state(),
        "correct": t.get("correct"),
        "words": t.get("words"),
        "percent": t.get("percent"),
    }
    entry.update({k: (fields.get(k) or "").strip() for k in LESSON_FIELDS})
    with io.open(lessons_path(), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def set_last_lesson_verdict(verdict):
    """מוסיף פסיקה ללקח האחרון ביומן, בלי לגעת בשאר השורות.

    הגרסה הקודמת כתבה את כל היומן מחדש עם הלוכסן והאות n במקום ירידת שורה, כך שכל
    היומן היה הופך לשורה אחת שאינה נקראת, ו"בדיקה לפני ניסיון" הייתה עונה "לא נוסה"
    על דברים שכבר נפסלו (מפת הכשלים, ממצא 7). עכשיו: רק השורה האחרונה משתנה, שורות
    שאינן נקראות נשמרות כמו שהן, והכתיבה היא לקובץ זמני ואז החלפה.
    """
    p = lessons_path()
    with io.open(p, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip():
            row = json.loads(lines[i])
            row["verdict"] = verdict
            lines[i] = json.dumps(row, ensure_ascii=False)
            break
    tmp = p + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write("".join(line + chr(10) for line in lines))
    os.replace(tmp, p)


def read_lessons():
    p = lessons_path()
    if not os.path.exists(p):
        return []
    rows = []
    for line in io.open(p, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            # לא בשקט: שורה שאינה נקראת היא לקח שנעלם מ"בדיקה לפני ניסיון"
            print(f"  !! שורה ביומן הלקחים אינה נקראת ונדלגה: {line[:80]}", file=sys.stderr)
            continue
    return rows


def show_lessons(args):
    """כל מה שניסינו, לפי סדר, עם המסקנה.

    זה המסמך שקוראים **לפני** שמתחילים ניסיון חדש, כדי לא לחזור
    על משהו שכבר נפל.
    """
    rows = read_lessons()
    if not rows:
        print("יומן הלקחים ריק.")
        print()
        print("לרשום לקח:")
        print('  python scripts/regression_check.py --lesson "שם"'
              ' --hypothesis "..." --change "..." --outcome "..." --learned "..."')
        return 0

    only = (args.filter or "").strip()
    print("=" * 78)
    print(f"יומן הלקחים — {len(rows)} ניסיונות")
    print("=" * 78)

    for r in rows:
        if only and only not in json.dumps(r, ensure_ascii=False):
            continue
        score = (f"{r['correct']}/{r['words']} ({r['percent']}%)"
                 if r.get("correct") is not None else "לא נמדד")
        g = r.get("git") or {}
        print()
        print("-" * 78)
        name = r.get("label") or r.get("name") or r.get("title") or "(רשומה בלי שם)"
        print(f"  {r.get('stamp') or r.get('timestamp') or '?'}   {name}")
        print(f"  תוצאה במספרים: {score}"
              + (f"   ·   נקודת שמירה {g['commit']}" if g.get("commit") else ""))
        print("-" * 78)
        for k in LESSON_FIELDS:
            v = r.get(k)
            if not v:
                continue
            lines = _wrap(v, 68)
            print(f"  {LESSON_LABELS[k]}:")
            for ln in lines:
                print(f"     {ln}")
    print()
    print("=" * 78)
    print("לפני ניסיון חדש — לקרוא את זה, כדי לא לחזור על מה שכבר נפל.")
    return 0


def _wrap(text, width):
    """שבירת שורות שעובדת גם בעברית."""
    out, line = [], ""
    for word in str(text).split():
        if len(line) + len(word) + 1 > width:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        out.append(line)
    return out or [""]


# ===================================================================
#  השומר — עוצר לפני שחוזרים על ניסיון שנפל
# ===================================================================
#
# יומן הלקחים לבדו אינו מספיק: הוא עוזר רק למי שזוכר לקרוא אותו.
# השומר הזה עושה את ההפך — הוא בודק **לפני** הניסיון, ומזהיר אם
# משהו דומה כבר נוסה ונפל.
#
# ההתאמה היא לפי מילים משותפות. היא אינה מושלמת, אבל היא תופסת
# את המקרה שבאמת קורה: "בוא ננסה מנוע יידיש" כעבור חודשיים.

#: מילים שחוזרות בכל משפט ואינן מעידות על נושא.
STOPWORDS = {
    "של", "את", "על", "עם", "לא", "זה", "הוא", "היא", "אם", "כי", "גם",
    "או", "אבל", "רק", "יותר", "כמו", "אחרי", "לפני", "בין", "כל", "יש",
    "אין", "היה", "הייתה", "להיות", "אפשר", "צריך", "ניסיון", "ניסינו",
    "לנסות", "בדיקה", "לבדוק", "מה", "איך", "למה", "כדי", "שזה", "הזה",
}


def _keywords(text):
    words = re.findall(r"[\u05D0-\u05EAa-zA-Z0-9][\u05D0-\u05EAa-zA-Z0-9\-]{2,}",
                       str(text or "").lower())
    return {w for w in words if w not in STOPWORDS}


def find_similar_attempts(description, threshold=0.22):
    """מחפש ניסיונות קודמים שדומים למה שעומדים לעשות."""
    want = _keywords(description)
    if not want:
        return []
    hits = []
    for r in read_lessons():
        text = " ".join(str(r.get(k) or "") for k in
                        ("label", "hypothesis", "change", "outcome", "lesson"))
        have = _keywords(text)
        if not have:
            continue
        shared = want & have
        # יחס מול הקצר מביניהם: תיאור קצר מול לקח ארוך עדיין אמור להתאים.
        score = len(shared) / min(len(want), len(have))
        if score >= threshold:
            hits.append((score, sorted(shared), r))
    hits.sort(key=lambda x: -x[0])
    return hits


def check_before(args):
    """לקרוא לפני שמתחילים. עוצר אם משהו דומה כבר נפל."""
    desc = args.check_before
    hits = find_similar_attempts(desc)

    print("=" * 78)
    print("בדיקה לפני ניסיון")
    print("=" * 78)
    print(f"  מה שעומדים לנסות: {desc}")
    print()

    if not hits:
        print("  לא נמצא ניסיון דומה ביומן. אפשר להמשיך.")
        print()
        print("  כדאי לרשום את ההשערה **לפני** הניסיון, ולא אחריו —")
        print("  אחרי שרואים את התוצאה קל לשכנע את עצמך שזה מה שציפית.")
        return 0

    rejected = [h for h in hits if (h[2].get("verdict") or "") == "נפסל"]
    print(f"  נמצאו {len(hits)} ניסיונות דומים"
          + (f", מתוכם {len(rejected)} נפסלו" if rejected else "") + ":")

    for score, shared, r in hits[:5]:
        v = r.get("verdict") or "לא הוכרע"
        mark = "!! נפסל" if v == "נפסל" else ("אומץ" if v == "אומץ" else "לא הוכרע")
        print()
        print("  " + "-" * 74)
        print(f"  {mark}   {r.get('label') or 'ללא שם'}   ({r.get('stamp') or 'ללא תאריך'})")
        print(f"  התאמה {score:.0%} · מילים משותפות: {', '.join(shared[:8])}")
        if r.get("correct") is not None:
            print(f"  נמדד: {r['correct']}/{r['words']} ({r['percent']}%)")
        for k in ("hypothesis", "outcome", "lesson"):
            if r.get(k):
                print(f"  {LESSON_LABELS[k]}: {r[k][:200]}")

    print()
    print("=" * 78)
    if rejected:
        print("עצור. משהו דומה כבר נוסה ונפסל.")
        print("אם בכל זאת ממשיכים — צריך לומר מה שונה הפעם, אחרת זה אותו")
        print("ניסיון עם אותה תוצאה.")
        return 1
    print("היו ניסיונות דומים, אבל אף אחד לא נפסל. אפשר להמשיך בזהירות.")
    return 0


def show_history(args):
    """כל ההיסטוריה, עם סימון השיא."""
    rows = read_journal()
    if not rows:
        print("היומן ריק.")
        return 0
    print("=" * 78)
    print("היסטוריית המדידות")
    print("=" * 78)
    best = {}
    for r in rows:
        w = r.get("words")
        if r.get("correct") is None:
            continue
        if w not in best or r["correct"] > best[w]["correct"]:
            best[w] = r

    print(f"  {'מתי':20} {'שם':14} {'נכונות':12} {'אחוז':7} {'הקראה':8}  הערה")
    print("  " + "-" * 74)
    for r in rows:
        c, w = r.get("correct"), r.get("words")
        score = f"{c}/{w}" if c is not None else "—"
        pct = f"{r['percent']}%" if r.get("percent") is not None else "—"
        tts = f"{r['tts_factor']}" if r.get("tts_factor") else "—"
        mark = ""
        if c is not None and w in best and best[w] is r:
            mark = "<- השיא"
        print(f"  {r['stamp']:20} {r['label'][:14]:14} {score:12} {pct:7} {tts:8}  {mark}")

    print()
    for w, b in sorted(best.items()):
        print(f"  השיא על {w} מילים: {b['correct']} ({b['percent']}%) "
              f"במדידה {b['label']!r} מ-{b['stamp']}")
    return 0


def compare(args):
    """משווה מדידה מול השיא ההיסטורי, לא מול הקודמת.

    זאת הנקודה המרכזית של הכלי. אם היינו ב-60, ירדנו ל-50 והגענו
    ל-55 — ההשוואה לקודמת מראה שיפור, אבל אנחנו 5 מילים מתחת למה
    שכבר הושג. זאת רגרסיה, והיא חייבת להיות מדווחת ככזאת.
    """
    name = args.compare
    path = os.path.join(RESULTS_DIR, f"{name}.json")
    if not os.path.exists(path):
        print(f"חסר: {path}")
        return 1
    current = json.load(io.open(path, encoding="utf-8"))
    cur_t = current.get("transcription", {})
    rows = read_journal()

    print("=" * 78)
    print(f"בדיקת רגרסיה — המדידה {name!r} מול כל ההיסטוריה")
    print("=" * 78)

    problems, notes = [], []

    if cur_t.get("correct") is None:
        print("  אין נתוני תמלול במדידה הזאת.")
    else:
        c, w = cur_t["correct"], cur_t["words"]
        bm = cur_t.get("benchmark")
        # הנושא נרשם ביומן ולא בקובץ התוצאה, ולכן נקרא משם.
        mine = [r for r in rows if r.get("label") == name]
        tp = (mine[-1].get("topic") if mine else None) or DEFAULT_TOPIC
        nz = cur_t.get("normalisation")
        pool = [r for r in comparable(rows, w, bm, tp, nz) if r.get("label") != name]
        # מדידות על נתוני מבחן אחרים אינן בנות השוואה, וחשוב
        # שזה ייאמר במפורש ולא יישאר כשתיקה.
        other_bm = [r for r in rows
                    if r.get("correct") is not None
                    and r.get("label") != name
                    and (r.get("benchmark") != bm
                         or (r.get("topic") or DEFAULT_TOPIC) != tp
                         or r.get("normalisation") != nz)]
        best = max(pool, key=lambda r: r["correct"]) if pool else None
        prev = pool[-1] if pool else None

        print(f"\nתמלול עברית רגילה — {w} מילים")
        print(f"  עכשיו:         {c}/{w} = {cur_t['percent']}%")
        if other_bm and not pool:
            print("  אין מדידה בת-השוואה: נתוני המבחן השתנו.")
            print("  %d מדידות קודמות נעשו על טקסטי הפניה אחרים," % len(other_bm))
            print("  ולכן אינן מושוות. זאת נקודת בסיס חדשה.")
        if prev:
            print(f"  המדידה הקודמת: {prev['correct']}/{w} = {prev['percent']}%"
                  f"   ({prev['label']}, {prev['stamp']})")
        if best:
            bg = best.get("git") or {}
            print(f"  השיא ההיסטורי: {best['correct']}/{w} = {best['percent']}%"
                  f"   ({best['label']}, {best['stamp']})")
            if bg.get("commit"):
                print(f"                 נקודת שמירה {bg['commit']}"
                      f"{'  (היו שינויים לא שמורים)' if bg.get('dirty') else ''}")

        if best:
            gap = c - best["correct"]
            sig, diff, noise = significant(best["correct"], w, c, w)
            print(f"\n  מול השיא: {gap:+d} מילים ({diff:+.1f} נקודות אחוז, "
                  f"גבול הרעש {noise:.1f})")
            # הפסיקה מהשופט המשותף (record_judge), כמו בלוח המצב ובכל הכלים
            from record_judge import BELOW, verdict as judge_verdict, noise_in_words
            if judge_verdict(gap, noise_in_words(c, best["correct"], w)) == BELOW:
                problems.append(
                    f"ירידה של {-gap} מילים מתחת לשיא ההיסטורי "
                    f"({best['correct']} במדידה {best['label']!r}). "
                    f"ההפרש חורג מהרעש — זאת רגרסיה אמיתית.")
            elif gap < 0:
                notes.append(
                    f"נמוך ב-{-gap} מילים מהשיא, אבל ההפרש בתוך הרעש "
                    f"({noise:.1f} נקודות). אי אפשר להסיק.")
            elif gap == 0:
                print("  זהה לשיא — אין רגרסיה.")
            else:
                # שיא חדש רק מעבר לרעש, באותו כלל של לוח המצב ושל כל הכלים (record_judge)
                from record_judge import NEW_RECORD, verdict as judge_verdict, noise_in_words
                if judge_verdict(gap, noise_in_words(c, best["correct"], w)) == NEW_RECORD:
                    print("  שיא חדש (מעבר לרעש).")
                else:
                    print(f"  מעל השיא ב-{gap} מילים, אבל בתוך הרעש — לא שיא חדש, אי אפשר להסיק.")

            # גם אם לא ירדנו מתחת לשיא, כדאי לראות אם ירדנו מהקודמת
            if prev and prev is not best and c < prev["correct"]:
                notes.append(
                    f"נמוך ב-{prev['correct'] - c} מילים גם מהמדידה הקודמת.")

            # קטעים ספציפיים שנשברו — גם כשהסכום זהה
            if best.get("label"):
                bpath = os.path.join(RESULTS_DIR, f"{best['label']}.json")
                if os.path.exists(bpath):
                    bdata = json.load(io.open(bpath, encoding="utf-8"))
                    pb = {x["name"]: x["correct"]
                          for x in bdata.get("transcription", {}).get("per_clip", [])}
                    pc = {x["name"]: x["correct"] for x in cur_t.get("per_clip", [])}
                    worse = [(n, pb[n], pc[n]) for n in pb
                             if n in pc and pc[n] < pb[n]]
                    better = [(n, pb[n], pc[n]) for n in pb
                              if n in pc and pc[n] > pb[n]]
                    same = len(pb) - len(worse) - len(better)
                    print("\n  השוואה מזווגת, קטע מול קטע:")
                    print(f"     זהים: {same} · הורעו: {len(worse)} · "
                          f"השתפרו: {len(better)}")
                    for n, x, y in worse:
                        print(f"     הורע  {n}: {x} -> {y}")
                    for n, x, y in better:
                        print(f"     השתפר {n}: {x} -> {y}")

                    lost = sum(x - y for _, x, y in worse)
                    gained = sum(y - x for _, x, y in better)

                    if getattr(args, "environment_change", False):
                        # שינוי סביבה אינו אמור לשנות את הפלט בכלל.
                        # כל שינוי כאן הוא סימן, ולא עניין של מובהקות.
                        if worse:
                            problems.append(
                                f"{len(worse)} קטעים הורעו ({lost} מילים) בשינוי "
                                f"סביבה בלבד. החלפת ספרייה אינה אמורה לשנות את "
                                f"הפלט — זה מצביע על חישוב שונה.")
                        elif better:
                            notes.append(
                                f"{len(better)} קטעים השתפרו ({gained} מילים) "
                                f"בשינוי סביבה. גם שיפור לא צפוי הוא סימן שהחישוב "
                                f"השתנה — כדאי להבין למה.")
                        else:
                            print("     כל הקטעים זהים בדיוק — בדיוק מה שמצפים "
                                  "משינוי סביבה.")
                    elif worse:
                        # קטע שאיבד יותר ממחצית המילים לא "הורע קצת" —
                        # הוא נשבר. זה לא עניין של מובהקות סטטיסטית:
                        # המבחן הסטטיסטי מניח שתי מדידות עצמאיות, אבל
                        # כאן זה אותו קטע באותו מנוע, ולכן נפילה חדה
                        # בקטע בודד היא ראיה ישירה שמשהו נשבר.
                        broken = [(n, x, y) for n, x, y in worse if y < x * 0.5]
                        if broken:
                            problems.append(
                                f"{len(broken)} קטעים נשברו — איבדו יותר ממחצית "
                                f"המילים: " + ", ".join(
                                    f"{n} ({x}->{y})" for n, x, y in broken[:5]))
                        mild = [w for w in worse if w not in broken]
                        if mild:
                            notes.append(
                                f"{len(mild)} קטעים הורעו מעט מול השיא.")
        else:
            print("\n  אין מדידה קודמת להשוואה. זאת נקודת הבסיס.")

    # --- מה השתנה מאז השיא, ואיך חוזרים לשם.
    #
    # זה מה שהופך את היומן משימושי למועיל: לא רק "היינו טוב יותר",
    # אלא "היינו טוב יותר בנקודה הזאת, ואלה הקבצים שהשתנו מאז".
    if cur_t.get("correct") is not None:
        pool_g = [r for r in comparable(rows, cur_t["words"],
                                        cur_t.get("benchmark"),
                                        tp, cur_t.get("normalisation"))
                  if r.get("label") != name]
        best_g = max(pool_g, key=lambda r: r["correct"]) if pool_g else None
        if best_g and (best_g.get("git") or {}).get("commit"):
            if best_g["correct"] > cur_t["correct"]:
                print("\n" + "-" * 78)
                print("מה השתנה מאז השיא")
                print("-" * 78)
                ch = describe_changes((best_g["git"] or {})["commit"])
                if ch is None:
                    print("  לא ניתן להשוות — נקודת השמירה אינה זמינה.")
                else:
                    if ch["commits"]:
                        print(f"  {len(ch['commits'])} שמירות מאז:")
                        for c in ch["commits"][:10]:
                            print("     " + c[:90])
                        if len(ch["commits"]) > 10:
                            print(f"     ועוד {len(ch['commits']) - 10}")
                    if ch["files"]:
                        print(f"\n{len(ch['files'])} קבצים השתנו:")
                        for f in ch["files"][:20]:
                            print("     " + f[:90])
                        if len(ch["files"]) > 20:
                            print(f"     ועוד {len(ch['files']) - 20}")
                    if ch["stat_tail"]:
                        print("     " + ch["stat_tail"])
                print("\nאיך חוזרים:")
                print_rollback_help(best_g)

    # --- תנאי המדידה.
    #
    # זאת ההגנה החשובה ביותר על מספרי המהירות. מדידה שנלקחה כשהמעבד
    # היה עמוס אינה ניתנת להשוואה לאחת שנלקחה על מחשב פנוי — אותה
    # עבודה בדיוק נמדדה פי שלושה עשר לאט יותר רק בגלל עומס.
    #
    # הדיוק אינו מושפע מעומס: מנוע עמוס עונה את אותה תשובה, רק
    # לאט יותר. לכן ההסתייגות חלה על המהירות בלבד.
    cur_v = current.get("machine_verdict")
    speed_comparable = True
    if cur_v:
        print("\n" + "-" * 78)
        print("תנאי המדידה")
        print("-" * 78)
        mach = current.get("machine") or {}
        cpu = mach.get("cpu") or {}
        if cpu:
            print(f"  מעבד: ממוצע {cpu['avg']}% · שיא {cpu['max']}%")
        if mach.get("cpu_busy_pct_of_time") is not None:
            print(f"  המעבד היה מעל 60% במשך "
                  f"{mach['cpu_busy_pct_of_time']}% מהזמן")
        print(f"  מצב: {cur_v}")
        for pr in current.get("machine_problems", []):
            print("     - " + pr)

        if cur_v == "תחת עומס":
            speed_comparable = False
            notes.append(
                "המדידה נלקחה תחת עומס. מספרי המהירות שלה אינם ניתנים "
                "להשוואה — הדיוק כן תקף.")

        if best:
            bv = best.get("machine_verdict")
            if bv and bv != cur_v:
                speed_comparable = False
                notes.append(
                    f"תנאי המדידה שונים מהשיא: אז {bv!r}, עכשיו {cur_v!r}. "
                    "אי אפשר להשוות מהירות בין תנאים שונים.")
            elif not bv:
                speed_comparable = False
                notes.append(
                    "לשיא ההיסטורי אין נתוני מצב מחשב, ולכן אי אפשר לדעת "
                    "אם המהירות שלו נמדדה בתנאים דומים.")

    # --- מהירות. איטיות אינה רגרסיה בדיוק, אבל כדאי לדעת.
    prev_rows = [r for r in rows if r.get("label") != name and r.get("tts_factor")]
    cur_tts = (current.get("tts") or {}).get("realtime_factor")
    if cur_tts and prev_rows and not speed_comparable:
        print("\nהקראה: המספר הוא " + str(cur_tts) +
              ", אבל אי אפשר להשוות אותו — תנאי המדידה שונים.")
    elif cur_tts and prev_rows:
        fastest = min(prev_rows, key=lambda r: r["tts_factor"])
        print(f"\nהקראה:")
        print(f"  עכשיו:      יחס {cur_tts}")
        print(f"  הטוב ביותר: יחס {fastest['tts_factor']} ({fastest['label']})")
        if cur_tts > fastest["tts_factor"] * 1.15:
            notes.append(f"ההקראה איטית ב-"
                         f"{cur_tts / fastest['tts_factor']:.1f} מהטוב ביותר.")
        elif cur_tts < fastest["tts_factor"]:
            print(f"  מהיר פי {fastest['tts_factor'] / cur_tts:.1f} — שיא חדש.")

    # --- מה השתנה בחבילות, כולל מה שהשתנה בלי שביקשנו.
    #
    # זה המקום שתופס את הנזק הצדדי. התקנה אחת יכולה לשדרג תלות
    # רחוקה ולשבור משהו שלא נגעו בו בכלל.
    if best and best.get("label"):
        pkg = compare_packages(best["label"], name)
        if pkg and (pkg["changed"] or pkg["added"] or pkg["removed"]):
            print("\n" + "-" * 78)
            print("שינויים בחבילות מול השיא")
            print("-" * 78)
            for n, va, vb in pkg["changed"]:
                print(f"  {n}: {va} -> {vb}")
            for n in pkg["added"]:
                print(f"  נוסף: {n}")
            for n in pkg["removed"]:
                print(f"  הוסר: {n}")
            notes.append(
                f"{len(pkg['changed'])} חבילות שינו גרסה, {len(pkg['added'])} "
                f"נוספו ו-{len(pkg['removed'])} הוסרו. חלקן אולי השתנו בלי "
                f"שביקשנו — התקנה משדרגת תלויות בשקט.")
        elif pkg:
            print("\n  החבילות זהות בדיוק לשיא.")

    # --- ממיר הצלילים. אינו תלוי בספריות חיצוניות, וחייב להיות זהה.
    for other in sorted(glob.glob(os.path.join(RESULTS_DIR, "*.json"))):
        if os.path.basename(other) == f"{name}.json":
            continue
        try:
            o = json.load(io.open(other, encoding="utf-8"))
        except Exception:
            continue
        fa, fb = o.get("phonemes", {}), current.get("phonemes", {})
        if not fa or not fb:
            continue
        diffs = [k for k in fa if k != "error" and fa.get(k) != fb.get(k)]
        if diffs:
            problems.append(
                f"הצלילים השתנו מול {os.path.basename(other)[:-5]!r} "
                f"ב-{len(diffs)} מילים. ממיר הצלילים אינו תלוי בספריות "
                f"חיצוניות, ולכן שינוי כאן פירושו שמשהו אחר נשבר.")
            for k in diffs:
                print(f"     {k}: {fa[k]} -> {fb.get(k)}")
        break

    print("\n" + "=" * 78)
    if problems:
        print("נמצאה רגרסיה:")
        for p in problems:
            print("  -", p)
        print("\nכדאי לחזור אחורה.")
        return 1
    if notes:
        print("אין רגרסיה מובהקת, אבל כדאי לשים לב:")
        for n in notes:
            print("  -", n)
        return 0
    print("אין רגרסיה בשום מדד, גם לא מול השיא ההיסטורי.")
    return 0


def main():
    ap = argparse.ArgumentParser(description="בדיקת רגרסיה")
    ap.add_argument("--save", help="שם לשמירת התוצאה ולרישום ביומן")
    ap.add_argument("--compare", metavar="שם",
                    help="להשוות מדידה מול השיא ההיסטורי")
    ap.add_argument("--history", action="store_true", help="להציג את כל ההיסטוריה")
    ap.add_argument("--model", default="ivrit-ai/whisper-large-v3-ct2")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--compute-type", default="float16")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--topic", default=DEFAULT_TOPIC, choices=list(TOPICS),
                    help="מה נמדד. מדידות מנושאים שונים אינן מושוות")
    ap.add_argument("--environment-change", action="store_true",
                    help="השינוי היה בסביבה בלבד — אז כל שינוי בפלט הוא סימן")
    # יומן הלקחים
    ap.add_argument("--lessons", action="store_true",
                    help="להציג את כל מה שניסינו ומה למדנו")
    ap.add_argument("--filter", help="לסנן את יומן הלקחים לפי מילה")
    ap.add_argument("--check-before", metavar="תיאור",
                    help="לבדוק לפני ניסיון אם משהו דומה כבר נפל")
    ap.add_argument("--hypothesis", default="", help="מה ציפינו שיקרה ולמה")
    ap.add_argument("--change", default="", help="מה בדיוק שונה")
    ap.add_argument("--outcome", default="", help="מה קרה בפועל")
    ap.add_argument("--learned", default="", help="מה למדנו, ומה לא לנסות שוב")
    ap.add_argument("--lesson", metavar="שם",
                    help="לרשום לקח בלי להריץ מדידה (לתקלות תשתית)")
    ap.add_argument("--verdict", choices=["אומץ", "נפסל", "לא הוכרע"],
                    help="האם השינוי נשאר או בוטל")
    args = ap.parse_args()
    if args.lessons:
        return show_lessons(args)
    if args.check_before:
        return check_before(args)
    if args.history:
        return show_history(args)
    if args.compare:
        return compare(args)
    if args.lesson:
        # לקח בלי מדידה. תקלות תשתית — כלי שבור, בדיקה שאינה
        # בודקת — אינן משנות שום מספר, ובכל זאת הן הלקחים
        # היקרים ביותר. בלי המסלול הזה היה צריך להריץ מדידה
        # מלאה רק כדי לרשום משפט, וזה בדיוק מה שגורם לא לרשום.
        fields = {"hypothesis": args.hypothesis, "change": args.change,
                  "outcome": args.outcome, "lesson": args.learned}
        if not any((fields[k] or "").strip() for k in fields):
            print("לרישום לקח נדרש לפחות אחד מהשדות: "
                  "--hypothesis, --change, --outcome, --learned")
            return 1
        entry = add_lesson(args.lesson, fields, None)
        if args.verdict:
            rows = read_lessons()
            if rows:
                rows[-1]["verdict"] = args.verdict
                with io.open(lessons_path(), "w", encoding="utf-8") as fh:
                    for r in rows:
                        fh.write(json.dumps(r, ensure_ascii=False) + chr(10))
        print(f"נרשם ביומן הלקחים: {lessons_path()}")
        print(f"  שם: {entry['label']}")
        print("  בלי מדידה — זה לקח תשתית.")
        return 0
    return run_all(args)


if __name__ == "__main__":
    sys.exit(main())
