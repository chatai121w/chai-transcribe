# -*- coding: utf-8 -*-
"""ייבוא חד-פעמי של כל התוצאות הקיימות למאגר האחד של מרכז הבדיקות, ודוח זהות (08.12.2026).

עובר על כל מקומות התוצאות בפרויקט, ולכל טקסט מועמד שאפשר לקרוא:
1. סופר אותו מחדש בסרגל של המבחן שלו (scripts/lab/scorers.py — הכלים הקיימים, בלי סרגל חדש);
2. רושם אותו במאגר (benchmark_private/lab/registry.jsonl), עם מצביע לקובץ המקורי — בלי להעתיק טקסטים;
3. אם נשמר לו ציון במקור — משווה: האם הציון במאגר זהה לציון השמור. כל הבדל מוסבר בדוח, לא "מתוקן".

אותו טקסט בדיוק שנמצא בכמה מקומות (למשל הרצה שיובאה למעבדת ההנחיות) נרשם פעם אחת, וכל המקומות
נרשמים לידו. לא נכתב דבר ביומן הלקחים או ביומן המדידות.

    python scripts/lab/import_existing.py                 ייבוא למאגר האמיתי וכתיבת הדוח
    python scripts/lab/import_existing.py --dry-run       רק ספירה והדוח למסך, בלי לכתוב
    python scripts/lab/import_existing.py --registry X --report Y --bp Z    (לבדיקות)
"""
from __future__ import annotations

import argparse
import datetime
import glob
import io
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict

LAB = os.path.dirname(os.path.abspath(__file__))
HERE = os.path.dirname(os.path.dirname(LAB))
for _p in (LAB, os.path.join(HERE, "scripts"), os.path.join(HERE, "server")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import registry as reg  # noqa: E402
from scorers import BP, ZIL_UNTIL, Scorers, sha  # noqa: E402

# אותם כללי שמות כמו ב-external_compare.py
EXTERNAL_NAME = re.compile(r"גוגל|גמיני|יוב|גרוק|מילאי|לוובל|gemini|yoob|groq", re.IGNORECASE)
PORTAL_NAME = re.compile(r"פורטל|portal", re.IGNORECASE)
PUBLIC_SETS = ("daf-yomi", "daf-yomi-unseen", "daf-yomi-test24")
PUBLIC_WHY = ("השיעורים נלקחו מארכיון ציבורי של שיעורי דף יומי. מנועי הפורטל התאמנו על המאגר הזה, ושירות "
              "חיצוני יכול היה להתאמן עליו.")
WEAK_WHY = ("מדידה ישירה במנוע, על המעבד ובדיוק מקוצר (מוחלשת) — לא נספרת לשיא, כמו בלוח המצב: במבחן הזה "
            "נספרות רק מדידות דרך השרת")
WEAK_BASE_WHY = "תיקון שנשען על מדידה מוחלשת (לא דרך השרת) — מוצג, אבל לא נספר לשיא"
PLAIN_WHY = "הקטעים מגיעים ממאגר בדיקה ציבורי עם תמלול מאומת. שירות חיצוני יכול היה להתאמן עליהם."

RAW_HE = {"gemini3flash": "גמיני 3 המהיר", "gemini36flash": "גמיני 3.6 המהיר", "gemini-3.8-flash": "גמיני 3.8 המהיר",
          "gemini-4-hydrogen": "גמיני 4 מימן", "gemini-4-neon": "גמיני 4 ניאון", "gemini-3.1-pro-preview": "גמיני 3.1 המקצועי",
          "groq": "גרוק, ויספר הגדול", "yoob-pro": "יוב", "lovable-fallback-flash-latest": "לוובל",
          "gemini3flash-unseen": "גמיני 3 המהיר", "gemini3flash-lowthink-unseen": "גמיני 3 המהיר, חשיבה נמוכה",
          "yoob-pro-unseen": "יוב", "parts": "גוגל, תמלול ייעודי"}


def rel(path: str) -> str:
    try:
        return os.path.relpath(path, HERE).replace("\\", "/")
    except ValueError:
        return path.replace("\\", "/")


def iso_mtime(path: str) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(os.path.getmtime(path)))


