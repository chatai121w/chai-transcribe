# -*- coding: utf-8 -*-
"""ספירת דילוגים שקטים של מנוע התמלול: דיבור שהמנוע לא פענח, בלי שום סימן בפלט.

הבעיה (נמצאה בקריאת קוד המקור של faster-whisper, 08.12.2026)
--------------------------------------------------------------
במסלול הרציף המנוע מפענח חלון של עד 30 שניות. אם התשובה שלו מסתיימת בחותמת זמן אחת
("אין דיבור אחרי החותמת האחרונה"), הקוד מקדם את המצביע לסוף החלון כולו
(`_split_segments_by_timestamps`, הענף single_timestamp_ending). מה שנאמר בין החותמת
האחרונה לסוף החלון לא מפוענח לעולם.

כשגלאי הדיבור דולק (כך רצות מדידות השיעורים), השמע שנכנס למנוע הוא רק קטעי דיבור
מחוברים זה לזה. לכן כמעט כל שנייה שדולגה כך היא דיבור שאבד.

בפענוח במנות (BatchedInferencePipeline, ההגדרות "מהיר" ו"מאוזן", וגם ברירת המחדל של
/transcribe-stream שבה רצות מדידות השיעורים) כל קטע של עד 30 שניות מפוענח פעם אחת בלבד.
מה שאחרי החותמת האחרונה הולך לאיבוד בשני הענפים: גם חותמת בודדת בסוף, וגם קטע שלא נגמר
(הקוד "מתעלם מהקטע הלא גמור") — ואין פענוח חוזר. במצב batched=True הכלי סופר את שניהם.

במסלול הרציף, גם הענף השני (חלון שיצא בלי חותמות פנימיות) מקדם חלון שלם. אבל כשחותמות למילים
דולקות (word_timestamps, ברירת המחדל אצלנו), הקוד שקורא לו מתקן את המצביע לסוף המילה
האחרונה, ולכן שם אין דילוג. הכלי סופר את הענף הזה רק כשחותמות למילים כבויות.

מה הכלי עושה
-------------
עוטף את הפונקציה במופע אחד של המודל, **בלי לשנות את מה שהיא מחזירה**, ורושם כל חלון
שבו המצביע קפץ לסוף החלון אף שהטקסט נגמר יותר משנייה לפני הסוף. בסוף הוא מתרגם את
הזמנים לזמן המקורי של ההקלטה, לפי קטעי הדיבור שהמנוע עצמו השתמש בהם.

זה כלי מדידה בלבד: הפלט של המנוע זהה בדיוק עם הכלי ובלעדיו.
"""
from __future__ import annotations

from typing import Any

DEFAULT_MARGIN_SEC = 1.0   # פחות משנייה בסוף חלון יכולה להיות סתם נשימה
# במנות, ברירת המחדל של הספרייה היא פענוח בלי חותמות זמן (without_timestamps=True): כל קטע יוצא
# קטע אחד מתחילתו ועד סופו, ואי אפשר לדעת איפה הטקסט נגמר. שם בודקים צפיפות: קטע של 10 שניות
# ומעלה שיצאו ממנו פחות ממילה לשנייה. דיבור עברי רגיל: 2 עד 3 מילים לשנייה (נמדד: 2.6).
SPARSE_MIN_SEC = 10.0
SPARSE_WORDS_PER_SEC = 1.0
NORMAL_WORDS_PER_SEC = 2.6
# תקרת הפלט של חלון במנות: CTranslate2 מגביל ל-min(448/2, 448 - אורך ההנחיה) = 224 יחידות לכל היותר.
# בדיבור גמרא צפוף (כ-2.6 מילים לשנייה, כ-2.8 יחידות למילה) חלון של 30 שניות מגיע לכ-218 יחידות,
# ומה שמעבר נחתך בשקט. חלון שהגיע ל-220 ומעלה נרשם. נבדק 08.12.2026 על הקלטה ציבורית מוקראת
# (FLEURS, כ-2 מילים לשנייה): אף חלון לא הגיע (הכי הרבה 191). בשיעורים צריך למדוד.
TOKEN_CAP_NEAR = 220


