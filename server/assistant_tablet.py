"""
הטלפון כלוח ציור (04.12.2026): בטלפון רואים תמונה של האתר שפתוח במחשב, מציירים עליה באצבע,
והציור מופיע על המסך במחשב — שם מזוהים הרכיבים שלידם צויר, והכול מגיע לקלוד.

הזרימה:
  טלפון: "צלם את המסך במחשב" → POST /assistant/phone/screen/request (מונה בקשות עולה)
  חלון העוזר במחשב רואה את המונה (ב-/assistant/messages) → מצלם את הדף → POST /assistant/screen
  טלפון: מושך את התמונה (GET /assistant/phone/screen), מצייר, ושולח → POST /assistant/phone/annotate
  חלון העוזר במחשב רואה ציור ממתין → "תופס" אותו (claim, פעם אחת) → מציג על המסך, מזהה רכיבים,
  ושולח לקלוד את ההודעה.
הנתיבים של הטלפון — עם הקוד הסודי (phone_allowed); של המחשב — רק מהמחשב הזה.
"""
from __future__ import annotations

import base64
import io
import json
import os
import threading
import time

MAX_IMAGE_BYTES = 6_000_000
MAX_STROKES = 200
MAX_TEXTS = 50
DEFAULT_COLOR = "#7c3aed"


def _color(value) -> str:
    """צבע בצורה #rrggbb בלבד (מגיע מהטלפון — לא סומכים על שום דבר אחר)."""
    text = str(value or "").strip().lower()
    if len(text) == 7 and text[0] == "#" and all(c in "0123456789abcdef" for c in text[1:]):
        return text
    return DEFAULT_COLOR
MAX_POINTS = 4000
_lock = threading.Lock()


