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

import regression_check as rc  # noqa: E402
from lesson_benchmark import score_words  # noqa: E402
from record_judge import (CORRECTION_TRACK, ENGINE_TRACK, FIRST, judge_one, noise_in_words,  # noqa: E402
                          record_holder, track_of)
from rapidfuzz.distance import Levenshtein  # noqa: E402

BP = os.path.join(HERE, "benchmark_private")
STORE = os.path.join(BP, "external-compare")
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
    if set_id == "zilberman":
        return [{"id": "lesson", "title": "שיעור זילברמן · 34 דקות"}]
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
    if set_id == "zilberman":
        p = os.path.join(ZIL_OLD, "זילברמן-34-דקות.mp3")
        return p if os.path.exists(p) else None
    if set_id == "clean-gemara":
        p = os.path.join(BP, item_id, "audio.mp3")
        return p if os.path.exists(p) else None
    return None


# ===================================================================== הסרגלים — מהכלים הקיימים
def _row(name, correct, words, stamp, track=ENGINE_TRACK, kind="ours", overlap=False, stored=None, note=""):
    return {"name": name, "correct": int(correct), "words": int(words),
            "percent": round(100 * correct / words, 2) if words else 0.0, "stamp": stamp, "track": track,
            "kind": kind, "overlap": overlap, "stored": stored, "note": note}


def _kind(name: str) -> str:
    return "external-before" if EXTERNAL_NAME.search(name) else "ours"


