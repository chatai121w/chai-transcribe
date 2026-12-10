# -*- coding: utf-8 -*-
"""התכתבות מתוך אפליקציית הבדיקה שבטלפון (10.12.2026).

בקשת המשתמש: "רוצה שדרך שם אוכל להתכתב, במקום שכל פעם אצטרך לקפוץ ממסך למסך".

איך זה עובד:
- הטלפון שולח הודעה כפעולה מיוחדת ("note") אל השורה המיוחדת של ההקלטה, באותו מסלול כמו תיקון מילה וכלל החלפה.
  עם ההודעה נוסע ההקשר: איזה מסך, איזו שאלה, מה מוצג ומה הפעולה האחרונה.
- כאן ההודעות נרשמות בקובץ יומן אחד (logs/phone-chat.jsonl), יחד עם התשובות מהמחשב.
- כל השיחה (30 ההודעות האחרונות) נכתבת לשורה מיוחדת בענן ("@chat"), והטלפון מציג אותה.

הפעלה:
    python scripts/lab/phone_chat.py watch          בודק כל 15 שניות אם הגיעה הודעה, ומדפיס כל הודעה חדשה בשורה
    python scripts/lab/phone_chat.py reply "טקסט"   תשובה מהמחשב, מופיעה בטלפון
    python scripts/lab/phone_chat.py show           מה יש בשיחה
"""
from __future__ import annotations

import io
import json
import os
import sys
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
LOG = os.path.join(ROOT, "logs", "phone-chat.jsonl")
CHAT_KEY = "@chat"            # שורה מיוחדת בענן שנושאת את השיחה. תמיד סגורה, ולכן לא נשאלת
TARGET = ("zilberman", "lesson")     # השורה יושבת תחת הקלטה אחת קבועה; השיחה עצמה כללית
KEEP = 30
MAX_TEXT = 600


def _read() -> list[dict]:
    if not os.path.exists(LOG):
        return []
    out = []
    with io.open(LOG, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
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


def record_note(ans: dict, op: dict) -> dict | None:
    """רושם הודעה שהגיעה מהטלפון. אותה הודעה (אותו מזהה) נרשמת פעם אחת בלבד. מחזיר את ההודעה אם היא חדשה."""
    mid = str(op.get("id") or ans.get("id") or "")
    text = str(op.get("text") or "").strip()[:MAX_TEXT]
    if not mid or not text or any(m.get("id") == mid for m in _read()):
        return None
    ctx = op.get("ctx") if isinstance(op.get("ctx"), dict) else {}
    msg = {"id": mid, "from": "user", "text": text, "at": str(op.get("at") or ans.get("answered_at") or time.strftime("%Y-%m-%dT%H:%M:%S")),
           "ctx": {k: (str(v)[:300] if v is not None else None) for k, v in list(ctx.items())[:12]}}
    _append(msg)
    return msg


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
    readings = [{"text": m.get("text") or "", "key": m.get("id") or "", "count": 0, "families": [],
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
            fresh.append(msg)
        cloud.patch("review_answers", [ans["id"]], {"status": "applied", "applied_at": stamp, "apply_result": {"kind": "note", "saved": True},
                                                     "conflict_note": None})
    publish(cloud)
    return fresh


def line_of(msg: dict) -> str:
    """שורה אחת למעקב: ההודעה וההקשר שלה."""
    ctx = msg.get("ctx") or {}
    parts = [f"מסך: {ctx.get('screen')}" if ctx.get("screen") else "", f"שאלה: {ctx.get('q')} \"{ctx.get('place')}\"" if ctx.get("q") else "",
             f"לשונית: {ctx.get('tab')}" if ctx.get("tab") else "", "עריכה" if ctx.get("edit") == "True" else "",
             f"פעולה אחרונה: {ctx.get('last')}" if ctx.get("last") else ""]
    return f"הודעה מהטלפון [{msg.get('at', '')[11:19]}]: {msg.get('text')}  ‖ " + " · ".join(p for p in parts if p)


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
            print(("אני" if m.get("from") == "claude" else "המשתמש") + f" [{m.get('at', '')[11:19]}]: {m.get('text')}")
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
