# -*- coding: utf-8 -*-
"""הגשת דפי ההשוואה בשמיעה, ושמירה אוטומטית של ההחלטות במחשב (05.12.2026).

עד עכשיו הדף (scripts/listen_compare.py) נפתח כקובץ, וההחלטות נשמרו רק בתוך הדפדפן —
ניקוי של הדפדפן או פתיחה בדפדפן אחר היו מוחקים שעות של שמיעה. דף שנפתח מקובץ לא יכול
לפנות לשרת: השרת דוחה בכוונה בקשות מ"מקור ריק", כי גם דפים זרים (מסגרות סגורות) נראים כך.

לכן השרת מגיש את הדף בעצמו, בכתובת מקומית, ושומר את ההחלטות לקובץ בתיקיית השיעור:
  GET  /listen/<תיקייה>/            הדף
  GET  /listen/<תיקייה>/<קובץ שמע>   ההקלטה (עם קפיצה בתוך הקובץ)
  GET  /listen/<תיקייה>/state        ההחלטות השמורות (או ייבוא חד־פעמי מתיקיית ההורדות)
  POST /listen/<תיקייה>/state        שמירה — הקובץ מוחלף בבת אחת, ונשמרים עותקים קודמים

רק מהמחשב הזה, ורק תיקיות בתוך benchmark_private שיש בהן דף השוואה.
"""
from __future__ import annotations

import glob
import io
import re
import json
import os
import shutil
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(os.path.dirname(HERE), "benchmark_private")
PAGE = "השוואה-בשמיעה.html"
STATE = "החלטות-שמורות.json"
BACKUPS = "גיבויי-החלטות"
KEEP_BACKUPS = 300        # היה 40: ביום עבודה אחד בטלפון נכתבות מאות שמירות, והראיות לתקלה של 09.12 כמעט נמחקו
MAX_STATE_BYTES = 5_000_000
AUDIO_TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4", ".ogg": "audio/ogg", ".opus": "audio/ogg"}


REVIEWS = "reviews"          # בדיקות שנפתחו מהעורך: benchmark_private/reviews/r-<מזהה התמלול>


def lesson_dir(name: str) -> str | None:
    """תיקיית שיעור מוכרת בלבד: שם פשוט (בלי נתיב), בתוך benchmark_private, ויש בה דף השוואה.
    שמות שמתחילים ב-r- הם בדיקות מהעורך, בתוך תת־התיקייה reviews."""
    if not name or name != os.path.basename(name) or name.startswith("."):
        return None
    path = os.path.join(ROOT, REVIEWS, name) if name.startswith("r-") else os.path.join(ROOT, name)
    return path if os.path.isfile(os.path.join(path, PAGE)) else None


