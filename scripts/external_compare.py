# -*- coding: utf-8 -*-
"""השוואת תמלול חיצוני מול המנועים שלנו ומול השיא — באותו סרגל בדיוק (08.12.2026).

המשתמש מתמלל אחת מהקלטות המבחן בשירות אחר, ומדביק או מעלה את התוצאה. כאן:
1. הטקסט מנוקה מזמנים וממספרי שורות (טקסט, וורד, כתוביות, ג'ייסון);
2. נספר באותו כלי ספירה שבו נמדדו המנועים שלנו על אותה הקלטה — לא בסרגל חדש:
     11 השיעורים / 3 דקות גמרא   normalise + score_words        (lesson_benchmark.py)
     30 הקטעים (עברית רגילה)     normalise + count_correct      (yoob_check.py / server_transcribe_check.py)
     שיעור זילברמן               known_reference + score_known  (relisten_rerun.py --known-only)
     5 שיעורי הגמרא הנקיים       המקומות שהוכרעו בשמיעה, כמו summary() בדף השמיעה
3. המנועים שלנו על אותה הקלטה נספרים מחדש באותו כלי, מהטקסטים השמורים;
4. פסיקה מול השיא של כל הזמנים בהקלטה דרך record_judge (שיא חדש / בתוך הרעש / מתחת לשיא / מדידה ראשונה);
5. דוגמאות: איפה הם צדקו ואנחנו טעינו, ולהפך.

שמירה: benchmark_private/external-compare/<מבחן>/<הקלטה>/<זמן>-<שירות>.json, ורישום ביומן הלקחים
(כמו regression_check.py --lesson). --dry-run: בלי שמירה ובלי רישום (לבדיקות של הכלי עצמו בלבד).

    python scripts/external_compare.py --list
    python scripts/external_compare.py --set gemara-3min --item unseen_166834 --file out.srt --source "שם השירות"
"""
from __future__ import annotations

import argparse
import base64
import difflib
import glob
import io
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
import zipfile
from xml.etree import ElementTree

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
sys.path.insert(0, os.path.join(HERE, "server"))

import reference_corrections as rcorr  # noqa: E402
import regression_check as rc  # noqa: E402
from lesson_benchmark import score_words  # noqa: E402
from record_judge import (CORRECTION_TRACK, ENGINE_TRACK, FIRST, judge_one, noise_in_words,  # noqa: E402
                          record_holder, track_of)
from rapidfuzz.distance import Levenshtein  # noqa: E402

BP = os.path.join(HERE, "benchmark_private")
STORE = os.path.join(BP, "external-compare")
CONFIRM_DIR = os.path.join(BP, "prompt-lab", "confirm")   # הרצות אישור של מעבדת ההנחיות: <מבחן>__<הקלטה>/<הרצה>/
AUDIO_CACHE = os.path.join(STORE, "_audio")

# שמות של שירותים חיצוניים שכבר נמדדו ונשמרו לצד המנועים שלנו
EXTERNAL_NAME = re.compile(r"גוגל|גמיני|יוב|גרוק|מילאי|gemini|yoob|groq", re.IGNORECASE)
PORTAL_NAME = re.compile(r"פורטל")

PUBLIC_ARCHIVE = ("השיעורים האלה נלקחו מארכיון ציבורי של שיעורי דף יומי באינטרנט. שירות חיצוני (ומנועי "
                  "פורטל הדף היומי) יכול היה להתאמן עליהם, ולכן תוצאה גבוהה כאן אינה הוכחה. מסומן כברירת מחדל.")
SETS = {
    "daf-yomi": {
        "title": "11 השיעורים",
        "about": "11 שיעורי דף יומי מלאים, מול טקסט נכון שנבדק. אותו מבחן כמו ביומן המדידות של השיעורים.",
        "method": "יישור מילה מול מילה מול הטקסט הנכון, אחרי ניקוי ניקוד, פיסוק ואותיות סופיות "
                  "— אותו כלי ספירה כמו במדידת השיעורים.",
        "unit": "מילים", "overlap": True, "overlap_why": PUBLIC_ARCHIVE,
    },
    "gemara-3min": {
        "title": "גמרא, 3 דקות",
        "about": "6 קטעים של חצי דקה מאותו שיעור (3 דקות), מתוך 27 השיעורים שהמנוע לא ראה. ההקלטה להורדה היא "
                 "ששת הקטעים ברצף, עם הפסקה קצרה ביניהם.",
        "method": "יישור מילה מול מילה מול הטקסט הנכון — אותו כלי ספירה כמו במדידת 3 הדקות.",
        "unit": "מילים", "overlap": True,
        "overlap_why": PUBLIC_ARCHIVE + " הקטעים האלה הם מחלק האימון של מאגר הפורטל.",
    },
    "plain-30": {
        "title": "עברית רגילה · 30 קטעים",
        "about": "30 קטעים קצרים מאומתים של עברית יומיומית (593 מילים). אפשר לתמלל את כל השלושים כהקלטה אחת "
                 "(בהורדה הם מחוברים, עם שנייה של שקט ביניהם), או כל קטע בנפרד.",
        "method": "כל קטע נספר לבד מול הטקסט המאומת שלו, והמספרים מחוברים — אותו כלי ספירה כמו בבדיקות "
                  "הרגרסיה של העברית הרגילה. כשהטקסט לא מתחלק ל-30 שורות, נספר כטקסט רציף אחד — וכך נספרים אז גם המנועים שלנו.",
        "unit": "מילים", "overlap": True,
        "overlap_why": "הקטעים מגיעים ממאגר בדיקה ציבורי עם תמלול מאומת. שירות חיצוני יכול היה להתאמן עליהם.",
    },
    "zilberman": {
        "title": "שיעור זילברמן",
        "about": "שיעור הלכה של הרב זילברמן, 34 הדקות הראשונות. אין לו טקסט נכון מלא: נספרות רק מילים ידועות — "
                 "מילים שכל המנועים כתבו זהה, ומקומות שהוכרעו בשמיעה.",
        "method": "אותה ספירה כמו במדידת מנועי גוגל על השיעור הזה: שגיאות מול טקסט הייחוס, רק במילים "
                  "הידועות.",
        "unit": "מילים ידועות", "overlap": False,
        "overlap_why": "לא ידוע שהשיעור פורסם במאגר שמנועים מתאמנים עליו.",
    },
    "shapira": {
        "title": "שיעור רבי משה שפירא · חנוכה",
        "about": "שיעור של רבי משה שפירא לחנוכה, 22 דקות. אין לו טקסט נכון מלא: נספרות רק מילים ידועות — מילים "
                 "שכל המנועים כתבו זהה, ומקומות שהוכרעו בשמיעה. בדיוק כמו שיעור זילברמן.",
        "method": "אותה ספירה כמו בשיעור זילברמן: שגיאות מול טקסט הייחוס, רק במילים הידועות.",
        "unit": "מילים ידועות", "overlap": False,
        "overlap_why": "לא ידוע שהשיעור פורסם במאגר שמנועים מתאמנים עליו.",
    },
    "clean-gemara": {
        "title": "5 שיעורי גמרא נקיים",
        "about": "שיעורי גמרא שהועלו אחרי 03.12.2026, ולכן לא יכלו להיות באימון של אף מנוע. הציון לפי ההכרעות "
                 "בשמיעה בדף ההשוואה — רק במקומות שכבר הוכרעו.",
        "method": "כמו הסיכום בדף השמיעה: בכל מקום שהוכרע, האם הנוסח זהה להכרעה (בלי ניקוד ופיסוק). "
                  "הנוסח החיצוני מיושר לנוסח הראשי כדי למצוא מה הוא כתב באותו מקום.",
        "unit": "מקומות שהוכרעו", "overlap": False,
        "overlap_why": "הוקלטו והועלו אחרי שכל המנועים שנבדקו פורסמו.",
    },
}
CTX_SHOW = 12             # מילות הקשר לכל צד שנשלחות לכרטיס (הדף מציג כמה שהמשתמש בחר, עד 12)
MIN_DECISIONS = 30        # מתחת לזה מוצג "עדיין אין מספיק החלטות"


# ===================================================================== קריאת הקלט
TIME_LINE = re.compile(r"^\s*\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?\s*-->\s*\d{1,2}:\d{2}")
LEADING_STAMP = re.compile(r"^\s*[\[(]?\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?[\])]?\s*(?:[-–—:]\s*)?")
TAGS = re.compile(r"<[^>]{1,80}>|\{\\[^}]{0,40}\}")


def _subtitle_lines(text: str) -> list[str]:
    """כתוביות (srt / vtt): בלי מספרי שורות, שורות זמן, כותרת וקטעי הערה."""
    out, skip_block = [], False
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.strip()
        if not line:
            skip_block = False
            continue
        if skip_block:
            continue
        if line.startswith("WEBVTT") or line.startswith("Kind:") or line.startswith("Language:"):
            continue
        if line.startswith(("NOTE", "STYLE", "REGION")):
            skip_block = True
            continue
        if TIME_LINE.match(line) or re.fullmatch(r"\d+", line):
            continue
        line = TAGS.sub("", line).strip()
        if line:
            out.append(line)
    return out


def _docx_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        xml = z.read("word/document.xml")
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    root = ElementTree.fromstring(xml)
    paras = []
    for p in root.iter(ns + "p"):
        parts = []
        for node in p.iter():
            if node.tag == ns + "t" and node.text:
                parts.append(node.text)
            elif node.tag in (ns + "tab",):
                parts.append(" ")
            elif node.tag in (ns + "br", ns + "cr"):
                parts.append("\n")
        paras.append("".join(parts))
    return "\n".join(paras)


def _json_segments(obj) -> list[str] | None:
    """הפורמט שלנו (text), רשימת קטעים עם text, segments / clips / chunks, או רשימת מחרוזות."""
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, list):
        out = []
        for x in obj:
            if isinstance(x, str):
                out.append(x)
            elif isinstance(x, dict) and isinstance(x.get("text"), str):
                out.append(x["text"])
        return out if out else None
    if isinstance(obj, dict):
        for key in ("segments", "clips", "chunks", "results", "utterances"):
            if isinstance(obj.get(key), list):
                seg = _json_segments(obj[key])
                if seg:
                    return seg
        if isinstance(obj.get("text"), str):
            return [obj["text"]]
        if isinstance(obj.get("transcript"), str):
            return [obj["transcript"]]
    return None


def parse_input(data, filename: str | None = None) -> dict:
    """קלט חופשי → {"text": טקסט נקי, "segments": שורות/קטעים לפי הסדר, "format": תיאור בעברית}.

    data: מחרוזת (הדבקה) או בתים (קובץ). זמנים, מספרי שורות ותגיות מוסרים; התוכן עצמו לא משתנה.
    """
    ext = os.path.splitext(filename or "")[1].lower()
    if isinstance(data, bytes):
        if ext == ".docx" or data[:2] == b"PK":
            text = _docx_text(data)
            lines = [line.strip() for line in text.split("\n") if line.strip()]
            return {"text": "\n".join(lines), "segments": lines, "format": "מסמך וורד"}
        for enc in ("utf-8-sig", "utf-16", "cp1255"):
            try:
                data = data.decode(enc)
                break
            except UnicodeError:
                continue
        else:
            data = data.decode("utf-8", errors="replace")
    text = unicodedata.normalize("NFC", data.lstrip("﻿"))
    stripped = text.strip()
    if ext == ".json" or (not ext and stripped[:1] in "[{"):
        try:
            segs = _json_segments(json.loads(stripped))
        except ValueError:
            segs = None
        if segs is not None:
            segs = [s.strip() for s in segs if s and s.strip()]
            return {"text": "\n".join(segs), "segments": segs, "format": "ג'ייסון"}
        if ext == ".json":
            raise ValueError("קובץ הג'ייסון לא נקרא: צריך שדה text או רשימת קטעים עם text")
    if ext in (".srt", ".vtt") or "-->" in text:
        lines = _subtitle_lines(text)
        return {"text": "\n".join(lines), "segments": lines, "format": "כתוביות"}
    lines = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = LEADING_STAMP.sub("", raw).strip() if LEADING_STAMP.match(raw or "") and re.match(r"^\s*[\[(]?\d{1,2}:\d{2}", raw) else raw.strip()
        if line:
            lines.append(line)
    return {"text": "\n".join(lines), "segments": lines, "format": "טקסט"}


