# -*- coding: utf-8 -*-
"""דף בדיקה בשמיעה לנוסח המאוחד של שיעור מבחן, ובניית "הטקסט הנכון" מההחלטות.

הנוסח המאוחד (gold_merge.py) הוא טיוטה של מודל שפה שלא שמע את ההקלטה. כאן מסומנים
המקומות שבהם יש ספק, ואדם מכריע בהם בשמיעה:
  * המודל עצמו סימן ספק;
  * הנוסח המאוחד שונה מטקסט המאגר;
  * שני המודלים המאחדים (שני מודלים שונים) לא הסכימו;
  * מקומות אקראיים שבהם כולם הסכימו — לבדיקת אמינות: כמה טעויות נשארו גם שם.

    python scripts/gold_review.py --lesson general_151849          בונה את הדף
    python scripts/gold_review.py --lesson general_151849 --apply החלטות.json
                                    בונה את הטקסט הנכון מקובץ ההחלטות שהדף הוריד
"""
from __future__ import annotations

import argparse
import difflib
import html
import io
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "server"))
from second_witness import bare  # noqa: E402

LESSONS = os.path.join(HERE, "benchmark_private", "daf-yomi")
GOLD = os.path.join(HERE, "benchmark_private", "gold")
MAIN_MODEL = "claude-fable-5-2"
SECOND_MODEL = "claude-opus-5-5"
SPOT_SHARE = 0.01            # אחוז המילים ה"בטוחות" שנבדקות באקראי
MERGE_GAP = 2                 # ספקות שקרובים עד 2 מילים מתאחדים למקום אחד


def load(path: str) -> dict | None:
    return json.load(io.open(path, encoding="utf-8")) if os.path.exists(path) else None


def norm(word: str) -> str:
    return bare(word).replace("״", "").replace('"', "").replace("׳", "").replace("'", "")


def differing(main: list[str], other: list[str]) -> list[tuple[int, int, str]]:
    """המקומות בנוסח הראשי שבהם נוסח אחר שונה: (התחלה, סוף, הנוסח האחר)."""
    matcher = difflib.SequenceMatcher(None, [norm(w) for w in main], [norm(w) for w in other], autojunk=False)
    spots = []
    for op, a1, a2, b1, b2 in matcher.get_opcodes():
        if op == "equal":
            continue
        if a1 == a2:                                   # תוספת בנוסח האחר: נצמדת למילה שלפניה
            a1, a2 = max(0, a1 - 1), max(1, a1)
            text = " ".join(other[max(0, b1 - 1):b2]) if a1 < a2 else " ".join(other[b1:b2])
        else:
            text = " ".join(other[b1:b2])
        spots.append((a1, a2, text))
    return spots


def word_times(main: list[str], timed: list[dict]) -> list[float]:
    """זמן התחלה משוער לכל מילה בנוסח הראשי, לפי מילים מתוזמנות של מנוע."""
    matcher = difflib.SequenceMatcher(None, [norm(w) for w in main], [norm(t["w"]) for t in timed], autojunk=False)
    times: list[float | None] = [None] * len(main)
    for block in matcher.get_matching_blocks():
        for k in range(block.size):
            times[block.a + k] = timed[block.b + k]["s"]
    known = [(i, t) for i, t in enumerate(times) if t is not None]
    if not known:
        return [0.0] * len(main)
    out = []
    for i in range(len(main)):
        if times[i] is not None:
            out.append(times[i])
            continue
        before = [(j, t) for j, t in known if j < i]
        after = [(j, t) for j, t in known if j > i]
        if before and after:
            (j1, t1), (j2, t2) = before[-1], after[0]
            out.append(t1 + (t2 - t1) * (i - j1) / (j2 - j1))
        else:
            out.append((before[-1] if before else after[0])[1])
    return out


