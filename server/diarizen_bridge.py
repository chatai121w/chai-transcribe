# -*- coding: utf-8 -*-
"""הגשר בין השרת למנוע זיהוי הדוברים DiariZen.

המנוע יושב בסביבה נפרדת (‎.venv-diarizen) כי הוא דורש גרסה ישנה של ספריית
הדוברים. השרת אינו מייבא אותו — הוא מפעיל אותו כתוכנית נפרדת על קובץ קול,
ומקבל חזרה קובץ עם "מי דיבר מתי".

למה להחליף מנוע: נמדד על שיעור אמיתי של 14 וחצי דקות, מול תנועת השפתיים של
הדובר הראשי כאמת עצמאית. המנוע הקודם שייך 68% מהדיבור שלו לדובר אחד, עם 5%
טעויות; DiariZen — 84% עם 3% טעויות. חמישה מודלי טביעת קול חזקים יותר, שילוב
מודלים וניקוי רעש לא שיפרו את המנוע הקודם; רק החלפת שלב החיתוך שיפרה.

בטיחות זיכרון: בהגדרות שכאן המנוע צורך כגיגה אחד בכרטיס המסך. לפני הרצה
בודקים כמה זיכרון פנוי, ואם אין מספיק — מריצים על המעבד (איטי פי חמישה, אבל
אינו תוקע את המחשב).

מהירות (נמדד 28.11.2026 על קטע של דקה וחצי): טעינת הספריות של המנוע לוקחת
כ-40 שניות, והזיהוי עצמו כ-14. לכן השרת מחזיק מנוע אחד טעון (DiarizenWorker)
ומשתמש בו שוב ושוב; אחרי חמש דקות בלי עבודה הוא נסגר ומחזיר את הזיכרון.
"""
from __future__ import annotations

import atexit
import json
import os
import queue
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

# כמה זיכרון פנוי בכרטיס המסך נדרש כדי להריץ עליו (נמדד: שיא של כגיגה אחד)
MIN_FREE_GPU_MB = 1800
# התקרה שמעבר לה ההרצה נכשלת בשגיאה במקום לגלוש לזיכרון המחשב ולתקוע אותו
MEMORY_FRACTION = 0.35
BATCH_SIZE = 2
# זמן מרבי: על המעבד שיעור של שעה לוקח כשעה ורבע
DEFAULT_TIMEOUT_SEC = 3 * 60 * 60
# כמה זיכרון פנוי נדרש כדי להריץ את זיהוי הדוברים במקביל לתמלול, כששניהם על
# כרטיס המסך: כגיגה למנוע הדוברים, ועוד מרווח לזיכרון העבודה של התמלול.
PARALLEL_MIN_FREE_GPU_MB = 3000
# המנוע הטעון כבר מחזיק את רוב הזיכרון שלו; להרצה נוספת חסר לו רק מעט
WARM_MIN_FREE_GPU_MB = 600
# טעינת הספריות של המנוע (נמדד: כ-40 שניות בהפעלה ראשונה)
WORKER_START_TIMEOUT_SEC = 240
# אחרי כמה זמן בלי עבודה המנוע הטעון נסגר ומחזיר את הזיכרון
WORKER_IDLE_SEC = 300
# "זיהוי מהיר": המנוע עובר על ההקלטה בחלונות של 16 שניות. בברירת המחדל כל
# חלון מתחיל 1.6 שניות אחרי קודמו (צעד 0.1); בצעד 0.2 יש חצי מהחלונות.
# נמדד על שיעור של 14 וחצי דקות, מול תנועת השפתיים של הדובר הראשי:
#   צעד 0.1 — 180 שניות, 84% מהדיבור שלו אצל דובר אחד, 3% טעויות, 5 דוברים
#   צעד 0.2 —  92 שניות, 83%, 2% טעויות, 4 דוברים
# כלומר הדובר הראשי מזוהה באותו דיוק בחצי מהזמן, אבל משתתף שדיבר רק 27
# שניות אוחד עם דובר אחר. לכן זו בחירה של המשתמש, ולא ברירת המחדל.
#
# מדידה שנייה, על ישיבת ועדה בכנסת (50 דקות, 10 דוברים), מול הפרוטוקול הרשמי:
#   צעד 0.1 — 483 שניות, 5,136 מתוך 5,252 מילים אצל הדובר הנכון (97.79%)
#   צעד 0.2 — 246 שניות, 5,136 מתוך 5,252 (97.79%) — זהה, בחצי מהזמן
# בהקלטה נקייה שבה כל משתתף מדבר הרבה אין שום מחיר. המחיר היחיד שנמדד הוא
# הדובר הקטן בשיעור שהוקלט בטלפון — וזה סוג ההקלטות של המשתמש, ולכן ברירת
# המחדל נשארת המדויקת.
FAST_SEGMENTATION_STEP = 0.2


