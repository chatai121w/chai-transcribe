# -*- coding: utf-8 -*-
"""תיקון טקסט בעזרת מודל שפה של קלוד — הליבה שנמדדה, ונתיב בשרת המקומי.

למה זה כאן ולא בענן של האתר: נתיב הענן יודע לדבר רק עם גוגל. כשמבקשים ממנו
מודל אחר, מסד הנתונים מחליף אותו בשקט במודל של גוגל — כלומר מי שבחר "קלוד"
קיבל מודל אחר בלי לדעת. לכן מודלי קלוד עוברים דרך השרת המקומי, עם המפתח
ששמור במחשב (‎.env.anthropic.local‎) ואינו עולה לשום ענן.

זו אותה ליבה שכלי המדידה scripts/llm_correct_benchmark.py משתמש בה, ולכן מה
שנמדד הוא מה שרץ. על 11 שיעורי המבחן (50,169 מילים) שיעור השגיאה ירד מ-19.82%
ל-7.54% במודל היקר, ול-10.15% במודל החזק.

שלושה דברים נקבעו אחרי מדידה, ואין לשנות אותם בלי למדוד שוב:
  1. החשיבה הפנימית מכובה או במאמץ נמוך (ראה THINKING_SHAPES_LIST).
  2. תמלול ארוך נחתך לקטעים של כ-700 מילים, תמיד בגבול משפט.
  3. תשובה שנקטעה בגלל תקרת האורך אינה נכנסת לתוצאה — הקטע חוזר כמקור.

הנתיב מוציא כסף מחשבון המשתמש, ולכן הוא פתוח רק לבקשות מהמחשב הזה עצמו.
"""
from __future__ import annotations

import concurrent.futures
import io
import json
import os
import threading
import time
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from second_witness import clean_answer, parallel_parts, with_witness, with_witnesses  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY_FILE = os.path.join(ROOT, ".env.anthropic.local")

# מחיר לכל מיליון יחידות טקסט, בדולר: (נכנס, יוצא). מתוך מחירון הממשק.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-fable-5-2": (8.00, 40.00),
}

SENTENCE_END = re.compile(r"(?<=[.!?])\s+")

# איך מבקשים ממודל לא לחשוב. כל דור של מודלים מצפה לצורה אחרת, והשרת אומר
# במפורש איזו — לכן מנסים לפי הסדר עד שאחת מתקבלת, וזוכרים מה עבד לכל מודל.
# זה חשוב בכסף: כשהחשיבה דלוקה, המודל הבינוני ייצר 8,000 יחידות חשיבה על
# קטע של 672 מילים והחזיר אפס טקסט. אחרי הכיבוי — 246 מילים תוקנו, במחצית המחיר.
THINKING_SHAPES_LIST = [
    {"thinking": {"type": "between_tools"}},                                    # דור חדש
    {"thinking": {"type": "adaptive"}, "output_config": {"effort": "low"}},     # חזק: רק מאמץ נמוך
    {"thinking": {"type": "disabled"}},                                         # דור ישן
]
THINKING_SHAPES: dict[str, int] = {}

CHUNK_WORDS = 700          # גודל הקטע שנמדד
CHUNK_MAX_TOKENS = 8000    # תקרת התשובה לקטע, כפי שנמדד
WHOLE_MAX_TOKENS = 16000   # תקרה לבקשה אחת שאינה נחתכת (סיכום, ניסוח)
WITNESS_MAX_TOKENS = 16000 # תקרת התשובה לקטע כשמצורף תמלול שני, כפי שנמדד (שיא 01.12.2026)
MAX_TEXT_CHARS = 400_000   # הגנה מפני בקשה ענקית בטעות


class MissingKey(RuntimeError):
    """אין מפתח גישה במחשב."""


def api_key() -> str:
    """המפתח מהקובץ המקומי המוסתר, או ממשתנה הסביבה. לא מוצג ולא נרשם בשום מקום."""
    if os.path.exists(KEY_FILE):
        for line in io.open(KEY_FILE, encoding="utf-8-sig"):
            name, _, value = line.partition("=")
            if name.strip() == "ANTHROPIC_API_KEY" and value.strip():
                return value.strip()
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise MissingKey("אין מפתח גישה לקלוד במחשב. הרץ:  & .\\scripts\\set_anthropic_key.ps1")
    return key


def make_client(key: str):
    """יוצר את הלקוח של ממשק קלוד. מופרד כדי שבדיקות יוכלו להחליף אותו."""
    import anthropic
    # עוד ניסיונות חוזרים מברירת המחדל (2): ב-03.12.2026 נפילת חיבור רגעית הפילה תיקון שלם.
    return anthropic.Anthropic(api_key=key, max_retries=5)


# תקלות רגעיות בדרך לקלוד (חיבור, עומס, תקלה בצד שלהם) — כדאי לנסות שוב.
# תקלה אחרת (מפתח שגוי, בקשה פגומה, אין יתרה) עולה מיד: ניסיון חוזר לא ישנה אותה.
TRANSIENT_ERRORS = {"APIConnectionError", "APITimeoutError", "InternalServerError", "RateLimitError",
                    "OverloadedError", "ServiceUnavailableError"}
CHUNK_ATTEMPTS = 3          # כמה פעמים שולחים קטע שנפל באמצע בגלל תקלה רגעית
RETRY_WAIT_SECONDS = 20     # המתנה לפני ניסיון חוזר (גדלה בכל ניסיון)
POLL_MISSES = 20            # כמה בדיקות מצב רצופות מותר שייכשלו בהמתנה לעיבוד הלא דחוף (כ-10 דקות)


