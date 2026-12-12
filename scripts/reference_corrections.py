# -*- coding: utf-8 -*-
"""תיקוני ייחוס: כשמתברר שהסרגל עצמו טעה (08.12.2026).

הסרגל של שיעור זילברמן בנוי מהכרעות בשמיעה ומהמילים שכל המנועים כתבו זהה. מילים "מוסכמות" לא
נשמעו מעולם, ולכן כשכל המנועים טעו באותה מילה — הסרגל ירש את הטעות, ושירות חיצוני שכתב נכון נספר
כטועה. אותו דבר יכול לקרות בשיעורי הגמרא הנקיים ובטקסטים הנכונים שנבנו במיזוג מכונה.

כאן נשמרות ההחלטות של המשתמש על מקומות כאלה — קובץ אחד לכל הקלטה:
    benchmark_private/references/<מבחן>/<הקלטה>/תיקוני-ייחוס.json
הסרגל המקורי על הדיסק לא משתנה. התיקונים מולבשים עליו בזמן הקריאה, במקום אחד: apply(), שנקרא מבוני
הסרגל עצמם (relisten_rerun.known_reference, והסרגלים של external_compare). כך כל כלי ספירה שמשתמש
בבונה הסרגל — גם מעבדת ההנחיות — מקבל את הסרגל המתוקן בלי שינוי נוסף.

כל תיקון: {id, ref_start, ref_end (מקומות ברשימת המילים של הסרגל המקורי, כפי שהוא נבנה היום),
old (מילות הסרגל המקורי), new (המילים שנבחרו), decision, confirmed (הסרגל צדק — המילים לא משתנות,
רק מסומנות כנבדקות), excluded (לא ברור — המקום יוצא מהספירה), certain (ודאי: שמעתי ואין ספק),
source, decided_at, note}. בשיעורי הגמרא הנקיים יש גם spot — מספר המקום בדף השמיעה.

תיקון שהמילים הישנות שלו כבר לא תואמות לסרגל (הסרגל השתנה מתחתיו, למשל הכרעה חדשה בשמיעה) — לא
מולבש, ומדווח כ"לא תואם", כדי לא לשים מילים במקום הלא נכון.
"""
from __future__ import annotations

import glob
import io
import json
import os
import shutil
import re
import time
import uuid

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BP = os.path.join(HERE, "benchmark_private")
ROOT = os.path.join(BP, "references")
FILE = "תיקוני-ייחוס.json"
HISTORY = "היסטוריה.jsonl"
BACKUPS = "גיבויים"
KEEP_BACKUPS = 60

DECISIONS = {"theirs": "הם צדקו", "ours": "אנחנו צדקנו", "both_wrong": "שניהם טועים", "unclear": "לא ברור",
             "pick": "נבחר נוסח", "typed": "אף אחד — נכתב נכון", "ref": "הסרגל צדק",
             "word": "תיקון מילה"}

# תיקיות שהסרגל שלהן נבנה מהן (לבוני סרגל שמקבלים תיקייה ולא שם מבחן)
FOLDER_KEYS = {"zilberman": ("zilberman", "lesson"), "shapira-chanukah": ("shapira", "lesson")}

_SAFE = re.compile(r"^[\w֐-׿\-. ]{1,120}$")


def folder(set_id: str, item_id: str) -> str:
    for part in (set_id, item_id):
        if not _SAFE.match(part or "") or ".." in part:
            raise KeyError("שם לא תקין")
    return os.path.join(ROOT, set_id, item_id)


def empty() -> dict:
    return {"version": 0, "corrections": []}


class RulerLock:
    """נעילה אחת לכל מי שקורא-משנה-וכותב את ההכרעות בשמיעה ואת תיקוני הסרגל (09.12.2026): גם בין חוטים באותו
    תהליך, וגם בין תהליכים (השרת ומשימת הסנכרון רצים במקביל, ועד היום לא חיכו זה לזה). אותו חוט יכול לקחת אותה שוב.
    נעילת קובץ של מערכת ההפעלה: משתחררת מעצמה כשתהליך נופל. אם היא תפוסה יותר מחצי דקה — ממשיכים בלעדיה
    (עדיף שמירה בלי נעילה מתשובה שהולכת לאיבוד; רשת הביטחון תתקן אי-התאמה), ורושמים זאת."""

    def __init__(self, wait: float = 30.0):
        import threading
        self._thread = threading.RLock()
        self._depth = 0
        self._file = None
        self.wait = wait
        self.timeouts = 0

    def __enter__(self):
        self._thread.acquire()
        self._depth += 1
        if self._depth == 1:
            try:
                from filelock import FileLock, Timeout
                os.makedirs(BP, exist_ok=True)
                lock = FileLock(os.path.join(BP, ".ruler.lock"), timeout=self.wait)
                try:
                    lock.acquire()
                    self._file = lock
                except Timeout:
                    self.timeouts += 1
                    self._file = None
            except ImportError:
                self._file = None
        return self

    def __exit__(self, *exc):
        self._depth -= 1
        if self._depth == 0 and self._file is not None:
            try:
                self._file.release()
            finally:
                self._file = None
        self._thread.release()
        return False


