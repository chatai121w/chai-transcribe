# -*- coding: utf-8 -*-
"""הסרגלים של מרכז הבדיקות — עטיפה דקה סביב כלי הספירה הקיימים, בלי לכתוב אף סרגל מחדש (08.12.2026).

כל מבחן נספר בדיוק באותו כלי שבו נספר עד היום (אותם כלים ש-external_compare.py עוטף):
    11 השיעורים, 27 השיעורים שלא נראו, המבחן הגדול   rc.normalise + lesson_benchmark.score_words
    30 הקטעים של העברית הרגילה                       rc.normalise + rc.count_correct, לכל קטע לבד
    שיעור זילברמן                                    relisten_rerun.known_reference + score_known
    5 שיעורי הגמרא הנקיים                             external_compare.Scorer (המקומות שהוכרעו בשמיעה)

לכל ציון מצורפת "גרסת הייחוס": טביעה קצרה של הטקסט הנכון (או של ההכרעות). ציונים שנספרו מול גרסאות
ייחוס שונות לא מושווים זה לזה.

אפשר להפעיל את הסרגלים על תיקיית נתונים אחרת (bp=...) — כך נבדק הכלי על נתונים מלאכותיים קטנים.
"""
from __future__ import annotations

import glob
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _p in (os.path.join(HERE, "scripts"), os.path.join(HERE, "server")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import regression_check as rc  # noqa: E402
from lesson_benchmark import score_words  # noqa: E402

BP = os.path.join(HERE, "benchmark_private")
ZIL_UNTIL = 2040.0                      # 34 הדקות הראשונות — כמו ב-external_compare.py וב-prompt_lab.py
TEST24_MIN_QUALITY = 0.5                # כמו test24_benchmark.MIN_QUALITY: שיעור שתמלול המאגר שלו פגום לא נספר

GOLD_SETS = ("daf-yomi", "daf-yomi-unseen", "daf-yomi-test24")


def sha(obj) -> str:
    """טביעה קצרה ויציבה של תוכן."""
    data = obj if isinstance(obj, (bytes, bytearray)) else json.dumps(obj, ensure_ascii=False).encode("utf-8")
    return hashlib.sha1(data).hexdigest()[:12]


def _json(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _read(path):
    with io.open(path, encoding="utf-8") as fh:
        return fh.read()


def make_score(correct: int, total: int, detail: dict | None = None) -> dict:
    correct, total = int(correct), int(total)
    out = {"correct": correct, "total": total, "errors": total - correct,
           "percent": round(100.0 * correct / total, 2) if total else 0.0}
    if detail:
        out["detail"] = detail
    return out


class Scorers:
    """כל הסרגלים, עם זיכרון של טקסטי הייחוס (נטענים פעם אחת)."""

    def __init__(self, bp: str = BP):
        self.bp = bp
        self._gold: dict = {}
        self._plain: dict | None = None
        self._zil = None
        self._clean: dict = {}

    # ------------------------------------------------------------ רשימת ההקלטות בכל מבחן
    def items(self, set_id: str) -> list[str]:
        if set_id in ("daf-yomi", "daf-yomi-unseen"):
            path = os.path.join(self.bp, set_id, "index.json")
            return [x["lesson"] for x in _json(path)] if os.path.exists(path) else []
        if set_id == "daf-yomi-test24":
            out = []
            for meta in sorted(glob.glob(os.path.join(self.bp, "daf-yomi-test24", "*", "meta.json"))):
                if _json(meta).get("quality", 1) >= TEST24_MIN_QUALITY:
                    out.append(os.path.basename(os.path.dirname(meta)))
            return out
        if set_id == "plain-30":
            return [n for n, _ in self.plain_refs()]
        if set_id == "zilberman":
            return ["lesson"]
        if set_id == "clean-gemara":
            return sorted(os.path.basename(d) for d in glob.glob(os.path.join(self.bp, "clean-gemara-*"))
                          if os.path.exists(os.path.join(d, "השוואה.json")))
        raise KeyError(set_id)

    # ------------------------------------------------------------ טקסט נכון מלא
    def gold_path(self, set_id: str, item: str) -> str:
        if set_id == "daf-yomi-test24":
            return os.path.join(self.bp, "daf-yomi-test24", item, "reference.txt")
        return os.path.join(self.bp, set_id, item + ".txt")

    def gold(self, set_id: str, item: str) -> tuple[list[str], str]:
        key = (set_id, item)
        if key not in self._gold:
            words = rc.normalise(_read(self.gold_path(set_id, item)))
            self._gold[key] = (words, sha(words))
        return self._gold[key]

    def score_gold(self, set_id: str, item: str, text: str) -> dict:
        ref, version = self.gold(set_id, item)
        s = score_words(ref, rc.normalise(text))
        out = make_score(s["correct"], s["words"], {"substitutions": s["substitutions"], "deletions": s["deletions"],
                                                     "insertions": s["insertions"]})
        out["reference_version"] = version
        return out

    # ------------------------------------------------------------ 30 הקטעים
    def plain_refs(self) -> list[tuple[str, list[str]]]:
        if self._plain is None:
            rows = []
            for path in sorted(glob.glob(os.path.join(self.bp, "approved", "*.json"))):
                d = _json(path)
                rows.append((d["name"], rc.normalise(d["text"])))
            self._plain = rows
        return self._plain

    def score_plain(self, item: str, text: str) -> dict:
        ref = dict(self.plain_refs())[item]
        out = make_score(rc.count_correct(ref, rc.normalise(text)), len(ref))
        out["reference_version"] = sha(ref)
        return out

    # ------------------------------------------------------------ זילברמן: מילים ידועות
    def zil_reference(self):
        if self._zil is None:
            from relisten_rerun import known_reference
            ref = known_reference(os.path.join(self.bp, "zilberman"), ZIL_UNTIL)
            self._zil = (ref, sha(ref))
        return self._zil

    @staticmethod
    def zil_surface(text: str) -> list[str]:
        """מילות טקסט, באותו סינון כמו load_versions לקובץ טקסט."""
        from listen_compare import norm
        return [w for w in text.split() if norm(w)]

    def score_zilberman_words(self, surface: list[str]) -> dict:
        from relisten_rerun import score_known, words_norm
        ref, version = self.zil_reference()
        errors, total = score_known(ref, words_norm(surface))
        out = make_score(total - errors, total)
        out["reference_version"] = version
        return out

    def score_zilberman(self, text: str) -> dict:
        return self.score_zilberman_words(self.zil_surface(text))

    # ------------------------------------------------------------ 5 שיעורי הגמרא הנקיים: המקומות שהוכרעו
    def clean_scorer(self, item: str):
        if item not in self._clean:
            if os.path.normcase(os.path.abspath(self.bp)) != os.path.normcase(os.path.abspath(BP)):
                raise RuntimeError("הסרגל של שיעורי הגמרא הנקיים עובד רק על התיקייה האמיתית")
            from external_compare import Scorer
            sc = Scorer("clean-gemara", item)
            version = sha([[str(spot["id"]), truth] for spot, truth, _ in sc.truths])
            self._clean[item] = (sc, version)
        return self._clean[item]

    def clean_rows(self, item: str) -> tuple[list[dict], str, dict]:
        """הציונים של הנוסחים שבהשוואה עצמה (לפי מי כתב כל נוסח בכל מקום), כמו הסיכום בדף השמיעה."""
        sc, version = self.clean_scorer(item)
        return sc.rows, version, sc.decided

    def score_clean(self, item: str, text: str) -> dict:
        sc, version = self.clean_scorer(item)
        got = sc.score(text, None, allow_switch=False)
        out = make_score(got["correct"], got["words"], {"unaligned": got.get("unaligned", 0)})
        out["reference_version"] = version
        return out

    # ------------------------------------------------------------ כניסה אחת
    def score_text(self, set_id: str, item: str, text: str) -> dict:
        if set_id in GOLD_SETS:
            return self.score_gold(set_id, item, text)
        if set_id == "plain-30":
            return self.score_plain(item, text)
        if set_id == "zilberman":
            return self.score_zilberman(text)
        if set_id == "clean-gemara":
            return self.score_clean(item, text)
        raise KeyError(set_id)
