# -*- coding: utf-8 -*-
"""דף השוואה בשמיעה לשיעור אחד בכמה מנועים (ובשירותים חיצוניים), וספירה מההחלטות.

נכתב 05.12.2026, לשיעור של הרב זילברמן: אין "טקסט נכון" לשיעור חדש, ולכן אי אפשר לומר
מי מדויק יותר. במקום לנחש, מסמנים רק את המקומות שבהם הנוסחים חלוקים, ואדם מכריע בשמיעה.
מילה שכל הנוסחים כתבו זהה (בלי פיסוק וניקוד) אינה מוצגת — שם כולם נספרים כצודקים.

תיקייה אחת לשיעור, ובה:
  <שם>.json   תוצאה של השרת (text + wordTimings) — לכל מנוע
  <שם>.txt    טקסט חיצוני בלי זמנים (מילאי וכדומה)
  audio.mp3 / --audio  ההקלטה שהדף משמיע

    python scripts/listen_compare.py --dir <תיקייה> --main מאומן-שני --audio קובץ.mp3 --until 2040
    python scripts/listen_compare.py --dir <תיקייה> --score החלטות.json
"""
from __future__ import annotations

import argparse
import difflib
import glob
import html
import io
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "server"))
from second_witness import bare  # noqa: E402

GAP = 2          # הבדלים שקרובים עד 2 מילים מתאחדים למקום אחד
CONTEXT = 5      # מילים לפני ואחרי, להקשר


def norm(word: str) -> str:
    return bare(word).replace("״", "").replace('"', "").replace("׳", "").replace("'", "").replace("-", "")


def load_versions(folder: str, until: float) -> tuple[dict, dict]:
    """מילים לכל נוסח, וזמנים למי שיש לו."""
    words, times = {}, {}
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        name = os.path.splitext(os.path.basename(path))[0]
        if name.startswith("החלטות"):
            continue
        data = json.load(io.open(path, encoding="utf-8"))
        timed = [w for w in data.get("wordTimings") or [] if (w.get("start") or 0) < until]
        if not timed:
            continue
        kept = [(w["word"].strip(), w["start"], w["end"]) for w in timed if norm(w["word"])]
        words[name] = [k[0] for k in kept]
        times[name] = [(k[1], k[2]) for k in kept]
    for path in sorted(glob.glob(os.path.join(folder, "*.txt"))):
        name = os.path.splitext(os.path.basename(path))[0]
        text = io.open(path, encoding="utf-8").read()
        words[name] = [w for w in text.split() if norm(w)]
    return words, times


def boundary_map(main: list[str], other: list[str]) -> tuple[list, list]:
    """מיפוי גבולות בין הנוסח הראשי לנוסח אחר, ורשימת טווחים שונים בנוסח הראשי."""
    matcher = difflib.SequenceMatcher(None, [norm(w) for w in main], [norm(w) for w in other], autojunk=False)
    bmap: list = [None] * (len(main) + 1)
    ranges = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for i in range(i1, i2 + 1):
                bmap[i] = j1 + (i - i1)
        else:
            if bmap[i1] is None:
                bmap[i1] = j1
            bmap[i2] = j2
            # הוספה (בלי מילים בנוסח הראשי) — המקום כולל את השכנים, כדי שיהיה מה לשמוע
            ranges.append((max(0, i1 - 1), min(len(main), i2 + 1)) if i1 == i2 else (i1, i2))
    return bmap, ranges


def merge(ranges: list[tuple[int, int]]) -> list[list[int]]:
    spots: list[list[int]] = []
    for a, b in sorted(ranges):
        if spots and a <= spots[-1][1] + GAP:
            spots[-1][1] = max(spots[-1][1], b)
        else:
            spots.append([a, b])
    return spots


