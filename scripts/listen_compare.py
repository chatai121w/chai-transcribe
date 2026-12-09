# -*- coding: utf-8 -*-
"""דף השוואה בשמיעה לשיעור אחד בכמה מנועים (ובשירותים חיצוניים), וספירה מההחלטות.

נכתב 05.12.2026, לשיעור של הרב זילברמן: אין "טקסט נכון" לשיעור חדש, ולכן אי אפשר לומר
מי מדויק יותר. במקום לנחש, מסמנים רק את המקומות שבהם הנוסחים חלוקים, ואדם מכריע בשמיעה.
מילה שכל הנוסחים כתבו זהה (בלי פיסוק וניקוד) אינה מוצגת — שם כולם נספרים כצודקים.

תיקייה אחת לשיעור, ובה:
  <שם>.json   תוצאה של השרת (text + wordTimings) — לכל מנוע
  <שם>.txt    טקסט חיצוני בלי זמנים (מילאי וכדומה)
  audio.mp3 / --audio  ההקלטה שהדף משמיע

    python scripts/listen_compare.py --dir <תיקייה> --main מאומן-שני --audio קובץ.mp3 --until 2040
    python scripts/listen_compare.py --dir <תיקייה> --score החלטות.json
"""
from __future__ import annotations

import argparse
import difflib
import glob
import html
import io
import json
import os
import random
import re
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "server"))
from second_witness import bare  # noqa: E402

GAP = 2          # הבדלים שקרובים עד 2 מילים מתאחדים למקום אחד
CONTEXT = 5      # מילים לפני ואחרי, להקשר
MAX_CONTEXT = 20  # הכי הרבה הקשר שהדף יכול להציג (טקסט והשמעה, לפני ואחרי)


def norm(word: str) -> str:
    return bare(word).replace("״", "").replace('"', "").replace("׳", "").replace("'", "").replace("-", "")


def load_versions(folder: str, until: float) -> tuple[dict, dict]:
    """מילים לכל נוסח, וזמנים למי שיש לו."""
    words, times = {}, {}
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        name = os.path.splitext(os.path.basename(path))[0]
        if name.startswith("החלטות"):
            continue
        data = json.load(io.open(path, encoding="utf-8"))
        timed = [w for w in data.get("wordTimings") or [] if (w.get("start") or 0) < until]
        if not timed:
            continue
        kept = [(w["word"].strip(), w["start"], w["end"]) for w in timed if norm(w["word"])]
        words[name] = [k[0] for k in kept]
        times[name] = [(k[1], k[2]) for k in kept]
    for path in sorted(glob.glob(os.path.join(folder, "*.txt"))):
        name = os.path.splitext(os.path.basename(path))[0]
        text = io.open(path, encoding="utf-8").read()
        words[name] = [w for w in text.split() if norm(w)]
    return words, times


def boundary_map(main: list[str], other: list[str]) -> tuple[list, list]:
    """מיפוי גבולות בין הנוסח הראשי לנוסח אחר, ורשימת טווחים שונים בנוסח הראשי."""
    matcher = difflib.SequenceMatcher(None, [norm(w) for w in main], [norm(w) for w in other], autojunk=False)
    bmap: list = [None] * (len(main) + 1)
    ranges = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for i in range(i1, i2 + 1):
                bmap[i] = j1 + (i - i1)
        else:
            if bmap[i1] is None:
                bmap[i1] = j1
            bmap[i2] = j2
            # הוספה (בלי מילים בנוסח הראשי) — המקום כולל את השכנים, כדי שיהיה מה לשמוע
            ranges.append((max(0, i1 - 1), min(len(main), i2 + 1)) if i1 == i2 else (i1, i2))
    return bmap, ranges


def merge(ranges: list[tuple[int, int]]) -> list[list[int]]:
    spots: list[list[int]] = []
    for a, b in sorted(ranges):
        if spots and a <= spots[-1][1] + GAP:
            spots[-1][1] = max(spots[-1][1], b)
        else:
            spots.append([a, b])
    return spots


