# -*- coding: utf-8 -*-
"""השוואה לשירותי תמלול חיצוניים (מילאי, אלף בוט ועוד), באותו סרגל של המנועים שלנו.

למה (03.12.2026): כל שירות מפרסם "95%" או "99%", אבל אף אחד לא מראה זאת על שיעורי
גמרא. כאן מייבאים את התמלול שהשירות החזיר לשיעור מבחן, והוא נמדד בדיוק כמו המנועים
שלנו: אותם שיעורים, אותו נרמול, שני סרגלים (מילה במילה, ומקל שאינו סופר הבדלי כתיב).

מה שומרים (בתיקייה הפרטית, לא במאגר הקוד):
  benchmark_private/external/services.json        רשימת השירותים
  benchmark_private/external/<שירות>/<שיעור>.txt  התמלול שהשירות החזיר
  benchmark_private/external/history.jsonl         כל ייבוא, עם תאריך ותוצאה — להשוואה מול השיא

כלל: לשירותים חיצוניים מעלים רק שיעורי מבחן ציבוריים, לעולם לא הקלטות פרטיות.
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import time
import zipfile
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from lesson_benchmark import score_words  # noqa: E402  — אותו סרגל כמו בכל המדידות
from regression_check import normalise  # noqa: E402
from lenient_ruler import lenient_correct  # noqa: E402

LESSONS = os.path.join(ROOT, "benchmark_private", "daf-yomi")
GOLD = os.path.join(ROOT, "benchmark_private", "gold", "text")
STORE = os.path.join(ROOT, "benchmark_private", "external")
MAX_TEXT_CHARS = 400_000

# שני השיעורים הקבועים להשוואה: אחד בכל הגייה, יחד 31 דקות (נכנס בתקופות הניסיון)
FIXED_LESSONS = {
    "general_151849": "הגייה אשכנזית, 13 דקות",
    "israeli_33626": "הגייה ישראלית, 18 דקות",
}

# המנועים והתיקון שלנו, מהריצות השמורות של אותם שיעורים
OUR_RUNS = [
    ("מהיר", "המנוע המהיר שלנו"),
    ("חוזר-מדויק", "המנוע המדויק שלנו"),
    ("חוזר-מאומן-שני", "המנוע המאומן שלנו"),
    ("תיקון-שלושה-עדים-עם-ביאור", "המאומן + תיקון בקלוד (שלושה תמלולים)"),
]

DEFAULT_SERVICES = [
    {"id": "milai", "name": "מילאי", "url": "https://milai.co.il", "free": "35 דקות חינם",
     "price": "מ-39 ₪ לחודש (200 דקות), בנק דקות 0.15 ₪ לדקה",
     "notes": "בנוי לשיעורי תורה. מחליק ניסוח (לא מילה במילה)."},
    {"id": "alef-bot", "name": "אלף בוט", "url": "https://alef-bot.top", "free": "30 דקות חינם",
     "price": "מ-39 ₪ לחודש",
     "notes": "בלי חשבון מתמלל ב'מודל מהיר' פחות מדויק. להשוואה הוגנת — מחשבון."},
    {"id": "echo-tora", "name": "אקו־תורה", "url": "", "free": "", "price": "", "notes": ""},
    {"id": "hi-sichati", "name": "היא שיחתי", "url": "", "free": "", "price": "", "notes": ""},
]


def _ensure_store() -> None:
    os.makedirs(STORE, exist_ok=True)
    services = os.path.join(STORE, "services.json")
    if not os.path.exists(services):
        json.dump(DEFAULT_SERVICES, io.open(services, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # מילאי נמדד לפני שהייתה הלשונית: התמלולים שלו עוברים לכאן פעם אחת
    old = os.path.join(ROOT, "benchmark_private", "milai")
    target = os.path.join(STORE, "milai")
    if os.path.isdir(old) and not os.path.isdir(target):
        os.makedirs(target, exist_ok=True)
        for name in os.listdir(old):
            if name.endswith(".txt"):
                text = io.open(os.path.join(old, name), encoding="utf-8").read()
                io.open(os.path.join(target, name), "w", encoding="utf-8").write(text)


def load_services() -> list[dict]:
    _ensure_store()
    return json.load(io.open(os.path.join(STORE, "services.json"), encoding="utf-8"))


def save_service(service: dict) -> list[dict]:
    """מוסיף שירות או מעדכן קיים (לפי מזהה)."""
    services = load_services()
    name = str(service.get("name") or "").strip()
    if not name:
        raise ValueError("חסר שם לשירות")
    ident = str(service.get("id") or "").strip() or re.sub(r"[^\w-]", "-", name).strip("-").lower() or "service"
    entry = {key: str(service.get(key) or "").strip() for key in ("url", "free", "price", "notes")}
    entry.update({"id": ident, "name": name})
    services = [item for item in services if item["id"] != ident] + [entry]
    json.dump(services, io.open(os.path.join(STORE, "services.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return services


def lessons() -> list[dict]:
    """שיעורי המבחן שאפשר להעלות לשירות: הקבועים קודם."""
    out = []
    for name in sorted(f[:-4] for f in os.listdir(LESSONS) if f.endswith(".txt")):
        out.append({"id": name, "fixed": name in FIXED_LESSONS,
                    "label": FIXED_LESSONS.get(name) or ("הגייה ישראלית" if name.startswith("israeli") else "הגייה אשכנזית ואחרות"),
                    "has_audio": os.path.exists(os.path.join(LESSONS, name + ".mp3")),
                    "gold": os.path.exists(os.path.join(GOLD, name + ".txt"))})
    return sorted(out, key=lambda item: (not item["fixed"], item["id"]))


def text_from_upload(filename: str, data: bytes) -> str:
    """הטקסט מתוך קובץ שהשירות החזיר: טקסט, כתוביות (הזמנים מוסרים) או וורד."""
    lower = (filename or "").lower()
    if lower.endswith(".docx"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            xml = archive.read("word/document.xml").decode("utf-8", errors="replace")
        paragraphs = re.findall(r"<w:p[ >].*?</w:p>", xml, flags=re.S)
        lines = ["".join(re.findall(r"<w:t[^>]*>(.*?)</w:t>", p, flags=re.S)) for p in paragraphs]
        return unescape("\n".join(line for line in lines if line.strip()))
    text = data.decode("utf-8-sig", errors="replace")
    if lower.endswith((".srt", ".vtt")) or re.search(r"\d\d:\d\d:\d\d[,.]\d{3}\s*-->", text):
        kept = []
        for line in text.splitlines():
            line = line.strip()
            if not line or line == "WEBVTT" or line.isdigit() or "-->" in line or line.startswith(("NOTE", "STYLE")):
                continue
            kept.append(re.sub(r"<[^>]+>", "", line))
        return "\n".join(kept)
    return text


def score(reference_text: str, text: str) -> dict:
    """שני הסרגלים, כמו בכל המדידות של הפרויקט."""
    reference, hypothesis = normalise(reference_text), normalise(text)
    strict = score_words(reference, hypothesis)
    lenient = lenient_correct(reference, hypothesis)
    words = strict["words"] or 1
    return {"words": strict["words"], "correct": strict["correct"],
            "percent": round(100 * strict["correct"] / words, 2),
            "lenient_percent": round(100 * lenient / words, 2),
            "substitutions": strict["substitutions"], "deletions": strict["deletions"],
            "insertions": strict["insertions"]}


def _references(lesson: str) -> dict[str, str]:
    refs = {"dataset": io.open(os.path.join(LESSONS, lesson + ".txt"), encoding="utf-8-sig").read()}
    gold = os.path.join(GOLD, lesson + ".txt")
    if os.path.exists(gold):
        refs["gold"] = io.open(gold, encoding="utf-8").read()
    return refs


def _score_all_refs(lesson: str, text: str) -> dict:
    return {name: score(ref, text) for name, ref in _references(lesson).items()}


def _history() -> list[dict]:
    path = os.path.join(STORE, "history.jsonl")
    if not os.path.exists(path):
        return []
    return [json.loads(line) for line in io.open(path, encoding="utf-8") if line.strip()]


def results() -> dict:
    """טבלה אחת: כל שירות וכל מנוע שלנו, לכל שיעור קבוע, מול כל טקסט נכון שיש."""
    _ensure_store()
    rows = []
    for service in load_services():
        folder = os.path.join(STORE, service["id"])
        per_lesson = {}
        for lesson in FIXED_LESSONS:
            path = os.path.join(folder, lesson + ".txt")
            if os.path.exists(path):
                per_lesson[lesson] = _score_all_refs(lesson, io.open(path, encoding="utf-8").read())
        rows.append({"kind": "service", "id": service["id"], "name": service["name"], "lessons": per_lesson})
    for run, label in OUR_RUNS:
        per_lesson = {}
        for lesson in FIXED_LESSONS:
            path = os.path.join(LESSONS, "runs", run, lesson + ".json")
            if os.path.exists(path):
                text = json.load(io.open(path, encoding="utf-8")).get("text", "")
                per_lesson[lesson] = _score_all_refs(lesson, text)
        rows.append({"kind": "ours", "id": run, "name": label, "lessons": per_lesson})
    # השיא של כל שירות, לפי ההיסטוריה — כדי לראות ירידה ולא רק את המדידה האחרונה
    best: dict[str, dict] = {}
    for item in _history():
        key = f'{item["service"]}|{item["lesson"]}'
        if key not in best or item["percent"] > best[key]["percent"]:
            best[key] = item
    return {"fixed_lessons": FIXED_LESSONS, "rows": rows, "best": best,
            "references": {"dataset": "טקסט המאגר (נוצר במכונה)", "gold": "טקסט שאדם בדק בשמיעה"}}


def import_text(service_id: str, lesson: str, text: str) -> dict:
    services = {item["id"]: item for item in load_services()}
    if service_id not in services:
        raise ValueError("שירות לא מוכר")
    if lesson not in {item["id"] for item in lessons()}:
        raise ValueError("שיעור לא מוכר")
    text = (text or "").strip()
    if len(normalise(text)) < 10:
        raise ValueError("הטקסט קצר מדי — זה לא נראה כמו תמלול של השיעור")
    if len(text) > MAX_TEXT_CHARS:
        raise ValueError("הטקסט ארוך מדי")
    folder = os.path.join(STORE, service_id)
    os.makedirs(folder, exist_ok=True)
    io.open(os.path.join(folder, lesson + ".txt"), "w", encoding="utf-8").write(text)
    scores = _score_all_refs(lesson, text)
    previous = [item for item in _history() if item["service"] == service_id and item["lesson"] == lesson]
    record = max((item["percent"] for item in previous), default=None)
    entry = {"time": time.strftime("%Y-%m-%d %H:%M"), "service": service_id, "lesson": lesson,
             "percent": scores["dataset"]["percent"], "lenient_percent": scores["dataset"]["lenient_percent"]}
    with io.open(os.path.join(STORE, "history.jsonl"), "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return {"scores": scores, "previous_record": record,
            "below_record": record is not None and entry["percent"] < record}


def register_external_routes(app, allowed) -> None:
    """הנתיבים ‎/external/*‎. allowed(request) — האם הבקשה מותרת (מהמחשב הזה, או עם מפתח שרת)."""
    from flask import jsonify, request, send_file

    def guard():
        if not allowed(request):
            return jsonify({"error": "ההשוואה לשירותים חיצוניים זמינה רק כשהאתר פתוח מהמחשב הזה עצמו."}), 403
        return None

    @app.route("/external/overview", methods=["GET"])
    def external_overview():
        blocked = guard()
        if blocked:
            return blocked
        return jsonify({"services": load_services(), "lessons": lessons(), **results()})

    @app.route("/external/services", methods=["POST"])
    def external_service_save():
        blocked = guard()
        if blocked:
            return blocked
        try:
            return jsonify({"services": save_service(request.get_json(silent=True) or {})})
        except ValueError as error:
            return jsonify({"error": str(error)}), 400

    @app.route("/external/import", methods=["POST"])
    def external_import():
        blocked = guard()
        if blocked:
            return blocked
        service_id = request.form.get("service") or (request.get_json(silent=True) or {}).get("service")
        lesson = request.form.get("lesson") or (request.get_json(silent=True) or {}).get("lesson")
        upload = request.files.get("file")
        try:
            if upload:
                text = text_from_upload(upload.filename or "", upload.read())
            else:
                text = request.form.get("text") or (request.get_json(silent=True) or {}).get("text") or ""
            return jsonify(import_text(str(service_id or ""), str(lesson or ""), text))
        except (ValueError, KeyError, zipfile.BadZipFile) as error:
            return jsonify({"error": f"הייבוא נכשל: {error}"}), 400

    @app.route("/external/audio/<lesson>", methods=["GET"])
    def external_audio(lesson):
        blocked = guard()
        if blocked:
            return blocked
        if lesson not in {item["id"] for item in lessons()}:
            return jsonify({"error": "שיעור לא מוכר"}), 404
        path = os.path.join(LESSONS, lesson + ".mp3")
        label = FIXED_LESSONS.get(lesson, lesson).split(",")[0]
        return send_file(path, mimetype="audio/mpeg", as_attachment=True,
                         download_name=f"שיעור מבחן - {label} - {lesson}.mp3")