RULER_LOCK = RulerLock()


def _locked(fn):
    """כל פעולה שקוראת את קובץ התיקונים, משנה וכותבת — בתוך הנעילה המשותפת."""
    import functools

    @functools.wraps(fn)
    def inner(*args, **kwargs):
        with RULER_LOCK:
            return fn(*args, **kwargs)
    return inner


def replace_file(source: str, target: str, tries: int = 12, wait: float = 0.15) -> None:
    """החלפת קובץ בבת אחת, עם ניסיון חוזר (09.12.2026). בחלונות ההחלפה נכשלת כשתהליך אחר קורא את הקובץ באותו
    רגע (השרת והסנכרון רצים במקביל) — כך אבדה ב-16:04 הזזה של התיקונים, ו-19 הכרעות נשארו מילה ליד המקום."""
    for attempt in range(tries):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(wait)


def read_json(path: str, tries: int = 8, wait: float = 0.1):
    """קריאה עם ניסיון חוזר: קובץ שנכתב ממש עכשיו בידי תהליך אחר (תפוס לרגע, או חצי כתוב) נקרא שוב."""
    for attempt in range(tries):
        try:
            with io.open(path, encoding="utf-8") as fh:
                return json.load(fh)
        except (PermissionError, ValueError):
            if attempt == tries - 1:
                raise
            time.sleep(wait)


def load(set_id: str, item_id: str) -> dict:
    path = os.path.join(folder(set_id, item_id), FILE)
    if not os.path.exists(path):
        return empty()
    state = read_json(path)
    state.setdefault("version", 0)
    state.setdefault("corrections", [])
    return state


def corrections(set_id: str, item_id: str) -> list[dict]:
    return load(set_id, item_id)["corrections"]


def key_for_folder(path: str) -> tuple[str, str] | None:
    name = os.path.basename(os.path.normpath(path))
    if os.path.normcase(os.path.dirname(os.path.normpath(path))) != os.path.normcase(os.path.normpath(BP)):
        return None
    return FOLDER_KEYS.get(name)


def corrections_for_folder(path: str) -> list[dict]:
    key = key_for_folder(path)
    return corrections(*key) if key else []


def stamp_for_folder(path: str):
    """סימן שמשתנה כשהתיקונים משתנים — לזיכרון מטמון של סרגל (מעבדת ההנחיות)."""
    key = key_for_folder(path)
    if not key:
        return None
    p = os.path.join(folder(*key), FILE)
    return (p, os.path.getmtime(p), os.path.getsize(p)) if os.path.exists(p) else None


def _write(set_id: str, item_id: str, state: dict) -> None:
    """כתיבה בטוחה, כמו write_state של דף השמיעה: לקובץ זמני ואז החלפה, ועותק קודם לגיבויים."""
    base = folder(set_id, item_id)
    os.makedirs(base, exist_ok=True)
    path = os.path.join(base, FILE)
    data = json.dumps(state, ensure_ascii=False, indent=1)
    if os.path.isfile(path):
        backups = os.path.join(base, BACKUPS)
        os.makedirs(backups, exist_ok=True)
        target = os.path.join(backups, time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6] + ".json")
        shutil.copy2(path, target)                                  # עותק, לא העברה: אין רגע שבו הקובץ לא קיים
        for extra in sorted(glob.glob(os.path.join(backups, "*.json")), key=os.path.getmtime)[:-KEEP_BACKUPS]:
            try:
                os.remove(extra)
            except OSError:
                pass
    temp = path + "." + uuid.uuid4().hex[:6] + ".tmp"
    with io.open(temp, "w", encoding="utf-8") as fh:
        fh.write(data)
    replace_file(temp, path)


