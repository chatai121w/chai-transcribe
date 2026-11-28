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
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

# כמה זיכרון פנוי בכרטיס המסך נדרש כדי להריץ עליו (נמדד: שיא של כגיגה אחד)
MIN_FREE_GPU_MB = 1800
# התקרה שמעבר לה ההרצה נכשלת בשגיאה במקום לגלוש לזיכרון המחשב ולתקוע אותו
MEMORY_FRACTION = 0.35
BATCH_SIZE = 2
# זמן מרבי: על המעבד שיעור של שעה לוקח כשעה ורבע
DEFAULT_TIMEOUT_SEC = 3 * 60 * 60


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


def build_command(python: Path, runner: Path, audio: str, out: str, *, num_speakers: int = 0,
                  batch_size: int = BATCH_SIZE, memory_fraction: float = MEMORY_FRACTION) -> list[str]:
    command = [
        str(python), str(runner),
        "--audio", str(audio),
        "--out", str(out),
        "--batch-size", str(int(batch_size)),
        "--memory-fraction", f"{float(memory_fraction):.2f}",
    ]
    if num_speakers and int(num_speakers) > 0:
        command += ["--num-speakers", str(int(num_speakers))]
    return command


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


def error_message(stderr: str, returncode: int) -> str:
    """השורה שהמנוע עצמו כתב על הכישלון, או הסבר כללי."""
    for line in reversed((stderr or "").splitlines()):
        if "DIARIZEN_ERROR" in line:
            text = line.split("DIARIZEN_ERROR", 1)[1].strip()
            if "out of memory" in text.lower():
                return "אין מספיק זיכרון בכרטיס המסך למנוע הדוברים"
            return text[:300]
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


def run_diarizen(
    audio_path: str,
    *,
    num_speakers: int = 0,
    free_gpu_mb: float | None = None,
    timeout: float = DEFAULT_TIMEOUT_SEC,
    root: Path | None = None,
    run: Callable[..., Any] = subprocess.run,
    convert: Callable[..., str] | None = None,
) -> dict[str, Any]:
    """מריץ את המנוע ומחזיר {turns, device, seconds, peak_gpu_mb, speakers}.

    זורק DiarizenError אם המנוע לא מותקן או נכשל — הקורא מחליט על מה ליפול.
    """
    python = diarizen_python(root)
    if python is None:
        raise DiarizenError("מנוע הדוברים החדש אינו מותקן (scripts/install-diarizen.ps1)")
    runner = Path(__file__).resolve().parent / "diarizen_runner.py"
    device = choose_device(free_gpu_mb)
    convert = to_wav if convert is None else convert

    with tempfile.TemporaryDirectory(prefix="diarizen-") as work:
        wav = convert(audio_path, os.path.join(work, "audio.wav"))
        out = os.path.join(work, "result.json")
        command = build_command(python, runner, wav, out, num_speakers=num_speakers)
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
    }
