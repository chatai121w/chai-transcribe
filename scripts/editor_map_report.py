# -*- coding: utf-8 -*-
"""בונה מסמך אחד ומסודר ממיפוי הפונקציות של מסך העורך.

למה: מסך העורך גדל עד שיש בו כפילויות ובלגן. לפני שעושים בו סדר צריך מלאי מלא של
כל מה שהמשתמש יכול לעשות בו, כדי ששום יכולת לא תאבד. המיפוי עצמו נעשה בידי קוראים
שעוברים על הקוד וכותבים קובצי נתונים; הכלי הזה רק מאחד אותם למסמך קריא. שום מספר
במסמך אינו מוקלד ביד: הכול נספר מהקבצים.

קלט: תיקייה עם קובצי JSON (רשימת פונקציות לכל חלק), וקובץ אחד עם הכפילויות שנבדקו.
פלט: מסמך בעברית, וקובץ נתונים מאוחד.
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import os
import sys

FIELDS = ("label", "what", "kind", "system", "file", "line", "handler", "calls", "effect", "shown_when")
RISK_ORDER = {"גבוה": 0, "בינוני": 1, "נמוך": 2}
VERDICT_ORDER = {"שונה בהתנהגות": 0, "אותה מטרה, מימוש שונה": 1, "זהה לגמרי": 2, "לא נבדק": 3, "לא כפילות": 4}


def read_parts(folder: str) -> tuple[list[dict], list[str]]:
    """כל הפונקציות מכל קובצי החלקים, ורשימת הקבצים שלא נקראו (JSON פגום)."""
    rows: list[dict] = []
    broken: list[str] = []
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".json") or name.startswith("_"):
            continue
        try:
            data = json.load(io.open(os.path.join(folder, name), encoding="utf-8"))
        except (OSError, ValueError):
            broken.append(name)
            continue
        if isinstance(data, dict):
            data = data.get("functions") or []
        for item in data if isinstance(data, list) else []:
            if isinstance(item, dict) and item.get("label"):
                row = {field: item.get(field, "") for field in FIELDS}
                row["part"] = name[:-5]
                rows.append(row)
    return rows, broken


def same_spot(a: dict, b: dict) -> bool:
    """אותה פונקציה שנרשמה פעמיים, כי שני קוראים קיבלו חלקים חופפים של אותו קובץ."""
    try:
        close = abs(int(a.get("line") or 0) - int(b.get("line") or 0)) <= 3
    except (TypeError, ValueError):
        close = False
    return a.get("file") == b.get("file") and close and (a.get("label") or "").strip() == (b.get("label") or "").strip()


def drop_overlap(rows: list[dict]) -> list[dict]:
    """מסיר רישום כפול של אותה שורה בקוד. כפילות אמיתית (שני מקומות שונים) נשארת."""
    kept: list[dict] = []
    by_file: dict[str, list[dict]] = collections.defaultdict(list)
    for row in rows:
        if any(same_spot(row, other) for other in by_file[row.get("file", "")]):
            continue
        by_file[row.get("file", "")].append(row)
        kept.append(row)
    return kept


def cell(value) -> str:
    """תא בטבלה: בלי שבירות שורה ובלי קו אנכי שישבור את הטבלה."""
    if isinstance(value, list):
        value = ", ".join(str(part) for part in value)
    return str(value if value is not None else "").replace("\n", " ").replace("|", "/").strip()


def where(row: dict) -> str:
    return f"{os.path.basename(str(row.get('file', '')))}:{row.get('line', '')}"


def sort_clusters(clusters: list[dict]) -> list[dict]:
    return sorted(clusters, key=lambda c: (VERDICT_ORDER.get(c.get("verdict"), 9), RISK_ORDER.get(c.get("risk"), 9), c.get("name", "")))


VIEW_ORDER = {"כפילות אמיתית, אפשר לאחד": 0, "אין אליה גישה היום": 1,
              "חופפות חלקית, לכל אחת יש משהו ייחודי": 2, "לא ברור": 3, "נחוצה, להשאיר": 4}


def build_views(views: dict | None) -> list[str]:
    """החלק של התצוגות: מה מוצג פעמיים, מה ייחודי בכל מקום, ומה יאבד אם מסירים."""
    if not views:
        return []
    groups = views.get("groups", [])
    counts = collections.Counter(group.get("verdict") for group in groups)
    out = ["## התצוגות: מה מוצג פעמיים, ומה ייחודי בכל מקום", "",
           f"במסך העורך ובמסכים הקרובים נמצאו **{views.get('total_views', 0)} תצוגות** (לשוניות, חלוניות ומצבי תצוגה), "
           f"ו-**{len(groups)} קבוצות** של חפיפה. כל קבוצה נבדקה בידי בודק שתפקידו למצוא סיבה להשאיר אותה.", "",
           "| הפסיקה | קבוצות |", "|---|---|"]
    for verdict in sorted(counts, key=lambda v: VIEW_ORDER.get(v, 9)):
        out.append(f"| {verdict} | {counts[verdict]} |")
    if views.get("unchecked_groups"):
        out += ["", f"**קבוצות שלא נבדקו:** {', '.join(views['unchecked_groups'])}."]
    out.append("")
    ordered = sorted(groups, key=lambda g: (VIEW_ORDER.get(g.get("verdict"), 9), -len(g.get("members", [])), g.get("name", "")))
    for index, group in enumerate(ordered, 1):
        out += [f"### ת{index}. {cell(group.get('name'))}", "",
                f"**הפסיקה:** {cell(group.get('verdict'))} · **סוג:** {cell(group.get('kind'))}", "",
                cell(group.get("explanation")), ""]
        if group.get("unique_capabilities"):
            out += ["מה ייחודי, ואיפה:"] + [f"- {cell(item)}" for item in group["unique_capabilities"]] + [""]
        out += ["| תצוגה | איפה | איך מגיעים |", "|---|---|---|"]
        for member in group.get("members", []):
            out.append(f"| {cell(member.get('name'))} | {cell(member.get('where'))} | {cell(member.get('how_reached'))} |")
        out += ["", f"**מה כדאי לעשות:** {cell(group.get('suggestion'))}", "",
                f"**מה יאבד אם מסירים בלי להעביר:** {cell(group.get('lost_if_removed'))}", ""]
    return out


def build(rows: list[dict], clusters: list[dict], broken: list[str], failed: list[str],
          views: dict | None = None, unverified: list[str] | None = None) -> str:
    out: list[str] = ["# מיפוי מסך העורך: כל הפונקציות וכל הכפילויות", ""]
    by_system: dict[str, list[dict]] = collections.defaultdict(list)
    for row in rows:
        by_system[row.get("system") or "אחר"].append(row)
    real = [c for c in clusters if c.get("verdict") != "לא כפילות"]
    counts = collections.Counter(c.get("verdict") for c in clusters)

    out += ["## התמונה בקצרה", "",
            f"- במסך העורך נמצאו **{len(rows)} פונקציות** שהמשתמש יכול להפעיל, ב-{len({r.get('file') for r in rows})} קבצים.",
            f"- נמצאו **{len(real)} קבוצות של כפילויות אמיתיות** (מתוך {len(clusters)} שנבדקו מול הקוד)."]
    for verdict in sorted(counts, key=lambda v: VERDICT_ORDER.get(v, 9)):
        out.append(f"  - {verdict}: {counts[verdict]}")
    if broken or failed:
        out += ["", f"**חלקים שלא נכנסו למסמך:** {', '.join(broken + failed)}. המספרים שלמעלה חסרים אותם."]
    if unverified:
        out += ["", f"**כפילויות אפשריות שעוד לא נבדקו מול הקוד ({len(unverified)}):** {', '.join(unverified)}."]
    if views:
        out.append(f"- נמצאו **{views.get('total_views', 0)} תצוגות**, ו-{len(views.get('groups', []))} קבוצות של תצוגות חופפות (פירוט בהמשך).")
    out += ["", "| אזור במסך | פונקציות |", "|---|---|"]
    for system, items in sorted(by_system.items(), key=lambda pair: -len(pair[1])):
        out.append(f"| {system} | {len(items)} |")

    out += ["", "## הכפילויות, מהמסוכנת ביותר", "",
            "כל קבוצה נבדקה מול הקוד. \"שונה בהתנהגות\" הוא המקרה המסוכן: שני פקדים שנראים אותו דבר ונותנים תוצאה שונה.", ""]
    for index, cluster in enumerate(sort_clusters(real), 1):
        out += [f"### {index}. {cell(cluster.get('name'))}", "",
                f"**הפסיקה:** {cell(cluster.get('verdict'))} · **סיכון באיחוד:** {cell(cluster.get('risk'))}", "",
                cell(cluster.get("explanation")), ""]
        if cluster.get("differences"):
            out += ["ההבדלים שנמצאו:"] + [f"- {cell(item)}" for item in cluster["differences"]] + [""]
        out += ["| כיתוב | איפה | אזור | פונקציה |", "|---|---|---|---|"]
        for member in cluster.get("members", []):
            out.append(f"| {cell(member.get('label'))} | {cell(member.get('where'))} | {cell(member.get('system'))} | {cell(member.get('handler'))} |")
        out += ["", f"**מה להשאיר:** {cell(cluster.get('keep'))}", "", f"**מה עלול להישבר:** {cell(cluster.get('risk_reason'))}", ""]

    not_dups = [c for c in clusters if c.get("verdict") == "לא כפילות"]
    if not_dups:
        out += ["## נראו כמו כפילות, ונמצא שאינן", ""]
        for cluster in not_dups:
            out.append(f"- **{cell(cluster.get('name'))}**: {cell(cluster.get('explanation'))}")
        out.append("")

    out += build_views(views)

    out += ["## המלאי המלא, לפי אזור", ""]
    for system, items in sorted(by_system.items(), key=lambda pair: -len(pair[1])):
        out += [f"### {system} ({len(items)})", "",
                "| כיתוב | מה עושה | סוג | השפעה על הטקסט | מתי זמין | איפה | פונקציה |", "|---|---|---|---|---|---|---|"]
        for row in sorted(items, key=lambda r: (str(r.get("file")), int(r.get("line") or 0) if str(r.get("line") or "").isdigit() else 0)):
            out.append(f"| {cell(row.get('label'))} | {cell(row.get('what'))} | {cell(row.get('kind'))} | {cell(row.get('effect'))} | "
                       f"{cell(row.get('shown_when'))} | {where(row)} | {cell(row.get('handler'))} |")
        out.append("")
    return "\n".join(out) + "\n"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--parts", required=True, help="התיקייה עם קובצי המיפוי")
    parser.add_argument("--clusters", required=True, help="קובץ JSON עם הכפילויות שנבדקו (המפתח clusters)")
    parser.add_argument("--out", required=True, help="נתיב המסמך")
    parser.add_argument("--data", help="נתיב לקובץ נתונים מאוחד (לא חובה)")
    parser.add_argument("--views", help="קובץ JSON עם מיפוי התצוגות (לא חובה)")
    args = parser.parse_args()

    rows, broken = read_parts(args.parts)
    before = len(rows)
    rows = drop_overlap(rows)
    result = json.load(io.open(args.clusters, encoding="utf-8"))
    clusters = result.get("clusters", [])
    views = json.load(io.open(args.views, encoding="utf-8")) if args.views else None
    text = build(rows, clusters, broken, result.get("failed_parts", []), views, result.get("unverified_clusters", []))
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    io.open(args.out, "w", encoding="utf-8", newline="\n").write(text)
    if args.data:
        json.dump({"functions": rows, "clusters": clusters, "views": views},
                  io.open(args.data, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"נכתב {args.out}: {len(rows)} פונקציות (הוסרו {before - len(rows)} רישומים כפולים מחפיפה), {len(clusters)} קבוצות כפילות."
          + (f" קבצים פגומים: {', '.join(broken)}" if broken else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
