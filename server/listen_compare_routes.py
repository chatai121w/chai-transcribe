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
import json
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(os.path.dirname(HERE), "benchmark_private")
PAGE = "השוואה-בשמיעה.html"
STATE = "החלטות-שמורות.json"
BACKUPS = "גיבויי-החלטות"
KEEP_BACKUPS = 40
MAX_STATE_BYTES = 5_000_000
AUDIO_TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4", ".ogg": "audio/ogg", ".opus": "audio/ogg"}


def lesson_dir(name: str) -> str | None:
    """תיקיית שיעור מוכרת בלבד: שם פשוט (בלי נתיב), בתוך benchmark_private, ויש בה דף השוואה."""
    if not name or name != os.path.basename(name) or name.startswith("."):
        return None
    path = os.path.join(ROOT, name)
    return path if os.path.isfile(os.path.join(path, PAGE)) else None


def read_state(folder: str) -> dict:
    path = os.path.join(folder, STATE)
    if os.path.isfile(path):
        with io.open(path, encoding="utf-8") as handle:
            return json.load(handle)
    return {}


def write_state(folder: str, state: dict) -> str:
    """כתיבה בטוחה: לקובץ זמני ואז החלפה בבת אחת, ועותק קודם לתיקיית הגיבויים."""
    state = {**state, "saved_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    data = json.dumps(state, ensure_ascii=False, indent=1)
    path = os.path.join(folder, STATE)
    if os.path.isfile(path):
        backups = os.path.join(folder, BACKUPS)
        os.makedirs(backups, exist_ok=True)
        os.replace(path, os.path.join(backups, time.strftime("%Y%m%d-%H%M%S") + ".json"))
        old = sorted(glob.glob(os.path.join(backups, "*.json")))
        for extra in old[:-KEEP_BACKUPS]:
            os.remove(extra)
    temp = path + ".tmp"
    with io.open(temp, "w", encoding="utf-8") as handle:
        handle.write(data)
    os.replace(temp, path)
    return state["saved_at"]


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


def import_from_downloads(audio: str, newer_than: float = 0) -> dict:
    """קובץ ההחלטות האחרון שהדף הישן (מקובץ) הוריד לתיקיית ההורדות, לאותה הקלטה — רק אם חדש
    מהשמירה האחרונה במחשב (newer_than), כדי שלא יוחזר שוב ושוב מצב ישן."""
    downloads = os.path.join(os.path.expanduser("~"), "Downloads")
    for path in sorted(glob.glob(os.path.join(downloads, "החלטות-השוואה*.json")), key=os.path.getmtime, reverse=True):
        if os.path.getmtime(path) <= newer_than:
            break
        try:
            with io.open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            continue
        if data.get("audio") == audio:
            return {**data, "imported_from": os.path.basename(path)}
    return {}


def register_listen_compare_routes(app, allowed) -> None:
    from flask import jsonify, request, send_file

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
            newer = import_from_downloads(audio, newer_than=os.path.getmtime(os.path.join(folder, STATE)) if state else 0)
            if newer:
                # הדף הישן (מקובץ) הוריד החלטות אחרי השמירה האחרונה — ממזגים: ההורדה גוברת לכל מקום שבה
                state = merge_states(state, newer)
                write_state(folder, state)
            return jsonify(state)
        if request.content_length and request.content_length > MAX_STATE_BYTES:
            return jsonify({"error": "גדול מדי"}), 413
        state = request.get_json(silent=True)
        if not isinstance(state, dict) or not isinstance(state.get("decisions"), dict):
            return jsonify({"error": "חסרות החלטות"}), 400
        return jsonify({"saved_at": write_state(folder, state), "decisions": len(state["decisions"])})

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
