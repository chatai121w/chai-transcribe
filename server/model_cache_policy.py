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
    אותו מנוע, ורק אז טוענים.
  • מנוע אחר נשאר במקומו רק אם יש מקום לשניהם. אם אין — הוא מפונה לפני
    הטעינה.

הבעיה השנייה (29.11.2026): מעבר מהמנוע המהיר למנוע המדויק השאיר את שניהם
בכרטיס. יחד הם לא נכנסו ב-8 גיגה, חלונות העביר את העודף לזיכרון הרגיל של
המחשב, והטעינה ארכה 751 שניות במקום 9 — עד שהמנוע הישן פונה מעצמו כעבור
עשר דקות. מי שמחליף מנוע באתר ראה "טוען" תקוע. בכרטיס גדול שני המנועים
נשארים; ההחלטה היא לפי המקום הפנוי בפועל, לא לפי סוג הכרטיס.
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


# מקום שהתמלול עצמו צריך מעבר למשקולות המנוע (מנות של קטעים, תוצאות ביניים).
HEADROOM_MB = 1500

# כמה מקום תופס מנוע בכרטיס, יחסית לגודל הקובץ שלו בדיסק. הקבצים שמורים
# בדיוק של 16 סיביות; טעינה בדיוק של 8 סיביות תופסת בערך חצי, ו-32 סיביות כפול.
_VRAM_PER_FILE_BYTE = {"float16": 1.0, "int8_float16": 0.55, "int8": 0.55, "int8_float32": 0.55, "float32": 2.0}


def estimate_vram_mb(model_file_bytes: int | None, compute_type: str) -> int | None:
    """הערכה של המקום שהמנוע יתפוס בכרטיס המסך, לפי גודל קובץ המשקולות."""
    if not model_file_bytes:
        return None
    return int(model_file_bytes / (1024 * 1024) * _VRAM_PER_FILE_BYTE.get(compute_type, 1.0))


def _others_to_evict(cached: list[str], already_evicted: Iterable[str], last_used: Mapping[str, float],
                     free_mb: int | None, needed_mb: int | None) -> tuple[str, ...]:
    """מנועים אחרים שצריך לפנות כדי שיהיה מקום למנוע החדש. בלי מדידה — לא מפנים."""
    if free_mb is None or needed_mb is None:
        return ()
    if free_mb >= needed_mb + HEADROOM_MB:
        return ()
    gone = set(already_evicted)
    others = [k for k in cached if k not in gone]
    return tuple(sorted(others, key=lambda k: last_used.get(k, 0.0)))     # הישן ביותר ראשון


def plan_model_load(
    cached_keys: Iterable[str],
    model_id: str,
    requested_compute_type: str | None,
    default_compute_type: str,
    last_used: Mapping[str, float] | None = None,
    free_mb: int | None = None,
    needed_mb: int | None = None,
) -> CachePlan:
    """free_mb — המקום הפנוי בכרטיס עכשיו; needed_mb — כמה המנוע המבוקש יתפוס.
    כששניהם ידועים ואין מקום, מנועים אחרים מפונים לפני הטעינה."""
    cached = list(cached_keys)
    last_used = last_used or {}
    same_model = [k for k in cached if _model_of(k) == model_id]

    if requested_compute_type:
        wanted = cache_key(model_id, requested_compute_type)
        if wanted in cached:
            return CachePlan("reuse", wanted, requested_compute_type, ())
        evict = tuple(same_model) + _others_to_evict(cached, same_model, last_used, free_mb, needed_mb)
        return CachePlan("load", wanted, requested_compute_type, evict)

    # לא ביקשו דיוק מסוים: כל עותק טעון של המנוע מתאים, והאחרון שהיה בשימוש עדיף
    if same_model:
        best = max(same_model, key=lambda k: last_used.get(k, 0.0))
        return CachePlan("reuse", best, _compute_of(best), ())
    evict = _others_to_evict(cached, (), last_used, free_mb, needed_mb)
    return CachePlan("load", cache_key(model_id, default_compute_type), default_compute_type, evict)