def _overlaps(a: dict, b: dict) -> bool:
    if a.get("spot") is not None or b.get("spot") is not None:
        return a.get("spot") == b.get("spot")
    return a["ref_start"] < b["ref_end"] and b["ref_start"] < a["ref_end"]


def make_entry(ref_start: int, ref_end: int, old: str, new: str, decision: str, source: str,
               confirmed: bool = False, certain: bool = False, note: str = "", spot: int | None = None) -> dict:
    entry = {"id": uuid.uuid4().hex[:10], "ref_start": int(ref_start), "ref_end": int(ref_end), "old": old,
             "new": new, "decision": decision, "confirmed": bool(confirmed), "excluded": decision == "unclear",
             "certain": bool(certain) and decision != "unclear", "source": source,
             "decided_at": time.strftime("%Y-%m-%d %H:%M:%S"), "note": note}
    if spot is not None:
        entry["spot"] = int(spot)
    return entry


@_locked
def decide(set_id: str, item_id: str, entry: dict | None, remove_id: str | None = None) -> tuple[dict, dict, list]:
    """מוסיף החלטה (ומוחק החלטות קודמות שחופפות לה), או מבטל החלטה לפי id.

    מחזיר (המצב הקודם, המצב החדש, ההחלטות שהוסרו). כל שינוי מעלה את גרסת הסרגל באחד.
    """
    before = load(set_id, item_id)
    current = [dict(c) for c in before["corrections"]]
    removed = []
    if remove_id is not None:
        removed = [c for c in current if c.get("id") == remove_id]
        if not removed:
            raise KeyError("אין החלטה כזאת")
        current = [c for c in current if c.get("id") != remove_id]
    if entry is not None:
        removed += [c for c in current if _overlaps(c, entry)]
        current = [c for c in current if not _overlaps(c, entry)] + [entry]
    current.sort(key=lambda c: (c.get("spot") if c.get("spot") is not None else c["ref_start"], c["ref_end"]))
    after = {"version": int(before.get("version", 0)) + 1, "corrections": current,
             "about": "תיקוני ייחוס מכלי ההשוואה החיצונית. הסרגל המקורי לא השתנה; התיקונים מולבשים עליו בזמן הקריאה."}
    _write(set_id, item_id, after)
    return before, after, removed


@_locked
def apply_change(set_id: str, item_id: str, remove_ids: list[str], add: list[dict]) -> tuple[dict, dict, list]:
    """ביטול או ביצוע שוב של החלטה (מרכז הבדיקות): מוחק החלטות לפי id ומחזיר החלטות שלמות כמו שהיו.

    בטוח: אם החלטה שצריך למחוק כבר לא קיימת, או שהחלטה שחוזרת חופפת להחלטה אחרת שנמצאת עכשיו בסרגל —
    לא נכתב דבר, ונזרקת שגיאה (המקום השתנה מאז). כל שינוי מעלה את גרסת הסרגל באחד.
    """
    before = load(set_id, item_id)
    current = [dict(c) for c in before["corrections"]]
    ids = {c.get("id") for c in current}
    missing = [i for i in remove_ids if i not in ids]
    if missing:
        raise KeyError("ההחלטה כבר השתנתה מאז (אולי בדף אחר), ולכן אי אפשר לבטל או לבצע שוב")
    removed = [c for c in current if c.get("id") in set(remove_ids)]
    current = [c for c in current if c.get("id") not in set(remove_ids)]
    for entry in add:
        if any(_overlaps(c, entry) for c in current):
            raise ValueError("במקום הזה יש עכשיו החלטה אחרת, ולכן אי אפשר להחזיר את הקודמת")
        current.append(dict(entry))
    current.sort(key=lambda c: (c.get("spot") if c.get("spot") is not None else c["ref_start"], c["ref_end"]))
    after = {"version": int(before.get("version", 0)) + 1, "corrections": current,
             "about": before.get("about") or "תיקוני ייחוס מכלי ההשוואה החיצונית. הסרגל המקורי לא השתנה; התיקונים מולבשים עליו בזמן הקריאה."}
    _write(set_id, item_id, after)
    return before, after, removed