class TabletState:
    """בקשות צילום וציור ממתין מהטלפון (בזיכרון; התמונה עצמה בקובץ)."""

    def __init__(self, store: str):
        self.store = store
        self.capture_requests = 0
        self.pending: dict | None = None
        self._next_id = 1

    # ── תמונת המסך ──
    def image_path(self) -> str:
        return os.path.join(self.store, "screen.jpg")

    def meta_path(self) -> str:
        return os.path.join(self.store, "screen.json")

    def save_screen(self, data_url: str, meta: dict) -> dict:
        header, _, encoded = (data_url or "").partition(",")
        if not header.startswith("data:image/") or not encoded:
            raise ValueError("לא התקבלה תמונה")
        raw = base64.b64decode(encoded, validate=False)
        if len(raw) > MAX_IMAGE_BYTES:
            raise ValueError("התמונה גדולה מדי")
        with _lock:
            os.makedirs(self.store, exist_ok=True)
            previous = self.meta()
            info = {
                "version": int(previous.get("version", 0)) + 1,
                "width": int(meta.get("width") or 0), "height": int(meta.get("height") or 0),
                "page": str(meta.get("page") or "")[:200],
                "scroll": {"x": int((meta.get("scroll") or {}).get("x") or 0), "y": int((meta.get("scroll") or {}).get("y") or 0)},
                "at": time.strftime("%H:%M:%S"),
            }
            with open(self.image_path(), "wb") as handle:
                handle.write(raw)
            json.dump(info, io.open(self.meta_path(), "w", encoding="utf-8"), ensure_ascii=False)
        return info

    def meta(self) -> dict:
        try:
            return json.load(io.open(self.meta_path(), encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    # ── ציור מהטלפון ──
    def submit(self, strokes, note: str, version: int, texts=None) -> dict:
        """strokes: קווים — רשימת נקודות, או {points, color, width}. texts: {x, y, text, color} — כתוב על המסך."""
        if not isinstance(strokes, list) or len(strokes) > MAX_STROKES:
            raise ValueError("ציור לא תקין")
        clean = []
        total = 0
        for stroke in strokes:
            color, width = DEFAULT_COLOR, 4
            if isinstance(stroke, dict):
                color, width = _color(stroke.get("color")), stroke.get("width") or 4
                stroke = stroke.get("points")
            if not isinstance(stroke, list):
                raise ValueError("ציור לא תקין")
            points = [[float(p[0]), float(p[1])] for p in stroke if isinstance(p, (list, tuple)) and len(p) >= 2]
            total += len(points)
            if points:
                clean.append({"points": points, "color": color, "width": max(1, min(20, int(width)))})
        if total > MAX_POINTS:
            raise ValueError("הציור מפורט מדי. נקה חלק ושלח שוב.")
        words = []
        for item in (texts or [])[:MAX_TEXTS]:
            if isinstance(item, dict) and str(item.get("text", "")).strip():
                words.append({"x": float(item.get("x") or 0), "y": float(item.get("y") or 0),
                              "text": str(item["text"]).strip()[:200], "color": _color(item.get("color"))})
        note = (note or "").strip()[:2000]
        if not clean and not words and not note:
            raise ValueError("צייר או כתוב משהו לפני השליחה")
        with _lock:
            self.pending = {"id": self._next_id, "strokes": clean, "texts": words, "note": note, "version": int(version or 0),
                            "screen": self.meta(), "claimed": False}
            self._next_id += 1
            return {"id": self.pending["id"]}

    def waiting_id(self) -> int | None:
        with _lock:
            return self.pending["id"] if self.pending and not self.pending["claimed"] else None

    def claim(self, wanted: int) -> dict | None:
        """המחשב לוקח את הציור — פעם אחת בלבד, כדי שלא יישלח לקלוד פעמיים."""
        with _lock:
            if not self.pending or self.pending["id"] != wanted or self.pending["claimed"]:
                return None
            self.pending["claimed"] = True
            return {k: v for k, v in self.pending.items() if k != "claimed"}


def register_tablet_routes(app, local_allowed, phone_ok, store: str) -> TabletState:
    """local_allowed(request): מהמחשב הזה. phone_ok(): (data, blocked) — בדיקת הקוד הסודי של הטלפון."""
    from flask import jsonify, request, send_file

    tablet = TabletState(store)

    def local_guard():
        if not local_allowed(request):
            return jsonify({"error": "רק מהמחשב הזה"}), 403
        return None

    @app.route("/assistant/screen", methods=["POST"])
    def assistant_screen_save():
        blocked = local_guard()
        if blocked:
            return blocked
        data = request.get_json(silent=True) or {}
        try:
            return jsonify(tablet.save_screen(str(data.get("image", "")), data))
        except ValueError as error:
            return jsonify({"error": str(error)}), 400

    @app.route("/assistant/phone/screen/request", methods=["POST"])
    def assistant_phone_screen_request():
        _, blocked = phone_ok()
        if blocked:
            return blocked
        tablet.capture_requests += 1
        return jsonify({"requested": tablet.capture_requests, "version": tablet.meta().get("version", 0)})

    @app.route("/assistant/phone/screen/meta", methods=["GET"])
    def assistant_phone_screen_meta():
        _, blocked = phone_ok()
        if blocked:
            return blocked
        return jsonify(tablet.meta())

    @app.route("/assistant/phone/screen", methods=["GET"])
    def assistant_phone_screen():
        _, blocked = phone_ok()
        if blocked:
            return blocked
        if not os.path.exists(tablet.image_path()):
            return jsonify({"error": "עוד אין תמונה"}), 404
        response = send_file(tablet.image_path(), mimetype="image/jpeg", max_age=0)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.route("/assistant/phone/annotate", methods=["POST"])
    def assistant_phone_annotate():
        data, blocked = phone_ok()
        if blocked:
            return blocked
        try:
            return jsonify(tablet.submit(data.get("strokes"), str(data.get("note", "")), data.get("version") or 0,
                                         data.get("texts")))
        except (ValueError, TypeError) as error:
            return jsonify({"error": str(error)}), 400

    @app.route("/assistant/tablet/claim", methods=["POST"])
    def assistant_tablet_claim():
        blocked = local_guard()
        if blocked:
            return blocked
        wanted = (request.get_json(silent=True) or {}).get("id")
        taken = tablet.claim(int(wanted or 0))
        return (jsonify(taken), 200) if taken else (jsonify({"error": "כבר נלקח או לא קיים"}), 409)

    return tablet
