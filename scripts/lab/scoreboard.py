# -*- coding: utf-8 -*-
"""טבלת "איזה מנוע צדק" — על פני כל השיעורים, לפי רב (08.12.2026).

הרעיון הועתק מהאתר השני (Yeshiva Voice Scribe): בכל מקום חלוק שהוכרע בשמיעה, סופרים איזה נוסח צדק.
בדף השמיעה כבר יש ספירה כזאת לשיעור אחד (כפתור "סיכום"); כאן היא מצטברת על פני כל דפי השמיעה,
ומחולקת לפי רב — כדי לראות אחרי כמה שיעורים איזה מנוע הכי טוב לכל רב.

נוסף על "כמה פעמים צדק" נספר גם "צדק לבד": מקומות שבהם רק הנוסח הזה צדק וכל האחרים טעו.
זה המספר שקובע אם כדאי להחזיק מנוע כעד בתיקון — מנוע שתמיד צודק יחד עם אחרים לא מוסיף מידע.

כללי הספירה — אותם כללים כמו בכפתור "סיכום" שבדף השמיעה (scripts/listen_compare_page.html, summary):
  * נספרות רק הכרעות ששמעת: לא "מרוכז" (בלי שמיעה), לא "המילים לא קשורות להקלטה", לא "לא שומעים ברור";
  * תיקון שנכתב עם ההקשר — מורידים את מילות ההקשר; אם שינית גם את ההקשר, המקום לא נספר;
  * השוואה אחרי נרמול: בלי ניקוד, בלי פיסוק ובלי גרשיים.
זה אחוז המקומות החלוקים שבהם הנוסח צדק — לא אחוז הדיוק בכל הטקסט.

קריאה בלבד: לא כותב שום קובץ.
"""
from __future__ import annotations

import glob
import io
import json
import math
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(os.path.dirname(os.path.dirname(HERE)), "benchmark_private")
DATA_FILE = "השוואה.json"
STATE_FILE = "החלטות-שמורות.json"
SKIP_PREFIXES = ("ui-test",)               # דפי ניסוי של הממשק, לא שיעורים אמיתיים

# שם הרב לפי שם התיקייה. אפשר לקבוע במפורש בשדה "rabbi" בקובץ ההשוואה של התיקייה.
RABBIS = [("zilberman", "הרב זילברמן"), ("dahan", "הרב דהן"), ("segal", "הרב סגל"), ("kamin", "הרב קמין"),
          ("weingort", "הרב וינגורט"), ("israelcohen", "הרב ישראל כהן"), ("shapira", "הרב שפירא")]
UNKNOWN = "רב לא ידוע"

_STRIP = re.compile(r"[֑-ׇ\"'״׳.,:;?!()\[\]\-–—]")


def key_of(text: str | None) -> str:
    return re.sub(r"\s+", " ", _STRIP.sub("", text or "")).strip()


def decided_mid(spot: dict, value, ref: dict | None):
    """מה שהוכרע למקום עצמו, בלי ההקשר (כמו decidedMid בדף השמיעה). None = לא נספר."""
    if value is None or value == "unclear":
        return None
    if any(v.get("text") == value for v in spot.get("variants", [])):
        return value
    if not ref:
        return value
    typed = re.sub(r"([?.!,:;])(?=[א-ת])", r"\1 ", value).split()
    before, after = (ref.get("before") or "").split(), (ref.get("after") or "").split()
    if len(typed) < len(before) + len(after):
        return None
    if not all(key_of(typed[i]) == key_of(w) for i, w in enumerate(before)):
        return None
    if not all(key_of(typed[len(typed) - len(after) + i]) == key_of(w) for i, w in enumerate(after)):
        return None
    return " ".join(typed[len(before):len(typed) - len(after)])


def rabbi_of(folder: str, data: dict) -> str:
    if data.get("rabbi"):
        return str(data["rabbi"])
    low = os.path.basename(folder).lower()
    for token, name in RABBIS:
        if token in low:
            return name
    return UNKNOWN


def wilson(right: int, n: int) -> tuple[float | None, float | None]:
    """רווח סמך של 95% לאחוז (שיטת וילסון) — כדי שלא נסיק מסקנה מעשרה מקומות."""
    if not n:
        return None, None
    z, p = 1.96, right / n
    mid = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return round(100 * max(0.0, mid - half), 1), round(100 * min(1.0, mid + half), 1)


