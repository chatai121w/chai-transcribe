# -*- coding: utf-8 -*-
"""דוח התקדמות של האימון — דף בעברית, מימין לשמאל, שמתעדכן מעצמו.

לוח המסופים אינו יודע להציג עברית: האותיות מופיעות בסדר הפוך. לכן הדוח מוגש
כדף אינטרנט מקומי, שהדפדפן מציג נכון. הדף קורא את קובצי הריצה בלבד, ואינו נוגע
בתהליך האימון — אפשר להפעיל ולסגור אותו בכל רגע בלי להשפיע על האימון.

שימוש:
    python scripts/training_report.py            # מגיש את הדוח בכתובת http://127.0.0.1:8765
    python scripts/training_report.py --once     # כותב את הדוח לקובץ בתיקיית הריצה ויוצא
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JOBS_DIR = os.path.join(HERE, "server", "lora_runs", "jobs")

STATUS_NAMES = {
    "preparing": ("מתכונן", "wait"), "training": ("מאמן", "run"), "merging": ("ממזג את התוספת למנוע", "run"),
    "converting": ("ממיר לצורה שהשרת מריץ", "run"), "done": ("הסתיים בהצלחה", "good"),
    "failed": ("נפל", "bad"),
}
LOG_LINE = re.compile(r"PROGRESS \[(\d\d:\d\d:\d\d)\] ([^\r\n]*)")
NUMBER = r"([0-9.]+(?:e-?\d+)?)"


def parse_log(text: str) -> list[tuple[str, str]]:
    """שורות ההתקדמות מתוך יומן האימון: (שעה, הודעה). שורות אחרות מדולגות."""
    return [(clock, message.strip()) for clock, message in LOG_LINE.findall(text or "")]


def measurements(lines: list[tuple[str, str]]) -> list[dict]:
    """המדידות על קטעי הבדיקה, לפי הסדר: לפני האימון, ואחרי כל מעבר."""
    rows, seen = [], set()
    for clock, message in lines:
        found = re.search(rf"eval_loss={NUMBER} eval_wer={NUMBER} eval_cer={NUMBER}", message)
        if not found:
            continue
        key = (found.group(1), found.group(2))
        if key in seen:                                   # המדידה הסופית חוזרת על האחרונה
            continue
        seen.add(key)
        rows.append({"clock": clock[:5], "loss": float(found.group(1)),
                     "wer": float(found.group(2)), "cer": float(found.group(3))})
    for index, row in enumerate(rows):
        row["name"] = "לפני האימון" if index == 0 else f"אחרי מעבר {index}"
    return rows


def seconds_per_step(lines: list[tuple[str, str]], every: int = 10) -> float | None:
    """קצב האימון, לפי הפרש הזמן בין דיווחי השגיאה האחרונים (דיווח כל עשרה צעדים)."""
    stamps = []
    for clock, message in lines:
        if message.startswith("Training started") or message.startswith("Resuming"):
            stamps = []                                   # ריצה חדשה: לא למדוד על פני ההפסקה
        elif message.startswith("loss="):
            hours, minutes, seconds = (int(part) for part in clock.split(":"))
            stamps.append(hours * 3600 + minutes * 60 + seconds)
    gaps = [(later - earlier) % 86400 for earlier, later in zip(stamps, stamps[1:])]
    gaps = [gap for gap in gaps[-6:] if 0 < gap < 3600]
    return sum(gaps) / len(gaps) / every if gaps else None


def translate(message: str) -> str:
    """הודעת יומן באנגלית ← משפט בעברית. הודעה לא מוכרת מוחזרת ריקה, ואינה מוצגת."""
    rules = [
        (r"Job '.*' starting", "הריצה התחילה"),
        (r"Loaded (\d+) valid", lambda m: f"נטענו {m.group(1)} קטעי אימון"),
        (r"Loading base model", "טוען את המנוע"),
        (r"Memory-saving mode", "מצב חיסכון בזיכרון הכרטיס פעיל"),
        (r"Time marks: (\d+) of (\d+)", lambda m: f"{m.group(1)} מתוך {m.group(2)} קטעים נלמדים עם סימוני זמן"),
        (r"Running baseline evaluation", "מודד את המצב שלפני האימון"),
        (rf"Baseline\s+WER={NUMBER}%", lambda m: f"שיעור השגיאה לפני האימון: {float(m.group(1)):.2f}%"),
        (r"Resuming from checkpoint-(\d+)", lambda m: f"ממשיך מנקודת הביניים של צעד {m.group(1)}"),
        (r"Training started — (\d+) steps", lambda m: f"האימון התחיל — {m.group(1)} צעדים מתוכננים"),
        (r"Stopping gracefully at step (\d+)", lambda m: f"עצירה מסודרת בצעד {m.group(1)}"),
        (r"Training loop finished", "האימון עצמו הסתיים"),
        (r"Running final evaluation", "מודד את המצב שאחרי האימון"),
        (rf"Final\s+WER={NUMBER}%", lambda m: f"שיעור השגיאה אחרי האימון: {float(m.group(1)):.2f}%"),
        (rf"eval_loss={NUMBER} eval_wer={NUMBER}", lambda m: f"מדידה על קטעי הבדיקה: שגיאה {float(m.group(2)):.2f}%"),
        (r"LoRA adapter saved", "התוספת נשמרה"),
        (r"Merging LoRA", "ממזג את התוספת למנוע"),
        (r"Converting merged model", "ממיר לצורה שהשרת מריץ"),
        (r"CT2 model ready", "המנוע החדש מוכן"),
        (r"Job complete", "הריצה הסתיימה בהצלחה"),
        (r"FAILED: (.*)", lambda m: "נפילה: " + explain_error(m.group(1))),
    ]
    for pattern, answer in rules:
        found = re.search(pattern, message)
        if found:
            return answer(found) if callable(answer) else answer
    return ""


def explain_error(error: str) -> str:
    text = (error or "").lower()
    if "unable to allocate" in text or "memoryerror" in text:
        return "הזיכרון של המחשב אזל לרגע (לרוב כי הכונן הראשי מלא או שתוכנה אחרת תפסה זיכרון)"
    if "out of memory" in text:
        return "הזיכרון של כרטיס המסך לא הספיק"
    if "no space left" in text or "not enough space" in text:
        return "הכונן מלא"
    return (error or "סיבה לא ידועה")[:160]


def finish_estimate(progress: dict, rate: float | None, now: dt.datetime) -> str:
    step, total = progress.get("current_step") or 0, progress.get("total_steps") or 0
    if progress.get("status") != "training" or not rate or not total or step >= total:
        return ""
    done_at = now + dt.timedelta(seconds=(total - step) * rate)
    return f"{done_at:%H:%M}"


def script_note(note: dict | None, now_ts: float, fresh_seconds: float = 400) -> str:
    """המשפט האחרון שתסריט הלילה אמר — רק אם הוא טרי. משפט ישן אינו מוצג, כי
    פירושו שהתסריט כבר אינו רץ."""
    if not note or not note.get("text"):
        return ""
    return str(note["text"]) if now_ts - float(note.get("time") or 0) <= fresh_seconds else ""


def build_report(job: str, progress: dict, log_text: str, machine: dict, now: dt.datetime,
                 note: str = "") -> str:
    """הדף כולו. פונקציה טהורה: מקבלת את הנתונים ומחזירה את הדף, בלי לקרוא דבר בעצמה."""
    lines = parse_log(log_text)
    rows = measurements(lines)
    rate = seconds_per_step(lines)
    name, tone = STATUS_NAMES.get(str(progress.get("status")), ("לא ידוע", "wait"))
    waiting = note.startswith("ממתין")
    if waiting:                       # התסריט חי וממתין למקום — זה המצב האמיתי, לא "נפל"
        name, tone = "ממתין שיתפנה מקום, וימשיך לבד מנקודת הביניים", "wait"
    step, total = progress.get("current_step") or 0, progress.get("total_steps") or 0
    percent = min(100.0, 100.0 * step / total) if total else 0.0
    estimate = finish_estimate(progress, rate, now)

    cells = [("מצב", name), ("צעד", f"{step} מתוך {total}" if total else "—"),
             ("מעבר על החומר", f"{float(progress.get('current_epoch') or 0):.2f}"),
             ("קצב", f"{rate:.1f} שניות לצעד" if rate else "—"),
             ("סיום משוער של האימון", estimate or "—")]
    facts = "".join(f"<div class='fact'><span>{html.escape(label)}</span><b>{html.escape(value)}</b></div>"
                    for label, value in cells)

    table = ""
    if rows:
        first = rows[0]["wer"]
        body = ""
        for row in rows:
            change = row["wer"] - first
            mark = "" if row is rows[0] else (f"<span class='{'good' if change < 0 else 'bad'}'>"
                                             f"{change:+.2f} נקודות</span>")
            body += (f"<tr><td>{html.escape(row['name'])}</td><td>{row['clock']}</td>"
                     f"<td><b>{row['wer']:.2f}%</b></td><td>{mark}</td><td>{row['loss']:.3f}</td></tr>")
        table = ("<h2>המדידות על קטעי הבדיקה</h2><p class='note'>102 קטעים משיעורים שאינם משתתפים באימון. "
                 "שיעור שגיאה נמוך יותר = טוב יותר.</p><div class='scroll'><table><thead><tr><th>מתי</th><th>שעה</th>"
                 "<th>שיעור שגיאה במילים</th><th>שינוי מההתחלה</th><th>מדד פנימי</th></tr></thead>"
                 f"<tbody>{body}</tbody></table></div>")

    warnings = ""
    disk = machine.get("disk_free_gb")
    if disk is not None and disk < 5:
        warnings += (f"<p class='alert'>בכונן הראשי נשארו {disk:.1f} גיגה בלבד. כשהכונן מתמלא האימון נופל, "
                     "ותוכנות אחרות עלולות ליפול איתו.</p>")
    if note:
        warnings += f"<p class='info'>תסריט האימון: {html.escape(note)}</p>"
    if progress.get("status") == "failed" and not waiting:
        warnings += f"<p class='alert'>האימון נפל: {html.escape(explain_error(str(progress.get('error'))))}.</p>"

    state = [("כרטיס המסך", f"{machine.get('gpu_power', '—')} ואט · {machine.get('gpu_clock', '—')} מגהרץ · "
                            f"עומס {machine.get('gpu_util', '—')}%"),
             ("זיכרון פנוי בכרטיס", f"{machine.get('gpu_free', '—')} מגה"),
             ("זיכרון פנוי במחשב", f"{machine.get('ram_free_gb', '—')} גיגה"),
             ("מקום פנוי בכונן הראשי", f"{disk:.1f} גיגה" if disk is not None else "—"),
             ("סוללה", f"{machine.get('battery', '—')}%")]
    machine_html = "".join(f"<div class='fact'><span>{html.escape(label)}</span><b>{html.escape(str(value))}</b></div>"
                           for label, value in state)

    events = [(clock, translate(message)) for clock, message in lines]
    events = [(clock, text) for clock, text in events if text][-14:]
    events_html = "".join(f"<li><time>{clock[:5]}</time> {html.escape(text)}</li>" for clock, text in reversed(events))

    return f"""<!doctype html>
