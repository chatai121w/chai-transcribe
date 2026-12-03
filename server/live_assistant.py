"""
העוזר החי באתר (03.12.2026): חלון קטן באתר שדרכו בעל האתר כותב לקלוד, וקלוד מדגים באתר עצמו.

הדרך של הודעה:
  החלון באתר ← POST /assistant/message ← שורה ביומן (assistant_live/log.jsonl)
  קלוד מאזין ליומן (שורות של המשתמש ושל לחצני עצור והמשך), מבצע באתר, ועונה דרך POST /assistant/reply.
  החלון קורא את היומן כל שתי שניות: GET /assistant/messages?after=N.

עצירה והמשך: החלון שולח /assistant/state. המצב נשמר כאן וגם נרשם ביומן, כדי שקלוד יקבל אותו
כאירוע. הכלי שמבצע לחיצות בדף (src/lib/liveAssistant.ts) לא לוחץ כלום כשהמצב "עצור".

כל הנתיבים פתוחים רק מהמחשב הזה: זו שיחה פרטית עם קלוד, לא שירות לאתר החי.
"""
from __future__ import annotations

import io
import json
import os
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(HERE, "assistant_live")
MAX_TEXT = 4000
_lock = threading.Lock()


def _log_path(store: str) -> str:
    return os.path.join(store, "log.jsonl")


def read_log(store: str = STORE, after: int = 0) -> list[dict]:
    """השורות שאחרי מספר מסוים (מספור מ-1)."""
    path = _log_path(store)
    if not os.path.exists(path):
        return []
    rows = []
    for line in io.open(path, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("n", 0) > after:
            rows.append(row)
    return rows


def append(role: str, text: str, store: str = STORE, **extra) -> dict:
    """מוסיף שורה ליומן. role: user (בעל האתר), assistant (קלוד), control (עצור/המשך), step (צעד בהדגמה)."""
    if role not in ("user", "assistant", "control", "step"):
        raise ValueError("סוג הודעה לא מוכר")
    text = (text or "").strip()
    if not text:
        raise ValueError("הודעה ריקה")
    if len(text) > MAX_TEXT:
        raise ValueError(f"ההודעה ארוכה מדי (עד {MAX_TEXT} תווים)")
    with _lock:
        os.makedirs(store, exist_ok=True)
        existing = read_log(store)
        row = {"n": (existing[-1]["n"] if existing else 0) + 1, "role": role, "text": text,
               "at": time.strftime("%H:%M:%S"), **extra}
        with io.open(_log_path(store), "a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def read_state(store: str = STORE) -> dict:
    try:
        return json.load(io.open(os.path.join(store, "state.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return {"paused": False}


def set_paused(paused: bool, store: str = STORE) -> dict:
    with _lock:
        os.makedirs(store, exist_ok=True)
        state = {"paused": bool(paused)}
        json.dump(state, io.open(os.path.join(store, "state.json"), "w", encoding="utf-8"))
    append("control", "עצור" if paused else "המשך", store)
    return state


def register_assistant_routes(app, allowed, store: str = STORE) -> None:
    from flask import jsonify, request

    def guard():
        if not allowed(request):
            return jsonify({"error": "העוזר החי זמין רק כשהאתר פתוח מהמחשב הזה עצמו."}), 403
        return None

    def body() -> dict:
        return request.get_json(silent=True) or {}

    @app.route("/assistant/messages", methods=["GET"])
    def assistant_messages():
        blocked = guard()
        if blocked:
            return blocked
        try:
            after = int(request.args.get("after", "0"))
        except ValueError:
            after = 0
        return jsonify({"messages": read_log(store, after), **read_state(store)})

    @app.route("/assistant/message", methods=["POST"])
    def assistant_message():
        blocked = guard()
        if blocked:
            return blocked
        try:
            return jsonify(append("user", str(body().get("text", "")), store))
        except ValueError as error:
            return jsonify({"error": str(error)}), 400

    @app.route("/assistant/reply", methods=["POST"])
    def assistant_reply():
        blocked = guard()
        if blocked:
            return blocked
        data = body()
        role = "step" if data.get("step") else "assistant"
        try:
            return jsonify(append(role, str(data.get("text", "")), store))
        except ValueError as error:
            return jsonify({"error": str(error)}), 400

    @app.route("/assistant/state", methods=["GET", "POST"])
    def assistant_state():
        blocked = guard()
        if blocked:
            return blocked
        if request.method == "POST":
            return jsonify(set_paused(bool(body().get("paused")), store))
        return jsonify(read_state(store))