def lesson_tally(folder: str) -> dict | None:
    """ספירה לשיעור אחד: לכל מקום שהוכרע בשמיעה — מי צדק, ומי צדק לבד."""
    data_path, state_path = os.path.join(folder, DATA_FILE), os.path.join(folder, STATE_FILE)
    if not os.path.isfile(data_path):
        return None
    with io.open(data_path, encoding="utf-8") as fh:
        data = json.load(fh)
    state = {}
    if os.path.isfile(state_path):
        with io.open(state_path, encoding="utf-8") as fh:
            state = json.load(fh)
    names = list(data.get("names") or [])
    decisions, refs = state.get("decisions") or {}, state.get("refs") or {}
    meta = state.get("meta") or {}
    bulk, mismatch = meta.get("bulk") or {}, meta.get("mismatch") or {}
    per = {n: {"right": 0, "alone": 0, "seen": 0} for n in names}
    decided = skipped = 0
    spots_out = []
    for spot in data.get("spots") or []:
        sid = str(spot.get("id"))
        if sid in bulk or sid in mismatch:
            continue
        mid = decided_mid(spot, decisions.get(sid), refs.get(sid))
        if mid is None:
            if decisions.get(sid) not in (None, "unclear"):
                skipped += 1
            continue
        decided += 1
        truth = key_of(mid)
        right_names = []
        for n in names:
            variant = next((v for v in spot.get("variants", []) if n in (v.get("who") or [])), None)
            if variant is None:
                continue
            per[n]["seen"] += 1
            if key_of(variant.get("text")) == truth:
                per[n]["right"] += 1
                right_names.append(n)
        if len(right_names) == 1:
            per[right_names[0]]["alone"] += 1
        spots_out.append(sid)
    audio = data.get("audio") or ""
    audio_path = os.path.join(folder, audio)
    size = os.path.getsize(audio_path) if audio and os.path.isfile(audio_path) else None
    rel = os.path.relpath(folder, ROOT).replace("\\", "/")
    return {"folder": os.path.basename(folder), "path": rel, "rabbi": rabbi_of(folder, data),
            "recording": f"{audio}|{size}" if size else rel, "spots": len(data.get("spots") or []),
            "decided": decided, "skipped": skipped, "names": names, "per": per,
            "url": "/listen/" + os.path.basename(folder) + "/", "saved_at": state.get("saved_at")}


def _rows(per: dict, decided_by: dict) -> list[dict]:
    rows = []
    for name, c in per.items():
        n = decided_by.get(name, c["seen"])
        lo, hi = wilson(c["right"], n)
        rows.append({"name": name, "right": c["right"], "alone": c["alone"], "of": n,
                     "percent": round(100 * c["right"] / n, 1) if n else None, "low": lo, "high": hi})
    rows.sort(key=lambda r: (-(r["percent"] or -1), -r["alone"], r["name"]))
    return rows


def _merge(lessons: list[dict]) -> dict:
    """צירוף כמה שיעורים. אותה הקלטה שיש לה כמה דפי שמיעה (למשל זילברמן ו-zilberman-0612) נספרת פעם אחת
    לכל מנוע: מהדף שבו המנוע מופיע והוכרעו בו הכי הרבה מקומות."""
    best: dict = {}
    for les in lessons:
        for name in les["names"]:
            key = (les["recording"], name)
            if key not in best or les["per"][name]["seen"] > best[key]["per"][name]["seen"]:
                best[key] = les
    per: dict = {}
    for (rec, name), les in best.items():
        c = les["per"][name]
        tot = per.setdefault(name, {"right": 0, "alone": 0, "seen": 0})
        for k in ("right", "alone", "seen"):
            tot[k] += c[k]
    recs = {}
    for les in lessons:
        recs[les["recording"]] = max(recs.get(les["recording"], 0), les["decided"])
    return {"per": per, "decided": sum(recs.values()), "recordings": len(recs)}


def scoreboard() -> dict:
    folders = [p for p in glob.glob(os.path.join(ROOT, "*")) + glob.glob(os.path.join(ROOT, "reviews", "*"))
               if os.path.isdir(p) and not os.path.basename(p).startswith(SKIP_PREFIXES)]
    lessons = [t for t in (lesson_tally(f) for f in sorted(folders)) if t]
    out_lessons = [{k: v for k, v in les.items() if k not in ("per", "names")} | {"engines": _rows(les["per"], {})}
                   for les in lessons]
    out_lessons.sort(key=lambda r: (-r["decided"], r["folder"]))
    with_decisions = [les for les in lessons if les["decided"]]
    by_rabbi = {}
    for les in with_decisions:
        by_rabbi.setdefault(les["rabbi"], []).append(les)
    rabbis = []
    for rabbi, group in by_rabbi.items():
        m = _merge(group)
        rabbis.append({"rabbi": rabbi, "lessons": m["recordings"], "decided": m["decided"],
                       "engines": _rows(m["per"], {})})
    rabbis.sort(key=lambda r: -r["decided"])
    m = _merge(with_decisions)
    return {"lessons": out_lessons, "rabbis": rabbis,
            "overall": {"lessons": m["recordings"], "decided": m["decided"], "engines": _rows(m["per"], {})}}


if __name__ == "__main__":
    import sys
    out = json.dumps(scoreboard(), ensure_ascii=False, indent=1)
    if len(sys.argv) > 1:
        with io.open(sys.argv[1], "w", encoding="utf-8") as fh:
            fh.write(out)
    else:
        sys.stdout.buffer.write(out.encode("utf-8"))
