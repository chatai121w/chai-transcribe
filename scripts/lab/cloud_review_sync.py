# -*- coding: utf-8 -*-
"""בדיקת תמלולים בענן — הסנכרון במחשב (08.12.2026).

הטלפון בודק את הטקסט הנכון של הקלטות המבחן גם כשהמחשב כבוי: המקומות והקטעים יושבים בענן של האתר
(טבלאות review_items / review_answers ומאגר הקבצים הפרטי review-clips — ראו
supabase/migrations/20261208200000_cloud_review.sql). הקובץ הזה הוא הצד של המחשב:

  משיכה (pull) — קודם: תשובות מהטלפון שעוד לא הוחלו → מוחלות באותה דרך בדיוק כמו בבדיקה המקומית
      (check_queue.decide / check_queue.undo: מקום בסרגל → קובץ התיקונים דרך decisions.decide; מקום בדף השמיעה
      → קובץ ההכרעות של דף השמיעה), עם המקור "נענה בטלפון (ענן)". אחר כך מסמנים applied_at.
      מקום שכבר הוכרע אחרת במחשב → הראשון קובע: ההכרעה המקומית נשארת, והתשובה מסומנת conflict עם הערה
      שהטלפון מציג. הוכרע במחשב בדיוק כך → מסומן כהוחל, בלי לשנות כלום.
  העלאה (push) — אחר כך: התור מ-check_queue (מהחשוד ביותר) לכל הקלטה שנבחרה. רק מקומות חדשים או שהשתנו
      נשלחים; לכל מקום עם זמנים נחתך קטע שמע קצר (אופוס, 24 קילוביט לשנייה, מונו, החלון ועוד 1.5 שניות לכל
      צד). מקום שיצא מהתור (הוכרע במחשב) — נסגר בענן (closed) ולא מוצג יותר בטלפון.

כניסה לענן: כמשתמש הרגיל של האתר (אותו מנהל שמריץ את המיגרציות במחשב הזה):
  האימייל — REVIEW_SYNC_EMAIL, ואם אין — MIGRATION_ADMIN_EMAIL מתוך .env.migrations.local;
  הסיסמה  — REVIEW_SYNC_PASSWORD, ואם אין — MIGRATION_ADMIN_PASSWORD (משתנה סביבה קבוע במחשב, או בקובץ הנ"ל).
  שום סוד לא נכתב בקוד, ולא מודפס ביומן.

שימוש:
  python scripts/lab/cloud_review_sync.py once            # משיכה ואז העלאה (זילברמן ושפירא כברירת מחדל)
  python scripts/lab/cloud_review_sync.py once --all      # כל ההקלטות שיש להן תור בדיקה
  python scripts/lab/cloud_review_sync.py push --target zilberman/lesson --limit 40
  python scripts/lab/cloud_review_sync.py pull --dry-run  # מה היה קורה, בלי לכתוב כלום
  python scripts/lab/cloud_review_sync.py loop --every 600
  python scripts/lab/cloud_review_sync.py once --mock-dir <תיקייה>   # ענן מדומה בתיקייה מקומית (בדיקות / לפני המיגרציה)
יומן: logs/cloud-review-sync.log
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time
import uuid
from urllib.parse import quote

LAB = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(LAB))
for _p in (LAB, os.path.join(ROOT, "scripts"), os.path.join(ROOT, "server")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LOG_PATH = os.path.join(ROOT, "logs", "cloud-review-sync.log")
LOCK_PATH = os.path.join(ROOT, "logs", "cloud-review-sync.lock")
CLIP_CACHE = os.path.join(ROOT, "benchmark_private", "cloud_review", "clips")
BUCKET = "review-clips"
VIA = "cloud"
VIA_HE = "נענה בטלפון (ענן)"
MARGIN = 6.0            # שניות לפני ואחרי המקום בקטע (09.12.2026: היה 1.5, ו"עוד לפני / עוד אחרי" בטלפון נעצר מיד)
MAX_CLIP = 40.0         # קטע ארוך מזה נחתך (מקום ארוך במיוחד)
BITRATE = "24k"
DEFAULT_TARGETS = [("zilberman", "lesson"), ("shapira", "lesson")]      # שפירא לחנוכה: נוסף 12.12.2026
ITEM_COLUMNS = ("set_id", "item_id", "set_title", "item_title", "place_key", "kind", "spot_id", "ref_start", "ref_end",
                "old_key", "tier", "priority", "score", "why", "context_before", "place", "context_after", "readings",
                "t0", "t1", "clip_path", "clip_t0", "clip_t1", "status", "content_hash", "source_version", "owner_id")


# ====================================================================== יומן
def log(msg: str) -> None:
    line = time.strftime("%Y-%m-%d %H:%M:%S") + "  " + msg
    try:
        print(line, flush=True)
    except UnicodeEncodeError:
        print(line.encode("utf-8", "replace").decode("ascii", "replace"), flush=True)
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 2_000_000:   # יומן גדול — שומרים עותק אחד ישן
            os.replace(LOG_PATH, LOG_PATH + ".1")
        with io.open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


# ====================================================================== חלון הקטע
def clip_window(t0, t1, duration: float | None = None, margin: float = MARGIN, max_len: float = MAX_CLIP):
    """(התחלה, סוף) של הקטע בהקלטה המלאה: המקום ועוד margin לכל צד, בתוך גבולות ההקלטה.
    מקום בלי זמן — None. מקום ארוך מ-max_len — נחתך סביב תחילתו. מקום בלי סוף (t1 חסר) — 2 שניות."""
    if t0 is None:
        return None
    t0 = float(t0)
    t1 = float(t1) if t1 is not None else t0 + 2.0
    if t1 < t0:
        t0, t1 = t1, t0
    a = max(0.0, t0 - margin)
    b = t1 + margin
    if duration is not None:
        b = min(float(duration), b)
        a = min(a, max(0.0, b - 0.5))
    if b - a > max_len:
        b = a + max_len
    return round(a, 2), round(b, 2)


def place_in_clip(t0, t1, clip_t0, clip_t1) -> tuple[float, float] | None:
    """המקום בתוך הקטע (שניות מתחילת הקטע). אותו חשבון כמו בטלפון (src/lib/review/clipWindow.ts)."""
    if t0 is None or clip_t0 is None or clip_t1 is None:
        return None
    length = float(clip_t1) - float(clip_t0)
    s = max(0.0, min(length, float(t0) - float(clip_t0)))
    e = max(s, min(length, (float(t1) if t1 is not None else float(t0) + 2.0) - float(clip_t0)))
    return round(s, 2), round(e, 2)


def clip_path(owner: str, set_id: str, item_id: str, a: float, b: float) -> str:
    """נתיב הקטע במאגר: התיקייה הראשונה היא מזהה המשתמש (כך דורשות ההרשאות במאגר)."""
    safe = lambda s: re.sub(r"[^A-Za-z0-9_.-]", "_", s)            # noqa: E731
    return f"{owner}/{safe(set_id)}/{safe(item_id)}/{int(round(a * 100))}-{int(round(b * 100))}.ogg"


SEG_LEN = 300.0         # השמע המלא של ההקלטה עולה בקטעים של חמש דקות (כל קובץ במאגר מוגבל ל-2 מגה)...
SEG_PAD = 15.0          # ...עם 15 שניות חפיפה מכל צד, כדי שאפשר יהיה לשמוע גם מילה שבקצה הקטע עם מה שלפניה ואחריה


def full_audio_base(owner: str, set_id: str, item_id: str, src: str) -> str:
    """התיקייה במאגר של השמע המלא (לתצוגת "התמלול המלא" בטלפון). גודל הקובץ בשם: שמע אחר = תיקייה אחרת."""
    safe = lambda s: re.sub(r"[^A-Za-z0-9_.-]", "_", s)            # noqa: E731
    return f"{owner}/{safe(set_id)}/{safe(item_id)}/full-{os.path.getsize(src)}"


def full_segments(duration: float, seg: float = SEG_LEN, pad: float = SEG_PAD) -> list[tuple[int, float, float]]:
    """(מספר הקטע, התחלה, סוף) לכל קטע של השמע המלא. קטע k מכסה את [k·seg − pad, (k+1)·seg + pad], בתוך ההקלטה."""
    out, k = [], 0
    while k * seg < duration:
        out.append((k, round(max(0.0, k * seg - pad), 2), round(min(float(duration), (k + 1) * seg + pad), 2)))
        k += 1
    return out


_MEDIA = {"broken": False}


def _run_media(cmd: list[str], timeout: float, out_file: str | None = None) -> int:
    """מפעיל את תוכנת השמע בלי צינורות פלט, ובלי לחכות לה אחרי הזמן הקצוב (10.12.2026): התוכנה נתקעה במחשב בתהליך
    שאי אפשר לעצור, ו-subprocess.run חיכה לו לנצח — וכל הסנכרון נתקע (גם התשובות מהטלפון לא נקלטו). אחרי תקיעה
    אחת לא מפעילים אותה שוב באותו סבב: קטעי השמע מחכים לסבב הבא, וכל השאר ממשיך."""
    if _MEDIA["broken"]:
        raise subprocess.TimeoutExpired(cmd, 0)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    sink = open(out_file, "wb") if out_file else subprocess.DEVNULL
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=sink, stderr=subprocess.DEVNULL, creationflags=flags)
        try:
            return proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            _MEDIA["broken"] = True
            try:
                proc.kill()
            except OSError:
                pass
            log("תוכנת השמע לא הגיבה — קטעי השמע נדחים לסבב הבא")
            raise
    finally:
        if out_file:
            sink.close()


def cut_clip(src: str, a: float, b: float, out: str) -> str:
    """חיתוך קטע לאופוס מונו (מילים מדוברות — 24 קילוביט לשנייה מספיקים). מחזיר את הנתיב; קיים — לא חותך שוב."""
    if os.path.exists(out) and os.path.getsize(out) > 0:
        return out
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".part.ogg"
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{a:.2f}", "-t", f"{b - a:.2f}", "-i", src,
           "-vn", "-ac", "1", "-ar", "48000", "-c:a", "libopus", "-b:a", BITRATE, "-application", "voip", tmp]
    code = _run_media(cmd, 120)
    if code != 0:
        raise subprocess.CalledProcessError(code, cmd)
    os.replace(tmp, out)
    return out


# ====================================================================== שורת מקום לענן
def _hash(row: dict) -> str:
    keep = {k: row.get(k) for k in ("kind", "spot_id", "ref_start", "ref_end", "old_key", "tier", "priority", "why",
                                    "context_before", "place", "context_after", "readings", "t0", "t1", "item_title")}
    return hashlib.sha1(json.dumps(keep, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:20]


def item_row(q: dict, it: dict, priority: int) -> dict:
    """מקום אחד מהתור (check_queue) ← שורה בטבלה review_items (בלי מזהה המשתמש ובלי הקטע)."""
    readings = [{"text": r.get("text") or "", "key": r.get("key") or "", "count": int(r.get("count") or 0),
                 "families": list(r.get("families") or []), "names": list(r.get("names") or [])[:12],
                 "is_ref": bool(r.get("is_ref")), "is_main": bool(r.get("is_main"))} for r in it.get("readings") or []]
    # דרגת המשמעות נוסעת בתוך הנוסח הראשון (09.12.2026): כך היא מגיעה לאפליקציה בלי לשנות את הטבלה בענן
    sev = it.get("severity")
    if sev and readings:
        readings[0]["sev"] = {"level": int(sev["level"]), "label": sev["label"], "why": sev["why"], "rank": int(sev["rank"])}
    # סימונים לאפליקציה, באותה דרך: "הטקסט שלנו לבד" (ראשונים בתור) ו"במדגם האקראי"
    flags: dict = {k: True for k in ("alone", "sample") if it.get(k)}
    if it.get("partial") is not None:                                # מילים שנשארו במקום שתוקן בחלקו: כלל לא מוריד את השאלה
        flags["partial"] = True
    if it.get("suggest"):                                            # כלל של "אחוזים גבוהים" מציע כאן את המילה הזאת
        flags["rule"] = str(it["suggest"])[:120]
    if it.get("fixed"):                                              # מילות הקשר שכבר תוקנו ביד (או הוחרגו מכלל)
        flags["fixed"] = [{k: f.get(k) for k in ("side", "d", "old", "new", "id", "keep")} for f in it["fixed"]][:24]
    if it.get("ctx_alts"):                                           # מה המנועים כתבו במקום כל מילת הקשר (13.12.2026)
        flags["ctx"] = it["ctx_alts"]
    if flags and readings:
        readings[0]["flags"] = flags
    row = {"set_id": q["set"], "item_id": q["item"], "set_title": q.get("title") or "", "item_title": q.get("item_title") or "",
           "place_key": it["id"], "kind": it["kind"], "spot_id": it.get("spot_id"), "ref_start": it.get("ref_start"),
           "ref_end": it.get("ref_end"), "old_key": it.get("old_key") or "", "tier": it["tier"], "priority": priority,
           "score": it.get("score"), "why": it.get("why") or "", "context_before": list(it.get("before") or []),
           "place": it.get("place") or "", "context_after": list(it.get("after") or []), "readings": readings,
           "t0": it.get("t0"), "t1": it.get("t1"), "source_version": str(q.get("version") or "")}
    row["content_hash"] = _hash(row)
    return row


# ====================================================================== תשובה ← בקשה למאגר המקומי
class Skip(Exception):
    """אין מה להחיל (ביטול של תשובה שלא נשמרה)."""


def answer_to_request(ans: dict, item: dict) -> tuple[str, dict]:
    """תשובה מהענן ← (פעולה, גוף בקשה) לאותן פונקציות שהבדיקה המקומית קוראת (check_queue.decide / undo).
    הפעולה: "decide" או "undo"."""
    base = {"set": item["set_id"], "item": item["item_id"], "session": cloud_session(ans)}
    kind = ans.get("kind")
    if kind == "undo":
        target = ans.get("_target") or {}
        token = (target.get("apply_result") or {}).get("undo")
        if target.get("status") != "applied" or not token:
            raise Skip("התשובה שבוטלה לא הוחלה במחשב, ולכן אין מה לבטל")
        return "undo", {**base, "undo": token}
    if kind == "pick":
        answer = {"text": ans.get("chosen_text") or ""}
    elif kind == "typed":
        answer = {"typed": ans.get("typed_text") or ""}
    elif kind == "unclear":
        answer = {"unclear": True}
    else:
        raise ValueError("סוג תשובה לא מוכר")
    names = ans.get("names") if isinstance(ans.get("names"), list) else []
    # ההקשר שהטלפון הציג (גרסה 1.0.26 ואילך, יט6): נוסע ברשימת השמות עם הסימון "@ctx:" — והוא קובע, ולא השורה בענן
    shown_ctx = None
    for n in names:
        if isinstance(n, str) and n.startswith("@ctx:"):
            try:
                got = json.loads(n[5:])
                shown_ctx = {"before": [str(w) for w in got.get("b") or []][-2:], "after": [str(w) for w in got.get("a") or []][:2]}
            except (ValueError, AttributeError):
                shown_ctx = None
    names = [n for n in names if not (isinstance(n, str) and n.startswith("@ctx:"))]
    return "decide", {**base, "id": base_key(item["place_key"]), "answer": answer, "certain": bool(ans.get("certain")),
                      # המילים שהמשתמש ראה (נשמרו עם התשובה) קובעות; השורה בענן יכולה לקבל בינתיים מקום אחר כשהסרגל זז
                      # (טז25/טז31, 10.12.2026: קודם נלקחו מילות השורה, והתשובה חלה בשקט על המילה שליד). בלי מילים
                      # בתשובה (גרסה ישנה) — מילות השורה, כמו קודם
                      "old_key": ans.get("old_key") or item.get("old_key") or "", "names": [str(n) for n in names[:8]],
                      # ההקשר שהוצג בשאלה (שמור בשורה): המקום מזוהה גם לפיו — טז42 — רק כשהמילים של התשובה הן של השורה
                      **({"ctx": shown_ctx} if shown_ctx is not None else
                         {"ctx": {"before": list(item.get("context_before") or [])[-2:], "after": list(item.get("context_after") or [])[:2]}}
                         if not ans.get("old_key") or ans.get("old_key") == item.get("old_key") else {})}


def _same(a, b) -> bool:
    norm = lambda t: re.sub(r"[\s\"'״׳.,:;?!()\-–—־]", "", str(t or ""))     # noqa: E731
    return norm(a) == norm(b)


def conflict_note(err, wanted: str | None) -> str:
    cur = getattr(err, "current", None) or {}
    other = cur.get("new")
    where = f"\"{other}\"" if other not in (None, "", "unclear") else ("\"לא ברור\"" if other == "unclear" else "")
    msg = "המקום כבר הוכרע במחשב" + (f" כ-{where}" if where else "") + ". נשארה ההכרעה הראשונה, והתשובה מהטלפון לא הוחלה."
    if "זז" in str(err) or "השתנה מאז שהוצג" in str(err):          # המקום לא נמצא (ולא "כבר הוכרע")
        msg = "המקום זז בטקסט הנכון ולא נמצא. התשובה מהטלפון לא הוחלה."
    return msg


OPS_KEY = "@ops"          # כמו check_queue.OPS_KEY: שורה מיוחדת לכל הקלטה, שאליה נשלחים תיקוני מילה וכללי החלפה
OPS_MARK = "@op"          # names = ["@op", "<מטען כטקסט>"] — כך המטען עובר גם בשולח הרקע של האפליקציה


def parse_op(ans: dict) -> dict | None:
    """המטען של פעולה מיוחדת (תיקון מילה בהקשר / כלל החלפה / ביטול), או None אם זו תשובה רגילה."""
    names = ans.get("names")
    if not (isinstance(names, list) and len(names) >= 2 and names[0] == OPS_MARK):
        return None
    try:
        payload = json.loads(names[1]) if isinstance(names[1], str) else names[1]
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def ops_row(q: dict) -> dict:
    """השורה המיוחדת של הקלטה בענן. תמיד סגורה (לא נשאלת), ונושאת את כללי ההחלפה כדי שהטלפון יציג אותם.
    כל כלל נוסע כ"נוסח": text = הצורה הנכונה, names = הצורות השגויות, key = מזהה הכלל, is_main = עם אותיות שימוש."""
    # כלל עם תנאי "לפני" או ברמת "אחוזים גבוהים" (09.12.2026) נוסע עם text ריק והיעד ב-to: אפליקציה ישנה, שלא מכירה
    # את השדות האלה, מתעלמת מכלל בלי text — במקום להחיל אותו ככלל ודאי בלי תנאי.
    gated = lambda r: bool(r.get("next")) or r.get("sure") is False                   # noqa: E731
    readings = [{"text": "" if gated(r) else (r.get("to") or ""), "key": r.get("id") or "", "count": len(r.get("from") or []),
                 "families": [], "names": list(r.get("from") or []), "is_ref": False, "is_main": bool(r.get("prefixes", True)),
                 **({"to": r.get("to") or ""} if gated(r) else {}),
                 **({"after": list(r["after"])} if r.get("after") else {}),          # תנאי "רק אחרי המילה..."
                 **({"next": list(r["next"])} if r.get("next") else {}),            # תנאי "רק לפני המילה..."
                 **({"sure": False} if r.get("sure") is False else {}),             # "אחוזים גבוהים": מציע, לא מחליף
                 **({"edits": int(r["edits"])} if r.get("edits") else {}),          # מונה עריכות
                 **({"scope": "global"} if r.get("scope") == "global" else {}),       # כלל קבוע, לכל השיעורים
                 **({"topics": list(r["topics"])} if r.get("topics") else {})}      # ...או רק לשיעורים בנושאים האלה
                for r in q.get("rules") or []]
    # הנושאים של השיעור: "נוסח" בלי text ובלי to, ולכן אפליקציה ישנה מתעלמת ממנו
    if q.get("topics"):                                             # (בלי נושאים — אין "נוסח" כזה, והטלפון יודע שאין)
        readings.append({"text": "", "key": "@topics", "count": 0, "families": [], "names": list(q["topics"]),
                         "is_ref": False, "is_main": False})
    row = {"set_id": q["set"], "item_id": q["item"], "set_title": q.get("title") or "", "item_title": q.get("item_title") or "",
           "place_key": OPS_KEY, "kind": "ref", "spot_id": None, "ref_start": None, "ref_end": None, "old_key": "", "tier": "c",
           "priority": 1000000, "score": None, "why": "פעולות מיוחדות: תיקון מילה בהקשר וכללי החלפה", "context_before": [],
           "place": "", "context_after": [], "readings": readings, "t0": None, "t1": None, "clip_path": None, "clip_t0": None,
           "clip_t1": None, "source_version": str(q.get("version") or "")}
    row["content_hash"] = _hash(row)
    return row


TEXT_KEY = "@text"        # כמו check_queue.TEXT_KEY: שורה שנושאת את כל הטקסט של ההקלטה, לתצוגת "התמלול המלא" בטלפון


def text_row(text: dict, audio: dict | None = None) -> dict:
    """הטקסט המלא של ההקלטה (check_queue.full_text) ← שורה מיוחדת בענן. תמיד סגורה. כל קטע נוסע כ"נוסח":
    key = מספר המילה הראשונה, t0 = הזמן, u = היחידות (מילה רגילה, או יחידה מסומנת), t = הזמן של כל יחידה.
    audio: {"path": התיקייה של השמע המלא במאגר, "duration": אורך ההקלטה} — נוסע ב-clip_path, ופרטי הקטעים על הנוסח הראשון."""
    readings = [{"text": "", "key": c["key"], "count": len(c["u"]), "families": [], "names": [], "is_ref": False, "is_main": False,
                 "t0": c.get("t0"), "u": c["u"], **({"t": c["t"]} if c.get("t") else {})} for c in text.get("chunks") or []]
    if audio and readings:
        readings[0]["audio"] = {"seg": SEG_LEN, "pad": SEG_PAD}
    row = {"set_id": text["set"], "item_id": text["item"], "set_title": text.get("title") or "", "item_title": text.get("item_title") or "",
           "place_key": TEXT_KEY, "kind": "ref", "spot_id": None, "ref_start": None, "ref_end": None, "old_key": "", "tier": "c",
           "priority": 1000001, "score": None, "why": "הטקסט המלא של ההקלטה", "context_before": [], "place": "", "context_after": [],
           "readings": readings, "t0": None, "t1": None, "clip_path": audio["path"] if audio else None,
           "clip_t0": 0.0 if audio else None, "clip_t1": round(float(audio["duration"]), 2) if audio else None,
           "source_version": str(text.get("version") or "")}
    row["content_hash"] = _hash(row)
    return row


def full_audio(cloud, q: dict, src: str | None, duration: float | None, old_path: str | None, dry: bool,
               old_duration: float | None = None) -> dict | None:
    """מוודא שהשמע המלא של ההקלטה נמצא במאגר (בקטעים), ומחזיר {"path", "duration"} — או None כשאין שמע או שההעלאה נכשלה.
    מה שכבר הועלה (אותה תיקייה רשומה בשורת הטקסט שבענן) לא עולה שוב.
    כשאורך ההקלטה לא ידוע או שההעלאה נכשלת (תוכנת השמע תקועה) — נשאר השמע שכבר בענן (ביקורת 10.12: קודם השורה נכתבה
    מחדש בלי שמע, ובטלפון נעלמה ההשמעה בתמלול המלא)."""
    kept = {"path": old_path, "duration": old_duration or duration} if old_path and (old_duration or duration) else None
    if not src:
        return kept
    base = full_audio_base(cloud.uid, q["set"], q["item"], src)
    if old_path == base and (duration or old_duration):
        return {"path": base, "duration": duration or old_duration}
    if not duration:
        return kept
    if dry:
        return {"path": base, "duration": duration}
    try:
        for k, a, b in full_segments(duration):
            local = cut_clip(src, a, b, os.path.join(CLIP_CACHE, base.split("/", 1)[1].replace("/", os.sep), f"{k}.ogg"))
            with open(local, "rb") as fh:
                cloud.upload(f"{base}/{k}.ogg", fh.read())
        log(f"{q['set']}/{q['item']}: השמע המלא הועלה ({len(full_segments(duration))} קטעים של חמש דקות)")
        return {"path": base, "duration": duration}
    except (OSError, subprocess.SubprocessError, CloudError) as e:
        log(f"{q['set']}/{q['item']}: השמע המלא לא הועלה — {e}")
        return kept


def apply_op(ans: dict, item: dict, dry: bool = False, cq=None, lookup=None) -> dict:
    """מחיל פעולה מיוחדת שנשלחה אל השורה המיוחדת. אותה צורת תשובה כמו apply_answer."""
    if cq is None:
        import check_queue as cq                                   # noqa: F811
    _register_via(cq)
    op = parse_op(ans) or {}
    base = {"set": item["set_id"], "item": item["item_id"], "session": cloud_session(ans)}
    if dry:
        base["dry_run"] = True
    kind = op.get("op")
    if kind == "note":                                              # הודעה מהאפליקציה (10.12.2026): נרשמת ביומן השיחה, לא נוגעת בנתונים
        if not dry:
            import phone_chat
            try:
                phone_chat.record_note(ans, op)
            except (OSError, ValueError, AttributeError) as e:      # כונן מלא / יומן פגום: ההודעה נשארת ממתינה, ושאר התשובות ממשיכות
                return {"status": "skipped", "note": f"ההודעה לא נרשמה: {str(e)[:120]}", "result": None}
        return {"status": "applied", "note": None, "result": {"kind": "note", "saved": not dry}}
    try:
        if kind == "word":
            res = cq.fix_word({**base, **{k: op.get(k) for k in ("place", "side", "d", "old", "new", "old_key", "near")},
                               "place": base_key(op.get("place"))}, via=VIA)
        elif kind == "word-at":                                     # תיקון מתוך הטקסט המלא: לפי המקום בסרגל
            res = cq.fix_at({**base, **{k: op.get(k) for k in ("s", "e", "old", "new")}, "confirm": bool(op.get("confirm")),
                             "certain": bool(op.get("certain"))}, via=VIA)
        elif kind == "rule":
            res = cq.add_rule({**base, "id": op.get("id") or str(ans.get("id") or ""), "from": op.get("from"),
                               "to": op.get("to"), "prefixes": op.get("prefixes", True), "asis": bool(op.get("asis")),
                               "after": op.get("after") if isinstance(op.get("after"), list) else [],
                               "next": op.get("next") if isinstance(op.get("next"), list) else [],
                               **({"sure": op["sure"]} if isinstance(op.get("sure"), bool) else {}),
                               "scope": "global" if op.get("scope") == "global" else "lesson",
                               **({"topics": op["topics"]} if isinstance(op.get("topics"), list) else {})}, via=VIA)
        elif kind == "rule-edit":                                   # עריכה של כלל קיים: אותו מזהה, הכלל כפי שנשלח
            res = cq.edit_rule({**base, "id": op.get("id"), "from": op.get("from"), "to": op.get("to"),
                                "prefixes": op.get("prefixes", True), "sure": op.get("sure", True),
                                "after": op.get("after") if isinstance(op.get("after"), list) else [],
                                "next": op.get("next") if isinstance(op.get("next"), list) else [],
                                "scope": op.get("scope") if op.get("scope") in ("lesson", "global") else None,
                                "seen": op.get("seen") if isinstance(op.get("seen"), list) else None,
                                **({"topics": op["topics"]} if isinstance(op.get("topics"), list) else {})}, via=VIA)
        elif kind == "topics":                                      # הנושאים של השיעור, לכללים "לפי נושא"
            res = cq.set_topics({**base, "topics": op.get("topics") if isinstance(op.get("topics"), list) else []}, via=VIA)
        elif kind == "rule-off":
            res = cq.remove_rule({**base, "id": op.get("id")}, via=VIA)
        elif kind == "undo" and op.get("entry"):
            # ביטול של תיקון מילה לפי המזהה שלו במחשב — לתיקון שנעשה במכשיר אחר או לפני שהאפליקציה נסגרה
            res = cq.undo({**base, "undo": {"kind": "ref", "entry_id": str(op.get("entry"))}}, via=VIA)
        elif kind == "undo":
            target = (lookup(str(op.get("of") or "")) if lookup else None) or {}
            token = (target.get("apply_result") or {}).get("undo")
            if target.get("status") != "applied" or not token:
                return {"status": "applied", "note": "התיקון שבוטל לא הוחל במחשב, ולכן אין מה לבטל", "result": {"skipped": True}}
            res = cq.undo({**base, "undo": token}, via=VIA)
        else:
            return {"status": "error", "note": "פעולה מיוחדת לא מוכרת", "result": None}
    except cq.Conflict as e:
        return {"status": "conflict", "note": f"\"{op.get('old') or op.get('to') or ''}\": {e.args[0] if e.args else e}",
                "result": {"current": getattr(e, "current", None) or {}}}
    except (KeyError, ValueError) as e:
        return {"status": "error", "note": str(e.args[0] if e.args else e), "result": None}
    small = {k: res.get(k) for k in ("kind", "saved", "undo", "dry_run", "index", "resolved", "keep", "restored") if k in res}
    if res.get("rule"):
        small["rule"] = {k: res["rule"].get(k) for k in ("id", "from", "to", "prefixes")}
    return {"status": "applied", "note": None, "result": small}


def apply_answer(ans: dict, item: dict, dry: bool = False, cq=None) -> dict:
    """מחיל תשובה אחת. מחזיר {status, note, result}: applied / conflict / error. בלי חיבור לענן — רק המחשב."""
    if cq is None:
        import check_queue as cq                                   # noqa: F811
    _register_via(cq)
    try:
        op, body = answer_to_request(ans, item)
    except Skip as e:
        return {"status": "applied", "note": str(e), "result": {"skipped": True}}
    except ValueError as e:
        return {"status": "error", "note": str(e), "result": None}
    if dry:
        body["dry_run"] = True
    wanted = None if ans.get("kind") in ("unclear", "undo") else (ans.get("chosen_text") if ans.get("kind") == "pick" else ans.get("typed_text"))
    try:
        res = cq.decide(body, via=VIA) if op == "decide" else cq.undo(body, via=VIA)
    except cq.Conflict as e:
        cur = getattr(e, "current", None) or {}
        if op == "decide" and "new" in cur and (_same(cur.get("new"), wanted) or (ans.get("kind") == "unclear" and cur.get("new") == "unclear")):
            return {"status": "applied", "note": "כבר הוכרע כך במחשב — לא שונה דבר.", "result": {"same": True}}
        return {"status": "conflict", "note": conflict_note(e, wanted), "result": {"current": cur}}
    except (KeyError, ValueError) as e:
        return {"status": "error", "note": str(e.args[0] if e.args else e), "result": None}
    small = {k: res.get(k) for k in ("kind", "saved", "undo", "dry_run", "value") if k in res}
    return {"status": "applied", "note": None, "result": small}


def _register_via(cq) -> None:
    """"נענה בטלפון (ענן)" — גם ביומן ההכרעות וגם במקור של ההחלטה."""
    cq.VIA_HE.setdefault(VIA, VIA_HE)
    try:
        import decisions
        decisions.VIA_HE.setdefault(VIA, VIA_HE)
    except Exception:  # noqa: BLE001
        pass


# ====================================================================== הענן: אמיתי ומדומה
class CloudError(Exception):
    pass


def _dotenv(path: str) -> dict:
    out = {}
    if os.path.exists(path):
        with io.open(path, encoding="utf-8") as fh:
            for line in fh:
                m = re.match(r"\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$", line)
                if m:
                    out[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return out


def credentials() -> dict:
    """הכתובת והמפתח הציבורי — מה-.env של הפרויקט; המשתמש — ממשתני הסביבה / .env.migrations.local."""
    env = _dotenv(os.path.join(ROOT, ".env"))
    mig = _dotenv(os.path.join(ROOT, ".env.migrations.local"))
    ref = env.get("VITE_SUPABASE_PROJECT_ID") or ""
    key = env.get("VITE_SUPABASE_PUBLISHABLE_KEY") or ""
    if not ref or not key:
        raise CloudError("חסרים פרטי הפרויקט בקובץ .env")
    if mig.get("MIGRATION_PROJECT_REF") and mig["MIGRATION_PROJECT_REF"] != ref:
        raise CloudError("קובץ ההגדרות המקומי שייך לפרויקט אחר — לא מתחברים")
    email = os.environ.get("REVIEW_SYNC_EMAIL") or mig.get("MIGRATION_ADMIN_EMAIL") or ""
    password = os.environ.get("REVIEW_SYNC_PASSWORD") or mig.get("MIGRATION_ADMIN_PASSWORD") or os.environ.get("MIGRATION_ADMIN_PASSWORD") or ""
    if not email or not password:
        raise CloudError("חסרים פרטי הכניסה של המחשב לענן (REVIEW_SYNC_EMAIL / REVIEW_SYNC_PASSWORD)")
    return {"url": f"https://{ref}.supabase.co", "key": key, "email": email, "password": password, "ref": ref}


class Cloud:
    """פנייה לענן כמשתמש רגיל (הרשאות הבעלים חלות גם על המחשב)."""

    def __init__(self, creds: dict | None = None):
        import requests
        self.rq = requests.Session()
        try:
            # חיבור שנופל לרגע (09.12.2026, 17:05: "החיבור נסגר בידי הצד השני" באמצע ריצה) — מנסים שוב לבד, עד ארבע פעמים.
            # כל הפניות בטוחות לחזרה: קריאה, עדכון לפי מזהה, וכתיבה שממזגת כפילויות.
            from requests.adapters import HTTPAdapter
            from urllib3.util.retry import Retry
            retry = Retry(total=4, connect=4, read=4, status=3, backoff_factor=1.5, status_forcelist=(502, 503, 504),
                          allowed_methods=None, raise_on_status=False)
            self.rq.mount("https://", HTTPAdapter(max_retries=retry))
        except Exception:  # noqa: BLE001 — בלי ניסיון חוזר הסנכרון עובד כמו קודם
            pass
        self.c = creds or credentials()
        self.token = None
        self.expires = 0.0
        self.uid = None

    def login(self) -> None:
        if self.token and time.time() < self.expires - 60:
            return
        r = self.rq.post(self.c["url"] + "/auth/v1/token?grant_type=password", timeout=30,
                         headers={"apikey": self.c["key"], "Content-Type": "application/json"},
                         json={"email": self.c["email"], "password": self.c["password"]})
        if r.status_code != 200:
            raise CloudError(f"הכניסה לענן נכשלה (קוד {r.status_code})")
        j = r.json()
        self.token, self.uid = j["access_token"], j["user"]["id"]
        self.expires = time.time() + float(j.get("expires_in") or 3600)

    def _h(self, extra: dict | None = None) -> dict:
        self.login()
        return {"apikey": self.c["key"], "Authorization": "Bearer " + self.token, **(extra or {})}

    def _check(self, r, what: str):
        if r.status_code >= 300:
            detail = ""
            try:
                detail = (r.json() or {}).get("message") or ""
            except ValueError:
                pass
            if r.status_code == 404 or "does not exist" in detail or "schema cache" in detail:
                raise CloudError(f"{what}: הטבלאות בענן עוד לא קיימות (המיגרציה לא הורצה)")
            raise CloudError(f"{what}: קוד {r.status_code} {detail[:200]}")
        return r

    def select(self, table: str, params: dict) -> list[dict]:
        out, step, start = [], 1000, 0
        while True:
            r = self._check(self.rq.get(self.c["url"] + "/rest/v1/" + table, params=params, timeout=60,
                                        headers=self._h({"Range-Unit": "items", "Range": f"{start}-{start + step - 1}"})),
                            "קריאה מהענן")
            rows = r.json()
            out += rows
            if len(rows) < step:
                return out
            start += step

    def upsert(self, table: str, rows: list[dict], on_conflict: str) -> None:
        for i in range(0, len(rows), 200):
            self._check(self.rq.post(self.c["url"] + "/rest/v1/" + table, params={"on_conflict": on_conflict}, timeout=60,
                                     headers=self._h({"Content-Type": "application/json",
                                                      "Prefer": "resolution=merge-duplicates,return=minimal"}),
                                     data=json.dumps(rows[i:i + 200], ensure_ascii=False).encode("utf-8")), "כתיבה לענן")

    def patch(self, table: str, ids: list[str], body: dict) -> None:
        for i in range(0, len(ids), 100):
            chunk = ids[i:i + 100]
            self._check(self.rq.patch(self.c["url"] + "/rest/v1/" + table, params={"id": "in.(" + ",".join(chunk) + ")"},
                                      timeout=60, headers=self._h({"Content-Type": "application/json", "Prefer": "return=minimal"}),
                                      data=json.dumps(body, ensure_ascii=False).encode("utf-8")), "עדכון בענן")

    def upload(self, path: str, data: bytes, content_type: str = "audio/ogg") -> None:
        self._check(self.rq.post(self.c["url"] + f"/storage/v1/object/{BUCKET}/" + quote(path), data=data, timeout=120,
                                 headers=self._h({"Content-Type": content_type, "x-upsert": "true",
                                                  "Cache-Control": "max-age=31536000"})), "העלאת קטע")

    def download(self, path: str) -> bytes:
        """קובץ ממאגר הקבצים הפרטי (הקלטה קולית שנשלחה עם הודעה מהאפליקציה)."""
        return self._check(self.rq.get(self.c["url"] + f"/storage/v1/object/{BUCKET}/" + quote(path), headers=self._h(), timeout=120),
                           "הורדת קובץ").content


class MockCloud:
    """ענן מדומה בתיקייה מקומית — לבדיקות, ולעבודה לפני שהמיגרציה אושרה. אותו ממשק כמו Cloud."""

    def __init__(self, folder: str, uid: str = "00000000-0000-0000-0000-00000000mock"):
        self.dir = folder
        self.uid = uid
        os.makedirs(os.path.join(folder, "clips"), exist_ok=True)

    def login(self) -> None:
        pass

    def _load(self, table: str) -> list[dict]:
        p = os.path.join(self.dir, table + ".json")
        if not os.path.exists(p):
            return []
        with io.open(p, encoding="utf-8") as fh:
            return json.load(fh)

    def _save(self, table: str, rows: list[dict]) -> None:
        with io.open(os.path.join(self.dir, table + ".json"), "w", encoding="utf-8") as fh:
            json.dump(rows, fh, ensure_ascii=False, indent=1)

    def select(self, table: str, params: dict) -> list[dict]:
        rows = self._load(table)
        for k, v in params.items():
            if k in ("select", "order", "limit"):
                continue
            if v.startswith("eq."):
                rows = [r for r in rows if str(r.get(k)) == v[3:]]
            elif v == "is.null":
                rows = [r for r in rows if r.get(k) is None]
            elif v.startswith("in.("):
                vals = v[4:-1].split(",")
                rows = [r for r in rows if str(r.get(k)) in vals]
        if params.get("order", "").startswith("created_at"):
            rows.sort(key=lambda r: r.get("created_at") or "")
        if "item:review_items" in params.get("select", ""):
            items = {r["id"]: r for r in self._load("review_items")}
            rows = [{**r, "item": items.get(r["item_id"])} for r in rows]
        return rows

    def upsert(self, table: str, rows: list[dict], on_conflict: str) -> None:
        cur = self._load(table)
        keys = on_conflict.split(",")
        index = {tuple(str(r.get(k)) for k in keys): r for r in cur}
        for row in rows:
            hit = index.get(tuple(str(row.get(k)) for k in keys))
            if hit:
                hit.update(row)
            else:
                new = {"id": str(uuid.uuid4()), "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"), **row}
                cur.append(new)
                index[tuple(str(new.get(k)) for k in keys)] = new
        self._save(table, cur)

    def patch(self, table: str, ids: list[str], body: dict) -> None:
        cur = self._load(table)
        for r in cur:
            if r["id"] in ids:
                r.update(body)
        self._save(table, cur)

    def upload(self, path: str, data: bytes, content_type: str = "audio/ogg") -> None:
        out = os.path.join(self.dir, "clips", path.replace("/", os.sep))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "wb") as fh:
            fh.write(data)

    def download(self, path: str) -> bytes:
        with open(os.path.join(self.dir, "clips", path.replace("/", os.sep)), "rb") as fh:
            return fh.read()


# ====================================================================== משיכה
def cloud_session(ans: dict) -> str:
    """המזהה שנרשם ביומן ההכרעות עם כל פעולה שבאה מתשובה בענן: המזהה המלא של התשובה (טז41, 10.12.2026 —
    קודם 8 תווים בלבד). לפיו המשיכה יודעת שתשובה כבר הוחלה."""
    return ("cloud-" + str(ans.get("id") or "").replace("-", ""))[:40]


def _already_applied(ans: dict, item: dict, logs: dict) -> dict | None:
    """טז41 (10.12.2026): תשובה שהוחלה במחשב, וסבב הסנכרון נקטע לפני שסומנה בענן, חזרה בסבב הבא כ"כבר הוכרע" —
    ו"לא ברור", תיקון מילה וביטול סומנו בטעות "התנגשות", בלי אפשרות ביטול מהטלפון. עכשיו בודקים קודם ביומן ההכרעות
    המקומי: אם יש בו פעולה של התשובה הזאת — היא מסומנת "הוחלה", עם אסימון הביטול שלה, ולא מוחלת שוב."""
    import decisions
    key = (item.get("set_id"), item.get("item_id"))
    if key not in logs:
        try:
            logs[key] = decisions.read_log(*key)
        except Exception:  # noqa: BLE001 — בלי יומן: ההחלה הרגילה (כמו קודם)
            logs[key] = []
    full, old = cloud_session(ans), "cloud-" + str(ans.get("id") or "")[:8]
    row = next((r for r in reversed(logs[key]) if r.get("session") in (full, old)), None)
    if row is None:
        return None
    tok = None
    if row.get("action") == "decide" and row.get("added"):
        tok = {"kind": "ref", "entry_id": row["added"][0].get("id"), "seq": row.get("seq")}
    elif row.get("action") == "listen" and (row.get("span") or {}).get("spot") is not None:
        tok = {"kind": "listen", "spot": row["span"]["spot"], "seq": row.get("seq"),
               "value": row.get("new") if row.get("decision") != "unclear" else "unclear"}
    return {"status": "applied", "note": "כבר הוחלה במחשב בסבב קודם (הסימון בענן לא נשמר אז) — לא שונה דבר",
            "result": {"same": True, "replayed": True, **({"undo": tok} if tok else {})}}


def pull(cloud, dry: bool = False, cq=None) -> dict:
    """תשובות שעוד לא הוחלו ← המאגרים המקומיים. מחזיר ספירה לפי תוצאה."""
    if cq is None:
        import check_queue as cq                                   # noqa: F811
    cloud.login()
    answers = cloud.select("review_answers", {"select": "*,item:review_items(*)", "applied_at": "is.null",
                                              "status": "eq.pending", "order": "created_at.asc"})
    counts = {"applied": 0, "conflict": 0, "error": 0, "skipped": 0}
    noted = False                                            # נקלטה הודעה מהטלפון: השיחה בטלפון מתעדכנת בסוף הסבב
    touched = set()
    settled: set = set()                                     # מקומות שתשובה הכריעה אותם בריצה הזאת
    by_id = {}
    logs: dict = {}                                          # יומן ההכרעות של כל הקלטה, פעם אחת בריצה (טז41)
    for ans in answers:
        item = ans.get("item")
        if not item:
            continue
        done = _already_applied(ans, item, logs)
        if ans.get("kind") == "undo" and ans.get("undo_of"):
            target = by_id.get(ans["undo_of"])
            if target is None:
                got = cloud.select("review_answers", {"select": "*", "id": "eq." + ans["undo_of"]})
                target = got[0] if got else {}
            ans = {**ans, "_target": target}
        special = item.get("place_key") == OPS_KEY
        if done is not None:
            out = done
        elif special:
            def lookup(answer_id: str, _by=by_id) -> dict:
                if answer_id in _by:
                    return _by[answer_id]
                got = cloud.select("review_answers", {"select": "*", "id": "eq." + answer_id}) if answer_id else []
                return got[0] if got else {}
            out = apply_op(ans, item, dry=dry, cq=cq, lookup=lookup)
        else:
            out = apply_answer(ans, item, dry=dry, cq=cq)
        if done is None:
            logs.pop((item.get("set_id"), item.get("item_id")), None)   # נכתבו שורות חדשות ליומן: לקרוא שוב בפעם הבאה
        counts[out["status"]] = counts.get(out["status"], 0) + 1
        log(f"תשובה {str(ans['id'])[:8]} · {item['set_id']}/{item['item_id']} {item['place_key']} · {ans.get('kind')} → "
            f"{ {'applied': 'הוחלה', 'conflict': 'התנגשות', 'error': 'שגיאה'}.get(out['status'], out['status']) }"
            + (f" · {out['note']}" if out.get("note") else "") + (" (ניסיון — לא נשמר)" if dry else ""))
        by_id[ans["id"]] = {**ans, "status": out["status"], "apply_result": out["result"]}
        if dry or (special and out["status"] == "skipped" and out.get("result") is None):
            continue
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        slim = None
        if special and (out.get("result") or {}).get("kind") == "note":      # הודעה עם צילום: התמונה נשמרה במחשב, ובענן היא נמחקת
            import phone_chat
            slim = phone_chat.slim_names(ans)
            noted = True
        cloud.patch("review_answers", [ans["id"]], {"status": out["status"], "applied_at": stamp,
                                                     "apply_result": out["result"], "conflict_note": out.get("note"),
                                                     **({"names": slim} if slim else {})})
        if ans.get("kind") != "undo" and not special:                 # השורה המיוחדת נשארת סגורה תמיד
            item_status = {"applied": "applied", "conflict": "conflict"}.get(out["status"])
            if item_status:
                settled.add(item["id"])
                cloud.patch("review_items", [item["id"]], {"status": item_status,
                                                            "conflict_note": out.get("note") if out["status"] == "conflict" else None})
            elif out["status"] == "error" and item.get("status") == "answered" and item["id"] not in settled:
                # תשובה שנכשלה בשגיאה: המקום חוזר ל"פתוח" (אחרת הוא נשאר "נענה" לתמיד — לא נשאל שוב ולא הוכרע).
                # רק מקום שחיכה לתשובה הזאת, ושלא הוכרע בתשובה אחרת באותה ריצה. ההעלאה שאחרי תסגור אותו אם כבר אינו בתור.
                cloud.patch("review_items", [item["id"]], {"status": "open"})
        if out["status"] == "applied" and not (out.get("result") or {}).get("skipped") and not (out.get("result") or {}).get("same"):
            touched.add((item["set_id"], item["item_id"]))
    if noted:
        try:
            import phone_chat
            phone_chat.publish(cloud)
        except Exception as e:  # noqa: BLE001 — עדכון השיחה לא מפיל את הסבב
            log(f"עדכון השיחה בטלפון נכשל: {str(e)[:120]}")
    if touched:
        import decisions
        for set_id, item_id in touched:                             # הספירה מחדש ברקע — לחכות שתסתיים לפני שהתהליך נגמר
            decisions.wait_idle(set_id, item_id, timeout=300)
    return {**counts, "total": len(answers), "touched": sorted("/".join(t) for t in touched)}


# ====================================================================== העלאה
def targets_from(args_all: bool, explicit: list[str] | None) -> list[tuple[str, str]]:
    if explicit:
        return [tuple(t.split("/", 1)) for t in explicit]          # type: ignore[misc]
    if not args_all:
        return list(DEFAULT_TARGETS)
    import check_queue as cq
    import external_compare as ec
    return [(s, it["id"]) for s in cq.SUPPORTED for it in ec.list_items(s)]


def _audio_duration(path: str) -> float | None:
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".txt")
    os.close(fd)
    try:
        _run_media(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path], 30, tmp)
        with open(tmp, encoding="utf-8", errors="replace") as fh:
            out = fh.read().strip()
        return float(out) if out else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


ANSWERED = ("answered", "applied", "conflict")                     # שורה שיש עליה תשובה של המשתמש


def base_key(place_key: str) -> str:
    """מפתח המקום כפי שתור הבדיקה מכיר אותו: בלי הסיומת שמבדילה שורה חדשה משורה ישנה שנענתה (r:10-11~ab12)."""
    return str(place_key or "").split("~", 1)[0]


def _same_place(old: dict, row: dict) -> bool:
    """אותו מקום בהקלטה: אותן מילים, ובערך אותו זמן. (המפתח לבדו אינו ראיה: הוא מספר מילה, והסרגל זז.)"""
    if (old.get("old_key") or "") != (row.get("old_key") or ""):
        return False
    a, b = old.get("t0"), row.get("t0")
    return a is None or b is None or abs(float(a) - float(b)) < 3.0


def assign_keys(rows: list[dict], existing: dict) -> list[dict]:
    """מקום חדש לא נכתב על שורה שהמשתמש כבר ענה עליה (09.12.2026).

    מפתח של מקום בסרגל הוא מספרי המילים (r:התחלה-סוף). כשהסרגל זז, מקום אחר יכול ליפול על אותם מספרים; עד היום
    הוא נכתב על השורה הישנה, והתשובה הישנה של המשתמש נשארה מחוברת למקום שאינו שלה ("יומו. ← אפילו").
    עכשיו: אותו מקום (אותן מילים ובערך אותו זמן) ממשיך באותה שורה; שורה פתוחה או סגורה בלי תשובה נכתבת מחדש
    כמו קודם; ואם כל השורות במפתח הזה הן של מקומות אחרים שכבר נענו — נפתחת שורה חדשה, עם סיומת למפתח.
    מקומות של דף השמיעה (s:מספר) מזוהים במספר קבוע, ולא משתנים כאן."""
    by_base: dict = {}
    for key, old in existing.items():
        by_base.setdefault(base_key(key), []).append(old)
    taken: set = set()
    for row in rows:
        if row.get("kind") != "ref":
            taken.add(row["place_key"])
            continue
        cands = [c for c in by_base.get(row["place_key"], []) if c["place_key"] not in taken]
        hit = next((c for c in cands if _same_place(c, row)), None)             or next((c for c in cands if c.get("status") not in ANSWERED), None)
        if hit is not None:
            row["place_key"] = hit["place_key"]
        elif cands:
            mark = hashlib.sha1(f"{row.get('old_key')}|{row.get('t0')}".encode("utf-8")).hexdigest()[:6]
            row["place_key"] = f"{row['place_key']}~{mark}"
        taken.add(row["place_key"])
    return rows


def plan_push(rows: list[dict], existing: dict, owner: str) -> tuple[list[dict], list[str]]:
    """(שורות לכתוב, מזהים לסגור). existing: place_key → שורה בענן.
    חדש → open. השתנה → נכתב מחדש; מצב: answered נשאר (תשובה בדרך), closed/applied/conflict → open (חזר לתור במחשב).
    בענן ולא בתור → נסגר (closed), אלא אם יש תשובה בדרך (answered)."""
    write = []
    keys = set()
    for row in rows:
        keys.add(row["place_key"])
        old = existing.get(row["place_key"])
        status = "open"
        if old is not None:
            status = "answered" if old.get("status") == "answered" else "open"
            if old.get("content_hash") == row["content_hash"] and old.get("status") == status \
                    and (old.get("clip_path") or None) == (row.get("clip_path") or None):
                continue
        write.append({**row, "owner_id": owner, "status": status, "conflict_note": None})
    close = [r["id"] for k, r in existing.items() if k not in keys and r.get("status") == "open"]
    return write, close


def push(cloud, targets: list[tuple[str, str]], limit: int = 0, dry: bool = False, clips: bool = True) -> dict:
    import check_queue as cq
    import external_compare as ec
    cloud.login()
    summary = {}
    for set_id, item_id in targets:
        try:
            # רשת ביטחון לפני כל העלאה (09.12.2026): תיקון שהסרגל זז מתחתו חוזר למקומו, כדי שמקום שכבר נענה לא יעלה שוב כפתוח
            folder = cq.listen_folder(set_id, item_id)
            if folder and not dry:
                healed = cq._routes().heal_ruler(folder)
                if healed:
                    log(f"{set_id}/{item_id}: הוחזרו למקומם {len(healed['moves'])} תיקונים שהסרגל זז מתחתם")
                    with cq._CACHE_LOCK:
                        cq._CACHE.pop((set_id, item_id), None)
        except Exception as e:  # noqa: BLE001 — רשת הביטחון לא עוצרת העלאה
            log(f"{set_id}/{item_id}: בדיקת התאמת התיקונים נכשלה — {e}")
        try:
            q = cq.queue(set_id, item_id, limit=limit)
        except Exception as e:  # noqa: BLE001 — הקלטה אחת לא עוצרת את השאר
            log(f"{set_id}/{item_id}: אי אפשר לבנות את התור — {e}")
            continue
        if q.get("unstable"):                                     # טז26: הנתונים השתנו שוב ושוב בזמן הבנייה — לא מעלים תור מעורבב
            log(f"{set_id}/{item_id}: הנתונים השתנו בזמן בניית התור — ההעלאה נדחית לסבב הבא")
            continue
        rows = [item_row(q, it, n) for n, it in enumerate(q["items"])]
        existing = {r["place_key"]: r for r in cloud.select("review_items", {
            "select": "id,place_key,content_hash,clip_path,clip_t0,clip_t1,status,old_key,t0", "set_id": "eq." + q["set"],
            "item_id": "eq." + q["item"]})}
        assign_keys(rows, existing)
        src = ec.audio_path(q["set"], q["item"]) if clips else None
        duration = _audio_duration(src) if src else None
        uploaded = 0
        for row in rows:
            win = clip_window(row["t0"], row["t1"], duration)
            if not win or not src:
                continue
            row["clip_t0"], row["clip_t1"] = win
            path = clip_path(cloud.uid, q["set"], q["item"], *win)
            old = existing.get(row["place_key"]) or {}
            if old.get("clip_path") == path:
                row["clip_path"] = path
                continue
            if dry:
                row["clip_path"] = path
                uploaded += 1
                continue
            try:
                local = cut_clip(src, win[0], win[1], os.path.join(CLIP_CACHE, path.split("/", 1)[1].replace("/", os.sep)))
                with open(local, "rb") as fh:
                    cloud.upload(path, fh.read())
                row["clip_path"] = path
                uploaded += 1
            except (OSError, subprocess.SubprocessError, CloudError) as e:
                log(f"{q['set']}/{q['item']} {row['place_key']}: הקטע לא הועלה — {e}")
                # הקטע הקודם (אם יש) נשאר עד שיהיה אפשר לחתוך חדש — עדיף מקום בלי השמעה בכלל
                row["clip_path"] = old.get("clip_path") or None
                if row["clip_path"]:
                    row["clip_t0"], row["clip_t1"] = old.get("clip_t0"), old.get("clip_t1")
        write, close = plan_push(rows, existing, cloud.uid)
        ops = ops_row(q)                                            # השורה המיוחדת: נוצרת פעם אחת, ומתעדכנת כשהכללים משתנים
        old_ops = existing.get(OPS_KEY)
        if old_ops is None or old_ops.get("content_hash") != ops["content_hash"] or old_ops.get("status") != "closed":
            write.append({**ops, "owner_id": cloud.uid, "status": "closed", "conflict_note": None})
        try:                                                        # הטקסט המלא: נכתב כשהוא משתנה (תיקון, הכרעה או כלל)
            old_txt = existing.get(TEXT_KEY)
            txt = text_row(cq.full_text(q["set"], q["item"]), full_audio(cloud, q, src, duration, (old_txt or {}).get("clip_path"), dry,
                                                                         (old_txt or {}).get("clip_t1")))
            if old_txt is None or old_txt.get("content_hash") != txt["content_hash"] or old_txt.get("status") != "closed" \
                    or (old_txt.get("clip_path") or None) != (txt.get("clip_path") or None):
                write.append({**txt, "owner_id": cloud.uid, "status": "closed", "conflict_note": None})
        except (KeyError, ValueError):
            pass                                                    # להקלטה הזאת אין תצוגה של הטקסט המלא
        if not dry:
            if write:
                cloud.upsert("review_items", [{k: r.get(k) for k in ITEM_COLUMNS + ("conflict_note", "clip_path")} for r in write],
                             "owner_id,set_id,item_id,place_key")
            if close:
                cloud.patch("review_items", close, {"status": "closed"})
        summary[f"{q['set']}/{q['item']}"] = {"queue": len(rows), "written": len(write), "closed": len(close), "clips": uploaded}
        log(f"{q['set']}/{q['item']}: בתור {len(rows)} · נכתבו {len(write)} · נסגרו {len(close)} · קטעים חדשים {uploaded}"
            + (" (ניסיון — לא נכתב)" if dry else ""))
    return summary


# ====================================================================== הרצה
def _holder_alive(path: str) -> bool:
    """האם התהליך שכתב את הנעילה עדיין קיים. כשאי אפשר לדעת — מניחים שכן (כמו קודם)."""
    try:
        with open(path, encoding="utf-8") as fh:
            pid = int(fh.read().strip() or 0)
        import psutil
        return pid > 0 and psutil.pid_exists(pid)
    except (OSError, ValueError, ImportError):
        return True


def _lock() -> bool:
    """הרצה אחת בכל פעם. נעילה ישנה (יותר מחצי שעה), או של תהליך שכבר לא קיים (10.12.2026: סבב שנתקע ונעצר
    השאיר נעילה, והסבב הבא יצא בלי לעבוד) — נלקחת."""
    os.makedirs(os.path.dirname(LOCK_PATH), exist_ok=True)
    if os.path.exists(LOCK_PATH) and time.time() - os.path.getmtime(LOCK_PATH) < 1800 and _holder_alive(LOCK_PATH):
        return False
    with open(LOCK_PATH, "w") as fh:
        fh.write(str(os.getpid()))
    return True


def _unlock() -> None:
    try:
        os.remove(LOCK_PATH)
    except OSError:
        pass


def run_once(cloud, mode: str, targets, limit: int, dry: bool) -> dict:
    out = {}
    _MEDIA["broken"] = False                                     # כל סבב מנסה שוב את תוכנת השמע (גם בהרצה בלולאה)
    if mode in ("once", "pull"):
        out["pull"] = pull(cloud, dry=dry)
    if mode in ("once", "push"):
        out["push"] = push(cloud, targets, limit=limit, dry=dry)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="סנכרון בדיקת התמלולים בענן")
    ap.add_argument("mode", choices=("once", "pull", "push", "loop"))
    ap.add_argument("--all", action="store_true", help="כל ההקלטות שיש להן תור בדיקה")
    ap.add_argument("--target", action="append", help="מבחן/הקלטה, למשל zilberman/lesson (אפשר כמה)")
    ap.add_argument("--limit", type=int, default=0, help="כמה מקומות להעלות מכל הקלטה (0 = הכול)")
    ap.add_argument("--dry-run", action="store_true", help="לא לכתוב כלום — רק לרשום מה היה קורה")
    ap.add_argument("--every", type=int, default=600, help="במצב loop: כל כמה שניות")
    ap.add_argument("--mock-dir", help="ענן מדומה בתיקייה מקומית")
    a = ap.parse_args(argv)
    if sys.stdout is None or sys.stderr is None:             # הרצה בלי חלון (pythonw מהמשימה המתוזמנת)
        sink = open(os.devnull, "w", encoding="utf-8")
        sys.stdout = sys.stdout or sink
        sys.stderr = sys.stderr or sink
    for stream in (sys.stdout, sys.stderr):                  # חלון פקודות בקידוד ישן — לא ליפול על עברית
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    targets = targets_from(a.all, a.target)
    if not _lock():
        log("סנכרון אחר כבר רץ — יוצאים")
        return 0
    try:
        cloud = MockCloud(a.mock_dir) if a.mock_dir else Cloud()
        while True:
            try:
                res = run_once(cloud, "once" if a.mode == "loop" else a.mode, targets, a.limit, a.dry_run)
                log("סיום: " + json.dumps(res, ensure_ascii=False))
            except CloudError as e:
                log("הסנכרון נעצר: " + str(e))
                if a.mode != "loop":
                    return 2
            except Exception as e:  # noqa: BLE001
                log(f"תקלה בסנכרון: {type(e).__name__}: {e}")
                if a.mode != "loop":
                    return 1
            if a.mode != "loop":
                return 0
            os.utime(LOCK_PATH, None)
            time.sleep(max(60, a.every))
    finally:
        _unlock()


if __name__ == "__main__":
    sys.exit(main())