def build(folder: str, main_name: str, audio: str, until: float) -> str:
    words, times = load_versions(folder, until)
    if main_name not in times:
        raise SystemExit(f"אין זמנים לנוסח הראשי {main_name}")
    main = words[main_name]
    maps, all_ranges = {}, []
    for name, other in words.items():
        if name == main_name:
            continue
        bmap, ranges = boundary_map(main, other)
        maps[name] = bmap
        all_ranges += ranges
    spots = merge(all_ranges)
    # גבולות המקומות חייבים ליפול על מילים זהות בכל הנוסחים; אם לא — מרחיבים
    changed = True
    while changed:
        changed = False
        for spot in spots:
            for bmap in maps.values():
                while spot[0] > 0 and bmap[spot[0]] is None:
                    spot[0] -= 1
                    changed = True
                while spot[1] < len(main) and bmap[spot[1]] is None:
                    spot[1] += 1
                    changed = True
        spots = merge([tuple(s) for s in spots])

    names = [main_name] + [n for n in words if n != main_name]
    rows = []
    main_times = times[main_name]
    for index, (a, b) in enumerate(spots):
        variants: dict[str, dict] = {}
        for name in names:
            if name == main_name:
                text = " ".join(main[a:b])
            else:
                text = " ".join(words[name][maps[name][a]:maps[name][b]])
            key = " ".join(norm(w) for w in text.split())
            entry = variants.setdefault(key, {"text": text, "who": []})
            entry["who"].append(name)
        start = max(0.0, main_times[a][0] - 1.2) if a < len(main_times) else main_times[-1][0]
        end = main_times[min(b, len(main_times)) - 1][1] + 0.8
        rows.append({"id": index, "a": a, "b": b, "start": round(start, 2), "end": round(end, 2),
                     "before": " ".join(main[max(0, a - CONTEXT):a]), "after": " ".join(main[b:b + CONTEXT]),
                     "variants": list(variants.values())})

    data = {"names": names, "main": main_name, "audio": audio, "total_words": len(main),
            "words_in_spots": sum(b - a for a, b in spots), "spots": rows,
            "pairwise": pairwise(words, names)}
    with io.open(os.path.join(folder, "השוואה.json"), "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
    page = os.path.join(folder, "השוואה-בשמיעה.html")
    with io.open(page, "w", encoding="utf-8") as handle:
        handle.write(render(data))
    return page


def pairwise(words: dict, names: list[str]) -> dict:
    """כמה אחוז מהמילים זהים בין כל שני נוסחים (בלי שמיעה — רק כמה הם דומים)."""
    out = {}
    for x in names:
        for y in names:
            if x >= y:
                continue
            matcher = difflib.SequenceMatcher(None, [norm(w) for w in words[x]], [norm(w) for w in words[y]],
                                              autojunk=False)
            same = sum(block.size for block in matcher.get_matching_blocks())
            out[f"{x}|{y}"] = round(100 * 2 * same / (len(words[x]) + len(words[y])), 1)
    return out


def render(data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return PAGE.replace("__DATA__", payload).replace("__AUDIO__", html.escape(data["audio"]))


def edit_distance(x: list[str], y: list[str]) -> int:
    row = list(range(len(y) + 1))
    for i, a in enumerate(x, 1):
        prev, row[0] = row[0], i
        for j, b in enumerate(y, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (a != b))
    return row[-1]


def score(folder: str, decisions_path: str) -> None:
    data = json.load(io.open(os.path.join(folder, "השוואה.json"), encoding="utf-8"))
    decisions = json.load(io.open(decisions_path, encoding="utf-8"))
    chosen = decisions.get("decisions", decisions)
    spots = {str(s["id"]): s for s in data["spots"]}
    decided = [(spots[k], v) for k, v in chosen.items() if k in spots and v is not None and v != "unclear"]
    if not decided:
        print("אין החלטות")
        return
    ref_words = 0
    errors = {name: 0 for name in data["names"]}
    wins = {name: 0 for name in data["names"]}
    for spot, truth in decided:
        truth_words = [norm(w) for w in str(truth).split()]
        ref_words += len(truth_words)
        for variant in spot["variants"]:
            mine = [norm(w) for w in variant["text"].split()]
            dist = edit_distance(mine, truth_words)
            for name in variant["who"]:
                errors[name] += dist
                wins[name] += dist == 0
    share = len(decided) / len(data["spots"])
    agreed = data["total_words"] - data["words_in_spots"]
    # הערכה לשיעור כולו: המילים המוסכמות + המקומות שהוכרעו, מוכפלים לפי החלק שנבדק
    est_ref = agreed + ref_words / share
    print(f"הוכרעו {len(decided)} מתוך {len(data['spots'])} מקומות ({share:.0%}). מילים מוסכמות: {agreed:,}")
    print(f"{'נוסח':<14} {'צדק במקומות':>12} {'שגיאות':>8} {'דיוק משוער לכל הקטע':>20}")
    for name in sorted(data["names"], key=lambda n: errors[n]):
        est_errors = errors[name] / share
        print(f"{name:<14} {wins[name]:>12} {errors[name]:>8} {100 * (1 - est_errors / est_ref):>19.2f}%")


PAGE = r"""<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>השוואה בשמיעה</title>
<style>
:root{--bg:#f7f5f0;--card:#fff;--fg:#222;--muted:#6b6b6b;--accent:#8a5a00;--ok:#1f7a3a;--line:#e2ddd2}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 system-ui,"Segoe UI",Arial,sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--card);border-bottom:1px solid var(--line);padding:10px 16px}
header h1{margin:0 0 6px;font-size:19px}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
button,select{font:inherit;padding:5px 10px;border:1px solid var(--line);border-radius:8px;background:#fff;cursor:pointer}
button.primary{background:var(--accent);color:#fff;border-color:var(--accent)}
main{max-width:980px;margin:0 auto;padding:12px 16px 80px}
.spot{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin:10px 0}
.spot.done{border-color:var(--ok);box-shadow:inset 3px 0 0 var(--ok)}
.ctx{color:var(--muted)} .ctx b{color:var(--fg);background:#fff3cf;padding:0 3px;border-radius:4px}
.opts{display:flex;flex-direction:column;gap:6px;margin-top:8px}
label.opt{display:flex;gap:8px;align-items:baseline;padding:6px 8px;border:1px solid var(--line);border-radius:8px;cursor:pointer}
label.opt:has(input:checked){border-color:var(--ok);background:#eef8f0}
.who{font-size:13px;color:var(--muted);margin-inline-start:auto;white-space:nowrap}
.top{display:flex;gap:8px;align-items:center;justify-content:space-between}
.num{font-size:13px;color:var(--muted)}
input[type=text]{font:inherit;flex:1;padding:4px 8px;border:1px solid var(--line);border-radius:6px}
table{border-collapse:collapse;font-size:14px;margin:6px 0} td,th{border:1px solid var(--line);padding:3px 8px}
details{margin:6px 0}
</style></head><body>
<header><h1>השוואה בשמיעה — רק המקומות שבהם הנוסחים חלוקים</h1>
<audio id="player" src="__AUDIO__" preload="auto" controls style="width:100%"></audio>
<div class="bar">
 <span id="progress"></span>
 <select id="order"><option value="seq">לפי הסדר</option><option value="rand">מדגם אקראי (מספיק כ-100)</option></select>
 <button id="next">למקום הבא שלא הוכרע</button>
 <button class="primary" id="save">שמור החלטות לקובץ</button>
</div></header>
<main>
<details><summary>כמה הנוסחים דומים זה לזה (בלי שמיעה)</summary><div id="pairs"></div>
<p class="num">מילים שכל הנוסחים כתבו זהה אינן מוצגות — שם כולם נספרים כצודקים.</p></details>
<div id="list"></div></main>
<script>
const DATA = __DATA__;
const KEY = "listen-compare:" + DATA.audio;
let saved = {}; try { saved = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) {}
const player = document.getElementById("player");
let stopAt = null;
player.addEventListener("timeupdate", () => { if (stopAt !== null && player.currentTime >= stopAt) { player.pause(); stopAt = null; } });
function play(spot) { player.currentTime = spot.start; stopAt = spot.end; player.play(); }
function persist() { try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch (e) {} progress(); }
function progress() {
  const done = Object.keys(saved).filter(k => saved[k] !== null).length;
  document.getElementById("progress").textContent = `הוכרעו ${done} מתוך ${DATA.spots.length} מקומות`;
}
function pairsTable() {
  const n = DATA.names; let h = "<table><tr><th></th>" + n.map(x => `<th>${x}</th>`).join("") + "</tr>";
  for (const a of n) { h += `<tr><th>${a}</th>`; for (const b of n) {
    const k = a < b ? a + "|" + b : b + "|" + a; h += `<td>${a === b ? "—" : (DATA.pairwise[k] ?? "") + "%"}</td>`; }
    h += "</tr>"; }
  document.getElementById("pairs").innerHTML = h + "</table>";
}
function order() {
  const list = DATA.spots.slice();
  if (document.getElementById("order").value === "rand") {
    let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    for (let i = list.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [list[i], list[j]] = [list[j], list[i]]; }
  }
  return list;
}
function esc(s) { return s.replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c])); }
function draw() {
  const box = document.getElementById("list"); box.innerHTML = "";
  for (const spot of order()) {
    const div = document.createElement("div"); div.className = "spot" + (saved[spot.id] != null ? " done" : "");
    div.id = "s" + spot.id;
    const mm = Math.floor(spot.start / 60), ss = String(Math.floor(spot.start % 60)).padStart(2, "0");
    let h = `<div class="top"><button data-play>▶ השמע (${mm}:${ss})</button><span class="num">מקום ${spot.id + 1}</span></div>`;
    h += `<div class="ctx">${esc(spot.before)} <b>…</b> ${esc(spot.after)}</div><div class="opts">`;
    spot.variants.forEach((v, i) => {
      const val = v.text; const checked = saved[spot.id] === val ? "checked" : "";
      h += `<label class="opt"><input type="radio" name="r${spot.id}" value="${i}" ${checked}><span>${esc(v.text) || "<i>(כלום — המילים לא נאמרו)</i>"}</span><span class="who">${v.who.join(" · ")}</span></label>`;
    });
    const custom = saved[spot.id] != null && saved[spot.id] !== "unclear" && !spot.variants.some(v => v.text === saved[spot.id]) ? saved[spot.id] : "";
    h += `<label class="opt"><input type="radio" name="r${spot.id}" value="custom" ${custom ? "checked" : ""}><span>אחר:</span><input type="text" value="${esc(custom)}" placeholder="מה נאמר באמת"></label>`;
    h += `<label class="opt"><input type="radio" name="r${spot.id}" value="unclear" ${saved[spot.id] === "unclear" ? "checked" : ""}><span>לא שומעים ברור — לדלג</span></label></div>`;
    div.innerHTML = h;
    div.querySelector("[data-play]").onclick = () => play(spot);
    const text = div.querySelector("input[type=text]");
    div.querySelectorAll("input[type=radio]").forEach(r => r.onchange = () => {
      saved[spot.id] = r.value === "custom" ? (text.value.trim() || null) : r.value === "unclear" ? "unclear" : spot.variants[+r.value].text;
      div.classList.toggle("done", saved[spot.id] != null); persist();
    });
    text.oninput = () => { div.querySelector('input[value=custom]').checked = true; saved[spot.id] = text.value.trim() || null; persist(); };
    box.appendChild(div);
  }
}
document.getElementById("order").onchange = draw;
document.getElementById("next").onclick = () => {
  const s = order().find(x => saved[x.id] == null); if (!s) return;
  document.getElementById("s" + s.id).scrollIntoView({ block: "center" }); play(s);
};
document.getElementById("save").onclick = () => {
  const blob = new Blob([JSON.stringify({ audio: DATA.audio, decisions: saved }, null, 1)], { type: "application/json" });
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "החלטות-השוואה.json"; a.click();
};
pairsTable(); draw(); progress();
</script></body></html>"""


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", required=True)
    parser.add_argument("--main", default="מאומן-שני", help="הנוסח שהדף מציג כבסיס (חייבים לו זמנים)")
    parser.add_argument("--audio", default="audio.mp3", help="קובץ השמע, יחסית לתיקייה")
    parser.add_argument("--until", type=float, default=1e9, help="רק מילים שמתחילות לפני השנייה הזאת")
    parser.add_argument("--score", help="קובץ ההחלטות שהדף שמר")
    args = parser.parse_args()
    if args.score:
        score(args.dir, args.score)
        return 0
    page = build(args.dir, args.main, args.audio, args.until)
    data = json.load(io.open(os.path.join(args.dir, "השוואה.json"), encoding="utf-8"))
    print(f"נבנה: {page}")
    print(f"נוסחים: {', '.join(data['names'])} | מילים: {data['total_words']:,} | "
          f"מקומות לבדיקה: {len(data['spots'])} ({data['words_in_spots']:,} מילים)")
    for pair, value in sorted(data["pairwise"].items(), key=lambda kv: -kv[1]):
        print(f"  {pair.replace('|', ' מול ')}: {value}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
