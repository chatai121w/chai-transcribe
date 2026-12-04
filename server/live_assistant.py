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
MAX_ANNOTATION = 200_000      # פרטי הסימון (רכיבים, קווים) — מספיק למאות קווים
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


# ── מילים חיות בזמן הדיבור (04.12.2026) ──
# מנוע זרימה עברי קטן של "עברית בינה" (66 מיליון פרמטרים, על המעבד בלבד — בלי כרטיס המסך).
# נמדד: 6 שניות דיבור עובדו ב-0.29 שניות; מילים ראשונות אחרי כ-2 שניות. שגיאה ~5% בשיחה
# (לוח התוצאות של עברית בינה). המילים החיות הן טיוטה; הנוסח הסופי — מהמנוע הטעון, בסיום.
LIVE_MODEL = "ivrit-ai/zipformer2-66m-streaming-he"


class LiveWords:
    """עוטף את מנוע הזרימה: feed(דגימות) מוסיף, text() מחזיר את מה שזוהה עד עכשיו."""

    _recognizer = None
    _load_lock = threading.Lock()

    @classmethod
    def _load(cls):
        with cls._load_lock:
            if cls._recognizer is None:
                import sherpa_onnx
                from huggingface_hub import snapshot_download
                folder = os.path.join(snapshot_download(LIVE_MODEL, allow_patterns=["sherpa-onnx/*"]), "sherpa-onnx")
                cls._recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(
                    tokens=os.path.join(folder, "tokens.txt"), encoder=os.path.join(folder, "encoder.int8.onnx"),
                    decoder=os.path.join(folder, "decoder.int8.onnx"), joiner=os.path.join(folder, "joiner.int8.onnx"),
                    model_type="zipformer2", num_threads=2)
            return cls._recognizer

    def __init__(self):
        self._rec = self._load()
        self._stream = self._rec.create_stream()

    def feed(self, samples) -> None:
        self._stream.accept_waveform(SAMPLE_RATE, samples)
        while self._rec.is_ready(self._stream):
            self._rec.decode_stream(self._stream)

    def text(self) -> str:
        return str(self._rec.get_result(self._stream)).strip()


class Recorder:
    """הקלטה אחת בכל פעם. open_stream, transcribe ו-live ניתנים להחלפה בבדיקות."""

    def __init__(self, open_stream=None, transcribe=None, clock=time.monotonic, live=None):
        self._open_stream = open_stream or _open_microphone
        self._transcribe = transcribe or _transcribe_wav
        self._live_factory = live if live is not None else LiveWords
        self._live = None
        self._live_queue = None
        self._partial = ""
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
            live_queue = self._live_queue
        if live_queue is not None:
            live_queue.put(samples.copy())    # הפענוח החי בחוט נפרד, לא בחוט של המיקרופון
        if too_long:                       # שכחו לעצור: לא מקליטים לנצח
            threading.Thread(target=self._close_stream, daemon=True).start()

    def status(self) -> dict:
        with self._lock:
            recording = self._stream is not None
            return {"recording": recording, "level": round(self._level, 3), "partial": self._partial,
                    "seconds": round(self._clock() - self._started, 1) if recording else 0}

    def _start_live(self) -> None:
        """מפעיל את המילים החיות. אם המנוע לא זמין — ההקלטה ממשיכה בלעדיהן."""
        import queue as queue_module
        q = queue_module.Queue()
        with self._lock:
            self._live_queue, self._partial = q, ""

        def work():
            try:
                live = self._live_factory()
            except Exception:
                with self._lock:
                    self._live_queue = None
                return
            while True:
                block = q.get()
                if block is None:
                    break
                try:
                    live.feed(block)
                    text = live.text()
                except Exception:
                    continue
                with self._lock:
                    if self._live_queue is q:
                        self._partial = text

        threading.Thread(target=work, daemon=True).start()

    def _stop_live(self) -> None:
        with self._lock:
            q, self._live_queue = self._live_queue, None
        if q is not None:
            q.put(None)

    def start(self) -> dict:
        with self._lock:
            if self._stream is not None:
                return {"recording": True}
            self._chunks, self._level, self._started = [], 0.0, self._clock()
        if self._live_factory:
            self._start_live()
        try:
            stream = self._open_stream(self._on_audio)    # עלול לזרוק: אין מיקרופון
        except Exception:
            self._stop_live()
            raise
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
        """עוצר, מתמלל ומחזיר את הטקסט. הקלטה ריקה או שקטה מדי — טקסט ריק.
        אם התמלול הסופי נכשל (שרת עסוק, תקלה) — מוחזרות המילים החיות, עם סימון."""
        self._close_stream()
        self._stop_live()
        import numpy as np
        with self._lock:
            chunks, self._chunks = self._chunks, []
            partial, self._partial = self._partial, ""
        if not chunks:
            return {"text": "", "seconds": 0}
        audio = np.concatenate(chunks)
        seconds = round(audio.size / SAMPLE_RATE, 1)
        if seconds < 0.4 or float(np.max(np.abs(audio))) < 0.01:
            return {"text": "", "seconds": seconds}
        try:
            return {"text": self._transcribe(_to_wav(audio)), "seconds": seconds}
        except Exception:
            if partial:
                return {"text": partial, "seconds": seconds, "draft": True}
            raise


