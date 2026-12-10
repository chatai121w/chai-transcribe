"""
Smart Hebrew Transcriber - Local Whisper Server
Runs Whisper models locally with CUDA acceleration on your GPU.
Supports all HuggingFace Whisper models including ivrit-ai Hebrew-optimized models.
Returns word-level timestamps for audio sync.

Usage:
    python server/transcribe_server.py
    python server/transcribe_server.py --port 3000 --model ivrit-ai/whisper-large-v3-turbo
"""

import os
import sys
import json
import hashlib
from transcript_quality import is_degenerate_transcript, lexical_diversity_score
from speaker_assign import assign_speakers_by_word
import diarizen_bridge
from model_cache_policy import estimate_vram_mb, plan_model_load
from process_priority import use_normal_disk_and_memory_priority
from background_value import BackgroundValue
import engine_report
from speech_holes import may_need_repair, repair_sparse_speech
from transcribe_settings import (
    DIARIZE_DEFAULTS, STREAM_DEFAULTS, build_transcribe_kwargs, resolve_transcribe_settings,
)
from transcribe_jobs import jobs as _transcribe_jobs
import argparse
import subprocess
import tempfile
import time
import threading
import warnings
import logging
import re
import unicodedata
import traceback as _tb_module
from difflib import SequenceMatcher
from pathlib import Path
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone

try:
    from hebrew_transcription_defaults import (
        HEBREW_DEFAULT_HOTWORDS,
        LOSHON_KODESH_HOTWORDS,
        LOSHON_KODESH_PROMPT,
    )
except ModuleNotFoundError:
    from server.hebrew_transcription_defaults import (
        HEBREW_DEFAULT_HOTWORDS,
        LOSHON_KODESH_HOTWORDS,
        LOSHON_KODESH_PROMPT,
    )

# Suppress PyTorch CUDA compatibility warnings for newer GPUs
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "")
warnings.filterwarnings("ignore", message=".*CUDA capability.*")
warnings.filterwarnings("ignore", message=".*cuda capability.*")

# Ensure UTF-8 output on Windows
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

# Add NVIDIA cuBLAS DLL directory so CTranslate2 can find cublas64_12.dll
if sys.platform == "win32":
    _dll_dirs_added = []
    for _pkg in ('nvidia.cublas', 'nvidia.cudnn', 'nvidia.cusparse', 'nvidia.cusparselt'):
        try:
            _mod = __import__(_pkg, fromlist=[''])
            _dll_dir = str(Path(_mod.__path__[0]) / "bin")
            if Path(_dll_dir).is_dir():
                os.add_dll_directory(_dll_dir)
                # Also prepend to PATH so ctranslate2.dll can find cublas at runtime
                os.environ["PATH"] = _dll_dir + os.pathsep + os.environ.get("PATH", "")
                _dll_dirs_added.append(_dll_dir)
        except Exception:
            pass
    if _dll_dirs_added:
        print(f"  [DLL] Added {len(_dll_dirs_added)} NVIDIA DLL dirs to PATH + add_dll_directory")

try:
    import faster_whisper
    from flask import Flask, request, jsonify, Response
    from flask_cors import CORS
    from flask_compress import Compress
except ImportError as e:
    print(f"Missing dependency: {e}")
    print("Run: pip install faster-whisper flask flask-cors flask-compress")
    sys.exit(1)

# torch is optional — only used for GPU info display
try:
    import torch
    _has_torch = True
except Exception:
    _has_torch = False

app = Flask(__name__)

# Must be registered BEFORE CORS(app) so it runs AFTER flask-cors
# (Flask calls after_request in reverse registration order)
@app.after_request
def _add_private_network_header(response):
    """Allow Chrome Private Network Access (PNA).
    Required for HTTPS pages (Lovable preview) to reach localhost:3000.
    Without this, Chrome 94+ blocks all requests from public sites to private networks.
    """
    response.headers["Access-Control-Allow-Private-Network"] = "true"
    return response

CORS(app, origins=[
    r"http://localhost:\d+",
    r"http://127\.0\.0\.1:\d+",
    r"https://.*\.lovable\.app",
    r"https://.*\.lovableproject\.com",
    r"https://.*\.trycloudflare\.com",
])
Compress(app)  # gzip/deflate all JSON responses (60-70% size reduction)

# ════════════════════════════════════════════════════════════════════
#  OPTIONAL API KEY + RATE LIMITING
# ════════════════════════════════════════════════════════════════════
# Set via --api-key flag or WHISPER_API_KEY env var.
# When set, every request must include header: X-API-Key: <key>
# Health/status endpoints are exempt so the frontend can detect the server.

_api_key: str | None = os.environ.get("WHISPER_API_KEY")

# Simple rate limiter — max requests per minute per IP
_rate_limit_max = 30  # transcription requests per minute
_rate_limit_window = 60  # seconds
_rate_limit_store: dict[str, list[float]] = {}  # ip → list of timestamps

def _check_rate_limit(ip: str) -> bool:
    """Return True if allowed, False if rate-limited."""
    now = time.time()
    timestamps = _rate_limit_store.get(ip, [])
    timestamps = [t for t in timestamps if now - t < _rate_limit_window]
    _rate_limit_store[ip] = timestamps
    if len(timestamps) >= _rate_limit_max:
        return False
    timestamps.append(now)
    return True

def _cleanup_rate_limit_store():
    """Periodically remove stale IP entries from rate limiter."""
    while True:
        time.sleep(3600)  # every hour
        try:
            now = time.time()
            stale = [ip for ip, ts in _rate_limit_store.items() if all(now - t > _rate_limit_window for t in ts)]
            for ip in stale:
                _rate_limit_store.pop(ip, None)
        except Exception:
            pass

threading.Thread(target=_cleanup_rate_limit_store, daemon=True, name="rate-limit-cleanup").start()

@app.before_request
def _auth_and_rate_limit():
    """Check API key (if configured) and rate limit on mutation endpoints."""
    # Exempt endpoints — always accessible for server discovery
    exempt = {"/health", "/status", "/models", "/presets", "/metrics"}
    if request.path in exempt or request.method == "OPTIONS":
        return None

    # Sensitive endpoints require API key even if global key is not set
    sensitive = {"/debug", "/diagnostics", "/shutdown"}
    if request.path in sensitive:
        if _api_key:
            provided = request.headers.get("X-API-Key", "")
            if provided != _api_key:
                return jsonify({"error": "Unauthorized"}), 401
        # When no API key configured, only allow from localhost
        elif request.remote_addr not in ("127.0.0.1", "::1", "localhost"):
            return jsonify({"error": "Unauthorized — sensitive endpoints are localhost-only"}), 403
        return None

    # API key check
    if _api_key:
        provided = request.headers.get("X-API-Key", "")
        if provided != _api_key:
            return jsonify({"error": "Invalid or missing API key", "hint": "Set X-API-Key header"}), 401

    # Rate limit on POST endpoints (transcription, model loading, etc.)
    # מרכז הבדיקות (/lab/api/) לא נספר: כל הכרעה בדף ההקלטה היא בקשה, ושם מותר רק מהמחשב הזה ממילא.
    # גם דף השמיעה (/listen/<שם>/state ו-/rules) לא נספר (09.12.2026): הוא שומר לבד כל שתי שניות — בדיוק 30 בדקה —
    # וכך שמירה או כלל החלפה נדחו באמצע עבודה רצופה. בניית דף חדש (/listen/create) כן נספרת.
    listen_save = request.path.startswith("/listen/") and request.path.rsplit("/", 1)[-1] in ("state", "rules")
    if request.method == "POST" and not request.path.startswith("/lab/api/") and not listen_save:
        ip = request.remote_addr or "unknown"
        if not _check_rate_limit(ip):
            return jsonify({"error": "Rate limit exceeded", "limit": f"{_rate_limit_max} requests per {_rate_limit_window}s"}), 429

    return None

# Allowed audio/video file extensions for upload
_ALLOWED_SUFFIXES = frozenset({
    ".mp3", ".wav", ".m4a", ".webm", ".ogg", ".flac", ".aac", ".wma",
    ".mp4", ".avi", ".mkv", ".mov", ".wmv", ".3gp",
})

def _safe_suffix(filename: str | None, default: str = ".webm") -> str:
    """Extract file suffix from filename, restricted to allowed extensions."""
    if not filename:
        return default
    suffix = Path(filename).suffix.lower()
    return suffix if suffix in _ALLOWED_SUFFIXES else default

# ════════════════════════════════════════════════════════════════════
#  DEBUG & MONITORING INFRASTRUCTURE
# ════════════════════════════════════════════════════════════════════

# Structured logger
_log = logging.getLogger("whisper-server")
_log.setLevel(logging.DEBUG)
_log_handler = logging.StreamHandler(sys.stdout)
_log_handler.setFormatter(logging.Formatter(
    "%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S"
))
_log.addHandler(_log_handler)

# Request history — keeps last 50 transcriptions for /debug endpoint
MAX_REQUEST_HISTORY = 50
_request_history: deque = deque(maxlen=MAX_REQUEST_HISTORY)

# Server start time
_server_start_time = time.time()

# Measured ceiling for faster-whisper's prompt-spliced "hotwords" on Hebrew audio.
# 8 terms beat 0 terms; 25 and 115 were both far worse than sending nothing.
# Raising this without re-running the measurement will silently degrade accuracy.
MAX_EFFECTIVE_HOTWORDS = 12


def _resolve_prompt_and_hotwords(language, user_initial_prompt, user_hotwords, loshon_kodesh):
    """Decide which initial_prompt and hotwords to send to Whisper.

    Priority for prompt:
      1. explicit user_initial_prompt
      2. Loshon Kodesh torani prompt (when loshon_kodesh=True)
      3. default Hebrew prompt (only for he)
    Hotwords: always merge user hotwords + Hebrew defaults for 'he'.
    When Loshon Kodesh is on, additionally merge torani list.
    """
    # רמז לפי הדף שנלמד (03.12.2026): כששם הקובץ (או השדה daf_hint) מזכיר מסכת ודף, שמונת
    # שמות החכמים השכיחים בדף נכנסים ראשונים לרשימת המילים המועדפות. נמדד: 86.32% ← 86.52%
    # על 11 שיעורי המבחן, וכל השיעורים בהגייה אשכנזית עלו. בלי דף מזוהה — אין שינוי.
    if language == "he":
        try:
            from flask import has_request_context, request as _request
            hint_source = ""
            if has_request_context():
                upload = _request.files.get("file")
                hint_source = _request.form.get("daf_hint", "") or (upload.filename if upload else "")
            if hint_source:
                from daf_hint import hotwords_for_text
                daf_terms = hotwords_for_text(hint_source)
                if daf_terms:
                    user_hotwords = f"{daf_terms}, {user_hotwords}" if (user_hotwords or "").strip() else daf_terms
        except Exception as _daf_error:   # רמז הוא תוספת: תקלה בו לעולם לא עוצרת תמלול
            _log.warning(f"daf hint skipped: {_daf_error}")

    if user_initial_prompt:
        prompt = user_initial_prompt
    elif loshon_kodesh:
        prompt = LOSHON_KODESH_PROMPT
    elif language == "he":
        prompt = "תמלול שיחה בעברית."
    else:
        prompt = None

    # Build the hotword list, highest priority first — the token budget below keeps
    # a PREFIX, so whatever is appended last is what gets thrown away.
    #
    # MEASURED on real audio, 2026-10-23, clip 00013 of approved-ground-truth
    # (3 identical repeat runs, word error rate against human ground truth):
    #
    #     no terms ................ 55.6%
    #     8 terms, relevant ....... 33.3%   <-- best
    #     25 terms, mixed ......... 77.8%
    #     115 terms (full list) ... 100.0%
    #
    # faster-whisper does NOT do decoder biasing: it splices the hotword string
    # into the prompt context as text, so Whisper will happily transcribe the
    # terms themselves. Observed leakage with the long list: the word "הטמיו"
    # from the term list appeared in the output, and segments began repeating.
    #
    # Therefore MORE terms is actively worse. A short list of terms that really
    # occur in THIS recording helps a lot; the full generic list hurts badly.
    # The cap below is the operative guard — do not raise it without re-measuring.
    # Follow-up measurement, same clips, with the cap already in place:
    #
    #     clip     no terms   generic LK list   8 terms for THIS clip
    #     00013      55.6%        122.2%              33.3%
    #     00011     144.4%        155.6%             111.1%
    #     00018      70.0%         70.0%              70.0%
    #
    # The generic list loses to sending NOTHING at every size we tried — capping it
    # at 12 did not rescue it, because the first terms of a fixed list ("הקדוש ברוך
    # הוא", "השם יתברך", …) have nothing to do with the recording at hand. Relevance
    # is what matters, not quantity. So a Loshon Kodesh run no longer injects the
    # stock list at all; it only forwards terms the caller chose for this audio.
    sources = []
    if user_hotwords and user_hotwords.strip():
        sources.append(user_hotwords)          # terms chosen for THIS recording
    elif language == "he" and not loshon_kodesh:
        sources.append(HEBREW_DEFAULT_HOTWORDS)  # general Hebrew runs only

    if sources:
        seen = set()
        merged = []
        for source in sources:
            for w in source.split(','):
                w = w.strip()
                key = unicodedata.normalize("NFKC", w)
                key = re.sub(r"[\u05f3\u05f4\"']", "", key)
                key = re.sub(r"\s+", " ", key).strip().casefold()
                if key and key not in seen:
                    seen.add(key)
                    merged.append(w)

        # Hard cap — see the measurement table above. Past roughly a dozen terms
        # the prompt-splice starts leaking term text into the transcript and
        # triggering repetition, and accuracy falls off a cliff. User-supplied
        # terms come first in `merged`, so a caller who sends terms chosen for
        # this recording keeps them; the generic list only fills what is left.
        if len(merged) > MAX_EFFECTIVE_HOTWORDS:
            _log.info(
                "Hotwords capped at %d of %d terms (measured: longer lists reduce accuracy).",
                MAX_EFFECTIVE_HOTWORDS, len(merged))
            merged = merged[:MAX_EFFECTIVE_HOTWORDS]

        hotwords = ', '.join(merged) if merged else None
    else:
        hotwords = None

    return prompt, hotwords


def _fit_whisper_prompt_budget(model, initial_prompt, hotwords):
    """Keep combined prompt and hotwords below Whisper's decoder context limit.

    faster-whisper truncates each input independently to half the context. When
    both are present their combined prompt can still exceed the 448-position
    decoder limit. Reserve one shared half-context budget for both hints.
    """
    if not initial_prompt and not hotwords:
        return initial_prompt, hotwords

    try:
        tokenizer = model.hf_tokenizer
        max_length = int(model.max_length)
        shared_budget = max(32, max_length // 2 - 16)
        prompt_budget = min(96, shared_budget)

        def trim(value, limit):
            if not value or limit <= 0:
                return None
            token_ids = tokenizer.encode(" " + value.strip()).ids
            if len(token_ids) <= limit:
                return value
            return tokenizer.decode(token_ids[:limit]).strip()

        safe_prompt = trim(initial_prompt, prompt_budget)
        prompt_tokens = len(tokenizer.encode(" " + safe_prompt).ids) if safe_prompt else 0
        safe_hotwords = trim(hotwords, shared_budget - prompt_tokens)

        # Report what the decoder will actually receive. Silent truncation here is
        # how 115 torani terms went missing without a trace for months.
        if hotwords:
            asked = len([w for w in hotwords.split(',') if w.strip()])
            kept = len([w for w in (safe_hotwords or '').split(',') if w.strip()])
            if kept < asked:
                _log.warning(
                    "Hotword budget: %d of %d terms sent to the decoder, %d dropped "
                    "(prompt used %d/%d tokens). Shorten the prompt or send fewer terms.",
                    kept, asked, asked - kept, prompt_tokens, shared_budget)
        if initial_prompt and safe_prompt and len(safe_prompt) < len(initial_prompt):
            _log.warning("Initial prompt truncated: %d of %d characters kept.",
                         len(safe_prompt), len(initial_prompt))

        return safe_prompt, safe_hotwords
    except Exception as exc:
        # Conservative fallback for unexpected model wrappers/tokenizers.
        _log.warning("Could not tokenize Whisper hints; applying character limit: %s", exc)
        safe_prompt = initial_prompt[:240] if initial_prompt else None
        remaining = max(0, 520 - len(safe_prompt or ""))
        safe_hotwords = hotwords[:remaining] if hotwords and remaining else None
        return safe_prompt, safe_hotwords


# Concurrency control — only 1 GPU transcription at a time
import threading
_transcribe_lock = threading.Lock()
_transcribe_active: bool = False
_transcribe_active_info: dict | None = None  # metadata about active transcription

GPU_QUEUE_WAIT_SECONDS = 600       # עבודה שמחכה בתור לכרטיס המסך — עד עשר דקות, כמו בתמלול הזורם


def _gpu_job_acquire(label: str, timeout: float = GPU_QUEUE_WAIT_SECONDS) -> bool:
    """תור אחד לכל עבודה על כרטיס המסך: תמלול, זיהוי דוברים, יישור, השוואה, חימום (06.12.2026).

    לפני כן רק התמלול הזורם עמד בתור, ושאר העבודות רצו במקביל לו: הזיכרון של הכרטיס נגמר
    והשרת נפל, והשומר (שבודק רק את המנעול הזה) חשב שהשרת פנוי והרג אותו באמצע עבודה
    (מפת הכשלים, ממצא 9).
    """
    global _transcribe_active, _transcribe_active_info
    if not _transcribe_lock.acquire(timeout=timeout):
        return False
    _transcribe_active = True
    _transcribe_active_info = {"request_id": label, "filename": label, "started": time.time()}
    return True


def _gpu_job_release() -> None:
    global _transcribe_active, _transcribe_active_info
    _transcribe_active = False
    _transcribe_active_info = None
    _transcribe_lock.release()


def _gpu_busy_response():
    return jsonify({"error": "השרת עסוק בעבודה אחרת על כרטיס המסך. נסה שוב בעוד כמה דקות.",
                    "busy": True}), 503


def gpu_exclusive(label: str, timeout: float = GPU_QUEUE_WAIT_SECONDS):
    """מעטפת לכתובת רגילה (לא זורמת): מחכה לתור, מריצה, ומשחררת גם בתקלה."""
    import functools

    def decorate(view):
        @functools.wraps(view)
        def wrapper(*args, **kwargs):
            wait = timeout
            try:      # בקשה קצרה (הכתבה) יכולה לבקש לא לחכות בתור מאחורי שיעור ארוך
                wait = min(timeout, max(0.0, float(request.form.get("queue_wait", timeout))))
            except (TypeError, ValueError):
                pass
            if not _gpu_job_acquire(label, wait):
                return _gpu_busy_response()
            try:
                return view(*args, **kwargs)
            finally:
                _gpu_job_release()
        return wrapper
    return decorate


def gpu_exclusive_stream(events, label: str, timeout: float = GPU_QUEUE_WAIT_SECONDS):
    """מעטפת לתשובה זורמת: התור נתפס כשהזרימה מתחילה, ומשתחרר כשהיא נגמרת או נסגרת באמצע."""
    close = getattr(events, "close", lambda: None)
    if not _gpu_job_acquire(label, timeout):
        close()
        busy = {"type": "error", "error": "השרת עסוק בעבודה אחרת על כרטיס המסך. נסה שוב בעוד כמה דקות.", "busy": True}
        yield "data: " + json.dumps(busy, ensure_ascii=False) + chr(10) + chr(10)
        return
    try:
        yield from events
    finally:
        try:
            close()
        finally:
            _gpu_job_release()

# Settings
MAX_UPLOAD_SIZE_MB = 500  # reject files larger than this
WAITRESS_CHANNEL_TIMEOUT = 1800  # 30 minutes — enough for very long audio
WAITRESS_RECV_BYTES = 131072  # 128 KB receive buffer

# ════════════════════════════════════════════════════════════════════
#  SHA-256 RESPONSE CACHE — skip GPU work for repeated files
# ════════════════════════════════════════════════════════════════════
_result_cache: dict[str, dict] = {}      # sha256 → result JSON
_result_cache_ts: dict[str, float] = {}  # sha256 → insertion time
RESULT_CACHE_MAX = 100                   # max entries
RESULT_CACHE_TTL = 24 * 3600            # 24 hours

def _file_sha256(path: str) -> str:
    """Compute SHA-256 hex digest for a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(131072), b""):
            h.update(chunk)
    return h.hexdigest()

def _cache_get(sha: str) -> dict | None:
    """Return cached result if it exists and hasn't expired."""
    if sha in _result_cache:
        if time.time() - _result_cache_ts.get(sha, 0) < RESULT_CACHE_TTL:
            return _result_cache[sha]
        # Expired
        _result_cache.pop(sha, None)
        _result_cache_ts.pop(sha, None)
    return None

def _cache_put(sha: str, result: dict):
    """Store result in cache, evicting oldest if full."""
    if len(_result_cache) >= RESULT_CACHE_MAX:
        oldest = min(_result_cache_ts, key=_result_cache_ts.get)
        _result_cache.pop(oldest, None)
        _result_cache_ts.pop(oldest, None)
    _result_cache[sha] = result
    _result_cache_ts[sha] = time.time()

# ════════════════════════════════════════════════════════════════════
#  AUDIO NORMALIZATION — FFmpeg loudnorm for consistent quality
# ════════════════════════════════════════════════════════════════════
_ffmpeg_available: bool | None = None

def _check_ffmpeg() -> bool:
    global _ffmpeg_available
    if _ffmpeg_available is not None:
        return _ffmpeg_available
    import subprocess
    # בלי צינורות פלט, ובלי לחכות לתהליך אחרי שנגמר הזמן (10.12.2026): התוכנה נתקעה במחשב בתהליך שאי אפשר לעצור,
    # ו-subprocess.run חיכה לו לנצח אחרי הזמן הקצוב — כל בקשות השרת נתקעו אחרי בדיקת המצב הראשונה
    try:
        proc = subprocess.Popen(["ffmpeg", "-nostdin", "-version"], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (FileNotFoundError, OSError):
        _ffmpeg_available = False
        return False
    try:
        proc.wait(timeout=5)
        _ffmpeg_available = proc.returncode == 0
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except OSError:
            pass
        _ffmpeg_available = False
    return _ffmpeg_available

def _estimate_dynamic_range(input_path: str) -> float:
    """Estimate audio dynamic range (peak_dB − rms_dB).

    Higher = cleaner audio.  Typical values:
      Clean speech         → 18–30 dB
      Light noise  -24dB   → 14–20 dB
      Medium noise -18dB   → 10–16 dB
      Heavy noise  -12dB   →  5–13 dB

    Fast path  : reads s16 WAV directly in Python — ~0 ms overhead.
    Slow path  : FFmpeg volumedetect on first 10 s for non-WAV inputs — < 0.5 s.
    Returns 25.0 on any error (safe default → keep afftdn enabled).
    """
    import wave, array, math

    # ── Fast path: PCM s16 WAV ────────────────────────────────────────
    try:
        with wave.open(input_path, 'rb') as wf:
            if wf.getsampwidth() == 2:  # s16le
                sr = wf.getframerate()
                n = min(wf.getnframes(), sr * 30)   # up to 30 s of samples
                raw = wf.readframes(n)
                samples = array.array('h', raw)
                if len(samples) >= 100:
                    rms = math.sqrt(sum(s * s for s in samples) / len(samples))
                    peak = max(abs(s) for s in samples)
                    if rms >= 10 and peak >= 10:
                        return 20 * math.log10(peak / rms)
    except Exception:
        pass

    # ── Slow path: FFmpeg volumedetect on first 10 s (non-WAV inputs) ─
    import subprocess, re
    try:
        result = subprocess.run(
            ["ffmpeg", "-t", "10", "-i", input_path,
             "-af", "volumedetect", "-f", "null", "-"],
            capture_output=True, text=True, timeout=15,
        )
        mean_m = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", result.stderr)
        max_m  = re.search(r"max_volume:\s*([-\d.]+)\s*dB", result.stderr)
        if mean_m and max_m:
            return float(max_m.group(1)) - float(mean_m.group(1))
    except Exception:
        pass

    return 25.0  # safe default → keep afftdn


# Dynamic range threshold below which afftdn is skipped.
# Calibrated on benchmark data:
#   clean -4.5dBFS peak → dyn_range ~16 dB  → afftdn safe
#   -24dB noise         → dyn_range ~16 dB  → afftdn safe
#   -18dB noise         → dyn_range ~15 dB  → afftdn safe (WER improves)
#   -12dB noise         → dyn_range ~13 dB  → afftdn HARMFUL (WER 7→72%)
# Threshold 14 dB sits cleanly between the last two cases.
_AFFTDN_MIN_DYNAMIC_RANGE_DB = 14.0


# נרמול דינמי (08.12.2026): מרים כל קטע לפי עוצמתו שלו, ולא את כל ההקלטה במקדם אחד.
# נמדד בענן על הקלטה ארוכה של 60 משפטים בעוצמות שונות (FLEURS, במנות): בלי נרמול 54.2%,
# עם loudnorm הקיים 54.1%, עם הנרמול הדינמי 78.9% — ומשפטים שלמים שנעלמו (368 מילים)
# חזרו, בלי עלייה במילים מיותרות (25 ← 29). מופעל רק במפורש: normalize=dynamic.
DYNAMIC_NORMALIZE_CHAIN = "dynaudnorm=f=150:g=15:p=0.9:m=100"
LOUDNORM_CHAIN = "highpass=f=80,lowpass=f=8000,loudnorm=I=-16:TP=-1.5:LRA=11"


def _normalize_mode(raw) -> str | None:
    """ערך השדה normalize בבקשה: "1" ← loudnorm (כמו תמיד), "dynamic" ← נרמול דינמי, אחר ← כלום."""
    value = str(raw or "").strip().lower()
    if value in ("1", "true", "yes", "loudnorm"):
        return "loudnorm"
    if value == "dynamic":
        return "dynamic"
    return None


def _normalize_audio(input_path: str, mode: str = "loudnorm") -> str:
    """Pre-process audio for best Whisper accuracy:
      1. Highpass 80Hz  — removes low-frequency rumble (HVAC, traffic)
      2. Lowpass 8kHz   — removes high-freq noise above speech range
      3. loudnorm       — EBU R128 loudness normalization
      4. 16kHz mono     — exactly what Whisper expects (skips internal ffmpeg pass)

    Denoising is intentionally not part of baseline normalization. FFmpeg's
    afftdn can classify clean, quiet speech as noise and silently remove whole
    phrases. Explicit AI denoise remains available through the ai_denoise flag.
    Always outputs .wav (PCM s16le) — avoids container confusion from any input format.
    Returns path to processed .wav file (or original if FFmpeg unavailable)."""
    if not _check_ffmpeg():
        return input_path
    import subprocess
    af_chain = DYNAMIC_NORMALIZE_CHAIN if mode == "dynamic" else LOUDNORM_CHAIN

    # Always output as .wav — Whisper reads it natively with no extra decode step
    output_path = input_path + "_norm.wav"
    try:
        result = subprocess.run(
            ["ffmpeg", "-y", "-i", input_path,
             "-af", af_chain,
             "-ar", "16000", "-ac", "1",
             "-acodec", "pcm_s16le",
             output_path],
            capture_output=True, timeout=120,
        )
        if result.returncode == 0 and os.path.exists(output_path):
            return output_path
        _log.warning(f"Audio normalization ffmpeg exit {result.returncode}: {result.stderr.decode(errors='replace')[:200]}")
    except (subprocess.TimeoutExpired, Exception) as e:
        _log.warning(f"Audio normalization failed: {e}")
    return input_path

# ════════════════════════════════════════════════════════════════════
#  PERFORMANCE METRICS — per-model latency percentiles
# ════════════════════════════════════════════════════════════════════
_perf_metrics: dict[str, list[float]] = {}  # model_id → list of RTFs
PERF_METRICS_MAX_SAMPLES = 200

def _record_metric(model_id: str, rtf: float):
    """Record a real-time-factor measurement for a model."""
    if model_id not in _perf_metrics:
        _perf_metrics[model_id] = []
    samples = _perf_metrics[model_id]
    samples.append(rtf)
    if len(samples) > PERF_METRICS_MAX_SAMPLES:
        _perf_metrics[model_id] = samples[-PERF_METRICS_MAX_SAMPLES:]

def _compute_percentiles(samples: list[float]) -> dict:
    """Compute p50, p90, p95, p99 from a list of values."""
    if not samples:
        return {}
    s = sorted(samples)
    n = len(s)
    return {
        "count": n,
        "p50": round(s[int(n * 0.5)], 4),
        "p90": round(s[int(n * 0.9)], 4),
        "p95": round(s[min(int(n * 0.95), n - 1)], 4),
        "p99": round(s[min(int(n * 0.99), n - 1)], 4),
        "min": round(s[0], 4),
        "max": round(s[-1], 4),
        "avg": round(sum(s) / n, 4),
    }

# GPU memory cache for fast health checks
_gpu_mem_cache: dict | None = None
_gpu_mem_cache_time: float = 0.0

def _get_gpu_mem() -> dict | None:
    """Get GPU memory usage in MB. Cached for 2s to keep /health fast."""
    global _gpu_mem_cache, _gpu_mem_cache_time
    now = time.time()
    if _gpu_mem_cache is not None and (now - _gpu_mem_cache_time) < 2.0:
        return _gpu_mem_cache
    result = None
    try:
        if _has_torch and torch.cuda.is_available():
            allocated = torch.cuda.memory_allocated(0) / 1024 / 1024
            reserved = torch.cuda.memory_reserved(0) / 1024 / 1024
            total = torch.cuda.get_device_properties(0).total_mem / 1024 / 1024
            result = {
                "allocated_mb": round(allocated, 1),
                "reserved_mb": round(reserved, 1),
                "total_mb": round(total, 1),
                "free_mb": round(total - reserved, 1),
                "utilization_pct": round(reserved / total * 100, 1) if total > 0 else 0,
            }
    except Exception:
        pass
    if result is None:
        try:
            import subprocess
            r = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.total,memory.used,memory.free", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5
            )
            if r.returncode == 0:
                parts = r.stdout.strip().split(",")
                total, used, free = float(parts[0]), float(parts[1]), float(parts[2])
                result = {
                    "allocated_mb": round(used, 1),
                    "reserved_mb": round(used, 1),
                    "total_mb": round(total, 1),
                    "free_mb": round(free, 1),
                    "utilization_pct": round(used / total * 100, 1) if total > 0 else 0,
                }
        except Exception:
            pass
    _gpu_mem_cache = result
    _gpu_mem_cache_time = now
    return result

def _get_system_mem() -> dict:
    """Get system RAM usage."""
    try:
        import psutil
        vm = psutil.virtual_memory()
        return {
            "total_gb": round(vm.total / 1024**3, 1),
            "used_gb": round(vm.used / 1024**3, 1),
            "free_gb": round(vm.available / 1024**3, 1),
            "percent": vm.percent,
        }
    except ImportError:
        pass
    # Fallback for Windows
    try:
        import ctypes
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(stat)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
        return {
            "total_gb": round(stat.ullTotalPhys / 1024**3, 1),
            "used_gb": round((stat.ullTotalPhys - stat.ullAvailPhys) / 1024**3, 1),
            "free_gb": round(stat.ullAvailPhys / 1024**3, 1),
            "percent": stat.dwMemoryLoad,
        }
    except Exception:
        return {"error": "unavailable"}

def _cleanup_gpu_memory():
    """Force garbage collection and clear CUDA cache to free VRAM."""
    import gc
    gc.collect()
    if _has_torch and torch.cuda.is_available():
        torch.cuda.empty_cache()
        _log.debug("GPU memory cleaned up (gc + empty_cache)")


def _unload_ollama_models() -> int:
    """Ask Ollama to unload all loaded models (free VRAM). Returns count unloaded."""
    try:
        import urllib.request, urllib.error
        ollama_url = os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
        if not ollama_url.startswith("http"):
            ollama_url = "http://" + ollama_url
        # List currently loaded models
        try:
            with urllib.request.urlopen(f"{ollama_url}/api/ps", timeout=2) as resp:
                data = json.loads(resp.read().decode("utf-8") or "{}")
        except Exception:
            return 0
        loaded = data.get("models") or []
        if not loaded:
            return 0
        unloaded = 0
        for m in loaded:
            name = m.get("name") or m.get("model")
            if not name:
                continue
            try:
                req = urllib.request.Request(
                    f"{ollama_url}/api/generate",
                    data=json.dumps({"model": name, "keep_alive": 0, "prompt": ""}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as r:
                    r.read()
                unloaded += 1
                _log.info(f"Unloaded Ollama model to free VRAM: {name}")
            except Exception as e:
                _log.debug(f"Failed to unload Ollama model {name}: {e}")
        return unloaded
    except Exception as e:
        _log.debug(f"Ollama unload skipped: {e}")
        return 0


def _evict_all_whisper_models():
    """Evict every cached Whisper model to free VRAM."""
    global _current_model_id
    keys = list(_model_cache.keys())
    for k in keys:
        try:
            del _model_cache[k]
        except KeyError:
            pass
        _model_last_used.pop(k, None)
    _current_model_id = None
    if keys:
        _log.info(f"Evicted {len(keys)} cached Whisper model(s) to free VRAM")

def _log_memory_state(label: str):
    """Log current GPU + system memory state."""
    gpu = _get_gpu_mem()
    sys_mem = _get_system_mem()
    gpu_str = f"GPU: {gpu['allocated_mb']:.0f}/{gpu['total_mb']:.0f} MB ({gpu['utilization_pct']:.0f}%)" if gpu else "GPU: N/A"
    ram_str = f"RAM: {sys_mem.get('used_gb', '?')}/{sys_mem.get('total_gb', '?')} GB ({sys_mem.get('percent', '?')}%)"
    _log.info(f"[MEM {label}] {gpu_str} | {ram_str}")

# Global model cache
_model_cache: dict[str, faster_whisper.WhisperModel] = {}
_model_last_used: dict[str, float] = {}  # cache_key → last access timestamp
_current_model_id: str | None = None
# כמה זמן מנוע תמלול נשאר בזיכרון הכרטיס בלי שימוש.
#
# עשר דקות ולא יותר: המנוע תופס כשלושה ג'יגה-בייט בכרטיס המסך,
# וכל עוד הוא שם שום תוכנית אחרת לא יכולה להשתמש בהם. טעינה
# מחדש עולה כשלוש-עשרה שניות — מחיר שמשלמים פעם אחת כשחוזרים
# לעבוד, מול כרטיס תפוס כל הלילה.
#
# הזמן מתאפס בכל התחלת תמלול, ולכן קובץ ארוך אינו בסכנה שהמנוע
# יישלף מתחתיו באמצע. התמלול גם מהיר בהרבה מזמן אמת — נמדד:
# 644 שניות של שמע ב-20 שניות עבודה.
MODEL_TTL_SECONDS = 10 * 60

# מנוע ההקראה מוחזק בנפרד ממודלי התמלול, והמתנה ארוכה יותר.
# הסיבה: טעינתו עולה כשבעים שניות, מול שניות בודדות למודל
# תמלול. שחרור מוקדם מדי היה הופך כל הקראה שנייה להמתנה
# ארוכה — וזה גרוע יותר מלהחזיק את הזיכרון.
TTS_TTL_SECONDS = 60 * 60  # שעה
_flash_attention_disabled = False  # Set True after runtime flash-attention error

# Whether flash attention works is a property of the GPU, not of the run — but it
# can only be discovered by attempting inference and failing. Remembering the
# answer across restarts saves a doomed transcription attempt plus a full model
# reload on every cold start of a machine whose card does not support it.
_FLASH_STATE_PATH = Path(__file__).parent / "flash_attention_state.json"


def _flash_state_key() -> str:
    """Identify the card, so the remembered answer does not follow a GPU swap."""
    try:
        if _has_torch and torch.cuda.is_available():
            return torch.cuda.get_device_name(0)
    except Exception:
        pass
    return "unknown"


def _load_flash_state() -> None:
    """Restore a previously discovered flash-attention failure for this GPU."""
    global _flash_attention_disabled
    try:
        if not _FLASH_STATE_PATH.exists():
            return
        data = json.loads(_FLASH_STATE_PATH.read_text(encoding="utf-8"))
        if data.get("gpu") == _flash_state_key() and data.get("disabled") is True:
            _flash_attention_disabled = True
            _log.info(
                f"Flash attention known unsupported on {data.get('gpu')} from a "
                "previous run — skipping the attempt"
            )
    except Exception as exc:
        _log.warning(f"Could not read flash-attention state: {exc}")


def _persist_flash_state() -> None:
    try:
        _FLASH_STATE_PATH.write_text(
            json.dumps({"gpu": _flash_state_key(), "disabled": True}),
            encoding="utf-8",
        )
    except Exception as exc:
        _log.warning(f"Could not persist flash-attention state: {exc}")

# Background model loading state
_model_loading_lock = threading.Lock()
_model_loading: bool = False       # True while a model is being loaded in background
_model_loading_id: str | None = None  # model being loaded
_model_loading_progress: str = ''   # current loading phase description
_model_loading_cancel_requested: bool = False

# Device + GPU name cache
_cached_device: str | None = None
_cached_gpu_name: str | None = None

# Staged audio files — pre-uploaded while model loads in parallel
import uuid
_staged_files: dict[str, dict] = {}  # stage_id → { path, filename, timestamp }
STAGE_TTL_SECONDS = 5 * 60  # 5 minutes — auto-cleanup staged files

# Reusable audio sessions keep the source on local disk while the editor is open.
# They intentionally do not retain decoded audio or tensors in VRAM.
_audio_sessions: dict[str, dict] = {}
_audio_sessions_lock = threading.Lock()
AUDIO_SESSION_TTL_SECONDS = 2 * 60 * 60


def _probe_audio_duration(path: str) -> float:
    import subprocess
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path],
            capture_output=True, text=True, timeout=30,
        )
        return max(0.0, float(probe.stdout.strip())) if probe.returncode == 0 else 0.0
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0.0


def _delete_audio_session(session_id: str) -> bool:
    with _audio_sessions_lock:
        info = _audio_sessions.get(session_id)
        if not info or info.get("in_use", 0) > 0:
            if info:
                info["delete_pending"] = True
            return False
        info = _audio_sessions.pop(session_id, None)
    if info:
        try:
            os.unlink(info["path"])
        except OSError:
            pass
        return True
    return False


def _release_audio_session_use(session_id: str | None) -> None:
    if not session_id:
        return
    delete_after = False
    with _audio_sessions_lock:
        info = _audio_sessions.get(session_id)
        if info:
            info["in_use"] = max(0, info.get("in_use", 1) - 1)
            info["last_access"] = time.time()
            delete_after = info["in_use"] == 0 and bool(info.get("delete_pending"))
    if delete_after:
        _delete_audio_session(session_id)

# Model registry - maps friendly names to HuggingFace model IDs
MODEL_REGISTRY = {
    # Standard Whisper models
    "tiny": "tiny",
    "base": "base",
    "small": "small",
    "medium": "medium",
    "large-v2": "large-v2",
    "large-v3": "large-v3",
    "large-v3-turbo": "large-v3-turbo",
    # Distil-Whisper: faster, smaller, ~99% accuracy of large-v3
    "distil-large-v3": "deepdml/faster-whisper-large-v3-turbo-ct2",
    "distil-medium.en": "Systran/faster-distil-whisper-medium.en",
    "distil-small.en": "Systran/faster-distil-whisper-small.en",
    # ── Hebrew. Keep this list in step with server/config.py.
    #    Measured 24.10.2026 on 112 words of verified external Hebrew, and across
    #    three difficulty tiers. Correct words, higher is better:
    #
    #      whisper-large-v3-ct2 ......... 102/112 plain · 19/28 lecture · 6/35 LK
    #      whisper-large-v3-turbo-ct2 ....  99/112 plain · 16/28 lecture · 4/35 LK
    #      faster-whisper-v2-d4 .......... removed — 90/112, worst and oldest
    #      kabbalah fine-tune ............ removed — 92/112, lost on LK as well
    "ivrit-ai/whisper-large-v3-turbo-ct2": "ivrit-ai/whisper-large-v3-turbo-ct2",
    "ivrit-ai/whisper-large-v3-ct2": "ivrit-ai/whisper-large-v3-ct2",
    # ── פורטל הדף היומי, המנוע הגדול (08.12.2026, לבקשת המשתמש): כאפשרות לשיעורי גמרא, לא ברירת מחדל.
    #    נמדד 07–08.12: 11 השיעורים 91.79% והמבחן הגדול 91.05% (מעל 87.38%/86.11% שלנו — אבל אלה מהמאגר
    #    שהוא אומן עליו, בסיכון לחפיפה); זילברמן 86.83% (כמו שלנו); עברית רגילה מתחת לשיא. נעול באתר המודלים
    #    מאחורי אישור תנאים (המשתמש אישר); נמצא במחסן המודלים במחשב. ההכרעה: מבחן הגמרא הנקי (שיעורים מהשבוע).
    "portal-daf-yomi/whisper-large-v3-ct2": "portal-daf-yomi/whisper-large-v3-ct2",
    # ── yeshivish-ct2 removed 24.10.2026 after measurement. It was a local
    #    conversion of a Torah-lecture fine-tune, and the hypothesis was that
    #    lecture-domain tuning would beat the general model on lecture audio.
    #    Measured on the same 336-word benchmark: 251/336 against the
    #    baseline's 273/336 — a significant regression, not noise.
    #    The weights were 1.5 GB and are deleted. Do not restore without a
    #    fresh measurement.
    # ── Yiddish models removed 24.10.2026 after measurement. The hypothesis was
    #    that they would help Ashkenazi-pronunciation Hebrew, since Yiddish is
    #    phonetically close and keeps Hebrew-origin words in traditional spelling.
    #    Measured, correct words against human ground truth:
    #
    #      clip      Hebrew full   Yiddish/he    Yiddish/yi
    #      00019     6/35 (17%)    1/35 ( 3%)    3/35 ( 9%)
    #      00013     5/9  (56%)    1/9  (11%)    1/9  (11%)
    #
    #    The model substitutes Yiddish words for Hebrew ones and falls into
    #    repetition loops. Three to five times worse than the baseline in both
    #    language settings. Do not restore without a fresh measurement.
}

# The full model measures best on every tier (see the table above). It needs
# ~5.9 GB against ~2.1 GB for turbo, which fits this machine's 7.93 GB when
# nothing else holds GPU memory. Override with --model on the command line.
DEFAULT_MODEL = "ivrit-ai/whisper-large-v3-ct2"
DEFAULT_PYANNOTE_MODEL = "pyannote/speaker-diarization-community-1"


# ברירות המחדל של כתובת התמלול הרגילה (לא הזורמת): פענוח ישיר, רוחב חיפוש 3, בלי הקשר מהקטע
# הקודם, וגלאי הדיבור הרגיל — בדיוק מה שהכתובת עשתה לפני שעברה לבונה ההגדרות המשותף.
TRANSCRIBE_ROUTE_DEFAULTS = {"fast_mode": False, "no_condition_prev": True, "vad_aggressive": False, "beam_size": 3}


def _default_model_for(language: str = "he") -> str:
    """Return the best default model, preferring ivrit-ai for Hebrew."""
    if language == "he":
        return "ivrit-ai/whisper-large-v3-turbo-ct2"
    return "large-v3-turbo"


def _request_default_model(language: str = "he") -> str:
    """ברירת המחדל האחת לבקשה שלא ציינה מנוע (06.12.2026, מפת הכשלים ממצא 14).

    בעבר: "המנוע שנטען אחרון", ואם אין — מנוע אחר בכל כתובת. כך אותה בקשה החזירה
    טקסט שונה לפי מה שרץ לפניה. עכשיו: בעברית — המנוע המומלץ במחשב הזה (זה שהאתר בוחר),
    ואם אין כזה — המנוע המהיר של ivrit-ai. בשפה אחרת — המנוע הרב-לשוני.
    """
    if (language or "he") in ("he", "auto"):
        try:
            from training_routes import recommended_trained_model  # type: ignore
            recommended = recommended_trained_model()
            if recommended:
                return recommended
        except Exception:
            pass
    return _default_model_for(language or "he")


def get_device() -> str:
    """Detect best available device using CTranslate2 (cached)."""
    global _cached_device
    if _cached_device is not None:
        return _cached_device
    try:
        import ctranslate2
        cuda_types = ctranslate2.get_supported_compute_types("cuda")
        if cuda_types and len(cuda_types) > 0:
            _cached_device = "cuda"
            gpu_name = get_gpu_name() or "GPU (CUDA)"
            print(f"  GPU: {gpu_name} (CUDA via CTranslate2)")
            return "cuda"
    except Exception as e:
        print(f"  CUDA detection failed: {e}")
    print("  GPU: Not available, using CPU")
    _cached_device = "cpu"
    return "cpu"


def get_gpu_name():
    """Get GPU name for display (cached)."""
    global _cached_gpu_name
    if _cached_gpu_name is not None:
        return _cached_gpu_name
    if _has_torch:
        try:
            if torch.cuda.is_available():
                _cached_gpu_name = torch.cuda.get_device_name(0)
                return _cached_gpu_name
        except Exception:
            pass
    try:
        import subprocess
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            _cached_gpu_name = result.stdout.strip()
            return _cached_gpu_name
    except Exception:
        pass
    return None


CONVERT_ROOT = Path.home() / ".cache" / "whisper-models-ct2"


def convert_hf_to_ct2(model_id: str) -> str:
    """Convert a HuggingFace Whisper model to CTranslate2 format."""
    output_dir = CONVERT_ROOT / model_id.replace("/", "--")
    marker = output_dir / "model.bin"

    if marker.exists():
        print(f"  Using cached CT2 conversion: {output_dir}")
        return str(output_dir)

    print(f"  Converting HuggingFace model to CTranslate2: {model_id}...")
    output_dir.mkdir(parents=True, exist_ok=True)

    import ctranslate2
    from transformers import WhisperForConditionalGeneration, WhisperProcessor

    print(f"    Downloading from HuggingFace: {model_id}...")
    processor = WhisperProcessor.from_pretrained(model_id)
    processor.save_pretrained(str(output_dir))

    hf_model = WhisperForConditionalGeneration.from_pretrained(model_id)

    print(f"    Converting to CTranslate2 format...")
    converter = ctranslate2.converters.TransformersConverter(
        model_name_or_path=model_id,
    )
    converter.convert(
        output_dir=str(output_dir),
        quantization="float16",
        force=True,
    )

    del hf_model
    print(f"    Conversion complete: {output_dir}")
    return str(output_dir)


# Models that need HF→CT2 conversion (not available as pre-converted on HF Hub)
MODELS_NEEDING_CONVERSION = {
    "ivrit-ai/whisper-large-v3-turbo",
}


# ════════════════════════════════════════════════════════════════════
#  TRANSCRIPTION PRESETS
# ════════════════════════════════════════════════════════════════════
TRANSCRIPTION_PRESETS = {
    "fast": {
        "label": "מהיר",
        "label_en": "Fast",
        "description": "מהירות מקסימלית — עיבוד מקבילי, beam=1, דילוג שקט אגרסיבי",
        "fast_mode": True,
        "beam_size": 1,
        "batch_size": 24,
        "condition_on_previous_text": False,
        "vad_aggressive": True,
        "compute_type": "int8_float16",
    },
    "balanced": {
        "label": "מאוזן",
        "label_en": "Balanced",
        "description": "איזון טוב בין מהירות לדיוק — ברירת מחדל מומלצת",
        "fast_mode": True,
        "beam_size": 3,         # was 1 — beam=3 improves Hebrew WER significantly
        "batch_size": 16,
        "condition_on_previous_text": True,  # was False — context between segments helps Hebrew
        "vad_aggressive": False,
        "compute_type": "int8_float16",
    },
    "accurate": {
        "label": "מדויק",
        "label_en": "Accurate",
        "description": "דיוק מקסימלי — עיבוד סדרתי, beam=5, הקשר טקסט מלא",
        "fast_mode": False,
        "beam_size": 5,
        "batch_size": 8,
        "condition_on_previous_text": True,
        "vad_aggressive": False,
        "compute_type": "float16",
    },
}
DEFAULT_PRESET = "balanced"


def auto_batch_size() -> int:
    """Auto-detect optimal batch size based on GPU VRAM.
    Conservative on small GPUs (≤10GB) to leave headroom for Ollama / browser.
    Falls back to 8 if VRAM cannot be determined.
    """
    gpu = _get_gpu_mem()
    if gpu and gpu.get("free_mb"):
        free_mb = int(gpu["free_mb"])
        total_mb = int(gpu.get("total_mb") or 0)
        # 8GB-class GPUs (RTX 3050/4050/5050 Laptop): cap batch at 8
        if total_mb and total_mb <= 10240:
            return min(8, max(2, free_mb // 768))
        return min(24, max(4, free_mb // 512))
    return 8


def _model_weights_bytes(model_id: str) -> int | None:
    """גודל קובץ המשקולות של מנוע שכבר נמצא במחשב. None אם אינו ידוע — אז לא מעריכים."""
    try:
        folder = model_id if os.path.isdir(model_id) else faster_whisper.utils.download_model(model_id, local_files_only=True)
        return os.path.getsize(os.path.join(folder, "model.bin"))
    except Exception:
        return None


_engine_load_lock = threading.RLock()


def load_model(model_id: str, compute_type_override: str | None = None) -> faster_whisper.WhisperModel:
    """Load or retrieve cached Whisper model.
    compute_type_override: 'float16', 'int8_float16', 'int8', or None (auto)
    """
    # טעינה יכולה להימשך דקות כשהדיסק או כרטיס המסך עמוסים. הסימון נכנס לאות החיים
    # של השרת, כדי שהשומר האוטומטי לא יחשוב שהשרת תקוע ויהרוג אותו באמצע.
    import activity_marker
    # טעינה אחת בכל פעם. ב-02.12.2026 שתי טעינות רצו יחד והאטו זו את זו (356 ו-173 שניות).
    # מי שממתין מקבל את המנוע שכבר נטען, במקום לטעון עותק שני.
    with activity_marker.loading(model_id), _engine_load_lock:
        return _load_model_now(model_id, compute_type_override)


def _load_model_now(model_id: str, compute_type_override: str | None = None) -> faster_whisper.WhisperModel:
    global _current_model_id, _flash_attention_disabled

    device = get_device()
    # לא מחזיקים שני עותקים של אותו מנוע בכרטיס המסך (ראה model_cache_policy.py):
    # עותק קיים משמש שוב, ועותק בדיוק-חישוב אחר מפונה לפני שטוענים חדש.
    default_compute_type = "int8_float16" if device == "cuda" else "int8"
    # מנוע אחר נשאר בכרטיס רק אם יש מקום לשניהם: בלי זה, מעבר ממנוע למנוע בכרטיס
    # של 8 גיגה גלש לזיכרון הרגיל של המחשב, וטעינה של 9 שניות ארכה 751.
    free_mb = needed_mb = None
    if device == "cuda" and _model_cache:
        free_mb = _free_gpu_mb()
        needed_mb = estimate_vram_mb(_model_weights_bytes(model_id), compute_type_override or default_compute_type)
    plan = plan_model_load(
        list(_model_cache.keys()), model_id, compute_type_override,
        default_compute_type, _model_last_used,
        free_mb=int(free_mb) if free_mb is not None else None, needed_mb=needed_mb,
    )
    compute_type = plan.compute_type
    cache_key = plan.key

    if plan.action == "reuse" and cache_key in _model_cache:
        _current_model_id = model_id
        _model_last_used[cache_key] = time.time()
        return _model_cache[cache_key]

    if plan.evict:
        for stale_key in plan.evict:
            _model_cache.pop(stale_key, None)
            _model_last_used.pop(stale_key, None)
        _cleanup_gpu_memory()
        _log.info(f"Made room for {model_id} ({compute_type}): evicted {', '.join(plan.evict)} "
                  f"(free before: {free_mb if free_mb is None else int(free_mb)} MB, needed: {needed_mb} MB)")

    # Check if this model needs conversion from HuggingFace format
    actual_path = model_id
    if model_id in MODELS_NEEDING_CONVERSION:
        actual_path = convert_hf_to_ct2(model_id)

    # Resolve an explicitly selected fine-tuned model without overriding other requests.
    try:
        from training_routes import resolve_trained_model  # type: ignore
        _ft = resolve_trained_model(model_id)
        if _ft:
            print(f"  Using explicitly selected fine-tuned model: {_ft}")
            actual_path = _ft
    except Exception:
        pass

    print(f"\n  Loading model: {model_id} ({device}/{compute_type})...")
    start = time.time()

    def _load(dev, ct):
        # Flash Attention 2: ~50% faster on CUDA (CTranslate2 4.x+), zero quality loss
        use_flash = False
        if dev == "cuda" and not _flash_attention_disabled:
            try:
                import ctranslate2
                major = int(ctranslate2.__version__.split('.')[0])
                use_flash = major >= 4
            except Exception:
                pass
        if use_flash:
            print(f"  ⚡ Flash Attention enabled (CTranslate2 {ctranslate2.__version__})")
        elif _flash_attention_disabled and dev == "cuda":
            print(f"  ℹ️ Flash Attention disabled (previously failed at runtime)")
        return faster_whisper.WhisperModel(
            actual_path,
            device=dev,
            compute_type=ct,
            flash_attention=use_flash,
        )

    try:
        model = _load(device, compute_type)
    except Exception as e:
        err_str = str(e).lower()
        # Retry without Flash Attention if not supported by this GPU/driver
        if "flash attention" in err_str or "flashattention" in err_str:
            _flash_attention_disabled = True
            print(f"  Flash Attention not supported ({e}), disabling globally and retrying...")
            def _load_no_flash(dev, ct):
                return faster_whisper.WhisperModel(
                    actual_path,
                    device=dev,
                    compute_type=ct,
                            flash_attention=False,
                )
            model = _load_no_flash(device, compute_type)
        # Fall back to CPU when CUDA runtime libraries are missing (e.g. cublas64_12.dll)
        elif device == "cuda" and (
            "cublas" in err_str or "cudnn" in err_str or "cufft" in err_str
            or "cannot be loaded" in err_str or "not found" in err_str
        ):
            print(f"  CUDA library missing ({e}), falling back to CPU...")
            device = "cpu"
            compute_type = "int8"
            # בלי זה המנוע שרץ על המעבד נשמר תחת המפתח של כרטיס המסך, ובקשה הבאה חשבה שהוא
            # טעון בכרטיס בדיוק המבוקש (נמצא בכתיבת הבדיקות לשרשרת הגיבוי, 06.12.2026)
            cache_key = f"{model_id}::{compute_type}"
            model = _load(device, compute_type)
        # GPU OOM — free VRAM (Ollama + cached models) and retry with lighter precision, then CPU
        elif device == "cuda" and "out of memory" in err_str:
            print(f"  ⚠️ GPU OOM while loading {model_id} — freeing VRAM and retrying...")
            _evict_all_whisper_models()
            freed = _unload_ollama_models()
            _cleanup_gpu_memory()
            if freed:
                print(f"  Unloaded {freed} Ollama model(s) to reclaim VRAM")
            try:
                model = _load(device, compute_type)
            except Exception as e2:
                if "out of memory" not in str(e2).lower():
                    raise
                # Try lighter quantization
                if compute_type != "int8":
                    print(f"  ⚠️ Still OOM — retrying with compute_type=int8 (lighter)...")
                    compute_type = "int8"
                    cache_key = f"{model_id}::{compute_type}"
                    try:
                        model = _load(device, compute_type)
                    except Exception as e3:
                        if "out of memory" not in str(e3).lower():
                            raise
                        print(f"  ⚠️ Still OOM — falling back to CPU...")
                        device = "cpu"
                        compute_type = "int8"
                        cache_key = f"{model_id}::{compute_type}"
                        model = _load(device, compute_type)
                else:
                    print(f"  ⚠️ Still OOM — falling back to CPU...")
                    device = "cpu"
                    compute_type = "int8"
                    cache_key = f"{model_id}::{compute_type}"
                    model = _load(device, compute_type)
        else:
            raise

    elapsed = time.time() - start
    print(f"  Model loaded in {elapsed:.1f}s")

    # ── Fix mel-bins mismatch for large-v3 / turbo models ──
    # These models expect 128 mel features, but older cached configs may say 80.
    _patch_feature_extractor(model, model_id)

    _model_cache[cache_key] = model
    _model_last_used[cache_key] = time.time()
    _current_model_id = model_id
    return model


def _reload_model_without_flash(model_id: str, compute_type_override: str | None = None):
    """Evict cached model and reload with flash_attention=False."""
    global _flash_attention_disabled
    _flash_attention_disabled = True
    # Remember it, so the next cold start does not repeat the failed attempt.
    _persist_flash_state()
    # מפנים את כל העותקים של המנוע הזה: כולם נטענו עם אותה הגדרה שנכשלה,
    # ואם יישאר אחד מהם, הטעינה מחדש פשוט תחזיר אותו.
    for cache_key in [k for k in list(_model_cache.keys()) if k.rsplit("::", 1)[0] == model_id]:
        _model_cache.pop(cache_key, None)
        _model_last_used.pop(cache_key, None)
    _log.info(f"Flash Attention failed at runtime — reloading model {model_id} without it")
    return load_model(model_id, compute_type_override)


def _patch_feature_extractor(model, model_id: str):
    """Ensure the feature extractor uses 128 mel bins for large-v3/turbo models."""
    needs_128 = any(x in str(model_id).lower() for x in ["-v3", "turbo", "large-v3"])
    if not needs_128:
        return
    try:
        current_size = getattr(getattr(model, "feature_extractor", None), "feature_size", None)
        if current_size == 80:
            from faster_whisper.feature_extractor import FeatureExtractor
            model.feature_extractor = FeatureExtractor(feature_size=128)
            print(f"  ✅ Patched feature extractor: 80→128 mel bins for {model_id}")
        else:
            print(f"  feature_extractor.feature_size = {current_size} (OK)")
    except Exception as e:
        print(f"  ⚠️  Could not patch feature extractor: {e}")


# Cached downloaded-model list (refreshed on load/download, not on every health check)
def _scan_downloaded_models():
    """סורק את מחסן המודלים ומחזיר אילו מנועים כבר במחשב. עלול להיתקע על דיסק שלא מגיב."""
    # No cache_dir: the models live in the shared Hugging Face store, and a
    # private folder here meant the server reported nothing as downloaded and
    # then fetched gigabytes it already had.
    downloaded = []
    for model_id, resolved in MODEL_REGISTRY.items():
        if resolved in MODELS_NEEDING_CONVERSION:
            ct2_path = CONVERT_ROOT / resolved.replace("/", "--") / "model.bin"
            if ct2_path.exists():
                downloaded.append(model_id)
        else:
            try:
                from faster_whisper.utils import download_model
                path = download_model(resolved, local_files_only=True)
                if path and os.path.isdir(path):
                    downloaded.append(model_id)
            except Exception:
                pass
    return downloaded


# הסריקה רצה ברקע, ולא בתוך בקשת התקינות: ב-29.11.2026 חלק מהמודלים היו בדיסק
# חיצוני שהפסיק להגיב, הסריקה נתקעה, וכל בקשות התקינות נתקעו אחריה
# (ראה background_value.py). עכשיו השרת עונה תמיד; אם הסריקה לא הסתיימה תוך שלוש
# שניות, הרשימה חוזרת ריקה והשדה downloaded_models_ready מסמן שהיא עוד לא מוכנה.
_downloaded_models = BackgroundValue(_scan_downloaded_models, wait_seconds=3.0, name="downloaded-models-scan")


def _refresh_downloaded_models_cache():
    """מבקש סריקה מחדש (אחרי הורדה או מחיקה של מודל). הסריקה רצה ברקע."""
    _downloaded_models.refresh()


def get_downloaded_models():
    """Return cached list of downloaded models (cheap for /health polling)."""
    return _downloaded_models.get([])


@app.route("/health", methods=["GET"])
def health():
    """Health check endpoint with memory diagnostics."""
    device = get_device()
    gpu_name = get_gpu_name()
    downloaded = get_downloaded_models()
    gpu_mem = _get_gpu_mem()
    uptime = round(time.time() - _server_start_time, 0)
    return jsonify({
        "status": "ok",
        "device": device,
        "gpu": gpu_name,
        "gpu_memory": gpu_mem,
        "current_model": _current_model_id,
        "cached_models": list(_model_cache.keys()),
        "downloaded_models": downloaded,
        "downloaded_models_ready": _downloaded_models.ready,
        "available_models": list(MODEL_REGISTRY.keys()),
        "model_loading": _model_loading,
        "model_loading_id": _model_loading_id,
        "model_ready": len(_model_cache) > 0,
        "flash_attention_disabled": _flash_attention_disabled,
        "transcribe_active": _transcribe_active,
        "uptime_seconds": int(uptime),
        "result_cache_size": len(_result_cache),
        "ffmpeg_available": _check_ffmpeg(),
        "diarizen_available": diarizen_bridge.is_available(),
        "diarizen_worker": diarizen_bridge.worker_status(),
    })


@app.route("/diarizen/warm", methods=["POST"])
@gpu_exclusive("חימום זיהוי הדוברים", timeout=30)
def diarizen_warm():
    """מתחיל לטעון את מנוע הדוברים ברקע, כדי שיהיה מוכן כשתגיע הקלטה.

    הדף קורא לזה כשהמשתמש נכנס לזיהוי דוברים. הטעינה לוקחת כ-20 עד 40 שניות,
    ועדיף שתקרה בזמן שהוא בוחר קובץ ולא אחרי שלחץ. המנוע נסגר לבד אחרי חמש
    דקות בלי עבודה.
    """
    if not diarizen_bridge.is_available():
        return jsonify({"ok": False, "reason": "not-installed"})
    device = diarizen_bridge.warm_up(_free_gpu_mb())
    return jsonify({"ok": device is not None, "device": device,
                    "worker": diarizen_bridge.worker_status()})


# ----------------------------------------------------------------- מדידות
#
# יומן המדידות יושב על הדיסק ונכתב בידי scripts/regression_check.py.
# עד כה הוא היה נגיש רק משורת הפקודה, והממשק לא ידע עליו דבר.
#
# הפעולה הזאת רק קוראת. היא אינה מודדת ואינה כותבת — מדידה נעשית
# בכלי שלה, שמנטר את מצב המחשב ושומר רשימת חבילות.

_MEASURE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "benchmark_private", "regression")

# אותם שמות בדיוק כמו ב-benchmarks/README.md וב-regression_check.py.
# רשימה שלישית הייתה יוצרת מערכת מדידה מקבילה שאי אפשר להצליב.
_TOPIC_LABELS = {
    "modern-hebrew": "עברית מודרנית",
    "torah-lesson": "שיעור תורה",
    "gemara-aramaic": "גמרא וארמית",
    "ashkenazi-pronunciation": "הגייה אשכנזית",
    "noisy-audio": "שמע רועש",
    "long-form": "הקלטה ארוכה",
    "speaker-id": "זיהוי מי מדבר",
    "tts": "הקראת טקסט בקול",
}
_DEFAULT_TOPIC = "modern-hebrew"


def _read_jsonl(name):
    path = os.path.join(_MEASURE_DIR, name)
    if not os.path.exists(path):
        return []
    rows = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue  # שורה פגומה אינה סיבה לאבד את כל היומן
    return rows


def _comparable_groups(rows):
    """מחלק מדידות לקבוצות שבתוכן מותר להשוות.

    שתי מדידות ניתנות להשוואה רק אם נמדדו על אותו מספר מילים, על
    אותם טקסטי הפניה, ובאותו כלל נרמול. בלי החלוקה הזאת מדידה על
    114 מילים נראית ליד מדידה על 349, תיקון בנתוני המבחן נראה
    כשיפור, ושינוי בכלל הנרמול — שמזיז את הציון יותר מכל שיפור
    אמיתי שנעשה אי פעם במנוע — נראה כהישג.

    לכל קבוצה מסומן השיא ההיסטורי — לא המדידה הקודמת. אם היינו
    ב-60, ירדנו ל-50 והגענו ל-55, ההשוואה לקודמת מראה שיפור בעוד
    שבפועל זאת נסיגה.
    """
    groups = {}
    for r in rows:
        if r.get("correct") is None:
            continue
        key = (r.get("words"), r.get("benchmark") or "",
               r.get("normalisation") or "")
        groups.setdefault(key, []).append(r)

    out = []
    for (words, bench, norm), items in groups.items():
        items.sort(key=lambda x: x.get("stamp") or "")
        best = max(items, key=lambda x: x.get("correct") or 0)
        out.append({
            "words": words,
            "benchmark": bench or None,
            "benchmarkKnown": bool(bench),
            # שינוי בכלל הנרמול מזיז את הציון יותר מכל שיפור אמיתי,
            # ולכן גם הוא שובר את הרציפות.
            "normalisation": norm or None,
            "best": {"label": best.get("label"), "stamp": best.get("stamp"),
                     "correct": best.get("correct"), "percent": best.get("percent")},
            "rows": items,
        })
    # הקבוצה הגדולה ביותר ראשונה — היא המייצגת
    out.sort(key=lambda g: (-(g["words"] or 0), g["rows"][-1].get("stamp") or ""))
    return out


@app.route("/measurements", methods=["GET"])
def measurements_endpoint():
    """יומן המדידות והלקחים, מופרד לפי נושא."""
    journal = _read_jsonl("journal.jsonl")
    lessons = _read_jsonl("lessons.jsonl")

    by_topic = {}
    for r in journal:
        by_topic.setdefault(r.get("topic") or _DEFAULT_TOPIC, []).append(r)

    topics = []
    for key, rows in by_topic.items():
        rows.sort(key=lambda x: x.get("stamp") or "")
        topics.append({
            "key": key,
            "label": _TOPIC_LABELS.get(key, key),
            "count": len(rows),
            "latest": rows[-1] if rows else None,
            "groups": _comparable_groups(rows),
        })
    topics.sort(key=lambda t: -t["count"])

    # נושאים שעדיין לא נמדדו — חשוב שייראו, אחרת נדמה שהכול מכוסה
    missing = [{"key": k, "label": v} for k, v in _TOPIC_LABELS.items()
               if k not in by_topic]

    return jsonify({
        "topics": topics,
        "notMeasured": missing,
        "lessons": sorted(lessons, key=lambda x: x.get("stamp") or "", reverse=True),
        "journalPath": os.path.join(_MEASURE_DIR, "journal.jsonl"),
        "howToMeasure": "python scripts/regression_check.py --save <שם> --topic <נושא>",
    })


@app.route("/metrics", methods=["GET"])
def metrics_endpoint():
    """Per-model performance metrics with latency percentiles."""
    metrics = {}
    for model_id, samples in _perf_metrics.items():
        metrics[model_id] = _compute_percentiles(samples)
    return jsonify({
        "models": metrics,
        "cache": {
            "size": len(_result_cache),
            "max": RESULT_CACHE_MAX,
            "ttl_hours": RESULT_CACHE_TTL / 3600,
            "hit_keys": list(_result_cache.keys())[:10],
        },
    })


@app.route("/debug", methods=["GET"])
def debug_endpoint():
    """Comprehensive debug info — GPU, RAM, request history, config."""
    gpu_mem = _get_gpu_mem()
    sys_mem = _get_system_mem()
    gpu_name = get_gpu_name()

    # Calculate stats from request history
    recent_requests = list(_request_history)
    total_requests = len(recent_requests)
    errors = [r for r in recent_requests if r.get("error")]
    avg_rtf = 0
    if recent_requests:
        rtfs = [r["rtf"] for r in recent_requests if "rtf" in r and r["rtf"] > 0]
        avg_rtf = round(sum(rtfs) / len(rtfs), 3) if rtfs else 0

    return jsonify({
        "server": {
            "uptime_seconds": int(time.time() - _server_start_time),
            "python_version": sys.version.split()[0],
            "faster_whisper_version": faster_whisper.__version__,
            "torch_version": torch.__version__ if _has_torch else None,
            "pid": os.getpid(),
            "max_upload_mb": MAX_UPLOAD_SIZE_MB,
            "waitress_timeout": WAITRESS_CHANNEL_TIMEOUT,
        },
        "gpu": {
            "name": gpu_name,
            "device": get_device(),
            "memory": gpu_mem,
        },
        "system_memory": sys_mem,
        "models": {
            "current": _current_model_id,
            "cached": list(_model_cache.keys()),
            "loading": _model_loading,
            "loading_id": _model_loading_id,
        },
        "concurrency": {
            "transcribe_active": _transcribe_active,
            "active_info": _transcribe_active_info,
        },
        "stats": {
            "total_requests": total_requests,
            "errors": len(errors),
            "avg_rtf": avg_rtf,
        },
        "recent_requests": recent_requests[-10:],  # last 10
    })


@app.route("/diagnostics", methods=["GET"])
def diagnostics_endpoint():
    """Full request history with performance data."""
    return jsonify({
        "request_history": list(_request_history),
        "total": len(_request_history),
    })


@app.route("/setup/scan", methods=["GET"])
def setup_scan():
    """System scan for the setup wizard — returns GPU, RAM, disk, installed packages."""
    import shutil
    gpu_mem = _get_gpu_mem()
    sys_mem = _get_system_mem()
    gpu_name = get_gpu_name()
    device = get_device()

    # Disk space for project root
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    disk = shutil.disk_usage(project_root)
    disk_free_gb = round(disk.free / (1024**3), 1)
    disk_total_gb = round(disk.total / (1024**3), 1)

    # CUDA info — use CTranslate2 detection (same as get_device) since torch may be CPU-only
    cuda_available = device == "cuda"
    cuda_version = None
    gpu_device_name = None
    if cuda_available:
        # Try torch first, then nvidia-smi for CUDA version
        if _has_torch and torch.cuda.is_available():
            cuda_version = torch.version.cuda
            gpu_device_name = torch.cuda.get_device_name(0)
        else:
            try:
                import subprocess as _sp
                r = _sp.run(["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"],
                            capture_output=True, text=True, timeout=5)
                if r.returncode == 0:
                    cuda_version = f"NVIDIA Driver {r.stdout.strip()}"
            except Exception:
                cuda_version = "available (via CTranslate2)"

    # Package versions
    packages = {}
    for pkg in ["faster_whisper", "flask", "flask_compress", "waitress", "torch", "ctranslate2"]:
        try:
            mod = __import__(pkg)
            packages[pkg] = getattr(mod, "__version__", "installed")
        except ImportError:
            packages[pkg] = None

    # Downloaded models
    downloaded = get_downloaded_models()

    return jsonify({
        "system": {
            "python_version": sys.version.split()[0],
            "ram": sys_mem,
            "disk_free_gb": disk_free_gb,
            "disk_total_gb": disk_total_gb,
        },
        "gpu": {
            "name": gpu_name or gpu_device_name,
            "device": device,
            "cuda_available": cuda_available,
            "cuda_version": cuda_version,
            "memory": gpu_mem,
        },
        "packages": packages,
        "models": {
            "current": _current_model_id,
            "downloaded": downloaded,
            "available": list(MODEL_REGISTRY.keys()),
            "model_ready": len(_model_cache) > 0,
        },
        "server": {
            "uptime_seconds": int(time.time() - _server_start_time),
            "port": int(os.environ.get("PORT", 3000)),
        },
    })


@app.route("/models", methods=["GET"])
def list_models():
    """List available models."""
    return jsonify({
        "models": list(MODEL_REGISTRY.keys()),
        "current": _current_model_id,
        "cached": list(_model_cache.keys()),
    })


@app.route("/presets", methods=["GET"])
def list_presets():
    """List available transcription presets."""
    return jsonify({
        "presets": TRANSCRIPTION_PRESETS,
        "default": DEFAULT_PRESET,
    })


@app.route("/transcribe", methods=["POST"])
@gpu_exclusive("תמלול")
def transcribe():
    """Transcribe audio file with word-level timestamps."""
    # Get the audio file
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400

    audio_file = request.files["file"]
    language = request.form.get("language", "he")
    model_id = request.form.get("model", _request_default_model(language))

    # ההגדרות נבנות באותו מקור כמו בתמלול הזורם ובזיהוי הדוברים (transcribe_settings.py),
    # עם ברירות המחדל של הכתובת הזאת (06.12.2026, מפת הכשלים ממצא 14). בעבר הכתובת הזאת
    # קראה את ההגדרות בעצמה: התעלמה מדיוק החישוב שנשלח ושל רמת הדיוק, ולא קיבלה את סף
    # הדחיסה ואת גלאי הדיבור — ולכן אותה בקשה יצאה שונה כאן ובתמלול הזורם.
    tx_settings = resolve_transcribe_settings(
        request.form, language,
        presets=TRANSCRIPTION_PRESETS, auto_batch_size=auto_batch_size,
        resolve_prompt=_resolve_prompt_and_hotwords, defaults=TRANSCRIBE_ROUTE_DEFAULTS,
    )
    beam_size = tx_settings.beam_size or TRANSCRIBE_ROUTE_DEFAULTS["beam_size"]
    _condition_on_prev = tx_settings.condition_on_previous
    compute_type_req = tx_settings.compute_type
    vad_filter = True if tx_settings.vad_filter is None else tx_settings.vad_filter
    # Preserve clean source audio by default. Normalization is opt-in because
    # even non-denoising filters can alter Hebrew phonemes in an already clean
    # recording and measurably increase WER.
    normalize = request.form.get("normalize", "0") == "1"
    ai_denoise = request.form.get("ai_denoise", "0") == "1"

    # Resolve model ID
    resolved = MODEL_REGISTRY.get(model_id, model_id)

    # Save to temp file
    suffix = _safe_suffix(audio_file.filename)
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        audio_file.save(tmp)
        tmp_path = tmp.name
    upload_path = tmp_path      # tmp_path מוחלף בקובץ אחרי ניקוי הרעש; את ההעלאה המקורית מוחקים בנפרד

    norm_path = None
    ai_denoise_path = None
    try:
        # AI pre-transcription denoise (optional, uses spectral gating for speed)
        if ai_denoise:
            try:
                from ai_enhance import enhance_spectral
                ai_denoise_path = tmp_path + ".ai_denoised.wav"
                enhance_spectral(tmp_path, ai_denoise_path, prop_decrease=0.65, stationary=False)
                tmp_path = ai_denoise_path
                _log.info(f"  [ai_denoise] Pre-transcription denoise applied for {audio_file.filename}")
            except Exception as denoise_err:
                _log.warning(f"  [ai_denoise] Failed, continuing without: {denoise_err}")

        # Decoding hints come from the shared settings. Prompt/hotword changes alter
        # the decoder output and therefore must be part of the cache identity.
        loshon_kodesh = tx_settings.loshon_kodesh
        initial_prompt, hotwords = tx_settings.prompt, tx_settings.hotwords

        # SHA-256 cache lookup — skip GPU work for truly identical requests.
        # Include every decoding input that can change the resulting text.
        file_hash = _file_sha256(tmp_path)
        hints_hash = hashlib.sha256(
            f"{initial_prompt or ''}\0{hotwords or ''}".encode("utf-8")
        ).hexdigest()[:16]
        cache_key = (
            f"{file_hash}:{resolved}:{language}:{beam_size}:norm={int(normalize)}:"
            f"denoise={int(ai_denoise)}:lk={int(loshon_kodesh)}:hints={hints_hash}:"
            # Added 2026-10-23 — without this, two runs that differ only in
            # whether previous-segment context is carried forward collide and
            # the second silently returns the first one's text.
            f"cprev={int(_condition_on_prev)}:ct={compute_type_req or ''}:"
            f"crt={tx_settings.compression_ratio_threshold or ''}:vad={int(vad_filter)}"
        )
        cached = _cache_get(cache_key)
        if cached:
            _log.info(f"  Cache HIT for {audio_file.filename} ({cache_key[:16]}...)")
            cached["cache_hit"] = True
            return jsonify(cached)

        # Audio normalization for consistent quality
        transcribe_path = tmp_path
        if normalize:
            norm_path = _normalize_audio(tmp_path)
            if norm_path != tmp_path:
                transcribe_path = norm_path

        pressure = engine_report.machine_pressure()
        model = load_model(resolved, compute_type_override=compute_type_req)

        print(f"\n  Transcribing: {audio_file.filename} (model={resolved}, lang={language})")
        start = time.time()

        def _run_transcribe(m, prompt=initial_prompt, word_hints=hotwords):
            safe_prompt, safe_hotwords = _fit_whisper_prompt_budget(m, prompt, word_hints)
            # Direct decoding is both more accurate and faster for the local
            # Hebrew CT2 models used here. BatchedInferencePipeline previously
            # truncated normalized speech and produced different Hebrew output
            # for the same audio/model.
            extra = {}
            if tx_settings.compression_ratio_threshold is not None:
                extra["compression_ratio_threshold"] = tx_settings.compression_ratio_threshold
            return m.transcribe(
                transcribe_path,
                language=language if language != "auto" else None,
                word_timestamps=True,
                beam_size=beam_size,
                vad_filter=vad_filter,
                initial_prompt=safe_prompt,
                hotwords=safe_hotwords,
                # Fixed 2026-10-23: this was hardcoded True, so disabling it in
                # the presets had no effect on this route. Carrying the previous
                # segment forward lets one bad segment poison every segment after
                # it and sends Whisper into a repetition loop.
                condition_on_previous_text=_condition_on_prev,
                temperature=0.0,
                **extra,
            )

        try:
            segments, info = _run_transcribe(model)
            # Force first segment to detect flash attention errors early
            segments = list(segments)
        except Exception as fa_err:
            if "flash attention" in str(fa_err).lower():
                model = _reload_model_without_flash(resolved)
                segments, info = _run_transcribe(model)
                segments = list(segments)
            else:
                raise

        # Prompt/hotword bias can occasionally dominate sung or chanted audio.
        # Retry without torani bias and keep the healthier transcript instead
        # of returning a technically successful but repetitive hallucination.
        biased_text = " ".join(segment.text.strip() for segment in segments)
        if loshon_kodesh and is_degenerate_transcript(biased_text):
            neutral_prompt, neutral_hotwords = _resolve_prompt_and_hotwords(language, "", "", False)
            _log.warning("Degenerate Loshon Kodesh output detected; retrying with neutral decoding hints")
            neutral_segments, neutral_info = _run_transcribe(model, neutral_prompt, neutral_hotwords)
            neutral_segments = list(neutral_segments)
            neutral_text = " ".join(segment.text.strip() for segment in neutral_segments)
            if lexical_diversity_score(neutral_text) > lexical_diversity_score(biased_text):
                segments = neutral_segments
                info = neutral_info
                _log.info("Neutral retry selected over degenerate biased transcript")

        # Collect segments and word timings
        full_text_parts = []
        word_timings = []

        for segment in segments:
            full_text_parts.append(segment.text.strip())
            if segment.words:
                for w in segment.words:
                    word_timings.append({
                        "word": w.word.strip(),
                        "start": round(w.start, 3),
                        "end": round(w.end, 3),
                        "probability": round(w.probability, 3),
                    })

        full_text = " ".join(full_text_parts)
        elapsed = time.time() - start

        # Record performance metric
        if info.duration > 0:
            _record_metric(resolved, round(elapsed / info.duration, 4))

        print(f"  Done in {elapsed:.1f}s — {len(word_timings)} words, {info.duration:.1f}s audio")

        result = {
            "text": full_text,
            "wordTimings": word_timings,
            "duration": round(info.duration, 2),
            "language": info.language,
            "model": resolved,
            "processing_time": round(elapsed, 2),
            "run_report": engine_report.run_report(
                engine_report.actual_engine(model), compute_type_req, get_device(), pressure=pressure),
        }

        # תוצאה שהושפעה מעומס אינה נשמרת: היא הייתה חוזרת גם כשהמחשב כבר פנוי
        if result["run_report"]["status"] != "affected":
            _cache_put(cache_key, result)

        return jsonify(result)

    except Exception as e:
        err_msg = str(e)
        print(f"  Transcription error: {err_msg}")
        # Don't leak temp file paths to client
        if "Invalid data found" in err_msg or "Errno" in err_msg:
            return jsonify({"error": "Invalid or corrupt audio file"}), 400
        return jsonify({"error": "Transcription failed"}), 500

    finally:
        # כל קובץ זמני נמחק פעם אחת: ההעלאה המקורית, הקובץ אחרי ניקוי רעש והקובץ המנורמל.
        # בעבר ההעלאה המקורית נשארה בכונן בכל תמלול עם ניקוי רעש (מפת הכשלים, ממצא 12).
        for leftover in {upload_path, tmp_path, norm_path, ai_denoise_path} - {None}:
            try:
                os.unlink(leftover)
            except OSError:
                pass

@app.route("/transcribe-stream", methods=["POST"])
def transcribe_stream():
    """Transcribe audio with Server-Sent Events — sends each segment as it's ready.
    Supports `start_from` (seconds) to resume from a specific time offset.
    Supports `audio_session_id` to reuse one uploaded source across model runs.
    Supports legacy `stage_id` for one-shot parallel upload + preload.

    DEBUG & STABILITY features:
    - Concurrency lock: only 1 GPU transcription at a time (prevents VRAM collision)
    - File size validation: rejects uploads > MAX_UPLOAD_SIZE_MB
    - GPU memory monitoring: logs VRAM before/after transcription
    - CUDA OOM recovery: catches out-of-memory, cleans up, returns graceful error
    - Request history: tracks all requests for /debug endpoint
    - Automatic GPU cleanup after each transcription
    """
    global _transcribe_active, _transcribe_active_info
    request_id = str(uuid.uuid4())[:8]
    request_start = time.time()

    # Resolve audio source: reusable session, one-shot staged file, or upload.
    audio_session_id = request.form.get("audio_session_id")
    owns_tmp_path = True
    session_duration = 0.0
    if audio_session_id:
        with _audio_sessions_lock:
            session = _audio_sessions.get(audio_session_id)
            if not session or not os.path.exists(session.get("path", "")):
                return jsonify({"error": "Audio session expired", "code": "AUDIO_SESSION_EXPIRED"}), 410
            session["in_use"] = session.get("in_use", 0) + 1
            session["last_access"] = time.time()
            tmp_path = session["path"]
            audio_filename = session["filename"]
            session_duration = float(session.get("duration", 0.0) or 0.0)
            owns_tmp_path = False
        _log.info(f"[{request_id}] Reusing audio session {audio_session_id[:8]} for {audio_filename}")

    stage_id = request.form.get("stage_id")
    if not audio_session_id and stage_id and stage_id in _staged_files:
        staged = _staged_files.pop(stage_id)
        tmp_path = staged["path"]
        audio_filename = staged["filename"]
        _log.info(f"[{request_id}] Using staged file: {audio_filename} (stage_id={stage_id[:8]}...)")
    elif not audio_session_id and "file" in request.files:
        audio_file = request.files["file"]
        audio_filename = audio_file.filename or "audio.webm"
        suffix = _safe_suffix(audio_filename)
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            audio_file.save(tmp)
            tmp_path = tmp.name
    elif not audio_session_id:
        return jsonify({"error": "No file, audio_session_id, or stage_id provided"}), 400

    # ── File size validation ──
    file_size_bytes = os.path.getsize(tmp_path)
    file_size_mb = file_size_bytes / (1024 * 1024)
    if file_size_mb > MAX_UPLOAD_SIZE_MB:
        _log.warning(f"[{request_id}] REJECTED: file too large ({file_size_mb:.1f} MB > {MAX_UPLOAD_SIZE_MB} MB limit)")
        if owns_tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        _release_audio_session_use(audio_session_id)
        return jsonify({"error": f"File too large: {file_size_mb:.1f} MB (max {MAX_UPLOAD_SIZE_MB} MB)"}), 413

    # ── Concurrency check ──
    if _transcribe_active:
        active_info = _transcribe_active_info or {}
        _log.warning(f"[{request_id}] QUEUED: another transcription in progress ({active_info.get('filename', '?')})")
        # Don't reject — wait for lock in generate()

    language = request.form.get("language", "he")
    model_id = request.form.get("model", _request_default_model(language))
    start_from = max(0.0, float(request.form.get("start_from", "0")))

    # ── Input validation ──
    trained_model_path = None
    if model_id.startswith("lora:"):
        try:
            from training_routes import resolve_trained_model  # type: ignore
            trained_model_path = resolve_trained_model(model_id)
        except Exception:
            trained_model_path = None
    if model_id not in MODEL_REGISTRY and not model_id.startswith("ivrit-ai/") and not trained_model_path:
        _release_audio_session_use(audio_session_id)
        if owns_tmp_path:      # בקשה שנדחתה לא משאירה את הקובץ שהועלה
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        return jsonify({"error": f"Unknown model: {model_id}", "available": list(MODEL_REGISTRY.keys())}), 400

    _VALID_LANGUAGES = {
        "auto", "he", "en", "ar", "ru", "fr", "de", "es", "it", "pt", "zh",
        "ja", "ko", "nl", "pl", "tr", "uk", "cs", "sv", "da", "fi", "no",
        "hu", "ro", "el", "th", "vi", "id", "ms", "hi", "bn", "ta", "te",
    }
    if language and language not in _VALID_LANGUAGES:
        _release_audio_session_use(audio_session_id)
        if owns_tmp_path:      # בקשה שנדחתה לא משאירה את הקובץ שהועלה
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        return jsonify({"error": f"Unsupported language: {language}", "supported": sorted(_VALID_LANGUAGES)}), 400

    # ── ההגדרות נבנות במקור אחד, משותף לתמלול הרגיל ולזיהוי הדוברים ──
    # (רמת דיוק קודם, ואז דריסות נקודתיות; ראה transcribe_settings.py)
    tx_settings = resolve_transcribe_settings(
        request.form, language,
        presets=TRANSCRIPTION_PRESETS, auto_batch_size=auto_batch_size,
        resolve_prompt=_resolve_prompt_and_hotwords, defaults=STREAM_DEFAULTS,
    )
    preset_name = tx_settings.preset_name
    fast_mode = tx_settings.fast_mode
    compute_type_req = tx_settings.compute_type
    beam_size_req = tx_settings.beam_size_raw
    batch_size = tx_settings.batch_size
    no_condition_prev = tx_settings.no_condition_prev
    vad_aggressive = tx_settings.vad_aggressive
    hotwords = tx_settings.hotwords
    paragraph_threshold = tx_settings.paragraph_threshold
    resolved = MODEL_REGISTRY.get(model_id, model_id)
    loshon_kodesh = tx_settings.loshon_kodesh
    hebrew_prompt = tx_settings.prompt

    # Capture request-scoped headers BEFORE entering the SSE generator
    # (Flask `request` proxy is not valid once streaming starts under waitress).
    share_mode = (request.headers.get("X-GPU-Share-Mode") or "serial").lower()

    # האם להריץ כמשימה עם מספר במקום בחיבור חי. נקרא כאן, ולא בתוך
    # הפולט, מפני ששם כבר אין גישה לבקשה.
    background = (request.form.get("background", "0") or "0").strip().lower() in ("1", "true", "yes")
    # השלמת דיבור שהתמלול דילג עליו — דולק תמיד, אלא אם ביקשו במפורש לכבות
    repair_missing = (request.form.get("repair_missing_speech", "1") or "1").strip().lower() not in ("0", "false", "no")
    # נרמול עוצמה לפני התמלול — כבוי כברירת מחדל, כמו ב-/transcribe. normalize=dynamic מפעיל את
    # הנרמול הדינמי, כדי שאפשר יהיה למדוד אותו על השיעורים (--field normalize=dynamic).
    normalize_mode = _normalize_mode(request.form.get("normalize"))
    normalized = {"path": None}

    suffix = _safe_suffix(audio_filename)
    known_duration = session_duration or _probe_audio_duration(tmp_path)
    perf_samples = _perf_metrics.get(resolved, [])
    estimated_rtf = sorted(perf_samples)[len(perf_samples) // 2] if perf_samples else None
    was_queued = bool(_transcribe_active)

    _log.info(f"[{request_id}] NEW REQUEST: {audio_filename} ({file_size_mb:.1f} MB) model={resolved} lang={language}")

    # If resuming, trim audio to start_from using ffmpeg
    trimmed_path = None
    if start_from > 0:
        try:
            import subprocess
            trimmed_path = tmp_path + "_trimmed" + suffix
            result = subprocess.run(
                # avoid_negative_ts: אותה סיבה כמו בחיתוך הקטעים — חיתוך
                # שמתחיל באמצע מייצר בלעדיו קובץ שאי אפשר לפענח.
                ["ffmpeg", "-y", "-ss", str(start_from), "-i", tmp_path, "-c", "copy",
                 "-avoid_negative_ts", "make_zero", trimmed_path],
                capture_output=True, timeout=30,
            )
            if result.returncode == 0 and os.path.exists(trimmed_path):
                _log.info(f"[{request_id}] Trimmed audio from {start_from}s")
            else:
                # Fallback: try with re-encoding if copy fails
                result = subprocess.run(
                    ["ffmpeg", "-y", "-ss", str(start_from), "-i", tmp_path, trimmed_path],
                    capture_output=True, timeout=60,
                )
                if result.returncode != 0:
                    trimmed_path = None
                    _log.warning(f"[{request_id}] ffmpeg trim failed, transcribing full file")
        except Exception as e:
            trimmed_path = None
            _log.warning(f"[{request_id}] trim failed: {e}, transcribing full file")

    stream_started = {"yes": False}

    def generate():
        global _transcribe_active, _transcribe_active_info
        stream_started["yes"] = True
        request_record = {
            "request_id": request_id,
            "filename": audio_filename,
            "file_size_mb": round(file_size_mb, 1),
            "model": resolved,
            "language": language,
            "fast_mode": fast_mode,
            "start_time": datetime.now(timezone.utc).isoformat(),
            "status": "started",
        }

        yield f"data: {json.dumps({'type': 'source', 'duration': round(known_duration, 2), 'audio_session_id': audio_session_id, 'session_reused': bool(audio_session_id), 'estimated_rtf': estimated_rtf})}\n\n"
        if was_queued:
            yield f"data: {json.dumps({'type': 'queued', 'message': 'Waiting for the CUDA worker'})}\n\n"

        # ── Acquire GPU lock ──
        lock_wait_start = time.time()
        acquired = _transcribe_lock.acquire(timeout=600)  # wait max 10 min
        lock_wait = time.time() - lock_wait_start
        if not acquired:
            _log.error(f"[{request_id}] TIMEOUT waiting for GPU lock after {lock_wait:.0f}s")
            request_record["status"] = "error"
            request_record["error"] = "GPU lock timeout"
            _request_history.append(request_record)
            yield f"data: {json.dumps({'type': 'error', 'error': 'Server busy — GPU lock timeout. Try again later.'})}\n\n"
            if owns_tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
            _release_audio_session_use(audio_session_id)
            return

        if lock_wait > 1:
            _log.info(f"[{request_id}] Waited {lock_wait:.1f}s for GPU lock")

        _transcribe_active = True
        _transcribe_active_info = {"request_id": request_id, "filename": audio_filename, "started": time.time()}

        try:
            # ── Log memory BEFORE transcription ──
            _log_memory_state(f"{request_id} PRE-TRANSCRIBE")

            # ── Proactively free VRAM: unload Ollama models so Whisper has room ──
            # On 8GB-class GPUs Ollama+Whisper together always OOM. Skip if
            # client explicitly opts in to parallel mode (header).
            if share_mode != "parallel":
                gpu_now = _get_gpu_mem()
                if gpu_now and gpu_now.get("total_mb", 0) <= 10240:
                    freed = _unload_ollama_models()
                    if freed:
                        _cleanup_gpu_memory()
                        _log.info(f"[{request_id}] Pre-transcribe: freed {freed} Ollama model(s) from VRAM")

            pressure = engine_report.machine_pressure()
            run_reasons = []
            used_batch = batch_size
            # Tell client we're loading the model
            _log.info(f"[{request_id}] SSE: sending 'loading' event")
            yield f"data: {json.dumps({'type': 'loading', 'message': 'Loading model...', 'model': resolved})}\n\n"

            model = load_model(resolved, compute_type_override=compute_type_req)
            _log.info(f"[{request_id}] Model loaded, starting transcription...")
            yield f"data: {json.dumps({'type': 'preprocessing', 'message': 'Preparing audio and VAD', 'duration': round(known_duration, 2), 'estimated_rtf': estimated_rtf})}\n\n"

            transcribe_path = trimmed_path if trimmed_path else tmp_path
            if normalize_mode:
                norm_path = _normalize_audio(transcribe_path, normalize_mode)
                if norm_path != transcribe_path:
                    normalized["path"] = norm_path
                    transcribe_path = norm_path
                _log.info(f"[{request_id}] Normalized audio ({normalize_mode}): {'yes' if normalized['path'] else 'failed, using original'}")
            actual_file_size = os.path.getsize(transcribe_path)
            beam_size = int(beam_size_req) if beam_size_req and beam_size_req.isdigit() and 1 <= int(beam_size_req) <= 5 else None
            condition_on_prev = not no_condition_prev
            ct_label = compute_type_req or 'auto'
            mode_label = "FAST (batched)" if fast_mode else "normal"
            preset_label = f", preset={preset_name}" if preset_name else ""
            hotwords_label = f", hotwords='{hotwords[:40]}'" if hotwords else ""
            lk_label = ", loshon_kodesh=ON" if loshon_kodesh else ""
            _log.info(f"[{request_id}] Transcribing: model={resolved}, lang={language}, start_from={start_from}s, mode={mode_label}, compute={ct_label}, beam={beam_size or 'default'}, batch={batch_size}, cond_prev={condition_on_prev}, vad_agg={vad_aggressive}{preset_label}{hotwords_label}{lk_label})")
            start = time.time()

            # hebrew_prompt was already resolved above (honors loshon_kodesh + initial_prompt)

            def _do_transcribe(mdl, override_batch=None):
                bs = override_batch if override_batch is not None else batch_size
                safe_prompt, safe_hotwords = _fit_whisper_prompt_budget(mdl, hebrew_prompt, hotwords)
                kind, kwargs = build_transcribe_kwargs(
                    tx_settings, language, prompt=safe_prompt, hotwords=safe_hotwords, batch_size=bs)
                if kind == "batched":
                    from faster_whisper import BatchedInferencePipeline
                    return BatchedInferencePipeline(model=mdl).transcribe(transcribe_path, **kwargs)
                return mdl.transcribe(transcribe_path, **kwargs)

            try:
                segments_gen, info = _do_transcribe(model)
                # Force first segment to detect flash attention errors early
                segments_list = []
                first_seg = next(iter(segments_gen), None)
                if first_seg is not None:
                    segments_list.append(first_seg)
            except Exception as fa_err:
                err_str_lower = str(fa_err).lower()
                if "flash attention" in err_str_lower:
                    _log.warning(f"[{request_id}] Flash Attention failed at runtime, reloading model without it...")
                    yield f"data: {json.dumps({'type': 'loading', 'message': 'Reloading model (without Flash Attention)...', 'model': resolved})}\n\n"
                    model = _reload_model_without_flash(resolved, compute_type_override=compute_type_req)
                    segments_gen, info = _do_transcribe(model)
                    segments_list = []
                    first_seg = next(iter(segments_gen), None)
                    if first_seg is not None:
                        segments_list.append(first_seg)
                elif "out of memory" in err_str_lower and fast_mode and batch_size > 4:
                    # OOM with large batch — retry with smaller batch
                    retry_batch = 4
                    _log.warning(f"[{request_id}] GPU OOM with batch_size={batch_size}, retrying with batch_size={retry_batch}...")
                    _evict_all_whisper_models()
                    _unload_ollama_models()
                    _cleanup_gpu_memory()
                    yield f"data: {json.dumps({'type': 'loading', 'message': f'GPU memory full — retrying with smaller batch ({retry_batch})...', 'model': resolved})}\n\n"
                    model = load_model(resolved, compute_type_override=compute_type_req)
                    used_batch = retry_batch
                    segments_gen, info = _do_transcribe(model, override_batch=retry_batch)
                    segments_list = []
                    first_seg = next(iter(segments_gen), None)
                    if first_seg is not None:
                        segments_list.append(first_seg)
                elif "out of memory" in err_str_lower:
                    # OOM with batch already small — free VRAM and retry once with batch=2
                    retry_batch = 2
                    _log.warning(f"[{request_id}] GPU OOM (batch={batch_size}) — freeing VRAM and retrying with batch_size={retry_batch}...")
                    _evict_all_whisper_models()
                    freed = _unload_ollama_models()
                    _cleanup_gpu_memory()
                    yield f"data: {json.dumps({'type': 'loading', 'message': f'GPU memory full — freed {freed} model(s), retrying...', 'model': resolved})}\n\n"
                    model = load_model(resolved, compute_type_override=compute_type_req)
                    used_batch = retry_batch
                    segments_gen, info = _do_transcribe(model, override_batch=retry_batch)
                    segments_list = []
                    first_seg = next(iter(segments_gen), None)
                    if first_seg is not None:
                        segments_list.append(first_seg)
                else:
                    raise

            # Chain pre-fetched segments with the rest of the generator
            import itertools
            segments_gen = itertools.chain(segments_list, segments_gen)

            duration = info.duration or 1.0
            total_duration = duration + start_from  # Full original audio duration

            # First event: metadata with audio duration
            _log.info(f"[{request_id}] SSE: 'info' event (duration={total_duration:.1f}s, lang={info.language})")
            yield f"data: {json.dumps({'type': 'info', 'duration': round(total_duration, 2), 'model': resolved, 'language': info.language, 'start_from': start_from})}\n\n"

            all_text_parts = []
            all_word_timings = []
            repair_segments = []   # אותם קטעים, במבנה שהשלמת הדיבור החסר צריכה
            segment_count = 0
            prev_seg_end = start_from  # Track previous segment end for paragraph detection
            last_progress_log = 0

            for segment in segments_gen:
                seg_text = segment.text.strip()
                if not seg_text:
                    continue

                segment_count += 1

                # Paragraph detection: if gap between segments exceeds threshold, insert break
                is_paragraph_break = False
                if paragraph_threshold > 0 and prev_seg_end > 0:
                    gap = segment.start - prev_seg_end
                    if gap >= paragraph_threshold:
                        is_paragraph_break = True

                all_text_parts.append(seg_text)

                seg_words = []
                if segment.words:
                    for w in segment.words:
                        # Offset timestamps by start_from so they match original audio
                        wt = {"word": w.word.strip(), "start": round(w.start + start_from, 3), "end": round(w.end + start_from, 3), "probability": round(w.probability, 3)}
                        seg_words.append(wt)
                        all_word_timings.append(wt)

                # Progress is relative to the full audio
                seg_end_in_original = segment.end + start_from
                progress = min(99, round((seg_end_in_original / total_duration) * 100))

                # Log progress every 10% to avoid log spam
                if progress >= last_progress_log + 10:
                    elapsed_so_far = time.time() - start
                    _log.info(f"[{request_id}] progress={progress}% segments={segment_count} words={len(all_word_timings)} elapsed={elapsed_so_far:.1f}s")
                    last_progress_log = progress

                repair_segments.append({"text": seg_text, "start": round(segment.start + start_from, 3),
                                        "end": round(seg_end_in_original, 3), "words": seg_words})
                yield f"data: {json.dumps({'type': 'segment', 'text': seg_text, 'words': seg_words, 'progress': progress, 'segEnd': round(seg_end_in_original, 2), 'paragraphBreak': is_paragraph_break})}\n\n"
                prev_seg_end = segment.end

            full_text = " ".join(all_text_parts)

            # ── השלמת דיבור שהתמלול דילג עליו ──
            # מנוע התמלול מוותר לפעמים על רוב חלון של חצי דקה, או נתקע על אותה
            # מילה. גלאי הדיבור יודע מתי מדברים; אזור שבו מדברים ויש מעט מדי
            # מילים מתומלל מחדש לבדו (ראה speech_holes.py). בהמשך תמלול שנקטע
            # (start_from) מדלגים, כי שם הזמנים יחסיים לקובץ חתוך.
            repair_report = None
            # בדיקה מקדימה זולה: כשבכל חלון יש מספיק מילים ואין רצף תקוע, אין מה
            # להשלים — ומדלגים על איתור הדיבור, שעולה כמה שניות.
            if (repair_missing and start_from == 0 and all_word_timings
                    and may_need_repair(repair_segments, duration)):
                fix = {}

                def _run_repair():
                    try:
                        speech = _vad_speech_segments(transcribe_path)
                        fix["result"] = _repair_missing_speech(
                            lambda: load_model(resolved, compute_type_override=compute_type_req),
                            transcribe_path, repair_segments, speech, language, beam_size, duration)
                    except BaseException as thread_err:  # מועבר לחוט הראשי
                        fix["error"] = thread_err

                fix_worker = threading.Thread(target=_run_repair, daemon=True)
                fix_worker.start()
                while fix_worker.is_alive():
                    fix_worker.join(timeout=3.0)
                    if fix_worker.is_alive():
                        # שומר על החיבור חי; האתר מתעלם מסוג אירוע שאינו מכיר
                        yield f"data: {json.dumps({'type': 'repairing', 'message': 'בודק שהתמלול לא דילג על דיבור'})}\n\n"
                if "error" in fix:
                    _log.warning(f"[{request_id}] Missing-speech repair failed: {fix['error']} — keeping the transcript as is")
                    run_reasons.append("repair-failed")
                else:
                    fixed_segments, repair_report = fix["result"]
                    _log.info(f"[{request_id}] Missing-speech repair: {repair_report}")
                    changed = (repair_report.get("repaired_regions", 0) + repair_report.get("loops_fixed", 0)
                               + repair_report.get("stuck_removed", 0))
                    if changed:
                        all_word_timings = [w for seg in fixed_segments for w in (seg.get("words") or [])]
                        full_text = " ".join(str(seg.get("text", "")).strip() for seg in fixed_segments
                                             if str(seg.get("text", "")).strip())

            elapsed = time.time() - start

            rtf = round(elapsed / duration, 2) if duration > 0 else 0
            _log.info(f"[{request_id}] DONE: {elapsed:.1f}s processing, {len(all_word_timings)} words, {duration:.1f}s audio, RTF={rtf}")

            _engine_now = engine_report.actual_engine(model)
            _precision_downgraded = engine_report.precision_downgrade(compute_type_req, get_device(), _engine_now)
            if _precision_downgraded:
                _log.warning(f"[{request_id}] Ran below the requested precision: {_precision_downgraded}")
            stats = {
                'type': 'done',
                'text': full_text,
                'wordTimings': all_word_timings,
                'duration': round(total_duration, 2),
                'processing_time': round(elapsed, 2),
                'model': resolved,
                'start_from': start_from,
                'rtf': rtf,
                'file_size': actual_file_size,
                # הדיוק שבו המנוע רץ בפועל, ולא מה שהתבקש: כשהזיכרון בכרטיס אינו מספיק
                # המנוע נטען בדיוק נמוך יותר או על המעבד, והמשתמש צריך לדעת זאת.
                'compute_type': _engine_now.get('compute_type') or compute_type_req
                                or ('float16' if get_device() == 'cuda' else 'int8'),
                'device': _engine_now.get('device'),
                'precision_downgraded': _precision_downgraded,
                'run_report': engine_report.run_report(
                    _engine_now, compute_type_req, get_device(),
                    batch_size=used_batch if fast_mode else None, extra=run_reasons, pressure=pressure),
                'beam_size': beam_size or (1 if fast_mode else 5),
                'fast_mode': fast_mode,
                'repair': repair_report,
            }
            yield f"data: {json.dumps(stats)}\n\n"

            # ── Record success in request history ──
            request_record["status"] = "success"
            request_record["duration_audio"] = round(total_duration, 1)
            request_record["processing_time"] = round(elapsed, 1)
            request_record["rtf"] = rtf
            request_record["segments"] = segment_count
            request_record["words"] = len(all_word_timings)

            # Record performance metric for this model
            if total_duration > 0:
                _record_metric(resolved, rtf)

        except Exception as e:
            elapsed = time.time() - start if 'start' in dir() else time.time() - request_start
            error_str = str(e)
            error_type = type(e).__name__

            # ── Detect specific error categories ──
            is_cuda_oom = "out of memory" in error_str.lower() or "CUDA" in error_str
            is_corrupt_file = "Invalid data" in error_str or "Errno 1094995529" in error_str
            is_empty_file = "Invalid data" in error_str and file_size_bytes < 1024

            if is_cuda_oom:
                _log.error(f"[{request_id}] CUDA OUT OF MEMORY: {error_str}")
                _log.error(f"[{request_id}] Cleaning GPU memory...")
                _cleanup_gpu_memory()
                user_error = "GPU out of memory — try a shorter audio file or use fast_mode=1"
            elif is_corrupt_file:
                _log.error(f"[{request_id}] CORRUPT/INVALID FILE: {audio_filename} ({file_size_mb:.1f} MB)")
                user_error = f"Invalid audio file: {audio_filename}"
            elif is_empty_file:
                _log.error(f"[{request_id}] EMPTY FILE: {audio_filename}")
                user_error = "Empty or invalid audio file"
            else:
                _log.error(f"[{request_id}] ERROR ({error_type}): {error_str}")
                _log.error(f"[{request_id}] Traceback:\n{_tb_module.format_exc()}")
                user_error = error_str

            request_record["status"] = "error"
            request_record["error"] = f"{error_type}: {error_str[:200]}"
            request_record["error_category"] = "cuda_oom" if is_cuda_oom else "corrupt_file" if is_corrupt_file else "unknown"

            yield f"data: {json.dumps({'type': 'error', 'error': user_error, 'error_type': error_type, 'request_id': request_id})}\n\n"

        finally:
            # ── Always release GPU lock ──
            _transcribe_active = False
            _transcribe_active_info = None
            _transcribe_lock.release()

            # ── Cleanup temp files ──
            cleanup_paths = [trimmed_path, normalized["path"]]
            if owns_tmp_path:
                cleanup_paths.append(tmp_path)
            for path in cleanup_paths:
                if path:
                    try:
                        os.unlink(path)
                    except OSError:
                        pass
            _release_audio_session_use(audio_session_id)

            # ── Post-transcription GPU cleanup ──
            _cleanup_gpu_memory()
            _log_memory_state(f"{request_id} POST-TRANSCRIBE")

            # ── Record in history ──
            request_record["end_time"] = datetime.now(timezone.utc).isoformat()
            request_record["total_wall_time"] = round(time.time() - request_start, 1)
            _request_history.append(request_record)

    # ── תמלול כמשימה עם מספר, שסגירת הדף אינה מאבדת ──
    #
    # ללא זה התוצאה נשלחת רק בחיבור החי: סוגרים את הדף באמצע, השרת
    # ממשיך לעבוד ואין לאן להחזיר את מה שיצא. העבודה הולכת לאיבוד.
    #
    # כאן אותה עבודה בדיוק רצה בשרת, וכל מה שהיא מוציאה נשמר לפי
    # הסדר. הדף מקבל מספר ומתחבר אליו — ויכול להתחבר שוב, כמה פעמים
    # שצריך. אותה פונקציה פולטת את אותן שורות בשני המצבים, ולכן אין
    # כאן מסלול שני שעלול להיפרד מהראשון בשקט.
    if background:
        gen = generate()
        job_id = _transcribe_jobs.create(
            filename=audio_filename,
            model=resolved,
            language=language,
            duration=round(known_duration, 2),
        )

        def _drain_into_job():
            try:
                for chunk in gen:
                    _transcribe_jobs.record(job_id, chunk)
                    if _transcribe_jobs.is_cancelled(job_id):
                        # סוגר את העבודה בדיוק כמו שסגירת החיבור עושה:
                        # היא נעצרת במקום שבה היא עומדת, ומשחררת את
                        # כרטיס המסך ואת הקבצים הזמניים בדרך החוצה.
                        gen.close()
                        _transcribe_jobs.record(
                            job_id,
                            f"data: {json.dumps({'type': 'error', 'error': 'התמלול בוטל'})}\n\n",
                        )
                        break
            except Exception as job_err:
                _log.error(f"[{request_id}] background job failed: {job_err}")
                _transcribe_jobs.record(
                    job_id,
                    f"data: {json.dumps({'type': 'error', 'error': str(job_err)})}\n\n",
                )
            finally:
                _transcribe_jobs.finish(job_id)

        threading.Thread(target=_drain_into_job, daemon=True).start()
        _log.info(f"[{request_id}] background job {job_id} started for {audio_filename}")
        return jsonify({
            "job_id": job_id,
            "duration": round(known_duration, 2),
            "model": resolved,
        })

    response = Response(generate(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })

    def cleanup_if_never_started():
        # דפדפן שנסגר בזמן ההמתנה בתור: הפונקציה לא התחילה לרוץ, ולכן גם שלב הניקוי שלה
        # לא רץ, והקובץ שהועלה נשאר בכונן (מפת הכשלים 06.12.2026, ממצא 12).
        if stream_started["yes"]:
            return
        for path in (trimmed_path, tmp_path if owns_tmp_path else None):
            if path:
                try:
                    os.unlink(path)
                except OSError:
                    pass
        _release_audio_session_use(audio_session_id)

    response.call_on_close(cleanup_if_never_started)
    return response


# ── קריאה חזרה ממשימת תמלול ───────────────────────────────────────

@app.route("/transcribe-jobs", methods=["GET"])
def transcribe_jobs_list():
    """המשימות האחרונות, בלי השורות עצמן.

    זה מה שהדף שואל ברגע שהוא נפתח: "יש משהו שרץ עכשיו?"
    """
    return jsonify({"jobs": _transcribe_jobs.listing()})


@app.route("/transcribe-job/<job_id>", methods=["GET"])
def transcribe_job_status(job_id):
    """איפה המשימה עומדת, בלי להוריד את כל מה שיצא."""
    snap = _transcribe_jobs.snapshot(job_id)
    if snap is None:
        return jsonify({"error": "Job not found"}), 404
    return jsonify(snap)


@app.route("/transcribe-job/<job_id>/cancel", methods=["POST"])
def transcribe_job_cancel(job_id):
    """עוצר משימה.

    סגירת החיבור כבר אינה מספיקה: העבודה אינה תלויה בו. בלי הנקודה
    הזאת, לחיצה על "עצור" הייתה מנתקת את הדף והעבודה הייתה ממשיכה
    לתפוס את כרטיס המסך עד הסוף.
    """
    if not _transcribe_jobs.cancel(job_id):
        return jsonify({"error": "Job not found"}), 404
    return jsonify({"cancelled": True})


@app.route("/transcribe-job/<job_id>/stream", methods=["GET"])
def transcribe_job_stream(job_id):
    """מחבר את הדף אל משימה — מההתחלה או מהמקום שהוא הגיע אליו.

    `from` הוא מספר השורות שהדף כבר קיבל. דף שנפתח מחדש שולח אפס
    ומקבל את הכל; דף שרק איבד חיבור לרגע שולח את מה שיש לו וממשיך
    משם, בלי כפילות ובלי חור.

    זרם ההתחברות מוציא בדיוק את אותן שורות של התמלול הישיר, ולכן
    הדף מריץ עליו את אותו קוד קריאה.
    """
    snap = _transcribe_jobs.snapshot(job_id)
    if snap is None:
        return jsonify({"error": "Job not found"}), 404

    try:
        from_index = max(0, int(request.args.get("from", "0")))
    except (TypeError, ValueError):
        from_index = 0

    def replay():
        index = from_index
        last_ping = time.time()
        while True:
            events, status = _transcribe_jobs.events_from(job_id, index)
            if events is None:
                yield f"data: {json.dumps({'type': 'error', 'error': 'המשימה אינה קיימת יותר'})}\n\n"
                return
            for chunk in events:
                index += 1
                yield chunk
            if events:
                last_ping = time.time()
            if status != "running":
                return
            # שורת סימון שאינה תוכן: שומרת על החיבור פתוח כששקט,
            # כדי שהדפדפן לא ינתק תמלול ארוך בין קטע לקטע.
            if time.time() - last_ping > 15:
                last_ping = time.time()
                yield ": keep-alive\n\n"
            time.sleep(0.25)

    return Response(replay(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })


@app.route("/transcribe-live", methods=["POST"])
def transcribe_live():
    """Transcribe a short audio chunk for live/real-time transcription.

    Optimized for low-latency: uses beam_size=1, no VAD filter.
    Accepts audio chunks (typically 2-3 seconds each).
    Final mode (final=1): beam_size=3 + VAD + word timestamps for best accuracy.

    Form params:
        file: audio chunk (webm/wav/etc)
        model: whisper model id (optional)
        language: language code (optional, default 'he')
        final: '1' for final refine pass after stop
        loshon_kodesh: '1' to enable torani prompt/hotwords bias
        hotwords: comma-separated hotwords (merged with defaults)
        initial_prompt: optional user/profile prompt prefix
    """
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400

    audio_file = request.files["file"]
    language = request.form.get("language", "he")
    model_id = request.form.get("model", _request_default_model(language))
    is_final = str(request.form.get("final", "0")).lower() in ("1", "true", "yes")
    # Context from previous chunk (last N words) — used as initial_prompt for continuity
    live_context = request.form.get("context", "").strip()
    user_hotwords = request.form.get("hotwords", "").strip() or None
    loshon_kodesh = (request.form.get("loshon_kodesh", "0") or "0").strip().lower() in ("1", "true", "yes")
    user_initial_prompt = request.form.get("initial_prompt", "").strip() or None

    base_prompt, resolved_hotwords = _resolve_prompt_and_hotwords(
        language, user_initial_prompt, user_hotwords, loshon_kodesh
    )

    resolved = MODEL_REGISTRY.get(model_id, model_id)
    suffix = _safe_suffix(audio_file.filename)

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        audio_file.save(tmp)
        tmp_path = tmp.name

    # Quick silence detection: skip tiny files that are almost certainly silence.
    file_size = os.path.getsize(tmp_path)
    if not is_final and file_size < 2000:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        return jsonify({"text": "", "wordTimings": [], "processing_time": 0, "audio_duration": 0, "silent": True})

    # Live requests should not run inference in parallel on a single GPU.
    # A short lock timeout keeps latency predictable and avoids queue buildup.
    live_lock_wait = time.time()
    acquired = _transcribe_lock.acquire(timeout=6.0)
    if not acquired:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        return jsonify({
            "error": "Server busy (GPU) — try again",
            "retry_after_ms": 500,
        }), 429

    try:
        model = load_model(resolved)
        start = time.time()

        def _run_live(m):
            # Live mode: beam_size=2, VAD=True for better quality on 5s chunks.
            # Final mode: beam_size=3 for best quality, with VAD/word-timestamps.
            beam_size = 3 if is_final else 2
            vad_filter = True  # always filter silence — prevents garbage transcription
            with_timestamps = True if is_final else False
            # Build initial_prompt: combine Hebrew prefix + previous chunk context
            if is_final:
                prompt = base_prompt or ("תמלול בעברית." if language == "he" else None)
            elif live_context:
                # Carry last words from previous chunk for linguistic continuity
                if base_prompt:
                    prompt = f"{base_prompt} {live_context}".strip()
                else:
                    prompt = f"תמלול בעברית. {live_context}" if language == "he" else live_context
            else:
                prompt = base_prompt or ("תמלול בעברית." if language == "he" else None)
            safe_prompt, safe_hotwords = _fit_whisper_prompt_budget(m, prompt, resolved_hotwords)
            segments, info = m.transcribe(
                tmp_path,
                language=language if language != "auto" else None,
                word_timestamps=with_timestamps,
                beam_size=beam_size,
                vad_filter=vad_filter,
                condition_on_previous_text=True if is_final else False,
                without_timestamps=not with_timestamps,
                temperature=0.0,
                no_speech_threshold=0.6,
                suppress_blank=True,
                initial_prompt=safe_prompt,
                hotwords=safe_hotwords,
            )
            # Materialize segments to surface errors (e.g. flash attention)
            # inside this function rather than during lazy iteration.
            return list(segments), info

        try:
            segments, info = _run_live(model)
        except Exception as fa_err:
            if "flash attention" in str(fa_err).lower():
                model = _reload_model_without_flash(resolved)
                segments, info = _run_live(model)
            else:
                raise

        text_parts = []
        word_timings = []
        total_prob = 0.0
        prob_count = 0
        for segment in segments:
            seg_text = segment.text.strip()
            if not seg_text:
                continue
            text_parts.append(seg_text)
            if segment.words:
                for w in segment.words:
                    word_timings.append({
                        "word": w.word.strip(),
                        "start": round(w.start, 3),
                        "end": round(w.end, 3),
                        "probability": round(w.probability, 3),
                    })
                    total_prob += w.probability
                    prob_count += 1

        text = " ".join(text_parts)
        elapsed = time.time() - start
        avg_confidence = round(total_prob / prob_count, 3) if prob_count > 0 else None

        return jsonify({
            "text": text,
            "wordTimings": word_timings,
            "language": info.language,
            "processing_time": round(elapsed, 3),
            "audio_duration": round(info.duration, 2),
            "lock_wait_ms": round((time.time() - live_lock_wait) * 1000, 1),
            "final": is_final,
            "confidence": avg_confidence,
            "run_report": engine_report.run_report(engine_report.actual_engine(model), None, get_device()),
        })

    except Exception as e:
        _log.error(f"Live transcription error: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        try:
            _transcribe_lock.release()
        except RuntimeError:
            pass
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


# ─── YouTube URL Download + Transcribe ────────────────────────────────────────

# ============================================================
# YouTube Module — yt-dlp + ffmpeg job pipeline
# ============================================================
# Endpoints:
#   POST /yt/info           → metadata (title, duration, thumbnail, hebrew subs?)
#   POST /yt/job            → start async job: audio/video/transcribe/full
#   GET  /yt/status/<id>    → poll progress + output files
#   GET  /yt/file/<id>/<name> → download a produced file
# ============================================================
_YT_JOBS: dict = {}
_YT_JOBS_LOCK = threading.Lock()
_YT_ROOT = Path(tempfile.gettempdir()) / "lovable_yt"
YT_JOB_TTL_SECONDS = 24 * 3600     # הורדת סרטון נמחקת יום אחרי שנוצרה
_YT_ROOT.mkdir(exist_ok=True)
_YT_URL_RE = __import__("re").compile(
    r"^https?://(www\.|m\.)?(youtube\.com/(watch\?v=|shorts/|live/)|youtu\.be/)[\w\-]+"
)

# Parses yt-dlp progress lines:
# [download]  35.4% of  123.45MiB at    2.34MiB/s ETA 00:45
_YT_PROGRESS_RE = __import__("re").compile(
    r'\[download\]\s+([\d.]+)%\s+of\s+~?\s*([\d.]+)(KiB|MiB|GiB)(?:.*?at\s+([\d.]+)(KiB|MiB|GiB)/s)?',
    __import__("re").IGNORECASE,
)

def _mb(val: float, unit: str) -> float:
    """Convert KiB/MiB/GiB value to MiB."""
    u = unit.lower()
    if u == "kib": return val / 1024.0
    if u == "gib": return val * 1024.0
    return float(val)

def _yt_update(job_id: str, **patch):
    with _YT_JOBS_LOCK:
        if job_id in _YT_JOBS:
            _YT_JOBS[job_id].update(patch)
            _YT_JOBS[job_id]["updated_at"] = time.time()

def _yt_has_ytdlp() -> bool:
    import subprocess
    try:
        subprocess.run(["yt-dlp", "--version"], capture_output=True, timeout=10, check=True)
        return True
    except Exception:
        return False

_YT_TRANSIENT_HTTP_ERRORS = (
    "http error 403",
    "http error 429",
    "forbidden",
    "requested format is not available",
)


def _yt_should_retry_download(error_text: str) -> bool:
    """Return True when a fresh media URL and conservative retry may recover."""
    lowered = error_text.lower()
    return any(marker in lowered for marker in _YT_TRANSIENT_HTTP_ERRORS)


def _yt_conservative_retry_cmd(cmd: list) -> list:
    """Build a retry command using YouTube's embedded client and EJS solver."""
    retry_cmd = list(cmd)
    try:
        fragments_idx = retry_cmd.index("--concurrent-fragments")
        retry_cmd[fragments_idx + 1] = "1"
    except (ValueError, IndexError):
        retry_cmd[1:1] = ["--concurrent-fragments", "1"]

    # The default android_vr media URL can be rejected when YouTube enforces a
    # proof-of-origin token. web_embedded does not require that token, but it
    # needs yt-dlp's official EJS challenge solver for the signed format URLs.
    retry_cmd[1:1] = [
        "--force-ipv4",
        "--remote-components", "ejs:github",
        "--extractor-args", "youtube:player_client=web_embedded",
        "--extractor-retries", "3",
        "--retry-sleep", "2",
    ]
    return retry_cmd


def _run_ytdlp(cmd: list, job_id: str, track_key: str = "dl", timeout: int = 900,
               progress_range: tuple = (10, 48)) -> None:
    """
    Run yt-dlp, stream output line-by-line, parse progress and update
    _YT_JOBS[job_id] in real-time with download speed + progress fields.

    Fields written to the job dict (prefixed by track_key):
        {key}_pct          — % complete (0–100)
        {key}_dl_mb        — MB downloaded so far
        {key}_total_mb     — total file size in MB
        {key}_speed_mb     — current speed in MB/s

    Also updates progress_pct (overall 0–100) mapped to progress_range.
    """
    import subprocess, threading

    commands = [cmd]
    first_error = ""
    attempt = 0

    while attempt < len(commands):
        active_cmd = commands[attempt]
        stderr_lines: list = []
        proc = subprocess.Popen(
            active_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )

        def _read_stderr():
            for line in proc.stderr:
                stderr_lines.append(line.rstrip())

        stderr_thread = threading.Thread(target=_read_stderr, daemon=True)
        stderr_thread.start()

        p_start, p_end = progress_range
        for raw_line in proc.stdout:
            line = raw_line.rstrip()
            m = _YT_PROGRESS_RE.search(line)
            if m:
                pct = float(m.group(1))
                total_mb = _mb(float(m.group(2)), m.group(3))
                dl_mb = round(total_mb * pct / 100.0, 2)
                overall_pct = round(p_start + (pct / 100.0) * (p_end - p_start), 1)
                patch: dict = {
                    f"{track_key}_pct": pct,
                    f"{track_key}_dl_mb": dl_mb,
                    f"{track_key}_total_mb": round(total_mb, 2),
                    "progress_pct": overall_pct,
                }
                if m.group(4):
                    patch[f"{track_key}_speed_mb"] = round(_mb(float(m.group(4)), m.group(5)), 2)
                _yt_update(job_id, **patch)

        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            stderr_thread.join(2)
            raise RuntimeError(f"yt-dlp timed out after {timeout}s")

        stderr_thread.join(5)
        if proc.returncode == 0:
            if attempt:
                _yt_update(job_id, auto_retry_status="recovered")
            return

        err_tail = "\n".join(stderr_lines[-5:]) or "unknown error"
        if not first_error:
            first_error = err_tail

        if attempt == 0 and _yt_should_retry_download(err_tail):
            commands.append(_yt_conservative_retry_cmd(cmd))
            _yt_update(
                job_id,
                auto_retry_status="retrying",
                auto_retry_reason=err_tail[:240],
                message="YouTube חסם את כתובת המדיה; עובר אוטומטית למסלול embedded מאומת",
            )
            time.sleep(2)
            attempt += 1
            continue

        combined_error = err_tail
        if attempt:
            _yt_update(job_id, auto_retry_status="failed")
            combined_error = f"initial: {first_error}\nembedded retry: {err_tail}"
        raise RuntimeError(f"yt-dlp failed (rc={proc.returncode}): {combined_error[:400]}")

def _yt_audio_fmt_args(audio_format: str) -> list:
    """Return yt-dlp -f / postprocess args for the requested audio format."""
    if audio_format == "best":
        # Native — no re-encode, fastest
        return ["-f", "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio"]
    if audio_format in ("mp3", "wav", "opus", "m4a"):
        return ["-f", "bestaudio", "--extract-audio", "--audio-format", audio_format, "--audio-quality", "0"]
    return ["-f", "bestaudio"]

def _yt_speed_flags(concurrent_fragments: int = 4) -> list:
    """Speed flags with a conservative, bounded fragment count."""
    fragments = max(1, min(8, int(concurrent_fragments or 4)))
    return [
        "--concurrent-fragments", str(fragments),
        "--buffer-size", "65536",       # 64KB read buffer
        "--retries", "10",              # retry failed downloads
        "--fragment-retries", "10",     # retry failed fragments
        "--continue",                    # resume interrupted downloads
        "--newline",                     # one progress line per newline (for parsing)
    ]

def _yt_run_job(job_id: str, params: dict):
    import subprocess, shutil, json as _json, hashlib
    from concurrent.futures import ThreadPoolExecutor
    job_dir = _YT_ROOT / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    url = params["url"]
    mode = params.get("mode", "audio")
    language = (params.get("language") or "auto").strip().lower()
    if language != "auto" and not re.fullmatch(r"[a-z]{2}", language):
        language = "auto"
    audio_format = params.get("audio_format", "best")
    video_quality = params.get("video_quality", "720")
    performance_profile = params.get("performance_profile", "stable")
    if performance_profile not in ("stable", "safe-accelerated"):
        performance_profile = "stable"
    accelerated = performance_profile == "safe-accelerated"
    fragment_workers = 8 if accelerated else 4
    job_started = time.perf_counter()
    prewarm_executor = None
    prewarm_future = None
    outputs: list = []

    try:
        _yt_update(
            job_id,
            status="downloading",
            phase="download",
            phase_started_at=time.time(),
            progress_pct=8,
            performance_profile=performance_profile,
            fragment_workers=fragment_workers,
        )

        need_audio = mode in ("audio", "transcribe", "full")
        need_video = mode in ("video", "full")
        needs_transcription = mode in ("transcribe", "full")
        target_model = (params.get("model") or _request_default_model(language)) if needs_transcription else None
        resolved_target = MODEL_REGISTRY.get(target_model, target_model) if target_model else None
        model_was_cached = bool(
            resolved_target and any(key.startswith(resolved_target + "::") for key in _model_cache)
        )

        # Safe acceleration: overlap model loading with network download. The
        # same model and inference parameters are used, and the transcription
        # lock prevents a second GPU inference from competing for memory.
        if accelerated and needs_transcription:
            resolved_prewarm = resolved_target

            def _prewarm_model():
                started = time.perf_counter()
                _yt_update(job_id, model_prewarm_status="running")
                with _transcribe_lock:
                    warmed = load_model(resolved_prewarm)
                _yt_update(
                    job_id,
                    model_prewarm_status="done",
                    model_prewarm_sec=round(time.perf_counter() - started, 3),
                )
                return warmed

            prewarm_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="yt-prewarm")
            prewarm_future = prewarm_executor.submit(_prewarm_model)

        download_started = time.perf_counter()

        def _download_audio(prog_range=(8, 46)):
            tmpl = str(job_dir / "audio.%(ext)s")
            cmd = (["yt-dlp", "--no-playlist", "-o", tmpl]
                   + _yt_speed_flags(fragment_workers)
                   + _yt_audio_fmt_args(audio_format)
                   + [url])
            _run_ytdlp(cmd, job_id, track_key="audio", timeout=900,
                       progress_range=prog_range)
            af = next((p for p in job_dir.iterdir()
                       if p.name.startswith("audio.") and not p.suffix == ".part"), None)
            if not af:
                raise RuntimeError("Audio file not produced")
            return af

        def _download_video(prog_range=(8, 46)):
            tmpl = str(job_dir / "video.%(ext)s")
            fmt = f"bestvideo[height<={video_quality}]+bestaudio/best[height<={video_quality}]"
            cmd = (["yt-dlp", "--no-playlist", "-f", fmt,
                    "--merge-output-format", "mp4", "-o", tmpl]
                   + _yt_speed_flags(fragment_workers)
                   + [url])
            _run_ytdlp(cmd, job_id, track_key="video", timeout=1800,
                       progress_range=prog_range)
            return next((p for p in job_dir.iterdir()
                         if p.name.startswith("video.") and not p.suffix == ".part"), None)

        audio_file = None
        video_file = None

        if need_audio and need_video:
            # Download audio + video in parallel; split overall progress range
            with ThreadPoolExecutor(max_workers=2) as ex:
                fut_audio = ex.submit(_download_audio, (8, 28))
                fut_video = ex.submit(_download_video, (28, 46))
                audio_file = fut_audio.result()
                video_file = fut_video.result()
        elif need_audio:
            audio_file = _download_audio()
        elif need_video:
            video_file = _download_video()

        if audio_file:
            outputs.append({
                "kind": "audio",
                "url": f"/yt/file/{job_id}/{audio_file.name}",
                "filename": audio_file.name,
                "size": audio_file.stat().st_size,
            })
        if video_file:
            outputs.append({
                "kind": "video",
                "url": f"/yt/file/{job_id}/{video_file.name}",
                "filename": video_file.name,
                "size": video_file.stat().st_size,
            })
        download_sec = time.perf_counter() - download_started
        _yt_update(
            job_id,
            status="preparing_audio" if needs_transcription else "finalizing",
            phase="prepare_audio" if needs_transcription else "finalize",
            phase_started_at=time.time(),
            progress_pct=48 if needs_transcription else 96,
            download_sec=round(download_sec, 3),
            output_files=outputs,
        )

        # TRANSCRIBE branch
        if needs_transcription:
            audio_file = next((p for p in job_dir.iterdir() if p.name.startswith("audio.")), None)
            if not audio_file:
                raise RuntimeError("No audio to transcribe")
            resolved = resolved_target
            model_started = time.perf_counter()
            _yt_update(job_id, status="loading_model", phase="load_model", phase_started_at=time.time(), progress_pct=50)
            if prewarm_future is not None:
                try:
                    model = prewarm_future.result()
                except Exception as prewarm_error:
                    _yt_update(job_id, model_prewarm_status="fallback", model_prewarm_error=str(prewarm_error)[:240])
                    model = load_model(resolved)
            else:
                model = load_model(resolved)
            model_ready_sec = time.perf_counter() - model_started
            _yt_update(
                job_id,
                status="preparing_audio",
                phase="prepare_audio",
                phase_started_at=time.time(),
                progress_pct=53,
                model_ready_sec=round(model_ready_sec, 3),
            )
            transcribe_started = time.perf_counter()
            pressure = engine_report.machine_pressure()
            yt_batch = auto_batch_size()

            def _run_yt_transcribe(m):
                """Transcribe, reporting a real percentage as segments arrive.

                The generator is consumed here rather than materialized in one
                call, so the job advances continuously across 55→94 instead of
                parking on a fixed number for the whole transcription.
                """
                from faster_whisper import BatchedInferencePipeline
                pipeline = BatchedInferencePipeline(model=m)
                segs_gen, info_ = pipeline.transcribe(
                    str(audio_file),
                    language=language if language != "auto" else None,
                    beam_size=3,
                    word_timestamps=True,
                    batch_size=yt_batch,
                    initial_prompt="תמלול שיחה בעברית." if language == "he" else None,
                )
                total_sec_ = float(getattr(info_, "duration", 0) or 0)
                collected = []
                last_pct = 55
                first_segment_at = None
                _yt_update(
                    job_id,
                    status="transcribing",
                    phase="transcribe",
                    phase_started_at=time.time(),
                    progress_pct=55,
                    transcribe_total_sec=round(total_sec_, 1),
                )
                for seg in segs_gen:
                    if first_segment_at is None:
                        first_segment_at = time.perf_counter()
                        _yt_update(job_id, first_segment_sec=round(first_segment_at - transcribe_started, 3))
                    collected.append(seg)
                    if total_sec_ > 0:
                        pct = 55 + int(min(1.0, max(0.0, seg.end / total_sec_)) * 39)
                        if pct > last_pct:
                            last_pct = pct
                            _yt_update(
                                job_id,
                                progress_pct=pct,
                                transcribe_sec=round(float(seg.end), 1),
                                transcribe_total_sec=round(total_sec_, 1),
                                transcribe_segments=len(collected),
                            )
                return collected, info_

            with _transcribe_lock:
                # Same fallback every other transcription path already has: the
                # flash-attention kernel only fails once inference actually runs,
                # so without this the whole job dies on an unsupported GPU.
                try:
                    segments, info = _run_yt_transcribe(model)
                except Exception as fa_err:
                    if "flash attention" in str(fa_err).lower():
                        _yt_update(job_id, progress_pct=53, transcribe_segments=0)
                        model = _reload_model_without_flash(resolved)
                        segments, info = _run_yt_transcribe(model)
                    else:
                        raise

            # Write TXT
            txt_path = job_dir / "transcript.txt"
            txt_path.write_text(
                " ".join(s.text.strip() for s in segments if s.text.strip()),
                encoding="utf-8",
            )
            transcript_text = txt_path.read_text(encoding="utf-8")
            # Write SRT
            def _ts(t):
                h = int(t // 3600); m = int((t % 3600) // 60); s = t % 60
                return f"{h:02d}:{m:02d}:{int(s):02d},{int((s - int(s)) * 1000):03d}"
            srt_lines = []
            for i, seg in enumerate(segments, 1):
                srt_lines.append(f"{i}\n{_ts(seg.start)} --> {_ts(seg.end)}\n{seg.text.strip()}\n")
            (job_dir / "transcript.srt").write_text("\n".join(srt_lines), encoding="utf-8")
            # Write JSON — includes word-level timings so the editor can wire the
            # transcript to the audio immediately, with no re-alignment pass.
            word_timings = [
                {
                    "word": w.word.strip(),
                    "start": round(float(w.start), 3),
                    "end": round(float(w.end), 3),
                    "probability": round(float(getattr(w, "probability", 0.0) or 0.0), 4),
                }
                for s in segments
                for w in (s.words or [])
                if w.word and w.word.strip() and w.end >= w.start
            ]
            (job_dir / "transcript.json").write_text(_json.dumps({
                "language": info.language,
                "duration": info.duration,
                "segments": [{"start": s.start, "end": s.end, "text": s.text} for s in segments],
                "wordTimings": word_timings,
            }, ensure_ascii=False, indent=2), encoding="utf-8")

            for kind, name in [("txt", "transcript.txt"), ("srt", "transcript.srt"), ("json", "transcript.json")]:
                outputs.append({
                    "kind": kind,
                    "url": f"/yt/file/{job_id}/{name}",
                    "filename": name,
                    "size": (job_dir / name).stat().st_size,
                })
            transcribe_sec = time.perf_counter() - transcribe_started
            audio_duration = float(getattr(info, "duration", 0) or 0)
            metrics = {
                "profile": performance_profile,
                "model": resolved,
                "model_was_cached": model_was_cached,
                "run_report": engine_report.run_report(
                    engine_report.actual_engine(model), None, get_device(), batch_size=yt_batch, pressure=pressure),
                "audio_duration_sec": round(audio_duration, 3),
                "download_sec": round(download_sec, 3),
                "model_ready_sec": round(model_ready_sec, 3),
                "transcribe_sec": round(transcribe_sec, 3),
                "rtf": round(transcribe_sec / audio_duration, 5) if audio_duration > 0 else None,
                "segments": len(segments),
                "words": len(transcript_text.split()),
                "transcript_sha256": hashlib.sha256(transcript_text.encode("utf-8")).hexdigest(),
                "fragment_workers": fragment_workers,
            }
            _yt_update(
                job_id,
                status="finalizing",
                phase="finalize",
                phase_started_at=time.time(),
                progress_pct=97,
                metrics=metrics,
                output_files=outputs,
            )

        total_sec = time.perf_counter() - job_started
        with _YT_JOBS_LOCK:
            current_metrics = dict((_YT_JOBS.get(job_id) or {}).get("metrics") or {})
        current_metrics["total_sec"] = round(total_sec, 3)
        current_metrics.setdefault("profile", performance_profile)
        current_metrics.setdefault("download_sec", round(download_sec, 3))
        current_metrics.setdefault("fragment_workers", fragment_workers)
        _yt_update(job_id, status="done", phase="done", phase_started_at=time.time(), progress_pct=100, metrics=current_metrics, output_files=outputs)
    except Exception as exc:
        _yt_update(job_id, status="error", error=str(exc))
    finally:
        if prewarm_executor is not None:
            prewarm_executor.shutdown(wait=False, cancel_futures=True)


_SUBTITLE_LANGUAGE_METADATA = {
    "he": "heb", "iw": "heb", "en": "eng", "de": "deu",
    "fr": "fra", "es": "spa", "yi": "yid",
}


def _subtitle_timestamp(seconds: float) -> str:
    value = max(0.0, float(seconds))
    hours = int(value // 3600)
    minutes = int((value % 3600) // 60)
    secs = value % 60
    return f"{hours:02d}:{minutes:02d}:{int(secs):02d},{int((secs - int(secs)) * 1000):03d}"


def _write_subtitle_srt(path: Path, segments: list) -> None:
    lines = []
    for index, segment in enumerate(segments, 1):
        start = float(segment.get("start", 0))
        end = max(start + 0.05, float(segment.get("end", start + 0.05)))
        text = str(segment.get("text", "")).strip()
        if not text:
            continue
        lines.append(f"{index}\n{_subtitle_timestamp(start)} --> {_subtitle_timestamp(end)}\n{text}\n")
    if not lines:
        raise ValueError("Subtitle track has no timed text")
    path.write_text("\n".join(lines), encoding="utf-8-sig")


@app.route("/media/subtitles", methods=["POST"])
def media_mux_subtitles():
    """Mux timed subtitle tracks into an uploaded video and return an MP4."""
    import shutil
    import subprocess
    from flask import after_this_request, send_file

    upload = request.files.get("video")
    if upload is None or not upload.filename:
        return jsonify({"error": "Video file is required"}), 400
    suffix = _safe_suffix(upload.filename, "")
    if suffix not in {".mp4", ".mkv", ".mov", ".webm", ".avi", ".wmv", ".3gp"}:
        return jsonify({"error": "Unsupported video format"}), 400
    try:
        tracks = json.loads(request.form.get("tracks") or "[]")
    except json.JSONDecodeError:
        return jsonify({"error": "Invalid subtitle tracks JSON"}), 400
    if not isinstance(tracks, list) or not 1 <= len(tracks) <= 6:
        return jsonify({"error": "Choose between 1 and 6 subtitle tracks"}), 400
    if not _check_ffmpeg():
        return jsonify({"error": "FFmpeg is not available"}), 503

    work_dir = Path(tempfile.mkdtemp(prefix="subtitle_mux_"))
    video_path = work_dir / f"input{suffix}"
    output_path = work_dir / "video-with-subtitles.mp4"  # נקבע מחדש לפי המכולה
    try:
        upload.save(video_path)
        subtitle_paths = []
        for index, track in enumerate(tracks):
            if not isinstance(track, dict) or not isinstance(track.get("segments"), list):
                raise ValueError("Invalid subtitle track")
            language = str(track.get("language") or "und").lower()[:8]
            label = str(track.get("label") or language).strip()[:80]
            subtitle_path = work_dir / f"subtitles.{language}.{index}.srt"
            _write_subtitle_srt(subtitle_path, track["segments"])
            subtitle_paths.append((subtitle_path, language, label))

        # איך הכתוביות נכנסות. ההבחנה אינה טכנית אלא מעשית: קובץ עם
        # מסלול כתוביות אינו מציג אותן מעצמו, והמשתמש פותח אותו, לא
        # רואה כלום, וחושב שהחיבור נכשל.
        #
        #   track          מסלול נפרד, כבוי. צריך להדליק בנגן.
        #   default-track  מסלול מסומן כברירת מחדל. נגנים שתומכים
        #                  בסימון ידליקו לבד.
        #   burned         הכתוביות נכנסות לתמונה. תמיד נראות, בשום
        #                  נגן אי אפשר לכבות, ושפה אחת בלבד.
        mode = (request.form.get("mode") or "default-track").strip()
        if mode not in ("track", "default-track", "burned"):
            mode = "default-track"

        # באיזו מכולה יוצא הקובץ. זה נראה כמו פרט טכני, והתברר
        # שהוא מכריע: נבדק בפועל בנגן של חלונות, ושם קובץ mp4 עם
        # מסלול כתוביות מסוג mov_text פשוט אינו מופיע בתפריט
        # הכתוביות — הנגן כן מציג את מסלול הקול, כלומר הוא קורא את
        # רשימת המסלולים ומדלג על זה. אותו תמלול בדיוק, במכולה mkv
        # ובפורמט srt, מופיע בתפריט ומוצג על המסך.
        #
        # לכן ברירת המחדל למסלול היא mkv: אין טעם במסלול שאי אפשר
        # לראות. מי שצריך תאימות רחבה לשיתוף יבחר mp4 במפורש.
        container = (request.form.get("container") or "").strip().lower()
        if container not in ("mp4", "mkv"):
            container = "mp4" if mode == "burned" else "mkv"
        if mode == "burned":
            # בצריבה הכתוביות בתמונה, והמכולה אינה משנה דבר. mp4
            # מתאים יותר לשיתוף, ולכן הצריבה תמיד יוצאת כך.
            container = "mp4"
        output_path = work_dir / f"video-with-subtitles.{container}"

        if mode == "burned":
            # מסנן הכתוביות קורא את הנתיב כמחרוזת, ולכן תווים מיוחדים
            # בנתיב שוברים אותו. הרצה מתוך תיקיית העבודה עם שם קובץ
            # פשוט פותרת את זה בלי לנסות לברוח מכל תו.
            shutil.copyfile(subtitle_paths[0][0], work_dir / "burn.srt")
            command = [
                "ffmpeg", "-y", "-i", str(video_path),
                "-vf", "subtitles=burn.srt:force_style="
                       "'FontSize=22,BorderStyle=3,Outline=1,Alignment=2,MarginV=25'",
                # הצריבה מחייבת דחיסה מחדש של התמונה. השמע מועתק כמות
                # שהוא, כי אין סיבה לפגוע גם בו.
                "-c:v", "libx264", "-crf", "23", "-preset", "medium",
                "-c:a", "copy",
                "-movflags", "+faststart", str(output_path),
            ]
            result = subprocess.run(command, capture_output=True, text=True,
                                    timeout=3600, cwd=str(work_dir))
        else:
            command = ["ffmpeg", "-y", "-i", str(video_path)]
            for subtitle_path, _, _ in subtitle_paths:
                command.extend(["-i", str(subtitle_path)])
            command.extend(["-map", "0:v:0", "-map", "0:a?"])
            for input_index in range(1, len(subtitle_paths) + 1):
                command.extend(["-map", f"{input_index}:0"])
            # mov_text הוא פורמט הכתוביות היחיד ש-mp4 מכיר, ודווקא
            # אותו הנגן של חלונות אינו קורא. ב-mkv אפשר srt רגיל.
            subtitle_codec = "mov_text" if container == "mp4" else "srt"
            command.extend(["-c:v", "copy", "-c:a", "copy", "-c:s", subtitle_codec])
            for stream_index, (_, language, label) in enumerate(subtitle_paths):
                metadata_language = _SUBTITLE_LANGUAGE_METADATA.get(
                    language, language[:3] or "und")
                command.extend([
                    f"-metadata:s:s:{stream_index}", f"language={metadata_language}",
                    f"-metadata:s:s:{stream_index}", f"title={label}",
                ])
                if stream_index == 0 and mode == "default-track":
                    command.extend([f"-disposition:s:{stream_index}", "default"])
            # faststart הוא דגל של mp4 בלבד.
            if container == "mp4":
                command.extend(["-movflags", "+faststart"])
            command.append(str(output_path))
            result = subprocess.run(command, capture_output=True, text=True,
                                    timeout=1800)

        if result.returncode != 0 or not output_path.is_file():
            raise RuntimeError((result.stderr or "FFmpeg subtitle mux failed")[-1200:])

        @after_this_request
        def cleanup(response):
            response.call_on_close(lambda: shutil.rmtree(work_dir, ignore_errors=True))
            return response

        return send_file(
            output_path,
            mimetype="video/x-matroska" if container == "mkv" else "video/mp4",
            as_attachment=True,
            download_name=f"video-with-subtitles.{container}",
        )
    except ValueError as exc:
        shutil.rmtree(work_dir, ignore_errors=True)
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        shutil.rmtree(work_dir, ignore_errors=True)
        return jsonify({"error": str(exc)}), 500


@app.route("/yt/subtitles/<job_id>", methods=["POST"])
def yt_mux_subtitles(job_id):
    """Mux one or more translated timed-text tracks into the downloaded MP4."""
    import subprocess

    data = request.get_json(force=True) or {}
    tracks = data.get("tracks") or []
    if not isinstance(tracks, list) or not 1 <= len(tracks) <= 6:
        return jsonify({"error": "Choose between 1 and 6 subtitle tracks"}), 400

    with _YT_JOBS_LOCK:
        job = _YT_JOBS.get(job_id)
        if not job:
            return jsonify({"error": "Job not found"}), 404
        outputs = list(job.get("output_files") or [])

    job_dir = _YT_ROOT / job_id
    video_entry = next((item for item in outputs if item.get("kind") == "video"), None)
    video_path = job_dir / Path((video_entry or {}).get("filename") or "").name
    if not video_entry or not video_path.is_file():
        return jsonify({"error": "Downloaded video not found"}), 409
    if not _check_ffmpeg():
        return jsonify({"error": "FFmpeg is not available"}), 503

    subtitle_paths = []
    subtitle_outputs = []
    try:
        for index, track in enumerate(tracks):
            if not isinstance(track, dict) or not isinstance(track.get("segments"), list):
                return jsonify({"error": "Invalid subtitle track"}), 400
            language = str(track.get("language") or "und").lower()[:8]
            label = str(track.get("label") or language).strip()[:80]
            subtitle_path = job_dir / f"subtitles.{language}.{index}.srt"
            _write_subtitle_srt(subtitle_path, track["segments"])
            subtitle_paths.append((subtitle_path, language, label))
            subtitle_outputs.append({
                "kind": f"srt_{language}",
                "url": f"/yt/file/{job_id}/{subtitle_path.name}",
                "filename": subtitle_path.name,
                "size": subtitle_path.stat().st_size,
                "language": language,
                "label": label,
            })

        output_path = job_dir / "video-with-subtitles.mp4"
        command = ["ffmpeg", "-y", "-i", str(video_path)]
        for subtitle_path, _, _ in subtitle_paths:
            command.extend(["-i", str(subtitle_path)])
        command.extend(["-map", "0:v:0", "-map", "0:a?"])
        for input_index in range(1, len(subtitle_paths) + 1):
            command.extend(["-map", f"{input_index}:0"])
        command.extend(["-c:v", "copy", "-c:a", "copy", "-c:s", "mov_text"])
        for stream_index, (_, language, label) in enumerate(subtitle_paths):
            metadata_language = _SUBTITLE_LANGUAGE_METADATA.get(language, language[:3] or "und")
            command.extend([
                f"-metadata:s:s:{stream_index}", f"language={metadata_language}",
                f"-metadata:s:s:{stream_index}", f"title={label}",
            ])
            if stream_index == 0:
                command.extend([f"-disposition:s:{stream_index}", "default"])
        command.extend(["-movflags", "+faststart", str(output_path)])

        _yt_update(job_id, status="muxing_subtitles", phase="subtitles", progress_pct=99)
        result = subprocess.run(command, capture_output=True, text=True, timeout=1800)
        if result.returncode != 0 or not output_path.is_file():
            error_tail = (result.stderr or "FFmpeg subtitle mux failed")[-1200:]
            raise RuntimeError(error_tail)

        final_output = {
            "kind": "subtitled_video",
            "url": f"/yt/file/{job_id}/{output_path.name}",
            "filename": output_path.name,
            "size": output_path.stat().st_size,
            "languages": [language for _, language, _ in subtitle_paths],
        }
        final_outputs = [
            item for item in outputs
            if item.get("kind") != "subtitled_video" and not str(item.get("kind", "")).startswith("srt_")
        ] + subtitle_outputs + [final_output]
        _yt_update(
            job_id, status="done", phase="done", progress_pct=100,
            output_files=final_outputs, subtitle_languages=final_output["languages"],
        )
        return jsonify({"output_files": final_outputs})
    except Exception as exc:
        _yt_update(job_id, status="done", phase="done", progress_pct=100, subtitle_error=str(exc))
        return jsonify({"error": str(exc)}), 500


@app.route("/yt/info", methods=["POST"])
def yt_info():
    import subprocess, json as _json
    data = request.get_json(force=True) or {}
    url = (data.get("url") or "").strip()
    if not url or not _YT_URL_RE.match(url):
        return jsonify({"error": "Invalid YouTube URL"}), 400
    if not _yt_has_ytdlp():
        return jsonify({"error": "yt-dlp not installed"}), 500
    try:
        r = subprocess.run(
            ["yt-dlp", "--no-playlist", "--dump-single-json", "--skip-download", url],
            capture_output=True, text=True, timeout=30,
        )
        if r.returncode != 0:
            return jsonify({"error": f"yt-dlp: {r.stderr[:300]}"}), 500
        info = _json.loads(r.stdout)
        subs = list((info.get("subtitles") or {}).keys()) + list((info.get("automatic_captions") or {}).keys())
        return jsonify({
            "id": info.get("id"),
            "title": info.get("title"),
            "thumbnail": info.get("thumbnail"),
            "uploader": info.get("uploader"),
            "duration": info.get("duration"),
            "subtitles": subs,
            "formats": [
                {"format_id": f.get("format_id"), "ext": f.get("ext"), "abr": f.get("abr"), "vbr": f.get("vbr"), "filesize": f.get("filesize")}
                for f in (info.get("formats") or [])[:50]
            ],
        })
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/yt/job", methods=["POST"])
def yt_job_start():
    import uuid
    data = request.get_json(force=True) or {}
    url = (data.get("url") or "").strip()
    mode = data.get("mode", "audio")
    if not url or not _YT_URL_RE.match(url):
        return jsonify({"error": "Invalid YouTube URL"}), 400
    if mode not in ("audio", "video", "transcribe", "full"):
        return jsonify({"error": "Invalid mode"}), 400
    performance_profile = data.get("performance_profile", "stable")
    if performance_profile not in ("stable", "safe-accelerated"):
        return jsonify({"error": "Invalid performance profile"}), 400
    if not _yt_has_ytdlp():
        return jsonify({"error": "yt-dlp not installed"}), 500

    job_id = uuid.uuid4().hex[:16]
    with _YT_JOBS_LOCK:
        _YT_JOBS[job_id] = {
            "id": job_id, "status": "pending", "progress_pct": 0,
            "phase": "queued", "phase_started_at": time.time(),
            "performance_profile": performance_profile,
            "output_files": [], "error": None,
            # real-time download metrics (updated during download)
            "audio_pct": 0, "audio_dl_mb": 0, "audio_total_mb": 0, "audio_speed_mb": 0,
            "video_pct": 0, "video_dl_mb": 0, "video_total_mb": 0, "video_speed_mb": 0,
            "created_at": time.time(), "updated_at": time.time(),
        }
    t = threading.Thread(target=_yt_run_job, args=(job_id, data), daemon=True)
    t.start()
    return jsonify({"job_id": job_id})


@app.route("/yt/status/<job_id>", methods=["GET"])
def yt_job_status(job_id):
    with _YT_JOBS_LOCK:
        job = _YT_JOBS.get(job_id)
        if not job:
            return jsonify({"error": "Job not found"}), 404
        return jsonify(dict(job))


def _contained_path(base: Path, *parts: str) -> "Path | None":
    """נתיב בתוך base, או None אם אחד החלקים מנסה לצאת ממנו.

    נחסמים: "..", חלק ריק או ".", נתיב מלא, כונן של חלונות (C:) ונתיב רשת (\\\\שרת).
    הבדיקה נעשית בשני סוגי הנתיבים, כי במחשב חלונות Path(a) / "C:/x" שווה ל-"C:/x" בלבד,
    ובנוסף מוודאים שהנתיב הסופי (אחרי קיצורי דרך) באמת נמצא בתוך base.
    """
    from pathlib import PurePosixPath, PureWindowsPath
    for part in parts:
        if part in ("", "."):
            return None
        for flavour in (PurePosixPath(part), PureWindowsPath(part)):
            if flavour.is_absolute() or flavour.drive or flavour.root or ".." in flavour.parts:
                return None
    root = base.resolve()
    target = base.joinpath(*parts).resolve()
    if root not in target.parents:
        return None
    return target


@app.route("/yt/file/<job_id>/<path:name>", methods=["GET"])
def yt_job_file(job_id, name):
    from flask import send_file
    safe = name.replace("..", "").lstrip("/\\")
    # בעבר: _YT_ROOT / job_id / safe בלי בדיקה. "/yt/file/../x" קרא קובץ מחוץ לתיקייה,
    # ובחלונות שם כמו "C:/Users/..." קרא כל קובץ במחשב. השרת מאזין לכל הרשת (0.0.0.0).
    fpath = _contained_path(_YT_ROOT, job_id, safe)
    if fpath is None or not fpath.is_file():
        return jsonify({"error": "File not found"}), 404
    # Editor/player fetches must remain in-app. Only explicit download links
    # request an attachment; otherwise browser download managers intercept the
    # fetch and the editor never receives the audio blob.
    as_download = request.args.get("download") == "1"
    return send_file(str(fpath), as_attachment=as_download, download_name=safe)


@app.route("/youtube-transcribe", methods=["POST"])
def youtube_transcribe():
    """Download audio from a YouTube URL using yt-dlp and transcribe it.
    Expects JSON body: { url, language?, model? }
    """
    import re as _re
    import subprocess

    data = request.get_json(force=True) or {}
    url = (data.get("url") or "").strip()
    language = data.get("language", "he")
    model_id = data.get("model") or _request_default_model(language)

    if not url:
        return jsonify({"error": "No URL provided"}), 400

    # Basic URL validation — only allow YouTube domains
    yt_pattern = r'^https?://(www\.)?(youtube\.com/watch\?v=|youtu\.be/|youtube\.com/shorts/)[\w\-]+'
    if not _re.match(yt_pattern, url):
        return jsonify({"error": "Invalid YouTube URL"}), 400

    # Check yt-dlp availability
    try:
        subprocess.run(["yt-dlp", "--version"], capture_output=True, timeout=10, check=True)
    except (FileNotFoundError, subprocess.CalledProcessError):
        return jsonify({"error": "yt-dlp not installed. Install with: pip install yt-dlp"}), 500

    tmp_dir = tempfile.mkdtemp(prefix="yt_")
    output_template = os.path.join(tmp_dir, "audio.%(ext)s")

    try:
        # Download audio only using yt-dlp
        cmd = [
            "yt-dlp",
            "--no-playlist",
            "--extract-audio",
            "--audio-format", "wav",
            "--audio-quality", "0",
            "--max-filesize", f"{MAX_UPLOAD_SIZE_MB}m",
            "--output", output_template,
            "--no-post-overwrites",
            url,
        ]
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=120
        )

        if result.returncode != 0:
            return jsonify({"error": f"yt-dlp failed: {result.stderr[:500]}"}), 500

        # Find downloaded file
        audio_file = None
        for f in os.listdir(tmp_dir):
            if f.startswith("audio"):
                audio_file = os.path.join(tmp_dir, f)
                break

        if not audio_file or not os.path.isfile(audio_file):
            return jsonify({"error": "Failed to download audio from YouTube"}), 500

        file_size_mb = os.path.getsize(audio_file) / (1024 * 1024)
        if file_size_mb > MAX_UPLOAD_SIZE_MB:
            return jsonify({"error": f"Audio too large ({file_size_mb:.1f}MB > {MAX_UPLOAD_SIZE_MB}MB)"}), 400

        # Model handling
        target_model = model_id or _request_default_model("he")
        resolved = MODEL_REGISTRY.get(target_model, target_model)

        model = load_model(resolved)

        # Transcribe
        start_time = time.time()
        hebrew_prompt = "תמלול שיחה בעברית." if language == "he" else None
        with _transcribe_lock:
            from faster_whisper import BatchedInferencePipeline
            pipeline = BatchedInferencePipeline(model=model)
            segments_gen, info = pipeline.transcribe(
                audio_file,
                language=language if language != "auto" else None,
                beam_size=3,
                word_timestamps=True,
                batch_size=auto_batch_size(),
                initial_prompt=hebrew_prompt,
            )
            segments = list(segments_gen)

        elapsed = time.time() - start_time

        full_text = " ".join(seg.text.strip() for seg in segments if seg.text.strip())
        word_timings = []
        for seg in segments:
            if seg.words:
                for w in seg.words:
                    word_timings.append({
                        "word": w.word.strip(),
                        "start": round(w.start, 3),
                        "end": round(w.end, 3),
                        "probability": round(w.probability, 4),
                    })

        return jsonify({
            "text": full_text,
            "wordTimings": word_timings,
            "language": info.language,
            "language_probability": round(info.language_probability, 4),
            "duration": round(info.duration, 2),
            "processing_time": round(elapsed, 2),
            "segments": len(segments),
            "source": "youtube",
            "url": url,
        })

    except subprocess.TimeoutExpired:
        return jsonify({"error": "YouTube download timed out (120s limit)"}), 504
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    finally:
        # Cleanup temp dir
        import shutil
        shutil.rmtree(tmp_dir, ignore_errors=True)


@app.route("/audio-sessions", methods=["POST"])
def create_audio_session():
    """Upload an audio source once and reuse it across CUDA model runs."""
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400

    audio_file = request.files["file"]
    filename = audio_file.filename or "audio.webm"
    suffix = _safe_suffix(filename)
    hasher = hashlib.sha256()
    size = 0
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        while True:
            chunk = audio_file.stream.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_UPLOAD_SIZE_MB * 1024 * 1024:
                tmp_path = tmp.name
                tmp.close()
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                return jsonify({"error": f"File too large (max {MAX_UPLOAD_SIZE_MB} MB)"}), 413
            hasher.update(chunk)
            tmp.write(chunk)
        tmp_path = tmp.name

    if size == 0:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        return jsonify({"error": "Empty file"}), 400

    digest = hasher.hexdigest()
    now = time.time()
    with _audio_sessions_lock:
        existing_id = next((
            sid for sid, info in _audio_sessions.items()
            if info.get("sha256") == digest and info.get("size") == size and os.path.exists(info.get("path", ""))
        ), None)
        if existing_id:
            info = _audio_sessions[existing_id]
            info["last_access"] = now
            duration = info.get("duration", 0.0)
        else:
            session_id = str(uuid.uuid4())
            duration = _probe_audio_duration(tmp_path)
            _audio_sessions[session_id] = {
                "path": tmp_path,
                "filename": filename,
                "timestamp": now,
                "last_access": now,
                "sha256": digest,
                "size": size,
                "duration": duration,
                "in_use": 0,
                "delete_pending": False,
            }

    if existing_id:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        session_id = existing_id

    _log.info(f"[audio-session] {'Reused' if existing_id else 'Created'} {session_id[:8]} for {filename} ({size / 1024:.0f} KB)")
    return jsonify({
        "audio_session_id": session_id,
        "filename": filename,
        "file_size": size,
        "duration": round(duration, 2),
        "reused": bool(existing_id),
        "expires_in": AUDIO_SESSION_TTL_SECONDS,
    })


@app.route("/audio-sessions/<session_id>", methods=["GET"])
def get_audio_session(session_id):
    with _audio_sessions_lock:
        info = _audio_sessions.get(session_id)
        if not info or not os.path.exists(info.get("path", "")):
            return jsonify({"error": "Audio session not found or expired"}), 404
        info["last_access"] = time.time()
        return jsonify({
            "audio_session_id": session_id,
            "filename": info["filename"],
            "file_size": info["size"],
            "duration": round(info.get("duration", 0.0), 2),
            "expires_in": AUDIO_SESSION_TTL_SECONDS,
        })


@app.route("/audio-sessions/<session_id>", methods=["DELETE"])
def delete_audio_session(session_id):
    deleted = _delete_audio_session(session_id)
    if deleted:
        return jsonify({"deleted": True})
    with _audio_sessions_lock:
        exists = session_id in _audio_sessions
    return jsonify({"deleted": False, "pending": exists}), 202 if exists else 404


@app.route("/stage-audio", methods=["POST"])
def stage_audio():
    """Pre-upload audio file while model loads in parallel.
    Returns a stage_id that can be used in /transcribe-stream instead of uploading again.
    """
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400

    audio_file = request.files["file"]
    filename = audio_file.filename or "audio.webm"
    suffix = _safe_suffix(filename)

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        audio_file.save(tmp)
        tmp_path = tmp.name

    stage_id = str(uuid.uuid4())
    _staged_files[stage_id] = {
        "path": tmp_path,
        "filename": filename,
        "timestamp": time.time(),
    }

    file_size = os.path.getsize(tmp_path)
    print(f"  [stage] Staged audio: {filename} ({file_size / 1024:.0f} KB) → stage_id={stage_id[:8]}...")

    return jsonify({
        "stage_id": stage_id,
        "filename": filename,
        "file_size": file_size,
    })


# ════════════════════════════════════════════════════════════════════
#  CONVERT AUDIO — server-side FFmpeg conversion with streaming progress
# ════════════════════════════════════════════════════════════════════

_CONVERT_ALLOWED_SUFFIXES = frozenset({
    ".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v", ".3gp",
    ".ogv", ".ts", ".mts", ".m2ts", ".vob", ".mpg", ".mpeg",
    ".mp3", ".m4a", ".wav", ".ogg", ".flac", ".aac", ".wma", ".opus", ".amr",
})

# כמה לדלג "בגסות" לפני נקודת החיתוך, לפני הקיצור המדויק.
CUT_PREROLL_SEC = 2.0


def _build_copy_cut_command(input_path, output_path, start_sec, end_sec):
    """פקודת חיתוך בלי קידוד מחדש — מדויקת וגם מהירה.

    שתי תקלות אמיתיות נמדדו כאן על הקלטת וואטסאפ:

    1. בלי ``-avoid_negative_ts make_zero`` קטע שאינו הראשון שומר את
       חותמות הזמן המקוריות, והקובץ שיוצא מתחיל בזמן שלילי. הוא נראה
       תקין — גודל סביר, אורך רשום נכון — אבל פענח 78 בתים במקום 2.5
       מגה, ואף נגן לא פתח אותו.

    2. דילוג גס לבדו נוחת על גבול החבילה הקרוב, ולכן הקטע התחיל
       ב-23.50 שניות במקום ב-25.18 — חפיפה של 1.68 שניות עם הקטע
       שלפניו.

    לכן: דילוג גס עד שתי שניות לפני הנקודה, ואז קיצור מדויק בפלט.
    נמדד: סטייה 0.02 שניות, התאמת תוכן מושלמת, ופי חמישה מהר מקיצור
    מדויק לבדו על קובץ של 42 דקות.
    """
    coarse = max(0.0, float(start_sec) - CUT_PREROLL_SEC)
    inner_start = float(start_sec) - coarse
    inner_end = inner_start + (float(end_sec) - float(start_sec))

    command = ["ffmpeg", "-y"]
    if coarse > 0:
        command += ["-ss", f"{coarse:.3f}"]
    command += ["-i", input_path]
    command += ["-ss", f"{inner_start:.3f}", "-to", f"{inner_end:.3f}"]
    command += ["-map", "0:a:0", "-c", "copy", "-avoid_negative_ts", "make_zero", "-vn"]
    command += [output_path]
    return command


def _send_then_delete(path, *, delete_paths=(), delete_dirs=(), **send_kwargs):
    """שולח קובץ, ומוחק את הקבצים והתיקיות רק אחרי שהתשובה נשלחה ונסגרה.

    send_file פותח את הקובץ כבר כשהתשובה נבנית, וסוגר אותו רק בסוף השליחה. מחיקה ב-after_this_request
    או ב-finally קורית כשהקובץ עדיין פתוח: בלינוקס זה עובד, אבל בחלונות המחיקה נכשלת (הקובץ בשימוש),
    השגיאה נבלעת, והקובץ נשאר בתיקיית הזמניים לתמיד. call_on_close רץ אחרי שהקובץ נסגר.
    """
    import shutil
    from flask import send_file
    response = send_file(path, **send_kwargs)

    def _cleanup():
        for leftover in delete_paths:
            try:
                os.unlink(leftover)
            except OSError:
                pass
        for folder in delete_dirs:
            shutil.rmtree(folder, ignore_errors=True)

    # תשובה של send_file עוברת לשרת ישירות (direct_passthrough), ולכן call_on_close לא רץ בה.
    # עוטפים את הקובץ עצמו: השרת סוגר אותו בסוף השליחה (או בניתוק), ורק אז מוחקים.
    response.response = _DeleteOnClose(response.response, _cleanup)
    return response


class _DeleteOnClose:
    """עוטף את גוף התשובה: סוגר אותו, ואז מוחק. שרת WSGI חייב לקרוא ל-close בסוף כל תשובה."""

    def __init__(self, inner, cleanup):
        self._inner = inner
        self._cleanup = cleanup

    def __iter__(self):
        return iter(self._inner)

    def close(self):
        try:
            close = getattr(self._inner, "close", None)
            if close is not None:
                close()
        finally:
            self._cleanup()


@app.route("/cut-audio", methods=["POST"])
def cut_audio():
    """Cut an uploaded audio/video file into multiple segments in one upload."""
    if not _check_ffmpeg():
        return jsonify({"error": "FFmpeg not available on server"}), 503
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400

    upload = request.files["file"]
    filename = upload.filename or "input.mp3"
    suffix = Path(filename).suffix.lower()
    if suffix not in _CONVERT_ALLOWED_SUFFIXES:
        return jsonify({"error": f"Unsupported format: {suffix}"}), 415

    try:
        segments = json.loads(request.form.get("segments") or "[]")
    except json.JSONDecodeError:
        return jsonify({"error": "Invalid segments JSON"}), 400
    if not isinstance(segments, list) or not 1 <= len(segments) <= 200:
        return jsonify({"error": "Segments must contain between 1 and 200 items"}), 400

    normalized = []
    for position, segment in enumerate(segments):
        try:
            start = float(segment["startSec"])
            end = float(segment["endSec"])
            index = int(segment.get("index", position))
        except (KeyError, TypeError, ValueError):
            return jsonify({"error": f"Invalid segment at position {position}"}), 400
        if start < 0 or end <= start or end - start > 12 * 60 * 60:
            return jsonify({"error": f"Invalid time range at position {position}"}), 400
        normalized.append({"start": start, "end": end, "index": index})

    import subprocess
    import zipfile
    import shutil

    work_dir = tempfile.mkdtemp(prefix="chai-cut-")
    input_path = os.path.join(work_dir, "input" + suffix)
    upload.save(input_path)
    output_suffix = ".m4a" if suffix in {".mp4", ".m4v", ".mov"} else suffix
    mime_by_suffix = {
        ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac",
        ".wav": "audio/wav", ".ogg": "audio/ogg", ".opus": "audio/ogg",
        ".flac": "audio/flac", ".webm": "audio/webm",
    }

    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", input_path],
            capture_output=True, text=True, timeout=30,
        )
        duration = float(probe.stdout.strip()) if probe.returncode == 0 else 0.0
        manifest_files = []
        for position, segment in enumerate(normalized):
            output_name = f"segment-{position + 1:03d}{output_suffix}"
            output_path = os.path.join(work_dir, output_name)
            result = subprocess.run(
                _build_copy_cut_command(input_path, output_path, segment["start"], segment["end"]),
                capture_output=True, timeout=600,
            )
            if result.returncode != 0 or not os.path.exists(output_path):
                details = result.stderr.decode("utf-8", errors="replace")[-500:]
                shutil.rmtree(work_dir, ignore_errors=True)
                return jsonify({"error": f"FFmpeg failed on segment {position + 1}", "details": details}), 500
            manifest_files.append({
                "name": output_name,
                "segmentIndex": segment["index"],
                "mime": mime_by_suffix.get(output_suffix, "application/octet-stream"),
            })

        archive_path = os.path.join(work_dir, "segments.zip")
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_STORED) as archive:
            for item in manifest_files:
                archive.write(os.path.join(work_dir, item["name"]), item["name"])
            archive.writestr("manifest.json", json.dumps({
                "durationSec": duration,
                "files": manifest_files,
            }, ensure_ascii=False))

        return _send_then_delete(archive_path, delete_dirs=[work_dir], mimetype="application/zip",
                                 as_attachment=True, download_name="segments.zip")
    except subprocess.TimeoutExpired:
        shutil.rmtree(work_dir, ignore_errors=True)
        return jsonify({"error": "Cutting timed out"}), 504
    except Exception as exc:
        shutil.rmtree(work_dir, ignore_errors=True)
        _log.exception("cut-audio failed")
        return jsonify({"error": str(exc)}), 500


@app.route("/merge-audio", methods=["POST"])
def merge_audio():
    """Concatenate audio clips in the exact order received using FFmpeg."""
    if not _check_ffmpeg():
        return jsonify({"error": "FFmpeg not available on server"}), 503

    uploads = request.files.getlist("files")
    if not 2 <= len(uploads) <= 200:
        return jsonify({"error": "Provide between 2 and 200 audio clips"}), 400

    import subprocess
    import shutil

    work_dir = tempfile.mkdtemp(prefix="chai-merge-")
    try:
        input_paths = []
        for index, upload in enumerate(uploads):
            suffix = Path(upload.filename or "clip.wav").suffix.lower()
            if suffix not in _CONVERT_ALLOWED_SUFFIXES:
                shutil.rmtree(work_dir, ignore_errors=True)
                return jsonify({"error": f"Unsupported format: {suffix}"}), 415
            input_path = os.path.join(work_dir, f"input-{index:03d}{suffix}")
            upload.save(input_path)
            input_paths.append(input_path)

        requested_name = request.form.get("outputName") or "merged-audio"
        output_name = re.sub(r"[^\w\-\u0590-\u05ff]+", "-", requested_name, flags=re.UNICODE).strip("-") or "merged-audio"
        output_path = os.path.join(work_dir, output_name + ".m4a")
        command = ["ffmpeg", "-y"]
        for input_path in input_paths:
            command.extend(["-i", input_path])
        concat_inputs = "".join(f"[{index}:a:0]" for index in range(len(input_paths)))
        command.extend([
            "-filter_complex", f"{concat_inputs}concat=n={len(input_paths)}:v=0:a=1[outa]",
            "-map", "[outa]", "-c:a", "aac", "-b:a", "192k", output_path,
        ])
        result = subprocess.run(command, capture_output=True, timeout=1800)
        if result.returncode != 0 or not os.path.exists(output_path):
            details = result.stderr.decode("utf-8", errors="replace")[-800:]
            # בעבר התיקייה נשארה בכונן עם כל הקטעים שהועלו, בכל מיזוג שנכשל.
            shutil.rmtree(work_dir, ignore_errors=True)
            return jsonify({"error": "FFmpeg merge failed", "details": details}), 500

        return _send_then_delete(output_path, delete_dirs=[work_dir], mimetype="audio/mp4",
                                 as_attachment=True, download_name=output_name + ".m4a")
    except subprocess.TimeoutExpired:
        shutil.rmtree(work_dir, ignore_errors=True)
        return jsonify({"error": "Merging timed out"}), 504
    except Exception as exc:
        shutil.rmtree(work_dir, ignore_errors=True)
        _log.exception("merge-audio failed")
        return jsonify({"error": str(exc)}), 500

_CONVERT_OUTPUT_FORMATS = {
    "mp3": {
        "suffix": ".mp3",
        "mimetype": "audio/mpeg",
        "ffmpeg_args": ["-acodec", "libmp3lame", "-ab", "192k", "-ar", "44100", "-ac", "2"],
    },
    "opus": {
        "suffix": ".opus",
        "mimetype": "audio/opus",
        "ffmpeg_args": ["-c:a", "libopus", "-b:a", "128k", "-vbr", "on", "-compression_level", "10", "-ar", "48000", "-ac", "2"],
    },
    "aac": {
        "suffix": ".m4a",
        "mimetype": "audio/mp4",
        "ffmpeg_args": ["-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2"],
    },
}

_CONVERT_QUALITY_ARGS = {
    "mp3": {
        "recommended": ["-acodec", "libmp3lame", "-ab", "128k", "-ar", "44100", "-ac", "1"],
        "high": ["-acodec", "libmp3lame", "-ab", "192k", "-ar", "44100", "-ac", "2"],
        "maximum": ["-acodec", "libmp3lame", "-ab", "320k", "-ar", "48000", "-ac", "2"],
    },
    "opus": {
        "recommended": ["-c:a", "libopus", "-b:a", "48k", "-vbr", "on", "-compression_level", "10", "-application", "voip", "-ar", "48000", "-ac", "1"],
        "high": ["-c:a", "libopus", "-b:a", "128k", "-vbr", "on", "-compression_level", "10", "-application", "audio", "-ar", "48000", "-ac", "2"],
        "maximum": ["-c:a", "libopus", "-b:a", "192k", "-vbr", "on", "-compression_level", "10", "-application", "audio", "-ar", "48000", "-ac", "2"],
    },
    "aac": {
        "recommended": ["-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "1"],
        "high": ["-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2"],
        "maximum": ["-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2"],
    },
}

_ENHANCE_PRESET_FILTERS = {
    # Non-AI baseline: cleanup + balanced speech presence
    "clean": "highpass=f=80,lowpass=f=15000,equalizer=f=3200:t=q:w=1.2:g=3,acompressor=threshold=-20dB:ratio=3:attack=8:release=220,loudnorm=I=-16:TP=-1.5:LRA=11,alimiter=limit=0.95",
    # AI-like voice profile (no external model dependency): stronger denoise + clarity
    "ai_voice": "afftdn=nf=-24,highpass=f=100,lowpass=f=13500,equalizer=f=2600:t=q:w=1.0:g=4,equalizer=f=7000:t=q:w=1.8:g=-3,acompressor=threshold=-24dB:ratio=5:attack=5:release=180,loudnorm=I=-16:TP=-1.5:LRA=9,alimiter=limit=0.95",
    "podcast": "highpass=f=70,equalizer=f=180:t=q:w=1.0:g=2,equalizer=f=2800:t=q:w=1.1:g=2.5,acompressor=threshold=-18dB:ratio=2.8:attack=10:release=260,loudnorm=I=-16:TP=-1.5:LRA=10,alimiter=limit=0.97",
    "broadcast": "afftdn=nf=-20,highpass=f=90,lowpass=f=14000,equalizer=f=3000:t=q:w=1.1:g=3,acompressor=threshold=-22dB:ratio=4:attack=6:release=180,loudnorm=I=-16:TP=-1.5:LRA=8,alimiter=limit=0.95",
}

# AI enhancement presets (neural network based) — loaded lazily
_AI_ENHANCE_PRESETS = {
    "ai_denoise", "ai_enhance", "ai_full", "ai_hebrew",
    "ai_deepfilter", "ai_transcription",
}

@app.route("/convert-mp3", methods=["POST"])
def convert_mp3():
    """Convert uploaded audio/video file to requested audio format using server-side FFmpeg.
    Supported output formats: mp3, opus, aac.
    Returns the converted file directly, or streams SSE progress if Accept: text/event-stream.
    """
    if not _check_ffmpeg():
        return jsonify({"error": "FFmpeg not available on server"}), 503

    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400

    audio_file = request.files["file"]
    filename = audio_file.filename or "input.mp4"
    suffix = Path(filename).suffix.lower()
    if suffix not in _CONVERT_ALLOWED_SUFFIXES:
        return jsonify({"error": f"Unsupported format: {suffix}"}), 415

    output_format = (request.form.get("output_format") or "mp3").strip().lower()
    output_cfg = _CONVERT_OUTPUT_FORMATS.get(output_format)
    if not output_cfg:
        return jsonify({"error": f"Unsupported output format: {output_format}"}), 415
    output_quality = (request.form.get("output_quality") or "high").strip().lower()
    if output_quality not in {"recommended", "high", "maximum"}:
        return jsonify({"error": f"Unsupported output quality: {output_quality}"}), 415

    # Save uploaded file to temp
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp_in:
        audio_file.save(tmp_in)
        input_path = tmp_in.name

    output_suffix = output_cfg["suffix"]
    output_mimetype = output_cfg["mimetype"]
    ffmpeg_audio_args = _CONVERT_QUALITY_ARGS[output_format][output_quality]
    output_path = input_path + output_suffix
    request_id = f"conv-{int(time.time() * 1000) % 1000000:06d}"
    _log.info(
        f"[{request_id}] convert-mp3 start: in={filename} fmt={output_format} quality={output_quality} "
        f"size={os.path.getsize(input_path)} bytes"
    )
    staged_output_id = None
    output_handed_off = False      # קובץ התוצאה נמסר לתשובה, שמוחקת אותו אחרי השליחה
    stream_owns_files = False      # הזרם מוחק בעצמו גם את הקלט וגם את התוצאה

    try:
        import subprocess

        # If client wants SSE streaming progress
        if "text/event-stream" in request.headers.get("Accept", ""):
            def generate():
                proc = None
                try:
                    _log.info(f"[{request_id}] convert-mp3 using SSE streaming")
                    proc = subprocess.Popen(
                        ["ffmpeg", "-y", "-i", input_path,
                         "-vn", *ffmpeg_audio_args,
                         "-progress", "pipe:1", "-nostats",
                         output_path],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        text=True, encoding="utf-8", errors="replace",
                    )

                    # Parse duration from stderr in background
                    duration = [0.0]
                    def read_stderr():
                        for line in proc.stderr:
                            m = __import__("re").search(r"Duration:\s*(\d+):(\d+):(\d+)\.(\d+)", line)
                            if m:
                                duration[0] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4)) / 100

                    t = threading.Thread(target=read_stderr, daemon=True)
                    t.start()

                    # Parse progress from stdout
                    for line in proc.stdout:
                        line = line.strip()
                        if line.startswith("out_time_ms="):
                            try:
                                us = int(line.split("=", 1)[1])
                                current_sec = us / 1_000_000
                                if duration[0] > 0:
                                    pct = min(99, round(current_sec / duration[0] * 100))
                                    yield f"data: {json.dumps({'progress': pct})}\n\n"
                            except ValueError:
                                pass
                        elif line == "progress=end":
                            break

                    proc.wait(timeout=600)
                    t.join(timeout=5)

                    if proc.returncode != 0 or not os.path.exists(output_path):
                        _log.error(f"[{request_id}] FFmpeg failed (SSE path), returncode={proc.returncode}")
                        yield f"data: {json.dumps({'error': 'FFmpeg conversion failed'})}\n\n"
                        return

                    # Stage the output for download
                    import uuid as _uuid
                    stage_id = str(_uuid.uuid4())
                    output_name = Path(filename).stem + output_suffix
                    nonlocal staged_output_id
                    staged_output_id = stage_id
                    _staged_files[stage_id] = {
                        "path": output_path,
                        "filename": output_name,
                        "mimetype": output_mimetype,
                        "timestamp": time.time(),
                    }
                    file_size = os.path.getsize(output_path)
                    _log.info(
                        f"[{request_id}] convert-mp3 staged output: "
                        f"stage_id={stage_id[:8]}..., size={file_size} bytes, name={output_name}"
                    )
                    yield f"data: {json.dumps({'progress': 100, 'done': True, 'file_size': file_size, 'download_id': stage_id})}\n\n"
                finally:
                    # הדף נסגר באמצע: לא משאירים את ffmpeg רץ ברקע
                    if proc is not None and proc.poll() is None:
                        proc.kill()
                    # הקלט נמחק תמיד; התוצאה נשארת רק אם נרשמה להורדה
                    leftovers = [input_path] if staged_output_id is not None else [input_path, output_path]
                    for leftover in leftovers:
                        try:
                            os.unlink(leftover)
                        except OSError:
                            pass

            # מכאן הזרם אחראי לקבצים. בעבר ה-finally של הפונקציה מחק את הקלט כבר כאן, לפני
            # ש-ffmpeg התחיל לקרוא אותו, ולכן כל המרה בזרם (זו שהאתר שולח תמיד) נכשלה.
            stream_owns_files = True
            return Response(generate(), mimetype="text/event-stream",
                            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

        # Non-streaming: convert and return file directly
        _log.info(f"[{request_id}] convert-mp3 using direct response")
        result = subprocess.run(
            ["ffmpeg", "-y", "-i", input_path,
             "-vn", *ffmpeg_audio_args,
             output_path],
            capture_output=True, timeout=600,
        )

        if result.returncode != 0 or not os.path.exists(output_path):
            _log.error(f"[{request_id}] FFmpeg failed (direct path), returncode={result.returncode}")
            return jsonify({"error": "FFmpeg conversion failed",
                            "details": result.stderr.decode("utf-8", errors="replace")[-500:]}), 500

        output_name = Path(filename).stem + output_suffix
        response = _send_then_delete(output_path, delete_paths=[output_path], mimetype=output_mimetype,
                                     as_attachment=True, download_name=output_name)
        output_handed_off = True
        return response
    except subprocess.TimeoutExpired:
        _log.error(f"[{request_id}] convert-mp3 timeout (600s)")
        return jsonify({"error": "Conversion timed out (10 min limit)"}), 504
    except Exception as e:
        _log.error(f"[{request_id}] convert-mp3 error: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        # Keep staged output file alive for /convert-mp3/download/<stage_id>.
        # It will be deleted after download or by TTL cleanup thread.
        # התשובה (קובץ או זרם) מוחקת בעצמה את מה שמסרו לה, אחרי שהיא נשלחה
        if stream_owns_files:
            paths_to_cleanup = []
        elif output_handed_off:
            paths_to_cleanup = [input_path]
        else:
            paths_to_cleanup = [input_path, output_path]
        for p in paths_to_cleanup:
            try:
                os.unlink(p)
            except OSError:
                pass


@app.route("/convert-mp3/download/<path:stage_id>", methods=["GET"])
def convert_mp3_download(stage_id):
    """Download a completed SSE conversion result by stage_id."""
    info = _staged_files.pop(stage_id, None)
    if not info or not os.path.exists(info.get("path", "")):
        _log.warning(f"[convert-download] missing/expired stage_id={stage_id[:8]}...")
        return jsonify({"error": "File not found or expired"}), 404
    file_path = info["path"]
    _log.info(
        f"[convert-download] serving stage_id={stage_id[:8]}..., "
        f"filename={info.get('filename', 'output.mp3')}"
    )
    return _send_then_delete(file_path, delete_paths=[file_path],
                             mimetype=info.get("mimetype", "application/octet-stream"),
                             as_attachment=True, download_name=info.get("filename", "output.mp3"))


@app.route("/enhance-audio", methods=["POST"])
def enhance_audio():
    """Enhance uploaded audio/video and return a new processed audio file.

    Form fields:
      - file: uploaded input media
      - output_format: mp3|opus|aac (default: mp3)
      - preset: clean|ai_voice|podcast|broadcast|ai_denoise|ai_enhance|ai_full|ai_hebrew|ai_deepfilter|ai_transcription
    """
    if not _check_ffmpeg():
        return jsonify({"error": "FFmpeg not available on server"}), 503

    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400

    media_file = request.files["file"]
    filename = media_file.filename or "input.wav"
    suffix = Path(filename).suffix.lower()
    if suffix not in _CONVERT_ALLOWED_SUFFIXES:
        return jsonify({"error": f"Unsupported format: {suffix}"}), 415

    output_format = (request.form.get("output_format") or "mp3").strip().lower()
    output_cfg = _CONVERT_OUTPUT_FORMATS.get(output_format)
    if not output_cfg:
        return jsonify({"error": f"Unsupported output format: {output_format}"}), 415

    preset = (request.form.get("preset") or "clean").strip().lower()
    is_ai_preset = preset in _AI_ENHANCE_PRESETS
    filter_chain = _ENHANCE_PRESET_FILTERS.get(preset) if not is_ai_preset else None

    if not is_ai_preset and not filter_chain:
        return jsonify({"error": f"Unsupported preset: {preset}. Available: {list(_ENHANCE_PRESET_FILTERS.keys()) + list(_AI_ENHANCE_PRESETS)}"}), 415

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp_in:
        media_file.save(tmp_in)
        input_path = tmp_in.name

    output_suffix = output_cfg["suffix"]
    output_mimetype = output_cfg["mimetype"]
    ffmpeg_audio_args = output_cfg["ffmpeg_args"]
    output_path = input_path + f".enhanced{output_suffix}"
    output_handed_off = False      # הקובץ נמסר לתשובה, שמוחקת אותו אחרי השליחה

    try:
        import subprocess

        if is_ai_preset:
            # ── AI neural enhancement pipeline ──
            try:
                from ai_enhance import run_ai_enhance
            except ImportError:
                return jsonify({"error": "AI enhancement engine not available. Install: pip install speechbrain noisereduce soundfile"}), 503

            ai_wav_path = input_path + ".ai_enhanced.wav"
            try:
                run_ai_enhance(preset, input_path, ai_wav_path)

                # Encode AI-enhanced WAV to requested output format
                result = subprocess.run(
                    ["ffmpeg", "-y", "-i", ai_wav_path, "-vn", *ffmpeg_audio_args, output_path],
                    capture_output=True, timeout=300,
                )
                if result.returncode != 0 or not os.path.exists(output_path):
                    return jsonify({
                        "error": "FFmpeg encoding of AI-enhanced audio failed",
                        "details": result.stderr.decode("utf-8", errors="replace")[-700:],
                    }), 500
            except Exception as ai_err:
                import traceback
                _log.error(f"AI enhance error ({preset}): {ai_err}\n{traceback.format_exc()}")
                return jsonify({"error": f"AI enhancement failed: {str(ai_err)}"}), 500
            finally:
                try:
                    os.unlink(ai_wav_path)
                except OSError:
                    pass
        else:
            # ── Classic FFmpeg filter chain ──
            result = subprocess.run(
                [
                    "ffmpeg", "-y",
                    "-i", input_path,
                    "-vn",
                    "-af", filter_chain,
                    *ffmpeg_audio_args,
                    output_path,
                ],
                capture_output=True,
                timeout=600,
            )

            if result.returncode != 0 or not os.path.exists(output_path):
                return jsonify({
                    "error": "FFmpeg enhancement failed",
                    "details": result.stderr.decode("utf-8", errors="replace")[-700:],
                }), 500

        output_name = f"{Path(filename).stem}.enhanced{output_suffix}"
        response = _send_then_delete(output_path, delete_paths=[output_path], mimetype=output_mimetype,
                                     as_attachment=True, download_name=output_name)
        output_handed_off = True
        return response
    except subprocess.TimeoutExpired:
        return jsonify({"error": "Enhancement timed out (10 min limit)"}), 504
    except Exception as e:
        import traceback
        _log.error(f"enhance-audio error: {e}\n{traceback.format_exc()}")
        return jsonify({"error": str(e)}), 500
    finally:
        for p in (input_path,) if output_handed_off else (input_path, output_path):
            try:
                os.unlink(p)
            except OSError:
                pass


@app.route("/ai-enhance-status", methods=["GET"])
def ai_enhance_status():
    """Return available AI enhancement engines and presets."""
    try:
        from ai_enhance import is_available, get_ai_presets_info
        engines = is_available()
        presets = get_ai_presets_info()
        return jsonify({
            "available": True,
            "engines": engines,
            "presets": presets,
        })
    except ImportError:
        return jsonify({
            "available": False,
            "engines": {},
            "presets": [],
            "error": "AI enhancement not installed (speechbrain, noisereduce)",
        })


LOAD_MODEL_QUEUE_WAIT_SECONDS = 30   # כמו החימום: בחירת מנוע לא מחכה עשר דקות מאחורי שיעור ארוך


@app.route("/load-model", methods=["POST"])
@gpu_exclusive("טעינת מנוע", timeout=LOAD_MODEL_QUEUE_WAIT_SECONDS)
def load_model_endpoint():
    """Pre-load a model into GPU memory (unloads others first to free VRAM).

    בתור של כרטיס המסך (08.12.2026): בעבר הכתובת הזאת פינתה מנועים וטענה מנוע חדש באמצע
    תמלול שרץ. התמלול המשיך להחזיק את המנוע שלו, ולכן שני מנועים ישבו בזיכרון הכרטיס יחד.
    על כרטיס של מחשב נייד זה מפיל את השרת (ראה מפת הכשלים, ממצא 9).
    """
    data = request.get_json() or {}
    model_id = data.get("model") or _request_default_model("he")
    resolved = MODEL_REGISTRY.get(model_id, model_id)

    compute_type = data.get("compute_type")  # optional

    try:
        # Unload other models to free GPU memory before loading new one
        for cached_id in list(_model_cache.keys()):
            if not cached_id.startswith(resolved + "::"):
                del _model_cache[cached_id]
                print(f"  Unloaded model to free VRAM: {cached_id}")
        import gc; gc.collect()

        load_model(resolved, compute_type_override=compute_type)
        _refresh_downloaded_models_cache()
        return jsonify({"status": "loaded", "model": resolved})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/preload-stream", methods=["POST"])
def preload_stream():
    """Preload model via SSE — streams loading progress. Non-blocking if model already cached."""
    global _model_loading, _model_loading_id, _model_loading_progress, _model_loading_cancel_requested
    data = request.get_json() or {}
    model_id = data.get("model") or _request_default_model("he")
    resolved = MODEL_REGISTRY.get(model_id, model_id)
    compute_type = data.get("compute_type")

    def generate():
        global _model_loading, _model_loading_id, _model_loading_progress, _model_loading_cancel_requested, _current_model_id
        # אותו כלל כמו בטעינה עצמה (plan_model_load): בלי דיוק מבוקש — כל עותק טעון של המנוע מתאים.
        # בעבר נבנה כאן מפתח בדיוק 16 בעוד שהטעינה טוענת בדיוק 8+16, ולכן מי שחיכה קיבל
        # "הטעינה נכשלה" אף שהמנוע נטען (מפת הכשלים 06.12.2026, ממצא 13).
        def cached_key():
            same = [k for k in list(_model_cache.keys()) if k.rsplit("::", 1)[0] == resolved]
            if compute_type:
                same = [k for k in same if k.rsplit("::", 1)[-1] == compute_type]
            return same[0] if same else None

        # Already cached — instant response
        cache_key = cached_key()
        if cache_key:
            _model_last_used[cache_key] = time.time()
            yield f"data: {json.dumps({'type': 'status', 'status': 'ready', 'model': resolved, 'message': 'Model already loaded'})}\n\n"
            return

        # Another preload in progress — wait for it
        if _model_loading and _model_loading_id == resolved:
            yield f"data: {json.dumps({'type': 'status', 'status': 'loading', 'model': resolved, 'message': 'Model loading in progress...'})}\n\n"
            # Poll until done
            while _model_loading and _model_loading_id == resolved:
                time.sleep(0.5)
                yield f"data: {json.dumps({'type': 'progress', 'message': _model_loading_progress or 'Loading...'})}\n\n"
            if cached_key():
                yield f"data: {json.dumps({'type': 'status', 'status': 'ready', 'model': resolved, 'message': 'Model loaded'})}\n\n"
            else:
                yield f"data: {json.dumps({'type': 'status', 'status': 'error', 'message': 'Loading failed'})}\n\n"
            return

        # הטעינה עומדת בתור של כרטיס המסך: מנוע אחר לא יפונה באמצע תמלול שרץ עכשיו
        if not _gpu_job_acquire("טעינת מנוע"):
            busy = {"type": "status", "status": "error", "busy": True,
                    "message": "השרת עסוק בעבודה אחרת על כרטיס המסך. נסה שוב בעוד כמה דקות."}
            yield "data: " + json.dumps(busy, ensure_ascii=False) + chr(10) + chr(10)
            return

        # Start loading
        with _model_loading_lock:
            _model_loading = True
            _model_loading_id = resolved
            _model_loading_progress = 'Initializing...'
            _model_loading_cancel_requested = False

        yield f"data: {json.dumps({'type': 'status', 'status': 'loading', 'model': resolved, 'message': 'Loading model...'})}\n\n"

        try:
            # פינוי מנועים אחרים נעשה בטעינה עצמה, ורק כשאין מקום בכרטיס (plan_model_load)
            _model_loading_progress = 'Loading model into GPU...'
            yield f"data: {json.dumps({'type': 'progress', 'message': 'Loading model into GPU...'})}\n\n"

            start = time.time()
            load_model(resolved, compute_type_override=compute_type)
            elapsed = time.time() - start

            if _model_loading_cancel_requested:
                for cached_id in list(_model_cache.keys()):
                    if cached_id.startswith(resolved + "::"):
                        del _model_cache[cached_id]
                        _model_last_used.pop(cached_id, None)
                if _current_model_id == resolved:
                    _current_model_id = None
                import gc; gc.collect()
                if get_device() == "cuda":
                    try:
                        import torch
                        torch.cuda.empty_cache()
                    except Exception:
                        pass
                print(f"  [preload] Model load cancelled and released: {resolved}")
                yield f"data: {json.dumps({'type': 'status', 'status': 'cancelled', 'model': resolved, 'message': 'Model loading cancelled'})}\n\n"
                return

            _refresh_downloaded_models_cache()
            print(f"  [preload] Model {resolved} loaded in {elapsed:.1f}s")
            yield f"data: {json.dumps({'type': 'status', 'status': 'ready', 'model': resolved, 'elapsed': round(elapsed, 1), 'message': f'Model loaded in {elapsed:.1f}s'})}\n\n"

        except Exception as e:
            print(f"  [preload] Error loading {resolved}: {e}")
            yield f"data: {json.dumps({'type': 'status', 'status': 'error', 'message': str(e)})}\n\n"

        finally:
            with _model_loading_lock:
                _model_loading = False
                _model_loading_id = None
                _model_loading_progress = ''
                _model_loading_cancel_requested = False
            _gpu_job_release()

    return Response(generate(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })


@app.route("/cancel-model-load", methods=["POST"])
def cancel_model_load_endpoint():
    """Request cancellation of an active model load and release it when the blocking load step returns."""
    global _model_loading_cancel_requested, _model_loading_progress
    with _model_loading_lock:
        if not _model_loading:
            return jsonify({"status": "idle", "cancelled": False})
        _model_loading_cancel_requested = True
        _model_loading_progress = 'Cancelling model load...'
        model_id = _model_loading_id
    return jsonify({"status": "cancelling", "cancelled": True, "model": model_id})


@app.route("/download-model", methods=["POST"])
def download_model_endpoint():
    """Download a model to disk cache without loading into GPU memory."""
    data = request.get_json() or {}
    model_id = data.get("model") or _request_default_model("he")
    resolved = MODEL_REGISTRY.get(model_id, model_id)

    try:
        if resolved in MODELS_NEEDING_CONVERSION:
            # Download and convert HF model to CT2
            path = convert_hf_to_ct2(resolved)
            _refresh_downloaded_models_cache()
            return jsonify({"status": "downloaded", "model": resolved, "path": path})
        else:
            # Shared Hugging Face store, same as WhisperModel now uses.
            from faster_whisper.utils import download_model
            path = download_model(resolved)
            _refresh_downloaded_models_cache()
            return jsonify({"status": "downloaded", "model": resolved, "path": str(path)})
    except Exception as e:
        print(f"  Download error for {resolved}: {e}")
        return jsonify({"error": str(e)}), 500


def _local_hf_revision(model_id: str) -> str | None:
    """Read the Hugging Face cache's current main revision without downloading."""
    repo_dir = f"models--{model_id.replace('/', '--')}"
    roots = [
        # Shared store first: the legacy folder still holds empty skeletons with
        # a refs/main in them, which would answer with a stale revision.
        Path.home() / ".cache" / "huggingface" / "hub",
        Path.home() / ".cache" / "whisper-models",
    ]
    for root in roots:
        ref = root / repo_dir / "refs" / "main"
        try:
            if ref.is_file():
                return ref.read_text(encoding="utf-8").strip() or None
        except OSError:
            continue
    return None


@app.route("/model-updates", methods=["POST"])
def model_updates_endpoint():
    """Compare installed HF model revisions with the current Hub revisions."""
    data = request.get_json(silent=True) or {}
    requested = data.get("models") or []
    allowed = {value for value in MODEL_REGISTRY.values() if "/" in value}
    model_ids = [MODEL_REGISTRY.get(item, item) for item in requested]
    model_ids = list(dict.fromkeys(item for item in model_ids if item in allowed))

    try:
        from huggingface_hub import HfApi
        api = HfApi()
        updates = []
        for model_id in model_ids:
            local_revision = _local_hf_revision(model_id)
            try:
                remote_revision = api.model_info(model_id, timeout=8).sha
                updates.append({
                    "model": model_id,
                    "installed": local_revision is not None,
                    "local_revision": local_revision,
                    "remote_revision": remote_revision,
                    "update_available": bool(local_revision and remote_revision and local_revision != remote_revision),
                })
            except Exception as exc:
                updates.append({
                    "model": model_id,
                    "installed": local_revision is not None,
                    "update_available": False,
                    "error": str(exc),
                })
        return jsonify({"updates": updates, "checked_at": time.time()})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


def _gpu_memory():
    """כמה תפוס בכרטיס המסך, במגה. None אם אין כרטיס."""
    try:
        import subprocess
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10)
        used, total = [int(x.strip()) for x in r.stdout.strip().split(",")[:2]]
        return {"used": used, "total": total}
    except Exception:
        return None


@app.route("/memory", methods=["GET"])
def memory_endpoint():
    """מה טעון עכשיו וכמה זיכרון זה תופס.

    נבנה אחרי שביום אחד נתקלנו שלוש פעמים בכרטיס מסך מלא בלי לדעת
    מי מחזיק אותו. בלי תצוגה כזאת הדרך היחידה לברר היא שורת פקודה.
    """
    be = sys.modules.get("bluetts_engine")
    tts_idle = None
    if be is not None and hasattr(be, "idle_seconds"):
        try:
            tts_idle = be.idle_seconds()
        except Exception:
            tts_idle = None
    return jsonify({
        "gpu": _gpu_memory(),
        "transcriptionModels": sorted(_model_cache.keys()),
        "transcriptionTtlMinutes": MODEL_TTL_SECONDS // 60,
        "ttsLoaded": tts_idle is not None,
        "ttsIdleSeconds": round(tts_idle) if tts_idle is not None else None,
        "ttsTtlMinutes": TTS_TTL_SECONDS // 60,
    })


@app.route("/unload-models", methods=["POST"])
def unload_models_endpoint():
    """משחרר מהזיכרון את כל מה שטעון — כולל מנוע ההקראה.

    המנוע נשאר כאן בכוונה בתוך אותה פעולה ולא בפעולה נפרדת: מי
    שלוחץ "שחרר" מתכוון לשחרר הכול, ושתי פעולות נפרדות היו
    משאירות שני ג'יגה תפוסים בלי שאיש ישים לב.
    """
    global _current_model_id
    count = len(_model_cache)
    _model_cache.clear()
    _model_last_used.clear()
    _current_model_id = None

    tts_released = False
    be = sys.modules.get("bluetts_engine")
    if be is not None and hasattr(be, "release_engine"):
        try:
            tts_released = be.release_engine()
        except Exception as exc:
            print(f"  שחרור מנוע ההקראה נכשל: {exc}")

    import gc; gc.collect()
    print(f"  שוחררו {count} מודלי תמלול"
          + (" ומנוע ההקראה" if tts_released else ""))
    return jsonify({
        "status": "ok",
        "unloaded": count,
        "ttsReleased": tts_released,
        "gpu": _gpu_memory(),
    })


def _load_pyannote_waveform(audio_path):
    """Decode once with WhisperX/FFmpeg and bypass TorchCodec on Windows."""
    import whisperx
    audio = whisperx.load_audio(audio_path)
    return {"waveform": torch.from_numpy(audio).unsqueeze(0), "sample_rate": 16000}


def _alignment_segments(text, approximate_timings, duration, max_segment_seconds=24.0):
    """Build bounded WhisperX segments without changing the supplied text."""
    words = [word for word in text.split() if word]
    if not words:
        return []

    valid_timings = (
        isinstance(approximate_timings, list)
        and len(approximate_timings) == len(words)
        and all(
            isinstance(item, dict)
            and isinstance(item.get("start"), (int, float))
            and isinstance(item.get("end"), (int, float))
            for item in approximate_timings
        )
        # תזמונים שחורגים מאורך השמע (למשל אחרי חיתוך) יצרו מקטע שמתחיל אחרי שהוא נגמר,
        # ו-whisperx קיבל קטע שמע ריק. במקרה כזה מיישרים על כל השמע, כמו בלי תזמונים.
        and all(float(item["start"]) <= duration + 1.0 for item in approximate_timings)
    )
    if not valid_timings:
        return [{"start": 0.0, "end": round(duration, 3), "text": " ".join(words)}]

    segments = []
    start_index = 0
    for index in range(1, len(words) + 1):
        segment_start = float(approximate_timings[start_index]["start"])
        segment_end = float(approximate_timings[index - 1]["end"])
        at_end = index == len(words)
        next_gap = (
            float(approximate_timings[index]["start"]) - segment_end
            if not at_end else 0.0
        )
        should_split = (
            at_end
            or segment_end - segment_start >= max_segment_seconds
            or next_gap >= 1.2
            or index - start_index >= 120
        )
        if not should_split:
            continue
        seg_start = round(min(max(0.0, segment_start - 0.6), duration), 3)
        seg_end = round(min(duration, max(segment_end + 0.6, segment_start + 0.1)), 3)
        segments.append({
            "start": seg_start,
            "end": max(seg_start, seg_end),
            "text": " ".join(words[start_index:index]),
        })
        start_index = index
    return segments


def _alignment_word_key(value):
    """Normalize Hebrew words for acoustic/reference matching only."""
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(char for char in value if unicodedata.category(char) != "Mn")
    value = re.sub(r"[^\w\u05d0-\u05ea]", "", value, flags=re.UNICODE)
    return value.translate(str.maketrans("ךםןףץ", "כמנפצ")).lower()


def _map_reference_to_acoustic_timings(text, acoustic_timings, duration):
    """Transfer acoustic anchors to corrected text and interpolate edited words."""
    reference_words = [word for word in text.split() if word]
    usable_acoustic = [
        item for item in (acoustic_timings or [])
        if (
            isinstance(item, dict)
            and _alignment_word_key(item.get("word"))
            and isinstance(item.get("start"), (int, float))
            and isinstance(item.get("end"), (int, float))
        )
    ]
    if not reference_words or not usable_acoustic:
        return []

    matcher = SequenceMatcher(
        None,
        [_alignment_word_key(word) for word in reference_words],
        [_alignment_word_key(item["word"]) for item in usable_acoustic],
        autojunk=False,
    )
    anchors = {}
    for block in matcher.get_matching_blocks():
        for offset in range(block.size):
            ref_index = block.a + offset
            source = usable_acoustic[block.b + offset]
            anchors[ref_index] = (float(source["start"]), float(source["end"]))

    # A few exact anchors are enough to constrain interpolation; for heavily
    # edited text, duration-based interpolation is still safer than one huge segment.
    timings = [None] * len(reference_words)
    for index, (start, end) in anchors.items():
        timings[index] = {"word": reference_words[index], "start": start, "end": end}

    anchor_indices = sorted(anchors)
    boundaries = [-1] + anchor_indices + [len(reference_words)]
    for boundary_index in range(len(boundaries) - 1):
        left_index = boundaries[boundary_index]
        right_index = boundaries[boundary_index + 1]
        missing = right_index - left_index - 1
        if missing <= 0:
            continue
        left_time = timings[left_index]["end"] if left_index >= 0 else 0.0
        right_time = (
            timings[right_index]["start"]
            if right_index < len(reference_words)
            else duration
        )
        span = max(0.05 * missing, right_time - left_time)
        step = span / missing
        for offset in range(1, missing + 1):
            index = left_index + offset
            start = min(duration, left_time + step * (offset - 1))
            end = min(duration, max(start + 0.03, left_time + step * offset))
            timings[index] = {
                "word": reference_words[index],
                "start": round(start, 3),
                "end": round(end, 3),
            }

    return timings


def _bootstrap_alignment_timings(audio_path, text, language, model_id, duration):
    """Use local Whisper only to locate corrected text before forced alignment."""
    model = load_model(model_id)
    transcribe_options = {
        "language": language if language != "auto" else None,
        "word_timestamps": True,
        "beam_size": 1,
        "vad_filter": True,
        "condition_on_previous_text": False,
    }
    try:
        segments, _ = model.transcribe(audio_path, **transcribe_options)
        segments = list(segments)
    except Exception as exc:
        if "flash attention" not in str(exc).lower():
            raise
        model = _reload_model_without_flash(model_id)
        segments, _ = model.transcribe(audio_path, **transcribe_options)
        segments = list(segments)
    acoustic_timings = []
    for segment in segments:
        for word in segment.words or []:
            if word.word and word.end >= word.start:
                acoustic_timings.append({
                    "word": word.word.strip(),
                    "start": float(word.start),
                    "end": float(word.end),
                })
    reference_keys = [_alignment_word_key(word) for word in text.split() if word]
    acoustic_keys = [_alignment_word_key(item["word"]) for item in acoustic_timings]
    matched_words = sum(
        block.size
        for block in SequenceMatcher(None, reference_keys, acoustic_keys, autojunk=False).get_matching_blocks()
    )
    evidence_coverage = matched_words / max(1, len(reference_keys))
    return (
        _map_reference_to_acoustic_timings(text, acoustic_timings, duration),
        evidence_coverage,
    )


@app.route("/align-text", methods=["POST"])
@gpu_exclusive("יישור טקסט")
def align_text_to_audio():
    """Force-align corrected text to audio while preserving the text verbatim."""
    if "file" not in request.files:
        return jsonify({"error": "No audio file provided"}), 400

    text = (request.form.get("text") or "").strip()
    if not text:
        return jsonify({"error": "No reference text provided"}), 400

    language = (request.form.get("language") or "he").strip() or "he"
    try:
        approximate_timings = json.loads(request.form.get("approximate_timings") or "null")
    except json.JSONDecodeError:
        return jsonify({"error": "Invalid approximate_timings JSON"}), 400

    audio_file = request.files["file"]
    suffix = _safe_suffix(audio_file.filename)
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        audio_file.save(tmp)
        tmp_path = tmp.name

    started = time.time()
    previous_model_id = _current_model_id
    align_model = None
    try:
        import whisperx  # type: ignore

        device = "cuda" if (_has_torch and torch.cuda.is_available()) else "cpu"
        audio = whisperx.load_audio(tmp_path)
        duration = max(0.1, len(audio) / 16000.0)
        alignment_source = "provided-timings"
        evidence_coverage = 1.0
        if not (
            isinstance(approximate_timings, list)
            and len(approximate_timings) == len(text.split())
        ):
            bootstrap_model_id = previous_model_id or _request_default_model(language)
            approximate_timings, evidence_coverage = _bootstrap_alignment_timings(
                tmp_path, text, language, bootstrap_model_id, duration
            )
            alignment_source = "local-whisper-bootstrap"

        _evict_all_whisper_models()
        _cleanup_gpu_memory()
        segments = _alignment_segments(text, approximate_timings, duration)
        if not segments:
            return jsonify({"error": "Reference text has no alignable words"}), 400

        align_model, align_meta = whisperx.load_align_model(
            language_code=language,
            device=device,
        )
        aligned = whisperx.align(
            segments,
            align_model,
            align_meta,
            tmp_path,
            device,
            return_char_alignments=False,
        )

        word_timings = []
        for item in aligned.get("word_segments", []) or []:
            word = str(item.get("word") or "").strip()
            start = item.get("start")
            end = item.get("end")
            if not word or not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
                continue
            if end < start:
                continue
            word_timings.append({
                "word": word,
                "start": round(float(start), 3),
                "end": round(float(end), 3),
                "probability": round(float(item.get("score", 0.0) or 0.0), 4),
            })

        monotonic = all(
            word_timings[index]["start"] >= word_timings[index - 1]["start"]
            for index in range(1, len(word_timings))
        )
        input_word_count = len(text.split())
        coverage = min(1.0, len(word_timings) / max(1, input_word_count))
        scores = [item["probability"] for item in word_timings if item["probability"] > 0]
        mean_score = sum(scores) / len(scores) if scores else 0.0

        return jsonify({
            "wordTimings": word_timings,
            "inputWordCount": input_word_count,
            "alignedWordCount": len(word_timings),
            "coverage": round(coverage, 4),
            "evidenceCoverage": round(evidence_coverage, 4),
            "meanConfidence": round(mean_score, 4),
            "monotonic": monotonic,
            "language": language,
            "audioDuration": round(duration, 3),
            "method": "whisperx-forced-alignment",
            "alignmentSource": alignment_source,
            "processingTime": round(time.time() - started, 2),
        })
    except ImportError:
        return jsonify({
            "error": "WhisperX is not installed",
            "install": "pip install whisperx==3.8.6",
        }), 503
    except Exception as exc:
        _log.error(f"Forced alignment failed: {exc}\n{_tb_module.format_exc()}")
        return jsonify({"error": str(exc)}), 500
    finally:
        if align_model is not None:
            del align_model
        _cleanup_gpu_memory()
        if previous_model_id:
            try:
                load_model(previous_model_id)
            except Exception as restore_exc:
                _log.warning(f"Could not restore Whisper model after alignment: {restore_exc}")
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


@app.route("/align-text-stream", methods=["POST"])
def align_text_to_audio_stream():
    """Force-align corrected text to audio, streaming per-segment word timings via SSE.

    Uses the exact same segmentation and alignment math as /align-text — segments
    are aligned one-by-one and emitted as soon as each is ready, so the client can
    enable word tracking progressively on long recordings. The final 'done' event
    carries the same quality metrics as the synchronous endpoint.
    Events: status (stage), segment (index/total/wordTimings/progress), done, error.
    """
    if "file" not in request.files:
        return jsonify({"error": "No audio file provided"}), 400

    text = (request.form.get("text") or "").strip()
    if not text:
        return jsonify({"error": "No reference text provided"}), 400

    language = (request.form.get("language") or "he").strip() or "he"
    try:
        approximate_timings = json.loads(request.form.get("approximate_timings") or "null")
    except json.JSONDecodeError:
        return jsonify({"error": "Invalid approximate_timings JSON"}), 400

    audio_file = request.files["file"]
    suffix = _safe_suffix(audio_file.filename)
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        audio_file.save(tmp)
        tmp_path = tmp.name

    def generate():
        started = time.time()
        previous_model_id = _current_model_id
        align_model = None
        approx = approximate_timings
        try:
            import whisperx  # type: ignore

            device = "cuda" if (_has_torch and torch.cuda.is_available()) else "cpu"
            audio = whisperx.load_audio(tmp_path)
            duration = max(0.1, len(audio) / 16000.0)
            alignment_source = "provided-timings"
            evidence_coverage = 1.0
            if not (isinstance(approx, list) and len(approx) == len(text.split())):
                yield f"data: {json.dumps({'type': 'status', 'stage': 'bootstrap', 'message': 'Locating text in audio...'})}\n\n"
                bootstrap_model_id = previous_model_id or _request_default_model(language)
                approx, evidence_coverage = _bootstrap_alignment_timings(
                    tmp_path, text, language, bootstrap_model_id, duration
                )
                alignment_source = "local-whisper-bootstrap"

            _evict_all_whisper_models()
            _cleanup_gpu_memory()
            segments = _alignment_segments(text, approx, duration)
            if not segments:
                yield f"data: {json.dumps({'type': 'error', 'error': 'Reference text has no alignable words'})}\n\n"
                return

            yield f"data: {json.dumps({'type': 'status', 'stage': 'align', 'totalSegments': len(segments), 'audioDuration': round(duration, 3)})}\n\n"
            align_model, align_meta = whisperx.load_align_model(
                language_code=language,
                device=device,
            )

            word_timings = []
            for seg_index, segment in enumerate(segments):
                aligned = whisperx.align(
                    [segment],
                    align_model,
                    align_meta,
                    tmp_path,
                    device,
                    return_char_alignments=False,
                )
                seg_timings = []
                for item in aligned.get("word_segments", []) or []:
                    word = str(item.get("word") or "").strip()
                    start = item.get("start")
                    end = item.get("end")
                    if not word or not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
                        continue
                    if end < start:
                        continue
                    seg_timings.append({
                        "word": word,
                        "start": round(float(start), 3),
                        "end": round(float(end), 3),
                        "probability": round(float(item.get("score", 0.0) or 0.0), 4),
                    })
                word_timings.extend(seg_timings)
                progress = round((seg_index + 1) / len(segments) * 100)
                yield f"data: {json.dumps({'type': 'segment', 'index': seg_index, 'total': len(segments), 'progress': progress, 'wordTimings': seg_timings})}\n\n"

            monotonic = all(
                word_timings[index]["start"] >= word_timings[index - 1]["start"]
                for index in range(1, len(word_timings))
            )
            input_word_count = len(text.split())
            coverage = min(1.0, len(word_timings) / max(1, input_word_count))
            scores = [item["probability"] for item in word_timings if item["probability"] > 0]
            mean_score = sum(scores) / len(scores) if scores else 0.0

            yield f"data: {json.dumps({'type': 'done', 'wordTimings': word_timings, 'inputWordCount': input_word_count, 'alignedWordCount': len(word_timings), 'coverage': round(coverage, 4), 'evidenceCoverage': round(evidence_coverage, 4), 'meanConfidence': round(mean_score, 4), 'monotonic': monotonic, 'language': language, 'audioDuration': round(duration, 3), 'method': 'whisperx-forced-alignment', 'alignmentSource': alignment_source, 'processingTime': round(time.time() - started, 2)})}\n\n"
        except ImportError:
            yield f"data: {json.dumps({'type': 'error', 'error': 'WhisperX is not installed', 'install': 'pip install whisperx==3.8.6'})}\n\n"
        except Exception as exc:
            _log.error(f"Streaming forced alignment failed: {exc}\n{_tb_module.format_exc()}")
            yield f"data: {json.dumps({'type': 'error', 'error': str(exc)})}\n\n"
        finally:
            align_model = None
            _cleanup_gpu_memory()
            if previous_model_id:
                try:
                    load_model(previous_model_id)
                except Exception as restore_exc:
                    _log.warning(f"Could not restore Whisper model after alignment: {restore_exc}")
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    return Response(gpu_exclusive_stream(generate(), "יישור טקסט"), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })


def _pyannote_local_path(model_id):
    """הנתיב של מודל הדוברים במחשב, אם הוא כבר הורד. אחרת None.

    מפתח הגישה נחוץ רק כדי *להוריד* את המודל. אחרי שהוא במחשב אפשר
    לטעון אותו ישירות מהתיקייה — בלי מפתח ובלי רשת. עד עכשיו השרת סירב
    להפעיל את המודל בלי מפתח גם כשהוא כבר היה במחשב, ונפל בשקט לשיטה
    הפשוטה של הפסקות שקט.
    """
    try:
        from huggingface_hub import snapshot_download
        return snapshot_download(model_id, local_files_only=True)
    except Exception:
        return None


def _load_pyannote_pipeline(model_id, hf_token):
    from pyannote.audio import Pipeline as PyannotePipeline
    local_path = _pyannote_local_path(model_id)
    if local_path:
        try:
            return PyannotePipeline.from_pretrained(local_path)
        except Exception as local_err:
            _log.warning(f"pyannote local load failed ({local_err}) — trying the hub")
    try:
        return PyannotePipeline.from_pretrained(model_id, token=hf_token)
    except TypeError:
        return PyannotePipeline.from_pretrained(model_id, use_auth_token=hf_token)


def _free_gpu_mb():
    """כמה זיכרון פנוי בכרטיס המסך, במגה. None אם אין כרטיס או שאי אפשר למדוד."""
    try:
        if _has_torch and torch.cuda.is_available():
            free_bytes, _total = torch.cuda.mem_get_info()
            return free_bytes / (1024 * 1024)
    except Exception:
        pass
    return None


def _repair_missing_speech(get_model, audio_path, raw_segments, speaker_segments, language, beam_size, duration):
    """משלים דיבור שהתמלול דילג עליו (ראה speech_holes.py). מחזיר (קטעים, דוח).

    כל אזור "דליל" — מדברים שם ויש מעט מדי מילים — נחתך מההקלטה ומתומלל לבדו,
    בלי גלאי דיבור ובלי רמזים. כך המנוע רואה רק את הקטע הקשה, ואינו מוותר עליו.
    """
    def _clip(start, end):
        with tempfile.TemporaryDirectory(prefix="repair-") as work:
            clip = os.path.join(work, "clip.wav")
            cut = subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.2f}", "-to", f"{end:.2f}", "-i", audio_path,
                 "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", clip],
                capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if cut.returncode != 0 or not os.path.exists(clip):
                raise RuntimeError("could not cut the clip")
            segments, _info = get_model().transcribe(
                clip, language=language if language != "auto" else None, beam_size=beam_size or 5,
                word_timestamps=True, vad_filter=False, condition_on_previous_text=False)
            fresh = []
            for seg in segments:
                words = [{"word": w.word.strip(), "start": round(w.start + start, 3),
                          "end": round(w.end + start, 3), "probability": round(w.probability, 3)}
                         for w in (seg.words or []) if w.word.strip()]
                fresh.append({"text": seg.text.strip(), "start": round(seg.start + start, 3),
                              "end": round(seg.end + start, 3), "words": words,
                              "avg_logprob": seg.avg_logprob, "no_speech_prob": seg.no_speech_prob,
                              "compression_ratio": seg.compression_ratio})
            return fresh

    return repair_sparse_speech(raw_segments, speaker_segments, _clip, duration=duration)


def _vad_speech_segments(audio_path):
    """מתי יש דיבור בהקלטה, לפי גלאי הדיבור.

    בתמלול הרגיל אין מנוע דוברים שיגיד מתי מדברים, אז גלאי הדיבור הוא השופט
    הבלתי תלוי של השלמת הדיבור החסר (ראה speech_holes.py). נבדק על שיעור של
    14 וחצי דקות: הוא מאתר את אותם שלושה מקומות חסרים שמנוע הדוברים מאתר.
    """
    from faster_whisper.audio import decode_audio
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    audio = decode_audio(audio_path, sampling_rate=16000)
    stamps = get_speech_timestamps(
        audio, VadOptions(threshold=0.5, min_silence_duration_ms=500, speech_pad_ms=200))
    return [{"speaker": "speech", "start": s["start"] / 16000.0, "end": s["end"] / 16000.0} for s in stamps]


def _can_run_pyannote(model_id, hf_token):
    """אפשר להפעיל את מודל הדוברים אם יש מפתח, או אם המודל כבר במחשב."""
    return bool(hf_token) or _pyannote_local_path(model_id) is not None


def _iter_pyannote_tracks(output):
    # Community-1 exposes a non-overlapping view designed for reconciling
    # diarization with ASR timestamps. Older pipelines fall back transparently.
    annotation = getattr(output, "exclusive_speaker_diarization", None)
    if annotation is None:
        annotation = getattr(output, "speaker_diarization", output)
    return annotation.itertracks(yield_label=True)


def _diarize_numbers(form):
    """קורא את הסף לשתיקה ואת מספר הדוברים. מחזיר (min_gap, expected_speakers, שגיאה).

    בעבר: float("abc") או int("two") הפילו את הבקשה בעמוד שגיאה של השרת (500), ו-"nan" או
    ערך שלילי התקבלו והחזירו תוצאה חסרת משמעות (דובר אחד לכל השיחה, או דובר חדש בכל קטע).
    """
    import math
    raw_gap = str(form.get("min_gap", "1.5") or "1.5").strip()
    raw_speakers = str(form.get("expected_speakers", "0") or "0").strip()
    try:
        min_gap = float(raw_gap)
    except ValueError:
        return None, None, f"min_gap must be a number of seconds, got {raw_gap!r}"
    if not math.isfinite(min_gap) or not 0 <= min_gap <= 60:
        return None, None, f"min_gap must be between 0 and 60 seconds, got {raw_gap!r}"
    try:
        expected_speakers = int(raw_speakers)
    except ValueError:
        return None, None, f"expected_speakers must be a whole number, got {raw_speakers!r}"
    if not 0 <= expected_speakers <= 50:
        return None, None, f"expected_speakers must be between 0 and 50, got {raw_speakers!r}"
    return min_gap, expected_speakers, None


@app.route("/diarize-stream", methods=["POST"])
def diarize_stream():
    """Transcribe audio with speaker diarization — SSE streaming progress & partial segments.

    Sends events: progress (stage+percent), segment (each segment as ready), done (final result), error.
    """
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400

    audio_file = request.files["file"]
    language = request.form.get("language", "he")
    model_id = request.form.get("model", _request_default_model(language))
    min_gap, expected_speakers, numbers_error = _diarize_numbers(request.form)
    if numbers_error:
        return jsonify({"error": numbers_error}), 400
    hf_token = request.form.get("hf_token", "")
    diarization_engine = request.form.get("diarization_engine", "auto").strip().lower()
    pyannote_model_id = request.form.get("pyannote_model", DEFAULT_PYANNOTE_MODEL).strip() or DEFAULT_PYANNOTE_MODEL
    # "זיהוי מהיר": חצי מזמן זיהוי הדוברים (ראה FAST_SEGMENTATION_STEP בגשר)
    diarizen_fast = str(request.form.get("diarizen_fast", "0")).strip().lower() in ("1", "true", "yes")
    # השלמת דיבור שהתמלול דילג עליו — דולק תמיד, אלא אם ביקשו במפורש לכבות
    repair_missing = str(request.form.get("repair_missing_speech", "1")).strip().lower() not in ("0", "false", "no")
    # התמלול כאן משתמש באותן הגדרות כמו התמלול הרגיל של המערכת: המנוע שנבחר,
    # רמת הדיוק, המילים המיוחדות, רמז הפתיחה ולשון הקודש. ההבדל היחיד הוא
    # בברירת המחדל כשלא נשלח כלום — רציף ובלי הקשר (ראה DIARIZE_DEFAULTS).
    tx_settings = resolve_transcribe_settings(
        request.form, language,
        presets=TRANSCRIPTION_PRESETS, auto_batch_size=auto_batch_size,
        resolve_prompt=_resolve_prompt_and_hotwords, defaults=DIARIZE_DEFAULTS,
    )

    resolved = MODEL_REGISTRY.get(model_id, model_id)
    suffix = _safe_suffix(audio_file.filename)

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        audio_file.save(tmp)
        tmp_path = tmp.name

    def _fmt_clock(seconds):
        total = int(max(0, seconds))
        return f"{total // 60}:{total % 60:02d}"

    def _sse_progress(stage, percent, warning=None):
        payload = {"type": "progress", "stage": stage, "percent": percent}
        if warning:
            payload["warning"] = warning
        return "data: " + json.dumps(payload) + "\n\n"

    def generate():
        try:
            start = time.time()
            yield f"data: {json.dumps({'type': 'progress', 'stage': 'טוען את מנוע התמלול...', 'percent': 5})}\n\n"

            pressure = engine_report.machine_pressure()
            run_reasons = []
            model = load_model(resolved, compute_type_override=tx_settings.compute_type)

            # ── זיהוי הדוברים מתחיל כבר עכשיו, במקביל לתמלול ──
            # שני השלבים אינם תלויים זה בזה, אז אין סיבה שהאחד יחכה לשני.
            # מודדים זיכרון אחרי שמנוע התמלול נטען; אם אין מקום לשניהם בכרטיס
            # המסך — זיהוי הדוברים ירוץ אחרי התמלול, כמו קודם.
            dz = {}
            dz_worker = None
            dz_began = None

            def _run_diarizen(device=None, free_mb=None):
                try:
                    dz["result"] = diarizen_bridge.run_diarizen(
                        tmp_path, num_speakers=expected_speakers, free_gpu_mb=free_mb,
                        use_worker=True, device=device, fast=diarizen_fast)
                except BaseException as thread_err:  # מועבר לחוט הראשי
                    dz["error"] = thread_err

            if diarization_engine == "diarizen" and diarizen_bridge.is_available():
                if diarizen_bridge.can_run_in_parallel(
                        _free_gpu_mb(), diarizen_bridge.worker_device() == "cuda"):
                    dz_began = time.time()
                    dz_worker = threading.Thread(target=_run_diarizen, kwargs={"device": "cuda"}, daemon=True)
                    dz_worker.start()

            yield f"data: {json.dumps({'type': 'progress', 'stage': 'מתמלל אודיו...', 'percent': 15})}\n\n"

            def _run(m):
                # אותה בניית פרמטרים בדיוק כמו בתמלול הרגיל (transcribe_settings.py)
                safe_prompt, safe_hotwords = _fit_whisper_prompt_budget(m, tx_settings.prompt, tx_settings.hotwords)
                kind, kwargs = build_transcribe_kwargs(
                    tx_settings, language, prompt=safe_prompt, hotwords=safe_hotwords)
                if kind == "batched":
                    from faster_whisper import BatchedInferencePipeline
                    return BatchedInferencePipeline(model=m).transcribe(tmp_path, **kwargs)
                return m.transcribe(tmp_path, **kwargs)

            try:
                segments_raw, info = _run(model)
            except Exception as fa_err:
                if "flash attention" in str(fa_err).lower():
                    model = _reload_model_without_flash(resolved)
                    segments_raw, info = _run(model)
                else:
                    raise

            # נקרא עכשיו: בהמשך מנוע התמלול עשוי להתפנות מהכרטיס
            engine_now = engine_report.actual_engine(model)

            # התמלול מתקדם תוך כדי המעבר על הקטעים, ולכן אפשר לדווח כמה
            # מההקלטה כבר תומלל — במקום לעמוד על אותו אחוז לאורך כל השלב.
            raw_segments = []
            total_sec = float(getattr(info, "duration", 0) or 0)
            last_reported = 15
            for seg in segments_raw:
                words = []
                if seg.words:
                    words = [{"word": w.word.strip(), "start": round(w.start, 3),
                              "end": round(w.end, 3), "probability": round(w.probability, 3)}
                             for w in seg.words]
                raw_segments.append({
                    "text": seg.text.strip(),
                    "start": round(seg.start, 3),
                    "end": round(seg.end, 3),
                    "words": words,
                })
                if total_sec > 0:
                    pct = 15 + int(min(1.0, seg.end / total_sec) * 40)
                    if pct >= last_reported + 2:
                        last_reported = pct
                        yield f"data: {json.dumps({'type': 'progress', 'stage': f'מתמלל… {_fmt_clock(seg.end)} מתוך {_fmt_clock(total_sec)}', 'percent': pct})}\n\n"

            yield f"data: {json.dumps({'type': 'progress', 'stage': f'מעבד {len(raw_segments)} קטעים...', 'percent': 55})}\n\n"

            # Speaker diarization
            speaker_segments = None
            diarization_method = "silence-gap"

            def _heartbeat(worker, label, began=None):
                """מחכה לחוט עבודה ושולח בינתיים "עדיין עובד" עם הזמן שעבר."""
                began = time.time() if began is None else began
                while worker.is_alive():
                    worker.join(timeout=3.0)
                    if worker.is_alive():
                        waited = time.time() - began
                        # מתקרבים ל-84% בלי להגיע אליו עד שהעבודה באמת נגמרת
                        pct = 60 + int(24 * (1 - 1 / (1 + waited / 60.0)))
                        yield _sse_progress(f"{label}… עברו {_fmt_clock(waited)}", pct)

            # ── המנוע החדש (DiariZen): רץ כתוכנית נפרדת, ראה diarizen_bridge.py ──
            if diarization_engine == "diarizen":
                if not diarizen_bridge.is_available():
                    yield _sse_progress("המנוע החדש אינו מותקן — ממשיך במודל הרגיל", 58, warning="diarizen-missing")
                else:
                    label = "מזהה מי דיבר מתי במנוע החדש"
                    if dz_worker is not None:
                        # התחיל במקביל לתמלול — נשאר רק לחכות לסיום, אם בכלל
                        if dz_worker.is_alive():
                            yield _sse_progress(label + "...", 60)
                            yield from _heartbeat(dz_worker, label, began=dz_began)
                        if "error" in dz:
                            _log.warning(f"DiariZen (parallel) failed: {dz['error']} — retrying after transcription")
                            dz.clear()
                            dz_worker = None
                    if dz_worker is None:
                        # מפנים זיכרון שהתמלול כבר לא צריך, ואז מודדים כמה באמת פנוי
                        _cleanup_gpu_memory()
                        free_mb = _free_gpu_mb()
                        if diarizen_bridge.pick_device(free_mb, use_worker=True) == "cpu":
                            # התמלול כבר הסתיים, אז מנוע התמלול עצמו אינו נחוץ עכשיו.
                            # מפנים אותו מכרטיס המסך כדי שזיהוי הדוברים לא יידחק למעבד
                            # האיטי (פי חמישה). הוא נטען שוב לבד בתמלול הבא, תוך שניות.
                            model = None  # כל עוד יש כאן הפניה למנוע, הזיכרון שלו אינו משתחרר
                            _evict_all_whisper_models()
                            _cleanup_gpu_memory()
                            free_mb = _free_gpu_mb()
                        on_cpu = diarizen_bridge.pick_device(free_mb, use_worker=True) == "cpu"
                        if on_cpu:
                            label = "מזהה מי דיבר מתי על המעבד, כי כרטיס המסך תפוס — זה ייקח יותר זמן"
                        yield _sse_progress(label + "...", 60)
                        dz_worker = threading.Thread(target=_run_diarizen, kwargs={"free_mb": free_mb}, daemon=True)
                        dz_worker.start()
                        yield from _heartbeat(dz_worker, label)
                    if "error" in dz:
                        _log.warning(f"DiariZen failed: {dz['error']} — falling back to pyannote")
                        run_reasons.append("speakers-fallback")
                        yield _sse_progress("המנוע החדש נכשל — ממשיך במודל הרגיל", 60, warning=str(dz["error"])[:200])
                    else:
                        speaker_segments = dz["result"]["turns"]
                        diarization_method = "diarizen"
                        _log.info(f"DiariZen: {len(speaker_segments)} turns, device={dz['result'].get('device')}, "
                                  f"warm={dz['result'].get('warm')}, parallel={dz_began is not None}, "
                                  f"fast={diarizen_fast}, "
                                  f"peak_gpu_mb={dz['result'].get('peak_gpu_mb')}, seconds={dz['result'].get('seconds')}")

            if speaker_segments is None and diarization_engine in {"auto", "pyannote", "diarizen"} and _can_run_pyannote(pyannote_model_id, hf_token):
                yield f"data: {json.dumps({'type': 'progress', 'stage': 'מזהה מי דיבר מתי...', 'percent': 60})}\n\n"
                try:
                    # זיהוי הדוברים לוקח דקה ויותר ואינו מדווח התקדמות משלו.
                    # מריצים אותו בחוט נפרד ושולחים בינתיים "עדיין עובד" עם
                    # הזמן שעבר, כדי שהמסך לא ייראה תקוע.
                    holder = {}

                    def _run_pyannote():
                        try:
                            pipe = _load_pyannote_pipeline(pyannote_model_id, hf_token)
                            if _has_torch and torch.cuda.is_available():
                                pipe.to(torch.device("cuda"))
                            holder["result"] = pipe(
                                _load_pyannote_waveform(tmp_path),
                                **({"num_speakers": expected_speakers} if expected_speakers else {}),
                            )
                        except BaseException as thread_err:  # מועבר לחוט הראשי
                            holder["error"] = thread_err

                    worker = threading.Thread(target=_run_pyannote, daemon=True)
                    worker.start()
                    yield from _heartbeat(worker, "מזהה מי דיבר מתי")
                    if "error" in holder:
                        raise holder["error"]
                    diarization = holder["result"]
                    speaker_segments = []
                    for turn, _, speaker in _iter_pyannote_tracks(diarization):
                        speaker_segments.append({"speaker": speaker, "start": round(turn.start, 3), "end": round(turn.end, 3)})
                    diarization_method = "pyannote"
                except ImportError:
                    _log.warning("pyannote.audio not installed — falling back to silence-gap")
                except Exception as e:
                    _log.warning(f"pyannote failed: {e} — falling back to silence-gap")
                    run_reasons.append("speakers-fallback")
                    # לא ליפול בשקט: המשתמש צריך לדעת שקיבל את השיטה הפשוטה
                    yield f"data: {json.dumps({'type': 'progress', 'stage': 'מודל הדוברים נכשל — ממשיך בשיטת הפסקות השקט', 'percent': 80, 'warning': str(e)[:200]})}\n\n"

            # ── השלמת דיבור שהתמלול דילג עליו ──
            # מנוע הדוברים יודע מתי מדברים, בלי קשר לתמלול. אזור שבו מדברים ויש
            # מעט מדי מילים מתומלל מחדש לבדו (ראה speech_holes.py).
            repair_report = None
            if repair_missing and speaker_segments and diarization_method in {"pyannote", "diarizen"}:
                yield _sse_progress("בודק שהתמלול לא דילג על דיבור...", 84)
                fix = {}

                def _get_model():
                    # מנוע התמלול אולי פונה כדי לפנות מקום לזיהוי הדוברים — נטען שוב
                    return load_model(resolved, compute_type_override=tx_settings.compute_type)

                def _run_repair():
                    try:
                        fix["result"] = _repair_missing_speech(
                            _get_model, tmp_path, raw_segments, speaker_segments, language,
                            tx_settings.beam_size, float(getattr(info, "duration", 0) or 0) or None)
                    except BaseException as thread_err:  # מועבר לחוט הראשי
                        fix["error"] = thread_err

                fix_worker = threading.Thread(target=_run_repair, daemon=True)
                fix_worker.start()
                while fix_worker.is_alive():
                    fix_worker.join(timeout=3.0)
                    if fix_worker.is_alive():
                        yield _sse_progress("משלים קטעים שהתמלול דילג עליהם...", 84)
                if "error" in fix:
                    _log.warning(f"Missing-speech repair failed: {fix['error']} — keeping the transcript as is")
                    run_reasons.append("repair-failed")
                else:
                    raw_segments, repair_report = fix["result"]
                    _log.info(f"Missing-speech repair: {repair_report}")

            yield f"data: {json.dumps({'type': 'progress', 'stage': 'מקצה דוברים לקטעים...', 'percent': 85})}\n\n"

            # Assign speakers — לכל מילה, לא לכל קטע. קטע של חצי דקה מכיל
            # בדרך כלל כמה דוברים, ושיוך של הקטע כולו לדובר אחד מוחק אותם.
            if speaker_segments and diarization_method in {"pyannote", "diarizen"}:
                raw_segments = assign_speakers_by_word(raw_segments, speaker_segments)
            else:
                current_speaker = 0
                for i, seg in enumerate(raw_segments):
                    if i > 0:
                        gap = seg["start"] - raw_segments[i - 1]["end"]
                        if gap >= min_gap:
                            current_speaker = (current_speaker + 1) % (expected_speakers or 10)
                    seg["speaker"] = f"SPEAKER_{current_speaker:02d}"

            # Normalize labels
            seen_speakers, speaker_counter = {}, 0
            for seg in raw_segments:
                sp = seg["speaker"]
                if sp not in seen_speakers:
                    seen_speakers[sp] = f"דובר {speaker_counter + 1}"
                    speaker_counter += 1
                seg["speaker_label"] = seen_speakers[sp]

            # Stream each segment
            for idx, seg in enumerate(raw_segments):
                pct = 85 + int((idx + 1) / len(raw_segments) * 14)
                yield f"data: {json.dumps({'type': 'segment', 'index': idx, 'total': len(raw_segments), 'percent': pct, 'segment': seg})}\n\n"

            elapsed = time.time() - start
            full_text = " ".join(s["text"] for s in raw_segments)
            run_report = engine_report.run_report(
                engine_now, tx_settings.compute_type, get_device(),
                batch_size=tx_settings.batch_size if tx_settings.fast_mode else None, extra=run_reasons, pressure=pressure)

            yield f"data: {json.dumps({'type': 'done', 'run_report': run_report, 'text': full_text, 'segments': raw_segments, 'speakers': list(seen_speakers.values()), 'speaker_count': speaker_counter, 'duration': round(info.duration, 2), 'language': info.language, 'model': resolved, 'processing_time': round(elapsed, 2), 'diarization_method': diarization_method, 'repair': repair_report})}\n\n"

        except Exception as e:
            _log.error(f"Diarize-stream error: {e}\n{_tb_module.format_exc()}")
            yield f"data: {json.dumps({'type': 'error', 'error': str(e)})}\n\n"
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    return app.response_class(gpu_exclusive_stream(generate(), "זיהוי דוברים"), mimetype="text/event-stream",
                              headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.route("/diarize", methods=["POST"])
@gpu_exclusive("זיהוי דוברים")
def diarize():
    """Transcribe audio with speaker diarization.

    Uses whisper segments + silence gap heuristics to detect speaker changes.
    If pyannote.audio is installed and a HuggingFace token is provided,
    uses proper neural speaker diarization instead.

    Form params:
        file: audio file
        model: whisper model id (optional)
        language: language code (optional, default 'he')
        min_gap: minimum silence gap (seconds) to consider a speaker change (default 1.5)
        hf_token: HuggingFace token for pyannote (optional)
        diarization_engine: auto | whisperx | pyannote | silence-gap (optional, default auto)
        whisperx_model: WhisperX model id (optional, default large-v3)
    """
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400

    audio_file = request.files["file"]
    language = request.form.get("language", "he")
    model_id = request.form.get("model", _request_default_model(language))
    min_gap, expected_speakers, numbers_error = _diarize_numbers(request.form)
    if numbers_error:
        return jsonify({"error": numbers_error}), 400
    hf_token = request.form.get("hf_token", "")
    diarization_engine = request.form.get("diarization_engine", "auto").strip().lower()
    whisperx_model = request.form.get("whisperx_model", "large-v3").strip() or "large-v3"
    pyannote_model_id = request.form.get("pyannote_model", DEFAULT_PYANNOTE_MODEL).strip() or DEFAULT_PYANNOTE_MODEL

    allowed_engines = {"auto", "whisperx", "pyannote", "silence-gap", "diarizen"}
    if diarization_engine not in allowed_engines:
        return jsonify({"error": f"Unsupported diarization_engine: {diarization_engine}", "supported": sorted(allowed_engines)}), 400

    resolved = MODEL_REGISTRY.get(model_id, model_id)
    suffix = _safe_suffix(audio_file.filename)

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        audio_file.save(tmp)
        tmp_path = tmp.name

    try:
        _log.info(
            f"Diarizing: {audio_file.filename} "
            f"(model={resolved}, lang={language}, min_gap={min_gap}, engine={diarization_engine})"
        )
        start = time.time()

        # ──────────────────────────────────────────────────────────────────
        # WhisperX path (high-quality alignment + diarization)
        # auto mode prefers WhisperX when available.
        # ──────────────────────────────────────────────────────────────────
        if diarization_engine in {"auto", "whisperx"}:
            try:
                import whisperx  # type: ignore

                wx_device = "cuda" if (_has_torch and torch.cuda.is_available()) else "cpu"
                wx_compute_type = "float16" if wx_device == "cuda" else "int8"
                wx_language = None if language == "auto" else language

                # The regular faster-whisper model is preloaded by the server.
                # Keeping it in VRAM alongside WhisperX and pyannote can terminate
                # the process at native CUDA level on laptop GPUs.
                _evict_all_whisper_models()
                _cleanup_gpu_memory()

                _log.info(
                    f"Using WhisperX (model={whisperx_model}, device={wx_device}, compute={wx_compute_type}, lang={wx_language or 'auto'})"
                )

                wx_model = whisperx.load_model(
                    whisperx_model,
                    wx_device,
                    compute_type=wx_compute_type,
                    language=wx_language,
                )
                wx_result = wx_model.transcribe(tmp_path, batch_size=16)

                # Force word-level alignment for higher timestamp precision
                align_model, align_meta = whisperx.load_align_model(
                    language_code=wx_result.get("language") or (wx_language or "he"),
                    device=wx_device,
                )
                aligned = whisperx.align(
                    wx_result.get("segments", []),
                    align_model,
                    align_meta,
                    tmp_path,
                    wx_device,
                    return_char_alignments=False,
                )

                # Transcription and alignment are complete. Their GPU models are
                # no longer needed while pyannote computes speaker embeddings.
                del wx_model, align_model
                _cleanup_gpu_memory()

                diarization_method = "whisperx+silence-gap"
                wx_reasons = []

                # Optional neural diarization (pyannote via WhisperX)
                if hf_token:
                    try:
                        # SpeechBrain registers deprecated optional aliases as LazyModule
                        # instances. Python 3.13 checkpoint inspection probes every loaded
                        # module and can accidentally import optional k2_fsa, aborting an
                        # otherwise valid pyannote pipeline load.
                        try:
                            import sys
                            from speechbrain.utils.importutils import LazyModule

                            for module_name, module in list(sys.modules.items()):
                                if isinstance(module, LazyModule):
                                    sys.modules.pop(module_name, None)
                        except (ImportError, AttributeError):
                            pass

                        from whisperx.diarize import DiarizationPipeline
                        diarize_pipeline = DiarizationPipeline(
                            model_name=pyannote_model_id,
                            token=hf_token,
                            device=wx_device,
                        )
                        diarization_kwargs = {"num_speakers": expected_speakers} if expected_speakers else {}
                        diarized_segments = diarize_pipeline(tmp_path, **diarization_kwargs)
                        aligned = whisperx.assign_word_speakers(diarized_segments, aligned)
                        diarization_method = "whisperx+pyannote"
                    except Exception as wx_diar_err:
                        wx_reasons.append("speakers-fallback")
                        _log.warning(f"WhisperX diarization pipeline failed: {wx_diar_err} — using silence-gap labels")

                raw_segments = []
                for seg in aligned.get("segments", []):
                    text = str(seg.get("text", "")).strip()
                    if not text:
                        continue
                    seg_start = round(float(seg.get("start", 0.0) or 0.0), 3)
                    seg_end = round(float(seg.get("end", seg_start) or seg_start), 3)

                    words = []
                    for w in seg.get("words", []) or []:
                        w_text = str(w.get("word", "")).strip()
                        if not w_text:
                            continue
                        words.append({
                            "word": w_text,
                            "start": round(float(w.get("start", seg_start) or seg_start), 3),
                            "end": round(float(w.get("end", seg_end) or seg_end), 3),
                            "probability": round(float(w.get("score", w.get("probability", 0.0)) or 0.0), 3),
                            "speaker": w.get("speaker") or seg.get("speaker"),
                        })

                    # pyannote assigns speakers at word level. A Whisper segment may
                    # contain a real speaker change, so retaining only seg["speaker"]
                    # hides that boundary. Split on consecutive word-speaker runs.
                    speaker_groups = []
                    for word in words:
                        word_speaker = word.get("speaker")
                        if speaker_groups and speaker_groups[-1]["speaker"] == word_speaker:
                            speaker_groups[-1]["words"].append(word)
                        else:
                            speaker_groups.append({"speaker": word_speaker, "words": [word]})

                    if len(speaker_groups) > 1 and any(group["speaker"] for group in speaker_groups):
                        for group in speaker_groups:
                            group_words = group["words"]
                            raw_segments.append({
                                "text": " ".join(word["word"] for word in group_words),
                                "start": group_words[0]["start"],
                                "end": group_words[-1]["end"],
                                "words": group_words,
                                "speaker": group["speaker"] or seg.get("speaker"),
                            })
                    else:
                        raw_segments.append({
                            "text": text,
                            "start": seg_start,
                            "end": seg_end,
                            "words": words,
                            "speaker": seg.get("speaker"),
                        })

                # If speaker was not assigned by WhisperX diarization, use silence-gap heuristic.
                current_speaker = 0
                for i, seg in enumerate(raw_segments):
                    has_speaker = bool(seg.get("speaker"))
                    if not has_speaker:
                        if i > 0:
                            gap = seg["start"] - raw_segments[i - 1]["end"]
                            if gap >= min_gap:
                                current_speaker = (current_speaker + 1) % (expected_speakers or 10)
                        seg["speaker"] = f"SPEAKER_{current_speaker:02d}"

                # Normalize speaker labels to sequential Hebrew labels
                seen_speakers = {}
                speaker_counter = 0
                for seg in raw_segments:
                    sp = str(seg.get("speaker") or "SPEAKER_00")
                    if sp not in seen_speakers:
                        seen_speakers[sp] = f"דובר {speaker_counter + 1}"
                        speaker_counter += 1
                    seg["speaker"] = sp
                    seg["speaker_label"] = seen_speakers[sp]

                elapsed = time.time() - start
                full_text = " ".join(s["text"] for s in raw_segments)
                duration = round(max((s["end"] for s in raw_segments), default=0.0), 2)

                _log.info(
                    f"Diarization done in {elapsed:.1f}s — {len(raw_segments)} segments, "
                    f"{speaker_counter} speakers ({diarization_method})"
                )

                return jsonify({
                    "text": full_text,
                    "segments": raw_segments,
                    "speakers": list(seen_speakers.values()),
                    "speaker_count": speaker_counter,
                    "duration": duration,
                    "language": wx_result.get("language") or language,
                    "model": whisperx_model,
                    "processing_time": round(elapsed, 2),
                    "diarization_method": diarization_method,
                    "run_report": engine_report.run_report(
                        {"device": wx_device, "compute_type": wx_compute_type}, None, get_device(), extra=wx_reasons),
                })

            except ImportError:
                if diarization_engine == "whisperx":
                    return jsonify({
                        "error": "WhisperX is not installed. Install it with: pip install whisperx",
                    }), 400
                _log.info("WhisperX not installed — falling back to existing diarization pipeline")
            except Exception as wx_err:
                if diarization_engine == "whisperx":
                    _log.error(f"WhisperX diarization error: {wx_err}\n{_tb_module.format_exc()}")
                    return jsonify({"error": f"WhisperX diarization failed: {wx_err}"}), 500
                _log.warning(f"WhisperX failed in auto mode: {wx_err} — falling back")

        # Load faster-whisper model for non-WhisperX path
        pressure = engine_report.machine_pressure()
        run_reasons = []
        model = load_model(resolved)
        hebrew_prompt = "תמלול שיחה בעברית." if language == "he" else None

        def _run_diarize(m):
            return m.transcribe(
                tmp_path,
                language=language if language != "auto" else None,
                word_timestamps=True,
                vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=500, speech_pad_ms=200),
                initial_prompt=hebrew_prompt,
            )

        try:
            segments_raw, info = _run_diarize(model)
        except Exception as fa_err:
            if "flash attention" in str(fa_err).lower():
                model = _reload_model_without_flash(resolved)
                segments_raw, info = _run_diarize(model)
            else:
                raise

        # נקרא עכשיו: בהמשך מנוע התמלול עשוי להתפנות מהכרטיס
        engine_now = engine_report.actual_engine(model)
        # Collect raw segments
        raw_segments = []
        for seg in segments_raw:
            words = []
            if seg.words:
                words = [{"word": w.word.strip(), "start": round(w.start, 3),
                          "end": round(w.end, 3), "probability": round(w.probability, 3)}
                         for w in seg.words]
            raw_segments.append({
                "text": seg.text.strip(),
                "start": round(seg.start, 3),
                "end": round(seg.end, 3),
                "words": words,
            })

        # Try pyannote diarization if available and token provided
        speaker_segments = None
        diarization_method = "silence-gap"

        if diarization_engine == "diarizen" and diarizen_bridge.is_available():
            try:
                _cleanup_gpu_memory()
                if diarizen_bridge.pick_device(_free_gpu_mb(), use_worker=True) == "cpu":
                    # ראה ההסבר בנתיב הזורם: מפנים את מנוע התמלול שכבר סיים
                    model = None
                    _evict_all_whisper_models()
                    _cleanup_gpu_memory()
                dz_result = diarizen_bridge.run_diarizen(
                    tmp_path, num_speakers=expected_speakers, free_gpu_mb=_free_gpu_mb(),
                    use_worker=True,
                    fast=str(request.form.get("diarizen_fast", "0")).strip().lower() in ("1", "true", "yes"))
                speaker_segments = dz_result["turns"]
                diarization_method = "diarizen"
            except Exception as dz_err:
                _log.warning(f"DiariZen failed: {dz_err} — falling back to pyannote")
                run_reasons.append("speakers-fallback")

        if speaker_segments is None and diarization_engine in {"auto", "pyannote", "diarizen"} and _can_run_pyannote(pyannote_model_id, hf_token):
            try:
                _log.info(f"Using pyannote.audio for speaker diarization (model={pyannote_model_id})")
                pipe = _load_pyannote_pipeline(pyannote_model_id, hf_token)
                if _has_torch and torch.cuda.is_available():
                    pipe.to(torch.device("cuda"))
                diarization = pipe(_load_pyannote_waveform(tmp_path), **({"num_speakers": expected_speakers} if expected_speakers else {}))
                speaker_segments = []
                for turn, _, speaker in _iter_pyannote_tracks(diarization):
                    speaker_segments.append({
                        "speaker": speaker,
                        "start": round(turn.start, 3),
                        "end": round(turn.end, 3),
                    })
                diarization_method = "pyannote"
            except ImportError:
                _log.warning("pyannote.audio not installed — falling back to silence-gap heuristic")
            except Exception as e:
                _log.warning(f"pyannote diarization failed: {e} — falling back to silence-gap heuristic")
                run_reasons.append("speakers-fallback")

        # השלמת דיבור שהתמלול דילג עליו — ראה speech_holes.py וההסבר בנתיב הזורם
        if (speaker_segments and diarization_method in {"pyannote", "diarizen"}
                and str(request.form.get("repair_missing_speech", "1")).strip().lower() not in ("0", "false", "no")):
            try:
                raw_segments, repair_report = _repair_missing_speech(
                    lambda: load_model(resolved), tmp_path, raw_segments, speaker_segments, language, 5,
                    float(getattr(info, "duration", 0) or 0) or None)
                _log.info(f"Missing-speech repair: {repair_report}")
            except Exception as repair_err:
                _log.warning(f"Missing-speech repair failed: {repair_err} — keeping the transcript as is")
                run_reasons.append("repair-failed")

        # Assign speakers to segments
        if speaker_segments and diarization_method in {"pyannote", "diarizen"}:
            # לכל מילה, לא לכל קטע — ראה speaker_assign.py
            raw_segments = assign_speakers_by_word(raw_segments, speaker_segments)
        else:
            # Silence-gap heuristic: detect speaker changes based on gaps between segments
            current_speaker = 0
            for i, seg in enumerate(raw_segments):
                if i > 0:
                    gap = seg["start"] - raw_segments[i - 1]["end"]
                    if gap >= min_gap:
                        current_speaker = (current_speaker + 1) % (expected_speakers or 10)
                seg["speaker"] = f"SPEAKER_{current_speaker:02d}"

        # Normalize speaker labels to sequential numbers
        seen_speakers = {}
        speaker_counter = 0
        for seg in raw_segments:
            sp = seg["speaker"]
            if sp not in seen_speakers:
                seen_speakers[sp] = f"דובר {speaker_counter + 1}"
                speaker_counter += 1
            seg["speaker_label"] = seen_speakers[sp]

        elapsed = time.time() - start
        full_text = " ".join(s["text"] for s in raw_segments)

        _log.info(f"Diarization done in {elapsed:.1f}s — {len(raw_segments)} segments, {speaker_counter} speakers ({diarization_method})")

        return jsonify({
            "text": full_text,
            "segments": raw_segments,
            "speakers": list(seen_speakers.values()),
            "speaker_count": speaker_counter,
            "duration": round(info.duration, 2),
            "language": info.language,
            "model": resolved,
            "processing_time": round(elapsed, 2),
            "diarization_method": diarization_method,
            "run_report": engine_report.run_report(
                engine_now, None, get_device(), extra=run_reasons, pressure=pressure),
        })

    except Exception as e:
        _log.error(f"Diarization error: {e}\n{_tb_module.format_exc()}")
        return jsonify({"error": str(e)}), 500
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


@app.route("/warmup", methods=["POST"])
@gpu_exclusive("חימום", timeout=30)        # חימום מיותר כשהכרטיס כבר עובד
def warmup_endpoint():
    """Warm up the GPU pipeline with a short silent audio — reduces first-transcription latency."""
    import numpy as np
    model_id = _current_model_id
    if not model_id:
        return jsonify({"status": "no_model", "message": "No model loaded"}), 400
    try:
        # Find the cached model
        model = None
        for key, m in _model_cache.items():
            if key.startswith(model_id + "::"):
                model = m
                break
        if model is None:
            return jsonify({"status": "no_model", "message": "Model not in cache"}), 400

        # Generate 1 second of silence at 16kHz and run through the pipeline
        silence = np.zeros(16000, dtype=np.float32)
        start = time.time()
        try:
            segments, _ = model.transcribe(silence, language="he")
            for _ in segments:
                pass  # consume generator
        except Exception as fa_err:
            if "flash attention" in str(fa_err).lower():
                model = _reload_model_without_flash(model_id)
                segments, _ = model.transcribe(silence, language="he")
                for _ in segments:
                    pass
            else:
                raise
        elapsed = time.time() - start
        print(f"  GPU warmup done in {elapsed:.2f}s")
        return jsonify({"status": "ok", "warmup_time": round(elapsed, 2)})
    except Exception as e:
        print(f"  Warmup failed: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/shutdown", methods=["POST"])
def shutdown_endpoint():
    """Gracefully shut down the server."""
    global _current_model_id
    _model_cache.clear()
    _model_last_used.clear()
    _current_model_id = None
    import gc; gc.collect()
    try:
        diarizen_bridge.shutdown_worker()   # לא להשאיר מנוע דוברים טעון אחרי השרת
    except Exception:
        pass
    print("\n  Server shutdown requested — bye!")
    # Return response before shutting down
    def _do_shutdown():
        import signal
        os.kill(os.getpid(), signal.SIGTERM)
    threading.Timer(0.5, _do_shutdown).start()
    return jsonify({"status": "shutting_down"})


def _evict_stale_models():
    """Background thread: evict models unused for MODEL_TTL_SECONDS and expired staged files.

    כל סבב עטוף בהגנה: תקלה אחת (למשל רשימה שהשתנתה באמצע המעבר עליה) הרגה בעבר את
    הרכיב בשקט, ואז קבצים זמניים הצטברו בכונן הראשי ומנועים לא התפנו מהכרטיס
    (מפת הכשלים 06.12.2026, ממצא 10).
    """
    while True:
        time.sleep(60)  # check every minute
        try:
            _evict_stale_models_once()
        except Exception as exc:  # noqa: BLE001
            print(f"  [cache] סבב הניקוי נכשל, ינסה שוב בעוד דקה: {exc}")


def _evict_stale_models_once():
    import gc
    now = time.time()
    if True:
        # עובדים על עותק: תמלול שרץ במקביל מעדכן את הרשימות האלה
        stale = [k for k, ts in list(_model_last_used.items()) if now - ts > MODEL_TTL_SECONDS]
        for key in stale:
            if key in _model_cache:
                _model_cache.pop(key, None)
                _model_last_used.pop(key, None)
                print(f"  [cache] Evicted idle model: {key}")
        if stale:
            gc.collect()

        # מנוע ההקראה. נבדק רק אם הוא כבר נטען אי פעם — אין טעם
        # לייבא אותו כאן ולגרום בדיוק לטעינה שאנחנו מנסים להימנע
        # ממנה.
        be = sys.modules.get("bluetts_engine")
        if be is not None and hasattr(be, "release_engine"):
            try:
                if be.release_engine(TTS_TTL_SECONDS):
                    print("  [cache] שוחרר מנוע ההקראה אחרי %d דקות ללא שימוש"
                          % (TTS_TTL_SECONDS // 60))
            except Exception as exc:
                print("  [cache] שחרור מנוע ההקראה נכשל: %s" % exc)

        # Cleanup expired staged files
        expired_stages = [sid for sid, info in list(_staged_files.items()) if now - info["timestamp"] > STAGE_TTL_SECONDS]
        for sid in expired_stages:
            info = _staged_files.pop(sid, None)
            if info:
                try:
                    os.unlink(info["path"])
                except OSError:
                    pass
                print(f"  [stage] Cleaned up expired staged file: {info['filename']}")

        # Reusable editor audio sessions have a longer TTL and are never
        # removed while a transcription is actively reading them.
        with _audio_sessions_lock:
            expired_sessions = [
                sid for sid, info in _audio_sessions.items()
                if info.get("in_use", 0) == 0
                and now - info.get("last_access", info.get("timestamp", now)) > AUDIO_SESSION_TTL_SECONDS
            ]
        for sid in expired_sessions:
            if _delete_audio_session(sid):
                print(f"  [audio-session] Cleaned up expired session: {sid[:8]}")

        # הורדות סרטונים ישנות: נשארו בתיקייה הזמנית לתמיד (מפת הכשלים 06.12.2026, ממצא 12)
        import shutil
        for job_dir in list(_YT_ROOT.iterdir()) if _YT_ROOT.exists() else []:
            try:
                if job_dir.is_dir() and now - job_dir.stat().st_mtime > YT_JOB_TTL_SECONDS:
                    shutil.rmtree(job_dir, ignore_errors=True)
            except OSError:
                pass


# ════════════════════════════════════════════════════════════════════
#  HARMONY ENGINE — pitch shifting & harmony generation
# ════════════════════════════════════════════════════════════════════

@app.route("/harmonize", methods=["POST"])
def harmonize_endpoint():
    """
    Generate harmonies from an audio file.

    Form fields:
      - audio: audio file (WAV/MP3/OGG/etc.)
      - voices: JSON array, e.g. [{"semitones":4,"gain":0.7},{"semitones":7,"gain":0.5}]
      - scale: "major"|"minor"|"chromatic"|"dorian"|"mixolydian"|"harmonic-minor"
      - root: "C"|"C#"|"D"|...|"B"
      - dryGain: float 0-1 (default 0.85)
      - wetGain: float 0-1 (default 0.7)
      - quality: "basic"|"pro"|"studio" (default "basic")
      - maxDuration: float seconds (optional, for preview)

    Returns: audio/wav
    """
    if "audio" not in request.files:
        return jsonify({"error": "No audio file provided"}), 400

    audio_file = request.files["audio"]
    audio_bytes = audio_file.read()

    if len(audio_bytes) == 0:
        return jsonify({"error": "Empty audio file"}), 400

    if len(audio_bytes) > MAX_UPLOAD_SIZE_MB * 1024 * 1024:
        return jsonify({"error": f"File too large (max {MAX_UPLOAD_SIZE_MB} MB)"}), 413

    try:
        voices_json = request.form.get("voices", "[]")
        voices = json.loads(voices_json)
        if not isinstance(voices, list) or not voices:
            return jsonify({"error": "voices must be a non-empty JSON array"}), 400
        # Validate voice entries
        for v in voices:
            if "semitones" not in v:
                return jsonify({"error": "Each voice must have 'semitones'"}), 400
            v["semitones"] = float(v["semitones"])
            v["gain"] = float(v.get("gain", 0.7))
    except (json.JSONDecodeError, ValueError) as e:
        return jsonify({"error": f"Invalid voices parameter: {e}"}), 400

    scale = request.form.get("scale", "major")
    root = request.form.get("root", "C")
    dry_gain = float(request.form.get("dryGain", "0.85"))
    wet_gain = float(request.form.get("wetGain", "0.7"))
    quality = request.form.get("quality", "basic")
    max_duration_str = request.form.get("maxDuration", "")
    max_duration = float(max_duration_str) if max_duration_str else None

    # Validate quality
    if quality not in ("basic", "pro", "studio"):
        quality = "basic"

    _log.info(f"[harmonize] quality={quality} voices={len(voices)} scale={scale} root={root} "
              f"dry={dry_gain:.2f} wet={wet_gain:.2f} maxDur={max_duration} size={len(audio_bytes)}")

    start_time = time.time()
    try:
        from server.harmony_engine import render_harmony
    except ImportError:
        # When running from project root, try direct import
        try:
            from harmony_engine import render_harmony
        except ImportError:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from harmony_engine import render_harmony

    try:
        wav_bytes = render_harmony(
            audio_bytes=audio_bytes,
            voices=voices,
            scale=scale,
            root=root,
            dry_gain=dry_gain,
            wet_gain=wet_gain,
            quality=quality,
            max_duration=max_duration,
        )
    except Exception as e:
        _log.error(f"[harmonize] Error: {e}\n{_tb_module.format_exc()}")
        return jsonify({"error": f"Harmony processing failed: {str(e)}"}), 500

    elapsed = time.time() - start_time
    _log.info(f"[harmonize] Done in {elapsed:.1f}s — {len(wav_bytes)} bytes output")

    return Response(wav_bytes, mimetype="audio/wav", headers={
        "Content-Disposition": "attachment; filename=harmonized.wav",
        "X-Processing-Time": f"{elapsed:.2f}",
        "X-Quality-Tier": quality,
    })


@app.route("/harmonize/capabilities", methods=["GET"])
def harmonize_capabilities():
    """Return available harmony processing tiers."""
    # Check which tiers are available
    tiers = {
        "basic": {"available": True, "label": "מהיר (STFT)", "label_en": "Fast (STFT)"},
        "pro": {"available": False, "label": "מקצועי (WORLD)", "label_en": "Pro (WORLD)"},
        "studio": {"available": False, "label": "סטודיו (Demucs+WORLD)", "label_en": "Studio (Demucs+WORLD)"},
    }
    try:
        import pyworld
        tiers["pro"]["available"] = True
    except ImportError:
        pass
    try:
        from server.harmony_engine import _check_demucs
        tiers["studio"]["available"] = _check_demucs()
    except ImportError:
        try:
            from harmony_engine import _check_demucs
            tiers["studio"]["available"] = _check_demucs()
        except ImportError:
            pass
    # If pro is not available but basic is, studio falls back to basic too
    if not tiers["pro"]["available"]:
        tiers["studio"]["available"] = False

    return jsonify({"tiers": tiers})


# ═══════════════════════════════════════════════════════════════════
#  NIKUD ENGINE — Hebrew diacritization (DICTA dictabert-large-char-menaked)
# ═══════════════════════════════════════════════════════════════════

def _import_nikud_engine():
    """Import the nikud engine module regardless of run context."""
    try:
        from server import nikud_engine as ne
        return ne
    except ImportError:
        try:
            import nikud_engine as ne
            return ne
        except ImportError:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import nikud_engine as ne
            return ne


@app.route("/nikud", methods=["POST"])
def nikud():
    """Add nikud (diacritics) to Hebrew text.

    JSON body: { "text": "...", "style": "male|haser" (optional),
                 "mark_matres_lectionis": "|" (optional advanced override) }
    Returns:   { "text": "<diacritized>", "device": "cuda|cpu", "style": "..." }
    """
    data = request.get_json(silent=True) or {}
    text = data.get("text", "")
    if not isinstance(text, str) or not text.strip():
        return jsonify({"error": "No text provided"}), 400
    # Safety cap to avoid OOM on huge payloads
    if len(text) > 100_000:
        return jsonify({"error": "Text too long (max 100,000 chars)"}), 413

    style = data.get("style") or "male"
    if style not in ("male", "haser"):
        style = "male"
    mark = data.get("mark_matres_lectionis") or None

    ne = _import_nikud_engine()
    if not ne.is_available():
        return jsonify({
            "error": "Nikud engine unavailable — install transformers",
            "hint": "pip install transformers",
        }), 503

    start_time = time.time()
    try:
        result = ne.add_nikud(text, style=style, mark_matres_lectionis=mark)
    except Exception as e:
        _log.error(f"[nikud] Error: {e}\n{_tb_module.format_exc()}")
        return jsonify({"error": f"Nikud failed: {str(e)}"}), 500

    elapsed = time.time() - start_time
    _log.info(f"[nikud] Done in {elapsed:.2f}s — {len(text)} chars (style={style})")
    return jsonify({
        "text": result,
        "device": ne.get_status().get("device", "cpu"),
        "style": style,
        "processing_time": round(elapsed, 2),
    })


@app.route("/nikud/warmup", methods=["POST"])
def nikud_warmup():
    """Pre-load the nikud model in a background thread (eliminates cold-start).

    Returns immediately; the model loads asynchronously. The frontend calls
    this when the text editor opens so the first real /nikud request is fast.
    """
    ne = _import_nikud_engine()
    if not ne.is_available():
        return jsonify({"warming": False, "available": False}), 200
    status = ne.get_status()
    if not status.get("loaded"):
        threading.Thread(target=ne.warmup, daemon=True).start()
    return jsonify({"warming": not status.get("loaded"), "available": True})


@app.route("/nikud/status", methods=["GET"])
def nikud_status():
    """Return nikud engine availability and load status."""
    ne = _import_nikud_engine()
    return jsonify(ne.get_status())


def main():
    global _api_key
    parser = argparse.ArgumentParser(description="Local Whisper Transcription Server")
    parser.add_argument("--port", type=int, default=3000, help="Port to listen on")
    parser.add_argument("--model", type=str, default=DEFAULT_MODEL, help="Default model to preload")
    parser.add_argument("--no-preload", action="store_true", help="Don't preload the default model")
    parser.add_argument("--api-key", type=str, default=None, help="Require API key for requests (or set WHISPER_API_KEY env var)")
    args = parser.parse_args()

    if args.api_key:
        _api_key = args.api_key

    # Before any model is loaded, so a card already known to reject flash
    # attention is not asked to try again.
    _load_flash_state()

    print("=" * 60)
    print("  Smart Hebrew Transcriber — Local Whisper Server")
    print("=" * 60)
    print(f"  Python: {sys.version.split()[0]}")
    print(f"  faster-whisper: {faster_whisper.__version__}")
    if _has_torch:
        print(f"  PyTorch: {torch.__version__}")
    device = get_device()
    gpu_name = get_gpu_name()
    if gpu_name:
        print(f"  GPU: {gpu_name}")
    print(f"  Port: {args.port}")
    print(f"  Default model: {args.model}")
    if _api_key:
        print(f"  API Key: {'*' * (len(_api_key) - 4)}{_api_key[-4:]}")
    else:
        print(f"  API Key: not set (open access)")
    print("=" * 60)

    if not args.no_preload:
        resolved = MODEL_REGISTRY.get(args.model, args.model)
        # Non-blocking: preload model in background thread so server starts instantly
        def _bg_preload(model_id):
            global _model_loading, _model_loading_id, _model_loading_progress
            with _model_loading_lock:
                _model_loading = True
                _model_loading_id = model_id
                _model_loading_progress = 'Pre-loading model...'
            try:
                model = load_model(model_id)
                print("  ✅ Background preload complete — model ready!")
                # Optional warm-up transcription.
                # Disabled by default because some Windows CUDA setups can crash
                # if runtime DLLs are incomplete (e.g. missing cuDNN).
                if os.environ.get("WHISPER_STARTUP_WARMUP", "0") == "1":
                    try:
                        import wave, struct, math
                        warmup_path = os.path.join(tempfile.gettempdir(), "_whisper_warmup.wav")
                        sr = 16000
                        dur = 2  # seconds
                        n = sr * dur
                        # 440 Hz sine wave — enough to produce at least one segment
                        samples = [int(16000 * math.sin(2 * math.pi * 440 * i / sr)) for i in range(n)]
                        with wave.open(warmup_path, "w") as wf:
                            wf.setnchannels(1)
                            wf.setsampwidth(2)
                            wf.setframerate(sr)
                            wf.writeframes(struct.pack("<" + "h" * n, *samples))
                        segments, _ = model.transcribe(warmup_path, language="he", beam_size=1)
                        list(segments)  # Force iteration to trigger flash attention errors
                        os.unlink(warmup_path)
                        print("  ✅ Warm-up transcription OK (flash attention validated)")
                    except Exception as wu_err:
                        if "flash attention" in str(wu_err).lower() or "flashattention" in str(wu_err).lower():
                            print(f"  ⚠️  Flash Attention failed during warm-up — reloading without it...")
                            _reload_model_without_flash(model_id)
                            print("  ✅ Model reloaded without Flash Attention — ready!")
                        else:
                            print(f"  ⚠️  Warm-up transcription warning: {wu_err}")
                        try:
                            os.unlink(warmup_path)
                        except OSError:
                            pass
            except Exception as e:
                print(f"  ⚠️  Background preload failed: {e}")
                print("  Server will still run — model will load on first request.")
            finally:
                with _model_loading_lock:
                    _model_loading = False
                    _model_loading_id = None
                    _model_loading_progress = ''

        print(f"\n  Pre-loading model in background: {resolved}...")
        bg_thread = threading.Thread(target=_bg_preload, args=(resolved,), daemon=True)
        bg_thread.start()

    print(f"\n  Server starting on http://localhost:{args.port}")

    # Start model cache eviction thread (frees VRAM for idle models)
    eviction_thread = threading.Thread(target=_evict_stale_models, daemon=True)
    eviction_thread.start()
    print(f"  Model cache TTL: {MODEL_TTL_SECONDS // 60} minutes")
    print(f"  Max upload size: {MAX_UPLOAD_SIZE_MB} MB")
    print(f"  Rate limit: {_rate_limit_max} requests/{_rate_limit_window}s per IP")
    print(f"  GPU concurrency: 1 (serialized via lock)")

    print("  Endpoints:")
    print("    GET  /health            — Server status + GPU memory info")
    print("    GET  /debug             — Full diagnostics (GPU, RAM, request history)")
    print("    GET  /diagnostics       — Complete request history")
    print("    GET  /metrics           — Per-model performance percentiles (p50/p95/p99)")
    print("    GET  /models            — Available models")
    print("    GET  /presets           — Available transcription presets")
    print("    POST /transcribe        — Transcribe audio (single response)")
    print("    POST /transcribe-stream — Transcribe audio (SSE streaming)")
    print("    POST /transcribe-stream?background=1 — same, as a tracked job")
    print("    GET  /transcribe-jobs   — list tracked transcription jobs")
    print("    GET  /transcribe-job/<id>/stream — re-attach to a tracked job")
    print("    POST /diarize           — Transcribe + speaker diarization")
    print("    POST /transcribe-live   — Low-latency chunk transcription (live mode)")
    print("    POST /youtube-transcribe — Download + transcribe YouTube video")
    print("    POST /stage-audio       — Pre-upload audio (parallel with preload)")
    print("    POST /convert-mp3       — Convert audio/video to MP3/OPUS/AAC (server FFmpeg)")
    print("    POST /cut-audio         — Cut audio/video into multiple segments (server FFmpeg)")
    print("    POST /merge-audio       — Merge audio clips in the requested order (server FFmpeg)")
    print("    POST /enhance-audio     — Enhance audio (AI/non-AI presets) to MP3/OPUS/AAC")
    print("    POST /harmonize         — Generate harmonies (basic/pro/studio)")
    print(f"    /lk/* legacy API        — {'ENABLED FOR ROLLBACK' if LEGACY_LK_API_ENABLED else 'disabled (HTTP 410)'}")
    print("    GET  /harmonize/capabilities — Available harmony tiers")
    print("    POST /nikud             — Add nikud (diacritics) to Hebrew text")
    print("    POST /nikud/warmup      — Pre-load nikud model (no cold-start)")
    print("    GET  /nikud/status      — Nikud engine availability")
    print("    POST /load-model        — Load model into GPU memory")
    print("    POST /preload-stream    — Preload model via SSE (background)")
    print("    POST /download-model    — Download model to disk only")
    print("    POST /unload-models     — Free GPU memory")
    print("    POST /shutdown          — Gracefully stop the server")
    print("    POST /training/start    — Start a LoRA fine-tuning job (requires peft, datasets)")
    print("    GET  /training/jobs     — List training jobs / adapters")
    print()

    # Wire up LoRA fine-tuning endpoints (no-op if module unavailable)
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from training_routes import register_training_routes  # type: ignore
        register_training_routes(app)
        print("  🎓 LoRA training routes registered (/training/*)")
    except Exception as e:
        print(f"  ⚠️ Training routes not loaded: {e}")

    # תיקון טקסט בעזרת קלוד, עם המפתח המקומי. הנתיב מוציא כסף, ולכן הוא פתוח
    # רק מהמחשב הזה — אלא אם השרת כולו מוגן במפתח שרת, והבקשה כבר עברה אותו.
    try:
        from text_correction import register_text_correction_routes  # type: ignore
        register_text_correction_routes(app, key_is_enforced=lambda: bool(_api_key))
        print("  ✍️ Text correction route registered (/claude-edit)")
    except Exception as e:
        print(f"  ⚠️ Text correction route not loaded: {e}")

    # השוואה לשירותי תמלול חיצוניים (מילאי, אלף בוט...), באותו סרגל של המנועים שלנו.
    # קורא את שיעורי המבחן הפרטיים, ולכן פתוח רק מהמחשב הזה (או עם מפתח שרת).
    try:
        from external_services import register_external_routes  # type: ignore
        from text_correction import comes_from_this_computer  # type: ignore
        register_external_routes(
            app, allowed=lambda req: bool(_api_key) or comes_from_this_computer(req.remote_addr, req.headers))
        print("  📊 External services comparison registered (/external/*)")
    except Exception as e:
        print(f"  ⚠️ External services comparison not loaded: {e}")

    # זיהוי מקורות בשיעור תורה ואימותם מול ספריא. מוציא כסף (קלוד) — רק מהמחשב הזה.
    try:
        from source_finder import register_source_routes  # type: ignore
        from text_correction import comes_from_this_computer  # type: ignore
        register_source_routes(
            app, allowed=lambda req: bool(_api_key) or comes_from_this_computer(req.remote_addr, req.headers))
        print("  📚 Source finder registered (/sources/find)")
    except Exception as e:
        print(f"  ⚠️ Source finder not loaded: {e}")

    # העוזר החי: חלון באתר שדרכו בעל האתר כותב לקלוד, וקלוד מדגים באתר. רק מהמחשב הזה.
    try:
        from live_assistant import register_assistant_routes  # type: ignore
        from text_correction import comes_from_this_computer  # type: ignore
        register_assistant_routes(app, allowed=lambda req: comes_from_this_computer(req.remote_addr, req.headers))
        print("  🧭 Live assistant registered (/assistant/*)")
    except Exception as e:
        print(f"  ⚠️ Live assistant not loaded: {e}")

    # דפי ההשוואה בשמיעה, עם שמירה אוטומטית של ההחלטות במחשב (05.12.2026). רק מהמחשב הזה.
    try:
        from listen_compare_routes import register_listen_compare_routes  # type: ignore
        from text_correction import comes_from_this_computer  # type: ignore
        register_listen_compare_routes(app, allowed=lambda req: comes_from_this_computer(req.remote_addr, req.headers))
        print("  🎧 Listen-compare pages registered (/listen/*)")
    except Exception as e:
        print(f"  ⚠️ Listen-compare pages not loaded: {e}")

    # מרכז הבדיקות: כתובת אחת ומראה אחד לכל הבדיקות (08.12.2026). רק מהמחשב הזה.
    try:
        from lab_routes import register_lab_routes  # type: ignore
        from text_correction import comes_from_this_computer  # type: ignore
        register_lab_routes(app, allowed=lambda req: comes_from_this_computer(req.remote_addr, req.headers))
        print("  🧪 Testing center registered (/lab/*)")
    except Exception as e:
        print(f"  ⚠️ Testing center not loaded: {e}")
    print()


    # אות חיים לשומר האוטומטי: קובץ קטן שנכתב כל כמה שניות ואומר אם השרת באמצע
    # עבודה. כל מסלולי התמלול עוברים דרך אותו מנעול, ולכן מנעול תפוס פירושו תמלול.
    try:
        import activity_marker
        activity_marker.start_beating(
            activity_marker.marker_path(args.port),
            lambda: activity_marker.describe(_transcribe_lock.locked(), activity_marker.loading_now()))
    except Exception as e:
        print(f"  ⚠️ Activity beat not started: {e}")

    # Use waitress production server with multi-threading (8 threads)
    # Falls back to Flask dev server if waitress is not installed
    try:
        from waitress import serve
        import os as _os
        _threads = int(_os.environ.get("SERVER_THREADS", "8"))
        print(f"  Server: waitress ({_threads} threads, timeout={WAITRESS_CHANNEL_TIMEOUT}s)")
        print()
        serve(app, listen=f'0.0.0.0:{args.port} [::1]:{args.port}', threads=_threads,
              channel_timeout=WAITRESS_CHANNEL_TIMEOUT,
              recv_bytes=WAITRESS_RECV_BYTES,
              # send_bytes הוא הסף שמתחתיו השרת *לא שולח* בזמן שהבקשה רצה.
              # הערך הקודם (65536) החזיק כל עדכון התקדמות קטן עד שנצברו
              # 64 אלף תווים — ולכן מסכי ההתקדמות עמדו על 0% דקות ארוכות
              # בזמן שהשרת עבד. 1 = לשלוח כל עדכון מיד (ברירת המחדל של waitress).
              send_bytes=1, url_scheme='http',
              connection_limit=200,
              cleanup_interval=30)
    except ImportError:
        print("  Server: Flask dev server (install waitress for production)")
        print("  Tip: pip install waitress")
        print()
        app.run(host="0.0.0.0", port=args.port, debug=False)


# ════════════════════════════════════════════════════════════════════════════
#  LASHON KODESH — Personal dictionary, grammar rules, post-processing
# ════════════════════════════════════════════════════════════════════════════

import sqlite3 as _sqlite3
import re as _re

_LK_DB_PATH = Path(__file__).parent / "lk_data.db"
LEGACY_LK_API_ENABLED = os.environ.get("ENABLE_LEGACY_LK_API", "0") == "1"


@app.before_request
def _block_legacy_lk_api():
    if request.path.startswith("/lk/") and not LEGACY_LK_API_ENABLED:
        return jsonify({
            "error": "legacy_lk_api_disabled",
            "message": "Use /transcribe-stream and the canonical client knowledge pipeline",
            "rollback": "Set ENABLE_LEGACY_LK_API=1 only for controlled legacy recovery",
        }), 410

_LK_SCHEMA = """
CREATE TABLE IF NOT EXISTS lk_dictionary (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    spoken_form   TEXT NOT NULL,
    correct_form  TEXT NOT NULL,
    source        TEXT DEFAULT 'manual',
    note          TEXT,
    count_applied INTEGER DEFAULT 0,
    created_at    TEXT DEFAULT (datetime('now')),
    UNIQUE(spoken_form)
);
CREATE TABLE IF NOT EXISTS lk_grammar_rules (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    pattern     TEXT NOT NULL,
    replacement TEXT NOT NULL,
    tradition   TEXT DEFAULT 'ashkenazi',
    enabled     INTEGER DEFAULT 1,
    priority    INTEGER DEFAULT 10,
    created_at  TEXT DEFAULT (datetime('now')),
    UNIQUE(name)
);
CREATE TABLE IF NOT EXISTS lk_sessions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT UNIQUE,
    created_at      TEXT DEFAULT (datetime('now')),
    audio_filename  TEXT,
    raw_text        TEXT,
    corrected_text  TEXT,
    words_fixed     INTEGER DEFAULT 0
);
"""

# Built-in Ashkenazi grammar rules seeded on first run
_LK_BUILTIN_RULES = [
    ("תוירה → תורה", r'\bתוירה\b', "תורה", "ashkenazi", 1, 100),
    ("קוידש → קודש", r'\bקוידש\b', "קודש", "ashkenazi", 1, 95),
    ("מוישה → משה", r'\bמוישה\b', "משה", "ashkenazi", 1, 90),
    ("שאבעס → שבת", r'\bשאבעס\b', "שבת", "ashkenazi", 1, 85),
    ("שאבס → שבת", r'\bשאבס\b', "שבת", "ashkenazi", 1, 80),
    ("אמעס → אמת", r'\bאמעס\b', "אמת", "ashkenazi", 1, 75),
]

_LK_UNSAFE_LEGACY_RULE_NAMES = (
    "תו-ללא-דגש → ס (אשכנז)",
    "שַׁבָּת → שַׁבָּס",
    "ברכות → ברוכות (blessing-form)",
    "תורה → תוירה",
    "שבת → שבס",
    "יום טוב → יום טויב",
    "מִצְוָה → מִצְוָה (maintain)",
    "מצוה → מצוה",
)


@contextmanager
def _lk_db():
    """Open LK SQLite connection (thread-safe)."""
    _LK_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = _sqlite3.connect(str(_LK_DB_PATH), check_same_thread=False)
    conn.row_factory = _sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def _lk_init():
    """Ensure schema and seed built-in rules."""
    with _lk_db() as conn:
        conn.executescript(_LK_SCHEMA)
        for (name, pattern, replacement, tradition, enabled, priority) in _LK_BUILTIN_RULES:
            conn.execute(
                "INSERT OR IGNORE INTO lk_grammar_rules "
                "(name, pattern, replacement, tradition, enabled, priority) "
                "VALUES (?,?,?,?,?,?)",
                (name, pattern, replacement, tradition, enabled, priority)
            )
        # Old builds seeded rules that converted canonical Hebrew into phonetic
        # Ashkenazi spelling. Keep the rows for audit, but never apply them.
        conn.executemany(
            "UPDATE lk_grammar_rules SET enabled=0 WHERE name=?",
            [(name,) for name in _LK_UNSAFE_LEGACY_RULE_NAMES],
        )
        conn.commit()

# Initialise on import
try:
    _lk_init()
except Exception as _e:
    _log.warning(f"[LK] DB init failed: {_e}")


def _lk_apply_postprocessing(text: str) -> tuple[str, int]:
    """
    Apply enabled grammar rules (by priority DESC) then dictionary substitutions.
    Returns (corrected_text, words_fixed_count).
    """
    fixed = 0
    result = text

    # 1. Grammar rules (sorted by priority DESC)
    with _lk_db() as conn:
        rules = conn.execute(
            "SELECT pattern, replacement FROM lk_grammar_rules "
            "WHERE enabled=1 ORDER BY priority DESC"
        ).fetchall()
        for row in rules:
            matches = list(_re.finditer(row["pattern"], result))
            if not matches:
                continue
            result = _re.sub(row["pattern"], row["replacement"], result)
            fixed += len(matches)

        # 2. Dictionary substitutions (exact word match, case-insensitive)
        dictionary = conn.execute(
            "SELECT id, spoken_form, correct_form FROM lk_dictionary"
        ).fetchall()

    for entry in dictionary:
        spoken = _re.escape(entry["spoken_form"])
        pattern = rf'\b{spoken}\b'
        match_count = len(_re.findall(pattern, result, flags=_re.IGNORECASE))
        new_result = _re.sub(pattern, entry["correct_form"], result, flags=_re.IGNORECASE)
        if new_result != result:
            fixed += match_count
            result = new_result
            # Track the number of actual substitutions, not only the number of requests.
            try:
                with _lk_db() as conn:
                    conn.execute(
                        "UPDATE lk_dictionary SET count_applied=count_applied+? WHERE id=?",
                        (match_count, entry["id"])
                    )
                    conn.commit()
            except Exception:
                pass

    return result, fixed


# ── LK API endpoints ──────────────────────────────────────────────────────────

@app.route("/lk/dictionary", methods=["GET"])
def lk_dict_list():
    """Return all LK dictionary entries."""
    with _lk_db() as conn:
        rows = conn.execute(
            "SELECT * FROM lk_dictionary ORDER BY created_at DESC"
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/lk/dictionary", methods=["POST"])
def lk_dict_add():
    """Add or update a dictionary entry. Body: {spoken_form, correct_form, note?}"""
    data = request.get_json(force=True) or {}
    spoken = (data.get("spoken_form") or "").strip()
    correct = (data.get("correct_form") or "").strip()
    note = (data.get("note") or "").strip() or None
    source = data.get("source", "manual")
    if not spoken or not correct:
        return jsonify({"error": "spoken_form and correct_form are required"}), 400
    with _lk_db() as conn:
        conn.execute(
            "INSERT INTO lk_dictionary (spoken_form, correct_form, note, source) "
            "VALUES (?,?,?,?) ON CONFLICT(spoken_form) DO UPDATE SET "
            "correct_form=excluded.correct_form, note=excluded.note",
            (spoken, correct, note, source)
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM lk_dictionary WHERE spoken_form=?", (spoken,)
        ).fetchone()
    return jsonify(dict(row)), 201


@app.route("/lk/dictionary/<int:entry_id>", methods=["DELETE"])
def lk_dict_delete(entry_id: int):
    """Delete a dictionary entry by id."""
    with _lk_db() as conn:
        conn.execute("DELETE FROM lk_dictionary WHERE id=?", (entry_id,))
        conn.commit()
    return jsonify({"deleted": entry_id})


@app.route("/lk/rules", methods=["GET"])
def lk_rules_list():
    """Return all grammar rules."""
    with _lk_db() as conn:
        rows = conn.execute(
            "SELECT * FROM lk_grammar_rules ORDER BY priority DESC, id"
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/lk/rules", methods=["POST"])
def lk_rules_add():
    """Add or update a grammar rule. Body: {name, pattern, replacement, tradition?, priority?}"""
    data = request.get_json(force=True) or {}
    name = (data.get("name") or "").strip()
    pattern = (data.get("pattern") or "").strip()
    replacement = (data.get("replacement") or "").strip()
    tradition = data.get("tradition", "ashkenazi")
    enabled = 1 if data.get("enabled", True) else 0
    priority = int(data.get("priority", 10))
    if not name or not pattern:
        return jsonify({"error": "name and pattern are required"}), 400
    # Validate regex
    try:
        _re.compile(pattern)
    except _re.error as e:
        return jsonify({"error": f"Invalid regex: {e}"}), 400
    with _lk_db() as conn:
        conn.execute(
            "INSERT INTO lk_grammar_rules "
            "(name, pattern, replacement, tradition, enabled, priority) "
            "VALUES (?,?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET "
            "pattern=excluded.pattern, replacement=excluded.replacement, "
            "tradition=excluded.tradition, enabled=excluded.enabled, priority=excluded.priority",
            (name, pattern, replacement, tradition, enabled, priority)
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM lk_grammar_rules WHERE name=?", (name,)
        ).fetchone()
    return jsonify(dict(row)), 201


@app.route("/lk/rules/<int:rule_id>", methods=["PATCH"])
def lk_rules_toggle(rule_id: int):
    """Toggle enabled/disabled or update any field. Body: {enabled?, name?, ...}"""
    data = request.get_json(force=True) or {}
    with _lk_db() as conn:
        row = conn.execute(
            "SELECT * FROM lk_grammar_rules WHERE id=?", (rule_id,)
        ).fetchone()
        if not row:
            return jsonify({"error": "Rule not found"}), 404
        enabled = int(data.get("enabled", row["enabled"]))
        name = data.get("name", row["name"])
        pattern = data.get("pattern", row["pattern"])
        replacement = data.get("replacement", row["replacement"])
        priority = int(data.get("priority", row["priority"]))
        conn.execute(
            "UPDATE lk_grammar_rules SET enabled=?, name=?, pattern=?, "
            "replacement=?, priority=? WHERE id=?",
            (enabled, name, pattern, replacement, priority, rule_id)
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM lk_grammar_rules WHERE id=?", (rule_id,)
        ).fetchone()
    return jsonify(dict(row))


@app.route("/lk/rules/<int:rule_id>", methods=["DELETE"])
def lk_rules_delete(rule_id: int):
    """Delete a grammar rule by id."""
    with _lk_db() as conn:
        conn.execute("DELETE FROM lk_grammar_rules WHERE id=?", (rule_id,))
        conn.commit()
    return jsonify({"deleted": rule_id})


@app.route("/lk/transcribe", methods=["POST"])
@gpu_exclusive("תמלול לשון הקודש")
def lk_transcribe():
    """
    Transcribe audio with Lashon Kodesh mode ON + post-processing.
    Same as /transcribe but forces loshon_kodesh=True and applies the
    full LK post-processing pipeline (rules → dictionary).
    Form fields: file, beam_size (default 5), normalize (default 0).
    """
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400

    audio_file = request.files["file"]
    language = "he"
    beam_size = int(request.form.get("beam_size", 5))
    normalize = request.form.get("normalize", "0") == "1"

    # Force LK mode
    model_id = request.form.get("model", _request_default_model("he"))
    resolved = MODEL_REGISTRY.get(model_id, model_id)
    user_hotwords = request.form.get("hotwords", "")
    user_initial_prompt = request.form.get("initial_prompt", "").strip()

    initial_prompt, hotwords = _resolve_prompt_and_hotwords(
        "he", user_initial_prompt, user_hotwords, loshon_kodesh=True
    )

    suffix = _safe_suffix(audio_file.filename)
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        audio_file.save(tmp)
        tmp_path = tmp.name

    norm_path = None
    try:
        transcribe_path = tmp_path
        if normalize:
            norm_path = _normalize_audio(tmp_path)
            if norm_path != tmp_path:
                transcribe_path = norm_path

        model = load_model(resolved)
        start = time.time()

        from faster_whisper import BatchedInferencePipeline
        pipeline = BatchedInferencePipeline(model=model)
        safe_prompt, safe_hotwords = _fit_whisper_prompt_budget(model, initial_prompt, hotwords)
        segments_gen, info = pipeline.transcribe(
            transcribe_path,
            language="he",
            word_timestamps=True,
            beam_size=beam_size,
            batch_size=auto_batch_size(),
            initial_prompt=safe_prompt,
            hotwords=safe_hotwords,
            condition_on_previous_text=True,
        )
        segments = list(segments_gen)

        full_text_parts = []
        word_timings = []
        for seg in segments:
            full_text_parts.append(seg.text.strip())
            if seg.words:
                for w in seg.words:
                    word_timings.append({
                        "word": w.word.strip(),
                        "start": round(w.start, 3),
                        "end": round(w.end, 3),
                        "probability": round(w.probability, 3),
                    })

        raw_text = " ".join(full_text_parts)
        corrected_text, words_fixed = _lk_apply_postprocessing(raw_text)
        elapsed = time.time() - start

        # Save session
        import uuid as _uuid
        session_id = str(_uuid.uuid4())[:12]
        try:
            with _lk_db() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO lk_sessions "
                    "(session_id, audio_filename, raw_text, corrected_text, words_fixed) "
                    "VALUES (?,?,?,?,?)",
                    (session_id, audio_file.filename, raw_text, corrected_text, words_fixed)
                )
                conn.commit()
        except Exception as exc:
            _log.warning("[LK] Failed to save transcription session: %s", exc)

        return jsonify({
            "text": corrected_text,
            "raw_text": raw_text,
            "words_fixed": words_fixed,
            "wordTimings": word_timings,
            "duration": round(info.duration, 2),
            "processing_time": round(elapsed, 2),
            "session_id": session_id,
            "lk_mode": True,
        })

    except Exception as e:
        _log.error(f"[LK] transcribe error: {e}")
        return jsonify({"error": "Transcription failed"}), 500
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        if norm_path and norm_path != tmp_path:
            try:
                os.unlink(norm_path)
            except OSError:
                pass


@app.route("/lk/sessions", methods=["GET"])
def lk_sessions_list():
    """Return recent LK transcription sessions."""
    limit = min(int(request.args.get("limit", 50)), 200)
    with _lk_db() as conn:
        rows = conn.execute(
            "SELECT * FROM lk_sessions ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/lk/sessions/<string:session_id>/words", methods=["POST"])
def lk_session_add_word(session_id: str):
    """
    Learn a word correction from a transcription session.
    Body: {spoken_form, correct_form, note?}
    """
    data = request.get_json(force=True) or {}
    spoken = (data.get("spoken_form") or "").strip()
    correct = (data.get("correct_form") or "").strip()
    note = (data.get("note") or "").strip() or None
    if not spoken or not correct:
        return jsonify({"error": "spoken_form and correct_form required"}), 400
    with _lk_db() as conn:
        conn.execute(
            "INSERT INTO lk_dictionary (spoken_form, correct_form, note, source) "
            "VALUES (?,?,?,'session_correction') ON CONFLICT(spoken_form) DO UPDATE SET "
            "correct_form=excluded.correct_form, note=excluded.note",
            (spoken, correct, note)
        )
        conn.commit()
    return jsonify({"learned": spoken, "correct": correct}), 201


# ════════════════════════════════════════════════════════════════════════════
# COMPARE ENDPOINTS — in-app transcription comparison (12 systems)
# ════════════════════════════════════════════════════════════════════════════

_CMP_DB_PATH = Path(__file__).parent.parent / "tools" / "transcription_feedback.db"

_CMP_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id       TEXT UNIQUE,
    created_at       TEXT,
    audio_hash       TEXT,
    audio_filename   TEXT,
    duration_s       REAL,
    channels         INTEGER,
    sample_rate      INTEGER,
    dynamic_range_db REAL,
    snr_estimate_db  REAL,
    noise_rms        REAL,
    noise_level      TEXT,
    results_json     TEXT,
    recommended_id   TEXT,
    user_chosen_id   TEXT,
    user_notes       TEXT
);
"""

# 12 compare system configs: (id, label, beam, cond_prev, vad_agg, compute, normalize, denoise)
_CMP_SYSTEMS = [
    ("fast_n",  "⚡ Fast · norm",        1, False, True,  "int8_float16", True,  False),
    ("fast_r",  "⚡ Fast · raw",         1, False, True,  "int8_float16", False, False),
    ("bal_n",   "⚖ Balanced · norm",    3, True,  False, "int8_float16", True,  False),
    ("bal_r",   "⚖ Balanced · raw",     3, True,  False, "int8_float16", False, False),
    ("acc_n",   "🎯 Accurate · norm",    5, True,  False, "float16",      True,  False),
    ("acc_r",   "🎯 Accurate · raw",     5, True,  False, "float16",      False, False),
    ("b3_n",    "B3 · norm",            3, True,  False, "int8_float16", True,  False),
    ("b3_r",    "B3 · raw",             3, True,  False, "int8_float16", False, False),
    ("b5_n",    "B5 · norm",            5, True,  False, "int8_float16", True,  False),
    ("b5_r",    "B5 · raw",             5, True,  False, "int8_float16", False, False),
    ("b5_dn",   "B5+denoise · norm",    5, True,  False, "float16",      True,  True),
    ("b5_dr",   "B5+denoise · raw",     5, True,  False, "float16",      False, True),
]


def _cmp_db():
    _CMP_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = _sqlite3.connect(str(_CMP_DB_PATH))
    conn.row_factory = _sqlite3.Row
    conn.execute(_CMP_SCHEMA)
    conn.commit()
    return conn


def _cmp_recommend(dynamic_range: float, snr_db: float) -> tuple[str, str]:
    """Simple rule-based recommender (mirrors smart_compare.py logic)."""
    import math
    # Try k-NN from labeled sessions
    with _cmp_db() as conn:
        labeled = conn.execute(
            "SELECT dynamic_range_db, snr_estimate_db, duration_s, user_chosen_id "
            "FROM sessions WHERE user_chosen_id IS NOT NULL LIMIT 100"
        ).fetchall()

    K = 5
    if len(labeled) >= 3:
        def feat(dr, snr):
            return [min(1.0, dr / 30.0), min(1.0, snr / 40.0)]
        v = feat(dynamic_range, snr_db)
        neighbors = []
        for row in labeled:
            rv = feat(row["dynamic_range_db"] or 20, row["snr_estimate_db"] or 30)
            dist = math.sqrt(sum((a - b)**2 for a, b in zip(v, rv)))
            neighbors.append((dist, row["user_chosen_id"]))
        neighbors.sort(key=lambda x: x[0])
        top = neighbors[:K]
        votes: dict = {}
        for dist, cid in top:
            w = 1.0 / (dist + 0.01)
            votes[cid] = votes.get(cid, 0) + w
        best = max(votes, key=lambda k: votes[k])
        total = sum(votes.values())
        conf = votes[best] / total if total else 0
        if conf >= 0.5:
            sys_map = {s[0]: s[1] for s in _CMP_SYSTEMS}
            label = sys_map.get(best, best)
            return best, f"k-NN ({len(labeled)} דוגמאות) → {label} ({conf:.0%} ביטחון)"

    # Rule-based fallback
    if dynamic_range >= 16:
        return "fast_n", f"חוקים (dynamic range={dynamic_range:.1f}dB — נקי)"
    elif dynamic_range >= 15:
        return "bal_n", f"חוקים (dynamic range={dynamic_range:.1f}dB — רעש קל)"
    elif dynamic_range >= 14:
        return "b5_n", f"חוקים (dynamic range={dynamic_range:.1f}dB — רעש בינוני)"
    else:
        return "fast_r", f"חוקים (dynamic range={dynamic_range:.1f}dB — רעש כבד, skip norm)"


def _cmp_analyze_audio(path: str) -> dict:
    """Quick audio quality metrics (WAV only)."""
    info = {
        "duration_s": 0.0, "channels": 1, "sample_rate": 16000,
        "dynamic_range_db": 25.0, "snr_estimate_db": 40.0,
        "noise_rms": 0.0, "clipping_count": 0,
        "noise_level_label": "לא ידוע",
    }
    try:
        import wave, array, math, struct
        with wave.open(path, "rb") as wf:
            info["channels"] = wf.getnchannels()
            info["sample_rate"] = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
            info["duration_s"] = wf.getnframes() / wf.getframerate()
            width = wf.getsampwidth()
        if width == 2:
            samples = array.array("h", frames)
            vals = [abs(s) for s in samples]
            if not vals:
                return info
            peak = max(vals)
            peak_db = 20 * math.log10(max(peak, 1) / 32768)
            rms = math.sqrt(sum(s * s for s in samples) / len(samples))
            rms_db = 20 * math.log10(max(rms, 1) / 32768)
            n = len(samples) // 10
            quiet = sorted(vals)[:n]
            noise_rms = math.sqrt(sum(s * s for s in quiet) / max(len(quiet), 1))
            noise_db = 20 * math.log10(max(noise_rms, 1) / 32768)
            dynamic_range = rms_db - noise_db
            snr = rms_db - noise_db + 20
            clipping = sum(1 for s in samples if abs(s) >= 32700)
            info.update({
                "dynamic_range_db": round(dynamic_range, 1),
                "snr_estimate_db": round(max(snr, 0), 1),
                "noise_rms": round(noise_rms / 32768, 4),
                "clipping_count": clipping,
            })
            dr = dynamic_range
            if dr >= 16:
                info["noise_level_label"] = "נקי"
            elif dr >= 14:
                info["noise_level_label"] = "רעש קל"
            elif dr >= 10:
                info["noise_level_label"] = "רעש בינוני"
            else:
                info["noise_level_label"] = "רעש כבד"
    except Exception:
        pass
    return info


@app.route("/compare/sessions", methods=["GET"])
def compare_sessions_list():
    """List saved compare sessions, newest first."""
    limit = min(int(request.args.get("limit", 50)), 200)
    with _cmp_db() as conn:
        rows = conn.execute(
            "SELECT id, session_id, created_at, audio_filename, duration_s, "
            "noise_level, recommended_id, user_chosen_id "
            "FROM sessions ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/compare/sessions/<string:sid>", methods=["GET"])
def compare_session_get(sid: str):
    """Get a single compare session with full results."""
    with _cmp_db() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE session_id=?", (sid,)).fetchone()
    if not row:
        return jsonify({"error": "not found"}), 404
    d = dict(row)
    d["results"] = json.loads(d.pop("results_json") or "[]")
    return jsonify(d)


@app.route("/compare/sessions/<string:sid>/feedback", methods=["PATCH"])
def compare_session_feedback(sid: str):
    """Save user feedback for a session."""
    data = request.get_json(force=True) or {}
    chosen = (data.get("user_chosen_id") or "").strip() or None
    notes = (data.get("user_notes") or "").strip() or None
    with _cmp_db() as conn:
        conn.execute(
            "UPDATE sessions SET user_chosen_id=?, user_notes=? WHERE session_id=?",
            (chosen, notes, sid)
        )
        conn.commit()
    return jsonify({"updated": True})


@app.route("/compare/run", methods=["POST"])
def compare_run():
    """
    Run all 12 transcription systems on an uploaded audio file.
    Returns SSE stream: each event is one system result, final event has 'done':true.
    """
    import hashlib as _hl
    import uuid as _uuid

    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400

    audio_file = request.files["file"]
    suffix = os.path.splitext(audio_file.filename or "audio.wav")[1] or ".wav"

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        audio_file.save(tmp.name)
        tmp_path = tmp.name

    orig_filename = audio_file.filename or "audio"

    def _sse_stream():
        import hashlib as _hm
        import subprocess, wave, math, array

        denoise_path = None
        norm_path = None
        try:
            # Hash for session id
            h = _hm.sha256()
            with open(tmp_path, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
            audio_hash = h.hexdigest()[:16]
            session_id = f"cmp_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{audio_hash[:6]}"

            # Audio analysis
            audio_info = _cmp_analyze_audio(tmp_path)
            audio_info["filename"] = orig_filename

            # Convert non-wav to wav for analysis
            work_path = tmp_path
            if not suffix.lower().endswith(".wav"):
                wav_out = tmp_path + "_base.wav"
                try:
                    subprocess.run(
                        ["ffmpeg", "-y", "-i", tmp_path, "-ar", "16000", "-ac", "1", "-acodec", "pcm_s16le", wav_out],
                        capture_output=True, timeout=60
                    )
                    if os.path.exists(wav_out):
                        work_path = wav_out
                        audio_info = _cmp_analyze_audio(wav_out)
                        audio_info["filename"] = orig_filename
                except Exception:
                    pass

            # Pre-normalize
            norm_path = _normalize_audio(work_path)

            # Pre-denoise (aggressive ffmpeg afftdn)
            denoise_path = work_path + "_dn.wav"
            try:
                subprocess.run(
                    ["ffmpeg", "-y", "-i", work_path,
                     "-af", "highpass=f=80,lowpass=f=8000,afftdn=nf=-30,loudnorm=I=-16:TP=-1.5:LRA=11",
                     "-ar", "16000", "-ac", "1", "-acodec", "pcm_s16le", denoise_path],
                    capture_output=True, timeout=60
                )
                if not os.path.exists(denoise_path):
                    denoise_path = work_path
            except Exception:
                denoise_path = work_path

            # Recommendation
            recommended_id, rec_reason = _cmp_recommend(
                audio_info["dynamic_range_db"], audio_info["snr_estimate_db"]
            )

            # Emit audio_info event
            yield f"data: {json.dumps({'type':'audio_info','audio_info':audio_info,'session_id':session_id,'recommended_id':recommended_id,'rec_reason':rec_reason,'total':len(_CMP_SYSTEMS)}, ensure_ascii=False)}\n\n"

            model = load_model(_request_default_model("he"))
            results = []

            for idx, (sid_sys, label, beam, cond_prev, vad_agg, compute, do_norm, do_denoise) in enumerate(_CMP_SYSTEMS):
                t0 = time.time()
                try:
                    audio_for_sys = (norm_path if do_norm else work_path) if not do_denoise else denoise_path
                    if do_denoise and do_norm:
                        # denoise already applied; now apply loudnorm on top
                        audio_for_sys = denoise_path

                    from faster_whisper import BatchedInferencePipeline
                    pipeline = BatchedInferencePipeline(model=model)
                    cmp_batch = auto_batch_size()
                    segs_iter, info = pipeline.transcribe(
                        audio_for_sys,
                        language="he",
                        beam_size=beam,
                        batch_size=cmp_batch,
                        condition_on_previous_text=cond_prev,
                        word_timestamps=True,
                    )
                    words = []
                    text_parts = []
                    for seg in segs_iter:
                        text_parts.append(seg.text.strip())
                        if seg.words:
                            for w in seg.words:
                                words.append({
                                    "word": w.word.strip(),
                                    "prob": round(float(w.probability), 3),
                                })
                    full_text = " ".join(text_parts)
                    elapsed = round(time.time() - t0, 2)
                    word_count = len(full_text.split()) if full_text else 0
                    avg_prob = round(sum(w["prob"] for w in words) / max(len(words), 1), 3)

                    result = {
                        "id": sid_sys, "label": label, "beam": beam,
                        "normalize": do_norm, "denoise": do_denoise,
                        "text": full_text, "word_count": word_count,
                        "elapsed_s": elapsed, "avg_prob": avg_prob,
                        "words": words, "error": None,
                        "run_report": engine_report.run_report(
                            engine_report.actual_engine(model), None, get_device(), batch_size=cmp_batch,
                            pressure=engine_report.machine_pressure()),
                    }
                except Exception as e:
                    elapsed = round(time.time() - t0, 2)
                    result = {
                        "id": sid_sys, "label": label, "beam": beam,
                        "normalize": do_norm, "denoise": do_denoise,
                        "text": "", "word_count": 0, "elapsed_s": elapsed,
                        "avg_prob": 0, "words": [], "error": str(e)[:200],
                    }

                results.append(result)
                event_data = {"type": "result", "index": idx, "total": len(_CMP_SYSTEMS), "result": result}
                yield f"data: {json.dumps(event_data, ensure_ascii=False)}\n\n"

            # Save session
            with _cmp_db() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO sessions "
                    "(session_id, created_at, audio_hash, audio_filename, duration_s, channels, "
                    "sample_rate, dynamic_range_db, snr_estimate_db, noise_rms, noise_level, "
                    "results_json, recommended_id) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        session_id,
                        datetime.now(timezone.utc).isoformat(),
                        audio_hash,
                        orig_filename,
                        audio_info["duration_s"],
                        audio_info["channels"],
                        audio_info["sample_rate"],
                        audio_info["dynamic_range_db"],
                        audio_info["snr_estimate_db"],
                        audio_info["noise_rms"],
                        audio_info["noise_level_label"],
                        json.dumps(results, ensure_ascii=False),
                        recommended_id,
                    )
                )
                conn.commit()

            done_event = {
                "type": "done",
                "session_id": session_id,
                "recommended_id": recommended_id,
                "rec_reason": rec_reason,
                "audio_info": audio_info,
                "results": results,
            }
            yield f"data: {json.dumps(done_event, ensure_ascii=False)}\n\n"

        except Exception as e:
            yield f"data: {json.dumps({'type':'error','error':str(e)[:400]}, ensure_ascii=False)}\n\n"
        finally:
            for p in [tmp_path, denoise_path, norm_path]:
                if p and p != tmp_path and os.path.exists(p):
                    try:
                        os.unlink(p)
                    except Exception:
                        pass
            if os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except Exception:
                    pass

    return Response(
        gpu_exclusive_stream(_sse_stream(), "השוואת מנועים"),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── Benchmark stats ───────────────────────────────────────────────────────────
@app.route("/lk/benchmark/stats", methods=["GET"])
def lk_benchmark_stats():
    """Aggregate personal benchmark statistics."""
    import statistics as _st

    with _lk_db() as conn:
        sessions = conn.execute(
            "SELECT session_id, audio_filename, raw_text, corrected_text, words_fixed, created_at "
            "FROM lk_sessions ORDER BY created_at DESC LIMIT 100"
        ).fetchall()
        dict_entries = conn.execute(
            "SELECT spoken_form, correct_form, count_applied, source "
            "FROM lk_dictionary ORDER BY count_applied DESC LIMIT 20"
        ).fetchall()
        rules = conn.execute(
            "SELECT id, name, enabled FROM lk_grammar_rules"
        ).fetchall()

    total_sessions = len(sessions)
    total_words_fixed = sum(s["words_fixed"] for s in sessions)
    enabled_rules = sum(1 for r in rules if r["enabled"])

    session_data = []
    for s in sessions[:30]:
        raw_words = len((s["raw_text"] or "").split()) if s["raw_text"] else 0
        wf = s["words_fixed"] or 0
        session_data.append({
            "date": (s["created_at"] or "")[:16],
            "filename": s["audio_filename"] or "",
            "words_fixed": wf,
            "word_count": raw_words,
            "correction_rate": round(wf / max(raw_words, 1) * 100, 1),
        })

    top_corrections = [
        {"spoken": e["spoken_form"], "correct": e["correct_form"],
         "count": e["count_applied"], "source": e["source"]}
        for e in dict_entries if (e["count_applied"] or 0) > 0
    ]

    # Trend: compare last 5 sessions vs prior 5
    recent = [s["words_fixed"] for s in sessions[:5]]
    older = [s["words_fixed"] for s in sessions[5:10]]
    if recent and older:
        r_avg = _st.mean(recent)
        o_avg = _st.mean(older)
        # Fewer deterministic fixes for comparable recordings is the only
        # direction that can be described as improvement here. This remains a
        # heuristic, not an accuracy metric; WER/CER require ground truth.
        if r_avg < o_avg * 0.9:
            trend, trend_label = "improving", "נדרשו פחות תיקונים"
        elif r_avg > o_avg * 1.1:
            trend, trend_label = "declining", "נדרשו יותר תיקונים"
        else:
            trend, trend_label = "stable", "יציב 📊"
    else:
        trend, trend_label = "unknown", "אין מספיק נתונים"

    return jsonify({
        "total_sessions": total_sessions,
        "total_words_fixed": total_words_fixed,
        "total_dict_entries": len(dict_entries),
        "enabled_rules": enabled_rules,
        "top_corrections": top_corrections,
        "sessions": session_data,
        "trend": trend,
        "trend_label": trend_label,
    })


# ── Benchmark run ─────────────────────────────────────────────────────────────
@app.route("/lk/benchmark/run", methods=["POST"])
@gpu_exclusive("מדידת לשון הקודש")
def lk_benchmark_run():
    """
    Full benchmark analysis of an audio file.
    Returns per-word confidence, pronunciation score, rules fired, and personalised feedback.
    """
    import statistics as _st
    import re as _re
    import uuid as _uuid

    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400

    audio_file = request.files["file"]
    beam_size = int(request.form.get("beam_size", 5))

    suffix = os.path.splitext(audio_file.filename or "audio.wav")[1] or ".wav"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        audio_file.save(tmp.name)
        tmp_path = tmp.name

    try:
        t0 = time.time()
        model = load_model(_request_default_model("he"))

        segments_iter, info = model.transcribe(
            tmp_path,
            beam_size=beam_size,
            language="he",
            word_timestamps=True,
            initial_prompt=LOSHON_KODESH_PROMPT,
            hotwords=",".join(LOSHON_KODESH_HOTWORDS[:20]) if LOSHON_KODESH_HOTWORDS else None,
            condition_on_previous_text=False,
            no_speech_threshold=0.6,
            compression_ratio_threshold=2.4,
            repetition_penalty=1.3,
            log_prob_threshold=-1.0,
        )

        word_timings = []
        for seg in segments_iter:
            if hasattr(seg, "words") and seg.words:
                for w in seg.words:
                    word_timings.append({
                        "word": w.word.strip(),
                        "start": round(w.start, 2),
                        "end": round(w.end, 2),
                        "probability": round(float(w.probability), 3),
                    })

        raw_text = " ".join(wt["word"] for wt in word_timings if wt["word"])
        duration = float(info.duration or 0)
        processing_time = round(time.time() - t0, 2)

        corrected_text, words_fixed = _lk_apply_postprocessing(raw_text)

        # Detect which rules fired
        rules_fired = []
        with _lk_db() as conn:
            rules = conn.execute(
                "SELECT name, pattern FROM lk_grammar_rules WHERE enabled=1 ORDER BY priority DESC"
            ).fetchall()
            for r in rules:
                try:
                    if _re.search(r["pattern"], raw_text):
                        rules_fired.append(r["name"])
                except Exception:
                    pass
            dict_ents = conn.execute(
                "SELECT spoken_form, correct_form FROM lk_dictionary"
            ).fetchall()
            for e in dict_ents:
                if e["spoken_form"].lower() in raw_text.lower():
                    rules_fired.append(f"מילון: {e['spoken_form']} → {e['correct_form']}")

        # Scores
        probs = [wt["probability"] for wt in word_timings if wt["probability"] > 0]
        avg_prob = _st.mean(probs) if probs else 0.0
        total_words = len(word_timings) or 1
        recognition_confidence_score = round(avg_prob * 100, 1)
        rtf = round(processing_time / max(duration, 0.1), 3)

        # Grade
        if recognition_confidence_score >= 88:
            grade, grade_color = "מצוין 🏆", "green"
        elif recognition_confidence_score >= 74:
            grade, grade_color = "טוב 👍", "blue"
        elif recognition_confidence_score >= 60:
            grade, grade_color = "בסדר 📚", "amber"
        else:
            grade, grade_color = "צריך שיפור 💪", "red"

        weak_words = [wt["word"] for wt in word_timings if wt["probability"] < 0.65 and len(wt["word"]) > 1][:10]
        strong_words = [wt["word"] for wt in word_timings if wt["probability"] > 0.9 and len(wt["word"]) > 1]
        strong_pct = round(len(strong_words) / total_words * 100)

        if recognition_confidence_score >= 88:
            feedback = f"ביטחון הזיהוי של Whisper גבוה ב-{strong_pct}% מהמילים. זה אינו מדד הגייה ואינו מדד דיוק."
        elif recognition_confidence_score >= 74:
            feedback = f"ביטחון הזיהוי בינוני-גבוה. {len(weak_words)} מילים דורשות בדיקה מול האודיו."
        elif recognition_confidence_score >= 60:
            feedback = f"ביטחון הזיהוי בינוני. יש לבדוק מול האודיו את: {', '.join(weak_words[:5]) if weak_words else '—'}."
        else:
            feedback = f"קצב דיבור מהיר מדי, רעש רקע, או הגייה לא מוכרת. {len(weak_words)} מילים ברמת ביטחון נמוכה."

        tips = []
        if weak_words:
            tips.append(f"תרגל את המילים: {', '.join(weak_words[:5])}")
        if words_fixed > 0:
            tips.append(f"המערכת תיקנה {words_fixed} מילים — עיין בטאב מילון")
        if rtf > 0.5:
            tips.append("שקול שימוש במיקרופון איכותי לשיפור הדיוק")
        if not tips:
            tips.append("כל הכבוד! המשך לשמור על הגייה נקייה וברורה")

        # Save to sessions
        session_id = str(_uuid.uuid4())[:8]
        with _lk_db() as conn:
            conn.execute(
                "INSERT INTO lk_sessions (session_id, audio_filename, raw_text, corrected_text, words_fixed) "
                "VALUES (?,?,?,?,?)",
                (session_id, audio_file.filename or "benchmark", raw_text, corrected_text, words_fixed),
            )
            conn.commit()

        return jsonify({
            "session_id": session_id,
            "raw_text": raw_text,
            "corrected_text": corrected_text,
            "words_fixed": words_fixed,
            "word_timings": word_timings,
            "duration": round(duration, 2),
            "processing_time": processing_time,
            "rtf": rtf,
            "total_words": total_words,
            "recognition_confidence_score": recognition_confidence_score,
            # Kept as null for backward-compatible JSON shape. Whisper probability
            # is recognition confidence, not a pronunciation-quality measurement.
            "pronunciation_score": None,
            "pronunciation_score_available": False,
            "avg_probability": round(avg_prob, 3),
            "grade": grade,
            "grade_color": grade_color,
            "weak_words": weak_words,
            "strong_pct": strong_pct,
            "rules_fired": rules_fired,
            "feedback": feedback,
            "tips": tips,
        })
    finally:
        try:
            os.unlink(tmp_path)
        except Exception:
            pass



# ============================================================================
#  הקראה — המרת טקסט עברי לקול
#
#  שתי שכבות נפרדות בכוונה:
#     /tts/phonemize   עברית מנוקדת -> צלילים. מהיר, בלי מנוע.
#     /tts/speak       צלילים -> קול. דורש את המנוע המותקן.
#
#  ההפרדה חשובה כי אפשר לראות ולתקן את הצלילים לפני שמשלמים על
#  ההקראה, וכי המרת הצלילים עובדת גם כשהמנוע אינו מותקן.
# ============================================================================

def _tts_modules():
    """טוען את שלושת המודולים של ההקראה.

    הם נטענים כאן ולא בראש הקובץ, כדי ששרת התמלול יעלה גם אם מנוע
    ההקראה אינו מותקן. אין סיבה שהעדר הקראה ימנע תמלול.
    """
    import importlib
    import sys as _sys
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in _sys.path:
        _sys.path.insert(0, here)
    return (
        importlib.import_module("hebrew_phonemes"),
        importlib.import_module("bluetts_engine"),
        importlib.import_module("hebrew_nikud"),
    )


def _cloning_module():
    """טוען את מודול שכפול הקול בנפרד.

    הוא דורש חבילת עיבוד שמע כבדה, ואין סיבה לשלם עליה כשרק מקריאים.
    """
    import importlib
    import sys as _sys
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in _sys.path:
        _sys.path.insert(0, here)
    return importlib.import_module("voice_cloning")


@app.route("/tts/status", methods=["GET"])
def tts_status():
    """מה מותקן, אילו קולות יש, ועל מה הוא ירוץ."""
    try:
        hp, be, hn = _tts_modules()
    except Exception as exc:
        return jsonify({
            "installed": False,
            "error": f"לא ניתן לטעון את מודולי ההקראה: {exc}",
            "accents": [],
            "levels": [],
            "voices": [],
        })

    engine = be.get_engine()
    installed = engine.available()
    voices = []
    if installed:
        for name in engine.list_voices():
            try:
                info = engine.voice_info(name)
            except Exception:
                info = {"name": name, "source": "", "ref_frames": None}
            src = str(info.get("source") or "")
            voices.append({
                "id": name,
                # הקול העברי הוא היחיד שמתאים לעברית, ולכן חייב להיות מסומן.
                "hebrew": "hebrew" in src.lower(),
                # קול משוכפל מסומן, כדי שאפשר יהיה למחוק אותו ולא
                # לנסות למחוק קול שבא עם המנוע.
                "cloned": bool(info.get("cloned")),
                "note": str(info.get("note") or ""),
                "source": src,
                "refFrames": info.get("ref_frames"),
            })

    nikud = hn.get_nikud()
    try:
        cloner = _cloning_module().get_cloner()
        cloning_ok = cloner.available()
        cloning_missing = cloner.missing_files()
    except Exception as exc:
        cloning_ok, cloning_missing = False, [str(exc)[:120]]
    vocab = hp.engine_vocab()
    return jsonify({
        "installed": installed,
        "missingFiles": engine.missing_files(),
        "modelDir": engine.model_dir,
        "accents": hp.accent_options(),
        "levels": hp.level_options(),
        "nikudAvailable": nikud.available(),
        "nikudSizeMb": round(nikud.size_mb()),
        "cloningAvailable": cloning_ok,
        "cloningMissing": cloning_missing,
        "cloneMinSeconds": 2,
        "cloneMaxSeconds": 20,
        "voices": voices,
        "symbolCount": len(vocab),
        "sampleRate": be.SAMPLE_RATE,
        "defaultSteps": be.DEFAULT_STEPS,
        "defaultCfg": be.DEFAULT_CFG,
        "providers": engine.providers(),
    })


@app.route("/tts/phonemize", methods=["POST"])
def tts_phonemize():
    """עברית מנוקדת -> צלילים, עם אזהרות."""
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    accent = data.get("accent") or "ashkenazi"
    level = data.get("level") or "prayer"
    stress = bool(data.get("stress", True))
    auto_nikud = bool(data.get("autoNikud", True))

    if not text:
        return jsonify({"error": "לא נשלח טקסט."}), 400

    try:
        hp, _be, hn = _tts_modules()
    except Exception as exc:
        return jsonify({"error": f"מודול הצלילים אינו זמין: {exc}"}), 500

    nikud_added = False
    nikud_error = ""
    vocalized = text
    if auto_nikud:
        nikud = hn.get_nikud()
        if nikud.available():
            try:
                vocalized, nikud_added = nikud.add_nikud_if_missing(text)
            except Exception as exc:
                # כשל בניקוד אינו עוצר את ההמרה. הטקסט המקורי עובר
                # כמו שהוא, וממיר הצלילים יזהיר שאינו מנוקד.
                nikud_error = str(exc)
                _log.warning(f"[tts] nikud failed: {exc}")

    try:
        result = hp.phonemize(vocalized, accent=accent, level=level, stress=stress)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        _log.exception("[tts] phonemize failed")
        return jsonify({"error": f"המרת הצלילים נכשלה: {exc}"}), 500

    payload = result.as_dict()
    payload["vocalized"] = hn.strip_helpers(vocalized)
    payload["nikudAdded"] = nikud_added
    if nikud_added:
        payload["warnings"] = [
            "הטקסט נוקד אוטומטית. הניקוד נכון ברוב המקרים אבל לא בכולם — "
            "כדאי לעבור עליו, במיוחד בשמות ובמילים נדירות."
        ] + payload["warnings"]
    if nikud_error:
        payload["warnings"].append(f"הניקוד האוטומטי נכשל: {nikud_error}")
    return jsonify(payload)


@app.route("/tts/nikud", methods=["POST"])
def tts_nikud():
    """מנקד טקסט עברי.

    נפרד מההמרה לצלילים, כדי שאפשר יהיה לראות ולתקן את הניקוד לפני
    שממשיכים. ניקוד שגוי מייצר הגייה שגויה, ואין דרך לזהות את זה
    מהצלילים לבד.
    """
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    keep_helpers = bool(data.get("keepHelpers", False))
    if not text:
        return jsonify({"error": "לא נשלח טקסט."}), 400

    try:
        _hp, _be, hn = _tts_modules()
    except Exception as exc:
        return jsonify({"error": f"מודול הניקוד אינו זמין: {exc}"}), 500

    nikud = hn.get_nikud()
    if not nikud.available():
        return jsonify({"error": "המנקד אינו מותקן."}), 503

    before = hn.coverage(text)
    started = time.time()
    try:
        out = nikud.add_nikud(text, keep_helpers=keep_helpers)
    except hn.NikudError as exc:
        return jsonify({"error": str(exc)}), 422
    except Exception as exc:
        _log.exception("[tts] nikud failed")
        return jsonify({"error": f"הניקוד נכשל: {exc}"}), 500

    after = hn.coverage(out)
    return jsonify({
        "text": out,
        "coverageBefore": before[2],
        "coverageAfter": after[2],
        "words": after[1],
        "elapsed": round(time.time() - started, 2),
        "warnings": [
            "הניקוד אוטומטי. הוא נכון ברוב המקרים אבל לא בכולם — "
            "כדאי לעבור עליו, במיוחד בשמות ובמילים נדירות."
        ],
    })


@app.route("/tts/clone", methods=["POST"])
def tts_clone():
    """יוצר קול חדש מהקלטה.

    מה שנשמר הוא **זהות הקול בלבד, לא ההגייה**. הקול החדש לא ידבר
    אשכנזית מעצמו — ההגייה נקבעת על ידי הצלילים שנשלחים, וזה חלק
    אחר של המערכת. זאת נקודה שקל לטעות בה.
    """
    if "audio" not in request.files:
        return jsonify({"error": "לא נשלח קובץ שמע."}), 400
    name = (request.form.get("name") or "").strip()
    note = (request.form.get("note") or "").strip()
    overwrite = (request.form.get("overwrite") or "").lower() in ("1", "true", "yes")
    # מאיזו שנייה בקובץ לקחת. ריק פירושו שהמערכת תבחר לבד את הקטע
    # הרצוף ביותר של דיבור — נחוץ בהקלטת שיעור ארוכה, שבה ההתחלה
    # היא בדרך כלל שקט או פתיח.
    raw_start = (request.form.get("startSeconds") or "").strip()
    try:
        start_seconds = float(raw_start) if raw_start else None
    except ValueError:
        return jsonify({"error": "נקודת ההתחלה אינה מספר תקין."}), 400
    if start_seconds is not None and start_seconds < 0:
        return jsonify({"error": "נקודת ההתחלה אינה יכולה להיות שלילית."}), 400
    if not name:
        return jsonify({"error": "צריך לתת לקול שם."}), 400

    audio = request.files["audio"]
    raw = audio.read()
    if not raw:
        return jsonify({"error": "קובץ השמע ריק."}), 400
    if len(raw) > MAX_UPLOAD_SIZE_MB * 1024 * 1024:
        return jsonify({"error": f"הקובץ גדול מדי (עד {MAX_UPLOAD_SIZE_MB} מגה)."}), 413

    try:
        vc = _cloning_module()
        _hp, be, _hn = _tts_modules()
    except Exception as exc:
        return jsonify({"error": f"שכפול הקול אינו זמין: {exc}"}), 500

    cloner = vc.get_cloner()
    if not cloner.available():
        return jsonify({
            "error": "שכפול הקול אינו מותקן.",
            "missingFiles": cloner.missing_files(),
        }), 503

    suffix = os.path.splitext(audio.filename or "")[1] or ".wav"
    fd, tmp_path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(raw)
        try:
            report = cloner.clone(tmp_path, name, note=note, overwrite=overwrite,
                                  start_seconds=start_seconds)
        except vc.CloningError as exc:
            return jsonify({"error": str(exc)}), 422
        except Exception as exc:
            _log.exception("[tts] cloning failed")
            return jsonify({"error": f"שכפול הקול נכשל: {exc}"}), 500
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass

    # הקול הישן נשאר בזיכרון אחרת, וההקראה תמשיך להשתמש בו.
    be.get_engine().forget_voice(report.name)
    _log.info(f"[tts] cloned voice {report.name!r} from {report.seconds:.1f}s")
    return jsonify(report.as_dict())


@app.route("/tts/voices/<path:name>", methods=["DELETE"])
def tts_delete_voice(name):
    """מוחק קול משוכפל. קול שבא עם המנוע אינו נמחק."""
    try:
        vc = _cloning_module()
        _hp, be, _hn = _tts_modules()
    except Exception as exc:
        return jsonify({"error": f"שכפול הקול אינו זמין: {exc}"}), 500
    try:
        removed = vc.get_cloner().delete_voice(name)
    except vc.CloningError as exc:
        return jsonify({"error": str(exc)}), 403
    if not removed:
        return jsonify({"error": f"לא נמצא קול בשם {name!r}."}), 404
    be.get_engine().forget_voice(name)
    return jsonify({"deleted": name})


@app.route("/tts/speak", methods=["POST"])
def tts_speak():
    """מקריא טקסט עברי או צלילים, ומחזיר קובץ קול.

    אפשר לשלוח ``text`` (עברית מנוקדת) או ``ipa`` (צלילים ישירות).
    שליחת צלילים ישירות היא הדרך לעקוף את ההמרה כשרוצים לתקן הגייה
    של מילה אחת ביד.
    """
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    ipa = (data.get("ipa") or "").strip()
    accent = data.get("accent") or "ashkenazi"
    level = data.get("level") or "prayer"
    voice = data.get("voice") or "female"
    auto_nikud = bool(data.get("autoNikud", True))

    try:
        steps = max(4, min(64, int(data.get("steps") or 16)))
        cfg = max(1.0, min(8.0, float(data.get("cfg") or 3.0)))
        speed = max(0.5, min(2.0, float(data.get("speed") or 1.0)))
    except (TypeError, ValueError):
        return jsonify({"error": "אחד המספרים שנשלחו אינו תקין."}), 400
    seed = data.get("seed")
    seed = int(seed) if isinstance(seed, (int, float)) else None

    if not text and not ipa:
        return jsonify({"error": "לא נשלח טקסט ולא צלילים."}), 400

    try:
        hp, be, hn = _tts_modules()
    except Exception as exc:
        return jsonify({"error": f"מנוע ההקראה אינו זמין: {exc}"}), 500

    engine = be.get_engine()
    if not engine.available():
        return jsonify({
            "error": "מנוע ההקראה אינו מותקן.",
            "missingFiles": engine.missing_files(),
        }), 503

    warnings_out, per_word = [], []
    if not ipa:
        if auto_nikud:
            nikud = hn.get_nikud()
            if nikud.available():
                try:
                    text, _added = nikud.add_nikud_if_missing(text)
                except Exception as exc:
                    _log.warning(f"[tts] nikud failed: {exc}")
        try:
            pr = hp.phonemize(text, accent=accent, level=level, stress=True)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        ipa = pr.ipa
        warnings_out = pr.warnings
        per_word = [{"word": w, "ipa": p} for w, p in pr.per_word]
        if pr.unsupported:
            # המנוע זורק סימנים כאלה בשקט. עצירה כאן היא הדרך היחידה
            # שהמשתמש ידע שההקראה הייתה יוצאת חסרה.
            return jsonify({
                "error": "בצלילים יש סימנים שהמנוע אינו מכיר, והוא היה "
                         "זורק אותם בשקט. ההקראה נעצרה כדי שלא תקבל "
                         "תוצאה חסרה בלי לדעת.",
                "unsupported": pr.unsupported,
                "ipa": ipa,
            }), 422

    if not ipa:
        return jsonify({"error": "לא נותרו צלילים להקראה."}), 400

    started = time.time()
    try:
        wav, sr = engine.synthesize(
            ipa, voice=voice, steps=steps, cfg=cfg, speed=speed, seed=seed)
    except be.BlueTtsError as exc:
        return jsonify({"error": str(exc)}), 422
    except Exception as exc:
        _log.exception("[tts] synthesis failed")
        return jsonify({"error": f"ההקראה נכשלה: {exc}"}), 500

    import io as _io
    import wave as _wave
    import numpy as _np

    pcm = (_np.clip(wav, -1.0, 1.0) * 32767.0).astype("<i2")
    buf = _io.BytesIO()
    with _wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    raw = buf.getvalue()

    took = time.time() - started
    seconds = len(wav) / float(sr) if sr else 0.0
    _log.info(f"[tts] {seconds:.1f}s קול ב-{took:.1f}s  קול={voice} מבטא={accent}")

    return Response(raw, mimetype="audio/wav", headers={
        "Content-Disposition": 'inline; filename="speech.wav"',
        "X-Tts-Seconds": f"{seconds:.3f}",
        "X-Tts-Elapsed": f"{took:.3f}",
        "X-Tts-Ipa-Length": str(len(ipa)),
        "X-Tts-Warnings": str(len(warnings_out)),
        "Access-Control-Expose-Headers":
            "X-Tts-Seconds,X-Tts-Elapsed,X-Tts-Ipa-Length,X-Tts-Warnings",
    })

if __name__ == "__main__":
    use_normal_disk_and_memory_priority()
    main()
