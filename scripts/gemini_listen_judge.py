# -*- coding: utf-8 -*-
"""ניסוי "גמיני שומע" (08.12.2026): האם גמיני שמקבל את קטע השמע עצמו מכריע במקומות מחלוקת טוב יותר
מבחירת הרוב ומהנוסח שקלוד בחר? נולד מההתייעצות עם לאבבל ("חברותא"); ההשערה נרשמה ביומן הלקחים לפני ההרצה.

האמת: ההכרעות האנושיות בשמיעה בשיעור הרב זילברמן (benchmark_private/zilberman, החלטות-שמורות.json) —
רק הכרעות ששמעו (לא "מרוכז", לא "לא קשור", לא "לא ברור"), ואותם כללי ספירה כמו בטבלת "איזה מנוע צדק".

לכל מקום: קטע שמע (מ-1.5 שניות לפני ועד 1.5 אחרי, עד 12 שניות), ההקשר לפני ואחרי, והנוסחים השונים —
בסדר מעורבב לפי מספר המקום, ובלי שמות מנועים, כדי שגמיני לא יוכל "ללכת עם הרוב". הנחיה: "בחירה מאולצת
עם מפלט" — לבחור מספר נוסח, או לכתוב מה שנשמע אם אף נוסח לא נכון. 10 מקומות בבקשה; מאגר המפתחות
(scripts/lab/gemini_keys.py) עובר למפתח הבא כשהמכסה נגמרת. כל מנה נשמרת — הרצה חוזרת ממשיכה.

שלושה מדדים מול ההכרעה האנושית: גמיני שומע; בחירת הרוב (הנוסח שהכי הרבה מנועים כתבו); הנוסח של התיקון
בקלוד (מאומן-ועוד-פייבל). ועוד: נזק — במקומות שבהם התיקון בקלוד צדק, כמה פעמים גמיני בחר אחרת.

    python scripts/gemini_listen_judge.py
"""
from __future__ import annotations

import base64
import io
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts", "lab"))
import gemini_keys  # noqa: E402
from scoreboard import decided_mid, key_of  # noqa: E402

FOLDER = os.path.join(HERE, "benchmark_private", "zilberman")
OUT = os.path.join(FOLDER, "גמיני-שומע")
MODEL = "gemini-3-flash-preview"
CLAUDE = "מאומן-ועוד-פייבל"
PER_REQUEST = 10
PAD = 1.5
MAX_CLIP = 12.0

PROMPT = """אתה שומע מומחה לשיעורי תורה בעברית ובארמית (הגייה ישראלית ואשכנזית).
תקבל כמה קטעי שמע קצרים, ממוספרים. לכל קטע: ההקשר שלפני המקום ושאחריו (בכתב), ומספר נוסחים אפשריים
למילים שנאמרו במקום עצמו, בין ההקשר שלפני להקשר שאחרי.

המשימה: להקשיב לכל קטע ולהכריע מה נאמר בפועל במקום הזה.
- אם אחד הנוסחים תואם בדיוק את מה שנשמע - ענה במספר שלו.
- אם אף נוסח לא תואם, ואתה שומע בבירור משהו אחר - כתוב את המילים ששמעת (רק המקום עצמו, בלי ההקשר).
- הכרע לפי מה שנשמע, לא לפי מה שנשמע לך הגיוני יותר או נפוץ יותר. כתיב (שח / ש"ך) אינו הבדל - בחר לפי הצליל.
ענה רק במערך JSON, איבר לכל קטע, בסדר הקטעים:
[{"n": 1, "pick": 2}, {"n": 2, "other": "המילים ששמעת"}, ...]"""


def spots():
    with io.open(os.path.join(FOLDER, "השוואה.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    with io.open(os.path.join(FOLDER, "החלטות-שמורות.json"), encoding="utf-8") as fh:
        st = json.load(fh)
    meta = st.get("meta") or {}
    bulk, mism = meta.get("bulk") or {}, meta.get("mismatch") or {}
    out = []
    for s in data["spots"]:
        sid = str(s["id"])
        if sid in bulk or sid in mism:
            continue
        mid = decided_mid(s, st["decisions"].get(sid), (st.get("refs") or {}).get(sid))
        if mid is None:
            continue
        opts = [v["text"] for v in s["variants"]]
        random.Random(s["id"]).shuffle(opts)                      # סדר קבוע לכל מקום, בלי קשר לרוב
        majority = max(s["variants"], key=lambda v: len(v["who"]))["text"]
        claude = next((v["text"] for v in s["variants"] if CLAUDE in v["who"]), None)
        out.append({"id": s["id"], "start": s["start"], "end": s["end"], "before": s.get("before", ""),
                    "after": s.get("after", ""), "options": opts, "truth": key_of(mid), "majority": majority,
                    "claude": claude})
    return data["audio"], out


def clip_b64(audio: str, start: float, end: float) -> str:
    a = max(0.0, start - PAD)
    dur = min(MAX_CLIP, end + PAD - a)
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "c.mp3")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a:.2f}", "-t", f"{dur:.2f}", "-i", audio,
                        "-ac", "1", "-ar", "16000", "-b:a", "48k", p], check=True, timeout=60)
        return base64.b64encode(open(p, "rb").read()).decode()