def _rcorr():
    scripts = os.path.join(os.path.dirname(HERE), "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import reference_corrections as rcorr
    return rcorr


def read_state(folder: str) -> dict:
    path = os.path.join(folder, STATE)
    if os.path.isfile(path):
        return _rcorr().read_json(path)                             # עם ניסיון חוזר: תהליך אחר אולי כותב ממש עכשיו
    return {}


def ruler_log(folder: str, text: str) -> None:
    """יומן קצר של מה שקרה לסרגל (הזזה שנכשלה, תיקון אוטומטי), כדי שתקלה לא תיבלע בשקט."""
    try:
        real = os.path.normcase(os.path.abspath(os.path.join(os.path.dirname(HERE), "benchmark_private")))
        if not os.path.normcase(os.path.abspath(folder)).startswith(real):
            return                                                  # עותק זמני של בדיקה אוטומטית: לא ביומן האמיתי
        logs = os.path.join(os.path.dirname(HERE), "logs")
        os.makedirs(logs, exist_ok=True)
        with io.open(os.path.join(logs, "ruler.log"), "a", encoding="utf-8") as handle:
            handle.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {os.path.basename(folder)}  {text}\n")
    except OSError:
        pass


def write_state(folder: str, state: dict) -> str:
    """כתיבה בטוחה: לקובץ זמני ואז החלפה בבת אחת, ועותק קודם לתיקיית הגיבויים."""
    state = {**state, "saved_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    data = json.dumps(state, ensure_ascii=False, indent=1)
    path = os.path.join(folder, STATE)
    if os.path.isfile(path):
        backups = os.path.join(folder, BACKUPS)
        os.makedirs(backups, exist_ok=True)
        # עותק (לא העברה): אין רגע שבו הקובץ לא קיים. השם כולל חלקי שנייה, כדי ששתי שמירות באותה שנייה לא ידרסו זו את זו
        shutil.copy2(path, os.path.join(backups, time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}.json"))
        old = sorted(glob.glob(os.path.join(backups, "*.json")))
        for extra in old[:-KEEP_BACKUPS]:
            try:
                os.remove(extra)
            except OSError:
                pass
    temp = path + f".{os.getpid()}-{int(time.time() * 1e6) % 1000000}.tmp"
    with io.open(temp, "w", encoding="utf-8") as handle:
        handle.write(data)
    _rcorr().replace_file(temp, path)
    return state["saved_at"]


# ---------------------------------------------------------------- תור הבדיקה והטלפון (09.12.2026)
# שמירה אחת בכל פעם לכל קובצי ההכרעות: דף השמיעה ותור הבדיקה (גם מהטלפון) כותבים לאותו קובץ.
STATE_LOCK = _rcorr().RULER_LOCK        # 09.12.2026: נעילה משותפת גם בין השרת לסנכרון, ולא רק בין חוטים
QUIZ = "quiz"          # meta.quiz: {מקום: {value, via, certain, at}} — הכרעות שנעשו בתור הבדיקה


def keep_quiz_answers(old: dict, new: dict) -> dict:
    """דף שמיעה שנפתח לפני שענית בטלפון לא יודע על התשובה, ושולח את כל המצב שלו בלעדיה. בלי זה, השמירה
    האוטומטית שלו (כל שתי שניות) הייתה מוחקת את התשובה. לכן: מקום שנענה בתור הבדיקה, והדף שולח אותו ריק —
    התשובה נשארת. אם הדף שולח ערך אחר — הדף קובע (שינית את ההכרעה בדף השמיעה), והסימון יורד.
    ביטול של תשובה כזאת נעשה בטלפון או בלשונית "תור בדיקה" שבדף ההקלטה."""
    marks = ((old.get("meta") or {}).get(QUIZ) or {})
    if not marks:
        return new
    new = dict(new)
    dec = dict(new.get("decisions") or {})
    refs, times = dict(new.get("refs") or {}), dict(new.get("times") or {})
    meta = dict(new.get("meta") or {})
    incoming = dict(meta.get(QUIZ) or {})
    old_dec, old_refs, old_times = old.get("decisions") or {}, old.get("refs") or {}, old.get("times") or {}
    kept = dict(incoming)
    for key, mark in marks.items():
        if key in incoming:
            continue
        have = dec.get(key)
        if have is None:
            if old_dec.get(key) is None:
                continue
            dec[key] = old_dec[key]
            if key in old_refs:
                refs[key] = old_refs[key]
            if key in old_times:
                times[key] = old_times[key]
            kept[key] = mark
        elif have == mark.get("value"):
            kept[key] = mark
    meta[QUIZ] = kept
    new.update(decisions=dec, refs=refs, times=times, meta=meta)
    return new


def _ruler_key(folder: str):
    """(מבחן, הקלטה) כשההכרעות של התיקייה בונות סרגל שיש עליו תיקונים לפי מקום ברשימת מילים (זילברמן)."""
    import sys
    scripts = os.path.join(os.path.dirname(HERE), "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import reference_corrections as rcorr
    return rcorr.key_for_folder(folder)


def save_state(folder: str, state: dict, old: dict | None = None, protect: bool = True, forget: bool = True) -> str:
    """שמירת הכרעות של תיקייה — הדרך האחת (דף השמיעה ותור הבדיקה):
    1. תשובות מתור הבדיקה לא נמחקות בידי דף ישן (protect);
    2. הקובץ נכתב בבטחה (write_state);
    3. אם ההכרעות בונות סרגל (זילברמן) והסרגל זז — תיקוני הסרגל זזים איתו (reference_corrections.remap),
       כדי שלא יהפכו ל"לא תואמים"; והלוח שבזיכרון נשכח (forget), כי הוא נספר מול הסרגל הקודם."""
    with STATE_LOCK:
        old = read_state(folder) if old is None else old
        if protect:
            state = keep_quiz_answers(old, state)
        key = _ruler_key(folder)
        before = None
        if key and old:
            try:
                before = _ruler_words(folder, old)
            except Exception:  # noqa: BLE001 — בלי סרגל לפני אין מה להזיז; השמירה עצמה ממשיכה
                before = None
        saved_at = write_state(folder, state)
        after = None
        if key and before is not None:
            try:
                after = _ruler_words(folder, state)
                if after != before:
                    import reference_corrections as rcorr
                    rcorr.remap(key[0], key[1], before, after)
                    if forget:
                        try:
                            import decisions
                            decisions.forget_board(*key)
                        except Exception:  # noqa: BLE001 — מרכז הבדיקות לא נטען; אין לוח בזיכרון
                            pass
            except Exception as err:  # noqa: BLE001
                print(f"  ⚠️ listen state saved, ruler remap failed: {err}")
                ruler_log(folder, f"הזזת התיקונים נכשלה אחרי שמירת ההכרעות: {type(err).__name__}: {err}")
        if key:
            heal_ruler(folder, key, after)
        return saved_at


def heal_ruler(folder: str, key=None, words: list[str] | None = None) -> dict | None:
    """רשת ביטחון (09.12.2026): אם הזזת התיקונים לא רצה או נכשלה פעם (ההכרעות נכתבו, והתיקונים נשארו מילה אחת
    ליד המקום), מחזירים אותם למקומם לפי המילים הישנות שלהם. רצה אחרי כל שמירה ולפני כל העלאה לענן, ולא עושה דבר
    כשהכול תואם. מחזירה את מה שהוזז, או None."""
    try:
        key = key or _ruler_key(folder)
        if not key:
            return None
        import reference_corrections as rcorr
        from relisten_rerun import reference_words
        if words is None:
            words = _ruler_words(folder, read_state(folder))
        got = rcorr.reanchor(key[0], key[1], words, reference_words)
        if got.get("left"):
            ruler_log(folder, "תיקונים לא תואמים שלא הוחזרו: " + "; ".join(f"{x['id']} {x['at']} ({x['why']})" for x in got["left"][:12]))
        if got.get("written"):
            print(f"  🔧 ruler healed: {len(got['moves'])} corrections moved back, {len(got['left'])} left")
            ruler_log(folder, f"הוחזרו למקומם {len(got['moves'])} תיקונים: " + ", ".join(f"{m['id']} {m['from'][0]}→{m['to'][0]}" for m in got["moves"][:30]))
            try:
                import decisions
                decisions.forget_board(*key)
            except Exception:  # noqa: BLE001
                pass
            return got
    except Exception as err:  # noqa: BLE001 — רשת ביטחון לא מפילה שמירה
        print(f"  ⚠️ ruler heal failed: {err}")
        ruler_log(folder, f"רשת הביטחון נכשלה: {type(err).__name__}: {err}")
    return None


def _ruler_words(folder: str, state: dict) -> list[str]:
    import external_compare as ec
    from relisten_rerun import known_reference_base
    return [w for w, _ in known_reference_base(folder, ec.lesson_until(folder), saved=state)]


def merge_states(base: dict, extra: dict) -> dict:
    """איחוד שני מצבים: מה שב-extra גובר לכל מקום שהוא מכיל; סימוני מילים מתאחדים בלי כפילות."""
    out = dict(base)
    for key in ("decisions", "refs", "times"):
        out[key] = {**(base.get(key) or {}), **(extra.get(key) or {})}
    marks = {f"{m.get('spot')}|{m.get('where')}|{m.get('i')}": m for m in (base.get("word_marks") or [])}
    marks.update({f"{m.get('spot')}|{m.get('where')}|{m.get('i')}": m for m in (extra.get("word_marks") or [])})
    out["word_marks"] = list(marks.values())
    for key in ("audio", "names"):
        out[key] = extra.get(key) or base.get(key)
    if extra.get("imported_from"):
        out["imported_from"] = extra["imported_from"]
    return out


def audio_is_unique(audio: str) -> bool:
    """האם רק לשיעור אחד יש קובץ שמע בשם הזה. בשיעורי הגמרא הנקיים כולם נקראים audio.mp3."""
    count = 0
    for path in glob.glob(os.path.join(ROOT, "*", "השוואה.json")) + glob.glob(os.path.join(ROOT, REVIEWS, "*", "השוואה.json")):
        try:
            with io.open(path, encoding="utf-8") as handle:
                if json.load(handle).get("audio") == audio:
                    count += 1
        except (OSError, ValueError):
            continue
    return count <= 1


def import_from_downloads(audio: str, newer_than: float = 0, folder_name: str | None = None) -> dict:
    """קובץ ההחלטות האחרון שהדף הישן (מקובץ) הוריד לתיקיית ההורדות, לאותה הקלטה — רק אם חדש
    מהשמירה האחרונה במחשב (newer_than), כדי שלא יוחזר שוב ושוב מצב ישן.

    שיוך לשיעור: אם בקובץ רשומה התיקייה — רק לתיקייה הזו. אם לא — רק כששם קובץ השמע ייחודי לשיעור אחד.
    (08.12.2026: הכרעות של שיעור הרב דהן יובאו לשיעור הרב סגל, כי לשניהם השמע נקרא audio.mp3.)"""
    if not audio:
        return {}
    downloads = os.path.join(os.path.expanduser("~"), "Downloads")
    unique = None
    for path in sorted(glob.glob(os.path.join(downloads, "החלטות-השוואה*.json")), key=os.path.getmtime, reverse=True):
        if os.path.getmtime(path) <= newer_than:
            break
        try:
            with io.open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            continue
        if data.get("audio") != audio:
            continue
        if data.get("folder"):
            if folder_name and data["folder"] != folder_name:
                continue
        else:
            if unique is None:
                unique = audio_is_unique(audio)
            if not unique:
                continue
        return {**data, "imported_from": os.path.basename(path)}
    return {}


SAFE = re.compile(r"[^0-9A-Za-z֐-׿\-]+")


def safe_name(text: str, fallback: str) -> str:
    """שם קובץ בטוח מתוך שם נוסח: אותיות, ספרות ומקפים בלבד."""
    name = SAFE.sub("-", (text or "").strip()).strip("-")[:60]
    return name or fallback


def create_review(review_id: str, title: str, main: str, base: str, versions: list[dict], audio_name: str,
                  audio_bytes: bytes, origin: str) -> dict:
    """בונה דף בדיקה לתמלול מהעורך. אם כבר יש בדיקה עם הכרעות — לא בונים מחדש (המקומות היו זזים
    וההכרעות היו מתבלבלות); מחזירים את הקיימת."""
    rid = "r-" + safe_name(review_id, "x")[:40]
    folder = os.path.join(ROOT, REVIEWS, rid)
    if os.path.isfile(os.path.join(folder, PAGE)) and read_state(folder).get("decisions"):
        return {"url": f"/listen/{rid}/", "existing": True}
    os.makedirs(folder, exist_ok=True)
    for old in glob.glob(os.path.join(folder, "*.json")) + glob.glob(os.path.join(folder, "*.txt")):
        if os.path.basename(old) != STATE:
            os.remove(old)
    names, used = {}, set()
    for index, version in enumerate(versions):
        name = safe_name(version.get("name", ""), f"נוסח-{index + 1}")
        while name in used:
            name += "-2"
        used.add(name)
        names[version.get("name", "")] = name
        timings = version.get("word_timings") or []
        if timings:
            with io.open(os.path.join(folder, name + ".json"), "w", encoding="utf-8") as handle:
                json.dump({"text": version.get("text", ""), "wordTimings": timings}, handle, ensure_ascii=False)
        else:
            with io.open(os.path.join(folder, name + ".txt"), "w", encoding="utf-8") as handle:
                handle.write(version.get("text", ""))
    ext = os.path.splitext(audio_name or "")[1].lower()
    ext = ext if ext in AUDIO_TYPES else ".mp3"
    audio_file = "הקלטה" + ext
    with open(os.path.join(folder, audio_file), "wb") as handle:
        handle.write(audio_bytes)
    import sys
    scripts = os.path.join(os.path.dirname(HERE), "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import listen_compare  # noqa: E402 — הכלי שבונה את הדף
    listen_compare.build(folder, names.get(main, main), audio_file, 1e9, base=names.get(base, base) if base else None,
                         editor={"transcriptId": review_id, "title": title, "origin": origin})
    with io.open(os.path.join(folder, "פרטים.json"), "w", encoding="utf-8") as handle:
        json.dump({"transcript_id": review_id, "title": title, "created": time.strftime("%Y-%m-%d %H:%M:%S"),
                   "versions": list(names.values())}, handle, ensure_ascii=False)
    return {"url": f"/listen/{rid}/", "existing": False}


def _replace_rules():
    lab = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "lab")
    if lab not in sys.path:
        sys.path.insert(0, lab)
    import replace_rules
    return replace_rules


def _queue_target(folder: str):
    """אם התיקייה היא של הקלטה שמרכז הבדיקות מודד — (מבחן, פריט, check_queue); אחרת None.
    דרך מרכז הבדיקות שינוי בכלל נרשם גם בהיסטוריה של הסרגל, והלוח נספר מחדש."""
    try:
        _replace_rules()
        import check_queue as cq
        same = lambda a, b: os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))   # noqa: E731
        for set_id in cq.ec.KNOWN_LESSONS:                            # זילברמן, ושיעורים כמותו (שפירא לחנוכה)
            if same(folder, cq.ec.lesson_folder(set_id)):
                return set_id, "lesson", cq
        if same(os.path.dirname(folder), cq.ec.BP) and cq.listen_folder("clean-gemara", os.path.basename(folder)):
            item = os.path.basename(folder)
            if cq.ec.resolve_item("clean-gemara", item) == item:
                return "clean-gemara", item, cq
    except Exception:  # noqa: BLE001 — בלי מרכז הבדיקות הכלל עדיין נשמר בתיקייה
        return None
    return None


def change_rules(folder: str, body: dict) -> dict:
    """הוספה, עריכה או ביטול של כלל החלפה מדף השמיעה.
    body: {from: [...], to, prefixes, strip, after, next, sure, scope}; עם edit: מזהה — עריכה של כלל קיים; או {remove: מזהה}."""
    rr = _replace_rules()
    if not isinstance(body, dict):
        raise ValueError("בקשה לא תקינה")
    target = _queue_target(folder)
    if isinstance(body.get("set_topics"), list):                                  # הנושאים של השיעור
        if target:
            target[2].set_topics({"set": target[0], "item": target[1], "topics": body["set_topics"]}, via="desktop")
        else:
            rr.set_topics(folder, body["set_topics"])
        return {"rules": rr.load(folder), "topics": rr.topics_of(folder)}
    if body.get("remove"):
        rule_id = str(body["remove"])[:80]
        if target:
            target[2].remove_rule({"set": target[0], "item": target[1], "id": rule_id}, via="desktop")
        elif rr.remove(folder, rule_id) is None:
            raise ValueError("אין כלל כזה, או שכבר בוטל")
    else:
        raw = body.get("from") if isinstance(body.get("from"), list) else []
        raw = [str(w).strip() for w in raw if str(w).strip()]
        if len(raw) > 30:
            raise ValueError("יותר מדי צורות בכלל אחד (עד 30)")
        to = str(body.get("to") or "").strip()
        if any(len(w.split()) != 1 for w in raw + [to]):
            raise ValueError("כלל החלפה הוא של מילה אחת במילה אחת")
        prefixes = body.get("prefixes", True) is not False
        after = body.get("after") if isinstance(body.get("after"), list) else str(body.get("after") or "").replace(",", " ").split()
        after = [str(a).strip() for a in after if str(a).strip()]                # תנאי: רק אחרי אחת מהמילים האלה
        scope = "global" if body.get("scope") == "global" else "lesson"          # כלל קבוע: לכל השיעורים
        nxt = body.get("next") if isinstance(body.get("next"), list) else str(body.get("next") or "").replace(",", " ").split()
        nxt = [str(a).strip() for a in nxt if str(a).strip()]                    # תנאי: רק לפני אחת מהמילים האלה
        if len(after) > 12 or len(nxt) > 12:                                     # לא חותכים בשקט: עריכה הייתה מוחקת מילים
            raise ValueError("יותר מדי מילים בתנאי אחד (עד 12)")
        sure = body.get("sure", True) is not False                               # לא ודאי = "אחוזים גבוהים": מציע, לא מחליף
        topics = body.get("topics") if isinstance(body.get("topics"), list) else None   # כלל קבוע "לפי נושא"
        if body.get("edit"):                                                     # עריכה: הכלל נשמר כפי שנשלח, באותו מזהה
            rule_id = str(body["edit"])[:80]
            raw_from = [rr.core(w) for w in raw if rr.core(w)]
            if target:
                target[2].edit_rule({"set": target[0], "item": target[1], "id": rule_id, "from": raw_from, "to": to, "prefixes": prefixes,
                                     "after": after, "next": nxt, "sure": sure, "scope": scope, "topics": topics}, via="desktop")
            else:
                rr.update(folder, rule_id, raw_from, to, prefixes=prefixes, after=after, nxt=nxt, sure=sure, scope=scope, topics=topics)
            return {"rules": rr.load(folder), "topics": rr.topics_of(folder)}
        # strip: כן — האות המשותפת יורדת; לא — כפי שנכתב; לא נמסר — ה' הידיעה יורדת לבד (כמו בטלפון)
        strip = body.get("strip")
        sources, to = rr.normalize_pair(raw, to, strip=False if not prefixes else (None if strip is None else bool(strip)))
        if not sources or not to:
            raise ValueError("כלל החלפה צריך מילה שגויה ומילה נכונה, שונות זו מזו")
        if target:
            target[2].add_rule({"set": target[0], "item": target[1], "from": sources, "to": to, "prefixes": prefixes, "asis": True, "after": after,
                                "next": nxt, "sure": sure, "scope": scope, "topics": topics}, via="desktop")
        else:
            rr.add(folder, sources, to, prefixes=prefixes, via="desktop", asis=True, after=after, scope=scope, nxt=nxt, sure=sure, topics=topics)
    return {"rules": rr.load(folder), "topics": rr.topics_of(folder)}


def register_listen_compare_routes(app, allowed) -> None:
    from flask import jsonify, request, send_file

    @app.route("/listen/create", methods=["POST"])
    def listen_create():
        if not allowed(request):
            return jsonify({"error": "בדיקה בשמיעה זמינה רק מהמחשב הזה עצמו."}), 403
        try:
            versions = json.loads(request.form.get("versions") or "[]")
            main, base = request.form.get("main", ""), request.form.get("base", "")
            audio = request.files.get("audio")
            if not audio or len(versions) < 2:
                return jsonify({"error": "צריך הקלטה ולפחות שני נוסחים"}), 400
            if not any(v.get("name") == main and v.get("word_timings") for v in versions):
                return jsonify({"error": "לנוסח הראשי חסרים זמני מילים"}), 400
            result = create_review(request.form.get("transcript_id", "") or str(int(time.time())),
                                   request.form.get("title", ""), main, base, versions, audio.filename or "", audio.read(),
                                   request.headers.get("Origin", ""))
            return jsonify(result)
        except (ValueError, KeyError, SystemExit) as error:
            return jsonify({"error": f"בניית הבדיקה נכשלה: {error}"}), 400

    def guard():
        if not allowed(request):
            return jsonify({"error": "דף ההשוואה זמין רק מהמחשב הזה עצמו."}), 403
        return None

    @app.route("/listen/<name>/", methods=["GET"])
    def listen_page(name):
        blocked = guard()
        if blocked:
            return blocked
        folder = lesson_dir(name)
        if not folder:
            return jsonify({"error": "אין דף השוואה בשם הזה"}), 404
        response = send_file(os.path.join(folder, PAGE), mimetype="text/html", max_age=0)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.route("/listen/<name>/state", methods=["GET", "POST"])
    def listen_state(name):
        blocked = guard()
        if blocked:
            return blocked
        folder = lesson_dir(name)
        if not folder:
            return jsonify({"error": "אין דף השוואה בשם הזה"}), 404
        if request.method == "GET":
            state = read_state(folder)
            audio = request.args.get("audio", "")
            newer = import_from_downloads(audio, newer_than=os.path.getmtime(os.path.join(folder, STATE)) if state else 0,
                                          folder_name=name)
            if newer:
                # הדף הישן (מקובץ) הוריד החלטות אחרי השמירה האחרונה — ממזגים: ההורדה גוברת לכל מקום שבה
                state = merge_states(state, newer)
                save_state(folder, state)
            return jsonify(state)
        if request.content_length and request.content_length > MAX_STATE_BYTES:
            return jsonify({"error": "גדול מדי"}), 413
        state = request.get_json(silent=True)
        if not isinstance(state, dict) or not isinstance(state.get("decisions"), dict):
            return jsonify({"error": "חסרות החלטות"}), 400
        return jsonify({"saved_at": save_state(folder, state), "decisions": len(state["decisions"])})

    @app.route("/listen/<name>/rules", methods=["GET", "POST"])
    def listen_rules(name):
        """כללי ההחלפה של ההקלטה ("כל X הוא Y"): רשימה, הוספה וביטול. אותו קובץ שהטלפון ומרכז הבדיקות קוראים."""
        blocked = guard()
        if blocked:
            return blocked
        folder = lesson_dir(name)
        if not folder:
            return jsonify({"error": "אין דף השוואה בשם הזה"}), 404
        if request.method == "GET":
            return jsonify({"rules": _replace_rules().load(folder), "topics": _replace_rules().topics_of(folder)})
        try:
            return jsonify(change_rules(folder, request.get_json(silent=True)))
        except (ValueError, KeyError) as error:
            return jsonify({"error": str(error.args[0] if error.args else error)}), 400

    @app.route("/listen/<name>/<path:filename>", methods=["GET"])
    def listen_audio(name, filename):
        blocked = guard()
        if blocked:
            return blocked
        folder = lesson_dir(name)
        kind = AUDIO_TYPES.get(os.path.splitext(filename)[1].lower())
        if not folder or not kind or filename != os.path.basename(filename):
            return jsonify({"error": "לא נמצא"}), 404
        path = os.path.join(folder, filename)
        if not os.path.isfile(path):
            return jsonify({"error": "לא נמצא"}), 404
        return send_file(path, mimetype=kind, conditional=True)
