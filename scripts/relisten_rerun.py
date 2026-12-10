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


def ruler_rules(old_dir: str) -> list[dict]:
    """כללי ההחלפה של ההקלטה ("כל X הוא Y", scripts/lab/replace_rules.py), בצורה שבה הסרגל כותב מילים.
    כלל שאחת מהמילים שלו אינה מילה אחת אחרי הנרמול — מדולג."""
    lab = os.path.join(HERE, "scripts", "lab")
    if lab not in sys.path:
        sys.path.insert(0, lab)
    import replace_rules
    out = []
    one = lambda words: [w[0] for w in (reference_words(a) for a in words or []) if len(w) == 1]      # noqa: E731
    for rule in replace_rules.load(old_dir):
        if not replace_rules.is_sure(rule):
            continue                                                # "אחוזים גבוהים": הכלל רק מציע, והטקסט הנכון לא משתנה בלי אדם
        to = reference_words(rule.get("to") or "")
        sources = one(rule.get("from"))
        if len(to) == 1 and sources:
            after, nxt = one(rule.get("after")), one(rule.get("next"))
            if (rule.get("after") and not after) or (rule.get("next") and not nxt):
                continue                                            # התנאי לא שרד את הנרמול: לא מחילים כלל בלי התנאי שלו
            out.append({"id": rule.get("id"), "from": sources, "to": to[0], "prefixes": rule.get("prefixes", True),
                        **({"after": after} if after else {}), **({"next": nxt} if nxt else {})})
    return out


def rules_stamp(old_dir: str):
    """סימן שמשתנה כשכללי ההחלפה של ההקלטה משתנים — לזיכרון מטמון של סרגל."""
    lab = os.path.join(HERE, "scripts", "lab")
    if lab not in sys.path:
        sys.path.insert(0, lab)
    import replace_rules
    out = []
    for p in (replace_rules.path_of(old_dir), replace_rules.path_of(replace_rules.global_store(old_dir))):     # גם הכללים הקבועים
        out.append((os.path.getmtime(p), os.path.getsize(p)) if os.path.exists(p) else None)
    return tuple(out) if any(out) else None


