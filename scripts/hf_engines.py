# -*- coding: utf-8 -*-
"""המנועים המאומנים במאגר פרטי בהאגינג-פייס: העלאה, רישום, מדידות, ודף מצב בעברית (09.12.2026).

למה: המנועים המאומנים נמצאים רק במחשב אחד. במאגר פרטי הם מגובים, ואפשר למדוד אותם גם
בענן (בלי כרטיס מסך, בחינם) באותו כלי מדידה כמו במחשב.

מה יש במאגר:
  * תיקייה לכל מנוע, בצורה שהשרת מריץ (model.bin, config.json, tokenizer.json, vocabulary.*).
  * engines.json: הרישום. מה כל מנוע, על מה אומן, טביעת האצבע שלו, המדידות, ויומן קצר.
  * README.md: דף מצב בעברית שנבנה מהרישום. לא עורכים אותו ביד.

שם המאגר לא כתוב בקוד (המאגר בגיטהאב ציבורי): הוא בא מ-‎--repo‎ או ממשתנה הסביבה
CHAI_HF_ENGINES_REPO. המפתח לא עובר דרך הכלי: ‎hf auth login‎ או משתנה הסביבה HF_TOKEN.

שימוש:
    python scripts/hf_engines.py sync                       # מעלה כל מנוע מאומן שעוד לא הועלה
    python scripts/hf_engines.py upload --folder server/lora_runs/jobs/night-X/ct2 --name night-X
    python scripts/hf_engines.py describe --name night-X --title "אימון שלישי" --what "..." --trained-on "..."
    python scripts/hf_engines.py score --name night-X --topic "11 שיעורים · מנוע לבד" --where מחשב --correct 43839 --words 50169
    python scripts/hf_engines.py note --name night-X --text "נבחר כמנוע ברירת המחדל"
    python scripts/hf_engines.py list
    python scripts/hf_engines.py download --name night-X     # מדפיס את התיקייה המקומית
    python scripts/hf_engines.py card                        # בונה מחדש את דף המצב
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JOBS = os.path.join(HERE, "server", "lora_runs", "jobs")
REPO_ENV = "CHAI_HF_ENGINES_REPO"
REGISTRY_FILE = "engines.json"
CARD_FILE = "README.md"
NEEDED = ("model.bin", "config.json")
ONE_OF = (("tokenizer.json",), ("vocabulary.json", "vocabulary.txt"))
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class Refused(Exception):
    """בקשה שאי אפשר לבצע. ההודעה בעברית, ומוצגת למשתמש כמו שהיא."""


def repo_name(given: str | None) -> str:
    repo = (given or os.environ.get(REPO_ENV) or "").strip()
    if not re.match(r"^[\w.-]+/[\w.-]+$", repo):
        raise Refused(f"חסר שם המאגר. להעביר ‎--repo משתמש/מאגר‎, או להגדיר את משתנה הסביבה {REPO_ENV}.")
    return repo


def missing_files(folder: str) -> list[str]:
    """מה חסר בתיקייה כדי שהשרת יוכל להריץ אותה. רשימה ריקה: המנוע שלם."""
    if not os.path.isdir(folder):
        return [f"התיקייה {folder} לא קיימת"]
    have = set(os.listdir(folder))
    missing = [name for name in NEEDED if name not in have]
    missing += [" או ".join(group) for group in ONE_OF if not have.intersection(group)]
    return missing


def fingerprint(path: str) -> str:
    """טביעת אצבע של קובץ המנוע. כך מוודאים שבמחשב ובענן נמדד אותו מנוע בדיוק."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def today() -> str:
    return datetime.date.today().isoformat()


def empty_registry() -> dict:
    return {"updated": "", "engines": {}}


def engine_entry(registry: dict, name: str) -> dict:
    if not NAME.match(name or ""):
        raise Refused(f"שם מנוע לא תקין: {name!r}. רק אותיות לטיניות, ספרות, נקודה, מקף וקו תחתון.")
    return registry["engines"].setdefault(name, {"scores": [], "log": []})


def existing_entry(registry: dict, name: str) -> dict:
    if name not in registry["engines"]:
        raise Refused(f"המנוע {name} לא רשום. הרשומים: {', '.join(sorted(registry['engines'])) or 'אין'}.")
    return registry["engines"][name]


