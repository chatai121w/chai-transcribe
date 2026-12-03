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