def known_reference_base(old_dir: str, until: float, with_times: bool = False, saved: dict | None = None,
                         spans: dict | None = None, rules: list | None = None, typed: list | None = None):
    """טקסט הייחוס כפי שנבנה מההשוואה הקיימת, בלי תיקוני ייחוס: (מילה, האם ידועה).

    with_times=True: מחזיר גם (התחלה, סוף) בשניות לכל מילה, מהזמנים של הנוסח הראשי (למקום שהוכרע —
    הזמנים של המקום כולו).
    saved: מצב הכרעות במקום הקובץ שבתיקייה (תור הבדיקה בודק איך הסרגל ישתנה לפני שהוא כותב).
    spans: מילון שמתמלא {מספר מקום: (התחלה, סוף)} — איפה כל מקום שמיעה יושב ברשימת המילים שהוחזרה.
    rules (09.12.2026): כללי ההחלפה של ההקלטה (ruler_rules). מקום שעוד לא הוכרע, שכל הנוסחים שלו נעשים זהים
        אחרי הכללים, נחשב ידוע — הכלל פתר אותו. המילים עצמן לא משתנות כאן, ולכן מספר המילים והמקומות נשארים.
    typed (10.12.2026): רשימה שמתמלאת, מילה מול מילה, ב-True למילה שהמשתמש קבע בעצמו בשמיעה: מילה שכתב בעצמו
        (נרשם בשעת ההכרעה: meta.typed בדף השמיעה, meta.quiz[...].typed בטלפון; בהכרעה ישנה בלי רישום — מילה שאף מנוע
        לא כתב בשיעור), או כל מילה של מקום שסומן "ודאי" (בדף השמיעה או בתור הבדיקה). כלל לא נוגע בהן.
        החלטת המשתמש: "שמיעה קובעת" — מה שכתבתי או סימנתי ודאי גובר על הכלל; בחירה של נוסח של מנוע — הכלל
        עדיין מתקן את הכתיב (12 מילים בזילברמן, למשל "היה צוללת" ← "היד סולדת", נשארות מתוקנות).
    """
    if rules:
        lab = os.path.join(HERE, "scripts", "lab")
        if lab not in sys.path:
            sys.path.insert(0, lab)
        import replace_rules
    sys.path.insert(0, os.path.join(HERE, "scripts"))
    from listen_compare import load_versions, norm, split_custom
    data = json.load(io.open(os.path.join(old_dir, "השוואה.json"), encoding="utf-8"))
    if saved is None:
        saved = json.load(io.open(os.path.join(old_dir, "החלטות-שמורות.json"), encoding="utf-8"))
    chosen, refs = saved.get("decisions", {}), saved.get("refs", {})
    bulk = set(((saved.get("meta") or {}).get("bulk") or {}).keys())
    sure_mark = (saved.get("meta") or {}).get("sure") or {}            # "ודאי" בדף השמיעה
    quiz = (saved.get("meta") or {}).get("quiz") or {}                 # "ודאי" בתור הבדיקה (הטלפון)
    typed_rec = (saved.get("meta") or {}).get("typed") or {}           # מה שכתבת בעצמך בדף השמיעה, כפי שנרשם בשעת ההכרעה
    versions, times = load_versions(old_dir, until)
    main = versions[data["main"]]
    main_times = times.get(data["main"]) or []
    spots = {spot["a"]: spot for spot in data["spots"]}
    line_marks = _line_marks(data, saved)                              # "שורה מול שורה": {מילה בנוסח הראשי: הסימון}
    vocab = None
    out, when, i = [], [], 0
    while i < len(main):
        spot = spots.get(i)
        if spot is None:
            word = norm(main[i])
            mark = line_marks.get(i)
            if word and mark is not None and (not mark.get("word") or norm(mark["word"]) == word):
                # 10.12.2026 (יח8): תיקון / "ודאי" על מילה שכל המנועים כתבו זהה, מתצוגת "שורה מול שורה" בדף השמיעה —
                # עד היום נכנס רק לטקסט הסופי של הדף. "ודאי" — המילה נשארת, ומוגנת מכללים; תיקון — המילים שנכתבו.
                new = [word] if mark.get("v") == "sure" else [norm(w) for w in str(mark.get("fix") or "").split() if norm(w)]
                start, end = (main_times[i] if i < len(main_times) else (None, None))
                for k, w in enumerate(new):
                    out.append((w, True))
                    if start is None or end is None or len(new) == 1:
                        when.append((start, end))
                    else:
                        step = (end - start) / len(new)
                        when.append((start + k * step, start + (k + 1) * step))
                    if typed is not None:
                        typed.append(True)
                i += 1
                continue
            if word:
                out.append((word, True))
                when.append(tuple(main_times[i]) if i < len(main_times) else (None, None))
                if typed is not None:
                    typed.append(False)
            i += 1
            continue
        key = str(spot["id"])
        value = chosen.get(key)
        known = value not in (None, "unclear") and key not in bulk
        # מה מוגן מהכללים: מקום שסומן ודאי — כולו; מקום שנכתב בו טקסט משלך — רק המילים שאף מנוע לא כתב בשיעור.
        # (תוקן 10.12 אחרי בדיקה: עריכה של מילה אחת במשפט ארוך הגנה גם על "תתואה גובר" של המנוע; בטלפון מוצגים
        # גם נוסחים של מנועים שאינם במקום הזה בדף השמיעה, ולכן המילון הוא של כל השיעור)
        mark = quiz.get(key) or {}
        mark_ok = mark.get("value") is None or mark.get("value") == value  # סימון מהטלפון חל רק על התשובה שנתן
        whole = known and (bool(sure_mark.get(key)) or (mark_ok and bool(mark.get("certain"))))
        custom = known and not any(v["text"] == value for v in spot["variants"])
        # המילים שכתבת, כפי שנרשמו בשעת ההכרעה: מילים שלא הופיעו באף נוסח שהוצג לך במקום הזה (10.12.2026, אחרי ביקורת:
        # "חומה" שכתבת במובן של קיר מוגנת, גם כשמנוע כתב "חומה" במקום אחר). הכרעה ישנה בלי רישום — לפי מילון השיעור.
        rec = typed_rec.get(key)
        if rec is None and mark_ok:
            rec = mark.get("typed")
        own = {norm(w) for w in rec if norm(w)} if custom and isinstance(rec, list) else None
        if custom and own is None and vocab is None:                                     # כל מילה שמנוע כלשהו כתב בשיעור (בתוך מקום ומחוצה לו)
            vocab = {norm(w) for w in main if norm(w)} | {norm(w) for sp in data["spots"] for v in sp["variants"]
                                                           for w in str(v["text"]).split() if norm(w)}
        if known and key in refs and not any(v["text"] == value for v in spot["variants"]):
            value, _fixes = split_custom(value, refs[key])
        text = value if known else " ".join(main[spot["a"]:spot["b"]])
        if rules and value is None and key not in bulk:
            before = norm(main[spot["a"] - 1]) if spot["a"] > 0 else None      # לכללים עם תנאי "רק אחרי / רק לפני המילה..."
            behind = norm(main[spot["b"]]) if spot["b"] < len(main) else None
            forms = {replace_rules.apply_text(" ".join(norm(w) for w in str(v["text"]).split() if norm(w)), rules, before, behind)[0]
                     for v in spot["variants"]}
            known = len(forms) == 1                                # כל הנוסחים זהים אחרי הכלל: המקום נפתר
        words = [(norm(w), known) for w in str(text).split() if norm(w)]
        if spans is not None:
            spans[spot["id"]] = (len(out), len(out) + len(words))
        if typed is not None:
            typed += [whole or (custom and (w in own if own is not None else w not in vocab)) for w, _ in words]
        out += words
        when += _spot_times(main_times, spot, len(words))
        i = spot["b"]
    return (out, when) if with_times else out


