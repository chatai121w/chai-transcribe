# -*- coding: utf-8 -*-
"""מה עושים כשמבקשים מנוע תמלול: להשתמש בעותק שכבר טעון, או לטעון חדש.

הבעיה שנמצאה (28.11.2026): אותו מנוע תמלול נטען פעמיים לכרטיס המסך — פעם
בדיוק החישוב שהשרת בוחר בעצמו בהפעלה, ופעם בדיוק החישוב שהדף ביקש. כל עותק
תופס כ-3 גיגה, ושניהם יחד מילאו את הכרטיס (8 גיגה) עד שלא נשאר מקום לזיהוי
הדוברים. שני העותקים מחזיקים אותן משקולות בדיוק; אין שום רווח מלהחזיק את שניהם.

הכללים:
  • ביקשו עותק שכבר טעון — משתמשים בו.
  • לא ביקשו דיוק חישוב מסוים, ועותק כלשהו של המנוע כבר טעון — משתמשים בו.
  • ביקשו דיוק חישוב מסוים שאינו טעון — מפנים קודם את העותקים האחרים של
    אותו מנוע, ורק אז טוענים. מנועים אחרים נשארים במקומם.
"""
from __future__ import annotations

from typing import Iterable, Mapping, NamedTuple


class CachePlan(NamedTuple):
    action: str            # "reuse" — להשתמש במפתח הקיים; "load" — לטעון
    key: str               # מפתח המטמון שישמש
    compute_type: str      # דיוק החישוב שישמש בפועל
    evict: tuple[str, ...]  # עותקים כפולים שיש לפנות לפני הטעינה


def cache_key(model_id: str, compute_type: str) -> str:
    return f"{model_id}::{compute_type}"


def _model_of(key: str) -> str:
    return key.rsplit("::", 1)[0]


def _compute_of(key: str) -> str:
    return key.rsplit("::", 1)[1] if "::" in key else ""


def plan_model_load(
    cached_keys: Iterable[str],
    model_id: str,
    requested_compute_type: str | None,
    default_compute_type: str,
    last_used: Mapping[str, float] | None = None,
) -> CachePlan:
    cached = list(cached_keys)
    last_used = last_used or {}
    same_model = [k for k in cached if _model_of(k) == model_id]

    if requested_compute_type:
        wanted = cache_key(model_id, requested_compute_type)
        if wanted in cached:
            return CachePlan("reuse", wanted, requested_compute_type, ())
        return CachePlan("load", wanted, requested_compute_type, tuple(same_model))

    # לא ביקשו דיוק מסוים: כל עותק טעון של המנוע מתאים, והאחרון שהיה בשימוש עדיף
    if same_model:
        best = max(same_model, key=lambda k: last_used.get(k, 0.0))
        return CachePlan("reuse", best, _compute_of(best), ())
    return CachePlan("load", cache_key(model_id, default_compute_type), default_compute_type, ())
