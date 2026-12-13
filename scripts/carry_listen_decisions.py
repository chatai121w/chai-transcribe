# -*- coding: utf-8 -*-
"""העברת ההכרעות של המשתמש לשיעור שנבנה מחדש מתמלולים חדשים (13.12.2026).

נכתב לשיעור של רבי משה שפירא: מסנן הדיבור של השרת זרק כ-240 מילים, ולכן השיעור תומלל מחדש בכל המנועים בלי
המסנן, ודף ההשוואה נבנה מחדש. מספרי המקומות משתנים, ולכן ההכרעות עוברות דרך הטקסט ולא לפי המספרים.

ההבדל מ-carry_decisions שב-relisten_rerun.py: שם עוברת כל מילה ידועה, כולל מילים שכל המנועים כתבו זהה. כאן זה
מסוכן: בחורים שהמסנן יצר כל המנועים "הסכימו" על טקסט קטוע, והעברה כזאת הייתה מחזירה אותו. לכן עוברים רק מקומות
שנופלים על מה שהמשתמש עצמו הכריע:
1. מקום חדש שכל המילים שלו בטקסט הישן ידועות, ולפחות מחצית מהן באו מהכרעה של המשתמש — מקבל אותן כהכרעה.
   אם גבולותיו זהים לגבולות של מקום ישן אחד — מקבל את הטקסט שהמשתמש בחר, כמו שהוא (עם הפיסוק).
2. "לא ברור" — עובר למקום החדש שחופף בזמן למקום הישן, אם הוא לא קיבל הכרעה אחרת.
3. סימון "ודאי" ורישום הטלפון (meta.quiz) עוברים יחד עם ההכרעה.
כל מה שלא עבר מודפס, כדי שאפשר יהיה לבדוק ביד.

    python scripts/carry_listen_decisions.py --old benchmark_private/shapira-chanukah --new benchmark_private/shapira-nofilter --until 1400
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))


def _load(path: str) -> dict:
    with io.open(path, encoding="utf-8") as handle:
        return json.load(handle)


def carry(old_dir: str, new_dir: str, until: float) -> dict:
    from listen_compare import boundary_map, load_versions, norm
    from relisten_rerun import known_reference, known_reference_base
    old_saved = _load(os.path.join(old_dir, "החלטות-שמורות.json"))
    old_data = _load(os.path.join(old_dir, "השוואה.json"))
    chosen = old_saved.get("decisions") or {}
    quiz = (old_saved.get("meta") or {}).get("quiz") or {}
    spans: dict = {}
    known_reference_base(old_dir, until, spans=spans)
    reference = known_reference(old_dir, until, corrections=[])
    ref_words = [w for w, _ in reference]
    decided = [False] * len(reference)
    for sid, value in chosen.items():
        if value in (None, "unclear") or int(sid) not in spans:
            continue
        s, e = spans[int(sid)]
        for i in range(s, e):
            decided[i] = True
    new = _load(os.path.join(new_dir, "השוואה.json"))
    main = load_versions(new_dir, until)[0][new["main"]]
    bmap, _ = boundary_map(main, ref_words)
    exact = {tuple(spans[int(k)]): k for k, v in chosen.items() if v not in (None, "unclear") and int(k) in spans}
    decisions, new_quiz, used_old, report = {}, {}, set(), []
    for spot in new["spots"]:
        start, end = bmap[spot["a"]], bmap[spot["b"]]
        if start is None or end is None or end < start:
            continue
        mine = sum(decided[start:end])
        if not mine:
            continue
        if not all(k for _, k in reference[start:end]) or mine * 2 < (end - start):
            report.append(f"לא עבר: מקום חדש {spot['id']} ({spot['start']:.0f}-{spot['end']:.0f} שניות) — "
                          f"רק {mine} מתוך {end - start} מילים הוכרעו בידי המשתמש")
            continue
        olds = sorted({k for k, (s, e) in ((k, spans[int(k)]) for k in chosen if int(k) in spans) if s < end and e > start})
        old_key = exact.get((start, end))
        if old_key is not None:
            value = chosen[old_key]
        else:
            truth = ref_words[start:end]
            value = next((v["text"] for v in spot["variants"]
                          if [norm(w) for w in v["text"].split() if norm(w)] == truth), " ".join(truth))
        decisions[str(spot["id"])] = value
        used_old.update(olds)
        entries = [quiz[k] for k in olds if k in quiz]
        if entries:
            new_quiz[str(spot["id"])] = {"value": value, "via": entries[-1].get("via", "cloud"),
                                         "certain": all(e.get("certain") for e in entries),
                                         "at": max(e.get("at", "") for e in entries), "carried_from": olds}
    # "לא ברור": לפי הזמן
    old_by_id = {str(s["id"]): s for s in old_data["spots"]}
    for k, v in chosen.items():
        if v != "unclear" or k not in old_by_id:
            continue
        o = old_by_id[k]
        hit = [s for s in new["spots"] if s["start"] < o["end"] and s["end"] > o["start"] and str(s["id"]) not in decisions]
        if hit:
            best = max(hit, key=lambda s: min(s["end"], o["end"]) - max(s["start"], o["start"]))
            decisions[str(best["id"])] = "unclear"
            used_old.add(k)
            if k in quiz:
                new_quiz[str(best["id"])] = {**quiz[k], "carried_from": [k]}
    for k, v in chosen.items():
        if k not in used_old and v is not None:
            o = old_by_id.get(k, {})
            report.append(f"הכרעה ישנה {k} ({o.get('start', 0):.0f}-{o.get('end', 0):.0f} שניות) לא נמצא לה מקום חדש: {v[:60]}")
    for k in [k for k, v in old_saved.get("refs", {}).items() if k in chosen]:
        report.append(f"הערה: למקום הישן {k} היה רישום טקסט ייחוס מיוחד — לא מועבר (הטקסט שנבחר כן עבר)")
    state = {"audio": new.get("audio"), "folder": new.get("folder"), "names": new["names"], "decisions": decisions,
             "refs": {}, "times": {k: int(time.time() * 1000) for k in decisions},
             "meta": {"quiz": new_quiz} if new_quiz else {},
             "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
             "imported_from": f"הועבר מ-{os.path.basename(old_dir)} (13.12.2026: תמלול מחדש בלי מסנן הדיבור)"}
    return {"state": state, "report": report, "old": sum(1 for v in chosen.values() if v is not None),
            "carried": len(decisions), "spots": len(new["spots"])}


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True)
    ap.add_argument("--new", required=True)
    ap.add_argument("--until", type=float, required=True)
    ap.add_argument("--write", action="store_true", help="לכתוב את קובץ ההכרעות בתיקייה החדשה")
    args = ap.parse_args()
    out = carry(args.old, args.new, args.until)
    print(f"הכרעות ישנות {out['old']} · מקומות חדשים {out['spots']} · קיבלו הכרעה {out['carried']}")
    for line in out["report"]:
        print("  " + line)
    for k, v in out["state"]["decisions"].items():
        print(f"  מקום חדש {k}: {v[:90]}")
    if args.write:
        with io.open(os.path.join(args.new, "החלטות-שמורות.json"), "w", encoding="utf-8") as handle:
            json.dump(out["state"], handle, ensure_ascii=False, indent=1)
        print("נכתב")
    return 0


if __name__ == "__main__":
    sys.exit(main())
