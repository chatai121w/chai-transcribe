# -*- coding: utf-8 -*-
"""תמלול שני של אותה הקלטה, כ"עד נוסף" למודל שמתקן את התמלול הראשי.

למה: בין שתי הרצות של אותו מתקן על אותו תמלול התחלפו "אליעזר" ו"אלעזר" 15 פעמים,
לשני הכיוונים. כלומר כשהמנוע טעה בשם או במונח, המתקן מנחש מההקשר. מנוע שני ששמע
את אותה הקלטה טועה במקומות אחרים, ולכן במקום שבו שני התמלולים חלוקים יש למתקן
שתי עדויות מהקול במקום ניחוש.

מה שונה מהניסוי שנפסל ב-27.11.2026 (המנוע שלנו יחד עם מודל של גוגל): שם התמלול
השני קיצר והשמיט, והמתקן אימץ את ההשמטות. כאן שני התמלולים באים ממנועים מאותה
משפחה שכותבים מילה במילה, וההנחיה מגבילה: התמלול הראשי הוא הבסיס, והשני משמש רק
להכרעה במילה שנשמעת דומה. אסור להשמיט מילה רק כי היא חסרה בשני.

הרכיב הזה רק מתאים לכל קטע של התמלול הראשי את הקטע המקביל בתמלול השני, ובונה
את ההודעה למתקן. הוא אינו שולח דבר.
"""
from __future__ import annotations

import difflib
import re

LETTERS_ONLY = re.compile(r"[^\w]", re.UNICODE)

MAIN_OPEN, MAIN_CLOSE = "<main_transcript>", "</main_transcript>"
SECOND_OPEN, SECOND_CLOSE = "<second_transcript>", "</second_transcript>"
THIRD_OPEN, THIRD_CLOSE = "<third_transcript>", "</third_transcript>"


def bare(word: str) -> str:
    """המילה בלי פיסוק, להשוואה בלבד. מילה שכולה פיסוק נשארת כמו שהיא."""
    return LETTERS_ONLY.sub("", word) or word


def position_in_second(blocks, place: int) -> int:
    """איפה בתמלול השני נמצא המקום ה-place של התמלול הראשי.

    blocks: רצפי המילים הזהים בין שני התמלולים, לפי הסדר. מקום שנופל בין שני רצפים
    (כלומר באזור שבו התמלולים חלוקים) מתורגם לתחילת הרצף הזהה הבא, כך שהמילים
    החלוקות נשארות יחד בקטע שלפניו ואינן נחצות.
    """
    for block in blocks:
        if place < block.a + block.size:
            return block.b + max(0, place - block.a)
    return blocks[-1].b if blocks else 0


def parallel_parts(chunks: list[str], second_text: str) -> list[str]:
    """לכל קטע של התמלול הראשי — המילים המקבילות לו בתמלול השני.

    כל מילה של התמלול השני מופיעה בדיוק בקטע אחד, ולפי הסדר.
    """
    main_words = [word for chunk in chunks for word in chunk.split()]
    second_words = second_text.split()
    if not chunks or not second_words:
        return [""] * len(chunks)

    matcher = difflib.SequenceMatcher(None, [bare(word) for word in main_words],
                                      [bare(word) for word in second_words], autojunk=False)
    blocks = matcher.get_matching_blocks()          # האחרון הוא רצף ריק בסוף שני התמלולים

    cuts = [0]
    place = 0
    for chunk in chunks[:-1]:
        place += len(chunk.split())
        cuts.append(max(cuts[-1], position_in_second(blocks, place)))
    cuts.append(len(second_words))
    return [" ".join(second_words[start:end]) for start, end in zip(cuts, cuts[1:])]


def with_witness(chunk: str, witness: str) -> str:
    """ההודעה למתקן: הקטע הראשי, ואחריו הקטע המקביל מהתמלול השני. בלי עד — הקטע לבדו."""
    if not witness.strip():
        return chunk
    return f"{MAIN_OPEN}\n{chunk}\n{MAIN_CLOSE}\n\n{SECOND_OPEN}\n{witness}\n{SECOND_CLOSE}"


def with_witnesses(chunk: str, second: str, third: str = "") -> str:
    """כמו with_witness, עם עד שלישי (מנוע שלישי) כשיש. בלי עד שלישי — זהה ל-with_witness."""
    message = with_witness(chunk, second)
    if not third.strip():
        return message
    if message == chunk:                     # אין עד שני: העד היחיד הוא השני
        return with_witness(chunk, third)
    return f"{message}\n\n{THIRD_OPEN}\n{third}\n{THIRD_CLOSE}"


def clean_answer(answer: str, chunk: str) -> str:
    """התשובה של המתקן בלי סימוני הקטעים, אם החזיר אותם. תשובה שכוללת תמלול של עד
    (המתקן החזיר יותר מקטע אחד) נפסלת, והקטע הראשי חוזר כמו שהיה."""
    text = (answer or "").strip()
    if any(tag in text for tag in (SECOND_OPEN, SECOND_CLOSE, THIRD_OPEN, THIRD_CLOSE)):
        return chunk
    text = text.replace(MAIN_OPEN, "").replace(MAIN_CLOSE, "").strip()
    return text or chunk