class DiarizenError(RuntimeError):
    """המנוע לא הותקן, נכשל, או החזיר תוצאה שאי אפשר לקרוא."""


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def diarizen_python(root: Path | None = None, env: dict[str, str] | None = None) -> Path | None:
    """הפייתון של הסביבה הנפרדת, או None אם המנוע לא הותקן."""
    env = os.environ if env is None else env
    root = repo_root() if root is None else root
    candidates = []
    if env.get("DIARIZEN_PYTHON"):
        candidates.append(Path(env["DIARIZEN_PYTHON"]))
    candidates.append(root / ".venv-diarizen" / "Scripts" / "python.exe")
    candidates.append(root / ".venv-diarizen" / "bin" / "python")
    return next((c for c in candidates if c.is_file()), None)


def is_available(root: Path | None = None, env: dict[str, str] | None = None) -> bool:
    return diarizen_python(root, env) is not None


def choose_device(free_gpu_mb: float | None, min_free_mb: float = MIN_FREE_GPU_MB) -> str:
    """כרטיס המסך רק אם יש בו מספיק זיכרון פנוי; אחרת המעבד.

    None = אין כרטיס מסך, או שלא הצלחנו למדוד — הולכים על בטוח.
    """
    if free_gpu_mb is None:
        return "cpu"
    return "cuda" if free_gpu_mb >= min_free_mb else "cpu"


def can_run_in_parallel(free_gpu_mb: float | None, worker_on_gpu: bool = False) -> bool:
    """האם יש מקום בכרטיס המסך לזיהוי דוברים במקביל לתמלול.

    מודדים אחרי שמנוע התמלול כבר נטען. אם אין מספיק — מחכים לסוף התמלול,
    מפנים את מנוע התמלול, ורק אז מזהים דוברים (איטי יותר, אבל בטוח).
    """
    if free_gpu_mb is None:
        return False
    needed = WARM_MIN_FREE_GPU_MB + 900 if worker_on_gpu else PARALLEL_MIN_FREE_GPU_MB
    return free_gpu_mb >= needed


def segmentation_step_for(fast: bool) -> float:
    """צעד החלון למנוע: 0 = ברירת המחדל המדויקת של המודל."""
    return FAST_SEGMENTATION_STEP if fast else 0.0


def build_command(python: Path, runner: Path, audio: str, out: str, *, num_speakers: int = 0,
                  batch_size: int = BATCH_SIZE, memory_fraction: float = MEMORY_FRACTION,
                  segmentation_step: float = 0.0) -> list[str]:
    command = [
        str(python), str(runner),
        "--audio", str(audio),
        "--out", str(out),
        "--batch-size", str(int(batch_size)),
        "--memory-fraction", f"{float(memory_fraction):.2f}",
    ]
    if num_speakers and int(num_speakers) > 0:
        command += ["--num-speakers", str(int(num_speakers))]
    if segmentation_step and float(segmentation_step) > 0:
        command += ["--segmentation-step", f"{float(segmentation_step):.2f}"]
    return command


def build_serve_command(python: Path, runner: Path, *, batch_size: int = BATCH_SIZE,
                        memory_fraction: float = MEMORY_FRACTION) -> list[str]:
    """הפקודה שמפעילה את המנוע במצב המתנה (נשאר טעון ומקבל בקשות)."""
    return [
        str(python), "-u", str(runner), "--serve",
        "--batch-size", str(int(batch_size)),
        "--memory-fraction", f"{float(memory_fraction):.2f}",
    ]


def child_env(device: str, base: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ if base is None else base)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONWARNINGS"] = "ignore"
    if device == "cpu":
        env["CUDA_VISIBLE_DEVICES"] = "-1"   # מסתיר את כרטיס המסך מהמנוע
    else:
        env.pop("CUDA_VISIBLE_DEVICES", None)
    return env