@_locked
def remap(set_id: str, item_id: str, before_words: list[str], after_words: list[str], bump: bool = False) -> int:
    """הסרגל המקורי השתנה מתחת לתיקונים (הכרעה חדשה בשמיעה, למשל מקום של 2 מילים שהוכרע ל-3) — מזיזים כל
    תיקון למקומו החדש, כדי שלא יהפוך ל"לא תואם" (09.12.2026, תור הבדיקה).

    היישור בין הרשימה הישנה לחדשה (difflib): תיקון שכל המילים שלו נמצאות בקטע זהה זז יחד איתו. תיקון שנוגע
    בקטע שהשתנה לא זז — הוא יסומן "לא תואם" כמו קודם, ולא יולבש במקום הלא נכון. תיקונים לפי מספר מקום
    (שיעורי הגמרא הנקיים) לא תלויים במקום ברשימה, ולא זזים.
    bump=True: גרסת הסרגל עולה באחד גם אם אף תיקון לא זז (הסרגל עצמו השתנה, וצריך לספור מחדש).
    מחזיר כמה תיקונים זזו. כותב רק כשמשהו השתנה (או bump), עם עותק קודם בגיבויים.
    """
    import difflib
    state = load(set_id, item_id)
    if before_words == after_words and not bump:
        return 0
    blocks = difflib.SequenceMatcher(None, before_words, after_words, autojunk=False).get_matching_blocks()
    moved = 0
    out = []
    for c in state["corrections"]:
        c = dict(c)
        if c.get("spot") is None:
            s, e = int(c["ref_start"]), int(c["ref_end"])
            blk = next((b for b in blocks if b.a <= s and e <= b.a + b.size), None)
            if blk is not None and blk.b != blk.a:
                c["ref_start"], c["ref_end"] = s + blk.b - blk.a, e + blk.b - blk.a
                moved += 1
        out.append(c)
    if not moved and not bump:
        return 0
    out.sort(key=lambda c: (c.get("spot") if c.get("spot") is not None else c["ref_start"], c["ref_end"]))
    after = {**state, "version": int(state.get("version", 0)) + 1, "corrections": out}
    after.setdefault("about", "תיקוני ייחוס מכלי ההשוואה החיצונית. הסרגל המקורי לא השתנה; התיקונים מולבשים עליו בזמן הקריאה.")
    _write(set_id, item_id, after)
    return moved


REANCHOR_WINDOW = 40


