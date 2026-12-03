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


# ── דיבור במקום הקלדה (03.12.2026) ──
# הדפדפן הפנימי של אפליקציית קלוד חוסם את המיקרופון, ולכן השרת עצמו מקליט מהמיקרופון של
# המחשב (כמו server/voice_hotkey.py), ומתמלל במנוע שכבר טעון — דרך /transcribe הרגיל.
SAMPLE_RATE = 16000
MAX_RECORD_SECONDS = 120


class Recorder:
    """הקלטה אחת בכל פעם. open_stream ו-transcribe ניתנים להחלפה בבדיקות."""

    def __init__(self, open_stream=None, transcribe=None, clock=time.monotonic):
        self._open_stream = open_stream or _open_microphone
        self._transcribe = transcribe or _transcribe_wav
        self._clock = clock
        self._lock = threading.Lock()
        self._stream = None
        self._chunks: list = []
        self._level = 0.0
        self._started = 0.0

    def _on_audio(self, block) -> None:
        import numpy as np
        samples = np.asarray(block, dtype="float32").reshape(-1)
        with self._lock:
            self._chunks.append(samples.copy())
            self._level = float(min(1.0, np.sqrt(np.mean(samples ** 2)) * 8)) if samples.size else 0.0
            too_long = self._clock() - self._started > MAX_RECORD_SECONDS
        if too_long:                       # שכחו לעצור: לא מקליטים לנצח
            threading.Thread(target=self._close_stream, daemon=True).start()

    def status(self) -> dict:
        with self._lock:
            recording = self._stream is not None
            return {"recording": recording, "level": round(self._level, 3),
                    "seconds": round(self._clock() - self._started, 1) if recording else 0}

    def start(self) -> dict:
        with self._lock:
            if self._stream is not None:
                return {"recording": True}
            self._chunks, self._level, self._started = [], 0.0, self._clock()
        stream = self._open_stream(self._on_audio)        # עלול לזרוק: אין מיקרופון
        with self._lock:
            self._stream = stream
        return {"recording": True}

    def _close_stream(self):
        with self._lock:
            stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    def stop(self) -> dict:
        """עוצר, מתמלל ומחזיר את הטקסט. הקלטה ריקה או שקטה מדי — טקסט ריק."""
        self._close_stream()
        import numpy as np
        with self._lock:
            chunks, self._chunks = self._chunks, []
        if not chunks:
            return {"text": "", "seconds": 0}
        audio = np.concatenate(chunks)
        seconds = round(audio.size / SAMPLE_RATE, 1)
        if seconds < 0.4 or float(np.max(np.abs(audio))) < 0.01:
            return {"text": "", "seconds": seconds}
        return {"text": self._transcribe(_to_wav(audio)), "seconds": seconds}


def _to_wav(audio) -> bytes:
    import wave
    import numpy as np
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    return buffer.getvalue()


def _open_microphone(callback):
    import sounddevice as sd
    stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                            callback=lambda data, frames, when, status: callback(data))
    stream.start()
    return stream


def _transcribe_wav(wav: bytes) -> str:
    """אותה פנייה כמו voice_hotkey.py: התמלול הרגיל של השרת, במנוע שכבר טעון."""
    import requests
    response = requests.post("http://127.0.0.1:3000/transcribe",
                             files={"file": ("voice.wav", wav, "audio/wav")},
                             data={"language": "he", "normalize": "1"}, timeout=120)
    response.raise_for_status()
    return (response.json().get("text") or "").strip()


def register_assistant_routes(app, allowed, store: str = STORE, recorder: Recorder | None = None) -> None:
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

    mic = recorder or Recorder()

    @app.route("/assistant/record", methods=["GET", "POST"])
    def assistant_record():
        """GET: מצב ההקלטה ועוצמת הקול. POST {action: start|stop}: מתחיל, או עוצר ומחזיר טקסט."""
        blocked = guard()
        if blocked:
            return blocked
        if request.method == "GET":
            return jsonify(mic.status())
        action = str(body().get("action", ""))
        try:
            if action == "start":
                return jsonify(mic.start())
            if action == "stop":
                return jsonify(mic.stop())
        except Exception as error:
            return jsonify({"error": f"ההקלטה נכשלה: {str(error)[:200]}"}), 500
        return jsonify({"error": "פעולה לא מוכרת"}), 400

    @app.route("/assistant/state", methods=["GET", "POST"])
    def assistant_state():
        blocked = guard()
        if blocked:
            return blocked
        if request.method == "POST":
            return jsonify(set_paused(bool(body().get("paused")), store))
        return jsonify(read_state(store))