def parse_result(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """מוודא שהתוצאה תקינה ומחזיר רשימה ממוינת של {speaker, start, end}."""
    turns = payload.get("turns") if isinstance(payload, dict) else None
    if not isinstance(turns, list):
        raise DiarizenError("תוצאת המנוע אינה מכילה רשימת קטעים")
    clean = []
    for item in turns:
        try:
            start, end = float(item["start"]), float(item["end"])
            speaker = str(item["speaker"])
        except (KeyError, TypeError, ValueError):
            continue
        if end > start >= 0 and speaker:
            clean.append({"speaker": speaker, "start": round(start, 3), "end": round(end, 3)})
    if not clean:
        raise DiarizenError("המנוע לא מצא אף קטע דיבור")
    clean.sort(key=lambda t: (t["start"], t["end"]))
    return clean


def _friendly_failure(text: str) -> str:
    if "out of memory" in (text or "").lower():
        return "אין מספיק זיכרון בכרטיס המסך למנוע הדוברים"
    return (text or "").strip()[:300] or "מנוע הדוברים נכשל"


def error_message(stderr: str, returncode: int) -> str:
    """השורה שהמנוע עצמו כתב על הכישלון, או הסבר כללי."""
    for line in reversed((stderr or "").splitlines()):
        if "DIARIZEN_ERROR" in line:
            return _friendly_failure(line.split("DIARIZEN_ERROR", 1)[1])
    tail = (stderr or "").strip().splitlines()[-1:] or [""]
    return f"מנוע הדוברים נכשל (קוד {returncode}) {tail[0][:200]}".strip()


def to_wav(input_path: str, target: str, run: Callable[..., Any] = subprocess.run) -> str:
    """ממיר כל קובץ קול או וידאו לערוץ אחד ב-16 אלף דגימות לשנייה — מה שהמנוע צורך."""
    result = run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(input_path), "-vn", "-ac", "1", "-ar", "16000",
         "-c:a", "pcm_s16le", str(target)],
        capture_output=True, text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if getattr(result, "returncode", 1) != 0 or not os.path.exists(target):
        raise DiarizenError("לא ניתן להמיר את הקובץ לפורמט שמנוע הדוברים קורא")
    return target