def is_transient(error: BaseException) -> bool:
    if any(cls.__name__ in TRANSIENT_ERRORS for cls in type(error).__mro__):
        return True
    status = getattr(error, "status_code", None)
    return isinstance(status, int) and (status >= 500 or status == 429)


def split_into_chunks(text: str, target_words: int) -> list[str]:
    """חותך את התמלול לקטעים בגבול משפט, בגודל מבוקש בערך.

    חיתוך באמצע משפט היה גורם למודל להשלים או לקצץ בקצוות, וכל תוספת או השמטה
    נספרת כשגיאה. לכן החיתוך תמיד אחרי נקודה, סימן שאלה או קריאה.
    """
    sentences: list[str] = []
    for part in SENTENCE_END.split(text.strip()):
        if not part.strip():
            continue
        # הגנה: שיעור בלי פיסוק היה נשאר קטע אחד ענק, התשובה הייתה נחתכת באמצע,
        # ומאות מילים היו נספרות כהשמטות. משפט שחורג פי שניים נחתך לפי מילים.
        words = part.split()
        if len(words) > target_words * 2:
            for start in range(0, len(words), target_words):
                sentences.append(" ".join(words[start:start + target_words]))
        else:
            sentences.append(part)

    chunks: list[str] = []
    current: list[str] = []
    count = 0
    for sentence in sentences:
        words = len(sentence.split())
        if current and count + words > target_words:
            chunks.append(" ".join(current))
            current, count = [], 0
        current.append(sentence)
        count += words
    if current:
        chunks.append(" ".join(current))
    return chunks or [text]


def correct_chunk(client, model: str, system: str, chunk: str, max_tokens: int,
                  sleep=time.sleep, meter=None) -> tuple[str, int, int, bool]:
    """כמו _correct_chunk_once, ועם ניסיון חוזר כשהחיבור נפל באמצע (03.12.2026): הזרימה של
    קטע ארוך נמשכת דקות, ונפילה רגעית בתוכה לא נוסתה שוב בכלל — והפילה את כל התיקון.
    meter: מונה צריכה (UsageMeter) שסופר גם את הזיכרון ואת העלות בדולר. לא משנה את הטקסט."""
    for attempt in range(CHUNK_ATTEMPTS):
        try:
            extra = {"meter": meter} if meter is not None else {}
            return _correct_chunk_once(client, model, system, chunk, max_tokens, **extra)
        except Exception as error:
            if not is_transient(error) or attempt == CHUNK_ATTEMPTS - 1:
                raise
            sleep(RETRY_WAIT_SECONDS * (attempt + 1))
    raise RuntimeError("לא התקבלה תשובה")


def system_block(system: str, ttl: str | None = None) -> list[dict]:
    """ההנחיה כחלק אחד שנשמר בזיכרון השרת של קלוד (08.12.2026).

    ההנחיה זהה בכל הקטעים של אותו שיעור, ולכן רק הקטע הראשון משלם עליה מחיר מלא (ועוד רבע);
    השאר קוראים אותה מהזיכרון ב-5% מהמחיר באופוס ובסונט. ttl=None — זיכרון לחמש דקות
    (התיקון המיידי, שבו הקטעים נשלחים בבת אחת); "1h" — לשעה (העיבוד הלא דחוף, שבו קטעים
    מאותו שיעור עלולים להיות מעובדים בהפרש של יותר מחמש דקות).
    """
    marker = {"type": "ephemeral"}
    if ttl and ttl != "5m":
        marker["ttl"] = ttl
    return [{"type": "text", "text": system, "cache_control": marker}]


def _correct_chunk_once(client, model: str, system: str, chunk: str, max_tokens: int,
                        meter=None) -> tuple[str, int, int, bool]:
    """שולח קטע אחד ומחזיר (הטקסט, יחידות נכנסות, יחידות יוצאות, האם נקטע).

    התשובה מתקבלת בזרימה, כי קטע ארוך עלול לחרוג מזמן ההמתנה של בקשה רגילה.
    ההנחיה נשמרת בזיכרון השרת של הממשק: היא זהה בכל הקטעים, ושמירה בזיכרון
    מוזילה את הקריאות החוזרות בכ-90 אחוז.

    אם התשובה נקטעה בגלל תקרת האורך — מוחזר הקטע המקורי, עם סימון. תשובה חסרה
    הייתה נספרת כמאות השמטות ונראית כאילו התיקון הרע.
    """
    pieces: list[str] = []
    cached_system = system_block(system)
    final = None
    for index in range(THINKING_SHAPES.get(model, 0), len(THINKING_SHAPES_LIST)):
        shape = THINKING_SHAPES_LIST[index]
        try:
            with client.messages.stream(model=model, max_tokens=max_tokens, system=cached_system,
                                        messages=[{"role": "user", "content": chunk}], **shape) as stream:
                for text in stream.text_stream:
                    pieces.append(text)
                final = stream.get_final_message()
            THINKING_SHAPES[model] = index          # נזכר מה עבד, כדי לא לנסות שוב לשווא
            break
        except Exception as error:
            if "thinking" not in str(error) or index == len(THINKING_SHAPES_LIST) - 1:
                raise
            pieces.clear()
    if final is None:
        raise RuntimeError("לא התקבלה תשובה")
    usage = final.usage
    if meter is not None:
        meter.add(model, usage)
    if getattr(final, "stop_reason", None) == "max_tokens":
        return chunk, usage.input_tokens, usage.output_tokens, True
    return "".join(pieces).strip(), usage.input_tokens, usage.output_tokens, False


RETRY_CUT_MAX_TOKENS = 32000   # תקרה לניסיון השני של קטע שנקטע (06.12.2026)