def _line_marks(data: dict, saved: dict) -> dict:
    """הסימונים של תצוגת "שורה מול שורה" (meta.words: תיקון או "ודאי"), לפי מספר המילה בנוסח הראשי.
    בדף הם נשמרים לפי מספר המילה בנוסח הבסיסי; המיפוי זהה ל-BASE_MAIN שבדף (scripts/listen_compare_page.html).
    "נכון" ו"לא" בלי תיקון לא משנים כלום — כמו בטקסט הסופי של הדף."""
    marks = (saved.get("meta") or {}).get("words") or {}
    base_words = data.get("base_words") or []
    if not marks or not base_words:
        return {}
    to_main, bi, last = [-1] * len(base_words), 0, None
    for sp in sorted(data["spots"], key=lambda s: (s["base"][0], s["id"])):
        while bi < sp["base"][0] and bi < len(base_words):
            to_main[bi] = sp["a"] - (sp["base"][0] - bi)
            bi += 1
        bi = max(bi, sp["base"][1])
        last = sp
    while bi < len(base_words):
        to_main[bi] = last["b"] + (bi - last["base"][1]) if last else bi
        bi += 1
    out = {}
    for key, m in marks.items():
        try:
            b = int(key)
        except (TypeError, ValueError):
            continue
        if isinstance(m, dict) and m.get("v") in ("fix", "sure") and 0 <= b < len(base_words) and to_main[b] >= 0:
            out[to_main[b]] = m
    return out


def _spot_times(main_times: list, spot: dict, count: int) -> list[tuple]:
    """זמנים למילים של מקום: של הנוסח הראשי כשמספר המילים זהה, ואחרת חלוקה שווה של זמן המקום."""
    a, b = spot["a"], spot["b"]
    if count == b - a and b <= len(main_times):
        return [tuple(main_times[k]) for k in range(a, b)]
    start = main_times[a][0] if a < len(main_times) else spot.get("start")
    end = main_times[b - 1][1] if 0 < b <= len(main_times) else spot.get("end")
    if start is None or end is None or count == 0:
        return [(spot.get("start"), spot.get("end"))] * count
    step = (end - start) / count
    return [(start + k * step, start + (k + 1) * step) for k in range(count)]


def reference_words(text: str) -> list[str]:
    """טקסט של החלטה ← מילים, באותה שיטה שבה known_reference בונה את מילות הייחוס."""
    sys.path.insert(0, os.path.join(HERE, "scripts"))
    from listen_compare import norm
    return [norm(w) for w in str(text).split() if norm(w)]