def describe(registry: dict, name: str, **fields: str | int | None) -> dict:
    """מעדכן את התיאור של מנוע. שדה שלא ניתן נשאר כמו שהיה."""
    entry = engine_entry(registry, name)
    for key, value in fields.items():
        if value not in (None, ""):
            entry[key] = value
    return entry


def add_score(registry: dict, name: str, topic: str, where: str, correct: int, words: int,
              note: str = "", date: str | None = None) -> dict:
    """רושם מדידה. מדידה לא נמחקת ולא מוחלפת: גם ניסוי שנכשל נשאר בהיסטוריה."""
    if words <= 0 or not 0 <= correct <= words:
        raise Refused(f"מדידה לא הגיונית: {correct} נכונות מתוך {words}.")
    row = {"date": date or today(), "topic": topic, "where": where, "correct": int(correct),
           "words": int(words), "note": note}
    existing_entry(registry, name).setdefault("scores", []).append(row)
    return row


def add_note(registry: dict, name: str, text: str, date: str | None = None) -> None:
    existing_entry(registry, name).setdefault("log", []).append({"date": date or today(), "text": text.strip()})


def best_score(entry: dict, topic: str, where: str) -> dict | None:
    rows = [row for row in entry.get("scores", []) if row["topic"] == topic and row["where"] == where]
    return max(rows, key=lambda row: row["correct"] / row["words"]) if rows else None


def percent(row: dict | None) -> str:
    return f"{100 * row['correct'] / row['words']:.2f}%" if row else "לא נמדד"


MAIN_TOPIC = "11 שיעורים · מנוע לבד"


def render_card(registry: dict) -> str:
    """דף המצב בעברית. נבנה כולו מהרישום, כך שהוא לעולם לא סותר אותו."""
    engines = registry.get("engines", {})
    lines = ["---", "language: he", "tags:", "- whisper", "- ctranslate2", "---", "",
             "# מנועי התמלול המאומנים (מאגר פרטי)", "",
             f"**עודכן:** {registry.get('updated') or today()}. "
             f"הדף נבנה אוטומטית מ-`{REGISTRY_FILE}` בידי `scripts/hf_engines.py`. **לא לערוך ביד.**", ""]
    if not engines:
        return "\n".join(lines + ["עוד לא הועלה אף מנוע.", ""])
    lines += ["## כל המנועים", "",
              f"| מנוע | מה הוא | אומן על | הועלה | {MAIN_TOPIC}, במחשב | {MAIN_TOPIC}, בענן | מצב |",
              "|---|---|---|---|---|---|---|"]
    for name in sorted(engines):
        entry = engines[name]
        lines.append(f"| `{name}` | {entry.get('title', '')} | {entry.get('trained_on', '')} | "
                     f"{entry.get('uploaded', 'עוד לא')} | {percent(best_score(entry, MAIN_TOPIC, 'מחשב'))} | "
                     f"{percent(best_score(entry, MAIN_TOPIC, 'ענן'))} | {entry.get('status', '')} |")
    lines += ["", "**שתי הערות לקריאת הטבלה:**",
              "- מדידה בענן רצה על מעבד, בלי כרטיס מסך. היא נושא נפרד, ולא מושווית למדידה במחשב.",
              "- האחוז הוא אחוז המילים הנכונות. גבוה יותר: טוב יותר.", ""]
    for name in sorted(engines):
        entry = engines[name]
        size = entry.get("size_bytes")
        lines += [f"## {name}", "",
                  f"- **מה הוא עושה:** {entry.get('what') or entry.get('title') or 'אין תיאור עדיין'}",
                  f"- **מנוע הבסיס:** {entry.get('base', 'לא נרשם')}",
                  f"- **אומן על:** {entry.get('trained_on', 'לא נרשם')}"
                  + (f" ({entry['clips']:,} קטעים)" if isinstance(entry.get("clips"), int) else ""),
                  f"- **מצב:** {entry.get('status', 'לא נרשם')}",
                  f"- **קבצים:** התיקייה `{name}/`"
                  + (f", {size / 1e9:.2f} גיגה" if size else "")
                  + (f", טביעת אצבע `{entry['sha256'][:16]}`" if entry.get("sha256") else ", עוד לא הועלה"), ""]
        scores = entry.get("scores", [])
        if scores:
            lines += ["**מדידות** (כולן, גם אלה שלא הצליחו):", "",
                      "| תאריך | נושא | איפה | מילים נכונות | אחוז | הערה |", "|---|---|---|---|---|---|"]
            for row in sorted(scores, key=lambda r: (r["date"], r["topic"])):
                lines.append(f"| {row['date']} | {row['topic']} | {row['where']} | "
                             f"{row['correct']:,} מתוך {row['words']:,} | {percent(row)} | {row.get('note', '')} |")
            lines.append("")
        log = entry.get("log", [])
        if log:
            lines.append("**מה קרה:**")
            lines += [f"- {row['date']}: {row['text']}" for row in sorted(log, key=lambda r: r["date"])]
            lines.append("")
    return "\n".join(lines)


