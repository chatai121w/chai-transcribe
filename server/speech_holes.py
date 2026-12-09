# -*- coding: utf-8 -*-
"""איתור דיבור שהתמלול דילג עליו, והשלמתו.

הבעיה (נמדדה 28.11.2026 על שיעור של 14 וחצי דקות): מנוע התמלול עובר על
ההקלטה בחלונות של חצי דקה, ולפעמים מוותר על רוב חלון — בעיקר כשכמה אנשים
מדברים יחד. בשיעור הזה נעלמו כך כ-20 שניות רצופות בדקה 5 (62 מילים; נשארו
4) וקטע נוסף בדקה 1. הרצה אחרת של אותו מנוע, בהגדרות אחרות, שמרה את הקטעים
האלה — ואיבדה במקומם חצי דקה בדקה 13. כלומר אין הגדרה אחת "נכונה"; כל הרצה
מאבדת במקום אחר.

הפתרון אינו תלוי בהגדרות. מנוע הדוברים מסמן מתי מישהו מדבר, בלי קשר לתמלול.
אדם מדבר 2 עד 3 מילים בשנייה; אזור שבו מדברים ויש פחות ממילה לשנייה הוא
"דליל" — כנראה דיבור שהמנוע דילג עליו. כל אזור כזה מתומלל מחדש לבדו (קטע
קצר, בלי רמזים), ואם יצאו ממנו הרבה יותר מילים — הן מחליפות את המעט שהיה.

למה צפיפות ולא "אין מילים בכלל": המנוע מותח את המילים המעטות שנשארו על פני
כל הקטע החסר (מילה כל ארבע שניות), ולכן חיפוש של "שתיקה" אינו מוצא אותו.

נבדק: תמלול של כל קטע חסר לבדו החזיר את הטקסט בכל ארבעת המקומות שנבדקו.

תקלה שנייה, מאותה משפחה: המנוע "נתקע" וכותב אותה מילה שוב ושוב. נמדד באותו
שיעור, בהרצה בלי רשימת המילים המועדפות: "לא, לא, לא..." 85 פעמים בעשר שניות.
גם אזור כזה מתומלל מחדש לבדו; ואם גם שם המנוע נתקע, החזרות מקוצצות.
הקובץ אינו תלוי בשרת, כדי שאפשר יהיה לבדוק אותו לבד.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Iterable

# בודקים את הצפיפות בחלונות כאלה, בצעדים של שנייה
WINDOW_SEC = 6.0
HOP_SEC = 1.0
# חלון נבדק רק אם יש בו לפחות כך וכך שניות דיבור
MIN_SPEECH_SEC = 4.5
# פחות מזה = דליל. דיבור רגיל: 2 עד 3 מילים לשניית דיבור (נמדד: 2.6)
MIN_WORDS_PER_SPEECH_SEC = 0.8
# מילה אחת אינה נספרת על פני יותר מזה, גם אם המנוע מתח אותה (מילה "תקועה")
MAX_WORD_SEC = 1.5
# כמה להרחיב כל אזור לפני התמלול מחדש, כדי לא לחתוך מילה באמצע
PAD_SEC = 1.5
# אם הניסיון הראשון לא הועיל, מנסים פעם אחת עם שוליים רחבים יותר: יותר הקשר
# עוזר למנוע בקטע קשה (נמדד בדקה 13 של השיעור).
RETRY_PAD_SEC = 4.0
# לא מתמללים מחדש קטע ארוך מזה בבת אחת — מחלקים אותו
MAX_CLIP_SEC = 28.0
# התמלול החדש מחליף את הישן רק אם הוא עשיר ממנו בבירור
MIN_GAIN_WORDS = 4
MIN_GAIN_RATIO = 1.5
# סף האיכות לקבלת קטע חדש (אותם ספים שמנוע התמלול עצמו משתמש בהם)
MIN_AVG_LOGPROB = -1.0
MAX_NO_SPEECH_PROB = 0.6
# יחס הדחיסה מודד כמה הטקסט חוזר על עצמו. הסף של המנוע עצמו הוא 2.4, אבל דיבור
# אמיתי שחוזר על עצמו ("הוא לא יודע, הוא לא עובר איסור" — פעמיים) נמדד 2.38
# ונדחה לפעמים. כאן הסף רחב יותר, כי רצף תקוע אמיתי נתפס בנפרד (LOOP_MIN_REPEATS).
MAX_COMPRESSION_RATIO = 3.0
# עד כמה מילים בודקים בתפר, כדי שמילה לא תופיע פעמיים
SEAM_WORDS = 5
# רצף "תקוע": אותה יחידה (מילה עד ארבע מילים) חוזרת ברצף לפחות כך וכך פעמים.
# אדם אומר "לא, לא, לא" או "אין, אין, אין, אין, אין מצב" — אבל לא שש פעמים ומעלה.
LOOP_MIN_REPEATS = {1: 6, 2: 4, 3: 4, 4: 3}
# כשאי אפשר לתקן רצף תקוע בתמלול מחדש, משאירים ממנו רק כך וכך חזרות
LOOP_KEEP_REPEATS = 2

_STUCK = re.compile(r"(.{1,3})\1{5,}")
# תווי כיוון בלתי נראים. כשהמנוע מתמלל קטע קצר לבדו הוא מוסיף אותם לפעמים
# (כמו בכתוביות), והם משבשים חיפוש, השוואה וייצוא.
_DIRECTION_MARKS = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)

Span = tuple[float, float]


def _merge(spans: Iterable[Span], gap: float = 0.0) -> list[Span]:
    merged: list[list[float]] = []
    for start, end in sorted(spans):
        if end <= start:
            continue
        if merged and start <= merged[-1][1] + gap:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(a, b) for a, b in merged]


def speech_spans(speaker_segments: list[dict[str, Any]]) -> list[Span]:
    """מתי מישהו מדבר, לפי מנוע הדוברים — בלי קשר למי."""
    return _merge((float(s["start"]), float(s["end"])) for s in speaker_segments)


def _speech_in(spans: list[Span], start: float, end: float) -> float:
    return sum(max(0.0, min(end, b) - max(start, a)) for a, b in spans)


def _word_middle(word: dict[str, Any]) -> float:
    start = float(word["start"])
    return (start + min(float(word["end"]), start + MAX_WORD_SEC)) / 2


def _all_words(raw_segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [w for seg in raw_segments for w in (seg.get("words") or []) if str(w.get("word", "")).strip()]


def find_sparse_regions(
    raw_segments: list[dict[str, Any]],
    speaker_segments: list[dict[str, Any]],
) -> list[Span]:
    """אזורים שבהם מדברים, ויש הרבה פחות מילים ממה שדיבור מייצר."""
    speech = speech_spans(speaker_segments)
    if not speech:
        return []
    middles = sorted(_word_middle(w) for w in _all_words(raw_segments))
    # קטעים בלי זמני מילים: אי אפשר למדוד בהם צפיפות, אז לא נוגעים באזור שלהם
    opaque = [(float(s["start"]), float(s["end"])) for s in raw_segments
              if not (s.get("words") or []) and str(s.get("text", "")).strip()]

    sparse: list[Span] = []
    end_of_speech = speech[-1][1]
    low = 0
    t = max(0.0, speech[0][0] - HOP_SEC)
    while t < end_of_speech:
        window_end = t + WINDOW_SEC
        spoken = _speech_in(speech, t, window_end)
        if spoken >= MIN_SPEECH_SEC and not any(a < window_end and b > t for a, b in opaque):
            while low < len(middles) and middles[low] < t:
                low += 1
            count, scan = 0, low
            while scan < len(middles) and middles[scan] < window_end:
                count += 1
                scan += 1
            if count / spoken < MIN_WORDS_PER_SPEECH_SEC:
                sparse.append((t, window_end))
        t += HOP_SEC

    regions = []
    for start, end in _merge(sparse):
        # מצמצמים לדיבור שבאמת נמצא שם
        inside = [(max(start, a), min(end, b)) for a, b in speech if b > start and a < end]
        if inside:
            regions.append((inside[0][0], inside[-1][1]))
    return _merge(regions)


def _find_loops(words: list[dict[str, Any]]) -> list[tuple[int, int, int]]:
    """מחזיר (מקום ההתחלה, אורך היחידה, מספר החזרות) לכל רצף תקוע ברשימת מילים."""
    tokens = [_norm(w) for w in words]
    loops: list[tuple[int, int, int]] = []
    index = 0
    while index < len(tokens):
        found = None
        for size in (1, 2, 3, 4):
            unit = tokens[index:index + size]
            if len(unit) < size or not all(unit):
                continue
            repeats = 1
            while tokens[index + repeats * size:index + (repeats + 1) * size] == unit:
                repeats += 1
            if repeats >= LOOP_MIN_REPEATS[size]:
                found = (index, size, repeats)
                break
        if found:
            loops.append(found)
            index += found[1] * found[2]
        else:
            index += 1
    return loops


def find_repetition_loops(raw_segments: list[dict[str, Any]]) -> list[Span]:
    """אזורים שבהם המנוע נתקע וחזר על אותה מילה (או אותן מילים) שוב ושוב."""
    words = sorted(_all_words(raw_segments), key=lambda w: float(w["start"]))
    spans = [(float(words[start]["start"]), float(words[start + size * repeats - 1]["end"]))
             for start, size, repeats in _find_loops(words)]
    return _merge(spans, 1.0)


def collapse_loops(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """מקצץ רצף תקוע: משאיר רק את החזרות הראשונות."""
    drop: set[int] = set()
    for start, size, repeats in _find_loops(words):
        drop.update(range(start + size * LOOP_KEEP_REPEATS, start + size * repeats))
    return [w for index, w in enumerate(words) if index not in drop]


def collapse_leftover_loops(raw_segments: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """מקצץ כל רצף תקוע שנשאר בתמלול. מחזיר (הקטעים, כמה רצפים קוצצו).

    רצף תקוע שהמנוע המציא מקבל לפעמים זמנים דחוסים: עשרות מילים בתוך פחות מחצי שנייה.
    אזור כזה קצר מכדי לתמלל מחדש, ולכן plan_clips מדלג עליו, והרצף נשאר בתמלול כמו שהוא.
    נמדד 09.12.2026 על שיעור אמיתי: "תנא קמא" 28 פעמים ו"אם כן" 26 פעמים, 110 מילים מיותרות.
    כאן אין תמלול מחדש: נשארות רק החזרות הראשונות, כמו ב-collapse_loops.
    """
    words = sorted(_all_words(raw_segments), key=lambda w: float(w["start"]))
    found = _find_loops(words)
    if not found:
        return raw_segments, 0
    drop = {id(w) for start, size, repeats in found
            for w in words[start + size * LOOP_KEEP_REPEATS:start + size * repeats]}
    out: list[dict[str, Any]] = []
    for seg in raw_segments:
        seg_words = seg.get("words") or []
        kept = [w for w in seg_words if id(w) not in drop]
        if len(kept) == len(seg_words):
            out.append(seg)
        elif kept:
            extra = {k: v for k, v in seg.items() if k not in ("text", "start", "end", "words")}
            out.append(_segment_from(kept, **extra))
    return out, len(found)


def may_need_repair(raw_segments: list[dict[str, Any]], duration: float | None = None) -> bool:
    """בדיקה מקדימה זולה: האם בכלל ייתכן שיש מה להשלים או לתקן.

    איתור הדיבור (גלאי הדיבור או מנוע הדוברים) עולה זמן. אפשר לדלג עליו כשברור
    מראש שאין אזור דליל: חלון של 6 שניות נחשב דליל רק אם יש בו פחות מ-0.8 מילים
    לשניית **דיבור**, ויש בו לכל היותר 6 שניות דיבור — כלומר לכל היותר 4 מילים.
    אם בכל חלון יש 5 מילים ומעלה, ואין רצף תקוע, אין מה לבדוק.
    """
    words = sorted(_all_words(raw_segments), key=lambda w: float(w["start"]))
    if not words:
        return False
    if any(is_stuck_word(w) for w in words) or _find_loops(words):
        return True
    # קטע בלי זמני מילים אי אפשר למדוד — משאירים את ההחלטה לבדיקה המלאה
    if any(not (seg.get("words") or []) and str(seg.get("text", "")).strip() for seg in raw_segments):
        return True
    middles = [_word_middle(w) for w in words]
    end = float(duration) if duration else float(words[-1]["end"])
    enough = int(MIN_WORDS_PER_SPEECH_SEC * WINDOW_SEC) + 1      # 5 מילים: מעל זה החלון אינו יכול להיות דליל
    # הבדיקה המלאה סופרת בחלונות של 6 שניות שאינם מתחילים בשנייה עגולה. כל חלון
    # כזה מכיל חלון של 5 שניות שמתחיל בשנייה עגולה; אם בכל חלון של 5 יש מספיק
    # מילים, גם בכל חלון של 6 יש. כך הבדיקה המקדימה לעולם אינה מפספסת.
    span = WINDOW_SEC - HOP_SEC
    low = 0
    t = 0.0
    while t + (MIN_SPEECH_SEC - HOP_SEC) <= end:
        while low < len(middles) and middles[low] < t:
            low += 1
        scan, count = low, 0
        while scan < len(middles) and middles[scan] < t + span and count < enough:
            count += 1
            scan += 1
        if count < enough:
            return True
        t += HOP_SEC
    return False


def is_stuck_word(word: dict[str, Any]) -> bool:
    """מילה אחת שהיא בעצם הברה שחוזרת ("טוטוטוטוטו") — המנוע נתקע בתוך מילה."""
    text = str(word.get("word", "")).strip()
    return len(text) > 25 or bool(_STUCK.search(text))


def drop_stuck_words(raw_segments: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """מוציא מילים תקועות. הן אינן מילים שנאמרו, והן מותחות את עצמן על חצי דקה."""
    out: list[dict[str, Any]] = []
    removed = 0
    for seg in raw_segments:
        words = seg.get("words") or []
        kept = [w for w in words if not is_stuck_word(w)]
        if len(kept) == len(words):
            out.append(seg)
            continue
        removed += len(words) - len(kept)
        if kept:
            extra = {k: v for k, v in seg.items() if k not in ("text", "start", "end", "words")}
            out.append(_segment_from(kept, **extra))
    return out, removed


def plan_clips(regions: list[Span], duration: float | None = None) -> list[tuple[Span, Span]]:
    """לכל אזור: (האזור עצמו, הקטע שיתומלל — עם שוליים). אזור ארוך מחולק."""
    plan: list[tuple[Span, Span]] = []
    longest = MAX_CLIP_SEC - 2 * PAD_SEC
    for start, end in regions:
        length = end - start
        if length <= 0.5:
            continue
        # אזור ארוך מחולק לחלקים **שווים**. חלוקה ל"מלא ועוד שארית" השאירה זנב של
        # שתיים-שלוש שניות, שמתומלל רע לבדו: בשיעור נשאר כך חור בסוף דקה 5.
        pieces = max(1, int(-(-length // longest)))
        size = length / pieces
        for index in range(pieces):
            piece_start = start + index * size
            piece_end = end if index == pieces - 1 else start + (index + 1) * size
            plan.append(((piece_start, piece_end), _padded(piece_start, piece_end, duration)))
    return plan


def _padded(start: float, end: float, duration: float | None, pad: float = PAD_SEC) -> Span:
    clip_end = end + pad
    if duration:
        clip_end = min(clip_end, float(duration))
    return (max(0.0, start - pad), clip_end)


def looks_trustworthy(segment: dict[str, Any]) -> bool:
    """האם לקבל קטע חדש, או שהוא נראה כמו המצאה של המנוע על רעש."""
    text = str(segment.get("text", "")).strip()
    if not text:
        return False
    if segment.get("avg_logprob") is not None and float(segment["avg_logprob"]) < MIN_AVG_LOGPROB:
        return False
    if segment.get("no_speech_prob") is not None and float(segment["no_speech_prob"]) > MAX_NO_SPEECH_PROB:
        return False
    if segment.get("compression_ratio") is not None and float(segment["compression_ratio"]) > MAX_COMPRESSION_RATIO:
        return False
    if any(len(token) > 25 or _STUCK.search(token) for token in text.split()):
        return False
    return True


def _norm(word: dict[str, Any]) -> str:
    return _PUNCT.sub("", str(word.get("word", ""))).strip()


def clean_recovered_words(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """מנקה מילים שהגיעו מתמלול מחדש של קטע קצר.

    בקטע קצר עם כמה דוברים המנוע כותב לפעמים בסגנון כתוביות: תווי כיוון בלתי
    נראים, ומקף בתחילת כל אמירה ("-שלום לכם"). המילים נשארות; הסימונים יורדים.
    """
    cleaned: list[dict[str, Any]] = []
    for word in words:
        text = _DIRECTION_MARKS.sub("", str(word.get("word", ""))).strip()
        while text[:1] in "-–—" and len(text) > 1:      # מקף של דו-שיח לפני מילה
            text = text[1:].lstrip()
        if not text or all(ch in "-–—" for ch in text):
            continue
        cleaned.append(word if text == word.get("word") else {**word, "word": text})
    return cleaned


def _trim_seams(fresh: list[dict[str, Any]], before: list[dict[str, Any]],
                after: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """מוריד מהקטע החדש מילים שכבר מופיעות צמוד אליו, לפניו או אחריו."""
    for size in range(min(SEAM_WORDS, len(fresh), len(before)), 0, -1):
        if [_norm(w) for w in before[-size:]] == [_norm(w) for w in fresh[:size]]:
            fresh = fresh[size:]
            break
    for size in range(min(SEAM_WORDS, len(fresh), len(after)), 0, -1):
        if [_norm(w) for w in after[:size]] == [_norm(w) for w in fresh[-size:]]:
            fresh = fresh[:-size]
            break
    return fresh


def _segment_from(words: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    return {
        "text": " ".join(str(w["word"]).strip() for w in words),
        "start": round(float(words[0]["start"]), 3),
        "end": round(float(words[-1]["end"]), 3),
        "words": words,
        **extra,
    }


def _remove_words(raw_segments: list[dict[str, Any]], region: Span) -> list[dict[str, Any]]:
    """מוציא מהתמלול את המילים שבאזור. קטע שנחתך באמצע מתפצל לשניים."""
    start, end = region
    out: list[dict[str, Any]] = []
    for seg in raw_segments:
        words = seg.get("words") or []
        if not words:
            out.append(seg)
            continue
        run: list[dict[str, Any]] = []
        touched = False
        pieces: list[list[dict[str, Any]]] = []
        for word in words:
            if start <= _word_middle(word) <= end:
                touched = True
                if run:
                    pieces.append(run)
                    run = []
            else:
                run.append(word)
        if run:
            pieces.append(run)
        if not touched:
            out.append(seg)
            continue
        extra = {k: v for k, v in seg.items() if k not in ("text", "start", "end", "words")}
        out.extend(_segment_from(piece, **extra) for piece in pieces)
    return out


def repair_sparse_speech(
    raw_segments: list[dict[str, Any]],
    speaker_segments: list[dict[str, Any]],
    transcribe_clip: Callable[[float, float], list[dict[str, Any]]],
    *,
    duration: float | None = None,
    max_clips: int = 40,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """משלים דיבור שהתמלול דילג עליו. מחזיר (הקטעים המעודכנים, דוח קצר).

    transcribe_clip(start, end) מתמלל קטע אחד מההקלטה ומחזיר קטעים עם זמנים
    **יחסיים להקלטה כולה** (לא לקטע), כל אחד עם text, start, end, words,
    ואם אפשר avg_logprob / no_speech_prob / compression_ratio.

    התמלול הקיים מוחלף באזור רק אם החדש עשיר ממנו בבירור. כישלון של קטע אחד
    אינו מפיל את השאר: שם התמלול המקורי נשאר כמו שהוא.
    """
    report = {"regions": 0, "region_seconds": 0.0, "repaired_regions": 0, "words_before": 0,
              "words_after": 0, "failed_clips": 0, "loops": 0, "loops_fixed": 0, "stuck_removed": 0}
    # מילה תקועה יוצאת קודם: כך האזור שהיא "בלעה" מתגלה כדליל ומתומלל מחדש
    segments, report["stuck_removed"] = drop_stuck_words(raw_segments)
    budget = max_clips

    # ── שלב א: רצפים תקועים ──
    loops = find_repetition_loops(segments)
    report["loops"] = len(loops)
    for region, clip in plan_clips(loops, duration)[:budget]:
        budget -= 1
        existing = _all_words(segments)
        inside = [w for w in existing if region[0] <= _word_middle(w) <= region[1]]
        fresh: list[dict[str, Any]] | None = None
        try:
            candidate = clean_recovered_words(
                [w for seg in transcribe_clip(clip[0], clip[1]) if looks_trustworthy(seg)
                 for w in (seg.get("words") or [])
                 if str(w.get("word", "")).strip() and region[0] <= _word_middle(w) <= region[1]])
            if candidate and not _find_loops(candidate):
                before = [w for w in existing if _word_middle(w) < region[0]]
                after = [w for w in existing if _word_middle(w) > region[1]]
                fresh = _trim_seams(candidate, before, after)
        except Exception:
            report["failed_clips"] += 1
        if not fresh:
            # גם לבדו המנוע נתקע (או נכשל): לפחות מקצצים את החזרות שהומצאו
            fresh = collapse_loops(inside)
            if len(fresh) == len(inside):
                continue
        segments = _remove_words(segments, region)
        if fresh:
            segments = sorted(segments + [_segment_from(fresh, recovered=True)],
                              key=lambda seg: (float(seg["start"]), float(seg["end"])))
        report["loops_fixed"] += 1
    # רצף שלא טופל למעלה (זמנים דחוסים, או שנגמר התקציב): לפחות מקצצים אותו
    segments, collapsed = collapse_leftover_loops(segments)
    report["loops_fixed"] += collapsed

    # ── שלב ב: אזורים דלילים ──
    regions = find_sparse_regions(segments, speaker_segments)
    report["regions"] = len(regions)
    report["region_seconds"] = round(sum(b - a for a, b in regions), 1)
    for region, clip in plan_clips(regions, duration)[:max(0, budget)]:
        existing = _all_words(segments)
        inside = [w for w in existing if region[0] <= _word_middle(w) <= region[1]]
        before = [w for w in existing if _word_middle(w) < region[0]]
        after = [w for w in existing if _word_middle(w) > region[1]]
        fresh: list[dict[str, Any]] = []
        # ניסיון ראשון עם שוליים צרים; אם לא הועיל — ניסיון אחד עם שוליים רחבים
        for attempt in (clip, _padded(region[0], region[1], duration, RETRY_PAD_SEC)):
            try:
                fresh_segments = transcribe_clip(attempt[0], attempt[1])
            except Exception:
                report["failed_clips"] += 1
                continue
            candidate = clean_recovered_words(
                [w for seg in fresh_segments if looks_trustworthy(seg)
                 for w in (seg.get("words") or [])
                 if str(w.get("word", "")).strip() and region[0] <= _word_middle(w) <= region[1]])
            if _find_loops(candidate):
                candidate = collapse_loops(candidate)
            candidate = _trim_seams(candidate, before, after)
            if len(candidate) >= len(inside) + MIN_GAIN_WORDS and len(candidate) >= len(inside) * MIN_GAIN_RATIO:
                fresh = candidate
                break
        if not fresh:
            continue
        segments = _remove_words(segments, region)
        segments = sorted(segments + [_segment_from(fresh, recovered=True)],
                          key=lambda seg: (float(seg["start"]), float(seg["end"])))
        report["repaired_regions"] += 1
        report["words_before"] += len(inside)
        report["words_after"] += len(fresh)
    return segments, report
