# -*- coding: utf-8 -*-
"""שיוך דוברים לתמלול — לפי מילה, לא לפי קטע.

הבעיה שהקובץ הזה פותר: מנוע התמלול מחזיר קטעים ארוכים (עד חצי דקה),
ועד עכשיו כל קטע קיבל דובר אחד — זה שדיבר בו הכי הרבה. בשיחה עם
שאלות ותשובות, חצי דקה מכילה כמה דוברים, וכולם נרשמו על שם אחד.
נמדד על שיעור אמיתי של 14 וחצי דקות: יצאו 29 גושים של 28 שניות
בממוצע, במקום כ־130 חילופי דיבור אמיתיים.

השיטה כאן:
  1. כל מילה מקבלת את הדובר שחופף אותה הכי הרבה בזמן.
  2. זמני המילים זזים בעשיריות שנייה, ולכן המילה האחרונה במשפט נדבקת
     לפעמים לדובר הבא. מחלקים למשפטונים (לפי פיסוק והפסקות), ואם דובר
     אחד שולט במשפטון — כולו שלו. משפטון שבאמת מתחלק נשאר מילה־מילה.
  3. מילה בודדת שנתקעה בין שני קטעים של אותו דובר, בלי הפסקה — חוזרת אליו.
  4. הקטעים נבנים מחדש: קטע חדש נפתח בכל החלפת דובר.

הקובץ אינו תלוי בשום דבר מהשרת, כדי שאפשר יהיה לבדוק אותו לבד.
"""
from __future__ import annotations

import re
from typing import Any

# משפטון נגמר בפיסוק, או בהפסקה ארוכה מזו בין שתי מילים
_PUNCT_END = re.compile(r"[.,?!…:;]$")
PHRASE_GAP_SEC = 0.35
# מאיזה חלק מהמשפטון דובר נחשב "שולט" בו
DOMINANT_SHARE = 0.7
# מילה בלי אורך (יש מנועים שמחזירים התחלה שווה לסוף) מורחבת לזה
MIN_WORD_SEC = 0.02
# מילה "יתומה" בין שני קטעים של אותו דובר: כמה קרובה וכמה קצרה
ORPHAN_GAP_SEC = 0.25
ORPHAN_MAX_SEC = 0.6

Turn = tuple[float, float, str]


def normalize_turns(speaker_segments: list[dict[str, Any]]) -> list[Turn]:
    """ממיר את רשימת הדוברים של השרת לרשימה ממוינת של (התחלה, סוף, דובר)."""
    turns = [
        (float(s["start"]), float(s["end"]), str(s["speaker"]))
        for s in speaker_segments
        if float(s["end"]) > float(s["start"])
    ]
    turns.sort()
    return turns


def _overlap_scores(turns: list[Turn], start: float, end: float, first: int = 0) -> dict[str, float]:
    scores: dict[str, float] = {}
    for index in range(first, len(turns)):
        turn_start, turn_end, speaker = turns[index]
        if turn_start > end:
            break
        overlap = min(turn_end, end) - max(turn_start, start)
        if overlap > 0:
            scores[speaker] = scores.get(speaker, 0.0) + overlap
    return scores


def _nearest_speaker(turns: list[Turn], start: float, end: float) -> str:
    middle = (start + end) / 2
    return min(turns, key=lambda t: min(abs(t[0] - middle), abs(t[1] - middle)))[2]


def speaker_for_span(turns: list[Turn], start: float, end: float) -> str | None:
    """הדובר שחופף הכי הרבה לטווח זמן; אם אף אחד לא חופף — הקרוב ביותר."""
    if not turns:
        return None
    scores = _overlap_scores(turns, start, max(end, start + MIN_WORD_SEC))
    if scores:
        return max(scores.items(), key=lambda kv: kv[1])[0]
    return _nearest_speaker(turns, start, end)