def ask(key: str, parts: list) -> str:
    import requests
    body = {"contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": 4096, "responseMimeType": "application/json",
                                 "thinkingConfig": {"thinkingLevel": "low"}}}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    for attempt in range(8):
        r = requests.post(url, headers={"x-goog-api-key": key}, json=body, timeout=300)
        wait = gemini_keys.rate_limit_wait(r.status_code, r.text)
        if wait is not None:                       # רק הגבלת קצב לדקה — מחכים, לא מוותרים על המפתח
            time.sleep(wait)
            continue
        if gemini_keys.is_quota_error(r.status_code, r.text):
            raise gemini_keys.QuotaHit("מכסה")
        if r.status_code == 400 and "thinking" in r.text.lower() and "thinkingConfig" in body["generationConfig"]:
            del body["generationConfig"]["thinkingConfig"]
            continue
        if r.status_code >= 500:
            time.sleep(10 * (attempt + 1))
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"שגיאה {r.status_code}: {r.text[:300]}")
        cand = (r.json().get("candidates") or [{}])[0]
        text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts") or [] if not p.get("thought"))
        if text.strip():
            return text
        time.sleep(5)
    raise RuntimeError("תשובה ריקה")


def wilson(k, n):
    if not n:
        return (None, None)
    z, p = 1.96, k / n
    mid = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return round(100 * (mid - half), 1), round(100 * (mid + half), 1)


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    audio_name, items = spots()
    audio = os.path.join(FOLDER, audio_name)
    os.makedirs(OUT, exist_ok=True)
    print(f"{len(items)} מקומות שהוכרעו בשמיעה, {math.ceil(len(items) / PER_REQUEST)} בקשות")
    for b in range(0, len(items), PER_REQUEST):
        path = os.path.join(OUT, f"מנה-{b // PER_REQUEST:02d}.json")
        if os.path.isfile(path):
            continue
        batch = items[b:b + PER_REQUEST]
        parts = [{"text": PROMPT}]
        for n, it in enumerate(batch, 1):
            parts.append({"text": f"\n--- קטע {n} ---\nלפני: {it['before']}\nאחרי: {it['after']}\nנוסחים:\n"
                                  + "\n".join(f"{i}. {o}" for i, o in enumerate(it["options"], 1))})
            parts.append({"inline_data": {"mime_type": "audio/mp3", "data": clip_b64(audio, it["start"], it["end"])}})
        try:
            raw = gemini_keys.call(lambda k: ask(k, parts), on_switch=lambda t: print(f"  המכסה של {t} נגמרה — עובר למפתח הבא"))
        except gemini_keys.AllKeysExhausted as e:
            print(str(e))
            return 3
        with io.open(path, "w", encoding="utf-8") as fh:
            json.dump({"ids": [it["id"] for it in batch], "raw": raw}, fh, ensure_ascii=False, indent=1)
        print(f"  מנה {b // PER_REQUEST + 1}: נשמרה")
    return report(items)