class DiarizenWorker:
    """מנוע דוברים שנשאר טעון בין הקלטות.

    מדבר עם diarizen_runner.py --serve: שורת בקשה נכנסת, שורת תשובה יוצאת.
    בקשה אחת בכל רגע. אם התהליך מת או לא עונה בזמן — זורק DiarizenError,
    והקורא מחליט מה לעשות.
    """

    def __init__(self, command: list[str], env: dict[str, str], device: str, *,
                 popen: Callable[..., Any] = subprocess.Popen, log_path: str | None = None):
        self.command = command
        self.env = env
        self.device = device
        self.load_seconds: float | None = None
        self.failed: str | None = None
        self.last_used = time.time()
        self._popen = popen
        self._log_path = log_path
        self._log_handle = None
        self._process = None
        self._lines: "queue.Queue[str | None]" = queue.Queue()
        self._ready = threading.Event()
        self._lock = threading.Lock()          # בקשה אחת בכל רגע

    def start(self) -> None:
        if self._process is not None:
            return
        stderr: Any = subprocess.DEVNULL
        if self._log_path:
            try:
                os.makedirs(os.path.dirname(self._log_path), exist_ok=True)
                self._log_handle = open(self._log_path, "w", encoding="utf-8", errors="replace")
                stderr = self._log_handle
            except OSError:
                stderr = subprocess.DEVNULL
        self._process = self._popen(
            self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr,
            text=True, encoding="utf-8", errors="replace", bufsize=1, env=self.env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        threading.Thread(target=self._read_loop, args=(self._process,), daemon=True).start()

    def _read_loop(self, process) -> None:
        try:
            for raw in process.stdout:
                line = raw.strip()
                if line.startswith("DIARIZEN_READY"):
                    try:
                        info = json.loads(line.split("DIARIZEN_READY", 1)[1])
                        self.load_seconds = info.get("load_seconds")
                        self.device = info.get("device", self.device)
                    except ValueError:
                        pass
                    self._ready.set()
                elif line.startswith("DIARIZEN_ERROR"):
                    self.failed = _friendly_failure(line.split("DIARIZEN_ERROR", 1)[1])
                    self._ready.set()
                elif line.startswith(("DIARIZEN_DONE", "DIARIZEN_FAIL")):
                    self._lines.put(line)
        except Exception:
            pass
        finally:
            # התהליך נסגר: משחררים את מי שמחכה לו
            self._ready.set()
            self._lines.put(None)

    def alive(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def is_ready(self) -> bool:
        return self.alive() and self._ready.is_set() and self.failed is None

    def busy(self) -> bool:
        return self._lock.locked()

    def wait_ready(self, timeout: float = WORKER_START_TIMEOUT_SEC) -> None:
        if not self._ready.wait(timeout):
            raise DiarizenError("מנוע הדוברים לא סיים להיטען בזמן")
        if self.failed:
            raise DiarizenError(self.failed)
        if not self.alive():
            raise DiarizenError("מנוע הדוברים נסגר בזמן הטעינה")

    def request(self, audio: str, out: str, *, num_speakers: int = 0,
                timeout: float = DEFAULT_TIMEOUT_SEC, segmentation_step: float = 0.0) -> dict[str, Any]:
        with self._lock:
            self.last_used = time.time()
            try:
                self.wait_ready(min(timeout, WORKER_START_TIMEOUT_SEC))
                message = json.dumps({"audio": str(audio), "out": str(out),
                                      "num_speakers": int(num_speakers or 0),
                                      "segmentation_step": float(segmentation_step or 0.0)})
                try:
                    self._process.stdin.write(message + "\n")
                    self._process.stdin.flush()
                except (OSError, ValueError, AttributeError) as error:
                    raise DiarizenError("מנוע הדוברים נסגר") from error
                try:
                    line = self._lines.get(timeout=timeout)
                except queue.Empty as error:
                    self.stop()
                    raise DiarizenError("מנוע הדוברים חרג מהזמן המרבי") from error
                if line is None:
                    raise DiarizenError("מנוע הדוברים נסגר באמצע העבודה")
                if line.startswith("DIARIZEN_FAIL"):
                    raise DiarizenError(_friendly_failure(line.split("DIARIZEN_FAIL", 1)[1]))
                try:
                    with open(out, encoding="utf-8") as handle:
                        return json.load(handle)
                except (OSError, ValueError) as error:
                    raise DiarizenError("מנוע הדוברים לא כתב תוצאה") from error
            finally:
                self.last_used = time.time()

    def stop(self) -> None:
        process, self._process = self._process, None
        if process is not None:
            try:
                if process.poll() is None:
                    try:
                        process.stdin.close()      # סגירת הצינור מסיימת את התוכנית בנימוס
                    except Exception:
                        pass
                    try:
                        process.wait(timeout=3)
                    except Exception:
                        process.kill()
            except Exception:
                pass
        if self._log_handle is not None:
            try:
                self._log_handle.close()
            except Exception:
                pass
            self._log_handle = None


# ── המנוע הטעון היחיד של השרת ──
_worker: DiarizenWorker | None = None
_worker_guard = threading.Lock()
_idle_timer: threading.Timer | None = None


def _schedule_idle_shutdown(idle_sec: float = WORKER_IDLE_SEC) -> None:
    """סוגר את המנוע הטעון אם לא השתמשו בו זמן מה — כדי להחזיר את הזיכרון."""
    global _idle_timer
    if _idle_timer is not None:
        _idle_timer.cancel()

    def _check():
        worker = _worker
        if worker is None:
            return
        if worker.busy() or time.time() - worker.last_used < idle_sec - 1:
            _schedule_idle_shutdown(idle_sec)
            return
        shutdown_worker()

    _idle_timer = threading.Timer(idle_sec, _check)
    _idle_timer.daemon = True
    _idle_timer.start()


def worker_device() -> str | None:
    """על מה רץ המנוע הטעון כרגע ("cuda" / "cpu"), או None אם אין מנוע טעון."""
    worker = _worker
    return worker.device if worker is not None and worker.alive() and worker.failed is None else None


def worker_status() -> dict[str, Any]:
    worker = _worker
    if worker is None or not worker.alive():
        return {"running": False, "ready": False, "device": None, "busy": False}
    return {"running": True, "ready": worker.is_ready(), "device": worker.device,
            "busy": worker.busy(), "load_seconds": worker.load_seconds}


def get_worker(device: str, *, root: Path | None = None,
               popen: Callable[..., Any] = subprocess.Popen) -> DiarizenWorker:
    """מחזיר את המנוע הטעון, ומפעיל אותו אם צריך. אינו מחכה לסוף הטעינה."""
    global _worker
    python = diarizen_python(root)
    if python is None:
        raise DiarizenError("מנוע הדוברים החדש אינו מותקן (scripts/install-diarizen.ps1)")
    with _worker_guard:
        current = _worker
        if current is not None and current.alive() and current.failed is None:
            if current.device == device:
                current.last_used = time.time()
                return current
            if current.busy():
                # מנוע באמצע עבודה על התקן אחר — לא עוצרים אותו
                raise DiarizenError("מנוע הדוברים עסוק בהקלטה אחרת")
        if current is not None:
            current.stop()
        runner = Path(__file__).resolve().parent / "diarizen_runner.py"
        base = repo_root() if root is None else root
        worker = DiarizenWorker(
            build_serve_command(python, runner), child_env(device), device,
            popen=popen, log_path=str(base / "logs" / "diarizen-worker.log"),
        )
        worker.start()
        _worker = worker
    _schedule_idle_shutdown()
    return worker


def warm_up(free_gpu_mb: float | None, *, root: Path | None = None,
            popen: Callable[..., Any] = subprocess.Popen) -> str | None:
    """מתחיל לטעון את המנוע ברקע, כדי שיהיה מוכן כשתגיע הקלטה.

    מחזיר את ההתקן שנבחר, או None אם המנוע אינו מותקן או שלא הצליח לעלות.
    """
    if not is_available(root):
        return None
    current = worker_device()
    if current is not None:
        _schedule_idle_shutdown()
        return current
    device = choose_device(free_gpu_mb)
    try:
        get_worker(device, root=root, popen=popen)
    except (DiarizenError, OSError):
        return None
    return device


def shutdown_worker() -> None:
    global _worker, _idle_timer
    with _worker_guard:
        worker, _worker = _worker, None
        if _idle_timer is not None:
            _idle_timer.cancel()
            _idle_timer = None
    if worker is not None:
        worker.stop()


atexit.register(shutdown_worker)


def pick_device(free_gpu_mb: float | None, use_worker: bool = False) -> str:
    """ההתקן להרצה הבאה. מנוע שכבר טעון על כרטיס המסך צריך רק מעט זיכרון נוסף."""
    if use_worker and worker_device() == "cuda" and free_gpu_mb is not None \
            and free_gpu_mb >= WARM_MIN_FREE_GPU_MB:
        return "cuda"
    return choose_device(free_gpu_mb)


def run_diarizen(
    audio_path: str,
    *,
    num_speakers: int = 0,
    free_gpu_mb: float | None = None,
    timeout: float = DEFAULT_TIMEOUT_SEC,
    root: Path | None = None,
    run: Callable[..., Any] = subprocess.run,
    convert: Callable[..., str] | None = None,
    use_worker: bool = False,
    device: str | None = None,
    popen: Callable[..., Any] = subprocess.Popen,
    fast: bool = False,
) -> dict[str, Any]:
    """מריץ את המנוע ומחזיר {turns, device, seconds, peak_gpu_mb, speakers}.

    use_worker=True — דרך המנוע הטעון (בלי 40 שניות של טעינה בכל הקלטה). אם אי
    אפשר להפעיל מנוע טעון, נופלים להרצה רגילה.
    device — לכפות התקן ("cuda" / "cpu"); בלעדיו נבחר לפי הזיכרון הפנוי.

    זורק DiarizenError אם המנוע לא מותקן או נכשל — הקורא מחליט על מה ליפול.
    """
    python = diarizen_python(root)
    if python is None:
        raise DiarizenError("מנוע הדוברים החדש אינו מותקן (scripts/install-diarizen.ps1)")
    runner = Path(__file__).resolve().parent / "diarizen_runner.py"
    if device is None:
        device = pick_device(free_gpu_mb, use_worker)
    convert = to_wav if convert is None else convert
    step = segmentation_step_for(fast)

    with tempfile.TemporaryDirectory(prefix="diarizen-") as work:
        wav = convert(audio_path, os.path.join(work, "audio.wav"))
        out = os.path.join(work, "result.json")
        payload = None
        worker = None
        if use_worker:
            try:
                worker = get_worker(device, root=root, popen=popen)
            except (DiarizenError, OSError):
                worker = None           # אין מנוע טעון זמין — הרצה רגילה
        if worker is not None:
            try:
                payload = worker.request(wav, out, num_speakers=num_speakers, timeout=timeout,
                                         segmentation_step=step)
            finally:
                _schedule_idle_shutdown()
        else:
            command = build_command(python, runner, wav, out, num_speakers=num_speakers,
                                    segmentation_step=step)
            try:
                result = run(
                    command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=timeout, env=child_env(device),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except subprocess.TimeoutExpired as error:
                raise DiarizenError("מנוע הדוברים חרג מהזמן המרבי") from error
            if getattr(result, "returncode", 1) != 0:
                raise DiarizenError(error_message(getattr(result, "stderr", ""), getattr(result, "returncode", 1)))
            try:
                with open(out, encoding="utf-8") as handle:
                    payload = json.load(handle)
            except (OSError, ValueError) as error:
                raise DiarizenError("מנוע הדוברים לא כתב תוצאה") from error

    turns = parse_result(payload)
    return {
        "turns": turns,
        "device": payload.get("device", device),
        "requested_device": device,
        "seconds": payload.get("seconds"),
        "peak_gpu_mb": payload.get("peak_gpu_mb", 0),
        "speakers": sorted({t["speaker"] for t in turns}),
        "warm": worker is not None,
        "fast": bool(fast),
    }