def known_reference(old_dir: str, until: float, corrections: list | None = None, rules: list | None = None) -> list[tuple[str, bool]]:
    """טקסט ייחוס מההשוואה הקיימת: (מילה, האם ידועה).

    מילה מחוץ לכל מקום בדיקה — כל הנוסחים כתבו אותה זהה, ולכן היא נחשבת ידועה.
    מקום שהוכרע בשמיעה — הנוסח שנבחר, ידוע. מקום שלא הוכרע — לא ידוע, ואינו נספר.
    כך אפשר לשפוט כל נוסח, גם כזה שלא היה בהשוואה, בלי לשמוע שוב.

    תיקוני ייחוס (08.12.2026): מילים "מוסכמות" לא נשמעו מעולם, ולכן כשכל המנועים טעו יחד הסרגל ירש את
    הטעות. ההחלטות שהמשתמש קיבל בכלי ההשוואה החיצונית מולבשות כאן, בזמן הקריאה (reference_corrections).
    corrections=None — לפי הקובץ של התיקייה; [] — בלי תיקונים (הסרגל המקורי).

    כללי החלפה (09.12.2026, אושר בידי המשתמש): כלל "X הוא תמיד Y" של ההקלטה מתקן גם את הסרגל — בכל מקום שאדם
    לא בדק בעצמו. rules=None — לפי הקובץ של התיקייה; [] — בלי כללים.
    """
    rules = ruler_rules(old_dir) if rules is None else rules
    typed: list = []
    base = known_reference_base(old_dir, until, rules=rules, typed=typed)
    if corrections is None:
        import reference_corrections
        corrections = reference_corrections.corrections_for_folder(old_dir)
    if not corrections:
        return _with_rules(base, typed, rules)
    import reference_corrections
    got = reference_corrections.apply([w for w, _ in base], [k for _, k in base], corrections, reference_words)
    # השכנות של כל מילה, לכללים עם תנאי: כפי שהן כתובות לפני תיקוני היד — אותן שכנות שלפיהן נקבע "המקום נפתר",
    # ושלפיהן התור, התמלול המלא וההצעות בודקים את התנאי (תוקן 09.12 אחרי ביקורת: קודם הסרגל בדק אחרי תיקוני היד,
    # ומקום יכול היה להיחשב "נפתר" בלי שהמילה שלו הוחלפה).
    around = [(base[s - 1][0] if s else None, base[e][0] if e < len(base) else None) for s, e in got["origin"]]
    # מוגן מהכללים: מה שתוקן ביד, ומילה של מקום שהמשתמש כתב בעצמו או סימן ודאי בשמיעה (typed)
    mine = [seen or (e > s and all(typed[s:e])) for seen, (s, e) in zip(got["verified"], got["origin"])]
    return _with_rules(list(zip(got["words"], got["known"])), mine, rules, around)


def _with_rules(reference: list[tuple[str, bool]], verified: list[bool], rules: list[dict],
                around: list | None = None) -> list[tuple[str, bool]]:
    """שכבת הכללים, מתחת להכרעות הידניות: כל מילה בסרגל שאדם לא קבע בעצמו (verified: תיקון יד, או מילה שכתב /
    סימן ודאי בשמיעה), והיא אחת הצורות השגויות של כלל,
    מוחלפת בצורה הנכונה. מילה אחת במילה אחת — מספר המילים לא משתנה. מחיקת הכלל מחזירה הכול, כי שום קובץ לא נכתב."""
    if not rules:
        return reference
    import replace_rules
    out, last = [], len(reference) - 1
    for i, ((word, known), seen) in enumerate(zip(reference, verified)):
        # השכנות כפי שהן כתובות לפני תיקוני היד ולפני הכללים; המנוע בודק אותן גם אחרי הכללים בלי תנאי
        prev, nxt = around[i] if around else (reference[i - 1][0] if i else None, reference[i + 1][0] if i < last else None)
        out.append((word if seen else replace_rules.apply_word(word, rules, prev, nxt), known))
    return out


def score_known(reference: list[tuple[str, bool]], text_words: list[str]) -> tuple[int, int]:
    """(שגיאות, מילים ידועות) של נוסח מול טקסט הייחוס, רק במקומות הידועים."""
    import difflib
    ref = [w for w, _ in reference]
    known = [k for _, k in reference]
    ops = difflib.SequenceMatcher(None, ref, text_words, autojunk=False).get_opcodes()
    # מילים של הנוסח לפני ההתאמה הראשונה ואחרי האחרונה הן מחוץ לקטע שנבדק (למשל אחרי 34 הדקות)
    equal = [op for op in ops if op[0] == "equal"]
    first_j, last_j = (equal[0][3], equal[-1][4]) if equal else (0, len(text_words))
    errors = 0
    for tag, i1, i2, j1, j2 in ops:
        if tag == "equal":
            continue
        if tag == "insert":
            if j2 <= first_j or j1 >= last_j:
                continue
            neighbours = [known[i] for i in (i1 - 1, i1) if 0 <= i < len(known)]
            if neighbours and all(neighbours):
                errors += j2 - j1
            continue
        span = [known[i] for i in range(i1, i2)]
        if all(span):
            errors += max(i2 - i1, j2 - j1)
        elif any(span):                       # חלק ידוע וחלק לא: נספר רק החלק הידוע
            errors += sum(span)
    return errors, sum(known)


def known_report(old_dir: str, folders: list[str], until: float) -> None:
    sys.path.insert(0, os.path.join(HERE, "scripts"))
    from listen_compare import load_versions
    reference = known_reference(old_dir, until)
    rows = []
    for folder in folders:
        words = load_versions(folder, until)[0]
        for name, version in words.items():
            errors, total = score_known(reference, [w for w in (words_norm(version))])
            rows.append((100 * (1 - errors / total), name, os.path.basename(folder), errors, total))
    known_total = rows[0][4] if rows else 0
    print(f"מילים ידועות בטקסט הייחוס: {known_total:,} (מוסכמות + הכרעות בשמיעה; מקומות שלא הוכרעו אינם נספרים)")
    for success, name, folder, errors, total in sorted(rows, reverse=True):
        print(f"  {success:6.2f}%  {name:<26} ({folder})  שגיאות {errors}")


