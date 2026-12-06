# -*- coding: utf-8 -*-
"""ניסוי: האם סימון "מילה מפוקפקת" של המתקן מצביע על שגיאות אמיתיות, ובלי לפגוע בתיקון (07.12.2026).

הרעיון נלקח מכלי תמלול בגיטהאב (timlul-web), שמבקש מהמודל לסמן [?מילה?] במקום שהוא לא בטוח בו.
אם הסימון מדויק, אפשר להציג את המקומות המסומנים ראשונים בדף הבדיקה בשמיעה, וכך לשמוע קודם את מה
שהכי כנראה שגוי. הבדיקה על שיעור זילברמן, שיש לו הכרעות בשמיעה:
1. דיוק הסימון — כמה מהמילים המסומנות שגויות באמת, וכמה מהשגיאות סומנו.
2. נזק לתיקון — דיוק הטקסט (בלי הסימונים) מול אותו תיקון בלי ההוראה לסמן.

    python scripts/uncertain_marks_test.py
"""
from __future__ import annotations

import difflib
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
from relisten_rerun import correct, known_reference, score_known  # noqa: E402
from listen_compare import load_versions, norm  # noqa: E402

OLD = os.path.join(HERE, "benchmark_private", "zilberman")
NEW = os.path.join(HERE, "benchmark_private", "zilberman-0612")
MARK = re.compile(r"\[\?(.+?)\?\]")
ADDITION = """

---

## ❓ UNCERTAIN WORDS (overrides the no-brackets rule for this purpose only)
After weighing all three transcripts, if you are still genuinely unsure which word the speaker said at some spot,
write your best guess wrapped like this: [?word?] (a short phrase of up to 3 words may be wrapped together).
Use this sparingly — only where a listener should check the audio. Everything else stays exactly as instructed above.
"""


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    out = os.path.join(NEW, "מאומן-שני-ועוד-פייבל-סימון.raw.txt")
    if not os.path.exists(out):
        system = io.open(os.path.join(OLD, "prompt3.prompt"), encoding="utf-8").read() + ADDITION
        text = json.load(io.open(os.path.join(NEW, "מאומן-שני.json"), encoding="utf-8"))["text"]
        body = correct(text, system, "claude-fable-5-2")
        io.open(out, "w", encoding="utf-8").write(body["text"])
        print(f"עלות: {body.get('dollars')} דולר, {body.get('chunks')} קטעים, {body.get('truncated')} נקטעו")
    raw = io.open(out, encoding="utf-8").read()
    clean = MARK.sub(lambda m: m.group(1), raw)
    io.open(os.path.join(NEW, "מאומן-שני-ועוד-פייבל-סימון.txt"), "w", encoding="utf-8").write(clean)

    # מילים, ולכל מילה — האם הייתה בתוך סימון
    words, marked = [], []
    for token in re.split(r"(\[\?.+?\?\])", raw):
        inside = bool(MARK.fullmatch(token))
        for w in (MARK.sub(lambda m: m.group(1), token)).split():
            if norm(w):
                words.append(norm(w)); marked.append(inside)
    reference = known_reference(OLD, 2040)
    ref = [w for w, _ in reference]; known = [k for _, k in reference]
    # רק החלק שמקביל ל-34 הדקות של הייחוס
    ops = difflib.SequenceMatcher(None, ref, words, autojunk=False).get_opcodes()
    last_j = max(j2 for tag, i1, i2, j1, j2 in ops if tag == "equal")
    wrong = [False] * len(words)
    counted = [False] * len(words)
    for tag, i1, i2, j1, j2 in ops:
        for j in range(j1, min(j2, last_j)):
            if tag == "equal":
                counted[j] = known[i1 + (j - j1)]
            elif all(known[i] for i in range(i1, i2)) and i1 < i2:
                counted[j] = True; wrong[j] = True
    n_marked = sum(1 for j in range(len(words)) if marked[j] and counted[j])
    n_marked_wrong = sum(1 for j in range(len(words)) if marked[j] and counted[j] and wrong[j])
    n_wrong = sum(1 for j in range(len(words)) if counted[j] and wrong[j])
    base_rate = n_wrong / max(1, sum(counted))
    print(f"מילים מסומנות (בחלק הידוע): {n_marked} · מהן שגויות באמת: {n_marked_wrong} "
          f"({100 * n_marked_wrong / max(1, n_marked):.1f}%) · שיעור השגיאה הכללי: {100 * base_rate:.1f}%")
    print(f"מתוך {n_wrong} מילים שגויות, סומנו {n_marked_wrong} ({100 * n_marked_wrong / max(1, n_wrong):.1f}%)")

    # נזק לתיקון: אותה ספירה כמו בכל השוואות זילברמן
    versions = load_versions(NEW, 2040)[0]
    for name in ("מאומן-שני-ועוד-פייבל-שוב", "מאומן-שני-ועוד-פייבל-סימון"):
        errors, total = score_known(reference, [norm(w) for w in versions[name] if norm(w)])
        print(f"  {name}: {100 * (1 - errors / total):.2f}% ({errors} שגיאות מתוך {total} מילים ידועות)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