class Hub:
    """הפניות להאגינג-פייס, במקום אחד. הבדיקות מחליפות אותו בתחליף שרץ בלי רשת."""

    def __init__(self, repo: str):
        from huggingface_hub import HfApi
        self.repo = repo
        self.api = HfApi()

    def read_registry(self) -> dict:
        from huggingface_hub import hf_hub_download
        from huggingface_hub.utils import EntryNotFoundError
        try:
            path = hf_hub_download(self.repo, REGISTRY_FILE, force_download=True)
        except EntryNotFoundError:
            return empty_registry()
        with io.open(path, encoding="utf-8") as handle:
            return json.load(handle)

    def write_registry(self, registry: dict, message: str) -> None:
        from huggingface_hub import CommitOperationAdd
        registry["updated"] = today()
        files = {REGISTRY_FILE: json.dumps(registry, ensure_ascii=False, indent=1), CARD_FILE: render_card(registry)}
        self.api.create_commit(self.repo, commit_message=message, operations=[
            CommitOperationAdd(path_in_repo=name, path_or_fileobj=text.encode("utf-8")) for name, text in files.items()])

    def upload_folder(self, folder: str, name: str) -> None:
        self.api.upload_folder(repo_id=self.repo, folder_path=folder, path_in_repo=name,
                               commit_message=f"מנוע {name}")

    def download(self, name: str) -> str:
        from huggingface_hub import snapshot_download
        return os.path.join(snapshot_download(self.repo, allow_patterns=[f"{name}/*"]), name)


def upload_engine(hub, registry: dict, folder: str, name: str, **info: str | int | None) -> dict:
    """מעלה מנוע אחד ורושם אותו. מנוע שכבר הועלה עם אותה טביעת אצבע לא עולה שוב."""
    missing = missing_files(folder)
    if missing:
        raise Refused(f"המנוע בתיקייה {folder} לא שלם. חסר: {', '.join(missing)}.")
    model = os.path.join(folder, "model.bin")
    mark = fingerprint(model)
    entry = engine_entry(registry, name)
    if entry.get("sha256") == mark:
        return {"name": name, "uploaded": False, "reason": "כבר במאגר, אותו קובץ בדיוק"}
    hub.upload_folder(folder, name)
    replaced = bool(entry.get("sha256"))
    describe(registry, name, **info)
    entry.update({"sha256": mark, "size_bytes": os.path.getsize(model), "uploaded": today()})
    entry.setdefault("status", "הועלה, עוד לא נמדד בענן")
    add_note(registry, name, "הוחלף בקובץ חדש" if replaced else "הועלה למאגר")
    return {"name": name, "uploaded": True, "reason": "הוחלף" if replaced else "חדש"}


def trained_jobs(jobs_dir: str = JOBS) -> list[dict]:
    """כל אימון שהסתיים עם מנוע מוכן (ct2/model.bin), עם מה שנרשם עליו בזמן האימון."""
    found = []
    for job in sorted(os.listdir(jobs_dir)) if os.path.isdir(jobs_dir) else []:
        folder = os.path.join(jobs_dir, job, "ct2")
        if not os.path.isfile(os.path.join(folder, "model.bin")) or not NAME.match(job):
            continue
        info: dict = {}
        try:
            with io.open(os.path.join(jobs_dir, job, "progress.json"), encoding="utf-8") as handle:
                progress = json.load(handle)
            info["clips"] = progress.get("dataset_size") if isinstance(progress.get("dataset_size"), int) else None
            info["base"] = progress.get("base_model") or progress.get("model")
        except (OSError, ValueError):
            pass
        found.append({"name": job, "folder": folder, "info": info})
    return found


def sync(hub, registry: dict, jobs_dir: str = JOBS) -> list[dict]:
    """מעלה כל מנוע מאומן שעוד לא במאגר. מנוע לא שלם מדווח ולא עוצר את השאר."""
    results = []
    for job in trained_jobs(jobs_dir):
        try:
            results.append(upload_engine(hub, registry, job["folder"], job["name"], **job["info"]))
        except Refused as problem:
            results.append({"name": job["name"], "uploaded": False, "reason": str(problem)})
    return results