class Scorer:
    """סרגל אחד להקלטה אחת: ref ופונקציית ספירה, והמנועים שלנו נספרים באותה פונקציה."""

    def __init__(self, set_id: str, item_id: str):
        self.set_id, self.item_id = set_id, resolve_item(set_id, item_id)
        self.unit = SETS[set_id]["unit"]
        self.notes: list[str] = []
        getattr(self, "_init_" + set_id.replace("-", "_"))()
        if SETS[set_id]["overlap"]:          # שירות חיצוני שנמדד בעבר על חומר ציבורי — גם הוא בסיכון לחפיפה
            for r in self.rows:
                if r["kind"] == "external-before":
                    r["overlap"] = True

    # ---------- 11 השיעורים ו-3 דקות: normalise + score_words מול טקסט נכון
    def _init_gold(self, folder: str, runs_glob: str, raw_parts: dict | None = None):
        raw = io.open(os.path.join(folder, self.item_id + ".txt"), encoding="utf-8").read()
        self.ref, self.ref_show = rc.normalise(raw), display_words(raw)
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
            s = score_words(self.ref, rc.normalise(d["text"]))
            stored = (d.get("score") or {}).get("correct")
            rows.append(_row(run, s["correct"], s["words"], os.path.getmtime(path), track_of(d.get("fields")),
                             _kind(run), bool(PORTAL_NAME.search(run)), stored))
            rows[-1]["text"] = d["text"]
        for raw, label in (raw_parts or {}).items():
            parts = sorted(glob.glob(os.path.join(BP, "gemini35", raw, self.item_id + "--*.json")))
            if len(parts) != 6:
                continue
            text = " ".join(_json(p).get("text") or "" for p in parts)
            s = score_words(self.ref, rc.normalise(text))
            rows.append(_row(label, s["correct"], s["words"], max(os.path.getmtime(p) for p in parts),
                             ENGINE_TRACK, "external-before", True))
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
        s = score_words(self.ref, rc.normalise(text))
        return {"correct": s["correct"], "words": s["words"], "detail": s}

    # ---------- 30 הקטעים: normalise + count_correct לכל קטע
    def _init_plain_30(self):
        clips = _plain_clips()
        if self.item_id != "all":
            clips = [c for c in clips if c["name"] == self.item_id]
        self.clips = [(c["name"], rc.normalise(c["text"])) for c in clips]
        self.ref = [w for _, r in self.clips for w in r]
        self.ref_show = [w for c in clips for w in display_words(c["text"])]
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
                s = score_words(self.ref, rc.normalise(" ".join(run["texts"])))
                correct = s["correct"]
            else:
                correct = sum(rc.count_correct(r, rc.normalise(t)) for (_, r), t in zip(self.clips, run["texts"]))
            rows.append(_row(run["name"], correct, len(self.ref), run["stamp"], ENGINE_TRACK, _kind(run["name"]),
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
            s = score_words(self.ref, rc.normalise(" ".join(text.split())))
            return {"correct": s["correct"], "words": s["words"], "detail": s, "split": False}
        correct = sum(rc.count_correct(r, rc.normalise(t)) for (_, r), t in zip(self.clips, parts))
        return {"correct": correct, "words": len(self.ref), "split": True, "parts": parts}

    # ---------- זילברמן: known_reference + score_known
    def _init_zilberman(self):
        from relisten_rerun import known_reference, score_known, words_norm
        from listen_compare import load_versions
        self._known_fn, self._words_norm = score_known, words_norm
        self.reference = known_reference(ZIL_OLD, ZIL_UNTIL)
        self.known_total = sum(k for _, k in self.reference)
        self.ref = [w for w, _ in self.reference]
        self.mode = "known"
        saved = _json(os.path.join(ZIL_OLD, "החלטות-שמורות.json"))
        data = _json(os.path.join(ZIL_OLD, "השוואה.json"))
        bulk = set(((saved.get("meta") or {}).get("bulk") or {}).keys())
        decided = sum(1 for k, v in (saved.get("decisions") or {}).items() if v not in (None, "unclear") and k not in bulk)
        self.decided = {"decided": decided, "total": len(data["spots"])}
        rows, seen = [], set()
        for folder in (ZIL_NEW, ZIL_OLD):
            words, _ = load_versions(folder, ZIL_UNTIL)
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
        self.rows = rows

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

    def ext_spot_texts(self, text: str) -> list[str | None]:
        """מה הנוסח החיצוני כתב בכל מקום שהוכרע (None — לא ניתן ליישר)."""
        from listen_compare import boundary_map
        ext = [w for w in text.split() if self._norm(w)]
        bmap, _ = boundary_map(self.main, ext)
        out = []
        for spot, _truth, _mid in self.truths:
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
    if len(items) <= k:
        return items
    step = len(items) / k
    return [items[int(i * step)] for i in range(k)]


def display_words(text: str) -> list[str]:
    """אותן מילים בדיוק כמו normalise (אותו מספר ואותו סדר), אבל עם אותיות סופיות — לתצוגה בלבד."""
    text = unicodedata.normalize("NFC", text or "")
    text = rc.NIKUD.sub("", text)
    text = re.sub(r"[^א-תA-Za-z0-9\s]", " ", text)
    return [w for w in text.split() if w]


def word_examples(ref, ext, ours, engine="lev", known=None, k=10, ctx=4, show=None) -> dict:
    """show: (מילות הייחוס, מילות החיצוני, מילות שלנו) לתצוגה — באותו אורך כמו הרשימות שמיושרות."""
    ok_e, lo_e, hi_e = _word_status(ref, ext, engine)
    ok_o, lo_o, hi_o = _word_status(ref, ours, engine)
    known = known or [True] * len(ref)
    sr, se, so = show or (ref, ext, ours)

    def place(s, e):
        return {"before": " ".join(sr[max(0, s - ctx):s]), "truth": " ".join(sr[s:e]),
                "after": " ".join(sr[e:e + ctx]),
                "theirs": " ".join(se[min(lo_e[s:e]):max(hi_e[s:e])]) or "(חסר)",
                "ours": " ".join(so[min(lo_o[s:e]):max(hi_o[s:e])]) or "(חסר)"}
    they = _spans([known[i] and ok_e[i] and not ok_o[i] for i in range(len(ref))])
    we = _spans([known[i] and ok_o[i] and not ok_e[i] for i in range(len(ref))])
    return {"they_right": [place(s, e) for s, e in _pick(they, k)], "we_right": [place(s, e) for s, e in _pick(we, k)],
            "they_right_total": len(they), "we_right_total": len(we)}


def examples_for(sc: Scorer, text: str, segments, ours_row: dict, k: int = 10) -> dict:
    if sc.mode == "gold" or sc.mode == "clips":
        ext_t, ours_t = " ".join(text.split()), ours_row["text"]
        show = (sc.ref_show, display_words(ext_t), display_words(ours_t))
        return word_examples(sc.ref, rc.normalise(ext_t), rc.normalise(ours_t), "lev", None, k, show=show)
    if sc.mode == "known":
        ext = sc._words_norm([w for w in text.split() if sc._norm(w)])
        return word_examples(sc.ref, ext, sc._words_norm(ours_row["version"]), "difflib",
                             [kn for _, kn in sc.reference], k)
    # מקומות שהוכרעו
    texts = sc.ext_spot_texts(text)
    they, we = [], []
    for (spot, truth, mid), t in zip(sc.truths, texts):
        v = next((x for x in spot["variants"] if ours_row["name"] in x["who"]), None)
        ours_ok = bool(v and key_of(v["text"]) == truth)
        ext_ok = t is not None and key_of(t) == truth
        place = {"before": spot.get("before", ""), "truth": mid, "after": spot.get("after", ""),
                 "theirs": t if t is not None else "(לא התיישר)", "ours": v["text"] if v else "(חסר)",
                 "spot": spot["id"] + 1, "start": spot.get("start")}
        if ext_ok and not ours_ok:
            they.append(place)
        elif ours_ok and not ext_ok:
            we.append(place)
    return {"they_right": _pick(they, k), "we_right": _pick(we, k), "they_right_total": len(they),
            "we_right_total": len(we)}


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
    rows = list(sc.rows)
    # השוואות חיצוניות קודמות על אותה הקלטה (לא בסיכון לחפיפה) נכנסות לטבלה ולמאגר השיא
    for h in _history_rows(set_id, item_id):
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
    ex = examples_for(sc, text, segments, vs, k) if vs else {"they_right": [], "we_right": []}
    ex["vs"] = vs["name"] if vs else None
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


def ours_table(set_id: str, item_id: str) -> dict:
    """המנועים שלנו על ההקלטה, בלי טקסט חיצוני (לדף ההקלטה לפני ההגשה)."""
    sc = Scorer(set_id, item_id)
    words = len(sc.truths) if sc.mode == "spots" else (sc.known_total if sc.mode == "known" else len(sc.ref))
    rows = sorted([{k: r.get(k) for k in ("name", "correct", "words", "percent", "kind", "track", "overlap", "note")}
                   for r in sc.rows if r["words"] == words], key=lambda r: -r["correct"])
    return {"rows": rows, "words": words, "unit": sc.unit, "decided": getattr(sc, "decided", None)}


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