def retry_cut(client, model: str, system: str, message: str, max_tokens: int,
              meter=None) -> tuple[str, int, int, bool]:
    """קטע שנקטע בתקרת האורך נשלח שוב פעם אחת, במסלול הרגיל ועם תקרה כפולה (06.12.2026).

    בלי זה קטע שנקטע נשאר בלי תיקון בשקט: בשיעור אשכנזי אחד זה קרה פעמיים ביום אחד, ועלה
    כ-200 מילים נכונות (נראה כמו נסיגה של חצי נקודה ב-11 השיעורים). מחזיר כמו correct_chunk.
    """
    return correct_chunk(client, model, system, message, max(max_tokens * 2, RETRY_CUT_MAX_TOKENS), meter=meter)


def witness_messages(chunks: list[str], second_text: str, third_text: str = "") -> list[str]:
    """ההודעות למתקן: כל קטע, ולצידו הקטעים המקבילים מתמלולים של מנועים אחרים. בלי עדים — הקטעים עצמם.

    עד שלישי נוסף ב-03.12.2026: עם שלושה תמלולים התיקון עלה ל-93.87% (מ-93.62% עם שניים),
    ועל שיעורים שהמתקן לא ראה עלה ב-17 שיעורים וירד ב-6.
    """
    if not (second_text or "").strip():
        return list(chunks)
    seconds = parallel_parts(chunks, second_text)
    if not (third_text or "").strip():
        return [with_witness(chunk, part) for chunk, part in zip(chunks, seconds)]
    thirds = parallel_parts(chunks, third_text)
    return [with_witnesses(chunk, s, t) for chunk, s, t in zip(chunks, seconds, thirds)]


def correct_text(client, model: str, system: str, text: str, target_words: int = CHUNK_WORDS,
                 workers: int = 4, max_tokens: int = CHUNK_MAX_TOKENS, second_text: str = "",
                 third_text: str = "", meter=None) -> dict:
    """מתקן תמלול שלם, קטע אחר קטע. מחזיר את הטקסט, הצריכה, ומספר הקטעים שנקטעו.

    second_text: תמלול של אותה הקלטה ממנוע אחר. כשהוא ניתן, כל קטע נשלח יחד עם הקטע
    המקביל לו, והמתקן נעזר בו כעד נוסף. התוצאה היא תמיד התמלול הראשי המתוקן בלבד.
    """
    meter = meter if meter is not None else UsageMeter()
    chunks = split_into_chunks(text, target_words)
    messages = witness_messages(chunks, second_text, third_text)
    with_second = bool((second_text or "").strip())
    results: list[str] = [""] * len(chunks)
    went_in = came_out = truncated = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        jobs = {pool.submit(correct_chunk, client, model, system, message, max_tokens, meter=meter): index
                for index, message in enumerate(messages)}
        for job in concurrent.futures.as_completed(jobs):
            index = jobs[job]
            fixed, tokens_in, tokens_out, cut = job.result()
            if cut:
                try:
                    fixed, more_in, more_out, cut = retry_cut(client, model, system, messages[index], max_tokens,
                                                              meter=meter)
                    tokens_in += more_in
                    tokens_out += more_out
                except Exception:         # ניסיון חוזר שנכשל לא מפיל את כל התיקון; הקטע נשאר כמו שהיה
                    fixed, cut = chunks[index], True
            if with_second:
                # קטע שנקטע חוזר כמו שנשלח, כלומר עם שני התמלולים: מחזירים את הראשי לבדו.
                # תשובה שכוללת את התמלול השני נפסלת, וסימוני הקטעים מוסרים.
                results[index] = chunks[index] if cut else clean_answer(fixed, chunks[index])
            else:
                results[index] = fixed or chunks[index]
            went_in += tokens_in
            came_out += tokens_out
            truncated += bool(cut)
    return {"text": " ".join(part for part in results if part), "tokens_in": went_in,
            "tokens_out": came_out, "chunks": len(chunks), "truncated": truncated,
            "cache_read": meter.cache_read, "cache_write": meter.cache_write, "dollars": meter.dollars}


BATCH_DISCOUNT = 0.5       # עיבוד לא דחוף עולה חצי, לפי המחירון הרשמי
JOBS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "claude_jobs")