# ===================================================================== הקלטות ופריטים
def _json(path):
    return json.load(io.open(path, encoding="utf-8"))


def _plain_clips() -> list[dict]:
    return [_json(p) for p in sorted(glob.glob(os.path.join(rc.BENCH_DIR, "*.json")))]


def _clean_gemara_folders() -> list[str]:
    return sorted(os.path.basename(d) for d in glob.glob(os.path.join(BP, "clean-gemara-*"))
                  if os.path.exists(os.path.join(d, "השוואה.json")))


GEMARA_3MIN = ["unseen_166834", "unseen_264795", "unseen_132612"]
ZIL_OLD, ZIL_NEW = os.path.join(BP, "zilberman"), os.path.join(BP, "zilberman-0612")
ZIL_UNTIL = 2040.0
# שיעורים שהטקסט הנכון שלהם נבנה מהכרעות בשמיעה, בתיקייה אחת (12.12.2026: נוסף שיעור שפירא לחנוכה, בדיוק כמו זילברמן).
# folder — דף השמיעה שההכרעות שלו בונות את הסרגל; more — תיקיות נוספות עם נוסחים לספירה בלבד; until — רק מילים
# שמתחילות לפני השנייה הזאת; audio — ההקלטה בתוך folder; lab — תיקיית מעבדת ההנחיות (prompt-lab), אם יש.
# התיקיות נקראות רק דרך lesson_folder / lesson_more: בזילברמן הן ZIL_OLD ו-ZIL_NEW בשעת הקריאה, כי הבדיקות מפנות
# את ZIL_OLD לעותק זמני — וכך שום בדיקה לא כותבת לתיקייה האמיתית.
KNOWN_LESSONS = {
    "zilberman": {"folder": None, "more": None, "until": ZIL_UNTIL, "audio": "זילברמן-34-דקות.mp3",
                  "lab": "zilberman", "title": "שיעור זילברמן · 34 דקות"},
    "shapira": {"folder": os.path.join(BP, "shapira-chanukah"), "more": [], "until": 1400.0,
                "audio": "שפירא-חנוכה-22-דקות.mp3", "lab": None, "title": "רבי משה שפירא · חנוכה · 22 דקות"},
}


def lesson_folder(set_id: str) -> str:
    """תיקיית השמיעה של שיעור מהרשימה."""
    return ZIL_OLD if set_id == "zilberman" else KNOWN_LESSONS[set_id]["folder"]


def lesson_more(set_id: str) -> list[str]:
    """תיקיות נוספות עם נוסחים של אותו שיעור (לספירה בלבד)."""
    return [ZIL_NEW] if set_id == "zilberman" else list(KNOWN_LESSONS[set_id]["more"] or [])


def lesson_of_folder(folder: str) -> str | None:
    """איזה שיעור מהרשימה שייך לתיקיית השמיעה הזאת, או None."""
    norm_ = lambda p: os.path.normcase(os.path.abspath(p))                # noqa: E731
    return next((sid for sid in KNOWN_LESSONS if norm_(lesson_folder(sid)) == norm_(folder)), None)


def lesson_until(folder: str) -> float:
    """עד איזו שנייה נספר הסרגל של תיקיית שמיעה (ZIL_UNTIL כשהתיקייה אינה של שיעור מהרשימה — כמו עד היום)."""
    sid = lesson_of_folder(folder)
    return KNOWN_LESSONS[sid]["until"] if sid else ZIL_UNTIL


GROUP_HE = {"general": "כללי", "israeli": "מגיד ישראלי"}
TRACTATE_HE = {"menachot": "מנחות", "chulin": "חולין", "arachin": "ערכין", "bechorot": "בכורות"}
RABBI_HE = {"dahan": "הרב דהאן", "israelcohen": "הרב ישראל כהן", "kamin": "הרב קמין", "segal": "הרב סגל",
            "weingort": "הרב וינגורט"}


def _daf_he(daf: str) -> str:
    name, _, number = (daf or "").rpartition("_")
    return f"{TRACTATE_HE.get(name, name)} דף {number}" if name else daf


def _clean_title(folder: str) -> str:
    m = re.match(r"clean-gemara-([a-z]+)_([a-z]+)(\d+)$", folder)
    if not m:
        return folder
    return f"{RABBI_HE.get(m.group(1), m.group(1))} · {TRACTATE_HE.get(m.group(2), m.group(2))} דף {m.group(3)}"


def list_items(set_id: str) -> list[dict]:
    """[{id, title, words?}] לכל הקלטה במבחן."""
    if set_id == "daf-yomi":
        index = _json(os.path.join(BP, "daf-yomi", "index.json"))
        return [{"id": x["lesson"], "title": f"{_daf_he(x.get('daf', ''))} · {GROUP_HE.get(x.get('set'), '')} · {x['lesson']}",
                 "words": x.get("ref_words")} for x in index]
    if set_id == "gemara-3min":
        return [{"id": x, "title": f"שיעור {x.split('_')[-1]} · 3 דקות, 6 קטעים"} for x in GEMARA_3MIN]
    if set_id == "plain-30":
        clips = _plain_clips()
        out = [{"id": "all", "title": f"כל 30 הקטעים ברצף ({sum(len(rc.normalise(c['text'])) for c in clips)} מילים)"}]
        out += [{"id": c["name"], "title": f"קטע {i} מתוך 30 · {c.get('seconds', '')} שניות · {c['name']}"}
                for i, c in enumerate(clips, 1)]
        return out
    if set_id in KNOWN_LESSONS:
        return [{"id": "lesson", "title": KNOWN_LESSONS[set_id]["title"]}]
    if set_id == "clean-gemara":
        return [{"id": f, "title": _clean_title(f)} for f in _clean_gemara_folders()]
    raise KeyError(set_id)


def resolve_item(set_id: str, item_id: str) -> str:
    """מאמת שההקלטה קיימת (גם כנגד ניסיון לצאת מהתיקייה) ומחזיר את המזהה הקנוני."""
    if set_id not in SETS:
        raise KeyError("אין מבחן כזה")
    try:
        ids = [x["id"] for x in list_items(set_id)]
    except FileNotFoundError:
        # בלי נתוני המבחן במחשב הזה (למשל בגיטהאב) אין שום הקלטה, ולכן גם לא ההקלטה המבוקשת
        ids = []
    if item_id in ids:
        return item_id
    if set_id == "clean-gemara" and "clean-gemara-" + item_id in ids:
        return "clean-gemara-" + item_id
    raise KeyError("אין הקלטה כזאת במבחן")