def reanchor_plan(base_words: list[str], corrs: list[dict], to_words, window: int = REANCHOR_WINDOW) -> dict:
    """תיקונים "לא תואמים" שהמילים הישנות שלהם נמצאות במרחק קבוע מהמקום הרשום — לאן להחזיר כל אחד (09.12.2026).

    הרקע: הסרגל התקצר במילה אחת בלי שהתיקונים זזו איתו (שמירה שנכתבה ו-remap שלא רץ), ו-19 הכרעות של המשתמש
    הפסיקו לחול; המקומות שלהן חזרו לתור כ"פתוחים". תיקון כזה מזוהה כך: כל התיקונים שאחרי נקודת השינוי רחוקים
    באותו מספר מילים מהמקום שבו המילים הישנות שלהם כתובות.

    כללי הזהירות — תיקון זז רק אם:
      1. המילים הישנות שלו כתובות במקום החדש בדיוק;
      2. אותה הזזה מתאימה לפחות לשני תיקונים סמוכים (ברצף התיקונים הלא-תואמים). תיקון בודד לא זז אף פעם:
         המילה שלו יכולה להיות כתובה במקרה גם ליד, במקום שהמשתמש לא בדק;
      3. המקום החדש לא חופף לתיקון אחר (תקין, או אחד שכבר הוזז) — אחרת הוא נשאר "לא תואם" ומדווח כ"נדרס".
    "נוסע": תיקון שנראה תקין רק במקרה — המילה שלו חוזרת פעמיים ("המרשל המרשל"), ואחרי שהסרגל זז יושבת במקומו הרשום
    ההופעה האחרת שלה. הוא זז יחד עם שכניו כשהתיקון הלא-תואם הקרוב לפניו והקרוב אחריו זזים באותה הזזה, והמילים שלו
    כתובות גם במקום החדש. בלי זה (נמצא בביקורת 10.12) הוא נשאר על המילה הלא נכונה, וחסם את המקום של השכן שלו.
    מחזיר {"moves": [{id, old, from, to, delta}], "left": [{id, old, at, why}]} — בלי לכתוב דבר.
    """
    got = apply(base_words, None, corrs, to_words)
    stale = sorted((c for c in got["stale"] if c.get("spot") is None), key=lambda c: (int(c["ref_start"]), int(c["ref_end"])))
    n = len(base_words)
    options = []                                                    # לכל תיקון: ההזזות האפשריות
    for c in stale:
        s, old = int(c["ref_start"]), to_words(c.get("old") or "")
        options.append([d for d in range(-window, window + 1)
                        if d and old and 0 <= s + d and s + d + len(old) <= n and base_words[s + d:s + d + len(old)] == old])
    # בוחרים לכל תיקון הזזה כך שכמה שפחות פעמים ההזזה מתחלפת בין תיקונים סמוכים, ומעדיפים הזזה קטנה
    idx = [k for k, o in enumerate(options) if o]
    best: list[dict] = []
    for pos, k in enumerate(idx):
        row = {}
        for d in options[k]:
            if pos == 0:
                row[d] = (abs(d) * 0.001, None)
            else:
                prev = best[-1]
                p = min(prev, key=lambda q: prev[q][0] + (0 if q == d else 1))
                row[d] = (prev[p][0] + (0 if p == d else 1) + abs(d) * 0.001, p)
        best.append(row)
    chosen: dict[int, int] = {}
    if best:
        d = min(best[-1], key=lambda q: best[-1][q][0])
        for pos in range(len(idx) - 1, -1, -1):
            chosen[idx[pos]] = d
            d = best[pos][d][1]
    # נוסעים: תיקונים "תקינים" שבאמת שייכים להזזה של השכנים שלהם (ראו למעלה)
    riders = []
    starts = [(int(c["ref_start"]), k) for k, c in enumerate(stale) if k in chosen]
    for c in got["applied"]:
        if c.get("spot") is not None:
            continue
        s, e, old = int(c["ref_start"]), int(c["ref_end"]), to_words(c.get("old") or "")
        before = [k for st, k in starts if st < s]
        after = [k for st, k in starts if st >= e]
        if not before or not after:
            continue
        d = chosen[before[-1]]
        if d != chosen[after[0]] or not old or not (0 <= s + d and e + d <= n) or base_words[s + d:e + d] != old:
            continue
        riders.append((c, d))
    rider_ids = {id(c) for c, _ in riders}
    taken = [(int(c["ref_start"]), int(c["ref_end"])) for c in got["applied"] if id(c) not in rider_ids]
    moves, left = [], []
    for c, d in riders:
        s, e = int(c["ref_start"]), int(c["ref_end"])
        if any(a < e + d and s + d < b for a, b in taken):
            taken.append((s, e))                                    # אין לאן לזוז: נשאר במקומו, כמו קודם
            continue
        taken.append((s + d, e + d))
        moves.append({"id": c.get("id"), "old": c.get("old"), "from": [s, e], "to": [s + d, e + d], "delta": d, "rider": True})
    for k, c in enumerate(stale):
        s, e = int(c["ref_start"]), int(c["ref_end"])
        info = {"id": c.get("id"), "old": c.get("old"), "at": [s, e]}
        if k not in chosen:
            left.append({**info, "why": "המילים הישנות לא נמצאות בסביבה"})
            continue
        d = chosen[k]
        run = sum(1 for j in chosen if chosen[j] == d and all(chosen.get(m) == d for m in range(min(j, k), max(j, k) + 1) if m in chosen))
        if run < 2:
            left.append({**info, "why": "תיקון בודד: אין תיקון שכן שמאשר את ההזזה, ולכן לא מנחשים"})
            continue
        ns, ne = s + d, e + d
        if any(a < ne and ns < b for a, b in taken):
            left.append({**info, "why": "במקום שאליו הוא שייך יש כבר הכרעה אחרת (חדשה יותר)"})
            continue
        taken.append((ns, ne))
        moves.append({"id": c.get("id"), "old": c.get("old"), "from": [s, e], "to": [ns, ne], "delta": d})
    moves.sort(key=lambda m: m["from"][0])
    return {"moves": moves, "left": left}