def iso_stamp(stamp: str | None, fallback: str) -> str:
    """'20261205-191502' או '2026-12-08 16:49:36' → זמן אחיד."""
    if not stamp:
        return fallback
    for fmt in ("%Y%m%d-%H%M%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.datetime.strptime(stamp, fmt).strftime("%Y-%m-%dT%H:%M:%S")
        except ValueError:
            continue
    return fallback


def _json(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _read(path):
    with io.open(path, encoding="utf-8") as fh:
        return fh.read()


def classify(name: str, fields: dict | None = None, external: bool = False) -> str:
    """סוג המועמד: תיקון (עם כמה תמלולים = שילוב), שירות חיצוני, או המנוע שלנו."""
    fields = fields or {}
    if fields.get("מקור") or "ועוד" in name or "פייבל" in name:
        if fields.get("עד שני") or fields.get("עד שלישי") or "עדים" in name:
            return "combo"
        return "correction"
    if external or EXTERNAL_NAME.search(name) or EXTERNAL_NAME.search(str(fields.get("model") or "")):
        return "external"
    return "engine"


def overlap_of(set_id: str, name: str, kind: str, fields: dict | None = None) -> tuple[bool, str]:
    """בסיכון לחפיפה: מנועי הפורטל ושירותים חיצוניים על המבחנים הציבוריים (כולל תיקון שנשען עליהם)."""
    blob = name + " " + " ".join(str(v) for v in (fields or {}).values())
    if set_id in PUBLIC_SETS:
        if PORTAL_NAME.search(blob) or kind == "external" or EXTERNAL_NAME.search(blob):
            return True, PUBLIC_WHY
    if set_id == "plain-30" and kind == "external":
        return True, PLAIN_WHY
    return False, ""


def prompt_info(fields: dict) -> dict | None:
    name = fields.get("הנחיה")
    if not name:
        return None
    path = os.path.join(HERE, "scripts", "prompts", name)
    return {"name": name, "sha": sha(open(path, "rb").read()) if os.path.exists(path) else None}


class Importer:
    def __init__(self, bp: str = BP):
        self.bp = bp
        self.sc = Scorers(bp)
        self.cands: list[dict] = []
        self.skipped: list[dict] = []
        self.aggregates: list[dict] = []      # ציונים מצטברים שמורים (סיכומי ריצה, יומן המדידות) — לבדיקת זהות

    # ------------------------------------------------------------ עזר
    def skip(self, location, what, why):
        self.skipped.append({"location": location, "what": what, "why": why})

    def cand(self, **kw) -> dict:
        kw.setdefault("notes", [])
        kw.setdefault("stored", None)
        kw.setdefault("model", None)
        kw.setdefault("prompt", None)
        kw.setdefault("base", None)
        kw.setdefault("cost", None)
        if not kw.get("not_for_record"):
            kw.pop("not_for_record", None)
        if "overlap_risk" not in kw:
            kw["overlap_risk"], kw["overlap_why"] = overlap_of(kw["set"], kw["candidate"], kw["kind"], kw.pop("fields", None))
        kw.pop("fields", None)
        self.cands.append(kw)
        return kw

    # ------------------------------------------------------------ 11 השיעורים / 27 השיעורים שלא נראו: תיקיית הריצות
    def runs(self, set_id: str):
        root = os.path.join(self.bp, set_id, "runs")
        items = set(self.sc.items(set_id))
        location = f"benchmark_private/{set_id}/runs"
        # 27 השיעורים: רק מדידות דרך השרת נספרות (dashboard_data.unseen_measurements)
        server_runs = set()
        for sp in glob.glob(os.path.join(root, "*", "summary.json")):
            try:
                if (_json(sp).get("fields") or {}).get("engine") == "server":
                    server_runs.add(os.path.basename(os.path.dirname(sp)))
            except ValueError:
                pass
        for run_dir in sorted(glob.glob(os.path.join(root, "*"))):
            if not os.path.isdir(run_dir):
                continue
            run = os.path.basename(run_dir)
            for path in sorted(glob.glob(os.path.join(run_dir, "*.json"))):
                base = os.path.splitext(os.path.basename(path))[0]
                if base.startswith("summary"):
                    self._summary(set_id, run, path, location)
                    continue
                if "." in base:
                    self.skip(location, rel(path), "קובץ לוואי של הריצה (למשל רשימת מקורות לציטוטים), לא תמלול")
                    continue
                try:
                    d = _json(path)
                except ValueError:
                    self.skip(location, rel(path), "הקובץ פגום ולא נקרא")
                    continue
                item = d.get("lesson") or base
                if item not in items:
                    self.skip(location, rel(path), "ההקלטה לא שייכת למבחן")
                    continue
                if not isinstance(d.get("text"), str):
                    self.skip(location, rel(path), "אין טקסט בקובץ")
                    continue
                fields = d.get("fields") or {}
                score = self.sc.score_gold(set_id, item, d["text"])
                kind = classify(run, fields)
                stored = d.get("score") or {}
                weak = None
                if set_id == "daf-yomi-unseen":
                    if kind in ("engine", "external") and run not in server_runs:
                        weak = WEAK_WHY
                    elif kind in ("correction", "combo") and fields.get("מקור") not in server_runs:
                        weak = WEAK_BASE_WHY
                self.cand(not_for_record=weak, set=set_id, item=item, candidate=run, kind=kind, fields=fields, model=fields.get("model"),
                          prompt=prompt_info(fields), base=fields.get("מקור"), cost=d.get("dollars"),
                          created_at=iso_mtime(path), text={"path": rel(path)}, text_sha=sha(d["text"]),
                          score=score, reference_version=score.pop("reference_version"),
                          origin={"location": location, "file": rel(path)},
                          stored={"correct": stored.get("correct"), "total": stored.get("words"), "where": rel(path)}
                          if stored.get("correct") is not None else None)

    def _summary(self, set_id, run, path, location):
        try:
            d = _json(path)
        except ValueError:
            return
        lessons = [x.get("lesson") for x in d.get("lessons") or []]
        a = d.get("all") or {}
        if a.get("correct") is not None and lessons:
            self.aggregates.append({"where": rel(path), "set": set_id, "candidate": run, "items": lessons,
                                    "correct": a["correct"], "total": a.get("words"), "kind": "סיכום ריצה"})

    # ------------------------------------------------------------ יומן המדידות: רק כסיכומים לבדיקת זהות
    def journal(self):
        path = os.path.join(self.bp, "regression", "journal.jsonl")
        if not os.path.exists(path):
            return
        groups = {}
        for set_id in ("daf-yomi", "daf-yomi-unseen"):
            idx = os.path.join(self.bp, set_id, "index.json")
            if os.path.exists(idx):
                for x in _json(idx):
                    groups.setdefault(set_id, defaultdict(list))[x.get("set")].append(x["lesson"])
        other = Counter()
        with io.open(path, encoding="utf-8") as fh:
            for n, line in enumerate(fh, 1):
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                bench = e.get("benchmark") or ""
                set_id = "daf-yomi-unseen" if bench.startswith("daf-yomi-unseen:") else (
                    "daf-yomi" if bench.startswith("daf-yomi:") else None)
                if not set_id:
                    other[(e.get("topic"), bench.split(":")[0] or "(בלי מזהה)", e.get("words"))] += 1
                    continue
                group = bench.split(":")[1] if bench.count(":") >= 2 else ""
                run = (e.get("label") or "").split(" · ")[0].strip()
                g = groups.get(set_id, {})
                items = g.get(group) or [i for lst in g.values() for i in lst]
                self.aggregates.append({"where": f"benchmark_private/regression/journal.jsonl שורה {n}", "set": set_id,
                                        "candidate": run, "items": items, "correct": e.get("correct"),
                                        "total": e.get("words"), "kind": "יומן המדידות",
                                        "group": group if g.get(group) else "הכול"})
        self.journal_other = other

    # ------------------------------------------------------------ המבחן הגדול
    def test24(self):
        set_id, location = "daf-yomi-test24", "benchmark_private/daf-yomi-test24"
        root = os.path.join(self.bp, set_id)
        items = self.sc.items(set_id)
        stored = {}
        for rpath in sorted(glob.glob(os.path.join(root, "results", "*.json"))):
            d = _json(rpath)
            label = d.get("label") or os.path.splitext(os.path.basename(rpath))[0]
            for row in d.get("rows") or []:
                stored[(label, row["lesson"])] = (row.get("correct"), row.get("words"), rel(rpath))
            self.aggregates.append({"where": rel(rpath), "set": set_id, "candidate": label,
                                    "items": [r["lesson"] for r in d.get("rows") or []], "correct": d.get("correct"),
                                    "total": d.get("words"), "kind": "סיכום המבחן הגדול"})
        for folder in sorted(glob.glob(os.path.join(root, "*"))):
            item = os.path.basename(folder)
            if not os.path.isdir(folder) or item == "results":
                continue
            if item not in items:
                self.skip(location, item, "השיעור מוחרג מהמבחן (תמלול המאגר שלו פגום) — כמו בכלי המבחן הגדול")
                continue
            for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
                label = os.path.splitext(os.path.basename(path))[0]
                if label == "meta":
                    continue
                d = _json(path)
                if not isinstance(d.get("text"), str):
                    self.skip(location, rel(path), "אין טקסט בקובץ")
                    continue
                score = self.sc.score_gold(set_id, item, d["text"])
                st = stored.get((label, item))
                notes = []
                if (d.get("run_report") or {}).get("status") == "affected":
                    notes.append("ההרצה סומנה כמוחלשת (המחשב היה עמוס)")
                kind = classify(label, {"model": d.get("model")})
                self.cand(set=set_id, item=item, candidate=label, kind=kind, fields={"model": d.get("model")},
                          model=d.get("model"), created_at=iso_mtime(path), text={"path": rel(path)},
                          text_sha=sha(d["text"]), score=score, reference_version=score.pop("reference_version"),
                          origin={"location": location, "file": rel(path)}, notes=notes,
                          stored={"correct": st[0], "total": st[1], "where": st[2]} if st else None)

    # ------------------------------------------------------------ עברית רגילה: 30 קטעים
    def server_checks(self):
        set_id, location = "plain-30", "benchmark_private/server-checks"
        names = set(self.sc.items(set_id))
        for path in sorted(glob.glob(os.path.join(self.bp, "server-checks", "*.json"))):
            label = os.path.splitext(os.path.basename(path))[0]
            try:
                d = _json(path)
            except ValueError:
                self.skip(location, rel(path), "הקובץ פגום ולא נקרא")
                continue
            fields = d.get("fields") or {}
            clips = d.get("clips") or []
            if d.get("correct") is not None and clips:
                self.aggregates.append({"where": rel(path), "set": set_id, "candidate": label,
                                        "items": [c.get("name") for c in clips], "correct": d.get("correct"),
                                        "total": d.get("words"), "kind": "סיכום בדיקת שרת"})
            for c in clips:
                name = c.get("name")
                if name not in names:
                    self.skip(location, f"{rel(path)} · {name}", "הקטע לא נמצא ברשימת 30 הקטעים המאומתים")
                    continue
                text = c.get("text") or ""
                score = self.sc.score_plain(name, text)
                kind = classify(label, fields)
                self.cand(set=set_id, item=name, candidate=label, kind=kind, fields=fields,
                          model=c.get("model") or fields.get("model"), created_at=iso_mtime(path),
                          text={"path": rel(path), "clip": name}, text_sha=sha(text), score=score,
                          reference_version=score.pop("reference_version"),
                          origin={"location": location, "file": rel(path)},
                          stored={"correct": c.get("correct"), "total": c.get("words"), "where": f"{rel(path)} · {name}"}
                          if c.get("correct") is not None else None)

    # ------------------------------------------------------------ זילברמן
    def zilberman(self):
        from listen_compare import load_versions
        set_id = "zilberman"
        new, old = os.path.join(self.bp, "zilberman-0612"), os.path.join(self.bp, "zilberman")
        seen: dict[str, str] = {}
        for folder, suffix in ((new, ""), (old, " · מהתיקייה הישנה"), (os.path.join(old, "נוספים"), "")):
            if not os.path.isdir(folder):
                continue
            location = rel(folder)
            words, _ = load_versions(folder, ZIL_UNTIL)
            for name, version in sorted(words.items()):
                if name.endswith("-4-קטעים"):
                    self.skip(location, name, "רק 4 הקטעים הראשונים (19 דקות) — לא אותו חלון כמו 34 הדקות, ולכן לא בר השוואה")
                    continue
                if name.endswith(".raw"):
                    self.skip(location, name, "טיוטה גולמית לפני ניקוי סימונים; הנוסח הנקי שלה נרשם בנפרד")
                    continue
                jpath, tpath = os.path.join(folder, name + ".json"), os.path.join(folder, name + ".txt")
                path = jpath if os.path.exists(jpath) else tpath
                text_sha = sha(version)
                cand_name = name
                if name in seen and seen[name] != text_sha:
                    cand_name = name + suffix if suffix else name + " · " + os.path.basename(folder)
                seen.setdefault(name, text_sha)
                meta_path = os.path.join(folder, name + ".meta")
                meta = _json(meta_path) if os.path.exists(meta_path) else {}
                model = meta.get("model")
                if path == jpath and not model:
                    try:
                        model = _json(jpath).get("model")
                    except ValueError:
                        model = None
                kind = classify(name)
                score = self.sc.score_zilberman_words(version)
                self.cand(set=set_id, item="lesson", candidate=cand_name, kind=kind, model=model, cost=meta.get("dollars"),
                          base=meta.get("input") or (name.split("-ועוד")[0] if "-ועוד" in name else None),
                          created_at=iso_mtime(path),
                          text={"path": rel(path), "until": ZIL_UNTIL} if path == jpath else {"path": rel(path)},
                          text_sha=text_sha, score=score, reference_version=score.pop("reference_version"),
                          origin={"location": location, "file": rel(path)})

    def prompt_lab(self):
        location = "benchmark_private/prompt-lab"
        for folder in sorted(glob.glob(os.path.join(self.bp, "prompt-lab", "zilberman", "*"))):
            out = os.path.join(folder, "output.txt")
            if not os.path.exists(out):
                self.skip(location, rel(folder), "אין טקסט פלט")
                continue
            meta = _json(os.path.join(folder, "meta.json")) if os.path.exists(os.path.join(folder, "meta.json")) else {}
            st = _json(os.path.join(folder, "score.json")) if os.path.exists(os.path.join(folder, "score.json")) else {}
            ppath = os.path.join(folder, "prompt.txt")
            text = _read(out)
            surface = self.sc.zil_surface(text)
            score = self.sc.score_zilberman_words(surface)
            label = meta.get("label") or os.path.basename(folder)
            self.cand(set="zilberman", item="lesson", candidate=label, kind="correction", model=meta.get("model"),
                      cost=meta.get("dollars"), base=meta.get("base"),
                      prompt={"name": "הנחיה של מעבדת ההנחיות", "sha": sha(open(ppath, "rb").read())} if os.path.exists(ppath) else None,
                      created_at=iso_stamp(meta.get("stamp"), iso_mtime(out)), text={"path": rel(out)},
                      text_sha=sha(surface), score=score, reference_version=score.pop("reference_version"),
                      origin={"location": location, "file": rel(out)},
                      stored={"correct": st.get("correct"), "total": st.get("known"), "where": rel(os.path.join(folder, "score.json"))}
                      if st.get("correct") is not None else None)

    # ------------------------------------------------------------ השוואות חיצוניות שהוגשו
    def external_compare(self):
        location = "benchmark_private/external-compare"
        for path in sorted(glob.glob(os.path.join(self.bp, "external-compare", "*", "*", "*.json"))):
            if "_audio" in path:
                continue
            d = _json(path)
            set_id = reg.canonical_set(d.get("set"))
            item, text = d.get("item"), d.get("text") or ""
            if set_id not in reg.SETS or (set_id == "plain-30" and item == "all"):
                self.skip(location, rel(path), "מבחן שעוד לא נתמך בייבוא (30 הקטעים ברצף)")
                continue
            r = d.get("result") or {}
            try:
                score = self.sc.score_text(set_id, item, text)
            except Exception as error:  # noqa: BLE001
                self.skip(location, rel(path), f"לא נספר: {error}")
                continue
            surface = self.sc.zil_surface(text) if set_id == "zilberman" else None
            self.cand(set=set_id, item=item, candidate=f"{d.get('source') or 'שירות חיצוני'} (הוגש {d.get('stamp')})",
                      kind="external", overlap_risk=bool(d.get("overlap")), overlap_why=d.get("overlap_why") or "",
                      created_at=iso_stamp(d.get("stamp"), iso_mtime(path)), text={"path": rel(path)},
                      text_sha=sha(surface if surface is not None else text), score=score,
                      reference_version=score.pop("reference_version"), origin={"location": location, "file": rel(path)},
                      stored={"correct": r.get("correct"), "total": r.get("words"), "where": rel(path),
                              "stamp": d.get("stamp")} if r.get("correct") is not None else None)

    # ------------------------------------------------------------ 5 שיעורי הגמרא הנקיים
    def clean_gemara(self):
        for item in self.sc.items("clean-gemara"):
            folder = os.path.join(self.bp, item)
            location = rel(folder)
            rows, version, decided = self.sc.clean_rows(item)
            if not rows or not decided.get("counted"):
                self.skip(location, item, "עדיין אין אף מקום שהוכרע בשמיעה — אי אפשר לתת ציון")
                continue
            for r in rows:
                path = os.path.join(folder, r["name"] + ".json")
                text = ""
                if os.path.exists(path):
                    try:
                        text = _json(path).get("text") or ""
                    except ValueError:
                        text = ""
                kind = classify(r["name"])
                self.cand(set="clean-gemara", item=item, candidate=r["name"], kind=kind,
                          created_at=iso_mtime(path) if os.path.exists(path) else iso_mtime(os.path.join(folder, "השוואה.json")),
                          text={"path": rel(path)} if os.path.exists(path) else {"path": rel(os.path.join(folder, "השוואה.json")),
                                                                               "field": "names"},
                          text_sha=sha(text or r["name"]),
                          score={"correct": r["correct"], "total": r["words"], "errors": r["words"] - r["correct"],
                                 "percent": round(100.0 * r["correct"] / r["words"], 2) if r["words"] else 0.0},
                          reference_version=version, origin={"location": location, "file": rel(path)},
                          notes=[f"נספרו {decided['counted']} מקומות שהוכרעו מתוך {decided['total']}"])

    # ------------------------------------------------------------ קטעי גוגל / גרוק / יוב שלא חוברו לריצה
    def gemini_raw(self):
        base = os.path.join(self.bp, "gemini35")
        location = "benchmark_private/gemini35"
        plan_path = os.path.join(base, "parts", "plan.json")
        plan = _json(plan_path) if os.path.exists(plan_path) else {}
        daf_items = set(self.sc.items("daf-yomi"))
        unseen_items = set(self.sc.items("daf-yomi-unseen"))
        for folder in sorted(glob.glob(os.path.join(base, "raw-*"))):
            raw = os.path.basename(folder)[4:]
            files = sorted(glob.glob(os.path.join(folder, "*.json")))
            if not files:
                continue
            label = RAW_HE.get(raw, raw) + " · קטעים"
            by_item = defaultdict(list)
            for f in files:
                by_item[os.path.basename(f).split("--")[0]].append(f)
            for item, parts in sorted(by_item.items()):
                if item == "zilberman":
                    self.skip(location, f"{raw} · {item}", "קטעי שיעור זילברמן חוברו כבר לטקסט אחד בתיקייה zilberman-0612, ונרשמים משם")
                    continue
                if item in daf_items:
                    expected = [os.path.join(folder, p["file"][:-4] + ".json") for p in plan.get(item) or []]
                    set_id = "daf-yomi"
                elif item in unseen_items:
                    clips = sorted(glob.glob(os.path.join(base, "unseen-clips", item + "--*.mp3")))
                    expected = [os.path.join(folder, os.path.basename(c)[:-4] + ".json") for c in clips]
                    set_id = "daf-yomi-unseen"
                else:
                    self.skip(location, f"{raw} · {item}", "ההקלטה לא שייכת לאף מבחן")
                    continue
                if not expected or not all(os.path.exists(p) for p in expected):
                    have = sum(os.path.exists(p) for p in expected)
                    self.skip(location, f"{raw} · {item}", f"רק {have} מתוך {len(expected)} קטעים — תמלול חלקי, לא בר השוואה")
                    continue
                text = " ".join(_json(p).get("text") or "" for p in expected)
                score = self.sc.score_gold(set_id, item, text)
                self.cand(set=set_id, item=item, candidate=label, kind="external", model=raw,
                          created_at=max(iso_mtime(p) for p in expected), text={"parts": [rel(p) for p in expected]},
                          text_sha=sha(text), score=score, reference_version=score.pop("reference_version"),
                          origin={"location": location, "file": rel(folder)})

    # ------------------------------------------------------------ הכול
    def collect(self, include_clean=True):
        self.runs("daf-yomi")
        self.runs("daf-yomi-unseen")
        self.journal()
        self.test24()
        self.server_checks()
        self.zilberman()
        self.prompt_lab()
        self.external_compare()
        if include_clean:
            self.clean_gemara()
        self.gemini_raw()
        return self

    def merged(self) -> list[dict]:
        """אותו קובץ שהועתק למקום אחר — רשומה אחת, וכל המקומות שבהם נמצא נרשמים לידה.

        "העתק" = אותו טקסט בדיוק באותה הקלטה, שנמצא במקום אחר (תיקייה אחרת) או באותו שם. שתי ריצות שונות
        באותה תיקייה שיצא להן במקרה אותו טקסט (למשל קטע קצר) הן שתי מדידות, ונשארות נפרדות.
        """
        first: dict[tuple, list[dict]] = defaultdict(list)
        out = []
        for c in self.cands:
            key = (c["set"], c["item"], c["text_sha"])
            keep = next((k for k in first[key] if k["origin"]["location"] != c["origin"]["location"]
                         or k["candidate"].split(" · ")[0] == c["candidate"].split(" · ")[0]), None)
            if keep is not None:
                keep["origin"].setdefault("also_at", []).append(
                    {"candidate": c["candidate"], "file": c["origin"]["file"], "stored": c["stored"]})
                for k in ("model", "prompt", "base", "cost"):
                    if keep.get(k) in (None, "") and c.get(k) not in (None, ""):
                        keep[k] = c[k]
                keep["created_at"] = min(keep["created_at"], c["created_at"])
                c["duplicate_of"] = keep["candidate"]
                continue
            first[key].append(c)
            out.append(c)
        return out


# ====================================================================== בדיקת זהות
def parity(imp: Importer, kept: list[dict]) -> dict:
    """לכל מקור שנשמר בו ציון: האם הציון במאגר זהה לו בדיוק."""
    rows = []
    for c in imp.cands:
        st = c.get("stored")
        if not st or st.get("correct") is None:
            continue
        same = st["correct"] == c["score"]["correct"] and (st.get("total") in (None, c["score"]["total"]))
        rows.append({"set": c["set"], "item": c["item"], "candidate": c["candidate"], "where": st["where"],
                     "stored_correct": st["correct"], "stored_total": st.get("total"),
                     "correct": c["score"]["correct"], "total": c["score"]["total"], "same": same,
                     "why": "" if same else explain(imp, c, st)})
    # סיכומים: סכום המאגר על אותן הקלטות מול הסכום שנשמר
    by = defaultdict(dict)
    for c in imp.cands:
        by[(c["set"], c["candidate"])][c["item"]] = c
    aggs = []
    for a in imp.aggregates:
        got = by.get((a["set"], a["candidate"]))
        if a["correct"] is None:
            continue
        if not got:
            aggs.append({**a, "status": "אין טקסט", "got_correct": None, "got_total": None})
            continue
        missing = [i for i in a["items"] if i not in got]
        if missing:
            aggs.append({**a, "status": "חסרות הקלטות", "missing": missing, "got_correct": None, "got_total": None})
            continue
        gc = sum(got[i]["score"]["correct"] for i in a["items"])
        gt = sum(got[i]["score"]["total"] for i in a["items"])
        same = gc == a["correct"] and (a["total"] in (None, gt))
        aggs.append({**a, "status": "זהה" if same else "שונה", "got_correct": gc, "got_total": gt,
                     "why": "" if same else explain_aggregate(imp, a, got)})
    return {"items": rows, "aggregates": aggs}


def explain(imp: Importer, c: dict, st: dict) -> str:
    """הסבר להבדל, מתוך מה שאפשר לבדוק: שינוי בטקסט הנכון, בהכרעות, או בגודל המבחן."""
    reasons = []
    if st.get("total") not in (None, c["score"]["total"]):
        reasons.append(f"מספר המילים בטקסט הנכון השתנה: {st['total']} בזמן השמירה, {c['score']['total']} היום")
    if c["set"] in ("zilberman", "clean-gemara") and st.get("stamp"):
        reasons.append("הציון נשמר לפני הכרעות נוספות בשמיעה — טקסט הייחוס התעדכן מאז")
    ref_file = None
    if c["set"] in ("daf-yomi", "daf-yomi-unseen", "daf-yomi-test24"):
        ref_file = imp.sc.gold_path(c["set"], c["item"])
    elif c["set"] == "plain-30":
        ref_file = os.path.join(imp.bp, "approved", c["item"] + ".json")
    elif c["set"] == "zilberman":
        ref_file = os.path.join(imp.bp, "zilberman", "החלטות-שמורות.json")
    elif c["set"] == "clean-gemara":
        ref_file = os.path.join(imp.bp, c["item"], "החלטות-שמורות.json")
    src = os.path.join(HERE, st["where"].split(" · ")[0]) if not os.path.isabs(st["where"]) else st["where"]
    if ref_file and os.path.exists(ref_file) and os.path.exists(src) and os.path.getmtime(ref_file) > os.path.getmtime(src):
        reasons.append(f"קובץ הייחוס ({rel(ref_file)}) השתנה אחרי שהציון נשמר ({iso_mtime(ref_file)} מול {iso_mtime(src)})")
    if not reasons:
        reasons.append("לא נמצא הסבר אוטומטי — צריך בדיקה ידנית")
    return "; ".join(reasons)


def explain_aggregate(imp: Importer, a: dict, got: dict) -> str:
    diffs = [(i, got[i]) for i in a["items"] if got[i].get("stored") and got[i]["stored"]["correct"] != got[i]["score"]["correct"]]
    if diffs:
        return "ההבדל מגיע מהשיעורים שהציון שלהם השתנה: " + ", ".join(
            f"{i} ({c['stored']['correct']}→{c['score']['correct']})" for i, c in diffs)
    stored_sum = sum((got[i].get("stored") or {}).get("correct") or 0 for i in a["items"])
    if stored_sum == a["correct"]:
        return "?"
    return (f"גם סכום הציונים השמורים של השיעורים עצמם ({stored_sum}) שונה מהסכום שנרשם כאן — הסיכום נרשם מטקסטים "
            "אחרים (ריצה שנדרסה אחר כך באותה תיקייה, או ריצה חלקית)")


# ====================================================================== הדוח
def write_report(path: str, imp: Importer, kept: list[dict], par: dict, added: int, existed: int,
                 dash: list[str] | None = None) -> str:
    sets = Counter(c["set"] for c in kept)
    kinds = Counter(c["kind"] for c in kept)
    items = par["items"]
    same = sum(1 for r in items if r["same"])
    diff = [r for r in items if not r["same"]]
    aggs = par["aggregates"]
    a_same = [a for a in aggs if a["status"] == "זהה"]
    a_diff = [a for a in aggs if a["status"] == "שונה"]
    a_none = [a for a in aggs if a["status"] in ("אין טקסט", "חסרות הקלטות")]
    dups = [c for c in imp.cands if c.get("duplicate_of")]
    L = []
    w = L.append
    w("# דוח זהות: ייבוא התוצאות הקיימות למאגר האחד")
    w("")
    w(f"נוצר ב-{time.strftime('%d.%m.%Y %H:%M')} על ידי `scripts/lab/import_existing.py`.")
    w("")
    w("כל טקסט מועמד שנמצא נספר מחדש בסרגל הקיים של המבחן שלו, ונבדק: האם הציון החדש זהה בדיוק לציון "
      "שנשמר במקור. הבדל לא \"תוקן\" — הוא מוסבר כאן.")
    w("")
    w("## בקצרה")
    w("")
    w(f"- **מועמדים שנמצאו:** {len(imp.cands)} (מהם {len(dups)} הם אותו טקסט בדיוק שנמצא בשני מקומות, ונרשמו פעם אחת).")
    w(f"- **נרשמו במאגר:** {len(kept)} מועמדים ({added} חדשים בהרצה הזאת, {existed} היו כבר).")
    w(f"- **עם ציון שמור במקור:** {len(items)}. **זהים:** {same}. **שונים:** {len(diff)}."
      + (f" (**{100 * same / len(items):.2f}% זהות**)" if items else ""))
    w(f"- **סיכומים שמורים** (סיכום ריצה, יומן המדידות, המבחן הגדול, בדיקות השרת): {len(aggs)}. "
      f"זהים: {len(a_same)}. שונים: {len(a_diff)}. בלי טקסט לבדוק: {len(a_none)}.")
    w(f"- **לא נרשמו:** {len(imp.skipped)} פריטים, כל אחד עם הסיבה (בסוף הדוח).")
    w("")
    w("## עוגנים ידועים")
    w("")
    for set_id, item, name, want in (("zilberman", "lesson", "מאומן-ועוד-פייבל", (2404, 2552)),
                                     ("daf-yomi-unseen", "unseen_166834", "שרת-מהיר", (356, 409))):
        got = next((c for c in imp.cands if c["set"] == set_id and c["item"] == item and c["candidate"] == name), None)
        if got:
            ok = (got["score"]["correct"], got["score"]["total"]) == want
            w(f"- {reg.SETS[set_id]['title']} · {name}: במאגר {got['score']['correct']} מתוך {got['score']['total']} "
              f"({got['score']['percent']}%, {got['score']['errors']} שגיאות). צפוי {want[0]} מתוך {want[1]} — "
              + ("**זהה**." if ok else "**שונה!**"))
        else:
            w(f"- {reg.SETS[set_id]['title']} · {name}: **לא נמצא במאגר!**")
    w("")
    w("## מה נרשם, לפי מבחן ולפי סוג")
    w("")
    w("| מבחן | מועמדים |")
    w("|---|---|")
    for s, n in sorted(sets.items(), key=lambda x: -x[1]):
        w(f"| {reg.SETS[s]['title']} | {n} |")
    w("")
    w("| סוג | מועמדים |")
    w("|---|---|")
    for k, n in kinds.most_common():
        w(f"| {reg.KIND_HE[k]} | {n} |")
    w("")
    w(f"בסיכון לחפיפה (מוצגים, לא נכנסים לשיא): {sum(1 for c in kept if c['overlap_risk'])}.")
    weak = Counter(c["not_for_record"] for c in kept if c.get("not_for_record") and not c["overlap_risk"])
    for why, n in weak.items():
        w(f"לא נספרים לשיא מסיבה אחרת: {n} — {why}.")
    w("")
    if dash:
        w("## מי מחזיק בשיא: המאגר מול לוח המצב")
        w("")
        w("הציונים זהים, אבל הכלל של מי מחזיק בשיא שונה: במאגר (כמו בכלי ההשוואה החיצונית) מדידה בסיכון לחפיפה "
          "— מנועי הפורטל, שירותים חיצוניים ותיקון שנשען עליהם, על המבחנים מהארכיון הציבורי — מוצגת אבל לא "
          "מחזיקה בשיא. לוח המצב היום סופר אותן. זו החלטה שצריך לקבל פעם אחת לכל הכלים; עד אז המאגר נותן את שתיהן.")
        w("")
        w("| מבחן ומסלול | השיא בלוח המצב | במאגר, בלי חפיפה | במאגר, כולל חפיפה | הסבר |")
        w("|---|---|---|---|---|")
        L.extend(dash)
        w("")
    w("## זהות לפי מקור")
    w("")
    w("| מקור | עם ציון שמור | זהים | שונים |")
    w("|---|---|---|---|")
    per = defaultdict(lambda: [0, 0, 0])
    for r in items:
        key = r["where"].split("/")[1] if r["where"].count("/") >= 1 else r["where"]
        per[key][0] += 1
        per[key][1 if r["same"] else 2] += 1
    for k, (n, s, d) in sorted(per.items()):
        w(f"| {k} | {n} | {s} | {d} |")
    w("")
    w("## הבדלים בציון של מועמד בודד")
    w("")
    if not diff:
        w("אין. כל ציון שנשמר במקור זהה בדיוק לציון במאגר.")
    else:
        w("| מבחן | הקלטה | מועמד | שמור | במאגר | הסבר | איפה |")
        w("|---|---|---|---|---|---|---|")
        for r in diff:
            w(f"| {reg.SETS[r['set']]['title']} | {r['item']} | {r['candidate']} | {r['stored_correct']} מתוך "
              f"{r['stored_total']} | {r['correct']} מתוך {r['total']} | {r['why']} | `{r['where']}` |")
    w("")
    w("## הבדלים בסיכומים")
    w("")
    if not a_diff:
        w("אין. כל סיכום שמור שיש לו טקסטים שווה בדיוק לסכום המאגר על אותן הקלטות.")
    else:
        w("| מקור | מועמד | שמור | במאגר | הסבר |")
        w("|---|---|---|---|---|")
        for a in a_diff:
            w(f"| `{a['where']}` | {a['candidate']} | {a['correct']} מתוך {a['total']} | {a['got_correct']} מתוך "
              f"{a['got_total']} | {a['why']} |")
    w("")
    if a_none:
        w("### סיכומים שאין להם טקסטים לבדוק")
        w("")
        w("ריצות שנרשמו ביומן או בסיכום, אבל הטקסטים שלהן לא נשמרו (או נשמרו רק בחלק מהשיעורים). "
          "הן נשארות ביומן כמו שהן; אין מה לספור מחדש.")
        w("")
        for a in a_none:
            extra = f" — חסרות: {', '.join(a['missing'][:5])}{'…' if len(a.get('missing', [])) > 5 else ''}" if a.get("missing") else ""
            w(f"- `{a['where']}` · {a['candidate']} ({a['correct']} מתוך {a['total']}): {a['status']}{extra}")
        w("")
    other = getattr(imp, "journal_other", Counter())
    if other:
        w("### מדידות ביומן שאינן של המבחנים שבמאגר")
        w("")
        w("אלה מדידות של נושאים אחרים (עברית רגילה במדגם הגדול, זיהוי דוברים, מבחנים ישנים) שהטקסטים שלהן לא "
          "נשמרו בפרויקט. הן נשארות ביומן המדידות ולא נרשמו במאגר:")
        w("")
        for (topic, bench, words), n in sorted(other.items(), key=lambda x: -x[1]):
            w(f"- נושא `{topic}`, מבחן `{bench}`, {words} מילים: {n} מדידות")
        w("")
    w("## אותו טקסט בשני מקומות (נרשם פעם אחת)")
    w("")
    if not dups:
        w("אין.")
    for c in dups:
        w(f"- {reg.SETS[c['set']]['title']} · {c['item']}: \"{c['candidate']}\" (`{c['origin']['file']}`) זהה ל-\"{c['duplicate_of']}\"")
    w("")
    w("## מה לא נרשם, ולמה")
    w("")
    by_why = defaultdict(list)
    for s in imp.skipped:
        by_why[s["why"]].append(f"{s['location']} · {s['what']}")
    for why, whats in by_why.items():
        w(f"- **{why}** ({len(whats)}): " + ", ".join(f"`{x}`" for x in whats[:12]) + (" …" if len(whats) > 12 else ""))
    w("")
    text = "\n".join(L) + "\n"
    if path:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    return text


DASHBOARD = {"measurements.json": ("daf-yomi", {"מנוע לבדו": reg.ENGINE_TRACK, "מנוע + תיקון": reg.CORRECTION_TRACK}),
             "unseen.json": ("daf-yomi-unseen", {"שיעורים שהמנוע לא ראה · מנוע לבדו": reg.ENGINE_TRACK}),
             "bigtest.json": ("daf-yomi-test24", {"המבחן הגדול · מנוע לבדו": reg.ENGINE_TRACK}),
             "checks.json": ("plain-30", {"593 מילים": reg.ENGINE_TRACK})}


def dashboard_section(r: "reg.Registry", bp: str) -> list[str]:
    """מי מחזיק בשיא בלוח המצב, מול המאגר — בלי חפיפה (הכלל של המאגר) וכולל חפיפה (הכלל של הלוח)."""
    out = []
    for fname, (set_id, tracks) in DASHBOARD.items():
        path = os.path.join(bp, "dashboard", fname)
        if not os.path.exists(path):
            continue
        rows = (_json(path) or {}).get("rows") or []
        for row in rows:
            if not row.get("is_record") or row.get("track") not in tracks:
                continue
            tr = tracks[row["track"]]
            strict = r.record(set_id, None, tr)
            loose = r.record(set_id, None, tr, include_overlap=True)
            fmt = lambda e: f"{e['candidate']} ({e['score']['correct']} מתוך {e['score']['total']})" if e else "אין"  # noqa: E731
            if loose and loose["candidate"] == row.get("name"):
                why = "זהה ללוח כשסופרים גם מדידות בסיכון לחפיפה"
                if not strict or strict["candidate"] != row.get("name"):
                    why += "; לפי כלל המאגר (בלי חפיפה) השיא הוא אחר, כי מחזיק השיא בלוח מסומן בסיכון לחפיפה"
            else:
                meta = {m.get("label"): m.get("value") for m in (_json(path) or {}).get("meta") or []}
                stamp = (meta.get("עודכן") or "").replace(" ", "T")
                pool = r.board(set_id, track=tr)
                if loose and stamp and loose["created_at"] > stamp:
                    why = (f"לוח המצב רוענן ב-{meta.get('עודכן')}, לפני שנמדד {loose['candidate']} "
                           f"({loose['created_at'].replace('T', ' ')[:16]}). אחרי רענון הלוח השיא כולל חפיפה יהיה זהה")
                else:
                    why = (f"הלוח סופר בנושא הזה רק {len(rows)} מדידות ({meta.get('המקור', '')}), והמאגר {len(pool)} "
                           "מועמדים שכיסו את כל ההקלטות — המאגר רחב יותר, ולכן השיא אחר. הציונים עצמם זהים")
            out.append(f"| {reg.SETS[set_id]['title']} · {tr} | {row.get('name')} ({row.get('correct')} מתוך {row.get('words')}) | "
                       f"{fmt(strict)} | {fmt(loose)} | {why} |")
    return out


def run(registry_path=reg.REGISTRY_PATH, report_path=None, bp=BP, dry_run=False, include_clean=True) -> dict:
    imp = Importer(bp).collect(include_clean=include_clean)
    kept = imp.merged()
    par = parity(imp, kept)
    added = existed = 0
    if not dry_run:
        r = reg.Registry(registry_path)
        before = len(r.entries)
        for c in sorted(kept, key=lambda c: (c["created_at"], c["set"], c["item"], c["candidate"])):
            entry = {k: v for k, v in c.items() if k not in ("duplicate_of",)}
            entry["origin"] = dict(c["origin"])
            r.add(entry)
        added = len(r.entries) - before
        existed = len(kept) - added
    report_path = report_path if report_path is not None else os.path.join(os.path.dirname(registry_path), "parity-report.md")
    dash = dashboard_section(r, bp) if not dry_run else []
    text = write_report(None if dry_run else report_path, imp, kept, par, added, existed, dash)
    return {"importer": imp, "kept": kept, "parity": par, "added": added, "existed": existed, "report": text}


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    ap = argparse.ArgumentParser(description="ייבוא התוצאות הקיימות למאגר האחד, ודוח זהות")
    ap.add_argument("--registry", default=reg.REGISTRY_PATH)
    ap.add_argument("--report", default=None)
    ap.add_argument("--bp", default=BP)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    res = run(a.registry, a.report, a.bp, a.dry_run, include_clean=os.path.abspath(a.bp) == os.path.abspath(BP))
    par = res["parity"]
    same = sum(1 for r in par["items"] if r["same"])
    print(f"מועמדים: {len(res['importer'].cands)}, נרשמו: {len(res['kept'])} ({res['added']} חדשים)")
    print(f"עם ציון שמור: {len(par['items'])}, זהים: {same}, שונים: {len(par['items']) - same}")
    print(f"סיכומים: {len(par['aggregates'])}, זהים: {sum(1 for a in par['aggregates'] if a['status'] == 'זהה')}, "
          f"שונים: {sum(1 for a in par['aggregates'] if a['status'] == 'שונה')}")
    if a.dry_run:
        print(res["report"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