def _safe(action) -> None:
    try:
        action()
    except Exception:
        pass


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
    return transcribe_audio(wav, "voice.wav", "audio/wav")


def collapse_repeats(text: str, min_words: int = 3) -> str:
    """משפט שהמנוע "נתקע" עליו וחזר עליו כמה פעמים ברצף — נשאר פעם אחת (נמצא ב-04.12.2026: הודעה
    קולית של 6.5 שניות יצאה ארבע פעמים). משווים בלי פיסוק; חזרה של פחות מ-3 מילים לא נוגעים בה."""
    words = (text or "").split()
    plain = [w.strip(".,;:!?\"'״׳()-") for w in words]
    out_words, out_plain, i = [], [], 0
    while i < len(words):
        out_words.append(words[i])
        out_plain.append(plain[i])
        i += 1
        # האם הרצף שנכתב עכשיו בסוף מופיע שוב מיד? מדלגים על כל העותקים שבאים ברצף
        skipped = True
        while skipped:
            skipped = False
            for size in range(min(60, len(out_plain)), min_words - 1, -1):
                if out_plain[-size:] == plain[i:i + size]:
                    i += size
                    skipped = True
                    break
                # עותק אחרון שנקטע באמצע (המנוע נעצר): מה שנשאר עד הסוף הוא תחילת אותו משפט
                rest = len(words) - i
                # (המילה האחרונה יכולה להיקטע באמצע: "ר" במקום "רבי")
                unit = out_plain[-size:]
                if (min_words <= rest < size and size >= 2 * min_words and unit[:rest - 1] == plain[i:-1]
                        and unit[rest - 1].startswith(plain[-1])):
                    i = len(words)
                    break
    return " ".join(out_words)


def transcribe_audio(data: bytes, name: str, mime: str, timeout: int = 120) -> str:
    """כל קובץ שמע (גם הודעה קולית מהטלפון) — בתמלול הרגיל של השרת, במנוע שכבר טעון."""
    import requests
    response = requests.post("http://127.0.0.1:3000/transcribe",
                             files={"file": (name, data, mime)},
                             data={"language": "he", "normalize": "1"}, timeout=timeout)
    response.raise_for_status()
    return collapse_repeats((response.json().get("text") or "").strip())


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
        return jsonify({"messages": read_log(store, after), **read_state(store), "phoneDraft": phone_draft.current(), "phoneCaps": phone_draft.caps,
                        "screenRequest": phone_draft.tablet.capture_requests if phone_draft.tablet else 0,
                        "phoneAnnotation": phone_draft.tablet.waiting_id() if phone_draft.tablet else None})

    @app.route("/assistant/message", methods=["POST"])
    def assistant_message():
        blocked = guard()
        if blocked:
            return blocked
        data = body()
        extra = {}
        # מצב הסימון: פרטי הרכיבים שסומנו, הציור והעמוד — לצד הטקסט (04.12.2026)
        annotation = data.get("annotation")
        if isinstance(annotation, dict):
            if len(json.dumps(annotation, ensure_ascii=False)) > MAX_ANNOTATION:
                return jsonify({"error": "הסימון גדול מדי (יותר מדי קווים). נקה חלק ושלח שוב."}), 400
            extra["annotation"] = annotation
        try:
            return jsonify(append("user", str(data.get("text", "")), store, **extra))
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
    # הטלפון כמיקרופון: הכתבה במקלדת של גוגל בטלפון, ברשת הביתית (server/assistant_phone.py)
    from assistant_phone import register_phone_routes  # type: ignore
    phone_draft = register_phone_routes(app, allowed, store, append, read_log, transcribe=transcribe_audio)
    if recorder is None:
        # טוען מראש את מנוע המילים החיות (כ-5 שניות, על המעבד), כדי שכבר בהקלטה הראשונה המילים
        # יופיעו מהשנייה הראשונה. אם המנוע לא מותקן — ההקלטה עובדת בלעדיו.
        threading.Thread(target=lambda: _safe(LiveWords._load), daemon=True).start()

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
