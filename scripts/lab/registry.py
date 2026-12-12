# -*- coding: utf-8 -*-
"""מאגר התוצאות האחד של מרכז הבדיקות (08.12.2026).

הרעיון: כל בדיקה בפרויקט היא אותה פעולה. טקסט מועמד (של המנוע שלנו, של המנוע + תיקון של קלוד בגרסת
הנחיה מסוימת, של שירות חיצוני, או שילוב של כמה תמלולים) של הקלטה אחת במבחן אחד נספר מול הטקסט הנכון של
אותה הקלטה, בסרגל של המבחן, ונשפט מול השיא של כל הזמנים (record_judge).

הקובץ benchmark_private/lab/registry.jsonl — שורה לכל מועמד, רק מוסיפים, אף פעם לא מוחקים ולא משנים.
הטקסטים עצמם לא מועתקים: כל רשומה מצביעה על הקובץ הקיים.

רשומה:
    id                  מזהה קבוע (מאותו מועמד, אותה הקלטה ואותו טקסט — תמיד אותו מזהה; רישום כפול לא נוצר)
    set, item           המבחן וההקלטה
    candidate           שם המועמד (שם הריצה / השירות)
    kind                engine | correction | external | combo
    track               "מנוע לבדו" או "מנוע + תיקון" — שני מסלולים שלא מושווים זה לזה
    model               מזהה המנוע (או מודל התיקון)
    prompt              גרסת ההנחיה (לתיקון): שם וטביעה
    base                ממה תוקן (לתיקון)
    cost                דולרים, אם ידוע
    created_at          מתי נוצר הטקסט
    registered_at       מתי נרשם במאגר
    text                מצביע לטקסט: {"path": ...} ועוד שדות לפי הצורך (clip / parts / until / field)
    text_sha            טביעת הטקסט שנספר
    reference_version   טביעת הטקסט הנכון שמולו נספר
    score               {correct, total, percent, errors, detail?}
    verdict             פסיקה מול השיא שהיה לפניו (record_judge), ומי החזיק בשיא
    overlap_risk        ייתכן שהמנוע התאמן על ההקלטה — מוצג, אבל לא נכנס לשיא
    not_for_record      סיבה אחרת שהמדידה מוצגת אבל לא נכנסת לשיא (למשל מדידה מוחלשת), עם הסבר
    origin              מאיפה יובא: {"location": ..., "file": ...}, ועוד מקומות שבהם נמצא אותו טקסט בדיוק
    stored              הציון שנשמר במקור (אם היה) — להשוואת זהות
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import time
from collections import defaultdict

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(HERE, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(HERE, "scripts"))

from record_judge import (CORRECTION_TRACK, ENGINE_TRACK, FIRST, judge_one,  # noqa: E402
                          noise_in_words, record_holder)

LAB_DIR = os.path.join(HERE, "benchmark_private", "lab")
REGISTRY_PATH = os.path.join(LAB_DIR, "registry.jsonl")

KINDS = ("engine", "correction", "external", "combo")
KIND_HE = {"engine": "המנוע שלנו", "correction": "מנוע + תיקון", "external": "שירות חיצוני", "combo": "שילוב"}
TRACK_OF_KIND = {"engine": ENGINE_TRACK, "external": ENGINE_TRACK, "correction": CORRECTION_TRACK,
                 "combo": CORRECTION_TRACK}

SETS = {
    "daf-yomi": {"title": "11 השיעורים", "unit": "מילים"},
    "daf-yomi-unseen": {"title": "27 שיעורים שהמנוע לא ראה", "unit": "מילים"},
    "daf-yomi-test24": {"title": "המבחן הגדול", "unit": "מילים"},
    "plain-30": {"title": "עברית רגילה · 30 קטעים", "unit": "מילים"},
    "zilberman": {"title": "שיעור זילברמן", "unit": "מילים ידועות"},
    "shapira": {"title": "שיעור רבי משה שפירא · חנוכה", "unit": "מילים ידועות"},
    "clean-gemara": {"title": "5 שיעורי גמרא נקיים", "unit": "מקומות שהוכרעו"},
}
# "גמרא, 3 דקות" בכלי ההשוואה החיצונית = שלוש הקלטות מתוך 27 השיעורים שלא נראו (אותו טקסט נכון בדיוק)
SET_ALIASES = {"gemara-3min": "daf-yomi-unseen"}

REQUIRED = ("set", "item", "candidate", "kind", "score", "reference_version", "created_at")


def canonical_set(set_id: str | None) -> str | None:
    return SET_ALIASES.get(set_id, set_id) if set_id else set_id


def entry_id(set_id: str, item: str, candidate: str, text_sha: str) -> str:
    key = json.dumps([canonical_set(set_id), item, candidate, text_sha], ensure_ascii=False)
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def counts_for_record(e: dict) -> bool:
    """בסיכון לחפיפה, או מסומן במפורש כלא נספר — מוצג בלוח, אבל לא מחזיק ולא מזיז את השיא."""
    return not e.get("overlap_risk") and not e.get("not_for_record")


def _row_of(e: dict) -> dict:
    return {"correct": e["score"]["correct"], "words": e["score"]["total"], "entry": e}


class Registry:
    """המאגר: קובץ שרק מוסיפים אליו, ואינדקס בזיכרון."""

    def __init__(self, path: str = REGISTRY_PATH):
        self.path = path
        self.entries: list[dict] = []
        self.by_id: dict[str, dict] = {}
        self._by_key: dict[tuple, list[dict]] = defaultdict(list)
        self.bad_lines = 0
        if os.path.exists(path):
            with io.open(path, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        self._index(json.loads(line))
                    except (ValueError, KeyError, TypeError):
                        self.bad_lines += 1

    # ------------------------------------------------------------ פנימי
    def _index(self, e: dict) -> None:
        if e["id"] in self.by_id:
            return
        self.entries.append(e)
        self.by_id[e["id"]] = e
        self._by_key[(e["set"], e["item"])].append(e)

    def current_reference(self, set_id: str, item: str) -> str | None:
        """גרסת הייחוס העדכנית של ההקלטה: זו של הרשומה האחרונה שנרשמה."""
        rows = self._by_key.get((canonical_set(set_id), item)) or []
        return rows[-1]["reference_version"] if rows else None

    # ------------------------------------------------------------ הוספה
    def add(self, entry: dict, judge: bool = True) -> dict:
        """מוסיף מועמד (אם עוד לא קיים) ומחזיר את הרשומה. אותו מועמד פעמיים — לא נרשם שוב."""
        e = dict(entry)
        missing = [k for k in REQUIRED if e.get(k) in (None, "")]
        if missing:
            raise ValueError("חסרים שדות חובה: " + ", ".join(missing))
        if e["kind"] not in KINDS:
            raise ValueError(f"סוג מועמד לא מוכר: {e['kind']}")
        e["set"] = canonical_set(e["set"])
        score = e["score"]
        if not isinstance(score.get("correct"), int) or not isinstance(score.get("total"), int):
            raise ValueError("הציון חייב לכלול correct ו-total כמספרים שלמים")
        if not 0 <= score["correct"] <= score["total"]:
            raise ValueError("ציון לא אפשרי: יותר נכונות מהסך")
        score.setdefault("errors", score["total"] - score["correct"])
        score.setdefault("percent", round(100.0 * score["correct"] / score["total"], 2) if score["total"] else 0.0)
        e.setdefault("track", TRACK_OF_KIND[e["kind"]])
        e.setdefault("overlap_risk", False)
        e.setdefault("text_sha", "")
        e["id"] = e.get("id") or entry_id(e["set"], e["item"], e["candidate"], e["text_sha"])
        if e["id"] in self.by_id:
            return self.by_id[e["id"]]
        e.setdefault("registered_at", now_iso())
        if judge and "verdict" not in e:
            e["verdict"] = self.judge(e)
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with io.open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
        self._index(e)
        return e

    # ------------------------------------------------------------ פסיקה מול השיא
    def _pool(self, set_id, item, track, reference_version, total, before: str | None = None) -> list[dict]:
        rows = [e for e in self._by_key.get((canonical_set(set_id), item)) or []
                if e["track"] == track and counts_for_record(e) and e["reference_version"] == reference_version
                and e["score"]["total"] == total and (before is None or e["created_at"] <= before)]
        return sorted(rows, key=lambda e: (e["created_at"], e["registered_at"]))

    def judge(self, e: dict) -> dict:
        """הפסיקה של מועמד מול השיא שהיה לפניו (באותה הקלטה, אותו מסלול, אותה גרסת ייחוס)."""
        pool = self._pool(e["set"], e["item"], e.get("track") or TRACK_OF_KIND[e["kind"]], e["reference_version"],
                          e["score"]["total"], e["created_at"])
        holder = record_holder([_row_of(x) for x in pool])
        j = judge_one(e["score"]["correct"], e["score"]["total"], holder["correct"] if holder else None)
        j["holder"] = holder["entry"]["candidate"] if holder else None
        j["holder_id"] = holder["entry"]["id"] if holder else None
        j["counts_for_record"] = counts_for_record(e)
        return j

    # ------------------------------------------------------------ שאילתות
    def query(self, set=None, item=None, kind=None, candidate=None, track=None, origin=None,  # noqa: A002
              overlap=None, reference_version=None) -> list[dict]:
        set_id = canonical_set(set)
        rows = self._by_key.get((set_id, item), []) if set_id and item else self.entries
        out = []
        for e in rows:
            if set_id and e["set"] != set_id:
                continue
            if item and e["item"] != item:
                continue
            if kind and e["kind"] not in ((kind,) if isinstance(kind, str) else tuple(kind)):
                continue
            if candidate and e["candidate"] != candidate:
                continue
            if track and e["track"] != track:
                continue
            if origin and (e.get("origin") or {}).get("location") != origin:
                continue
            if overlap is not None and bool(e.get("overlap_risk")) != overlap:
                continue
            if reference_version and e["reference_version"] != reference_version:
                continue
            out.append(e)
        return out

    def items_of(self, set_id: str) -> list[str]:
        set_id = canonical_set(set_id)
        return sorted({k[1] for k in self._by_key if k[0] == set_id})

    def _current(self, set_id: str, item: str) -> list[dict]:
        ref = self.current_reference(set_id, item)
        return [e for e in self._by_key.get((canonical_set(set_id), item)) or [] if e["reference_version"] == ref]

    def _aggregate(self, set_id: str, items: list[str] | None = None) -> list[dict]:
        """מועמדים שכיסו את כל ההקלטות במבחן: סכום הנכונות וסכום המילים (רק מול גרסת הייחוס העדכנית)."""
        items = items or self.items_of(set_id)
        per: dict[tuple, dict] = {}
        for item in items:
            for e in self._current(set_id, item):
                key = (e["candidate"], e["track"])
                agg = per.setdefault(key, {"candidate": e["candidate"], "track": e["track"], "kind": e["kind"],
                                           "set": canonical_set(set_id), "item": None, "items": {}, "overlap_risk": False,
                                           "not_for_record": None,
                                           "created_at": "", "cost": 0.0, "model": e.get("model")})
                if item in agg["items"]:
                    continue
                agg["items"][item] = e
                agg["overlap_risk"] = agg["overlap_risk"] or bool(e.get("overlap_risk"))
                agg["not_for_record"] = agg["not_for_record"] or e.get("not_for_record")
                agg["created_at"] = max(agg["created_at"], e["created_at"])
                agg["cost"] = (agg["cost"] or 0) + (e.get("cost") or 0)
        out = []
        for agg in per.values():
            if len(agg["items"]) != len(items):
                continue
            correct = sum(e["score"]["correct"] for e in agg["items"].values())
            total = sum(e["score"]["total"] for e in agg["items"].values())
            agg["score"] = {"correct": correct, "total": total, "errors": total - correct,
                            "percent": round(100.0 * correct / total, 2) if total else 0.0}
            agg["id"] = "סכום:" + agg["candidate"]
            agg["registered_at"] = agg["created_at"]
            agg["item_ids"] = [e["id"] for e in agg["items"].values()]
            del agg["items"]
            out.append(agg)
        return out

    def record(self, set=None, item=None, track=ENGINE_TRACK, include_overlap=False) -> dict | None:  # noqa: A002
        """מי מחזיק בשיא של כל הזמנים (כלל record_judge: מדידה שעלתה רק בתוך הרעש לא הופכת לשיא).

        item=None — השיא על כל המבחן (סכום על כל ההקלטות, רק מועמדים שכיסו את כולן).
        include_overlap=True — גם מדידות בסיכון לחפיפה נספרות (כמו בלוח המצב היום). ברירת המחדל: לא,
        כמו בכלי ההשוואה החיצונית — מנוע שאולי התאמן על ההקלטה אינו מחזיק בשיא.
        """
        rows = self._aggregate(set) if item is None else self._current(set, item)
        rows = sorted([e for e in rows if e["track"] == track and not e.get("not_for_record")
                       and (include_overlap or not e.get("overlap_risk"))],
                      key=lambda e: (e["created_at"], e["registered_at"]))
        if not rows:
            return None
        totals = {e["score"]["total"] for e in rows}
        total = max(totals, key=lambda t: sum(1 for e in rows if e["score"]["total"] == t))
        holder = record_holder([_row_of(e) for e in rows if e["score"]["total"] == total])
        return holder["entry"] if holder else None

    def board(self, set=None, item=None, track=None, include_overlap=True) -> list[dict]:  # noqa: A002
        """לוח המועמדים מהטוב לגרוע, עם סימון השיא בכל מסלול ורעש מול השיא."""
        rows = self._aggregate(set) if item is None else self._current(set, item)
        if track:
            rows = [e for e in rows if e["track"] == track]
        if not include_overlap:
            rows = [e for e in rows if counts_for_record(e)]
        holders = {}
        for tr in (ENGINE_TRACK, CORRECTION_TRACK):
            h = self.record(set, item, tr)
            if h:
                holders[tr] = h
        out = []
        for e in rows:
            h = holders.get(e["track"])
            row = dict(e)
            row["is_record"] = bool(h and h["id"] == e["id"])
            if h and h["score"]["total"] == e["score"]["total"]:
                row["vs_record"] = {"delta": e["score"]["correct"] - h["score"]["correct"],
                                    "noise": round(noise_in_words(e["score"]["correct"], h["score"]["correct"],
                                                                  e["score"]["total"]))}
            out.append(row)
        out.sort(key=lambda r: (-r["score"]["percent"], -r["score"]["correct"], r["candidate"]))
        return out


def load_text(entry: dict, root: str = HERE) -> str:
    """הטקסט שנספר, מתוך הקובץ שהרשומה מצביעה עליו."""
    t = entry.get("text") or {}

    def full(p):
        return p if os.path.isabs(p) else os.path.join(root, p)

    if t.get("parts"):
        return " ".join(_field(full(p), "text") for p in t["parts"])
    path = full(t["path"])
    if t.get("clip"):
        with io.open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return next(c.get("text") or "" for c in d.get("clips") or [] if c.get("name") == t["clip"])
    if t.get("until") is not None and path.endswith(".json"):
        with io.open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return " ".join(w["word"].strip() for w in d.get("wordTimings") or [] if (w.get("start") or 0) < t["until"])
    if path.endswith(".json"):
        return _field(path, t.get("field") or "text")
    with io.open(path, encoding="utf-8") as fh:
        return fh.read()


def _field(path: str, field: str) -> str:
    with io.open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    for part in field.split("."):
        d = (d or {}).get(part)
    return d or ""