def _concat_audio(name: str, parts: list[str], pad: float) -> str | None:
    """מחבר קטעים להקלטה אחת (נשמר פעם אחת בתיקיית הכלי)."""
    os.makedirs(AUDIO_CACHE, exist_ok=True)
    out = os.path.join(AUDIO_CACHE, name + ".mp3")
    if os.path.exists(out):
        return out
    if not parts or not all(os.path.exists(p) for p in parts):
        return None
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for p in parts:
        cmd += ["-i", p]
    chains = "".join(f"[{i}:a]aresample=16000,aformat=channel_layouts=mono,apad=pad_dur={pad}[a{i}];"
                     for i in range(len(parts)))
    chains += "".join(f"[a{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=0:a=1[out]"
    cmd += ["-filter_complex", chains, "-map", "[out]", "-b:a", "64k", out + ".tmp.mp3"]
    try:
        subprocess.run(cmd, check=True, timeout=300, capture_output=True)
        os.replace(out + ".tmp.mp3", out)
        return out
    except Exception:
        return None


def audio_path(set_id: str, item_id: str) -> str | None:
    item_id = resolve_item(set_id, item_id)
    if set_id == "daf-yomi":
        for e in (".mp3", ".wav", ".m4a"):
            p = os.path.join(BP, "daf-yomi", item_id + e)
            if os.path.exists(p):
                return p
        return None
    if set_id == "gemara-3min":
        parts = sorted(glob.glob(os.path.join(BP, "gemini35", "unseen-clips", item_id + "--*.mp3")))
        return _concat_audio("gemara-3min-" + item_id, parts, 0.7)
    if set_id == "plain-30":
        clips = _plain_clips()
        if item_id == "all":
            return _concat_audio("plain-30-all", [os.path.join(rc.AUDIO_DIR, c["audio"]) for c in clips], 1.0)
        clip = next(c for c in clips if c["name"] == item_id)
        p = os.path.join(rc.AUDIO_DIR, clip["audio"])
        return p if os.path.exists(p) else None
    if set_id in KNOWN_LESSONS:
        p = os.path.join(lesson_folder(set_id), KNOWN_LESSONS[set_id]["audio"])
        return p if os.path.exists(p) else None
    if set_id == "clean-gemara":
        p = os.path.join(BP, item_id, "audio.mp3")
        return p if os.path.exists(p) else None
    return None


# ===================================================================== הסרגלים — מהכלים הקיימים
_SURFACE: dict = {}


def _surface_show(base_ref: list[str], rows: list[dict]) -> list[str]:
    """מילות הסרגל לתצוגה, בכתיב של הנוסח המוביל (השיא במסלול התיקון, ואם אין — המנוע המוביל): גרשיים, אותיות
    סופיות ופיסוק. מילה מוחלפת רק כשהכתיב שלה מנורמל בדיוק למילת הסרגל — כך הספירה וההחלבשה לא משתנות."""
    from listen_compare import norm
    pool = [r for r in rows if r.get("version") and not r.get("overlap")]
    lead = (record_holder(sorted([r for r in pool if r["track"] == CORRECTION_TRACK], key=lambda r: r["stamp"]))
            or record_holder(sorted(pool, key=lambda r: r["stamp"])))
    if not lead:
        return base_ref
    # כל רשימת המילים במפתח (תוקן 10.12.2026): קודם רק האורך וחמש המילים הראשונות, והכרעה שהחליפה מילה במילה
    # השאירה בתצוגה את המילה הישנה כל עוד השרת רץ
    key = (lead["name"], lead["stamp"], hash(tuple(base_ref)))
    if key not in _SURFACE:
        pairs = [(w, norm(w)) for w in lead["version"] if norm(w)]
        out = list(base_ref)
        sm = difflib.SequenceMatcher(None, base_ref, [n for _, n in pairs], autojunk=False)
        for tag, i1, i2, j1, _j2 in sm.get_opcodes():
            if tag == "equal":
                for k in range(i2 - i1):
                    w, n = pairs[j1 + k]
                    if n == base_ref[i1 + k] and w.strip():
                        out[i1 + k] = w
        _SURFACE.clear()
        _SURFACE[key] = out
    return _SURFACE[key]


def _row(name, correct, words, stamp, track=ENGINE_TRACK, kind="ours", overlap=False, stored=None, note=""):
    return {"name": name, "correct": int(correct), "words": int(words),
            "percent": round(100 * correct / words, 2) if words else 0.0, "stamp": stamp, "track": track,
            "kind": kind, "overlap": overlap, "stored": stored, "note": note}


def _kind(name: str) -> str:
    return "external-before" if EXTERNAL_NAME.search(name) else "ours"


class Scorer:
    """סרגל אחד להקלטה אחת: ref ופונקציית ספירה, והמנועים שלנו נספרים באותה פונקציה."""

    def __init__(self, set_id: str, item_id: str, corrections: dict | None = None):
        """corrections: {הקלטה: רשימת תיקונים} — במקום מה שבקובץ (לספירה מול גרסה קודמת של הסרגל)."""
        self.set_id, self.item_id = set_id, resolve_item(set_id, item_id)
        self.unit = SETS[set_id]["unit"]
        self.notes: list[str] = []
        self._corrections = corrections or {}
        self.times = None                 # (התחלה, סוף) לכל מילה בסרגל המקורי, כשיש
        self.stale: list[dict] = []
        getattr(self, "_init_" + set_id.replace("-", "_"))()
        if self.stale:
            self.notes.append(f"{len(self.stale)} תיקוני ייחוס לא הולבשו: המילים הישנות שלהם כבר לא תואמות לסרגל "
                              "(הסרגל השתנה מאז). כדאי לעבור עליהם שוב.")
        if SETS[set_id]["overlap"]:          # שירות חיצוני שנמדד בעבר על חומר ציבורי — גם הוא בסיכון לחפיפה
            for r in self.rows:
                if r["kind"] == "external-before":
                    r["overlap"] = True

    def corr_for(self, item_id: str) -> list[dict]:
        if item_id in self._corrections:
            return self._corrections[item_id]
        return rcorr.corrections(self.set_id, item_id)

    @property
    def total(self) -> int:
        if self.mode == "spots":
            return len(self.truths)
        if self.mode == "known":
            return self.known_total
        return sum(self.known)

    def _overlay(self, base: list[str], corrs: list[dict]):
        got = rcorr.apply(base, None, corrs, rc.normalise)
        self.stale += got["stale"]
        return got["words"], got["known"]

    # ---------- 11 השיעורים ו-3 דקות: normalise + score_words מול טקסט נכון (ותיקוני ייחוס)
    def _init_gold(self, folder: str, runs_glob: str, raw_parts: dict | None = None):
        raw = io.open(os.path.join(folder, self.item_id + ".txt"), encoding="utf-8").read()
        self.base_ref, self.base_show = rc.normalise(raw), display_words(raw)
        self.base_known = [True] * len(self.base_ref)
        self.ref, self.known = self._overlay(self.base_ref, self.corr_for(self.item_id))
        self.ref_show = self.base_show
        self.mode = "gold"
        rows = []
        for path in sorted(glob.glob(runs_glob)):
            run = os.path.basename(os.path.dirname(path))
            try:
                d = _json(path)
            except ValueError:
                continue
            if not isinstance(d, dict) or not isinstance(d.get("text"), str):
                continue
            s = score_masked(self.ref, rc.normalise(d["text"]), self.known)
            stored = (d.get("score") or {}).get("correct")
            rows.append(_row(run, s["correct"], s["words"], os.path.getmtime(path), track_of(d.get("fields")),
                             _kind(run), bool(PORTAL_NAME.search(run)), stored))
            rows[-1]["text"] = d["text"]
        for raw, label in (raw_parts or {}).items():
            parts = sorted(glob.glob(os.path.join(BP, "gemini35", raw, self.item_id + "--*.json")))
            if len(parts) != 6:
                continue
            text = " ".join(_json(p).get("text") or "" for p in parts)
            s = score_masked(self.ref, rc.normalise(text), self.known)
            rows.append(_row(label, s["correct"], s["words"], max(os.path.getmtime(p) for p in parts),
                             ENGINE_TRACK, "external-before", True))
            rows[-1]["text"] = text
        # הרצות אישור של מעבדת ההנחיות על ההקלטה הזאת (תיקון בקלוד בגרסת הנחיה) — אותה ספירה בדיוק
        for out in sorted(glob.glob(os.path.join(CONFIRM_DIR, f"{self.set_id}__{self.item_id}", "*", "output.txt"))):
            text = io.open(out, encoding="utf-8").read()
            if not text.strip():
                continue
            s = score_masked(self.ref, rc.normalise(text), self.known)
            meta_path = os.path.join(os.path.dirname(out), "meta.json")
            base_overlap = bool((_json(meta_path) if os.path.exists(meta_path) else {}).get("base_overlap"))
            rows.append(_row("מעבדת ההנחיות: " + os.path.basename(os.path.dirname(out)), s["correct"], s["words"],
                             os.path.getmtime(out), CORRECTION_TRACK, "ours", base_overlap, None, "prompt-lab"))
            rows[-1]["text"] = text
        self.rows = rows

    def _init_daf_yomi(self):
        folder = os.path.join(BP, "daf-yomi")
        self._init_gold(folder, os.path.join(folder, "runs", "*", self.item_id + ".json"))

    def _init_gemara_3min(self):
        folder = os.path.join(BP, "daf-yomi-unseen")
        self._init_gold(folder, os.path.join(folder, "runs", "*", self.item_id + ".json"),
                        {"raw-gemini3flash-unseen": "גמיני 3 המהיר", "raw-gemini3flash-lowthink-unseen":
                         "גמיני 3 המהיר, חשיבה נמוכה", "raw-yoob-pro-unseen": "יוב"})

    def score_text(self, text: str, segments: list[str] | None = None) -> dict:
        return getattr(self, "_score_" + self.mode)(text, segments)

    def _score_gold(self, text, _segments=None):
        s = score_masked(self.ref, rc.normalise(text), self.known)
        return {"correct": s["correct"], "words": s["words"], "detail": s}

    # ---------- 30 הקטעים: normalise + count_correct לכל קטע
    def _init_plain_30(self):
        clips = _plain_clips()
        if self.item_id != "all":
            clips = [c for c in clips if c["name"] == self.item_id]
        # כל קטע מתוקן לבד, מהקובץ שלו (גם כשמסתכלים על כל ה-30 ברצף)
        self.clips, self.clip_known, self.offsets = [], [], {}
        base_all = []
        for c in clips:
            base = rc.normalise(c["text"])
            self.offsets[c["name"]] = (len(base_all), len(base))
            base_all += base
            words, known = self._overlay(base, self.corr_for(c["name"]))
            self.clips.append((c["name"], words))
            self.clip_known.append(known)
        self.base_ref, self.base_known = base_all, [True] * len(base_all)
        self.base_show = [w for c in clips for w in display_words(c["text"])]
        self.ref = [w for _, r in self.clips for w in r]
        self.known = [k for ks in self.clip_known for k in ks]
        self.ref_show = self.base_show
        self.mode = "clips"
        self.continuous = False
        self.runs = []
        for path in sorted(glob.glob(os.path.join(BP, "server-checks", "*.json"))):
            try:
                d = _json(path)
            except ValueError:
                continue
            by = {c.get("name"): c.get("text") or "" for c in d.get("clips") or []}
            if not all(n in by for n, _ in self.clips):
                continue
            label = os.path.splitext(os.path.basename(path))[0]
            self.runs.append({"name": label, "texts": [by[n] for n, _ in self.clips], "stamp": os.path.getmtime(path),
                              "stored": sum(c.get("correct") or 0 for c in d["clips"] if c.get("name") in dict(self.clips))})
        self._plain_rows()

    def _plain_rows(self):
        rows = []
        for run in self.runs:
            if self.continuous:
                s = score_masked(self.ref, rc.normalise(" ".join(run["texts"])), self.known)
                correct = s["correct"]
            else:
                correct = sum(count_masked(r, rc.normalise(t), k)
                              for (_, r), t, k in zip(self.clips, run["texts"], self.clip_known))
            rows.append(_row(run["name"], correct, sum(self.known), run["stamp"], ENGINE_TRACK, _kind(run["name"]),
                             False, run["stored"]))
            rows[-1]["text"] = "\n".join(run["texts"])
            rows[-1]["texts"] = run["texts"]
        self.rows = rows

    def split_clips(self, text: str, segments: list[str] | None) -> list[str] | None:
        """מחלק את הטקסט החיצוני לפי הקטעים: לפי שם קטע בתחילת שורה, או בדיוק שורה לכל קטע."""
        names = [n for n, _ in self.clips]
        if len(names) == 1:
            return [text]
        segs = segments or [s for s in text.split("\n") if s.strip()]
        labelled = {}
        label = re.compile(r"^\s*(" + "|".join(re.escape(n) for n in names) + r")\s*[:\-–.)]?\s*(.*)$")
        for s in segs:
            m = label.match(s)
            if m:
                labelled[m.group(1)] = (labelled.get(m.group(1), "") + " " + m.group(2)).strip()
        if labelled and all(n in labelled for n in names):
            return [labelled[n] for n in names]
        if len(segs) == len(names):
            return segs
        return None

    def _score_clips(self, text, segments=None, allow_switch=True):
        parts = None if self.continuous else self.split_clips(text, segments)
        if parts is None:
            if not allow_switch and not self.continuous:
                return None
            if not self.continuous:            # המנועים שלנו נספרים מחדש באותה שיטה רציפה, כדי שההשוואה תהיה הוגנת
                self.continuous = True
                self._plain_rows()
                self.notes.append(f"הטקסט לא התחלק ל-{len(self.clips)} קטעים (שורה לכל קטע), ולכן נספר כטקסט רציף "
                                  "אחד מול כל הקטעים ברצף. גם המנועים שלנו נספרו כאן באותה שיטה רציפה, ולכן "
                                  "המספרים שלהם עשויים להיות שונים מעט מהמספרים ביומן.")
            s = score_masked(self.ref, rc.normalise(" ".join(text.split())), self.known)
            return {"correct": s["correct"], "words": s["words"], "detail": s, "split": False}
        correct = sum(count_masked(r, rc.normalise(t), k) for (_, r), t, k in zip(self.clips, parts, self.clip_known))
        return {"correct": correct, "words": sum(self.known), "split": True, "parts": parts}

    # ---------- זילברמן (ושיעורים כמותו — KNOWN_LESSONS): known_reference + score_known
    def _init_zilberman(self):
        self._init_known_lesson()

    def _init_shapira(self):
        self._init_known_lesson()

    def _init_known_lesson(self):
        from relisten_rerun import known_reference, known_reference_base, reference_words, score_known, words_norm
        from listen_compare import load_versions
        lesson = KNOWN_LESSONS[self.set_id]
        LESSON, UNTIL = lesson_folder(self.set_id), lesson["until"]
        self._known_fn, self._words_norm = score_known, words_norm
        corrs = self.corr_for(self.item_id)
        # אותו בונה סרגל שמעבדת ההנחיות ו---known-only משתמשים בו; התיקונים מולבשים בתוכו
        self.reference = known_reference(LESSON, UNTIL, corrections=corrs)
        base, self.times = known_reference_base(LESSON, UNTIL, with_times=True)
        self.base_ref, self.base_known = [w for w, _ in base], [k for _, k in base]
        self.base_show = self.base_ref           # מוחלף למטה בכתיב של הנוסח המוביל, כשהמילה זהה לספירה
        self.stale += rcorr.apply(self.base_ref, self.base_known, corrs, reference_words)["stale"]
        self.known_total = sum(k for _, k in self.reference)
        self.ref = [w for w, _ in self.reference]
        self.known = [k for _, k in self.reference]
        self.mode = "known"
        saved = _json(os.path.join(LESSON, "החלטות-שמורות.json")) or {}
        data = _json(os.path.join(LESSON, "השוואה.json"))
        bulk = set(((saved.get("meta") or {}).get("bulk") or {}).keys())
        decided = sum(1 for k, v in (saved.get("decisions") or {}).items() if v not in (None, "unclear") and k not in bulk)
        self.decided = {"decided": decided, "total": len(data["spots"])}
        rows, seen = [], set()
        for folder in [*lesson_more(self.set_id), LESSON]:
            words, _ = load_versions(folder, UNTIL)
            for name, version in words.items():
                if name in seen or name.endswith("-4-קטעים") or name.endswith(".raw"):
                    continue
                seen.add(name)
                errors, total = score_known(self.reference, words_norm(version))
                path = next((p for p in (os.path.join(folder, name + ".json"), os.path.join(folder, name + ".txt"))
                             if os.path.exists(p)), folder)
                track = CORRECTION_TRACK if "ועוד" in name else ENGINE_TRACK
                rows.append(_row(name, total - errors, total, os.path.getmtime(path), track, _kind(name),
                                 False, None, os.path.basename(folder)))
                rows[-1]["version"] = version
        # הרצות של מעבדת ההנחיות (תיקון בקלוד) — בלי כפילות של נוסח שכבר בטבלה
        seen_words = {tuple(words_norm(r["version"])) for r in rows}
        for out in (sorted(glob.glob(os.path.join(BP, "prompt-lab", lesson["lab"], "*", "output.txt"))) if lesson["lab"] else []):
            version = [w for w in io.open(out, encoding="utf-8").read().split() if self._norm(w)]
            normed = tuple(words_norm(version))
            if normed in seen_words:
                continue
            seen_words.add(normed)
            errors, total = score_known(self.reference, list(normed))
            run = os.path.basename(os.path.dirname(out))
            rows.append(_row("מעבדת ההנחיות: " + run, total - errors, total, os.path.getmtime(out), CORRECTION_TRACK,
                             "ours", False, None, "prompt-lab"))
            rows[-1]["version"] = version
        self.rows = rows
        self.base_show = _surface_show(self.base_ref, rows)

    def _score_known_text(self, text):
        words = [w for w in text.split() if self._norm(w)]
        errors, total = self._known_fn(self.reference, self._words_norm(words))
        return {"correct": total - errors, "words": total, "errors": errors}

    @staticmethod
    def _norm(w):
        from listen_compare import norm
        return norm(w)

    # ---------- 5 שיעורי הגמרא הנקיים: המקומות שהוכרעו, כמו summary() בדף השמיעה
    def _init_clean_gemara(self):
        folder = os.path.join(BP, self.item_id)
        self.data = _json(os.path.join(folder, "השוואה.json"))
        dec_path = os.path.join(folder, "החלטות-שמורות.json")
        saved = _json(dec_path) if os.path.exists(dec_path) else {}
        self.mode = "spots"
        chosen = saved.get("decisions") or {}
        refs = saved.get("refs") or {}
        bulk = set(((saved.get("meta") or {}).get("bulk") or {}).keys())
        self.truths = []          # (spot, keyOf(mid))
        for spot in self.data["spots"]:
            key = str(spot["id"])
            if key in bulk:
                continue
            mid = decided_mid(spot, chosen.get(key), refs.get(key))
            if mid is None:
                continue
            self.truths.append((spot, key_of(mid), mid))
        self.base_truths = list(self.truths)
        # תיקוני ייחוס לפי מספר המקום: החלפת ההכרעה, אישור, או הוצאה מהספירה (לא ברור)
        by_spot = {c["spot"]: c for c in self.corr_for(self.item_id) if c.get("spot") is not None}
        corrected = []
        for spot, truth, mid in self.truths:
            c = by_spot.pop(spot["id"], None)
            if c is None:
                corrected.append((spot, truth, mid))
            elif key_of(c.get("old")) != truth:
                self.stale.append(c)
                corrected.append((spot, truth, mid))
            elif c.get("excluded"):
                continue
            elif c.get("confirmed"):
                corrected.append((spot, truth, mid))
            else:
                corrected.append((spot, key_of(c.get("new")), c.get("new") or ""))
        self.stale += list(by_spot.values())
        self.truths = corrected
        done = sum(1 for s in self.data["spots"] if chosen.get(str(s["id"])) is not None)
        self.decided = {"decided": done, "counted": len(self.truths), "total": len(self.data["spots"])}
        self.main = self.data["main_words"]
        rows = []
        for name in self.data["names"]:
            right = 0
            for spot, truth, _ in self.truths:
                v = next((x for x in spot["variants"] if name in x["who"]), None)
                if v and key_of(v["text"]) == truth:
                    right += 1
            path = os.path.join(folder, name + ".json")
            rows.append(_row(name, right, len(self.truths), os.path.getmtime(path) if os.path.exists(path) else 0,
                             ENGINE_TRACK, _kind(name), False))
        self.rows = rows

    def ext_spot_texts(self, text: str, truths: list | None = None) -> list[str | None]:
        """מה הנוסח החיצוני כתב בכל מקום שהוכרע (None — לא ניתן ליישר)."""
        from listen_compare import boundary_map
        ext = [w for w in text.split() if self._norm(w)]
        bmap, _ = boundary_map(self.main, ext)
        out = []
        for spot, _truth, _mid in (self.truths if truths is None else truths):
            a, b = spot["a"], spot["b"]
            if bmap[a] is None or bmap[b] is None or bmap[b] < bmap[a]:
                out.append(None)
            else:
                out.append(" ".join(ext[bmap[a]:bmap[b]]))
        return out

    def _score_spots(self, text, _segments=None):
        texts = self.ext_spot_texts(text)
        right = sum(1 for (spot, truth, _), t in zip(self.truths, texts) if t is not None and key_of(t) == truth)
        unaligned = sum(1 for t in texts if t is None)
        return {"correct": right, "words": len(self.truths), "unaligned": unaligned, "spot_texts": texts}

    # ---------- ספירה לפי מצב
    def score(self, text: str, segments: list[str] | None = None, allow_switch: bool = True) -> dict | None:
        """allow_switch=False: להגשות קודמות — לא מחליפים את שיטת הספירה של המנועים באמצע."""
        if self.mode == "known":
            return self._score_known_text(text)
        if self.mode == "clips":
            return self._score_clips(text, segments, allow_switch)
        return self.score_text(text, segments)


def score_masked(ref: list[str], hyp: list[str], known: list[bool] | None) -> dict:
    """score_words, אבל רק על מילים שנספרות. בלי מקומות "לא ברור" — זהה בדיוק ל-score_words."""
    if known is None or all(known):
        return score_words(ref, hyp)
    hits = 0
    for o in Levenshtein.opcodes(ref, hyp):
        if o.tag == "equal":
            hits += sum(known[o.src_start:o.src_end])
    return {"correct": hits, "words": sum(known)}


def count_masked(ref: list[str], hyp: list[str], known: list[bool] | None) -> int:
    """count_correct של בדיקות העברית הרגילה; עם מקומות "לא ברור" — יישור ושקילה רק של מה שנספר."""
    if known is None or all(known):
        return rc.count_correct(ref, hyp)
    return score_masked(ref, hyp, known)["correct"]


def key_of(t) -> str:
    """keyOf של דף השמיעה: בלי ניקוד, בלי פיסוק ומרכאות, רווחים מאוחדים."""
    t = re.sub(r"[֑-ׇ\"'״׳.,:;?!()\[\]\-–—]", "", t or "")
    return re.sub(r"\s+", " ", t).strip()


def decided_mid(spot: dict, v, ref: dict | None):
    """decidedMid של דף השמיעה: מה שהוכרע למקום עצמו, בלי ההקשר. None — לא נספר."""
    if v is None or v == "unclear":
        return None
    if any(x["text"] == v for x in spot["variants"]):
        return v
    if not ref:
        return v
    typed = re.sub(r"([?.!,:;])(?=[א-ת])", r"\1 ", v).split()
    before, after = (ref.get("before") or "").split(), (ref.get("after") or "").split()

    def at(i):
        return typed[i] if 0 <= i < len(typed) else ""
    start_ok = all(key_of(at(i)) == key_of(w) for i, w in enumerate(before))
    end_ok = all(key_of(at(len(typed) - len(after) + i)) == key_of(w) for i, w in enumerate(after))
    if start_ok and end_ok and len(typed) >= len(before) + len(after):
        return " ".join(typed[len(before):len(typed) - len(after)])
    return None


# ===================================================================== דוגמאות: איפה צדקו ואיפה טעו
def _word_status(ref: list[str], hyp: list[str], engine: str = "lev"):
    """לכל מילה בטקסט הנכון: האם נכתבה נכון, ואילו מילים של הנוסח עומדות מולה."""
    n = len(ref)
    ok = [False] * n
    lo, hi = [0] * n, [0] * n
    if engine == "lev":
        ops = [(o.tag, o.src_start, o.src_end, o.dest_start, o.dest_end) for o in Levenshtein.opcodes(ref, hyp)]
    else:
        ops = difflib.SequenceMatcher(None, ref, hyp, autojunk=False).get_opcodes()
    for tag, i1, i2, j1, j2 in ops:
        if tag == "equal":
            for k in range(i2 - i1):
                ok[i1 + k] = True
                lo[i1 + k], hi[i1 + k] = j1 + k, j1 + k + 1
        elif tag in ("replace", "delete"):
            span = i2 - i1
            for k in range(span):
                lo[i1 + k] = j1 + (k * (j2 - j1)) // span
                hi[i1 + k] = j1 + ((k + 1) * (j2 - j1)) // span
        elif tag == "insert":
            if i1 > 0:
                hi[i1 - 1] = max(hi[i1 - 1], j2)
            elif n:
                lo[0] = min(lo[0], j1)
    return ok, lo, hi


def _spans(mask: list[bool], gap: int = 1) -> list[tuple[int, int]]:
    out = []
    for i, m in enumerate(mask):
        if not m:
            continue
        if out and i - out[-1][1] <= gap:
            out[-1][1] = i + 1
        else:
            out.append([i, i + 1])
    return [tuple(x) for x in out]


def _pick(items: list, k: int) -> list:
    if k <= 0 or len(items) <= k:
        return items
    step = len(items) / k
    return [items[int(i * step)] for i in range(k)]


def display_words(text: str) -> list[str]:
    """אותן מילים בדיוק כמו normalise (אותו מספר ואותו סדר), אבל עם אותיות סופיות — לתצוגה בלבד."""
    text = unicodedata.normalize("NFC", text or "")
    text = rc.NIKUD.sub("", text)
    text = re.sub(r"[^א-תA-Za-z0-9\s]", " ", text)
    return [w for w in text.split() if w]


def _window(times, s, e):
    if not times:
        return None, None
    t0, t1 = times[s][0], times[e - 1][1]
    return (round(t0, 2) if t0 is not None else None), (round(t1, 2) if t1 is not None else None)


def word_examples(ref, ext, ours, engine="lev", known=None, k=10, ctx=4, show=None, times=None) -> dict:
    """show: (מילות הייחוס, מילות החיצוני, מילות שלנו) לתצוגה — באותו אורך כמו הרשימות שמיושרות.

    לכל מקום: ref_start/ref_end — המקום ברשימת מילות הסרגל (כך נשמר תיקון ייחוס), ו-t0/t1 כשיש זמנים.
    """
    ok_e, lo_e, hi_e = _word_status(ref, ext, engine)
    ok_o, lo_o, hi_o = _word_status(ref, ours, engine)
    known = known or [True] * len(ref)
    sr, se, so = show or (ref, ext, ours)

    def place(s, e):
        theirs = " ".join(se[min(lo_e[s:e]):max(hi_e[s:e])])
        ours_t = " ".join(so[min(lo_o[s:e]):max(hi_o[s:e])])
        t0, t1 = _window(times, s, e)
        cs = max(0, s - CTX_SHOW)                # מילות ההקשר לתצוגה: רחב יותר, הדף מקצר לפי הבחירה
        return {"ctx_start": cs, "ctx_words": list(sr[cs:e + CTX_SHOW]),
                "before": " ".join(sr[max(0, s - ctx):s]), "truth": " ".join(sr[s:e]),
                "after": " ".join(sr[e:e + ctx]), "theirs": theirs or "(חסר)", "ours": ours_t or "(חסר)",
                "theirs_text": theirs, "ours_text": ours_t, "ref_start": s, "ref_end": e, "t0": t0, "t1": t1}
    they = _spans([known[i] and ok_e[i] and not ok_o[i] for i in range(len(ref))])
    we = _spans([known[i] and ok_o[i] and not ok_e[i] for i in range(len(ref))])
    both = _spans([known[i] and not ok_o[i] and not ok_e[i] for i in range(len(ref))])
    return {"they_right": [place(s, e) for s, e in _pick(they, k)], "we_right": [place(s, e) for s, e in _pick(we, k)],
            "both_wrong": [place(s, e) for s, e in _pick(both, k)],
            "they_right_total": len(they), "we_right_total": len(we), "both_wrong_total": len(both)}


def word_summary(ref, ext, ours, engine, known) -> dict:
    """מה נספר ומה לא, במילות הסרגל: שניהם נכונים / רק הם / רק אנחנו / שניהם טועים / לא נספרו."""
    ok_e, _, _ = _word_status(ref, ext, engine)
    ok_o, _, _ = _word_status(ref, ours, engine)
    known = known or [True] * len(ref)
    out = {"both_right": 0, "only_them": 0, "only_us": 0, "both_wrong": 0, "not_counted": 0, "total": len(ref)}
    for i in range(len(ref)):
        if not known[i]:
            out["not_counted"] += 1
        elif ok_e[i] and ok_o[i]:
            out["both_right"] += 1
        elif ok_e[i]:
            out["only_them"] += 1
        elif ok_o[i]:
            out["only_us"] += 1
        else:
            out["both_wrong"] += 1
    return out


def examples_for(sc: Scorer, text: str, segments, ours_row: dict, k: int = 10) -> dict:
    """הדוגמאות נמצאות מול הסרגל המקורי (בלי תיקוני ייחוס), כדי שכל מקום יישאר במקומו גם אחרי
    שהמשתמש החליט עליו; ההחלטה עצמה מוצגת על הכרטיס."""
    if sc.mode == "gold" or sc.mode == "clips":
        ext_t, ours_t = " ".join(text.split()), ours_row["text"]
        show = (sc.base_show, display_words(ext_t), display_words(ours_t))
        ext_n, ours_n = rc.normalise(ext_t), rc.normalise(ours_t)
        ex = word_examples(sc.base_ref, ext_n, ours_n, "lev", None, k, show=show)
        ex["summary"] = word_summary(sc.ref, ext_n, ours_n, "lev", sc.known)
        return ex
    if sc.mode == "known":
        ext_surface = [w for w in text.split() if sc._norm(w)]
        show = (sc.base_show, ext_surface, ours_row["version"])
        ext_n, ours_n = sc._words_norm(ext_surface), sc._words_norm(ours_row["version"])
        ex = word_examples(sc.base_ref, ext_n, ours_n, "difflib", sc.base_known, k, show=show, times=sc.times)
        ex["summary"] = word_summary(sc.ref, ext_n, ours_n, "difflib", sc.known)
        ex["summary"]["until"] = KNOWN_LESSONS.get(sc.set_id, {}).get("until", ZIL_UNTIL)
        return ex
    # מקומות שהוכרעו
    texts = sc.ext_spot_texts(text, sc.base_truths)
    they, we, both = [], [], []
    for (spot, truth, mid), t in zip(sc.base_truths, texts):
        v = next((x for x in spot["variants"] if ours_row["name"] in x["who"]), None)
        ours_ok = bool(v and key_of(v["text"]) == truth)
        ext_ok = t is not None and key_of(t) == truth
        place = {"before": spot.get("before", ""), "truth": mid, "after": spot.get("after", ""),
                 "theirs": t if t is not None else "(לא התיישר)", "ours": v["text"] if v else "(חסר)",
                 "theirs_text": t if t is not None else None, "ours_text": v["text"] if v else "",
                 "spot": spot["id"] + 1, "spot_id": spot["id"], "start": spot.get("start"),
                 "ref_start": spot["a"], "ref_end": spot["b"], "t0": spot.get("start"), "t1": spot.get("end")}
        if ext_ok and not ours_ok:
            they.append(place)
        elif ours_ok and not ext_ok:
            we.append(place)
        elif not ours_ok and not ext_ok:
            both.append(place)
    # הסיכום — מול המקומות הנספרים עכשיו (אחרי תיקוני ייחוס)
    summary = {"both_right": 0, "only_them": 0, "only_us": 0, "both_wrong": 0, "unit": "spots"}
    for (spot, truth, _mid), t in zip(sc.truths, sc.ext_spot_texts(text)):
        v = next((x for x in spot["variants"] if ours_row["name"] in x["who"]), None)
        e_ok, o_ok = t is not None and key_of(t) == truth, bool(v and key_of(v["text"]) == truth)
        summary["both_right" if e_ok and o_ok else "only_them" if e_ok else "only_us" if o_ok else "both_wrong"] += 1
    summary["total"] = len(sc.data["spots"])
    summary["not_counted"] = summary["total"] - len(sc.truths)
    return {"they_right": _pick(they, k), "we_right": _pick(we, k), "both_wrong": _pick(both, k),
            "they_right_total": len(they), "we_right_total": len(we), "both_wrong_total": len(both),
            "summary": summary}


# ===================================================================== השוואה מלאה
def _ci(correct, words):
    _, low, high = rc.wilson(correct, words)
    return [round(low, 2), round(high, 2)]


def _history_rows(set_id, item_id) -> list[dict]:
    out = []
    for path in sorted(glob.glob(os.path.join(STORE, set_id, item_id, "*.json"))):
        try:
            d = _json(path)
        except ValueError:
            continue
        r = d.get("result") or {}
        out.append({"file": os.path.basename(path), "stamp": d.get("stamp"), "source": d.get("source"),
                    "overlap": d.get("overlap"), "correct": r.get("correct"), "words": r.get("words"),
                    "percent": r.get("percent"), "verdict": (r.get("verdict") or {}).get("verdict"),
                    "text": d.get("text") or "", "mtime": os.path.getmtime(path)})
    return out


def score(set_id: str, item_id: str, text: str, source: str = "", overlap: bool | None = None,
          segments: list[str] | None = None, examples_vs: str | None = None, k: int = 10) -> dict:
    """הציון של טקסט חיצוני, טבלת המנועים שלנו על אותה הקלטה, השיא והפסיקה, ודוגמאות."""
    item_id = resolve_item(set_id, item_id)
    if not (text or "").strip():
        raise ValueError("הטקסט ריק")
    sc = Scorer(set_id, item_id)
    meta = SETS[set_id]
    if overlap is None:
        overlap = meta["overlap"]
    if sc.mode == "spots" and not sc.truths:
        res = {"set": set_id, "item": item_id, "source": source, "correct": None, "words": 0, "percent": None,
               "unit": sc.unit, "decided": sc.decided, "engines": [], "verdict": None, "verdicts": [],
               "enough": False, "notes": ["עדיין אין אף מקום שהוכרע בשמיעה בשיעור הזה, ולכן אי אפשר לתת ציון. "
                                          "הטקסט נשמר, ויקבל ציון כשיהיו הכרעות."],
               "examples": {"they_right": [], "we_right": [], "they_right_total": 0, "we_right_total": 0}}
        return res
    got = sc.score(text, segments)
    correct, words = got["correct"], got["words"]
    rows = all_rows(sc)
    # השיא של כל הזמנים בהקלטה, לכל מסלול בנפרד; מדידה בסיכון לחפיפה אינה נכנסת לשיא
    verdicts = []
    for track in (ENGINE_TRACK, CORRECTION_TRACK):
        pool = sorted([r for r in rows if r["track"] == track and not r["overlap"] and r["words"] == words],
                      key=lambda r: r["stamp"])
        holder = record_holder(pool)
        if holder is None and track == CORRECTION_TRACK:
            continue
        j = judge_one(correct, words, holder["correct"] if holder else None)
        j.update({"track": track, "holder": holder["name"] if holder else None,
                  "holder_correct": holder["correct"] if holder else None,
                  "holder_percent": holder["percent"] if holder else None})
        verdicts.append(j)
        if holder:
            holder["is_record"] = holder.get("is_record", []) + [track]
    # המנוע שלנו להשוואה: הטוב ביותר במסלול "מנוע לבדו", ומי שאינו בסיכון לחפיפה קודם
    ours = sorted([r for r in rows if r["kind"] == "ours" and r["track"] == ENGINE_TRACK],
                  key=lambda r: (r["overlap"], -r["correct"]))
    vs = next((r for r in rows if r["name"] == examples_vs), None) if examples_vs else None
    vs = vs or (ours[0] if ours else (rows[0] if rows else None))
    ex = examples_for(sc, text, segments, vs, k) if vs else {"they_right": [], "we_right": [], "both_wrong": []}
    ex["vs"] = vs["name"] if vs else None
    ex["vs_percent"] = vs["percent"] if vs else None
    ex["vs_track"] = vs["track"] if vs else None
    ex["vs_default"] = bool(vs and ours and vs is ours[0])
    ex["version"] = ref_version(set_id, item_id)
    ex["timed"] = sc.mode in ("known", "spots")
    table = [{"name": source or "השירות החיצוני", "correct": correct, "words": words,
              "percent": round(100 * correct / words, 2) if words else 0.0, "kind": "external-now",
              "track": "", "overlap": bool(overlap), "is_record": []}]
    table += [{k2: r.get(k2) for k2 in ("name", "correct", "words", "percent", "kind", "track", "overlap", "stored", "note")}
              | {"is_record": r.get("is_record", [])} for r in rows if r["words"] == words]
    table.sort(key=lambda r: (-r["correct"], r["kind"] != "external-now"))
    main = verdicts[0] if verdicts else {"verdict": FIRST}
    best_ours = ours[0] if ours else None
    res = {
        "set": set_id, "item": item_id, "source": source, "unit": sc.unit, "method": meta["method"],
        "correct": correct, "words": words, "percent": round(100 * correct / words, 2) if words else 0.0,
        "ci": _ci(correct, words), "overlap": bool(overlap), "overlap_why": meta["overlap_why"] if overlap else "",
        "verdict": main, "verdicts": verdicts, "engines": table,
        "best_ours": {"name": best_ours["name"], "correct": best_ours["correct"], "percent": best_ours["percent"],
                      "delta": correct - best_ours["correct"],
                      "noise": round(noise_in_words(correct, best_ours["correct"], words))} if best_ours else None,
        "examples": ex, "notes": list(sc.notes), "decided": getattr(sc, "decided", None),
        "enough": True, "split": got.get("split"), "unaligned": got.get("unaligned"),
    }
    if got.get("unaligned"):
        res["notes"].append(f"ב-{got['unaligned']} מקומות הנוסח החיצוני לא התיישר לגבולות המקום, והם נספרו כטעות.")
    if sc.mode == "spots":
        res["enough"] = sc.decided["counted"] >= MIN_DECISIONS
        if not res["enough"]:
            res["notes"].insert(0, f"עדיין אין מספיק החלטות: {sc.decided['decided']} מתוך {sc.decided['total']} "
                                   f"מקומות הוכרעו ({sc.decided['counted']} נספרים). הציון לפי המקומות שהוכרעו בלבד, "
                                   "והרעש גדול.")
    if overlap:
        res["notes"].append("מסומן בסיכון לחפיפה: ייתכן שהשירות התאמן על ההקלטה הזאת. התוצאה מוצגת, אבל אינה נכנסת לשיא.")
    return res


def ours_table(set_id: str, item_id: str, sc: Scorer | None = None) -> dict:
    """המנועים שלנו על ההקלטה, בלי טקסט חיצוני (לדף ההקלטה לפני ההגשה)."""
    sc = sc or Scorer(set_id, item_id)
    words = sc.total
    rows = sorted([{k: r.get(k) for k in ("name", "correct", "words", "percent", "kind", "track", "overlap", "note")}
                   for r in sc.rows if r["words"] == words], key=lambda r: -r["correct"])
    return {"rows": rows, "words": words, "unit": sc.unit, "decided": getattr(sc, "decided", None)}


# ===================================================================== הסרגל: כל הנוסחים, תיקוני ייחוס וספירה מחדש
def all_rows(sc: Scorer) -> list[dict]:
    """כל הנוסחים של ההקלטה: המנועים שלנו, התיקונים, מעבדת ההנחיות, ושירותים חיצוניים שהוגשו כאן."""
    rows = list(sc.rows)
    for h in _history_rows(sc.set_id, sc.item_id):
        if h["text"]:
            try:
                g = sc.score(h["text"], None, allow_switch=False)
            except Exception:
                continue
            if not g:
                continue
            rows.append(_row(f"{h['source']} (הוגש {h['stamp']})", g["correct"], g["words"], h["mtime"],
                             ENGINE_TRACK, "external-submitted", bool(h["overlap"])))
            rows[-1]["text"] = h["text"]
    return rows


def _board_from(sc: Scorer) -> dict:
    """כל הנוסחים נספרים מול סרגל אחד, והשיא בכל מסלול נקבע דרך record_judge — רק על אותו סרגל."""
    words = sc.total
    rows = [r for r in all_rows(sc) if r["words"] == words]
    holders = {}
    for track in (ENGINE_TRACK, CORRECTION_TRACK):
        pool = sorted([r for r in rows if r["track"] == track and not r["overlap"]], key=lambda r: r["stamp"])
        holder = record_holder(pool)
        if holder:
            holders[track] = {"name": holder["name"], "correct": holder["correct"], "percent": holder["percent"]}
    slim = sorted([{k: r.get(k) for k in ("name", "correct", "words", "percent", "kind", "track", "overlap", "note", "stamp")}
                   for r in rows], key=lambda r: -r["correct"])
    return {"rows": slim, "words": words, "holders": holders}


def ref_version(set_id: str, item_id: str) -> int:
    item_id = resolve_item(set_id, item_id)
    if set_id == "plain-30" and item_id == "all":
        return sum(rcorr.load(set_id, c["name"])["version"] for c in _plain_clips())
    return rcorr.load(set_id, item_id)["version"] + rules_revision(set_id)


def rules_revision(set_id: str) -> int:
    """09.12.2026: גם כלל החלפה של ההקלטה משנה את הסרגל (בזילברמן), ולכן הוא חלק ממספר הגרסה של הסרגל."""
    if set_id not in KNOWN_LESSONS:
        return 0
    lab = os.path.join(HERE, "scripts", "lab")
    if lab not in sys.path:
        sys.path.insert(0, lab)
    import replace_rules
    return replace_rules.revision(lesson_folder(set_id))


def board(set_id: str, item_id: str, corrections: dict | None = None) -> dict:
    """corrections=None — מול הסרגל הנוכחי; {הקלטה: רשימה} — מול גרסה אחרת של התיקונים."""
    return _board_from(Scorer(set_id, resolve_item(set_id, item_id), corrections))


def board_diff(before: dict, after: dict) -> list[dict]:
    old = {r["name"]: r for r in before["rows"]}
    out = []
    for r in after["rows"]:
        o = old.get(r["name"])
        out.append({**r, "before_correct": o["correct"] if o else None, "before_words": o["words"] if o else None,
                    "before_percent": o["percent"] if o else None,
                    "delta_percent": round(r["percent"] - o["percent"], 2) if o else None})
    return out


def _storage(sc: Scorer, start: int, end: int) -> tuple[str, int, int]:
    """מקום בסרגל של הדף ← (הקלטה שבה נשמר התיקון, התחלה, סוף). בשלושים הקטעים — הקטע עצמו."""
    if sc.mode == "clips" and sc.item_id == "all":
        for name, (off, length) in sc.offsets.items():
            if off <= start and end <= off + length:
                return name, start - off, end - off
        raise ValueError("המקום חוצה שני קטעים — אפשר להחליט רק בתוך קטע אחד")
    return sc.item_id, start, end


def corrections_view(sc: Scorer) -> dict:
    """התיקונים של ההקלטה, במקומות של הסרגל שמוצג בדף."""
    out = []
    if sc.mode == "clips" and sc.item_id == "all":
        for name, (off, _length) in sc.offsets.items():
            for c in sc.corr_for(name):
                out.append({**c, "item": name, "ref_start": c["ref_start"] + off, "ref_end": c["ref_end"] + off})
    else:
        out = [{**c, "item": sc.item_id} for c in sc.corr_for(sc.item_id)]
    stale = {c.get("id") for c in sc.stale}
    for c in out:
        c["stale"] = c.get("id") in stale
    return {"corrections": out, "counts": rcorr.counts(out), "version": ref_version(sc.set_id, sc.item_id),
            "timed": sc.mode in ("known", "spots")}


def _place_old(sc: Scorer, start: int, end: int, spot_id) -> tuple[str, int, int, int | None]:
    """המילים הישנות של המקום — מהסרגל המקורי בשרת, לא ממה שהדף שלח."""
    if sc.mode == "spots":
        hit = next(((spot, mid) for spot, _t, mid in sc.base_truths if spot["id"] == spot_id), None)
        if hit is None:
            raise ValueError("המקום הזה לא הוכרע בשמיעה, ולכן אינו חלק מהסרגל")
        return hit[1], hit[0]["a"], hit[0]["b"], spot_id
    if not (0 <= start < end <= len(sc.base_ref)):
        raise ValueError("מקום לא תקין בסרגל")
    return " ".join(sc.base_show[start:end]), start, end, None


def _to_words(sc: Scorer):
    if sc.mode == "known":
        from relisten_rerun import reference_words
        return reference_words
    if sc.mode == "spots":
        return lambda t: key_of(t).split()
    return rc.normalise


MAX_NEW = 400


def decide_reference(set_id: str, item_id: str, body: dict) -> dict:
    """החלטה על מקום אחד בסרגל, שמירה, ספירה מחדש של כל הנוסחים, ורישום בהיסטוריה של הסרגל.

    body: decision (theirs / ours / both_wrong / pick / typed / unclear / undo), ref_start, ref_end, spot_id,
    new (המילים שנבחרו או נכתבו), certain, source, note, session, id (לביטול).
    """
    item_id = resolve_item(set_id, item_id)
    decision = body.get("decision")
    if decision not in set(rcorr.DECISIONS) | {"undo"}:
        raise ValueError("החלטה לא מוכרת")

    def change(sc, view):
        store_item, entry, remove_id = build_entry(sc, view, body)
        _old_state, _new_state, removed = rcorr.decide(set_id, store_item, entry, remove_id)
        return store_item, entry, removed

    return apply_reference_change(set_id, item_id, decision, change, str(body.get("session") or ""))


def build_entry(sc: "Scorer", view: dict, body: dict) -> tuple[str, dict | None, str | None]:
    """בקשת החלטה ← (הקלטת האחסון, ההחלטה החדשה או None, מזהה למחיקה או None). בלי לכתוב דבר.

    כשהנוסח שנבחר זהה לסרגל בספירה אבל שונה בכתיב (גרשיים, פיסוק — "צ"ג" מול "צג"), ההחלטה היא "הסרגל
    אושר", והכתיב שנבחר נשמר בשדה surface — לתצוגה בלבד. הספירה לא משתנה."""
    decision = body.get("decision")
    if decision == "undo":
        hit = next((c for c in view["corrections"] if c.get("id") == body.get("id")), None)
        if hit is None:
            raise KeyError("אין החלטה כזאת")
        return hit["item"], None, hit["id"]
    spot_id = body.get("spot_id")
    old, start, end, spot = _place_old(sc, int(body.get("ref_start") or 0), int(body.get("ref_end") or 0),
                                       None if spot_id is None else int(spot_id))
    new = re.sub(r"\s+", " ", str(body.get("new") if body.get("new") is not None else "")).strip()
    if len(new) > MAX_NEW:
        raise ValueError("הנוסח ארוך מדי")
    if decision == "unclear":
        new = old
    to_words = _to_words(sc)
    confirmed = decision != "unclear" and to_words(new) == to_words(old)
    source = re.sub(r"\s+", " ", str(body.get("source") or "")).strip()[:160] or "השוואה חיצונית"
    if spot is None:
        store_item, s_start, s_end = _storage(sc, start, end)
    else:
        store_item, s_start, s_end = sc.item_id, start, end
    entry = rcorr.make_entry(s_start, s_end, old, new, decision, source, confirmed, bool(body.get("certain")),
                             str(body.get("note") or "")[:300], spot)
    if confirmed and new and new != old:
        entry["surface"] = new
    return store_item, entry, None


def apply_reference_change(set_id: str, item_id: str, action: str, change, session: str = "") -> dict:
    """שינוי אחד בסרגל, בדרך אחת: לוח לפני, השינוי עצמו (change(sc, view) ← (הקלטת אחסון, נוסף, הוסרו)),
    ספירה מחדש של כל הנוסחים, ורישום בהיסטוריה של הסרגל. משמש להחלטה, וגם לביטול ולביצוע שוב (מרכז הבדיקות)."""
    item_id = resolve_item(set_id, item_id)
    sc = Scorer(set_id, item_id)
    before_board = _board_from(sc)
    view = corrections_view(sc)
    store_item, entry, removed = change(sc, view)
    decision = action
    body = {"session": session}
    sc_after = Scorer(set_id, item_id)
    after_board = _board_from(sc_after)
    after_view = corrections_view(sc_after)
    record = {"version": after_view["version"], "version_before": view["version"], "action": decision,
              "session": str(body.get("session") or "")[:40], "item": store_item,
              "correction": entry or (removed[0] if removed else None), "replaced": removed if entry else [],
              "counts": after_view["counts"], "words_before": before_board["words"], "words_after": after_board["words"],
              "board_before": before_board, "board_after": after_board}
    rcorr.append_history(set_id, item_id, record)
    _log_open_sessions(set_id, item_id, keep=record["session"])
    changed = sum(1 for c in after_view["corrections"] if not c.get("confirmed"))
    return {**after_view, "entry": entry, "removed": removed, "board_before": before_board, "board_after": after_board,
            "version_before": view["version"], "store_item": store_item, "diff": board_diff(before_board, after_board),
            "message": f"הסרגל תוקן ב-{changed} מקומות; כל הנוסחים נספרו מחדש."}


def set_certain(set_id: str, item_id: str, cid: str, certain: bool, session: str = "") -> dict:
    item_id = resolve_item(set_id, item_id)
    sc = Scorer(set_id, item_id)
    hit = next((c for c in corrections_view(sc)["corrections"] if c.get("id") == cid), None)
    if hit is None:
        raise KeyError("אין החלטה כזאת")
    rcorr.set_certain(set_id, hit["item"], cid, certain)
    rcorr.append_history(set_id, item_id, {"version": ref_version(set_id, item_id), "action": "certain",
                                           "session": session[:40], "id": cid, "certain": bool(certain)})
    return corrections_view(Scorer(set_id, item_id))


def ref_status(set_id: str, item_id: str, sc: Scorer | None = None) -> dict:
    """מצב הסרגל לדף: התיקונים, הספירות, הגרסה, והלוח האחרון (לפני ואחרי) מההיסטוריה."""
    item_id = resolve_item(set_id, item_id)
    out = corrections_view(sc or Scorer(set_id, item_id))
    last = next((h for h in reversed(rcorr.read_history(set_id, item_id)) if h.get("board_after")), None)
    if last and last.get("version") == out["version"]:
        changed = sum(1 for c in out["corrections"] if not c.get("confirmed"))
        out["last"] = {"stamp": last.get("stamp"), "board_before": last["board_before"],
                       "board_after": last["board_after"], "diff": board_diff(last["board_before"], last["board_after"]),
                       "message": f"הסרגל תוקן ב-{changed} מקומות; כל הנוסחים נספרו מחדש."}
    return out


# ---------- יומן הלקחים: רישום אחד לכל סבב תיקונים
def _session_summary(set_id: str, item_id: str, session: str) -> dict | None:
    hist = rcorr.read_history(set_id, item_id)
    if any(h.get("action") == "lesson-logged" and h.get("session") == session for h in hist):
        return None
    steps = [h for h in hist if h.get("session") == session and h.get("board_after")]
    if not steps:
        return None
    # מאז 08.12.2026 הספירה מחדש רצה ברקע אחרי כמה החלטות (רשומת "rescore"), וכל החלטה נרשמת לבד בלי לוח
    decided = [h for h in hist if h.get("session") == session and h.get("action") in set(rcorr.DECISIONS) | {"undo", "redo"}
               and not h.get("board_after")]
    marks = decided or steps
    acts = [h["action"] for h in marks]
    return {"first": steps[0], "last": steps[-1], "n": len(marks), "acts": acts,
            "certain": sum(1 for h in marks if (h.get("correction") or {}).get("certain") and h["action"] != "undo")}


def _holders_text(b: dict) -> str:
    parts = []
    for track, h in (b.get("holders") or {}).items():
        parts.append(f"{track}: {h['name']} {h['correct']} מתוך {b['words']} ({h['percent']}%)")
    return "; ".join(parts) or "אין שיא"


def end_session(set_id: str, item_id: str, session: str) -> dict | None:
    """רושם ביומן הלקחים את סבב התיקונים (פעם אחת לכל סבב). מחזיר את מה שנרשם, או None."""
    item_id = resolve_item(set_id, item_id)
    session = str(session or "")[:40]
    if not session:
        return None
    summary = _session_summary(set_id, item_id, session)
    if summary is None:
        return None
    first, last, acts = summary["first"], summary["last"], summary["acts"]
    title = SETS[set_id]["title"]
    named = {k: acts.count(k) for k in set(acts)}
    act_text = ", ".join(f"{rcorr.DECISIONS.get(k, 'ביטול')}: {v}" for k, v in sorted(named.items()))
    fields = {
        "hypothesis": f"בסרגל של '{title} · {item_id}' יש מקומות שבהם הסרגל עצמו טעה (למשל כשכל המנועים טעו יחד "
                      "ומילה 'מוסכמת' לא נשמעה מעולם). החלטה בשמיעה על המקומות האלה מתקנת את הסרגל.",
        "change": f"סבב של {summary['n']} החלטות בכלי ההשוואה החיצונית ({act_text}; ודאיים {summary['certain']}). "
                  f"גרסת הסרגל {first.get('version_before')} ← {last.get('version')}. הסרגל המקורי לא השתנה על הדיסק; "
                  "התיקונים בקובץ תיקוני-ייחוס.json ומולבשים בזמן הקריאה.",
        "outcome": f"מילים נספרות: {first['words_before']} ← {last['words_after']}. "
                   f"השיא לפני הסבב (על הסרגל הישן): {_holders_text(first['board_before'])}. "
                   f"השיא אחרי (כל הנוסחים נספרו מחדש מול הסרגל החדש): {_holders_text(last['board_after'])}.",
        "lesson": "ציונים מהסרגל הישן ומהסרגל החדש אינם מושווים זה לזה: כל הנוסחים נספרו מחדש והשיא נקבע מחדש על "
                  "הסרגל החדש בלבד. מדידות קודמות ביומן נשארות כפי שנמדדו על הסרגל שלהן.",
    }
    rc.add_lesson(f"תיקון-סרגל · {title} · {item_id}", fields, None)
    rc.set_last_lesson_verdict("לא הוכרע")
    rcorr.append_history(set_id, item_id, {"action": "lesson-logged", "session": session,
                                           "version": last.get("version")})
    return fields


def _log_open_sessions(set_id: str, item_id: str, keep: str) -> None:
    """סבב קודם שלא נסגר (הדף נסגר בלי סיום) נרשם ביומן כשמתחיל סבב אחר."""
    sessions = []
    for h in rcorr.read_history(set_id, item_id):
        sid = h.get("session")
        if sid and sid != keep and sid not in sessions:
            sessions.append(sid)
    for sid in sessions:
        end_session(set_id, item_id, sid)


# ===================================================================== השוואה לפי בחירה: כמה נוסחים זה מול זה
def candidates(set_id: str, item_id: str, sc: Scorer | None = None) -> list[dict]:
    """כל הנוסחים שאפשר להשוות ביניהם — אותם נוסחים שבלוח."""
    sc = sc or Scorer(set_id, item_id)
    words = sc.total
    out = []
    for r in all_rows(sc):
        if sc.mode == "spots" or r.get("text") is not None or r.get("version") is not None:
            out.append({"name": r["name"], "kind": r["kind"], "track": r["track"], "percent": r["percent"],
                        "counted": r["words"] == words})
    out.sort(key=lambda r: -(r["percent"] or 0))
    return out


def _cand_words(sc: Scorer, row: dict) -> tuple[list[str], list[str]]:
    """(מילים מנורמלות ליישור, מילים לתצוגה) של נוסח — באותה שיטה שבה הוא נספר."""
    if sc.mode == "known":
        surface = row.get("version") or [w for w in (row.get("text") or "").split() if sc._norm(w)]
        return sc._words_norm(surface), surface
    text = row.get("text") or ""
    return rc.normalise(text), display_words(text)


def multi_places(set_id: str, item_id: str, names: list[str]) -> dict:
    """המקומות שבהם הנוסחים שנבחרו שונים זה מזה, מעוגנים לרשימת המילים של הסרגל המקורי, לפי סדר הזמן."""
    item_id = resolve_item(set_id, item_id)
    sc = Scorer(set_id, item_id)
    rows = {r["name"]: r for r in all_rows(sc)}
    chosen = [rows[n] for n in dict.fromkeys(names) if n in rows]
    if len(chosen) < 2:
        raise ValueError("צריך לבחור לפחות שני נוסחים")
    places = []
    if sc.mode == "spots":
        texts = {}
        for r in chosen:
            if r.get("text"):
                texts[r["name"]] = sc.ext_spot_texts(r["text"], sc.base_truths)
            else:
                texts[r["name"]] = [next((v["text"] for v in spot["variants"] if r["name"] in v["who"]), "")
                                    for spot, _t, _m in sc.base_truths]
        for i, (spot, _truth, mid) in enumerate(sc.base_truths):
            readings = {r["name"]: texts[r["name"]][i] for r in chosen}
            groups = _group(readings, key_of)
            if len(groups) < 2:
                continue
            places.append({"spot": spot["id"] + 1, "spot_id": spot["id"], "ref_start": spot["a"], "ref_end": spot["b"],
                           "before": spot.get("before", ""), "truth": mid, "after": spot.get("after", ""),
                           "readings": groups, "t0": spot.get("start"), "t1": spot.get("end"), "known": True})
    else:
        engine = "difflib" if sc.mode == "known" else "lev"
        ref, show = sc.base_ref, sc.base_show
        n = len(ref)
        status = []
        for r in chosen:
            norm_w, surf = _cand_words(sc, r)
            ok, lo, hi = _word_status(ref, norm_w, engine)
            status.append((r["name"], norm_w, surf, ok, lo, hi))
        differ = []
        for i in range(n):
            keys = set()
            for _name, norm_w, _surf, ok, lo, hi in status:
                keys.add("=" if ok[i] and hi[i] - lo[i] == 1 else " ".join(norm_w[lo[i]:hi[i]]))
            differ.append(len(keys) > 1)
        for s, e in _spans(differ):
            readings, by_norm = {}, {}
            for name, norm_w, surf, _ok, lo, hi in status:
                a, b = min(lo[s:e]), max(hi[s:e])
                readings[name] = " ".join(surf[a:b])
                by_norm[name] = " ".join(norm_w[a:b])
            groups = _group(readings, None, by_norm)
            if len(groups) < 2:
                continue
            t0, t1 = _window(sc.times, s, e)
            places.append({"ref_start": s, "ref_end": e, "ctx_start": max(0, s - CTX_SHOW), "ctx_words": list(show[max(0, s - CTX_SHOW):e + CTX_SHOW]),
                           "before": " ".join(show[max(0, s - 4):s]),
                           "truth": " ".join(show[s:e]), "after": " ".join(show[e:e + 4]), "readings": groups,
                           "t0": t0, "t1": t1, "known": all(sc.base_known[s:e])})
    # דרגת חומרה לכל מקום (scripts/lab/severity.py): 1 הכי חמור ... 3 קל, 0 לא מהותי (פסיק, קו, כתיב). סיווג בלבד.
    try:
        from severity import classify
        for p in places:
            p["severity"] = classify([g["text"] for g in p["readings"]])
    except Exception as err:  # noqa: BLE001 — בלי סיווג הדף עובד כמו קודם
        print(f"  ⚠️ severity: {err}")
    view = corrections_view(sc)
    return {"places": places, "names": [r["name"] for r in chosen], "timed": sc.mode in ("known", "spots"),
            **view}


def _group(readings: dict, key, by_key: dict | None = None) -> list[dict]:
    """נוסחים זהים מקובצים יחד, עם שמות הנוסחים."""
    groups: dict = {}
    for name, text in readings.items():
        k = by_key[name] if by_key is not None else key(text)
        g = groups.setdefault(k, {"text": text, "names": []})
        g["names"].append(name)
    return sorted(groups.values(), key=lambda g: -len(g["names"]))


# ===================================================================== תיקון מילה: הצעות מכל הנוסחים
_ALIGN: dict = {}           # (מבחן, הקלטה) ← (חותמת הנתונים, יישורים) — היישור מול הסרגל המקורי אינו תלוי בתיקונים


def _data_stamp(set_id: str, item_id: str) -> tuple:
    """חותמת זולה של הנתונים שהנוסחים נבנים מהם: אם קובץ נוסף או השתנה — היישור מחושב מחדש."""
    pats = [os.path.join(STORE, set_id, item_id, "*.json")]
    if set_id in KNOWN_LESSONS:
        lesson = KNOWN_LESSONS[set_id]
        pats += [os.path.join(f, "*") for f in [lesson_folder(set_id), *lesson_more(set_id)]]
        if lesson["lab"]:
            pats.append(os.path.join(BP, "prompt-lab", lesson["lab"], "*", "output.txt"))
    elif set_id == "clean-gemara":
        pats += [os.path.join(BP, item_id, "*")]
    elif set_id == "plain-30":
        pats += [os.path.join(BP, "server-checks", "*.json")]
    else:
        pats += [os.path.join(BP, "daf-yomi" if set_id == "daf-yomi" else "daf-yomi-unseen", "runs", "*", item_id + ".json"),
                 os.path.join(CONFIRM_DIR, f"{set_id}__{item_id}", "*", "output.txt")]
    out = []
    for pat in pats:
        for p in glob.glob(pat):
            try:
                out.append((p, os.path.getmtime(p)))
            except OSError:
                continue
    return tuple(sorted(out))


def _alignments(set_id: str, item_id: str) -> dict:
    """לכל נוסח: איך הוא מתיישר לרשימת המילים של הסרגל המקורי (אותו יישור כמו בדוגמאות)."""
    stamp = _data_stamp(set_id, item_id)
    hit = _ALIGN.get((set_id, item_id))
    if hit and hit[0] == stamp:
        return hit[1]
    sc = Scorer(set_id, item_id)
    out = {"sc": sc, "cands": []}
    if sc.mode != "spots":
        engine = "difflib" if sc.mode == "known" else "lev"
        for r in all_rows(sc):
            if r.get("text") is None and r.get("version") is None:
                continue
            norm_w, surf = _cand_words(sc, r)
            ok, lo, hi = _word_status(sc.base_ref, norm_w, engine)
            out["cands"].append((r["name"], norm_w, surf, lo, hi))
    else:
        for r in all_rows(sc):
            if r.get("text"):
                texts = sc.ext_spot_texts(r["text"], sc.base_truths)
            else:
                texts = [next((v["text"] for v in spot["variants"] if r["name"] in v["who"]), None)
                         for spot, _t, _m in sc.base_truths]
            out["cands"].append((r["name"], texts))
    _ALIGN[(set_id, item_id)] = (stamp, out)
    return out


def suggest(set_id: str, item_id: str, start: int | None = None, end: int | None = None, spot_id=None) -> dict:
    """מקום בסרגל (מילה או כמה מילים, גם מחוץ לכל מקום ברשימות): מה כתוב בסרגל, מה כתוב בו עכשיו
    אחרי תיקונים, ומה כתב בו כל נוסח של ההקלטה — מקובץ, הנפוץ ראשון.

    טווח שחופף לתיקון קיים מתרחב לכל התיקון, כדי ששמירה לא תמחק חלק מהחלטה קודמת.
    """
    item_id = resolve_item(set_id, item_id)
    al = _alignments(set_id, item_id)
    sc = al["sc"]
    corrs = corrections_view(sc)["corrections"]        # התיקונים נקראים מהקובץ בכל קריאה
    if sc.mode == "spots":
        idx = next((i for i, (spot, _t, _m) in enumerate(sc.base_truths) if spot["id"] == spot_id), None)
        if idx is None:
            raise ValueError("המקום הזה לא הוכרע בשמיעה, ולכן אינו חלק מהסרגל")
        spot, _truth, old = sc.base_truths[idx]
        existing = [c for c in corrs if c.get("spot") == spot_id]
        current = old if not existing or existing[0].get("excluded") or existing[0].get("confirmed") else existing[0]["new"]
        readings = {name: texts[idx] for name, texts in al["cands"] if texts[idx] is not None}
        start, end, t0, t1 = spot["a"], spot["b"], spot.get("start"), spot.get("end")
        to_key = key_of
    else:
        n = len(sc.base_ref)
        start, end = int(start), int(end)
        if not (0 <= start < end <= n) or end - start > 12:
            raise ValueError("טווח מילים לא תקין (עד 12 מילים)")
        existing = [c for c in corrs if c.get("spot") is None and c["ref_start"] < end and start < c["ref_end"]]
        for c in existing:
            start, end = min(start, c["ref_start"]), max(end, c["ref_end"])
        old = " ".join(sc.base_show[start:end])
        parts, i = [], start
        for c in sorted(existing, key=lambda c: c["ref_start"]):
            parts += sc.base_show[i:c["ref_start"]]
            parts += sc.base_show[c["ref_start"]:c["ref_end"]] if c.get("excluded") or c.get("confirmed") else \
                [w for w in (c.get("new") or "").split()]
            i = c["ref_end"]
        parts += sc.base_show[i:end]
        current = " ".join(parts)
        readings = {name: " ".join(surf[min(lo[start:end]):max(hi[start:end])]) for name, _n, surf, lo, hi in al["cands"]}
        t0, t1 = _window(sc.times, start, end)
        to_word = _to_words(sc)

        def to_key(t):
            return " ".join(to_word(t or ""))
    groups: dict = {}
    for name, text in readings.items():
        g = groups.setdefault(to_key(text), {"text": text, "names": []})
        g["names"].append(name)
    old_key = to_key(old)
    out = sorted(({**g, "count": len(g["names"]), "is_ref": k == old_key} for k, g in groups.items()),
                 key=lambda g: (-g["count"], not g["is_ref"]))
    exact = existing[0] if len(existing) == 1 and existing[0]["ref_start"] == start and existing[0]["ref_end"] == end else None
    return {"ref_start": start, "ref_end": end, "spot_id": spot_id if sc.mode == "spots" else None, "old": old,
            "current": current, "readings": out, "existing": [c["id"] for c in existing],
            "exact": exact, "t0": t0, "t1": t1}


# ===================================================================== שמירה ויומן הלקחים
def _safe(name: str) -> str:
    name = re.sub(r"[^\w֐-׿\-. ]", "", name or "").strip().replace(" ", "-")
    return name[:60] or "ללא-שם"


def save(set_id: str, item_id: str, text: str, source: str, overlap: bool, result: dict, fmt: str = "",
         log_lesson: bool = True) -> str:
    item_id = resolve_item(set_id, item_id)
    folder = os.path.join(STORE, set_id, item_id)
    os.makedirs(folder, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    path = os.path.join(folder, time.strftime("%Y%m%d-%H%M%S") + "-" + _safe(source) + ".json")
    slim = {k: v for k, v in result.items() if k != "engines"}
    slim["engines_top"] = (result.get("engines") or [])[:15]
    with io.open(path, "w", encoding="utf-8") as fh:
        json.dump({"stamp": stamp, "set": set_id, "item": item_id, "source": source, "overlap": bool(overlap),
                   "overlap_why": SETS[set_id]["overlap_why"] if overlap else "", "format": fmt,
                   "text": text, "result": slim}, fh, ensure_ascii=False, indent=1)
    if log_lesson:
        log_to_lessons(set_id, item_id, source, overlap, result)
    return path


def log_to_lessons(set_id, item_id, source, overlap, result):
    """כמו regression_check.py --lesson: השערה, שינוי, תוצאה, לקח ופסיקה — בעברית."""
    title = SETS[set_id]["title"]
    v = result.get("verdict") or {}
    if result.get("correct") is None:
        outcome = "אין עדיין הכרעות בשמיעה בשיעור הזה, ולכן אין ציון. הטקסט נשמר להשוואה מאוחרת."
    else:
        outcome = f"{result['correct']} מתוך {result['words']} {result['unit']} ({result['percent']}%)."
        if v.get("holder"):
            outcome += (f" מול השיא של כל הזמנים בהקלטה ({v['holder']}, {v['holder_correct']} מתוך {result['words']}):"
                        f" {v['verdict']}, הפרש {v['delta']:+}, רעש {v['noise']}.")
        else:
            outcome += f" {v.get('verdict', FIRST)}."
        if result.get("best_ours"):
            b = result["best_ours"]
            outcome += f" המנוע הטוב שלנו ({b['name']}): {b['correct']}; הפרש {b['delta']:+}, רעש {b['noise']}."
    learned = ("בסיכון לחפיפה — ייתכן שהשירות התאמן על ההקלטה; לא נכנס לשיא. " if overlap else "") + \
        "מדידה של שירות חיצוני, באותו סרגל שבו נמדדים המנועים שלנו על ההקלטה הזאת."
    fields = {"hypothesis": f"לבדוק אם {source} מתמלל את '{title} · {item_id}' טוב יותר מהמנועים שלנו.",
              "change": f"תמלול חיצוני של {source} הוגש בכלי ההשוואה החיצונית (external_compare.py).",
              "outcome": outcome, "lesson": learned}
    rc.add_lesson(f"השוואה-חיצונית · {source} · {title} · {item_id}", fields, None)
    rc.set_last_lesson_verdict("לא הוכרע")


# ===================================================================== שורת הפקודה
def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    ap = argparse.ArgumentParser(description="השוואת תמלול חיצוני מול המנועים שלנו")
    ap.add_argument("--list", action="store_true", help="רשימת המבחנים וההקלטות")
    ap.add_argument("--set", choices=list(SETS))
    ap.add_argument("--item")
    ap.add_argument("--file", help="קובץ התמלול (טקסט, וורד, כתוביות, ג'ייסון)")
    ap.add_argument("--source", default="", help="שם השירות")
    ap.add_argument("--overlap", choices=("yes", "no", "default"), default="default",
                    help="האם ייתכן שהשירות התאמן על ההקלטה (ברירת מחדל לפי המבחן)")
    ap.add_argument("--dry-run", action="store_true", help="בלי שמירה בהיסטוריה ובלי יומן הלקחים (לבדיקת הכלי)")
    args = ap.parse_args()
    if args.list:
        for sid, meta in SETS.items():
            print(f"{sid}: {meta['title']}")
            for it in list_items(sid):
                print(f"    {it['id']}   {it['title']}")
        return 0
    if not (args.set and args.item and args.file and args.source):
        ap.error("צריך --set, --item, --file ו---source")
    with open(args.file, "rb") as fh:
        parsed = parse_input(fh.read(), args.file)
    overlap = None if args.overlap == "default" else args.overlap == "yes"
    res = score(args.set, args.item, parsed["text"], args.source, overlap, parsed["segments"])
    if res["correct"] is None:
        print("\n".join(res["notes"]))
    else:
        print(f"{args.source}: {res['correct']} מתוך {res['words']} {res['unit']} = {res['percent']}% "
              f"(טווח {res['ci'][0]}–{res['ci'][1]})")
        for v in res["verdicts"]:
            print(f"  מול השיא ({v['track']}): {v['verdict']}" + (f" — השיא {v['holder']} {v['holder_correct']}, "
                                                                 f"הפרש {v['delta']:+}, רעש {v['noise']}" if v.get("holder") else ""))
        for r in res["engines"][:12]:
            print(f"    {r['percent']:6.2f}%  {r['correct']:>6} מתוך {r['words']:<6} {r['name']}")
        for n in res["notes"]:
            print("  * " + n)
    if args.dry_run:
        print("ניסיון בלבד — לא נשמר ולא נרשם ביומן.")
        return 0
    path = save(args.set, args.item, parsed["text"], args.source, res["overlap"] if res.get("correct") is not None
                else bool(overlap), res, parsed["format"])
    print(f"נשמר: {path}\nנרשם ביומן הלקחים.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