def report(items) -> int:
    answers = {}
    for name in sorted(os.listdir(OUT)):
        if not name.startswith("מנה-"):
            continue
        d = json.load(io.open(os.path.join(OUT, name), encoding="utf-8"))
        try:
            arr = json.loads(d["raw"])
        except ValueError:
            arr = []
        for n, sid in enumerate(d["ids"], 1):
            a = next((x for x in arr if isinstance(x, dict) and x.get("n") == n), None)
            answers[sid] = a
    by_id = {it["id"]: it for it in items}
    S = {"n": 0, "gem": 0, "maj": 0, "claude": 0, "claude_n": 0, "gem_other": 0, "gem_other_right": 0,
         "claude_right": 0, "damage": 0, "claude_wrong": 0, "repair": 0, "no_answer": 0}
    for sid, a in answers.items():
        it = by_id.get(sid)
        if not it:
            continue
        S["n"] += 1
        if not a:
            S["no_answer"] += 1
            g = None
        elif a.get("pick") is not None and 1 <= int(a["pick"]) <= len(it["options"]):
            g = it["options"][int(a["pick"]) - 1]
        else:
            g = a.get("other") or ""
            S["gem_other"] += 1
            S["gem_other_right"] += key_of(g) == it["truth"]
        gr = g is not None and key_of(g) == it["truth"]
        S["gem"] += gr
        S["maj"] += key_of(it["majority"]) == it["truth"]
        if it["claude"] is not None:
            S["claude_n"] += 1
            cr = key_of(it["claude"]) == it["truth"]
            S["claude"] += cr
            if cr:
                S["claude_right"] += 1
                S["damage"] += not gr
            else:
                S["claude_wrong"] += 1
                S["repair"] += gr
    n = S["n"]
    lines = [f"מקומות שנבדקו: {n} (בלי תשובה: {S['no_answer']})",
             f"גמיני שומע: {S['gem']}/{n} = {100 * S['gem'] / n:.1f}% {wilson(S['gem'], n)}",
             f"בחירת הרוב: {S['maj']}/{n} = {100 * S['maj'] / n:.1f}% {wilson(S['maj'], n)}",
             f"התיקון בקלוד: {S['claude']}/{S['claude_n']} = {100 * S['claude'] / max(S['claude_n'], 1):.1f}% {wilson(S['claude'], S['claude_n'])}",
             f"במקומות שקלוד צדק ({S['claude_right']}): גמיני קלקל {S['damage']}",
             f"במקומות שקלוד טעה ({S['claude_wrong']}): גמיני תיקן {S['repair']}",
             f"גמיני כתב מילה משלו: {S['gem_other']} פעמים, מהן נכון {S['gem_other_right']}"]
    text = "\n".join(lines)
    io.open(os.path.join(OUT, "תוצאה.txt"), "w", encoding="utf-8").write(text + "\n" + json.dumps(S, ensure_ascii=False))
    print(text)
    return 0


# ---------------------------------------------------------------- ביקורת 09.12.2026: מקום אחד בכל בקשה
# אחרי 08.12 (10 מקומות בבקשה, קטע עד 12 שניות: גמיני 40% מול קלוד 62%) — האם הבעיה היא הצפיפות?
# הצעת לאבבל בחברותא: קטע קצר (כ-3 שניות), בחירה סגורה, בקשה לכל מקום. 20 מקומות בהגרלה קבועה מתוך
# אותם 110 — בלי קשר למי צדק — ולכן גם מקומות שקלוד צדק בהם (בדיקת נזק) וגם כאלה שטעה (בדיקת תועלת).
# ההשוואה מזווגת: אותם מקומות, אותו מודל, ההבדל רק באופן השאלה.
SINGLE_OUT = os.path.join(FOLDER, "גמיני-שומע-בודד")
SINGLE_N = 20
SINGLE_PAD = 1.0
SINGLE_SEED = 9122026

SINGLE_PROMPT = """אתה שומע מומחה לשיעורי תורה בעברית ובארמית (הגייה ישראלית ואשכנזית).
תקבל קטע שמע קצר אחד. במרכז הקטע נאמרו המילים שבין ההקשר שלפני להקשר שאחרי.
הכרע מה נאמר שם, לפי הצליל בלבד, לא לפי מה שנשמע הגיוני או נפוץ. כתיב (שח / ש"ך) אינו הבדל.
ענה רק ב-JSON: {"pick": מספר הנוסח} — או, רק אם אף נוסח לא תואם ואתה שומע בבירור משהו אחר:
{"other": "המילים ששמעת"}"""


def batched_answers():
    """התשובות של 08.12 (10 מקומות בבקשה), לפי מספר המקום."""
    out = {}
    for name in sorted(os.listdir(OUT)) if os.path.isdir(OUT) else []:
        if name.startswith("מנה-"):
            d = json.load(io.open(os.path.join(OUT, name), encoding="utf-8"))
            try:
                arr = json.loads(d["raw"])
            except ValueError:
                arr = []
            for n, sid in enumerate(d["ids"], 1):
                out[sid] = next((x for x in arr if isinstance(x, dict) and x.get("n") == n), None)
    return out