def words_norm(version) -> list[str]:
    sys.path.insert(0, os.path.join(HERE, "scripts"))
    from listen_compare import norm
    return [norm(w) for w in version if norm(w)]


def carry_decisions(old_dir: str, new_dir: str, until: float) -> tuple[int, int, int]:
    """מעביר את מה שכבר ידוע לדף החדש, דרך טקסט הייחוס (ולא לפי מספרי המקומות, שזזים).

    לכל מקום בדף החדש מוצאים את הקטע המקביל בטקסט הייחוס. אם כל המילים בו ידועות — מוסכמות או
    שהוכרעו בשמיעה — הוא מקבל אותן כהכרעה. מקום שנופל על קטע שלא הוכרע נשאר פתוח לשמיעה.
    """
    sys.path.insert(0, os.path.join(HERE, "scripts"))
    from listen_compare import boundary_map, load_versions, norm
    reference = known_reference(old_dir, until)
    ref_words = [w for w, _ in reference]
    new = json.load(io.open(os.path.join(new_dir, "השוואה.json"), encoding="utf-8"))
    main = load_versions(new_dir, until)[0][new["main"]]
    bmap, _ranges = boundary_map(main, ref_words)
    decisions, carried = {}, 0
    for spot in new["spots"]:
        start, end = bmap[spot["a"]], bmap[spot["b"]]
        if start is None or end is None or end < start:
            continue
        if not all(known for _, known in reference[start:end]):
            continue
        truth = ref_words[start:end]
        match = next((v["text"] for v in spot["variants"] if [norm(w) for w in v["text"].split() if norm(w)] == truth), None)
        decisions[str(spot["id"])] = match if match is not None else " ".join(truth)
        carried += 1
    state = {"audio": new.get("audio"), "names": new["names"], "decisions": decisions, "refs": {},
             "imported_from": "הועבר מהבדיקה של " + os.path.basename(old_dir) + " דרך טקסט הייחוס"}
    with io.open(os.path.join(new_dir, "החלטות-שמורות.json"), "w", encoding="utf-8") as handle:
        json.dump(state, handle, ensure_ascii=False, indent=1)
    old_decided = sum(known for _, known in reference)
    return carried, old_decided, len(new["spots"])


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
    parser.add_argument("--carry-only", action="store_true", help="רק העברת ההכרעות לדף החדש שכבר נבנה")
    parser.add_argument("--engine", nargs=2, metavar=("מנוע", "שם"),
                        help="מתמלל את השיעור במנוע אחד (לתיקייה החדשה) ומדרג אותו מול טקסט הייחוס — למנוע אחרי אימון")
    parser.add_argument("--known-only", action="store_true",
                        help="רק ספירה מול טקסט הייחוס של ההשוואה הקיימת, לנוסחים בשתי התיקיות")
    args = parser.parse_args()
    if args.engine:
        model, label = args.engine
        os.makedirs(args.new, exist_ok=True)
        target = os.path.join(args.new, f"{label}.json")
        if not os.path.exists(target):
            result = transcribe(os.path.join(args.old, args.audio), model, args.batch_size)
            with io.open(target, "w", encoding="utf-8") as handle:
                json.dump(result, handle, ensure_ascii=False)
            print(f"{label}: {result.get('_seconds')} שניות · {(result.get('run_report') or {}).get('status')}")
        known_report(args.old, [args.new], args.until)
        return 0
    if args.known_only:
        known_report(args.old, [args.old, args.new], args.until)
        return 0
    if args.carry_only:
        carried, _known, spots = carry_decisions(args.old, args.new, args.until)
        print(f"בדף החדש {spots} מקומות: {carried} קיבלו הכרעה מהבדיקה הקודמת, {spots - carried} פתוחים לשמיעה.")
        return 0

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
    carried, _known, spots = carry_decisions(args.old, args.new, args.until)
    print(f"  בדף החדש {spots} מקומות: {carried} קיבלו הכרעה מהבדיקה הקודמת, {spots - carried} פתוחים לשמיעה.")

    print("שלב 4: ספירה")
    subprocess.run([sys.executable, os.path.join(HERE, "scripts", "listen_compare.py"), "--dir", args.new,
                    "--score", os.path.join(args.new, "החלטות-שמורות.json")], check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