<html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="30">
<title>דוח אימון</title>
<style>
:root {{ --bg:#f6f4ef; --card:#fffdf8; --fg:#23211c; --dim:#6c675c; --line:#e2ddd0; --accent:#8a5a12;
        --good:#1f7a43; --bad:#b3261e; --run:#1d5fa8; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#1a1915; --card:#24221d; --fg:#ece8de; --dim:#a39d8f;
        --line:#3a372f; --accent:#e0b060; --good:#6fcf97; --bad:#f28b82; --run:#8ab4f8; color-scheme:dark; }} }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--bg); color:var(--fg); font:16px/1.6 "Segoe UI",Arial,sans-serif;
       padding:24px max(16px, env(safe-area-inset-right)) 40px max(16px, env(safe-area-inset-left)); }}
main {{ max-width:860px; margin:0 auto; display:flex; flex-direction:column; gap:18px; }}
h1 {{ margin:0; font-size:26px; }} h2 {{ margin:0 0 6px; font-size:18px; }}
.sub {{ color:var(--dim); font-size:14px; }}
section {{ background:var(--card); border:1px solid var(--line); border-radius:12px; padding:18px; }}
.pill {{ display:inline-block; padding:2px 12px; border-radius:99px; font-weight:600; font-size:15px;
        border:1px solid currentColor; }}