def single_items(items):
    # רק מקומות שנשאלו גם ב-08.12, כדי שההשוואה המזווגת תהיה הוגנת
    asked = batched_answers()
    pool = sorted((it for it in items if it["id"] in asked), key=lambda it: it["id"])
    return random.Random(SINGLE_SEED).sample(pool, SINGLE_N)


def single_main() -> int:
    global PAD
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    audio_name, items = spots()
    audio = os.path.join(FOLDER, audio_name)
    chosen = single_items(items)
    os.makedirs(SINGLE_OUT, exist_ok=True)
    print(f"{len(chosen)} מקומות, בקשה לכל מקום")
    PAD = SINGLE_PAD
    for it in chosen:
        path = os.path.join(SINGLE_OUT, f"מקום-{it['id']}.json")
        if os.path.isfile(path):
            continue
        parts = [{"text": SINGLE_PROMPT},
                 {"text": f"לפני: {it['before']}\nאחרי: {it['after']}\nנוסחים:\n"
                          + "\n".join(f"{i}. {o}" for i, o in enumerate(it["options"], 1))},
                 {"inline_data": {"mime_type": "audio/mp3", "data": clip_b64(audio, it["start"], it["end"])}}]
        try:
            raw = gemini_keys.call(lambda k: ask(k, parts), on_switch=lambda t: print(f"  המכסה של {t} נגמרה — עובר למפתח הבא"))
        except gemini_keys.AllKeysExhausted as e:
            print(str(e))
            return 3
        with io.open(path, "w", encoding="utf-8") as fh:
            json.dump({"id": it["id"], "raw": raw}, fh, ensure_ascii=False, indent=1)
        print(f"  מקום {it['id']}: נשמר")
    return single_report(items)


def _picked(it, a):
    if not isinstance(a, dict):
        return None
    if a.get("pick") is not None and str(a["pick"]).isdigit() and 1 <= int(a["pick"]) <= len(it["options"]):
        return it["options"][int(a["pick"]) - 1]
    return a.get("other") or ""


def single_report(items) -> int:
    by_id = {it["id"]: it for it in items}
    batched = batched_answers()
    rows = []
    for name in sorted(os.listdir(SINGLE_OUT)) if os.path.isdir(SINGLE_OUT) else []:
        if not name.startswith("מקום-"):
            continue
        d = json.load(io.open(os.path.join(SINGLE_OUT, name), encoding="utf-8"))
        it = by_id.get(d["id"])
        if not it:
            continue
        try:
            a = json.loads(d["raw"])
            a = a[0] if isinstance(a, list) and a else a
        except ValueError:
            a = None
        g1 = _picked(it, a)
        gb = _picked(it, batched.get(d["id"]))
        rows.append({"single": g1 is not None and key_of(g1) == it["truth"],
                     "batched": gb is not None and key_of(gb) == it["truth"],
                     "claude": it["claude"] is not None and key_of(it["claude"]) == it["truth"]})
    n = len(rows)
    if not n:
        print("אין עדיין תשובות")
        return 1
    s, b, c = (sum(r[k] for r in rows) for k in ("single", "batched", "claude"))
    dmg = sum(r["claude"] and not r["single"] for r in rows)
    rep = sum((not r["claude"]) and r["single"] for r in rows)
    up = sum(r["single"] and not r["batched"] for r in rows)
    down = sum(r["batched"] and not r["single"] for r in rows)
    lines = [f"מקומות: {n} (בהגרלה קבועה מתוך {len(batched)} שנשאלו ב-08.12)",
             f"גמיני, מקום אחד בבקשה: {s}/{n} = {100 * s / n:.0f}% {wilson(s, n)}",
             f"גמיני, 10 בבקשה (08.12), אותם מקומות: {b}/{n} = {100 * b / n:.0f}% {wilson(b, n)}",
             f"התיקון בקלוד, אותם מקומות: {c}/{n} = {100 * c / n:.0f}% {wilson(c, n)}",
             f"בודד מול מנות: צדק רק בבודד {up}, צדק רק במנות {down}",
             f"מול קלוד: קלקל {dmg} מתוך {c} שקלוד צדק, תיקן {rep} מתוך {n - c} שקלוד טעה"]
    text = "\n".join(lines)
    io.open(os.path.join(SINGLE_OUT, "תוצאה.txt"), "w", encoding="utf-8").write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    if "--single-report" in sys.argv:
        sys.exit(single_report(spots()[1]))
    if "--single" in sys.argv:
        sys.exit(single_main())
    sys.exit(report(spots()[1]) if "--report" in sys.argv else main())