class SkipMonitor:
    """שימוש:

        with SkipMonitor(model, word_timestamps=True) as monitor:
            segments, info = model.transcribe(audio, ...)
            segments = list(segments)          # חובה לצרוך את כל הקטעים בתוך הבלוק
        monitor.events     # רשימת הדילוגים, בזמן המקורי של ההקלטה
        monitor.dropped_seconds()
    """

    def __init__(self, model: Any, *, word_timestamps: bool = True, margin_sec: float = DEFAULT_MARGIN_SEC,
                 transcribe_module: Any = None, batched: bool = False):
        """model: המודל עצמו (WhisperModel). בפענוח במנות: pipeline.model, ו-batched=True."""
        self.model = model
        self.batched = batched
        self.word_timestamps = word_timestamps
        self.margin_sec = margin_sec
        self._module = transcribe_module
        self._raw: list[dict] = []
        self._speech_chunks: list[dict] | None = None
        self._sampling_rate: int | None = None
        self._restore_original = None
        self.events: list[dict] = []
        self.chunks: list[dict] = []        # במנות: לכל קטע, כמה שניות וכמה מילים יצאו ממנו
        self.cap_hits: list[dict] = []      # במנות: קטעים שהפלט שלהם הגיע לתקרה (הזמן בשמע המחובר)

    # ── עטיפה ─────────────────────────────────────────────────────────────
    def __enter__(self) -> "SkipMonitor":
        original = self.model._split_segments_by_timestamps
        monitor = self

        def wrapped(tokenizer, tokens, time_offset, segment_size, segment_duration, seek):
            segments, new_seek, single = original(tokenizer=tokenizer, tokens=tokens, time_offset=time_offset,
                                                  segment_size=segment_size, segment_duration=segment_duration,
                                                  seek=seek)
            monitor._observe(segments, seek, new_seek, single, time_offset, segment_size, segment_duration)
            if monitor.batched:
                monitor._observe_density(tokenizer, tokens, time_offset, segment_duration)
            return segments, new_seek, single

        self.model._split_segments_by_timestamps = wrapped

        if self._module is None:
            from faster_whisper import transcribe as module
            self._module = module
        self._restore_original = self._module.restore_speech_timestamps

        def restore(segments, speech_chunks, sampling_rate):
            monitor._speech_chunks = list(speech_chunks)
            monitor._sampling_rate = sampling_rate
            return monitor._restore_original(segments, speech_chunks, sampling_rate)

        self._module.restore_speech_timestamps = restore
        return self

    def __exit__(self, *exc) -> None:
        # מחזירים את המקור: המופע חוזר לפונקציה של המחלקה, והמודול לפונקציה המקורית
        self.model.__dict__.pop("_split_segments_by_timestamps", None)
        if self._restore_original is not None:
            self._module.restore_speech_timestamps = self._restore_original
        self.events = self._to_original_time()

    # ── זיהוי ─────────────────────────────────────────────────────────────
    def _observe(self, segments, seek, new_seek, single, time_offset, segment_size, segment_duration) -> None:
        if not segments:
            return
        if not self.batched:
            if new_seek - seek < segment_size:
                return                              # המצביע לא קפץ לסוף החלון: אין דילוג
            if not single and self.word_timestamps:
                return                              # הקוד שקורא יתקן את המצביע לסוף המילה האחרונה
        kept_until = max(segment["end"] for segment in segments)
        window_end = time_offset + segment_duration
        if window_end - kept_until <= self.margin_sec:
            return
        kind = "batched_chunk_tail" if self.batched else ("single_timestamp" if single else "one_segment")
        self._raw.append({"kind": kind,
                          "start": round(kept_until, 2), "end": round(window_end, 2)})

    def _observe_density(self, tokenizer, tokens, time_offset, segment_duration) -> None:
        """במנות: קטע ארוך שיצאו ממנו מעט מאוד מילים (משפט שלם שנעלם כשאין חותמות זמן),
        או קטע שהפלט שלו הגיע לתקרה של 224 יחידות (סוף הקטע נחתך)."""
        if len(tokens) >= TOKEN_CAP_NEAR:
            self.cap_hits.append({"start": round(time_offset, 2), "seconds": round(segment_duration, 2),
                                  "tokens": len(tokens)})
        if segment_duration < SPARSE_MIN_SEC:
            return
        text_tokens = [token for token in tokens if token < getattr(tokenizer, "eot", float("inf"))]
        try:
            words = len(tokenizer.decode(text_tokens).split())
        except Exception:
            return
        self.chunks.append({"start": round(time_offset, 2), "seconds": round(segment_duration, 2), "words": words,
                            "tokens": len(tokens)})
        if words / segment_duration < SPARSE_WORDS_PER_SEC:
            # הערכה של מה שאבד: אורך הקטע פחות הזמן שהמילים שיצאו תופסות בקצב רגיל
            lost = max(0.0, segment_duration - words / NORMAL_WORDS_PER_SEC)
            self._raw.append({"kind": "batched_sparse_chunk", "start": round(time_offset, 2),
                              "end": round(time_offset + segment_duration, 2), "words": words,
                              "lost_estimate": round(lost, 2)})

    def _to_original_time(self) -> list[dict]:
        if not self._speech_chunks or not self._sampling_rate:
            return [dict(event, speech_only=False) for event in self._raw]
        from faster_whisper.vad import SpeechTimestampsMap
        time_map = SpeechTimestampsMap(self._speech_chunks, self._sampling_rate)
        out = []
        for event in self._raw:
            out.append({**{key: value for key, value in event.items() if key not in ("start", "end")},
                        "speech_only": True,
                        "seconds": event.get("lost_estimate", round(event["end"] - event["start"], 2)),
                        "start": time_map.get_original_time(event["start"]),
                        "end": time_map.get_original_time(event["end"], is_end=True)})
        return out

    def dropped_seconds(self) -> float:
        """כמה שניות דולגו בסך הכול. כשגלאי הדיבור דולק, אלה שניות של דיבור."""
        return round(sum(event.get("seconds", event.get("lost_estimate", event["end"] - event["start"]))
                         for event in self.events), 2)
