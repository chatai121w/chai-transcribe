# -*- coding: utf-8 -*-
"""רמז למנוע לפי הדף, לכלי המדידה: אותה פונקציה של השרת (server/daf_hint.py), בלי שכפול.

לפי שם הדף במבחן ("menachot_106"): שמונת שמות החכמים השכיחים בדף, מופרדים בפסיקים.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server"))
from daf_hint import sage_names  # noqa: E402,F401

def hotwords_for_daf(daf: str) -> str:
    """"menachot_106" ← רשימת הרמזים, מאותו נוסח שהמדידה של 03.12.2026 השתמשה בו."""
    from sefaria_daf import daf_text
    return ", ".join(sage_names(daf_text(daf, kind="ארמית")))


# ---------------------------------------------------------------- ניסוי 08.12.2026: מונחים אופייניים לדף
# הצעה מההתייעצות עם לאבבל: מעבר ל-8 שמות החכמים, גם מילים שחוזרות בדף ונדירות בדפים אחרים של אותה מסכת.
# הרקע: כ-40 דפים אחרים של מנחות וחולין, שנשמרו מספריא ב-benchmark_private/sefaria. רק מנוסח הדף — בלי שום
# קשר לטקסט הנכון של השיעור, כדי שלא תהיה דליפה מהמבחן.
import math as _math
import re as _re

_WORD = _re.compile(r"[א-ת\"']+")


def _tokens(text: str) -> list[str]:
    return [w.strip("\"'") for w in _WORD.findall(text or "") if len(w.strip("\"'")) >= 3]


def daf_terms(daf: str, limit: int = 30) -> list[str]:
    """שמות החכמים של הדף (עד 8), ואחריהם המילים האופייניות לדף, עד limit בסך הכול."""
    import glob
    from sefaria_daf import CACHE_DIR, daf_text
    text = daf_text(daf, kind="ארמית")
    names = sage_names(text)
    background = [p for p in glob.glob(os.path.join(CACHE_DIR, "*.txt"))
                  if not p.endswith("-ביאור.txt") and os.path.basename(p)[:-4] != daf]
    df: dict[str, int] = {}
    for path in background:
        with open(path, encoding="utf-8") as handle:
            for w in set(_tokens(handle.read())):
                df[w] = df.get(w, 0) + 1
    n = max(len(background), 1)
    counts: dict[str, int] = {}
    for w in _tokens(text):
        counts[w] = counts.get(w, 0) + 1
    taken = set(" ".join(names).split())
    scored = sorted(((c * _math.log((n + 1) / (df.get(w, 0) + 1)), w) for w, c in counts.items()
                     if c >= 2 and df.get(w, 0) <= n * 0.25 and w not in taken), reverse=True)
    terms = list(names) + [w for _s, w in scored]
    return terms[:limit]


def terms_hotwords(daf: str, limit: int = 30) -> str:
    return ", ".join(daf_terms(daf, limit))