def build_spots(lesson: str) -> dict:
    main_doc = load(os.path.join(GOLD, "merge", MAIN_MODEL, lesson + ".json"))
    if not main_doc:
        raise SystemExit(f"אין נוסח מאוחד ל-{lesson}")
    main = main_doc["text"].split()
    marked = main_doc["marked"].split()
    unsure = set()
    inside = False
    for i, word in enumerate(marked[:len(main)]):
        if "⟦" in word:
            inside = True
        if inside:
            unsure.add(i)
        if "⟧" in word:
            inside = False

    alternatives: dict[int, dict] = {}
    reasons: dict[int, set] = {}

    def add(a1, a2, text, why):
        for i in range(a1, a2):
            reasons.setdefault(i, set()).add(why)
        alternatives.setdefault(a1, {}).setdefault(why, (a1, a2, text))

    dataset = io.open(os.path.join(LESSONS, lesson + ".txt"), encoding="utf-8-sig").read().split()
    for a1, a2, text in differing(main, dataset):
        add(a1, a2, text, "מאגר")
    second = load(os.path.join(GOLD, "merge", SECOND_MODEL, lesson + ".json"))
    if second:
        for a1, a2, text in differing(main, second["text"].split()):
            add(a1, a2, text, "דעה שנייה")
    # תמלול של שירות חיצוני ששמע את ההקלטה (מילאי, 03.12.2026) — עד עצמאי, כשיש
    outside = os.path.join(HERE, "benchmark_private", "milai", lesson + ".txt")
    if os.path.exists(outside):
        for a1, a2, text in differing(main, io.open(outside, encoding="utf-8").read().split()):
            add(a1, a2, text, "שירות חיצוני")
    for i in unsure:
        reasons.setdefault(i, set()).add("ספק")

    flagged = sorted(reasons)
    spans: list[list[int]] = []
    for i in flagged:
        if spans and i - spans[-1][1] <= MERGE_GAP + 1:
            spans[-1][1] = i + 1
        else:
            spans.append([i, i + 1])

    rng = random.Random(lesson)
    near = {i for s, e in spans for i in range(s - 3, e + 3)}
    calm = [i for i in range(len(main) - 3) if i not in near]
    taken = set(near)
    for i in sorted(rng.sample(calm, min(len(calm), max(5, int(len(main) * SPOT_SHARE))))):
        if any(j in taken for j in range(i, i + 3)):
            continue                                  # מקומות אקראיים לא חופפים זה לזה
        taken.update(range(i - 1, i + 4))
        spans.append([i, min(len(main), i + 3), "אקראי"])
    spans.sort(key=lambda s: s[0])
    for before, after in zip(spans, spans[1:]):
        assert before[1] <= after[0], ("מקומות חופפים", before, after)

    timed = load(os.path.join(GOLD, "times", lesson + ".json"))
    times = word_times(main, timed["words"]) if timed else [0.0] * len(main)

    items = []
    for span in spans:
        start, end = span[0], span[1]
        options = [" ".join(main[start:end])]
        for a1 in range(start, end):
            for why, (b1, b2, text) in alternatives.get(a1, {}).items():
                option = " ".join(main[start:b1] + text.split() + main[b2:end]) if b2 <= end else text
                if option.strip() and option not in options:
                    options.append(option)
        if not options[0]:
            continue
        why = sorted({r for i in range(start, end) for r in reasons.get(i, ())}) or ["אקראי"]
        items.append({"start": start, "end": end, "time": round(max(0.0, times[start] - 1.5), 2),
                      "options": options[:5], "why": why})
    return {"lesson": lesson, "words": main, "items": items}