def build(folder: str, main_name: str, audio: str, until: float, base: str | None = None, editor: dict | None = None) -> str:
    """base: הנוסח שעליו מחילים את ההכרעות (בדרך כלל המתוקן בקלוד). editor: פרטי התמלול כשהבדיקה נפתחה
    מהעורך — אז בדף מופיע "החל על הטקסט", שמחזיר לעורך את הטקסט הסופי."""
    words, times = load_versions(folder, until)
    if main_name not in times:
        raise SystemExit(f"אין זמנים לנוסח הראשי {main_name}")
    main = words[main_name]
    maps, all_ranges = {}, []
    for name, other in words.items():
        if name == main_name:
            continue
        bmap, ranges = boundary_map(main, other)
        maps[name] = bmap
        all_ranges += ranges
    spots = merge(all_ranges)
    # גבולות המקומות חייבים ליפול על מילים זהות בכל הנוסחים; אם לא — מרחיבים
    changed = True
    while changed:
        changed = False
        for spot in spots:
            for bmap in maps.values():
                while spot[0] > 0 and bmap[spot[0]] is None:
                    spot[0] -= 1
                    changed = True
                while spot[1] < len(main) and bmap[spot[1]] is None:
                    spot[1] += 1
                    changed = True
        spots = merge([tuple(s) for s in spots])

    names = [main_name] + [n for n in words if n != main_name]
    if base not in words:
        corrected = [n for n in names if n not in times]                 # המתוקנים והחיצוניים
        base = next((n for n in corrected if "פייבל" in n and "פעמיים" not in n), corrected[0] if corrected else main_name)
    rows = []
    main_times = times[main_name]
    for index, (a, b) in enumerate(spots):
        variants: dict[str, dict] = {}
        for name in names:
            if name == main_name:
                text = " ".join(main[a:b])
            else:
                text = " ".join(words[name][maps[name][a]:maps[name][b]])
            key = " ".join(norm(w) for w in text.split())
            entry = variants.setdefault(key, {"text": text, "who": []})
            entry["who"].append(name)
        start = max(0.0, main_times[a][0] - 1.2) if a < len(main_times) else main_times[-1][0]
        end = main_times[min(b, len(main_times)) - 1][1] + 0.8
        # הקשר מהטקסט של כל נוסח עצמו (לתצוגת העמודות): עד 8 מילים לפני ואחרי
        ctx = {}
        for name in names:
            own = main if name == main_name else words[name]
            s, e = (a, b) if name == main_name else (maps[name][a], maps[name][b])
            ctx[name] = [" ".join(own[max(0, s - MAX_CONTEXT):s]), " ".join(own[e:e + MAX_CONTEXT])]
        bounds = [a, b] if base == main_name else [maps[base][a], maps[base][b]]
        rows.append({"id": index, "a": a, "b": b, "start": round(start, 2), "end": round(end, 2), "base": bounds,
                     "severity": spot_severity(list(variants.values())),
                     "before": " ".join(main[max(0, a - CONTEXT):a]), "after": " ".join(main[b:b + CONTEXT]),
                     "variants": list(variants.values()), "ctx": ctx})

    data = {"engine_info": engine_details(folder, names), "names": names, "main": main_name, "audio": audio, "folder": os.path.basename(os.path.abspath(folder)), "total_words": len(main), "main_words": main, "timed_names": sorted(times),
            "main_times": [[round(x, 2), round(y, 2)] for x, y in main_times],
            "words_in_spots": sum(b - a for a, b in spots), "spots": rows,
            "base": base, "base_words": words[base], "editor": editor or None,
            "pairwise": pairwise(words, names)}
    with io.open(os.path.join(folder, "השוואה.json"), "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
    page = os.path.join(folder, "השוואה-בשמיעה.html")
    with io.open(page, "w", encoding="utf-8") as handle:
        handle.write(render(data))
    return page


ENGINE_FIELDS = ("model", "device", "compute_type", "beam_size", "fast_mode", "duration", "processing_time", "rtf", "engine", "source")


def engine_details(folder: str, names: list[str]) -> dict:
    """פרטי כל נוסח לדף השמיעה (סמל הפרטים ליד כל שורה): מאיזה קובץ, באיזה פורמט, איזה מנוע ובאילו הגדרות.
    נקרא מהקובץ של הנוסח בתיקיית השיעור; מה שלא נשמר פשוט לא מוצג."""
    out: dict = {}
    for name in names:
        info: dict = {}
        for ext in (".json", ".txt", ".srt", ".vtt", ".docx"):
            path = os.path.join(folder, name + ext)
            if not os.path.isfile(path):
                continue
            info["file"] = name + ext
            info["format"] = {".json": "מידע מלא עם זמני מילים", ".txt": "טקסט פשוט", ".srt": "כתוביות",
                              ".vtt": "כתוביות לאתרים", ".docx": "וורד"}[ext]
            info["saved"] = time.strftime("%d.%m.%Y %H:%M", time.localtime(os.path.getmtime(path)))
            if ext == ".json":
                try:
                    with io.open(path, encoding="utf-8") as handle:
                        raw = json.load(handle)
                except (OSError, ValueError):
                    raw = {}
                if isinstance(raw, dict):
                    info.update({k: raw[k] for k in ENGINE_FIELDS if raw.get(k) not in (None, "")})
                    timings = raw.get("wordTimings") or raw.get("word_timings") or []
                    info["timed"] = bool(timings)
                    info["words"] = len(timings) or len(str(raw.get("text", "")).split())
            break
        out[name] = info
    return out


def pairwise(words: dict, names: list[str]) -> dict:
    """כמה אחוז מהמילים זהים בין כל שני נוסחים (בלי שמיעה — רק כמה הם דומים)."""
    out = {}
    for x in names:
        for y in names:
            if x >= y:
                continue
            matcher = difflib.SequenceMatcher(None, [norm(w) for w in words[x]], [norm(w) for w in words[y]],
                                              autojunk=False)
            same = sum(block.size for block in matcher.get_matching_blocks())
            out[f"{x}|{y}"] = round(100 * 2 * same / (len(words[x]) + len(words[y])), 1)
    return out


def render(data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    page = io.open(PAGE_FILE, encoding="utf-8").read()
    return page.replace("__DATA__", payload).replace("__AUDIO__", html.escape(data["audio"]))


def closed_ranges(folder: str) -> list[dict]:
    """הקטעים שהמשתמש סגר כבדוקים בדף השמיעה (09.12.2026), עם בדיקת תקינות — כדי שמדידות וכלים יוכלו לדעת אילו
    דקות של ההקלטה כבר נבדקו עד הסוף. כל קטע: {from, to, at, spots, ok, missing}; ok=False כשאחת ההכרעות בקטע
    בוטלה אחרי הסגירה ("נפתח מחדש"). הדקות: [from, to) — הסוף לא כלול, כמו בדף."""
    data_path, state_path = os.path.join(folder, "השוואה.json"), os.path.join(folder, "החלטות-שמורות.json")
    if not (os.path.isfile(data_path) and os.path.isfile(state_path)):
        return []
    data = json.load(io.open(data_path, encoding="utf-8"))
    state = json.load(io.open(state_path, encoding="utf-8"))
    decisions = state.get("decisions") or {}
    times = data.get("main_times") or []

    def spot_time(spot: dict) -> float:
        if not times:
            return float(spot.get("start") or 0)
        a = min(spot["a"], len(times) - 1)
        return times[a][0] if spot["b"] > spot["a"] else times[max(0, a - 1)][1]

    out = []
    for c in ((state.get("meta") or {}).get("closed") or {}).values():
        inside = [sp for sp in data.get("spots") or [] if c["from"] * 60 <= spot_time(sp) < c["to"] * 60]
        missing = sum(1 for sp in inside if decisions.get(str(sp["id"])) is None)
        out.append({"from": c["from"], "to": c["to"], "at": c.get("at"), "spots": len(inside), "ok": missing == 0, "missing": missing})
    return sorted(out, key=lambda c: (c["from"], c["to"]))


def spot_severity(variants: list[dict]) -> dict | None:
    """דרגת המשמעות של ההבדל בין הנוסחים במקום (scripts/lab/severity.py). סיווג בלבד — לא משנה שום מקום."""
    try:
        lab = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lab")
        if lab not in sys.path:
            sys.path.insert(0, lab)
        import severity
        return severity.classify([v.get("text") or "" for v in variants] or ["", ""])
    except Exception:  # noqa: BLE001 — בלי הסיווג הדף עובד כמו קודם
        return None


def rerender(folder: str, backup_tag: str | None = None) -> str | None:
    """מרענן רק את קובץ הדף מתוך השוואה.json הקיים, אחרי שינוי בתבנית. המקומות לא מחושבים מחדש, ולכן המספור
    וההכרעות השמורות נשארים בדיוק כמו שהם. backup_tag: שומר פעם אחת עותק של הדף הקודם, בשם עם התווית."""
    data_path, page = os.path.join(folder, "השוואה.json"), os.path.join(folder, "השוואה-בשמיעה.html")
    if not os.path.isfile(data_path):
        return None
    with io.open(data_path, encoding="utf-8") as handle:
        data = json.load(handle)
    # דרגת המשמעות מחושבת מחדש בכל רענון (מהנוסחים בלבד): המקומות, המספור וההכרעות לא משתנים
    changed = False
    for spot in data.get("spots") or []:
        sev = spot_severity(spot.get("variants") or [])
        if sev and spot.get("severity") != sev:
            spot["severity"] = sev
            changed = True
    if changed:
        with io.open(data_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
    fresh = render(data)
    if os.path.isfile(page):
        if io.open(page, encoding="utf-8").read() == fresh:
            return None
        backup = f"{page}.לפני-{backup_tag}.bak" if backup_tag else None
        if backup and not os.path.isfile(backup):
            os.replace(page, backup)
    with io.open(page, "w", encoding="utf-8") as handle:
        handle.write(fresh)
    return page


def rerender_all(root: str, backup_tag: str | None = None) -> list[str]:
    done = []
    for data_path in sorted(glob.glob(os.path.join(root, "*", "השוואה.json")) + glob.glob(os.path.join(root, "reviews", "*", "השוואה.json"))):
        page = rerender(os.path.dirname(data_path), backup_tag)
        if page:
            done.append(page)
    return done


def edit_distance(x: list[str], y: list[str]) -> int:
    row = list(range(len(y) + 1))
    for i, a in enumerate(x, 1):
        prev, row[0] = row[0], i
        for j, b in enumerate(y, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (a != b))
    return row[-1]


def split_custom(truth: str, ref: dict) -> tuple[str, list[str]]:
    """תיקון חופשי שנכתב עם ההקשר: מוציא את החלק שמול המקום עצמו, ומחזיר גם את התיקונים בהקשר.

    ref = המילים שהיו מוצגות: לפני, המקום, אחרי. המשתמש יכול לכתוב את כל השורה, חלק ממנה, או רק את
    המקום. מיישרים מול השורה; מה שנופל בין גבולות המקום הוא "האמת" של המקום, וכל שינוי מחוץ להם הוא
    תיקון בהקשר (שכל הנוסחים חולקים — ולכן אינו נספר לאף אחד מהם). הקשר שהמשתמש פשוט לא כתב
    (קיצר מההתחלה או מהסוף) אינו נחשב תיקון."""
    before, mid, after = (ref.get(k, "").split() for k in ("before", "mid", "after"))
    truth = re.sub(r"([?.!,:;])(?=[א-ת])", r"\1 ", truth)   # "שבזה?מה?" → שתי מילים
    truth_words = truth.split()
    tn = [norm(w) for w in truth_words]

    def matched_context(b_words, a_words):
        ref_n = [norm(w) for w in b_words + mid + a_words]
        blocks = difflib.SequenceMatcher(None, ref_n, tn, autojunk=False).get_matching_blocks()
        lo, hi = len(b_words), len(b_words) + len(mid)
        hits = [i for blk in blocks for i in range(blk.a, blk.a + blk.size) if i < lo or i >= hi]
        return hits

    hits = matched_context(before, after)
    if len(hits) < 2:                      # כתב רק את המקום עצמו, בלי ההקשר
        return " ".join(truth_words), []
    # מקצרים את ההקשר למה שהמשתמש באמת כתב (מהמילה המוקדמת שזוהתה ועד המאוחרת)
    first, last = min(hits), max(hits)
    if first < len(before):
        before = before[first:]
    else:
        before = []
    after_start = len(ref.get("before", "").split()) + len(mid)     # איפה מתחילות המילים שאחרי, בשורה המקורית
    after = after[:last - after_start + 1] if last >= after_start else []
    ref_words = before + mid + after
    matcher = difflib.SequenceMatcher(None, [norm(w) for w in ref_words], tn, autojunk=False)
    b0, b1 = len(before), len(before) + len(mid)
    start = end = None
    fixes = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            if start is None and i1 <= b0 <= i2:
                start = j1 + (b0 - i1)
            if end is None and i1 <= b1 <= i2 and (i1 < b1 or start is not None):
                end = j1 + (b1 - i1)
        else:
            if start is None and i1 <= b0 <= i2:
                start = j1
            if i1 <= b1 <= i2:
                end = j2
            at_edge = i1 == i2 and i1 in (b0, b1)       # תוספת בדיוק בקצה המקום — שייכת למקום
            if (i2 <= b0 or i1 >= b1) and not at_edge:
                fixes.append(f"{' '.join(ref_words[i1:i2]) or '∅'} ← {' '.join(truth_words[j1:j2]) or '∅'}")
    start = 0 if start is None else start
    end = len(truth_words) if end is None else max(end, start)
    return " ".join(truth_words[start:end]), fixes


def print_marks(decisions: dict, norm) -> None:
    """מילים שהמשתמש סימן בלחיצה (אחת או כמה יחד): מה שחוזר כמה פעמים — מועמד לרשימת טעויות חוזרות."""
    from collections import Counter
    marks = decisions.get("word_marks", []) if isinstance(decisions, dict) else []
    if not marks:
        return
    pairs = Counter((" ".join(norm(w) for w in m["word"].split()), m.get("fix") or "✗ (שגויה, בלי תיקון)") for m in marks)
    print()
    print(f"מילים שסימנת ({len(marks)}) — מסודרות לפי כמה פעמים חזרו:")
    for (word, fix), count in pairs.most_common():
        print(f"  {count}× {word} ← {fix}" + ("   ← טעות חוזרת" if count >= 2 else ""))


def score(folder: str, decisions_path: str) -> None:
    data = json.load(io.open(os.path.join(folder, "השוואה.json"), encoding="utf-8"))
    decisions = json.load(io.open(decisions_path, encoding="utf-8"))
    chosen = decisions.get("decisions", decisions)
    spots = {str(s["id"]): s for s in data["spots"]}
    refs = decisions.get("refs", {}) if isinstance(decisions, dict) else {}
    decided, context_fixes = [], []
    meta = decisions.get("meta", {}) if isinstance(decisions, dict) else {}
    bulk = set((meta.get("bulk") or {}).keys())
    for k, v in chosen.items():
        if k not in spots or v is None or v == "unclear" or k in bulk:   # מרוכז = לא נשמע, לא נספר
            continue
        if k in refs and not any(var["text"] == v for var in spots[k]["variants"]):
            v, fixes = split_custom(v, refs[k])
            context_fixes += [f"מקום {int(k) + 1}: {f}" for f in fixes]
        decided.append((spots[k], v))
    if not decided:
        print("אין החלטות")
        print_marks(decisions, norm)
        return
    ref_words = 0
    errors = {name: 0 for name in data["names"]}
    wins = {name: 0 for name in data["names"]}
    for spot, truth in decided:
        truth_words = [norm(w) for w in str(truth).split()]
        ref_words += len(truth_words)
        for variant in spot["variants"]:
            mine = [norm(w) for w in variant["text"].split()]
            dist = edit_distance(mine, truth_words)
            for name in variant["who"]:
                errors[name] += dist
                wins[name] += dist == 0
    share = len(decided) / len(data["spots"])
    agreed = data["total_words"] - data["words_in_spots"]
    # הערכה לשיעור כולו: המילים המוסכמות + המקומות שהוכרעו, מוכפלים לפי החלק שנבדק
    est_ref = agreed + ref_words / share
    # טעויות משותפות שהמשתמש מצא בהקשר: אותה מילה שגויה אצל כל הנוסחים. הן אינן משנות את הדירוג,
    # אבל מורידות את הדיוק המוחלט של כולם במידה שווה. נספרות פעם אחת כל אחת (אותו תיקון יכול
    # להופיע בשני מקומות שכנים), ואינן מוכפלות לפי המדגם — כי נמצאו אגב, לא נבדקו בשיטתיות.
    unique_fixes = sorted({fix.split(": ", 1)[1] for fix in context_fixes})
    shared = 0
    for fix in unique_fixes:
        left, _, right = fix.partition(" ← ")
        side = lambda t: [] if t == "∅" else [norm(w) for w in t.split()]
        shared += edit_distance(side(left), side(right))
    print(f"הוכרעו {len(decided)} מתוך {len(data['spots'])} מקומות ({share:.0%}). מילים מוסכמות: {agreed:,}")
    print(f"{'נוסח':<14} {'צדק במקומות':>12} {'שגיאות':>8} {'דיוק משוער':>12} {'כולל טעויות משותפות':>20}")
    for name in sorted(data["names"], key=lambda n: errors[n]):
        est_errors = errors[name] / share
        print(f"{name:<14} {wins[name]:>12} {errors[name]:>8} {100 * (1 - est_errors / est_ref):>11.2f}% "
              f"{100 * (1 - (est_errors + shared) / est_ref):>19.2f}%")
    print_marks(decisions, norm)
    if bulk:
        print()
        print(f"הכרעות מרוכזות שלא נספרו (לא נשמעו): {len(bulk)}")
    kinds = meta.get("errtype") or {}
    if kinds:
        from collections import Counter
        labels = {"asr-word": "שגיאת זיהוי", "torah-term": "מונח תורני", "aramaic": "ארמית", "name": "שם תנא/אמורא",
                  "punctuation": "פיסוק", "segmentation": "חלוקה", "editorial": "עריכת ניסוח", "other": "אחר"}
        print()
        print("סוגי השגיאות שסימנת:", ", ".join(f"{labels.get(k, k)} {n}" for k, n in Counter(kinds.values()).most_common()))
    if unique_fixes:
        print()
        print(f"טעויות משותפות שנמצאו בהקשר ({len(unique_fixes)}, {shared} מילים) — כל הנוסחים כתבו אותה מילה שגויה.")
        print("הן נספרות לכולם במידה שווה בעמודה האחרונה, ולכן אינן משנות את הדירוג. לפחות — נמצאו אגב:")
        for fix in unique_fixes:
            print("  " + fix)


PAGE_FILE = os.path.join(HERE, "scripts", "listen_compare_page.html")  # תבנית הדף, עם ארבע התצוגות


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir")
    parser.add_argument("--rerender", action="store_true", help="לרענן את הדף מהנתונים הקיימים אחרי שינוי בתבנית (בלי --dir: כל הדפים)")
    parser.add_argument("--backup-tag", help="עם --rerender: לשמור עותק של הדף הקודם בשם עם התווית הזאת")
    parser.add_argument("--closed", action="store_true", help="להציג אילו דקות נסגרו כבדוקות בשיעור (עם --dir)")
    parser.add_argument("--main", default="מאומן-שני", help="הנוסח שהדף מציג כבסיס (חייבים לו זמנים)")
    parser.add_argument("--audio", default="audio.mp3", help="קובץ השמע, יחסית לתיקייה")
    parser.add_argument("--until", type=float, default=1e9, help="רק מילים שמתחילות לפני השנייה הזאת")
    parser.add_argument("--score", help="קובץ ההחלטות שהדף שמר")
    args = parser.parse_args()
    if args.rerender:
        root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "benchmark_private")
        pages = [rerender(args.dir, args.backup_tag)] if args.dir else rerender_all(root, args.backup_tag)
        pages = [p for p in pages if p]
        print(f"רועננו {len(pages)} דפים" + ("" if pages else " (אין שינוי)"))
        for page in pages:
            print("  " + page)
        return 0
    if not args.dir:
        parser.error("חסר --dir")
    if args.closed:
        ranges = closed_ranges(args.dir)
        print(f"קטעים סגורים: {len(ranges)}")
        for c in ranges:
            print(f"  דקות {c['from']}–{c['to']}: " + ("סגור" if c["ok"] else f"נפתח מחדש ({c['missing']} מקומות בלי הכרעה)") + f" · {c['spots']} מקומות")
        return 0
    if args.score:
        score(args.dir, args.score)
        return 0
    page = build(args.dir, args.main, args.audio, args.until)
    data = json.load(io.open(os.path.join(args.dir, "השוואה.json"), encoding="utf-8"))
    print(f"נבנה: {page}")
    print(f"נוסחים: {', '.join(data['names'])} | מילים: {data['total_words']:,} | "
          f"מקומות לבדיקה: {len(data['spots'])} ({data['words_in_spots']:,} מילים)")
    for pair, value in sorted(data["pairwise"].items(), key=lambda kv: -kv[1]):
        print(f"  {pair.replace('|', ' מול ')}: {value}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