@_locked
def reanchor(set_id: str, item_id: str, base_words: list[str], to_words, dry: bool = False) -> dict:
    """מחזיר למקומם תיקונים שהסרגל זז מתחתם (reanchor_plan). כותב רק אם יש מה להזיז, עם עותק קודם בגיבויים,
    מעלה את גרסת הסרגל באחד, ורושם את השינוי בהיסטוריה של הסרגל. ההכרעות עצמן (מה נבחר) לא משתנות."""
    state = load(set_id, item_id)
    plan = reanchor_plan(base_words, state["corrections"], to_words)
    if dry or not plan["moves"]:
        return {**plan, "written": False}
    to = {m["id"]: m["to"] for m in plan["moves"]}
    out = []
    for c in state["corrections"]:
        c = dict(c)
        if c.get("id") in to and c.get("spot") is None:
            c["ref_start"], c["ref_end"] = to[c["id"]]
        out.append(c)
    out.sort(key=lambda c: (c.get("spot") if c.get("spot") is not None else c["ref_start"], c["ref_end"]))
    after = {**state, "version": int(state.get("version", 0)) + 1, "corrections": out}
    _write(set_id, item_id, after)
    append_history(set_id, item_id, {"version": after["version"], "version_before": int(state.get("version", 0)), "action": "reanchor",
                                     "moved": plan["moves"], "left": plan["left"], "counts": counts(out)})
    return {**plan, "written": True, "version": after["version"]}


@_locked
def set_certain(set_id: str, item_id: str, cid: str, certain: bool) -> dict:
    """ודאות אינה משנה את הספירה — לכן גרסת הסרגל לא עולה."""
    state = load(set_id, item_id)
    hit = next((c for c in state["corrections"] if c.get("id") == cid), None)
    if hit is None:
        raise KeyError("אין החלטה כזאת")
    if hit.get("excluded"):
        raise ValueError("מקום לא ברור אינו יכול להיות ודאי")
    hit["certain"] = bool(certain)
    _write(set_id, item_id, state)
    return state


def counts(corrs: list[dict]) -> dict:
    decided = [c for c in corrs if not c.get("excluded")]
    return {"total": len(corrs), "changed": sum(1 for c in decided if not c.get("confirmed")),
            "confirmed": sum(1 for c in decided if c.get("confirmed")),
            "excluded": sum(1 for c in corrs if c.get("excluded")),
            "certain": sum(1 for c in decided if c.get("certain")),
            "likely": sum(1 for c in decided if not c.get("certain"))}


# ---------------------------------------------------------------- ההלבשה — המקום היחיד שמשנה סרגל
def apply(base_words: list[str], base_known: list[bool] | None, corrs: list[dict], to_words) -> dict:
    """מלביש תיקונים על רשימת מילים של סרגל.

    to_words: טקסט ← מילים מנורמלות, באותה שיטה שבה הסרגל עצמו נבנה.
    מחזיר words, known (נספר או לא), verified (נבדק בידי אדם), origin (לכל מילה: הטווח בסרגל המקורי),
    applied ו-stale (תיקונים שהמילים הישנות שלהם כבר לא תואמות).
    """
    n = len(base_words)
    known_in = list(base_known) if base_known is not None else [True] * n
    words, known, verified, origin = [], [], [], []
    applied, stale = [], []
    i = 0
    for c in sorted((c for c in corrs if c.get("spot") is None), key=lambda c: (c["ref_start"], c["ref_end"])):
        s, e = int(c["ref_start"]), int(c["ref_end"])
        if not (0 <= s < e <= n) or s < i or to_words(c.get("old") or "") != base_words[s:e]:
            stale.append(c)
            continue
        for k in range(i, s):
            words.append(base_words[k]); known.append(known_in[k]); verified.append(False); origin.append((k, k + 1))
        if c.get("excluded"):
            for k in range(s, e):
                words.append(base_words[k]); known.append(False); verified.append(False); origin.append((s, e))
        else:
            new = base_words[s:e] if c.get("confirmed") else to_words(c.get("new") or "")
            for w in new:
                words.append(w); known.append(True); verified.append(True); origin.append((s, e))
        applied.append(c)
        i = e
    for k in range(i, n):
        words.append(base_words[k]); known.append(known_in[k]); verified.append(False); origin.append((k, k + 1))
    return {"words": words, "known": known, "verified": verified, "origin": origin, "applied": applied, "stale": stale}


# ---------------------------------------------------------------- היסטוריה
def append_history(set_id: str, item_id: str, record: dict) -> None:
    base = folder(set_id, item_id)
    os.makedirs(base, exist_ok=True)
    record = {"stamp": time.strftime("%Y-%m-%d %H:%M:%S"), **record}
    with io.open(os.path.join(base, HISTORY), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_history(set_id: str, item_id: str) -> list[dict]:
    path = os.path.join(folder(set_id, item_id), HISTORY)
    if not os.path.exists(path):
        return []
    out = []
    with io.open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    return out