def correct_text_batch(client, model: str, system: str, text: str, max_tokens: int = CHUNK_MAX_TOKENS,
                       second_text: str = "", third_text: str = "", batch=None,
                       on_batch_created=None, resume_batch_id: str | None = None) -> dict:
    """כמו correct_text, בעיבוד לא דחוף ובחצי מחיר (03.12.2026). אותם קטעים, אותם עדים,
    אותה בדיקה של כל תשובה; ההבדל היחיד הוא שהתשובה מגיעה אחרי דקות עד שעה."""
    batch = batch or correct_in_batch
    chunks = split_into_chunks(text, CHUNK_WORDS)
    messages = witness_messages(chunks, second_text, third_text)
    with_second = bool((second_text or "").strip())
    jobs = [(f"part-{index}", system, message) for index, message in enumerate(messages)]
    done: dict[str, dict] = {}
    if model not in THINKING_SHAPES and jobs:
        # הקטע הראשון בדרך הרגילה: כך השרת לומד איזו צורת חשיבה המודל מקבל, והקטעים שבעיבוד
        # הלא דחוף נשלחים בצורה הנכונה. בלי זה הם נדחו כולם, והמקור חזר בשקט (נמצא ב-03.12.2026).
        key, _system, message = jobs.pop(0)
        first = UsageMeter()
        fixed, tokens_in, tokens_out, cut = correct_chunk(client, model, system, message, max_tokens, meter=first)
        done[key] = {"text": fixed or message, "tokens_in": tokens_in, "tokens_out": tokens_out,
                     "truncated": cut, "dollars": first.dollars,
                     "cache_read": first.cache_read, "cache_write": first.cache_write}
    if jobs:
        extra = {}
        if on_batch_created:
            extra["on_created"] = on_batch_created
        if resume_batch_id:
            extra["resume_id"] = resume_batch_id
        done.update(batch(client, model, jobs, max_tokens, **extra))
    failed = [part.get("failed") for part in done.values() if part.get("failed")]
    if failed and len(failed) == len(done):
        raise RuntimeError(f"כל הקטעים נדחו בעיבוד הלא דחוף ({failed[0]})")
    for index, message in enumerate(messages):
        part = done[f"part-{index}"]
        if part.get("truncated") and not part.get("failed"):
            again = UsageMeter()
            try:
                fixed, more_in, more_out, cut = retry_cut(client, model, system, message, max_tokens, meter=again)
            except Exception:             # ניסיון חוזר שנכשל לא מפיל את כל העיבוד שכבר שולם
                continue
            part.update(text=fixed, truncated=cut, tokens_in=part.get("tokens_in", 0) + more_in,
                        tokens_out=part.get("tokens_out", 0) + more_out,
                        dollars=part.get("dollars", 0.0) + again.dollars,
                        cache_read=part.get("cache_read", 0) + again.cache_read,
                        cache_write=part.get("cache_write", 0) + again.cache_write)
    results, went_in, came_out, truncated, dollars = [], 0, 0, 0, 0.0
    cache_read = cache_write = 0
    for index, chunk in enumerate(chunks):
        part = done[f"part-{index}"]
        cut = bool(part.get("truncated"))
        if with_second:
            results.append(chunk if cut else clean_answer(part["text"], chunk))
        else:
            results.append(part["text"] or chunk)
        went_in += part.get("tokens_in", 0)
        came_out += part.get("tokens_out", 0)
        truncated += cut
        dollars += part.get("dollars", 0.0)
        cache_read += part.get("cache_read", 0)
        cache_write += part.get("cache_write", 0)
    return {"text": " ".join(item for item in results if item), "tokens_in": went_in, "tokens_out": came_out,
            "chunks": len(chunks), "truncated": truncated, "dollars": dollars,
            "cache_read": cache_read, "cache_write": cache_write}


# מחיר קריאה מהזיכרון, כחלק ממחיר הקלט. שונה לכל מודל (מחירון הממשק, נבדק 08.12.2026):
# אופוס 5.5 וסונט 5.5 — 5%, פייבל 5.2 — 2.5%, וכל השאר (כולל הייקו 5.5) — 10%.
# עד 08.12.2026 חושב 10% לכולם, וזה הכפיל את מחיר הקריאות של אופוס וסונט.
CACHE_READ_SHARE = {
    "claude-sonnet-5-5": 0.05,
    "claude-opus-5-5": 0.05,
    "claude-fable-5-2": 0.025,
}
CACHE_READ_SHARE_DEFAULT = 0.1
CACHE_WRITE_SHARE = 1.25     # כתיבה לזיכרון לחמש דקות
CACHE_WRITE_SHARE_1H = 2.0   # כתיבה לזיכרון לשעה (מחירון הממשק)
BATCH_CACHE_TTL = "1h"       # בעיבוד הלא דחוף הקטעים מעובדים לאורך עד שעה, ולכן זיכרון לשעה
CACHE_MIN_TOKENS = 512       # הנחיה קצרה מזה אינה נשמרת בזיכרון כלל (מודלי 5.5 ו-5.2)


def _cache_writes(usage, ttl: str | None = None) -> tuple[int, int]:
    """כמה יחידות נכתבו לזיכרון לחמש דקות ולשעה. הממשק מפרט את זה בשדה cache_creation;
    כשהפירוט חסר — לפי הזמן שביקשנו."""
    written = getattr(usage, "cache_creation_input_tokens", 0) or 0
    detail = getattr(usage, "cache_creation", None)
    if detail is not None:
        five = getattr(detail, "ephemeral_5m_input_tokens", 0) or 0
        hour = getattr(detail, "ephemeral_1h_input_tokens", 0) or 0
        if five or hour:
            return five, hour
    return (0, written) if ttl == "1h" else (written, 0)


def usage_dollars(model: str, usage, discount: float = 1.0, ttl: str | None = None) -> float:
    """העלות של תשובה אחת, כולל ההנחיה שנשמרה בזיכרון השרת (כתיבה 125% לחמש דקות או 200%
    לשעה, קריאה לפי המודל)."""
    price_in, price_out = PRICES.get(model, (0.0, 0.0))
    five, hour = _cache_writes(usage, ttl)
    read = getattr(usage, "cache_read_input_tokens", 0) or 0
    read_share = CACHE_READ_SHARE.get(model, CACHE_READ_SHARE_DEFAULT)
    went_in = ((usage.input_tokens or 0) + five * CACHE_WRITE_SHARE + hour * CACHE_WRITE_SHARE_1H
               + read * read_share)
    return (went_in * price_in + (usage.output_tokens or 0) * price_out) / 1_000_000 * discount


class UsageMeter:
    """סוכם את הצריכה של כמה תשובות: יחידות רגילות, קריאה מהזיכרון, כתיבה לזיכרון, ודולרים.
    בטוח לשימוש מכמה תהליכונים במקביל (הקטעים נשלחים ארבעה בבת אחת)."""

    def __init__(self):
        self._lock = threading.Lock()
        self.tokens_in = self.tokens_out = self.cache_read = self.cache_write = 0
        self.dollars = 0.0

    def add(self, model: str, usage, discount: float = 1.0, ttl: str | None = None) -> None:
        five, hour = _cache_writes(usage, ttl)
        with self._lock:
            self.tokens_in += usage.input_tokens or 0
            self.tokens_out += usage.output_tokens or 0
            self.cache_read += getattr(usage, "cache_read_input_tokens", 0) or 0
            self.cache_write += five + hour
            self.dollars += usage_dollars(model, usage, discount, ttl)