.pill.run {{ color:var(--run); }} .pill.good {{ color:var(--good); }} .pill.bad {{ color:var(--bad); }}
.pill.wait {{ color:var(--dim); }}
.bar {{ height:14px; background:var(--line); border-radius:99px; overflow:hidden; margin:12px 0 4px; }}
.bar i {{ display:block; height:100%; width:{percent:.1f}%; background:var(--accent); }}
.facts {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:10px; }}
.fact {{ display:flex; flex-direction:column; }} .fact span {{ color:var(--dim); font-size:13px; }}
.fact b {{ font-size:17px; font-variant-numeric:tabular-nums; }}
.scroll {{ overflow-x:auto; }} table {{ border-collapse:collapse; width:100%; }}
th,td {{ text-align:right; padding:7px 10px; border-bottom:1px solid var(--line); white-space:nowrap;
        font-variant-numeric:tabular-nums; }}
th {{ color:var(--dim); font-weight:600; font-size:13px; }}
.good {{ color:var(--good); }} .bad {{ color:var(--bad); }} .note {{ color:var(--dim); font-size:14px; margin:0 0 8px; }}
.info {{ margin:0 0 8px; padding:10px 14px; border-radius:8px; border:1px solid var(--run); color:var(--run); }}
.alert {{ margin:0 0 8px; padding:10px 14px; border-radius:8px; border:1px solid var(--bad); color:var(--bad); }}
ul {{ list-style:none; margin:0; padding:0; }} li {{ padding:4px 0; border-bottom:1px solid var(--line); }}
li:last-child {{ border:0; }} time {{ color:var(--dim); font-variant-numeric:tabular-nums; margin-inline-end:8px; }}
</style></head><body><main>
<header><h1>דוח אימון המנוע</h1>
<div class="sub">ריצה {html.escape(job)} · עודכן ב-{now:%H:%M:%S} · הדף מתרענן כל חצי דקה</div></header>
{f"<section>{warnings}</section>" if warnings else ""}
<section><span class="pill {tone}">{html.escape(name)}</span>
<div class="bar"><i></i></div><div class="sub">{percent:.0f}% מהצעדים המתוכננים</div>
<div class="facts" style="margin-top:12px">{facts}</div></section>
{f"<section>{table}</section>" if table else ""}
<section><h2>מצב המחשב עכשיו</h2><div class="facts">{machine_html}</div></section>
<section><h2>מה קרה, מהחדש לישן</h2><ul>{events_html or "<li>עדיין אין אירועים</li>"}</ul></section>
</main></body></html>"""


# ── קריאת הנתונים ─────────────────────────────────────────────────────

def latest_job() -> str | None:
    if not os.path.isdir(JOBS_DIR):
        return None
    jobs = [name for name in os.listdir(JOBS_DIR) if os.path.isfile(os.path.join(JOBS_DIR, name, "progress.json"))]
    return max(jobs, key=lambda name: os.path.getmtime(os.path.join(JOBS_DIR, name, "progress.json"))) if jobs else None


def machine_state() -> dict:
    state: dict = {"disk_free_gb": shutil.disk_usage(HERE).free / 2 ** 30}
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free,power.draw,clocks.gr,utilization.gpu",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=15).stdout
        free, power, clock, util = (part.strip() for part in out.splitlines()[0].split(","))
        state.update(gpu_free=free, gpu_power=f"{float(power):.0f}", gpu_clock=clock, gpu_util=util)
    except Exception:
        pass
    try:
        import psutil
        state["ram_free_gb"] = f"{psutil.virtual_memory().available / 2 ** 30:.1f}"
        battery = psutil.sensors_battery()
        if battery:
            state["battery"] = f"{battery.percent:.0f}"
    except Exception:
        pass
    return state


def current_report(job: str | None = None) -> str:
    job = job or latest_job()
    if not job:
        return build_report("—", {}, "", machine_state(), dt.datetime.now())
    folder = os.path.join(JOBS_DIR, job)
    try:
        progress = json.load(io.open(os.path.join(folder, "progress.json"), encoding="utf-8"))
    except Exception:
        progress = {}
    try:
        log_text = io.open(os.path.join(folder, "stdout.log"), encoding="utf-8", errors="replace").read()
    except OSError:
        log_text = ""
    try:
        note = json.load(io.open(os.path.join(folder, "night_status.json"), encoding="utf-8"))
    except Exception:
        note = None
    now = dt.datetime.now()
    return build_report(job, progress, log_text, machine_state(), now, script_note(note, now.timestamp()))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--job", default="", help="שם הריצה (ברירת מחדל: האחרונה)")
    parser.add_argument("--once", action="store_true", help="לכתוב את הדוח לקובץ בתיקיית הריצה ולצאת")
    args = parser.parse_args()

    if args.once:
        job = args.job or latest_job()
        if not job:
            print("no job found")
            return 2
        path = os.path.join(JOBS_DIR, job, "דוח-התקדמות.html")
        with io.open(path, "w", encoding="utf-8") as handle:
            handle.write(current_report(job))
        print(path)
        return 0

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):                                  # noqa: N802
            body = current_report(args.job or None).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):                         # בלי רעש במסוף
            pass

    print(f"report: http://127.0.0.1:{args.port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