def main(argv: list[str] | None = None, hub_factory=Hub) -> int:
    if hasattr(sys.stdout, "reconfigure"):          # מסוף של חלונות: בלי זה עברית נופלת בהדפסה
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="המנועים המאומנים במאגר פרטי בהאגינג-פייס")
    parser.add_argument("--repo", help=f"משתמש/מאגר. ברירת המחדל: משתנה הסביבה {REPO_ENV}")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sync", help="מעלה כל מנוע מאומן שעוד לא הועלה")
    up = commands.add_parser("upload", help="מעלה מנוע אחד")
    up.add_argument("--folder", required=True)
    for sub in (up, commands.add_parser("describe", help="מעדכן את התיאור של מנוע")):
        sub.add_argument("--name", required=True)
        sub.add_argument("--title", help="שם קצר בעברית")
        sub.add_argument("--what", help="מה המנוע עושה ולמה אומן")
        sub.add_argument("--base", help="מנוע הבסיס")
        sub.add_argument("--trained-on", dest="trained_on", help="על מה אומן")
        sub.add_argument("--clips", type=int, help="מספר קטעי האימון")
        sub.add_argument("--status", help="המצב היום, למשל: בשימוש באתר")
    score = commands.add_parser("score", help="רושם מדידה")
    score.add_argument("--name", required=True)
    score.add_argument("--topic", default=MAIN_TOPIC)
    score.add_argument("--where", required=True, choices=("מחשב", "ענן"))
    score.add_argument("--correct", type=int, required=True)
    score.add_argument("--words", type=int, required=True)
    score.add_argument("--note", default="")
    score.add_argument("--date")
    note = commands.add_parser("note", help="מוסיף שורה ליומן של מנוע")
    note.add_argument("--name", required=True)
    note.add_argument("--text", required=True)
    commands.add_parser("list", help="מציג את המנועים הרשומים")
    commands.add_parser("card", help="בונה מחדש את דף המצב")
    down = commands.add_parser("download", help="מוריד מנוע ומדפיס את התיקייה המקומית")
    down.add_argument("--name", required=True)
    args = parser.parse_args(argv)

    try:
        hub = hub_factory(repo_name(args.repo))
        registry = hub.read_registry()
        if args.command == "list":
            for name in sorted(registry["engines"]):
                entry = registry["engines"][name]
                print(f"{name}: {entry.get('title', '')} | במחשב {percent(best_score(entry, MAIN_TOPIC, 'מחשב'))} | "
                      f"בענן {percent(best_score(entry, MAIN_TOPIC, 'ענן'))} | {entry.get('status', '')}")
            if not registry["engines"]:
                print("עוד לא הועלה אף מנוע.")
            return 0
        if args.command == "download":
            existing_entry(registry, args.name)
            print(hub.download(args.name))
            return 0
        fields = {key: getattr(args, key, None) for key in ("title", "what", "base", "trained_on", "clips", "status")}
        if args.command == "sync":
            results = sync(hub, registry)
            for row in results:
                print(f"{row['name']}: {'הועלה' if row['uploaded'] else 'לא הועלה'} ({row['reason']})")
            if not results:
                print(f"לא נמצא אף מנוע מאומן בתיקייה {JOBS}.")
            message = "סנכרון מנועים"
        elif args.command == "upload":
            row = upload_engine(hub, registry, args.folder, args.name, **fields)
            print(f"{row['name']}: {'הועלה' if row['uploaded'] else 'לא הועלה'} ({row['reason']})")
            message = f"מנוע {args.name}"
        elif args.command == "describe":
            existing_entry(registry, args.name)
            describe(registry, args.name, **fields)
            message = f"תיאור {args.name}"
        elif args.command == "score":
            row = add_score(registry, args.name, args.topic, args.where, args.correct, args.words, args.note, args.date)
            print(f"נרשם: {args.name}, {row['topic']}, {row['where']}: {percent(row)}")
            message = f"מדידה {args.name}"
        elif args.command == "note":
            add_note(registry, args.name, args.text)
            message = f"יומן {args.name}"
        else:
            message = "דף המצב"
        hub.write_registry(registry, message)
        print("דף המצב עודכן.")
        return 0
    except Refused as problem:
        print(f"⚠ {problem}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