def _rough_tokens(text: str) -> int:
    """הערכה גסה כשאין אפשרות לספור אצל קלוד: יחידה לכל שתי אותיות (מעט יותר מהאמת בעברית,
    כדי שהתקרה תיבדק בזהירות)."""
    return max(1, len(text or "") // 2)


OUTPUT_GUESS_FACTOR = 1.1    # התשובה המתוקנת באורך התמלול הראשי בערך, ועוד מעט


def estimate_cost(client, model: str, system: str, messages: list[str], witnesses: int = 0,
                  discount: float = 1.0, ttl: str | None = None) -> dict:
    """העלות הצפויה לפני שליחה, לפי ספירת יחידות אצל קלוד (ספירה אינה עולה כסף).

    שתי ספירות בלבד: ההנחיה עם כל הקטעים יחד, וההנחיה לבדה. כך יודעים כמה עולה ההנחיה
    (נכתבת לזיכרון פעם אחת ונקראת בשאר הקטעים) וכמה עולים הקטעים עצמם. התשובה מוערכת
    כאורך התמלול הראשי בקטעים (בלי העדים). כשהספירה נכשלת — הערכה גסה לפי אורך הטקסט.
    """
    counted = True
    try:
        counter = client.messages.count_tokens
        joined = "\n\n".join(messages)
        total = int(counter(model=model, system=system,
                            messages=[{"role": "user", "content": joined}]).input_tokens)
        base = int(counter(model=model, system=system,
                           messages=[{"role": "user", "content": "."}]).input_tokens)
    except Exception:
        counted = False
        base = _rough_tokens(system)
        total = base + sum(_rough_tokens(message) for message in messages)
    count = max(1, len(messages))
    system_tokens = max(0, base)
    body = max(0, total - base)
    out_guess = int(body / (1 + max(0, witnesses)) * OUTPUT_GUESS_FACTOR)
    if system_tokens >= CACHE_MIN_TOKENS:
        written, read, plain = system_tokens, system_tokens * (count - 1), body
    else:
        written, read, plain = 0, 0, body + system_tokens * count
    price_in, price_out = PRICES.get(model, (0.0, 0.0))
    write_share = CACHE_WRITE_SHARE_1H if ttl == "1h" else CACHE_WRITE_SHARE
    read_share = CACHE_READ_SHARE.get(model, CACHE_READ_SHARE_DEFAULT)
    dollars = ((plain + written * write_share + read * read_share) * price_in
               + out_guess * price_out) / 1_000_000 * discount
    without_cache = ((body + system_tokens * count) * price_in + out_guess * price_out) / 1_000_000 * discount
    return {"dollars": round(dollars, 4), "without_cache_dollars": round(without_cache, 4),
            "tokens_in": body + system_tokens * count, "system_tokens": system_tokens,
            "tokens_out_guess": out_guess, "requests": count, "counted": counted}


DEFAULT_MAX_DOLLARS = 5.0    # תקרה לבקשת תיקון אחת; משנים במשתנה הסביבה CLAUDE_EDIT_MAX_DOLLARS


def max_dollars(requested=None) -> float:
    """התקרה לבקשה אחת: מהסביבה (או 5 דולר). האתר יכול רק להוריד אותה, לא להעלות."""
    try:
        cap = float(os.environ.get("CLAUDE_EDIT_MAX_DOLLARS", "") or DEFAULT_MAX_DOLLARS)
    except ValueError:
        cap = DEFAULT_MAX_DOLLARS
    try:
        asked = float(requested) if requested is not None else None
    except (TypeError, ValueError):
        asked = None
    if asked is not None and asked > 0:
        cap = min(cap, asked)
    return cap


def correct_in_batch(client, model: str, jobs: list[tuple[str, str, str]], max_tokens: int = CHUNK_MAX_TOKENS,
                     sleep=time.sleep, poll_seconds: float = 30, say=None,
                     on_created=None, resume_id: str | None = None,
                     cache_ttl: str | None = BATCH_CACHE_TTL) -> dict[str, dict]:
    """מתקן הרבה קטעים בעיבוד לא דחוף, בחצי מחיר. jobs: (מזהה, הנחיה, קטע).

    אותו מודל, אותה הנחיה ואותן הגדרות כמו בתיקון המיידי; ההבדל היחיד הוא שהתשובות
    מגיעות אחרי דקות עד שעה, ולכן זה מתאים למדידות ולשיעורים שאינם דחופים. קטע
    שנכשל או שנקטע בתקרת האורך חוזר כמו שהיה, עם סימון — כמו בתיקון המיידי.
    מחזיר: מזהה ← {text, tokens_in, tokens_out, truncated, dollars}.
    """
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request

    shape = THINKING_SHAPES_LIST[THINKING_SHAPES.get(model, 0)]
    requests_list = [
        Request(custom_id=key, params=MessageCreateParamsNonStreaming(
            model=model, max_tokens=max_tokens,
            system=system_block(system, cache_ttl),
            messages=[{"role": "user", "content": chunk}], **shape))
        for key, system, chunk in jobs
    ]
    if resume_id:
        # המשך עבודה שכבר נשלחה ושולמה, אחרי שהשרת הופעל מחדש באמצע ההמתנה (מפת הכשלים, ממצא 15)
        batch = client.messages.batches.retrieve(resume_id)
    else:
        batch = client.messages.batches.create(requests=requests_list)
        if on_created:
            on_created(batch.id)
    # ההמתנה נמשכת דקות עד שעה. בדיקת מצב אחת שנכשלה בגלל תקלה רגעית לא מפילה את העבודה —
    # העיבוד אצל קלוד ממשיך (ומשולם) גם כשהחיבור שלנו נפל לרגע.
    misses = 0
    while True:
        try:
            batch = client.messages.batches.retrieve(batch.id)
            misses = 0
        except Exception as error:
            misses += 1
            if not is_transient(error) or misses > POLL_MISSES:
                raise
            sleep(poll_seconds)
            continue
        if batch.processing_status == "ended":
            break
        if say:
            say(f"ממתין לעיבוד: {batch.request_counts.processing} קטעים עוד בעבודה")
        sleep(poll_seconds)

    original = {key: chunk for key, _, chunk in jobs}
    results: dict[str, dict] = {}
    for attempt in range(CHUNK_ATTEMPTS):
        try:
            items = list(client.messages.batches.results(batch.id))
            break
        except Exception as error:
            if not is_transient(error) or attempt == CHUNK_ATTEMPTS - 1:
                raise
            sleep(poll_seconds)
    for item in items:
        key = item.custom_id
        if item.result.type != "succeeded":
            results[key] = {"text": original[key], "tokens_in": 0, "tokens_out": 0, "truncated": True,
                            "dollars": 0.0, "failed": item.result.type}
            continue
        message = item.result.message
        text = "".join(block.text for block in message.content if block.type == "text").strip()
        cut = getattr(message, "stop_reason", None) == "max_tokens"
        usage = message.usage
        results[key] = {"text": original[key] if cut or not text else text,
                        "tokens_in": usage.input_tokens, "tokens_out": usage.output_tokens,
                        "truncated": cut, "dollars": usage_dollars(model, usage, BATCH_DISCOUNT, cache_ttl),
                        "cache_read": getattr(usage, "cache_read_input_tokens", 0) or 0,
                        "cache_write": sum(_cache_writes(usage, cache_ttl))}
    for key in original:                       # קטע שלא חזר כלל נשאר כמו שהיה
        results.setdefault(key, {"text": original[key], "tokens_in": 0, "tokens_out": 0, "truncated": True,
                                 "dollars": 0.0, "failed": "missing"})
    return results


def usage_meta(result: dict) -> dict:
    """הצריכה לתשובה לאתר ולספר החשבונות של מעבדת ההנחיות: רגיל, יוצא, קריאה וכתיבה לזיכרון."""
    return {"in": result.get("tokens_in", 0), "out": result.get("tokens_out", 0),
            "cache_read": result.get("cache_read", 0), "cache_write": result.get("cache_write", 0)}


def cost_in_dollars(model: str, went_in: int, came_out: int) -> float:
    price_in, price_out = PRICES.get(model, (0.0, 0.0))
    return went_in / 1_000_000 * price_in + came_out / 1_000_000 * price_out


# ── הנתיב בשרת ────────────────────────────────────────────────────────

LOOPBACK = ("127.0.0.1", "::1")
LOCAL_NAMES = ("localhost", "127.0.0.1", "::1")
# X-Chai-Remote-Addr: שרת האתר (שער 8080) מסמן כך פנייה שהגיעה ממכשיר אחר ברשת (04.12.2026)
FORWARDED_HEADERS = ("X-Forwarded-For", "Cf-Connecting-Ip", "Cf-Ray", "X-Real-Ip", "Forwarded", "X-Chai-Remote-Addr")


def _host_name(value: str) -> str:
    """שם המחשב מתוך כתובת או כותרת, בלי שיטה, בלי יציאה ובלי סוגריים."""
    name = (value or "").strip().lower()
    if "://" in name:
        name = name.split("://", 1)[1]
    name = name.split("/", 1)[0]
    if name.startswith("["):                       # כתובת מהדור החדש: [::1]:3000
        return name[1:].split("]", 1)[0]
    return name.rsplit(":", 1)[0] if name.count(":") == 1 else name


def extra_allowed_origins() -> tuple[str, ...]:
    """אתרים נוספים שהמשתמש אישר במפורש, מופרדים בפסיק, במשתנה הסביבה."""
    raw = os.environ.get("CLAUDE_EDIT_ALLOWED_ORIGINS", "")
    return tuple(item.strip().lower().rstrip("/") for item in raw.split(",") if item.strip())


def comes_from_this_computer(remote_addr: str | None, headers) -> bool:
    """האם הבקשה באה מהאתר כשהוא פתוח על המחשב הזה עצמו.

    הנתיב מוציא כסף, ולכן ארבע בדיקות — כל אחת סוגרת פרצה אחרת:

    1. הכתובת מקומית. מחשב אחר ברשת נדחה.
    2. אין כותרת העברה. כשהשרת נחשף דרך מנהרה לאינטרנט, תוכנת המנהרה רצה על
       המחשב, וכל בקשה מהעולם נראית מקומית. מנהרות מוסיפות כותרות כאלה.
    3. הבקשה פנתה לשם מקומי. שרת ההגשה מוחק חלק מכותרות ההעברה לפני שהקוד
       רואה אותן (כך התגלה בבדיקה מול השרת האמיתי), אבל בקשה דרך מנהרה פונה
       לשם הציבורי של המנהרה, ולא ל-localhost.
    4. הדף שממנו נשלחה הבקשה מקומי. השרת מרשה לדפים מכמה אתרים ציבוריים לפנות
       אליו לצורך תמלול; בלי הבדיקה הזאת, דף זר שפתוח בדפדפן של המשתמש היה יכול
       לפנות לכאן ולהוציא את כספו. בקשה בלי דף מקור (כלי שורת פקודה) מותרת.
    """
    if remote_addr not in LOOPBACK:
        return False
    if any(headers.get(name) for name in FORWARDED_HEADERS):
        return False
    if _host_name(headers.get("Host", "")) not in LOCAL_NAMES:
        return False
    origin = (headers.get("Origin") or "").strip().lower().rstrip("/")
    if origin and origin != "null":
        return _host_name(origin) in LOCAL_NAMES or origin in extra_allowed_origins()
    return origin != "null"


def register_text_correction_routes(app, key_is_enforced=lambda: False) -> None:
    """מוסיף לשרת את הנתיב ‎/claude-edit‎.

    key_is_enforced: מחזיר אמת כשהשרת כולו דורש מפתח שרת, והבקשה כבר עברה את
    הבדיקה הזאת. רק אז מותרת גם בקשה שלא מהמחשב הזה.
    """
    import threading
    import uuid
    from flask import jsonify, request

    clients: dict[str, object] = {}
    # העבודות שרצות בתהליך הזה. עבודה שהקובץ שלה אומר "רצה" אבל אינה כאן — נקטעה בהפעלה מחדש
    # של השרת, ולא תסתיים לעולם; בלי זה האתר היה מחכה לה שלוש שעות לשווא (נמצא ב-03.12.2026).
    active_jobs: set[str] = set()

    def save_job(job_id: str, state: dict) -> None:
        os.makedirs(JOBS_DIR, exist_ok=True)
        path = os.path.join(JOBS_DIR, job_id + ".json")
        # כתיבה לקובץ זמני ואז החלפה: נפילה באמצע לא משאירה קובץ קטוע. השם כולל גם את מספר התהליכון,
        # כדי ששתי כתיבות לאותה עבודה (המשך אחרי הפעלה מחדש) לא ידרסו זו את הקובץ הזמני של זו.
        temporary = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
        with io.open(temporary, "w", encoding="utf-8") as handle:
            json.dump(state, handle, ensure_ascii=False)
        # בחלונות אי אפשר להחליף קובץ בזמן שבקשת "האם הסתיים?" קוראת אותו (שגיאת גישה). בלי ניסיון חוזר,
        # תוצאה ששולמה לא נשמרה והעבודה נשארה "רצה" (נתפס בבדיקה במחשב, 08.12.2026; בלינוקס זה לא קורה).
        for attempt in range(50):
            try:
                os.replace(temporary, path)
                return
            except PermissionError:
                if attempt == 49:
                    raise
                time.sleep(0.02)

    def run_job(job_id, client, model, system, text, second_text, third_text, resume_batch_id=None):
        inputs = {"model": model, "system": system, "text": text, "second_text": second_text, "third_text": third_text}

        def remember_batch(batch_id):
            # המזהה נשמר מיד: אם השרת יופעל מחדש באמצע ההמתנה, העבודה תמשיך ולא תאבד תוצאה ששולמה
            save_job(job_id, {"status": "running", "batch_id": batch_id, **inputs})

        try:
            result = correct_text_batch(client, model, system, text, max_tokens=WITNESS_MAX_TOKENS,
                                        second_text=second_text, third_text=third_text,
                                        on_batch_created=remember_batch, resume_batch_id=resume_batch_id)
            if not result["text"]:
                raise RuntimeError("התקבלה תשובה ריקה")
            save_job(job_id, {"status": "done", "text": result["text"], "model": model,
                              "chunks": result["chunks"], "truncated": result["truncated"],
                              "tokens": usage_meta(result), "dollars": round(result["dollars"], 4)})
        except Exception as error:      # שגיאה מהממשק: מפתח פסול, עומס, יתרה
            save_job(job_id, {"status": "failed", "error": f"הפנייה לקלוד נכשלה: {str(error)[:300]}"})
        finally:
            active_jobs.discard(job_id)

    @app.route("/claude-edit/job/<job_id>", methods=["GET"])
    def claude_edit_job(job_id):
        if not key_is_enforced() and not comes_from_this_computer(request.remote_addr, request.headers):
            return jsonify({"error": "מודלי קלוד זמינים רק כשהאתר פתוח מהמחשב הזה עצמו."}), 403
        if not re.fullmatch(r"[0-9a-f]{32}", job_id or ""):
            return jsonify({"error": "מזהה עבודה לא תקין"}), 400
        path = os.path.join(JOBS_DIR, job_id + ".json")
        # נבדק לפני קריאת הקובץ: עבודה כותבת "הסתיימה" לפני שהיא יוצאת מהרשימה, ולכן אם היא כבר
        # לא ברשימה — הקובץ שנקרא אחר כך כבר סופי. בסדר ההפוך, עבודה שהסתיימה בין הקריאה לבדיקה
        # נראתה כנקטעה, והתוצאה שלה נדרסה ב"נכשלה" (נתפס בגיטהאב, 07.12.2026).
        was_active = job_id in active_jobs
        if not os.path.exists(path):
            return jsonify({"status": "missing",
                            "error": "העבודה לא נמצאה. ייתכן ששרת התמלול הופעל מחדש באמצע — שלח שוב."}), 404
        # הקובץ נקרא ונסגר מיד, ורק אחר כך מפוענח: בחלונות קובץ פתוח חוסם את העבודה מלהחליף אותו בתוצאה
        with io.open(path, encoding="utf-8") as handle:
            raw = handle.read()
        state = json.load(io.StringIO(raw))
        if state.get("status") == "running" and not was_active:
            if state.get("batch_id") and state.get("text"):
                # העבודה כבר נשלחה לקלוד ושולמה: ממשיכים לחכות לה, במקום לוותר עליה
                try:
                    key = api_key()
                    client = clients.get(key) or make_client(key)
                    clients[key] = client
                    active_jobs.add(job_id)
                    threading.Thread(target=run_job, args=(
                        job_id, client, state.get("model", ""), state.get("system", ""), state["text"],
                        state.get("second_text", ""), state.get("third_text", ""), state["batch_id"]),
                        daemon=True).start()
                    return jsonify({"status": "running", "model": state.get("model"), "resumed": True})
                except MissingKey:
                    pass
            state = {"status": "failed",
                     "error": "שרת התמלול הופעל מחדש באמצע התיקון, והעבודה נקטעה. שלח את התיקון שוב."}
            save_job(job_id, state)
        if state.get("status") == "running":      # הקלט שנשמר להמשך העבודה אינו נשלח בחזרה לאתר
            state = {k: v for k, v in state.items() if k not in ("system", "text", "second_text", "third_text")}
        return jsonify(state)

    @app.route("/claude-edit", methods=["POST"])
    def claude_edit():
        if not key_is_enforced() and not comes_from_this_computer(request.remote_addr, request.headers):
            return jsonify({"error": "מודלי קלוד זמינים רק כשהאתר פתוח מהמחשב הזה עצמו "
                                     "(בכתובת localhost), ולא דרך אתר ציבורי או מנהרה."}), 403

        data = request.get_json(silent=True) or {}
        text = str(data.get("text") or "").strip()
        system = str(data.get("system") or "").strip()
        model = str(data.get("model") or "").strip().replace("anthropic/", "")
        chunked = bool(data.get("chunked"))
        second_text = str(data.get("second_text") or "").strip()
        third_text = str(data.get("third_text") or "").strip()

        if not text:
            return jsonify({"error": "לא התקבל טקסט"}), 400
        if second_text and not chunked:
            return jsonify({"error": "תמלול שני נתמך רק בתיקון שנחתך לקטעים"}), 400
        if len(second_text) > MAX_TEXT_CHARS or len(third_text) > MAX_TEXT_CHARS:
            return jsonify({"error": "התמלול הנוסף ארוך מדי לבקשה אחת"}), 413
        if third_text and not second_text:
            return jsonify({"error": "תמלול שלישי נשלח בלי תמלול שני"}), 400
        if not system:
            return jsonify({"error": "לא התקבלה הנחיה"}), 400
        if len(text) > MAX_TEXT_CHARS:
            return jsonify({"error": "הטקסט ארוך מדי לבקשה אחת"}), 413
        if model not in PRICES:
            return jsonify({"error": f"מודל לא מוכר: {model}", "models": sorted(PRICES)}), 400

        try:
            key = api_key()
        except MissingKey as error:
            return jsonify({"error": str(error), "missing_key": True}), 503

        client = clients.get(key) or make_client(key)
        clients[key] = client
        batch = bool(data.get("batch")) and chunked

        # לפני ששולחים: ספירת יחידות (בחינם) והערכת עלות, וסירוב אם היא מעל התקרה (08.12.2026)
        if chunked:
            planned = witness_messages(split_into_chunks(text, CHUNK_WORDS), second_text, third_text)
        else:
            planned = [text]
        witnesses = (1 if second_text else 0) + (1 if third_text else 0)
        estimate = estimate_cost(client, model, system, planned, witnesses=witnesses,
                                 discount=BATCH_DISCOUNT if batch else 1.0,
                                 ttl=BATCH_CACHE_TTL if batch else None)
        cap = max_dollars(data.get("max_dollars"))
        estimate["cap_dollars"] = cap
        if estimate["dollars"] > cap:
            return jsonify({"error": f"העלות הצפויה ({estimate['dollars']:.2f} דולר) גבוהה מהתקרה "
                                     f"({cap:.2f} דולר). לא נשלח דבר לקלוד. אפשר לקצר את הטקסט, "
                                     f"או להגדיל את התקרה במחשב (CLAUDE_EDIT_MAX_DOLLARS).",
                            "over_cap": True, "estimate": estimate}), 402

        if batch:
            # חצי מחיר: העבודה רצה ברקע, והאתר שואל מדי פעם אם הסתיימה (03.12.2026)
            job_id = uuid.uuid4().hex
            save_job(job_id, {"status": "running", "model": model})
            active_jobs.add(job_id)
            threading.Thread(target=run_job, args=(job_id, client, model, system, text, second_text, third_text),
                             daemon=True).start()
            return jsonify({"job": job_id, "status": "running", "estimate": estimate}), 202

        try:
            if chunked and second_text:
                result = correct_text(client, model, system, text, max_tokens=WITNESS_MAX_TOKENS,
                                      second_text=second_text, third_text=third_text)
            elif chunked:
                result = correct_text(client, model, system, text)
            else:
                meter = UsageMeter()
                fixed, went_in, came_out, cut = correct_chunk(client, model, system, text, WHOLE_MAX_TOKENS,
                                                              meter=meter)
                if cut:
                    return jsonify({"error": "התשובה נקטעה בגלל אורכה. נסה טקסט קצר יותר."}), 502
                result = {"text": fixed, "tokens_in": went_in, "tokens_out": came_out,
                          "chunks": 1, "truncated": 0, "cache_read": meter.cache_read,
                          "cache_write": meter.cache_write, "dollars": meter.dollars}
        except Exception as error:      # שגיאה מהממשק: מפתח פסול, עומס, יתרה
            return jsonify({"error": f"הפנייה לקלוד נכשלה: {str(error)[:300]}"}), 502

        if not result["text"]:
            return jsonify({"error": "התקבלה תשובה ריקה"}), 502
        return jsonify({"text": result["text"], "model": model, "chunks": result["chunks"],
                        "truncated": result["truncated"], "tokens": usage_meta(result),
                        "dollars": round(result["dollars"], 4), "estimate": estimate})