PAGE = """<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8"><title>בדיקה בשמיעה — __LESSON__</title>
<style>
:root{--bg:#faf8f3;--fg:#222;--card:#fff;--line:#ddd;--hot:#fde68a;--done:#bbf7d0;--spot:#e0e7ff;--now:#f97316}
body{font:19px/2 Arial,sans-serif;background:var(--bg);color:var(--fg);margin:0}
header{position:sticky;top:0;background:var(--card);border-bottom:1px solid var(--line);padding:10px 16px;z-index:2}
header audio{width:100%}
.bar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;font-size:15px}
button{font:inherit;font-size:15px;padding:4px 12px;border-radius:6px;border:1px solid #bbb;background:#fff;cursor:pointer}
main{max-width:960px;margin:auto;padding:16px}
.s{background:var(--hot);border-radius:4px;padding:0 3px;cursor:pointer}
.s.spot{background:var(--spot)} .s.ok{background:var(--done)} .s.cur{outline:3px solid var(--now)}
#panel{position:fixed;bottom:0;left:0;right:0;background:var(--card);border-top:2px solid var(--now);padding:10px 16px;font-size:17px;line-height:1.6}
#panel .opts{display:flex;flex-direction:column;gap:6px;margin:6px 0}
#panel .opt{text-align:right;padding:6px 10px}
#panel input{font:inherit;width:100%;box-sizing:border-box;padding:4px 8px}
.why{color:#666;font-size:14px}
main{padding-bottom:280px}
</style>
<header><audio id="a" controls src="__AUDIO__"></audio>
<div class="bar"><b>__LESSON__</b><span id="prog"></span>
<button onclick="go(1)">הבא ⟵ (אנטר)</button><button onclick="go(-1)">⟶ הקודם</button>
<button onclick="play()">השמע שוב (רווח)</button><button onclick="save()">שמירת ההחלטות לקובץ</button></div></header>
<main id="t"></main>
<div id="panel"></div>
<script>
const D=__DATA__;const KEY='gold-'+D.lesson;let dec={};try{dec=JSON.parse(localStorage.getItem(KEY)||'{}')}catch(e){}
let cur=0;const a=document.getElementById('a');
function render(){const t=document.getElementById('t');let h='',w=0;
 D.items.forEach((it,k)=>{while(w<it.start){h+=esc(D.words[w])+' ';w++}
  const txt=dec[k]!==undefined?dec[k]:it.options[0];
  h+=`<span class="s ${it.why.includes('אקראי')?'spot':''} ${dec[k]!==undefined?'ok':''} ${k===cur?'cur':''}" id="i${k}" onclick="pick(${k})">${esc(txt)}</span> `;w=Math.max(w,it.end)});
 while(w<D.words.length){h+=esc(D.words[w])+' ';w++}
 t.innerHTML=h;const done=Object.keys(dec).length;
 document.getElementById('prog').textContent=`נבדקו ${done} מתוך ${D.items.length}`;panel()}
function esc(s){return s.replace(/&/g,'&amp;').replace(/</g,'&lt;')}
function panel(){const it=D.items[cur];if(!it)return;const p=document.getElementById('panel');
 const why=it.why.map(r=>({'מאגר':'שונה מטקסט המאגר','דעה שנייה':'שני המודלים חלוקים','ספק':'המודל לא היה בטוח','אקראי':'בדיקה אקראית: כולם הסכימו','שירות חיצוני':'שונה מתמלול של שירות חיצוני'}[r]||r)).join(' · ');
 p.innerHTML=`<div class="why">מקום ${cur+1} מתוך ${D.items.length} — ${why}. מה נאמר?</div><div class="opts">`+
 it.options.map((o,j)=>`<button class="opt" onclick="choose(${j})">${j+1}. ${esc(o)}</button>`).join('')+
 `</div><input id="own" placeholder="נוסח אחר — להקליד ולהקיש אנטר" onkeydown="if(event.key==='Enter'){event.stopPropagation();own()}">`;
 const el=document.getElementById('i'+cur);if(el)el.scrollIntoView({block:'center'})}
function play(){const it=D.items[cur];a.currentTime=it.time;a.play()}
function pick(k){cur=k;render();play()}
function choose(j){dec[cur]=D.items[cur].options[j];keep();go(1)}
function own(){const v=document.getElementById('own').value.trim();dec[cur]=v;keep();go(1)}
function keep(){try{localStorage.setItem(KEY,JSON.stringify(dec))}catch(e){}}
function go(d){cur=Math.max(0,Math.min(D.items.length-1,cur+d));render();play()}
function save(){const b=new Blob([JSON.stringify({lesson:D.lesson,decisions:dec},null,1)],{type:'application/json'});
 const l=document.createElement('a');l.href=URL.createObjectURL(b);l.download='החלטות-'+D.lesson+'.json';l.click()}
document.addEventListener('keydown',e=>{if(e.target.tagName==='INPUT')return;
 if(e.key==='Enter'){e.preventDefault();go(1)}else if(e.key===' '){e.preventDefault();play()}
 else if(/^[1-5]$/.test(e.key)&&D.items[cur].options[+e.key-1]){choose(+e.key-1)}});
render();
</script></html>"""


def apply_decisions(lesson: str, path: str) -> None:
    data = build_spots(lesson)
    decisions = json.load(io.open(path, encoding="utf-8"))["decisions"]
    words, items = data["words"], data["items"]
    out, w = [], 0
    for k, item in enumerate(items):
        while w < item["start"]:
            out.append(words[w]); w += 1
        if w < item["end"]:
            out.extend((decisions.get(str(k)) if str(k) in decisions else item["options"][0]).split())
            w = item["end"]
    out.extend(words[w:])
    spot = [k for k, it in enumerate(items) if "אקראי" in it["why"]]
    checked = [k for k in spot if str(k) in decisions]
    changed = [k for k in checked if decisions[str(k)] != items[k]["options"][0]]
    target = os.path.join(GOLD, "text", lesson + ".txt")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    io.open(target, "w", encoding="utf-8").write(" ".join(out))
    meta = {"lesson": lesson, "decided": len(decisions), "items": len(items),
            "spot_checked": len(checked), "spot_changed": len(changed)}
    json.dump(meta, io.open(target[:-4] + ".json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"נשמר {target}: הוכרעו {len(decisions)} מתוך {len(items)} מקומות. "
          f"בבדיקה האקראית: {len(changed)} שינויים מתוך {len(checked)}.")


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--lesson", required=True)
    parser.add_argument("--apply")
    args = parser.parse_args()
    if args.apply:
        apply_decisions(args.lesson, args.apply)
        return 0
    data = build_spots(args.lesson)
    folder = os.path.join(GOLD, "review")
    os.makedirs(folder, exist_ok=True)
    audio = os.path.relpath(os.path.join(LESSONS, args.lesson + ".mp3"), folder).replace("\\", "/")
    page = (PAGE.replace("__LESSON__", html.escape(args.lesson)).replace("__AUDIO__", audio)
            .replace("__DATA__", json.dumps(data, ensure_ascii=False)))
    target = os.path.join(folder, args.lesson + ".html")
    io.open(target, "w", encoding="utf-8").write(page)
    kinds = {}
    for item in data["items"]:
        for why in item["why"]:
            kinds[why] = kinds.get(why, 0) + 1
    print(f"{target}: {len(data['items'])} מקומות לבדיקה מתוך {len(data['words'])} מילים. לפי סיבה: {kinds}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
