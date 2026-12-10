# -*- coding: utf-8 -*-
"""התכתבות מתוך אפליקציית הבדיקה שבטלפון (10.12.2026).

בקשת המשתמש: "רוצה שדרך שם אוכל להתכתב, במקום שכל פעם אצטרך לקפוץ ממסך למסך".

איך זה עובד:
- הטלפון שולח הודעה כפעולה מיוחדת ("note") אל השורה המיוחדת של ההקלטה, באותו מסלול כמו תיקון מילה וכלל החלפה.
  עם ההודעה נוסע ההקשר: איזה מסך, איזו שאלה, מה מוצג ומה הפעולה האחרונה.
- כאן ההודעות נרשמות בקובץ יומן אחד (logs/phone-chat.jsonl), יחד עם התשובות מהמחשב.
- כל השיחה (30 ההודעות האחרונות) נכתבת לשורה מיוחדת בענן ("@chat"), והטלפון מציג אותה.
- עם הודעה יכולים לנסוע גם (10.12.2026, "שאוכל גם להקליט... מצלם את התמונה ויהיה סימון"):
  צילום של המסך עם עיגול על הנקודה שסומנה (נשמר ב-logs/phone-chat/, ונמחק מהענן אחרי הקליטה),
  מה נמצא בדף מתחת לנקודה, והקלטה קולית (יורדת ממאגר הקבצים ומתומללת בשרת התמלול שבמחשב).

הפעלה:
    python scripts/lab/phone_chat.py watch          בודק כל 15 שניות אם הגיעה הודעה, ומדפיס כל הודעה חדשה בשורה
    python scripts/lab/phone_chat.py reply "טקסט"   תשובה מהמחשב, מופיעה בטלפון
    python scripts/lab/phone_chat.py show           מה יש בשיחה
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
LOG = os.path.join(ROOT, "logs", "phone-chat.jsonl")
CHAT_KEY = "@chat"            # שורה מיוחדת בענן שנושאת את השיחה. תמיד סגורה, ולכן לא נשאלת
TARGET = ("zilberman", "lesson")     # השורה יושבת תחת הקלטה אחת קבועה; השיחה עצמה כללית
KEEP = 30
MAX_TEXT = 600
MEDIA = os.path.join(ROOT, "logs", "phone-chat")      # הצילומים וההקלטות שהגיעו עם הודעות
MAX_IMG = 1_500_000                                    # תווים של תמונה מקודדת; מעבר לזה לא נשמרת
VOICE_TRIES = 6
SERVER = os.environ.get("TRANSCRIBE_URL", "http://127.0.0.1:3000")


def _read() -> list[dict]:
    """ההודעות שביומן. שורה עם "update" מעדכנת הודעה קודמת (למשל התמלול של הקלטה שהגיע אחר כך) — היומן רק גדל."""
    if not os.path.exists(LOG):
        return []
    out, by = [], {}
    with io.open(LOG, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            if isinstance(rec.get("update"), dict):
                msg = by.get(rec.get("id"))
                if msg is not None:
                    for k, v in rec["update"].items():
                        msg[k] = {**msg[k], **v} if isinstance(v, dict) and isinstance(msg.get(k), dict) else v
                continue
            if rec.get("id") in by:                   # אותה הודעה נרשמה פעמיים (שני תהליכים באותו רגע): נשאר העותק הראשון
                continue
            out.append(rec)
            by[rec.get("id")] = rec
    return out


def _append(msg: dict) -> None:
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    data = (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
    fd = os.open(LOG, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o644)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)


def thread(limit: int = KEEP) -> list[dict]:
    """ההודעות האחרונות, מהישנה לחדשה."""
    return _read()[-limit:]


def _safe(mid: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", mid)[:60] or "x"


def _save_image(mid: str, img) -> str | None:
    """הצילום שנסע עם ההודעה ← קובץ. מחזיר את הנתיב (יחסית לתיקיית הפרויקט), או None אם זו לא תמונה תקינה."""
    head = "data:image/jpeg;base64,"
    if not isinstance(img, str) or not img.startswith(head) or len(img) > MAX_IMG:
        return None
    try:
        data = base64.b64decode(img[len(head):], validate=True)
    except ValueError:
        return None
    if not data.startswith(b"\xff\xd8"):
        return None
    os.makedirs(MEDIA, exist_ok=True)
    path = os.path.join(MEDIA, _safe(mid) + ".jpg")
    with open(path, "wb") as fh:
        fh.write(data)
    return os.path.relpath(path, ROOT).replace(os.sep, "/")


def _mark_of(mark) -> dict | None:
    if not isinstance(mark, dict):
        return None
    try:
        x, y = min(1.0, max(0.0, float(mark.get("x")))), min(1.0, max(0.0, float(mark.get("y"))))
    except (TypeError, ValueError):
        return None
    el = mark.get("el") if isinstance(mark.get("el"), dict) else {}
    return {"x": round(x, 3), "y": round(y, 3), "el": str(el.get("id") or "")[:60], "text": str(el.get("text") or "")[:120]}


def _voice_of(voice) -> dict | None:
    if not isinstance(voice, dict) or not isinstance(voice.get("path"), str) or not voice["path"]:
        return None
    try:
        secs = int(float(voice.get("secs") or 0))
    except (TypeError, ValueError):
        secs = 0
    return {"path": voice["path"][:200], "secs": secs, "text": None, "tries": 0}


def slim_names(ans: dict) -> list | None:
    """השורה של ההודעה בענן בלי התמונה (אחרי שנשמרה כאן). None אם אין מה להוריד."""
    names = ans.get("names")
    if not (isinstance(names, list) and len(names) >= 2):
        return None
    try:
        payload = json.loads(names[1]) if isinstance(names[1], str) else names[1]
    except ValueError:
        return None
    if not isinstance(payload, dict) or "img" not in payload:
        return None
    payload = {**{k: v for k, v in payload.items() if k != "img"}, "img_saved": True}
    return [names[0], json.dumps(payload, ensure_ascii=False)]


def record_note(ans: dict, op: dict) -> dict | None:
    """רושם הודעה שהגיעה מהטלפון. אותה הודעה (אותו מזהה) נרשמת פעם אחת בלבד. מחזיר את ההודעה אם היא חדשה.
    הודעה בלי טקסט נרשמת אם יש בה הקלטה או סימון על התמונה."""
    mid = str(op.get("id") or ans.get("id") or "")
    text = str(op.get("text") or "").strip()[:MAX_TEXT]
    mark, voice = _mark_of(op.get("mark")), _voice_of(op.get("voice"))
    if not mid or not (text or mark or voice) or any(m.get("id") == mid for m in _read()):
        return None
    ctx = op.get("ctx") if isinstance(op.get("ctx"), dict) else {}
    msg = {"id": mid, "from": "user", "text": text, "at": str(op.get("at") or ans.get("answered_at") or time.strftime("%Y-%m-%dT%H:%M:%S")),
           "ctx": {k: (str(v)[:300] if v is not None else None) for k, v in list(ctx.items())[:12]}}
    img = _save_image(mid, op.get("img"))
    if img:
        msg["img"] = img
    if mark:
        msg["mark"] = mark
    if voice:
        msg["voice"] = voice
    _append(msg)
    return msg


def _health() -> dict:
    with urllib.request.urlopen(SERVER + "/health", timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))


def transcribe(path: str) -> str | None:
    """התמלול של הקלטה קולית, בשרת התמלול שבמחשב. None = השרת עסוק או לא זמין עכשיו (ננסה שוב בסיבוב הבא)."""
    try:
        h = _health()
    except (OSError, ValueError):
        return None
    if h.get("transcribe_active") or h.get("model_loading"):
        return None
    boundary = uuid.uuid4().hex
    body = io.BytesIO()
    body.write(f"--{boundary}\r\nContent-Disposition: form-data; name=\"language\"\r\n\r\nhe\r\n".encode())
    # לא מחכים בתור של השרת (עבודה אחרת על כרטיס המסך): "עסוק" חוזר מיד, וננסה שוב בסיבוב הבא — בלי לעצור את המעקב
    body.write(f"--{boundary}\r\nContent-Disposition: form-data; name=\"queue_wait\"\r\n\r\n0\r\n".encode())
    body.write(f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{os.path.basename(path)}\"\r\n"
               f"Content-Type: audio/webm\r\n\r\n".encode())
    with open(path, "rb") as fh:
        body.write(fh.read())
    body.write(f"\r\n--{boundary}--\r\n".encode())
    req = urllib.request.Request(SERVER + "/transcribe", data=body.getvalue(),
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(req, timeout=240) as r:
            return str(json.loads(r.read().decode("utf-8")).get("text") or "").strip()
    except urllib.error.HTTPError as e:
        if e.code in (409, 423, 429, 503):        # השרת עסוק עכשיו — לא נספר כניסיון שנכשל
            return None
        raise


def fill_media(cloud) -> list[str]:
    """הקלטות שעוד לא תומללו: מוריד מהענן, מתמלל, ורושם את התמלול ליד ההודעה. מחזיר את המזהים שהתמלול שלהם הגיע עכשיו."""
    done = []
    for m in _read():
        v = m.get("voice")
        if m.get("from") != "user" or not isinstance(v, dict) or v.get("text") is not None or int(v.get("tries") or 0) >= VOICE_TRIES:
            continue
        path = str(v.get("path") or "")
        if ".." in path or not path.startswith(f"{cloud.uid}/chat/"):       # רק קבצים של המשתמש עצמו, מתיקיית ההודעות
            _append({"id": m["id"], "update": {"voice": {"tries": VOICE_TRIES, "error": "נתיב לא מוכר"}}})
            continue
        local = os.path.join(MEDIA, _safe(m["id"]) + os.path.splitext(path)[1][:6])
        try:
            if not os.path.exists(local):
                os.makedirs(MEDIA, exist_ok=True)
                data = cloud.download(path)
                with open(local, "wb") as fh:
                    fh.write(data)
            text = transcribe(local)
        except Exception as e:  # noqa: BLE001 — הורדה או תמלול שנכשלו: סופרים ניסיון וממשיכים
            _append({"id": m["id"], "update": {"voice": {"tries": int(v.get("tries") or 0) + 1, "error": str(e)[:120]}}})
            continue
        if text is None:                                                    # השרת עסוק: לא נספר כניסיון
            continue
        _append({"id": m["id"], "update": {"voice": {"text": text, "file": os.path.relpath(local, ROOT).replace(os.sep, "/")}}})
        done.append(m["id"])
    return done


def shown_text(m: dict) -> str:
    """מה שהטלפון מציג להודעה: הטקסט, ואם הייתה הקלטה — מה שהמחשב הבין ממנה."""
    parts = [m.get("text") or ""]
    v = m.get("voice")
    if isinstance(v, dict):
        parts.append(f"הקלטה: {v['text']}" if v.get("text") else ("הקלטה (לא הצלחתי לתמלל)" if v.get("text") == "" or int(v.get("tries") or 0) >= VOICE_TRIES
                                                                   else "הקלטה (מתמלל...)"))
    if not parts[0] and len(parts) == 1 and m.get("mark"):
        parts.append("סימון על התמונה")
    return "\n".join(p for p in parts if p)


def add_reply(text: str) -> dict:
    """תשובה מהמחשב (נרשמת ביומן; publish שולח אותה לטלפון)."""
    msg = {"id": "c-" + uuid.uuid4().hex[:10], "from": "claude", "text": str(text).strip()[:MAX_TEXT * 2],
           "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    _append(msg)
    return msg


def chat_row(messages: list[dict]) -> dict:
    """השיחה ← שורה מיוחדת בענן, באותו מבנה כמו השורות המיוחדות האחרות. כל הודעה נוסעת כ"נוסח":
    text = ההודעה, key = המזהה, names = [מי כתב, מתי], is_main = נכתבה במחשב."""
    import cloud_review_sync as crs
    readings = [{"text": shown_text(m), "key": m.get("id") or "", "count": int((m.get("voice") or {}).get("secs") or 0),
                 "families": [t for t in ("img", "mark") if m.get(t)],
                 "names": [m.get("from") or "user", m.get("at") or ""], "is_ref": False, "is_main": m.get("from") == "claude"}
                for m in messages]
    row = {"set_id": TARGET[0], "item_id": TARGET[1], "set_title": "", "item_title": "", "place_key": CHAT_KEY, "kind": "ref",
           "spot_id": None, "ref_start": None, "ref_end": None, "old_key": "", "tier": "c", "priority": 1000002, "score": None,
           "why": "התכתבות מתוך האפליקציה", "context_before": [], "place": "", "context_after": [], "readings": readings,
           "t0": None, "t1": None, "clip_path": None, "clip_t0": None, "clip_t1": None, "source_version": ""}
    row["content_hash"] = crs._hash(row)
    return row


def publish(cloud) -> bool:
    """כותב את השיחה לענן אם היא השתנתה. מחזיר האם נכתבה."""
    import cloud_review_sync as crs
    row = chat_row(thread())
    old = cloud.select("review_items", {"select": "id,content_hash", "set_id": "eq." + TARGET[0], "item_id": "eq." + TARGET[1],
                                        "place_key": "eq." + CHAT_KEY})
    if old and old[0].get("content_hash") == row["content_hash"]:
        return False
    full = {**row, "owner_id": cloud.uid, "status": "closed", "conflict_note": None}
    cloud.upsert("review_items", [{k: full.get(k) for k in crs.ITEM_COLUMNS + ("conflict_note", "clip_path")}],
                 "owner_id,set_id,item_id,place_key")
    return True


def poll_once(cloud) -> list[dict]:
    """הודעות שמחכות בענן ← היומן; מסמן אותן כמטופלות; מפרסם את השיחה. מחזיר את ההודעות החדשות."""
    import cloud_review_sync as crs
    pending = cloud.select("review_answers", {"select": "*,item:review_items(place_key,set_id,item_id)", "applied_at": "is.null",
                                              "status": "eq.pending", "order": "created_at.asc"})
    fresh = []
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    for ans in pending:
        item = ans.get("item") or {}
        op = crs.parse_op(ans) or {}
        if item.get("place_key") != crs.OPS_KEY or op.get("op") != "note":
            continue
        msg = record_note(ans, op)
        if msg:
            fresh.append(msg["id"])
        slim = slim_names(ans)                                             # התמונה נשמרה כאן; בענן היא כבר לא נחוצה
        cloud.patch("review_answers", [ans["id"]], {"status": "applied", "applied_at": stamp, "apply_result": {"kind": "note", "saved": True},
                                                     "conflict_note": None, **({"names": slim} if slim else {})})
    heard = fill_media(cloud)
    publish(cloud)
    # כל הודעה מהטלפון שעוד לא הוצגה — גם כזאת שהסנכרון הקבוע (כל 10 דקות) קלט לפני המעקב (ביקורת 10.12.2026)
    msgs = _read()
    unseen = [m.get("id") for m in msgs if m.get("from") == "user" and not m.get("shown")]
    by = {m.get("id"): m for m in msgs}
    out = [by[i] for i in dict.fromkeys(unseen + fresh + heard) if i in by]
    for m in out:
        if not m.get("shown"):
            _append({"id": m["id"], "update": {"shown": True}})
    return out


def mark_all_shown() -> int:
    """מסמן שכל ההודעות שכבר ביומן הוצגו (פעם אחת, כשמפעילים את הגרסה הזאת — כדי שהמעקב לא ידפיס שוב את כל ההיסטוריה)."""
    n = 0
    for m in _read():
        if m.get("from") == "user" and not m.get("shown"):
            _append({"id": m["id"], "update": {"shown": True}})
            n += 1
    return n


def line_of(msg: dict) -> str:
    """שורה אחת למעקב: ההודעה וההקשר שלה (כולל התמלול של הקלטה, הצילום, ומה סומן עליו)."""
    ctx = msg.get("ctx") or {}
    v, mark = msg.get("voice") or {}, msg.get("mark") or {}
    parts = [f"מסך: {ctx.get('screen')}" if ctx.get("screen") else "", f"שאלה: {ctx.get('q')} \"{ctx.get('place')}\"" if ctx.get("q") else "",
             f"לשונית: {ctx.get('tab')}" if ctx.get("tab") else "", "עריכה" if ctx.get("edit") == "True" else "",
             f"פעולה אחרונה: {ctx.get('last')}" if ctx.get("last") else "",
             f"סומן: {mark.get('el')} \"{mark.get('text')}\" ({mark.get('x')}, {mark.get('y')})" if mark else "",
             f"תמונה: {msg.get('img')}" if msg.get("img") else ""]
    said = msg.get("text") or ""
    if v:
        said += (" " if said else "") + (f"[הקלטה {v.get('secs')} שניות: {v['text']}]" if v.get("text") else f"[הקלטה {v.get('secs')} שניות, עוד לא תומללה]")
    return f"הודעה מהטלפון [{msg.get('at', '')[11:19]}]: {said or '(סימון בלבד)'}  ‖ " + " · ".join(p for p in parts if p)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        except (AttributeError, ValueError):
            pass
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    if os.path.dirname(HERE) not in sys.path:
        sys.path.insert(0, os.path.dirname(HERE))
    import cloud_review_sync as crs
    mode = argv[0] if argv else "show"
    if mode == "show":
        for m in thread():
            print(("אני" if m.get("from") == "claude" else "המשתמש") + f" [{m.get('at', '')[11:19]}]: {shown_text(m)}"
                  + (f"  (תמונה: {m['img']})" if m.get("img") else ""))
        return 0
    cloud = crs.Cloud()
    cloud.login()
    if mode == "reply":
        text = " ".join(argv[1:]).strip()
        if not text:
            print("חסר טקסט")
            return 2
        add_reply(text)
        publish(cloud)
        print("נשלח לטלפון")
        return 0
    if mode == "watch":
        every = 15.0
        while True:
            try:
                for msg in poll_once(cloud):
                    print(line_of(msg), flush=True)
            except Exception as e:  # noqa: BLE001 — בעיית רשת רגעית לא עוצרת את המעקב
                print(f"(המעקב אחרי ההודעות נכשל לרגע: {str(e)[:120]})", file=sys.stderr, flush=True)
                try:
                    cloud.login()
                except Exception:  # noqa: BLE001
                    pass
            time.sleep(every)
    print("פקודה לא מוכרת")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
