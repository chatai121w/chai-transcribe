# -*- coding: utf-8 -*-
"""הגדרות התמלול — מקור אחד לתמלול הרגיל ולזיהוי הדוברים.

עד עכשיו רק התמלול הרגיל כיבד את ההגדרות של המשתמש (רמת דיוק, מילים מיוחדות,
רמז פתיחה, לשון הקודש). זיהוי הדוברים תמלל בגרסה בסיסית משלו, ולכן אותו שיעור
יצא שונה בשני המסכים. כאן נבנות ההגדרות פעם אחת, ושני הנתיבים קוראים מכאן.

הקובץ אינו תלוי בשרת (לא טוען מודלים ולא נוגע ברשת), כדי שאפשר יהיה לבדוק אותו.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

# ברירות המחדל של התמלול הרגיל כשלא נשלחה רמת דיוק: מהיר ושמרני
STREAM_DEFAULTS = {"fast_mode": True, "no_condition_prev": True, "vad_aggressive": True}

# ברירות המחדל של זיהוי הדוברים: תמלול רציף ובלי הקשר מהקטע הקודם.
# נמדד על שיעור של 14 וחצי דקות עם כמה דוברים: התמלול בגושים החזיר 1,750 מילים
# כי בקטעים צפופים הוא חותך את הפלט מוקדם; הרציף החזיר 1,896, ולא נתקע על
# הברה חוזרת (קרה בפועל כשדובר חיקה צפצוף, ונבלעה חצי דקה).
# רוחב החיפוש 5 הוא מה שרץ בזיהוי הדוברים לפני האיחוד; נשמר כדי לא לפגוע בדיוק.
DIARIZE_DEFAULTS = {"fast_mode": False, "no_condition_prev": True, "vad_aggressive": False, "beam_size": 5}


@dataclass
class TranscribeSettings:
    preset_name: str = ""
    fast_mode: bool = True
    compute_type: str | None = None
    beam_size_raw: str | None = None
    batch_size: int = 8
    no_condition_prev: bool = True
    vad_aggressive: bool = True
    hotwords: str | None = None
    paragraph_threshold: float = 0.0
    loshon_kodesh: bool = False
    prompt: str | None = None
    # שתי הגדרות פענוח שנשלחות רק במפורש. None פירושו "כמו תמיד": המנוע מקבל את
    # ברירת המחדל שלו, והתמלול זהה למה שהיה לפני שההגדרות האלה נוספו.
    compression_ratio_threshold: float | None = None
    vad_filter: bool | None = None
    # רגישות גלאי הדיבור במצב מנות (0.1 עד 0.9). None = ברירת המחדל של המנוע (0.5).
    # נשלח רק במדידה: ההשערה היא שסף נמוך יותר שומר מילים שנאמרות בשקט.
    vad_threshold: float | None = None
    # True = חום 0 בלבד, בלי ניסיון חוזר בחום גבוה (רלוונטי רק לתמלול הרציף; במצב מנות
    # המנוע ממילא משתמש רק בחום הראשון). None = ברירת המחדל של המנוע. נשלח רק במדידה.
    no_temperature_fallback: bool | None = None
    # True = במצב מנות ההקלטה כולה נחתכת לקטעים ושום דבר לא נזרק (speech_cuts.py), במקום שגלאי
    # הדיבור יקבע מה בכלל נכנס למנוע. None = כמו תמיד. נשלח רק במדידה: ההשערה היא שהגלאי זורק
    # דיבור שקט. בתמלול הרציף אותו דבר מתקבל מ-vad_filter=0.
    vad_cut_only: bool | None = None
    # אורך החלון במצב מנות, בשניות (10 עד 30). None = ברירת המחדל של המנוע (30). נשלח רק במדידה.
    # הסיבה: הפלט של כל חלון מוגבל ל-224 יחידות טקסט, ובדיבור צפוף חלון של 30 שניות מגיע לתקרה
    # וסופו נחתך בשקט. נמדד בענן (09.12.2026) על דיבור של 2.3 מילים לשנייה: 30 שניות — 73.9%,
    # ו-7 מתוך 16 חלונות בתקרה; 20 שניות — 78.4%, אף חלון בתקרה. בדיבור רגיל אין הבדל.
    chunk_length: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def beam_size(self) -> int | None:
        raw = self.beam_size_raw
        # עד 10: רוחב גדול מ-5 נשלח רק במדידות. ערך מחוץ לטווח חוזר לברירת המחדל (1).
        if raw and str(raw).isdigit() and 1 <= int(raw) <= 10:
            return int(raw)
        return None

    @property
    def condition_on_previous(self) -> bool:
        return not self.no_condition_prev


def use_default_hotwords(form: Mapping[str, Any], defaults: Mapping[str, Any]) -> bool:
    """האם להוסיף את רשימת המילים הכללית: לפי הבקשה, ואם לא נאמר — לפי ברירת המחדל של הנתיב."""
    raw = form.get("default_hotwords")
    if raw is not None and str(raw).strip() != "":
        return str(raw).strip().lower() not in ("0", "false", "no")
    return bool(defaults.get("default_hotwords", True))


def optional_threshold(raw: Any, low: float = 1.5, high: float = 4.0) -> float | None:
    """סף יחס הדחיסה מהבקשה, או None כשלא נשלח או שאינו מספר בטווח הסביר.

    המנוע פוסל קטע שהטקסט שלו "דחיס" מדי (חוזר על עצמו) ומנסה אותו שוב באקראיות.
    ברירת המחדל, 2.4, נקבעה לאנגלית. בונה מאגר הדף היומי מצא שבעברית קטעים תקינים
    מגיעים עד 2.74 ונפסלים לשווא, וש-2.8 שיפר את התוצאה שלו. אצלנו זה עדיין השערה,
    ולכן הערך נשלח רק במדידה ואינו משנה את ברירת המחדל.
    """
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if low <= value <= high else None


def optional_chunk_length(raw: Any) -> int | None:
    """אורך החלון במצב מנות מהבקשה: מספר שלם בין 10 ל-30, או None כשלא נשלח או מחוץ לטווח."""
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if 10 <= value <= 30 else None


def optional_flag(raw: Any) -> bool | None:
    """דגל שנשלח במפורש כ-0 או 1, או None כשלא נשלח."""
    if raw is None or str(raw).strip() == "":
        return None
    return str(raw).strip().lower() in ("1", "true", "yes")


def _truthy(value: Any) -> bool:
    return (str(value or "0")).strip().lower() in ("1", "true", "yes")


def resolve_transcribe_settings(
    form: Mapping[str, Any],
    language: str,
    *,
    presets: Mapping[str, Mapping[str, Any]],
    auto_batch_size: Callable[[], int],
    resolve_prompt: Callable[[str, str | None, str | None, bool], tuple[str | None, str | None]],
    defaults: Mapping[str, Any] = STREAM_DEFAULTS,
) -> TranscribeSettings:
    """קורא את ההגדרות מהבקשה: רמת דיוק קודם, ואז דריסות נקודתיות.

    סדר העדיפויות לכל הגדרה: ערך שנשלח במפורש → רמת הדיוק → ברירת המחדל.
    """
    preset_name = str(form.get("preset", "") or "").strip()
    preset = presets.get(preset_name) if preset_name else None

    def flag(field_name: str, preset_value: Callable[[Mapping[str, Any]], bool], default: bool) -> bool:
        raw = form.get(field_name)
        if raw is not None:
            return str(raw) == "1"
        if preset:
            return preset_value(preset)
        return default

    fast_mode = flag("fast_mode", lambda p: bool(p["fast_mode"]), defaults["fast_mode"])
    # שם ישן יותר לאותה בחירה, מדף זיהוי הדוברים
    mode = str(form.get("transcribe_mode", "") or "").strip().lower()
    if form.get("fast_mode") is None and mode in ("fast", "accurate"):
        fast_mode = mode == "fast"

    compute_type = form.get("compute_type") or (preset["compute_type"] if preset else None)

    beam_raw = form.get("beam_size")
    if not beam_raw and preset:
        beam_raw = str(preset["beam_size"])
    if not beam_raw and defaults.get("beam_size"):
        beam_raw = str(defaults["beam_size"])

    batch_raw = form.get("batch_size")
    if batch_raw and str(batch_raw).isdigit():
        batch_size = int(batch_raw)
    elif preset:
        batch_size = int(preset["batch_size"])
    else:
        batch_size = auto_batch_size()

    no_condition_prev = flag("no_condition_on_previous",
                             lambda p: not p["condition_on_previous_text"], defaults["no_condition_prev"])
    vad_aggressive = flag("vad_aggressive", lambda p: bool(p["vad_aggressive"]), defaults["vad_aggressive"])

    hotwords_raw = str(form.get("hotwords", "") or "").strip()
    try:
        paragraph_threshold = float(form.get("paragraph_threshold", "0") or 0)
    except (TypeError, ValueError):
        paragraph_threshold = 0.0

    loshon_kodesh = _truthy(form.get("loshon_kodesh", "0"))
    user_prompt = str(form.get("initial_prompt", "") or "").strip() or None
    prompt, hotwords = resolve_prompt(language, user_prompt, hotwords_raw or None, loshon_kodesh)
    # רשימת המילים הכללית שהשרת מוסיף לבד, כשהמשתמש לא שלח מילים משלו.
    # אפשר לכבות אותה בבקשה (default_hotwords=0); מילים שהמשתמש שלח נשארות תמיד.
    if not hotwords_raw and not use_default_hotwords(form, defaults):
        hotwords = None

    return TranscribeSettings(
        preset_name=preset_name,
        fast_mode=fast_mode,
        compute_type=compute_type or None,
        beam_size_raw=str(beam_raw) if beam_raw else None,
        batch_size=batch_size,
        no_condition_prev=no_condition_prev,
        vad_aggressive=vad_aggressive,
        hotwords=hotwords,
        paragraph_threshold=paragraph_threshold,
        loshon_kodesh=loshon_kodesh,
        prompt=prompt,
        compression_ratio_threshold=optional_threshold(form.get("compression_ratio_threshold")),
        vad_filter=optional_flag(form.get("vad_filter")),
        vad_threshold=optional_threshold(form.get("vad_threshold"), low=0.1, high=0.9),
        no_temperature_fallback=True if optional_flag(form.get("no_temperature_fallback")) else None,
        vad_cut_only=True if optional_flag(form.get("vad_cut_only")) else None,
        chunk_length=optional_chunk_length(form.get("chunk_length")),
    )


def vad_parameters(aggressive: bool) -> dict[str, Any]:
    """הגדרות גלאי הדיבור. במצב הרגיל הסף נמוך (0.35), כדי לא לזרוק דיבור שקט."""
    return {
        "min_silence_duration_ms": 200 if aggressive else 500,
        "speech_pad_ms": 100 if aggressive else 200,
        "threshold": 0.5 if aggressive else 0.35,
    }


def build_transcribe_kwargs(
    settings: TranscribeSettings,
    language: str,
    *,
    prompt: str | None,
    hotwords: str | None,
    batch_size: int | None = None,
) -> tuple[str, dict[str, Any]]:
    """מחזיר ("batched" או "sequential", הפרמטרים למנוע התמלול).

    prompt ו-hotwords מגיעים אחרי התאמה לתקציב המילים של המודל — זה נעשה בשרת,
    כי זה דורש את המודל הטעון.
    """
    common = {
        "language": language if language != "auto" else None,
        "word_timestamps": True,
        "beam_size": settings.beam_size or 1,
        "condition_on_previous_text": settings.condition_on_previous,
        "hotwords": hotwords,
        "initial_prompt": prompt,
    }
    if settings.no_temperature_fallback:
        common["temperature"] = 0.0
    if settings.compression_ratio_threshold is not None:
        common["compression_ratio_threshold"] = settings.compression_ratio_threshold
    if settings.fast_mode:
        # התמלול בגושים נשען על גלאי הדיבור כדי לחתוך את ההקלטה, ולכן אי אפשר לכבות אותו שם
        batched = {**common, "batch_size": batch_size if batch_size is not None else settings.batch_size}
        if settings.chunk_length is not None:
            batched["chunk_length"] = settings.chunk_length
        if settings.vad_cut_only:
            # הגלאי כבוי; השרת מוסיף clip_timestamps שמכסים את כל ההקלטה (speech_cuts.cut_points)
            return "batched", {**batched, "vad_filter": False}
        if settings.vad_threshold is not None:
            # שאר ההגדרות כמו ברירת המחדל של המנוע במצב מנות; משתנה רק הסף
            batched["vad_parameters"] = {"threshold": settings.vad_threshold,
                                         "min_silence_duration_ms": 160, "speech_pad_ms": 400}
        return "batched", batched
    if settings.vad_filter is False:
        return "sequential", {**common, "vad_filter": False}
    return "sequential", {**common, "vad_filter": True, "vad_parameters": vad_parameters(settings.vad_aggressive)}
