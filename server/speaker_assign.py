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
  3. הקטעים נבנים מחדש: קטע חדש נפתח בכל החלפת דובר.

מה שנמדד (29.11.2026), בשתי הקלטות ובשני שופטים בלתי תלויים:

  א. ישיבת ועדה בכנסת, 50 דקות, 10 דוברים, מול הפרוטוקול הרשמי שמסמן מי אמר
     כל משפט (scripts/speaker_accuracy.py). מתוך 5,252 מילים שיושרו לפרוטוקול,
     כמה שויכו לדובר הנכון:
        בלי שום החלקה ................ 5,093
        + החלקה לפי משפטון ........... 5,131   (38 מילים נוספות)
        + הצמדת מילה לביטוי .......... 5,135   (עוד 4)
        + הסרת "מילה יתומה" .......... 5,136   (עוד 1)
     כלומר ההחלקה מועילה, והשאר כמעט אינם משנים.

  ב. שיעור של 14 וחצי דקות שהוקלט בטלפון, מול תנועת השפתיים של הדובר הראשי.
     שם ההחלקה וההצמדה יצאו "הטלת מטבע" (43 מתוך 88, 37 מתוך 69), ו"מילה
     יתומה" טעתה ב-8 מתוך 8. המדגם קטן והשיפוט בגבול בין דוברים אינו מדויק,
     ולכן המדידה בכנסת היא החזקה מבין השתיים.

  "מילה יתומה" (מילה בודדת בין שני קטעים של אותו דובר הוחזרה אליו) הוסרה:
  היא לא עזרה באף אחת מהמדידות, ובשיעור היא מחקה קריאות ביניים אמיתיות של
  דובר אחר ("כן", "נכון"). לא להחזיר אותה בלי מדידה שמראה אחרת.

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
# מילה או שתיים שנחתכו מהביטוי שלהן: כמה קצר הרצף, וכמה צמוד לשכן
SNAP_MAX_WORDS = 2
SNAP_MAX_SEC = 1.0
SNAP_GAP_SEC = 0.2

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


def _margin(flat: list[dict[str, Any]], indexes: list[int], speaker: str) -> float:
    """כמה בטוח השיוך של רצף מילים לדובר: החפיפה שלו פחות החפיפה של המתחרה החזק."""
    total = 0.0
    for index in indexes:
        scores = flat[index]["scores"]
        others = [value for name, value in scores.items() if name != speaker]
        total += scores.get(speaker, 0.0) - (max(others) if others else 0.0)
    return total


def _snap_short_runs(flat: list[dict[str, Any]], phrases: list[list[int]]) -> None:
    """מצמיד מילה או שתיים שנחתכו מהביטוי שלהן אל שאר הביטוי.

    הגבול בין שני דוברים מדויק עד עשיריות שנייה, ולכן הוא נופל לפעמים מילה
    אחת לפני או אחרי המקום הנכון: "הרב | אמר שאסור", "לא | הבנתי",
    "יישר | כוח". נמדד על שיעור של 14 וחצי דקות: 37 מתוך 206 חילופי הדיבור
    נפלו כך באמצע ביטוי, בלי הפסקה ובלי פיסוק.

    הכלל שמרני בכוונה: רק רצף קצר (עד SNAP_MAX_WORDS מילים ועד SNAP_MAX_SEC),
    רק כשהוא צמוד לשכן בלי הפסקה, ורק לתוך רצף ארוך ממנו באותו ביטוי. שני
    רצפים באותו אורך — הבטוח פחות מצטרף לבטוח יותר. חילוף אמיתי באמצע משפט,
    כששני הצדדים ארוכים, נשאר כמו שהוא.
    """
    for members in phrases:
        if len(members) < 2:
            continue
        for _ in range(len(members)):           # כל סיבוב ממזג רצף אחד לכל היותר
            runs: list[tuple[str, list[int]]] = []
            for index in members:
                speaker = flat[index]["speaker"]
                if runs and runs[-1][0] == speaker:
                    runs[-1][1].append(index)
                else:
                    runs.append((speaker, [index]))
            if len(runs) < 2:
                break

            best: tuple[tuple[int, float], list[int], str] | None = None
            for position, (speaker, indexes) in enumerate(runs):
                duration = flat[indexes[-1]]["end"] - flat[indexes[0]]["start"]
                if len(indexes) > SNAP_MAX_WORDS or duration > SNAP_MAX_SEC:
                    continue
                neighbours = []
                if position > 0:
                    previous = runs[position - 1]
                    if flat[indexes[0]]["start"] - flat[previous[1][-1]]["end"] < SNAP_GAP_SEC:
                        neighbours.append(previous)
                if position + 1 < len(runs):
                    following = runs[position + 1]
                    if flat[following[1][0]]["start"] - flat[indexes[-1]]["end"] < SNAP_GAP_SEC:
                        neighbours.append(following)
                if not neighbours:
                    continue
                target = max(neighbours, key=lambda run: len(run[1]))
                own_margin = _margin(flat, indexes, speaker)
                if len(target[1]) < len(indexes):
                    continue
                if len(target[1]) == len(indexes) and own_margin >= _margin(flat, target[1], target[0]):
                    continue
                rank = (len(indexes), own_margin)   # הקצר ביותר, ואז הבטוח פחות
                if best is None or rank < best[0]:
                    best = (rank, indexes, target[0])
            if best is None:
                break
            for index in best[1]:
                flat[index]["speaker"] = best[2]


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

    # ── שלב 2ב: מילה או שתיים שנחתכו מהביטוי שלהן ──
    _snap_short_runs(flat, phrases)

    # ── שלב 3: בניית הקטעים מחדש ──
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