def assign_speakers_by_word(
    raw_segments: list[dict[str, Any]],
    speaker_segments: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """מחזיר קטעים חדשים, שכל אחד מהם שייך לדובר אחד בלבד.

    raw_segments — קטעי התמלול: text, start, end, ו־words (רשימת מילים עם
    word, start, end). קטע בלי מילים משויך כיחידה אחת, כמו קודם.
    speaker_segments — מי דיבר מתי: speaker, start, end.

    כל קטע בפלט מכיל: text, start, end, words, speaker.
    """
    turns = normalize_turns(speaker_segments)
    if not turns:
        return [dict(seg) for seg in raw_segments]

    # ── שלב 1: כל המילים ברצף אחד, עם ציון חפיפה לכל דובר ──
    flat: list[dict[str, Any]] = []
    wordless: dict[int, dict[str, Any]] = {}
    for seg_index, seg in enumerate(raw_segments):
        words = [w for w in (seg.get("words") or []) if str(w.get("word", "")).strip()]
        if not words:
            wordless[seg_index] = seg
            continue
        for word in words:
            start = float(word["start"])
            end = max(float(word["end"]), start + MIN_WORD_SEC)
            flat.append({"word": word, "seg": seg_index, "start": start, "end": end})

    first_turn = 0
    for item in flat:
        # הרשימה ממוינת, אז אפשר לדלג על דוברים שכבר נגמרו מזמן
        while first_turn < len(turns) and turns[first_turn][1] < item["start"] - 30:
            first_turn += 1
        item["scores"] = _overlap_scores(turns, item["start"], item["end"], first_turn)
        item["speaker"] = (
            max(item["scores"].items(), key=lambda kv: kv[1])[0]
            if item["scores"]
            else _nearest_speaker(turns, item["start"], item["end"])
        )

    # ── שלב 2: החלקה לפי משפטון ──
    phrase: list[int] = []
    phrases: list[list[int]] = []
    for index, item in enumerate(flat):
        phrase.append(index)
        gap = flat[index + 1]["start"] - item["end"] if index + 1 < len(flat) else float("inf")
        if _PUNCT_END.search(str(item["word"]["word"]).strip()) or gap > PHRASE_GAP_SEC:
            phrases.append(phrase)
            phrase = []
    if phrase:
        phrases.append(phrase)

    for members in phrases:
        if len(members) < 2:
            continue
        total: dict[str, float] = {}
        for index in members:
            for speaker, overlap in flat[index]["scores"].items():
                total[speaker] = total.get(speaker, 0.0) + overlap
        if not total:
            continue
        top_speaker, top_overlap = max(total.items(), key=lambda kv: kv[1])
        if top_overlap / sum(total.values()) >= DOMINANT_SHARE:
            for index in members:
                flat[index]["speaker"] = top_speaker

    # ── שלב 3: מילה יתומה בין שני קטעים של אותו דובר ──
    for index in range(1, len(flat) - 1):
        before, current, after = flat[index - 1], flat[index], flat[index + 1]
        if (
            before["speaker"] == after["speaker"] != current["speaker"]
            and current["start"] - before["end"] < ORPHAN_GAP_SEC
            and after["start"] - current["end"] < ORPHAN_GAP_SEC
            and current["end"] - current["start"] < ORPHAN_MAX_SEC
        ):
            current["speaker"] = before["speaker"]

    # ── שלב 4: בניית הקטעים מחדש ──
    # קטע חדש נפתח בהחלפת דובר, וגם בגבול של קטע מקורי — כדי שקטע לא יגדל
    # מעבר למה שהמנוע החזיר. המסך ממזג קטעים רצופים של אותו דובר לבד.
    rebuilt: list[tuple[int, dict[str, Any]]] = []
    current_group: dict[str, Any] | None = None
    for item in flat:
        if (
            current_group is None
            or current_group["speaker"] != item["speaker"]
            or current_group["_seg"] != item["seg"]
        ):
            current_group = {"speaker": item["speaker"], "_seg": item["seg"], "words": []}
            rebuilt.append((item["seg"], current_group))
        current_group["words"].append(item["word"])

    output: list[tuple[float, int, dict[str, Any]]] = []
    for order, (seg_index, group) in enumerate(rebuilt):
        words = group["words"]
        output.append((
            float(words[0]["start"]),
            order,
            {
                "text": " ".join(str(w["word"]).strip() for w in words),
                "start": round(float(words[0]["start"]), 3),
                "end": round(float(words[-1]["end"]), 3),
                "words": words,
                "speaker": group["speaker"],
            },
        ))

    # קטעים בלי זמני מילים: שיוך לפי הקטע כולו, כמו שהיה
    for seg_index, seg in wordless.items():
        copy = dict(seg)
        copy["speaker"] = speaker_for_span(turns, float(seg["start"]), float(seg["end"])) or "SPEAKER_00"
        output.append((float(seg["start"]), len(output) + seg_index, copy))

    output.sort(key=lambda entry: (entry[0], entry[1]))
    return [entry[2] for entry in output]


def count_speaker_changes(segments: list[dict[str, Any]]) -> int:
    """כמה פעמים מתחלף הדובר לאורך התמלול — מדד פשוט לעדינות השיוך."""
    changes = 0
    previous = None
    for seg in segments:
        speaker = seg.get("speaker")
        if previous is not None and speaker != previous:
            changes += 1
        previous = speaker
    return changes
