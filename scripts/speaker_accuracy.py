# -*- coding: utf-8 -*-
"""כמה מהמילים שויכו לדובר הנכון — מול פרוטוקול שמסמן מי אמר כל משפט.

למה צריך את זה: עד עכשיו נמדדו רק מספר הדוברים ומספר המעברים. שני אלה יכולים
לצאת נכונים גם כשהמילים עצמן משויכות לאדם הלא נכון. כאן המדד הוא המילים:
התמלול מיושר לפרוטוקול מילה מול מילה, ולכל מילה שנמצאה בשניהם בודקים אם הדובר
שהמערכת נתנה לה הוא הדובר שהפרוטוקול רושם.

המערכת אינה יודעת שמות — היא נותנת "דובר 1", "דובר 2". לכן מתאימים כל דובר של
המערכת לאדם אחד מהפרוטוקול (התאמה אחד לאחד, הטובה ביותר), ורק אז סופרים.

שני מספרים:
  • דיוק   — מתוך המילים שיושרו, כמה אצל הדובר הנכון (התאמה אחד לאחד).
  • טוהר   — כמה מהמילים של כל דובר של המערכת שייכות לאדם אחד. טוהר גבוה עם
             דיוק נמוך פירושו שהמערכת פיצלה אדם אחד לכמה דוברים.

שימוש כספרייה: score(words, protocol_rows) — words הם (מילה, דובר) לפי סדר הזמן.
"""
from __future__ import annotations

import difflib
import io
import json
import os
import sys
from collections import Counter, defaultdict
from typing import Iterable

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from regression_check import normalise  # noqa: E402


def _tokens(text: str) -> list[str]:
    value = normalise(text)
    return value if isinstance(value, list) else str(value).split()


def protocol_words(rows: Iterable[dict]) -> list[tuple[str, str]]:
    """(מילה מנורמלת, שם הדובר) לכל מילה בפרוטוקול, לפי הסדר."""
    out: list[tuple[str, str]] = []
    for row in rows:
        speaker = clean_name(str(row.get("speaker", "")))
        for token in _tokens(str(row.get("text", ""))):
            out.append((token, speaker))
    return out


def clean_name(name: str) -> str:
    """אותו אדם מופיע בפרוטוקול בכמה צורות: עם תואר, עם שם הסיעה בסוגריים."""
    name = name.split("(")[0]
    for title in ('היו"ר ', "היו״ר ", 'יו"ר ', "השר ", "השרה ", "סגן השר ", "חה\"כ ", "ח״כ "):
        if name.startswith(title):
            name = name[len(title):]
    return " ".join(name.split())


def best_one_to_one(confusion: dict[str, Counter]) -> dict[str, str]:
    """התאמה אחד לאחד בין דוברי המערכת לאנשים בפרוטוקול, שממקסמת את מספר המילים הנכונות."""
    predicted = list(confusion)
    truth = sorted({name for counts in confusion.values() for name in counts})
    try:
        import numpy as np
        from scipy.optimize import linear_sum_assignment

        matrix = np.array([[confusion[p].get(t, 0) for t in truth] for p in predicted])
        rows, cols = linear_sum_assignment(-matrix)
        return {predicted[r]: truth[c] for r, c in zip(rows, cols) if matrix[r, c] > 0}
    except Exception:
        # בלי הספרייה: חמדני — הזוג הגדול ביותר קודם
        pairs = sorted(((count, p, t) for p in predicted for t, count in confusion[p].items()), reverse=True)
        mapping: dict[str, str] = {}
        used: set[str] = set()
        for _count, p, t in pairs:
            if p not in mapping and t not in used:
                mapping[p] = t
                used.add(t)
        return mapping


def score(words: list[tuple[str, str]], rows: Iterable[dict]) -> dict:
    """words: (מילה כפי שתומללה, דובר שהמערכת נתנה), לפי סדר הזמן."""
    hypothesis: list[tuple[str, str]] = []
    for text, speaker in words:
        for token in _tokens(text):
            hypothesis.append((token, speaker))
    reference = protocol_words(rows)
    matcher = difflib.SequenceMatcher(None, [w for w, _ in hypothesis], [w for w, _ in reference], autojunk=False)
    confusion: dict[str, Counter] = defaultdict(Counter)
    aligned = 0
    last_reference = 0
    for block in matcher.get_matching_blocks():
        for offset in range(block.size):
            confusion[hypothesis[block.a + offset][1]][reference[block.b + offset][1]] += 1
            aligned += 1
            last_reference = max(last_reference, block.b + offset)
    if not aligned:
        return {"aligned": 0}
    mapping = best_one_to_one(confusion)
    correct = sum(confusion[p].get(t, 0) for p, t in mapping.items())
    pure = sum(max(counts.values()) for counts in confusion.values())
    true_speakers = Counter(name for _, name in reference[: last_reference + 1])
    # דוברים "אמיתיים" בקטע: מי שאמר לפחות 20 מילים (קריאת ביניים בודדת אינה נספרת)
    real = [name for name, count in true_speakers.items() if count >= 20]
    switches = sum(1 for (_, a), (_, b) in zip(hypothesis, hypothesis[1:]) if a != b)
    return {
        "hypothesis_words": len(hypothesis),
        "aligned": aligned,
        "aligned_percent": round(100.0 * aligned / len(hypothesis), 1),
        "correct": correct,
        "accuracy": round(100.0 * correct / aligned, 2),
        "purity": round(100.0 * pure / aligned, 2),
        "found_speakers": len(confusion),
        "true_speakers": len(real),
        "switches": switches,
        "mapping": mapping,
    }


def load_protocol(path: str) -> list[dict]:
    return [json.loads(line) for line in io.open(path, encoding="utf-8") if line.strip()]


def describe(name: str, result: dict) -> str:
    if not result.get("aligned"):
        return f"{name}: לא נמצאה חפיפה עם הפרוטוקול"
    return (f"{name:34s} דיוק {result['correct']}/{result['aligned']} ({result['accuracy']:.2f}%) · "
            f"טוהר {result['purity']:.2f}% · דוברים {result['found_speakers']} (באמת {result['true_speakers']}) · "
            f"מעברים {result['switches']} · יושרו {result['aligned_percent']}% מהמילים")
