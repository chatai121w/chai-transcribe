# -*- coding: utf-8 -*-
"""זיהוי מקורות בתמלול של שיעור תורה, ואימות כל מקור מול הטקסט האמיתי.

למה (03.12.2026): שירות מתחרה (אקו־תורה) מציג מקורות לכל פסקה, אבל כפתור האימות שלו נכשל
בבדיקה שלנו; והפעולה הקיימת אצלנו רק סימנה "[מקור נדרש]". כאן שני שלבים, לפי המחקר שבדוח
"מאגרי טקסט לאימות מקורות תורניים":
  1. קלוד מזהה ציטוטים ומציע לכל אחד הפניה (בכתיב של ספריא, למשל Chullin 19b).
  2. התוכנה שולפת את ההפניה ואת השכנים שלה (עמוד קודם ובא, הפרק כולו בפסוק או במשנה),
     מנקה את שני הצדדים באותה דרך, ומחליטה לפי ציון ההתאמה. מודל שפה טועה לרוב בעמוד אחד —
     אם הציטוט נמצא אצל השכן, ההפניה מתוקנת ולא נפסלת.

הנוסח: בגמרא — "Wikisource Talmud Bavli" (מותר גם לשימוש מסחרי, בייחוס), זהה מילה במילה לנוסח
הלא מנוקד של ספריא. כל מה שנשלף נשמר במחשב (server/source_cache) ואינו נשלף שוב.
לספריא נשלחת רק ההפניה — לא התמלול.

הספים (מ-36 ציטוטים אמיתיים בשני שיעורי המבחן, benchmark_private/quote_test):
  מילה במילה אחרי ניקוי ← "מדויק"; התאמת אותיות 80 ומעלה ← "מאומת";
  65 עד 80 ← "על פי" (המגיד אמר במילים שלו, או לא ודאי); מתחת ל-65 ← "לא אומת".
  בדף לא נכון הציון הגבוה ביותר היה 63, ולכן אין לקשר מתחת ל-65.
"""
from __future__ import annotations

import io
import json
import os
import re
import urllib.parse
import urllib.request

from rapidfuzz import fuzz

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "source_cache")
SEFARIA = "https://www.sefaria.org/api/v3/texts/"
TALMUD_VERSION = "hebrew|Wikisource Talmud Bavli"
EXACT, VERIFIED, APPROX, UNVERIFIED, UNCHECKED = "מדויק", "מאומת", "על פי", "לא אומת", "לא נבדק"
VERIFIED_AT, APPROX_AT = 80.0, 65.0
CHUNK_WORDS = 1200
MAX_TEXT_CHARS = 400_000

# ── ניקוי זהה לשני הצדדים (נבדק על 36 ציטוטים: 4 ← 30 התאמות מלאות) ───────────────

NIKUD = re.compile(r"[֑-ׇ]")
FINALS = str.maketrans("ךםןףץ", "כמנפצ")
ABBREVIATIONS = {
    'א"ר': "אמר רבי", 'א"ל': "אמר ליה", 'ס"ד': "סלקא דעתך", "ר'": "רבי", 'ר"ש': "רבי שמעון",
    'ר"י': "רבי יהודה", "מתני'": "מתניתין", "אפי'": "אפילו", 'כ"ש': "כל שכן", 'מ"ד': "מאן דאמר",
    'קמ"ל': "קא משמע לן", 'ש"מ': "שמע מינה", 'ת"ר': "תנו רבנן", 'ת"ש': "תא שמע", "אמרי'": "אמרינן",
    'כ"ע': "כולי עלמא", 'ה"נ': "הכי נמי", 'מ"ט': "מאי טעמא", 'א"נ': "אי נמי", "גמ'": "גמרא",
    'ע"ג': "על גבי", 'ה"מ': "הני מילי", 'ת"ק': "תנא קמא", 'רשב"ג': "רבן שמעון בן גמליאל",
    "בפ'": "בפרק", 'ר"א': "רבי אליעזר", 'ראב"י': "רבי אליעזר בן יעקב", "וכו'": "וכולי",
    'אע"ג': "אף על גב", 'אע"פ': "אף על פי", 'הקב"ה': "הקדוש ברוך הוא", 'ב"ד': "בית דין",
}
PREFIXES = "ודלכבשה"


def _expand_abbreviations(text: str) -> str:
    text = (text.replace("׳", "'").replace("״", '"').replace("”", '"').replace("“", '"').replace("’", "'"))
    out = []
    for token in text.split():
        core = token.strip(".,:;?!()[]")
        if core in ABBREVIATIONS:
            out.append(ABBREVIATIONS[core])
        elif len(core) > 2 and core[0] in PREFIXES and core[1:] in ABBREVIATIONS:
            out.append(core[0] + ABBREVIATIONS[core[1:]])
        else:
            out.append(token)
    return " ".join(out)


def normalize(text: str, keep_matres: bool = False) -> str:
    """ניקוד, ראשי תיבות, פיסוק, אותיות סופיות, "קא" מחובר, ו' וי' — באותו סדר שנבדק."""
    text = re.sub(r"\s+", " ", text or "")
    text = NIKUD.sub("", text.replace("־", " "))
    text = _expand_abbreviations(text)
    text = re.sub(r"(?<=[א-ת])[\"'׳״“”’](?=[א-ת])", "", text)     # מירכאות בתוך מילה: למחוק, לא לפצל
    text = re.sub(r"\([^()]{0,25}\)", " ", text)                     # הפניות בסוגריים
    text = re.sub(r"[^א-ת\s]", " ", text)
    text = text.translate(FINALS)
    text = re.sub(r"(?<!\S)קא (?=\S)", "ק", re.sub(r"\s+", " ", text).strip())
    if keep_matres:
        return text
    return re.sub(r"\s+", " ", text.replace("ו", "").replace("י", "")).strip()


def _light(text: str) -> str:
    """ניקוי קל לתצוגה: בלי ניקוד ופיסוק, אבל בכתיב המקורי."""
    text = NIKUD.sub("", (text or "").replace("־", " "))
    text = re.sub(r"(?<=[א-ת])[\"'׳״“”’](?=[א-ת])", "", text)
    return re.sub(r"\s+", " ", re.sub(r"[^א-ת\s]", " ", text)).strip()


def match(quote: str, source_text: str) -> dict:
    """ציון התאמת אותיות של הציטוט לקטע הדומה ביותר במקור, האם הוא שם מילה במילה,
    והקטע המקביל במקור בכתיב המקורי (לתצוגה בלבד)."""
    a, b = normalize(quote), normalize(source_text)
    if not a or not b:
        return {"score": 0.0, "exact": False, "snippet": ""}
    alignment = fuzz.partial_ratio_alignment(a, b)
    light_quote, light_source = _light(quote), _light(source_text)
    shown = fuzz.partial_ratio_alignment(light_quote, light_source) if light_quote and light_source else None
    snippet = ""
    if shown:
        # מרחיבים למילים שלמות: מהרווח שלפני ועד הרווח שאחרי
        start = light_source.rfind(" ", 0, shown.dest_start) + 1
        end = light_source.find(" ", shown.dest_end)
        snippet = light_source[start:end if end >= 0 else len(light_source)].strip()
    return {"score": round(float(alignment.score if alignment else 0.0), 1),
            "exact": f" {a} " in f" {b} ", "snippet": snippet}


def decide(result: dict) -> str:
    if result["exact"]:
        return EXACT
    if result["score"] >= VERIFIED_AT:
        return VERIFIED
    if result["score"] >= APPROX_AT:
        return APPROX
    return UNVERIFIED


# ── הפניות ושכנים ────────────────────────────────────────────────────────────────

TALMUD_REF = re.compile(r"^(?P<book>[A-Za-z' ]+?)\s+(?P<daf>\d+)(?P<amud>[ab])(?::[\d\-:]+)?$")
CHAPTER_VERSE = re.compile(r"^(?P<book>[A-Za-z' ]+?)\s+(?P<chapter>\d+)(?::(?P<verse>\d+)(?:-\d+)?)?$")

TALMUD_BOOKS = {
    "Berakhot", "Shabbat", "Eruvin", "Pesachim", "Yoma", "Sukkah", "Beitzah", "Rosh Hashanah", "Taanit",
    "Megillah", "Moed Katan", "Chagigah", "Yevamot", "Ketubot", "Nedarim", "Nazir", "Sotah", "Gittin",
    "Kiddushin", "Bava Kamma", "Bava Metzia", "Bava Batra", "Sanhedrin", "Makkot", "Shevuot", "Avodah Zarah",
    "Horayot", "Zevachim", "Menachot", "Chullin", "Bekhorot", "Arakhin", "Temurah", "Keritot", "Meilah",
    "Tamid", "Niddah", "Shekalim",
}


TALMUD_HEBREW = {
    "Berakhot": "ברכות", "Shabbat": "שבת", "Eruvin": "עירובין", "Pesachim": "פסחים", "Yoma": "יומא",
    "Sukkah": "סוכה", "Beitzah": "ביצה", "Rosh Hashanah": "ראש השנה", "Taanit": "תענית", "Megillah": "מגילה",
    "Moed Katan": "מועד קטן", "Chagigah": "חגיגה", "Yevamot": "יבמות", "Ketubot": "כתובות", "Nedarim": "נדרים",
    "Nazir": "נזיר", "Sotah": "סוטה", "Gittin": "גיטין", "Kiddushin": "קידושין", "Bava Kamma": "בבא קמא",
    "Bava Metzia": "בבא מציעא", "Bava Batra": "בבא בתרא", "Sanhedrin": "סנהדרין", "Makkot": "מכות",
    "Shevuot": "שבועות", "Avodah Zarah": "עבודה זרה", "Horayot": "הוריות", "Zevachim": "זבחים",
    "Menachot": "מנחות", "Chullin": "חולין", "Bekhorot": "בכורות", "Arakhin": "ערכין", "Temurah": "תמורה",
    "Keritot": "כריתות", "Meilah": "מעילה", "Tamid": "תמיד", "Niddah": "נדה", "Shekalim": "שקלים",
}


def hebrew_number(number: int) -> str:
    """מספר באותיות (קו, טו, טז), כמו מספרי דפים."""
    letters = [(400, "ת"), (300, "ש"), (200, "ר"), (100, "ק"), (90, "צ"), (80, "פ"), (70, "ע"), (60, "ס"),
               (50, "נ"), (40, "מ"), (30, "ל"), (20, "כ"), (10, "י"), (9, "ט"), (8, "ח"), (7, "ז"), (6, "ו"),
               (5, "ה"), (4, "ד"), (3, "ג"), (2, "ב"), (1, "א")]
    out = ""
    for value, letter in letters:
        while number >= value:
            if number in (15, 16):          # ט"ו, ט"ז ולא י"ה, י"ו
                out += "ט" + ("ו" if number == 15 else "ז")
                number = 0
                break
            out += letter
            number -= value
    return out


def hebrew_label(ref: str) -> str:
    """"Menachot 106b" ← "מנחות קו ע״ב". ריק כשזו אינה הפניה לגמרא."""
    talmud = TALMUD_REF.match((ref or "").strip())
    if not talmud or talmud.group("book").strip() not in TALMUD_HEBREW:
        return ""
    amud = "ע״א" if talmud.group("amud") == "a" else "ע״ב"
    return f'{TALMUD_HEBREW[talmud.group("book").strip()]} {hebrew_number(int(talmud.group("daf")))} {amud}'


def candidate_refs(ref: str) -> list[str]:
    """ההפניה שהוצעה ואחריה השכנים שלה. בגמרא: העמוד עצמו, הקודם והבא. בפסוק ובמשנה: הפרק כולו."""
    ref = (ref or "").strip().replace(".", " ").replace("  ", " ")
    talmud = TALMUD_REF.match(ref)
    if talmud and talmud.group("book").strip() in TALMUD_BOOKS:
        book, daf, amud = talmud.group("book").strip(), int(talmud.group("daf")), talmud.group("amud")
        index = daf * 2 + (0 if amud == "a" else 1)
        pages = [index, index - 1, index + 1]
        return [f"{book} {i // 2}{'a' if i % 2 == 0 else 'b'}" for i in pages if i >= 4]  # הדף הראשון הוא ב'
    chapter = CHAPTER_VERSE.match(ref)
    if chapter:
        return [f"{chapter.group('book').strip()} {chapter.group('chapter')}"]
    return [ref] if ref else []


def _flatten(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for part in value for item in _flatten(part)]
    return []


def _cache_path(ref: str, version: str) -> str:
    safe = re.sub(r"[^\w\-]+", "_", f"{ref}__{version}")
    return os.path.join(CACHE, safe + ".json")


def fetch_text(ref: str, opener=urllib.request.urlopen, timeout: float = 20) -> str:
    """הטקסט העברי של ההפניה, מהמחשב אם כבר נשלף; אחרת מספריא. מחרוזת ריקה כשאין."""
    book = ref.rsplit(" ", 1)[0]
    version = TALMUD_VERSION if book in TALMUD_BOOKS else "hebrew"
    path = _cache_path(ref, version)
    if os.path.exists(path):
        return json.load(io.open(path, encoding="utf-8")).get("text", "")
    url = (SEFARIA + urllib.parse.quote(ref.replace(" ", "_")) + "?"
           + urllib.parse.urlencode({"version": version, "return_format": "text_only"}))
    request = urllib.request.Request(url, headers={"User-Agent": "chai-transcribe/1.0"})
    try:
        with opener(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception:
        return ""
    versions = data.get("versions") or []
    text = " ".join(_flatten(versions[0].get("text"))) if versions else ""
    meta = {"ref": ref, "version": versions[0].get("versionTitle") if versions else "",
            "license": versions[0].get("license") if versions else "", "text": text}
    os.makedirs(CACHE, exist_ok=True)
    json.dump(meta, io.open(path, "w", encoding="utf-8"), ensure_ascii=False)
    return text


def verify(quote: str, ref: str, fetch=fetch_text) -> dict:
    """בודק ציטוט מול ההפניה ושכניה. מחזיר מצב, ציון, וההפניה שבה נמצא בפועל."""
    best = {"status": UNCHECKED, "score": 0.0, "found_ref": "", "snippet": ""}
    for index, candidate in enumerate(candidate_refs(ref)):
        text = fetch(candidate)
        if not text:
            continue
        result = match(quote, text)
        status = decide(result)
        better = result["score"] > best["score"] or (result["exact"] and best["status"] != EXACT)
        if best["status"] == UNCHECKED or better:
            best = {"status": status, "score": result["score"], "found_ref": candidate,
                    "snippet": result["snippet"], "neighbor": index > 0}
        if status == EXACT:
            break
    return best


# ── תיקון ציטוט לפי המקור ────────────────────────────────────────────────────────
# נמדד ב-03.12.2026 ונפסל: 94.01% ← 93.94% על 11 שיעורי המבחן (scripts/source_fix_benchmark.py).
# המגיד והטקסט הנכון כותבים כמו שנאמר ("לוגים", "להשם"), לא כמו בדפוס. האתר אינו משתמש בזה;
# נשאר כאן רק כדי שאפשר יהיה לשחזר את המדידה. לא לחבר לאתר בלי מדידה חדשה שמראה שיפור.

# זוגות שבהם ו' או י' הם ההבדל כולו, ובכל זאת אלה שני אנשים שונים (בכתיב אחרי ניקוי, בלי סופיות)
MEANINGFUL_MATRES = [{"אליעזר", "אלעזר"}]


def word_fixes(quote: str, snippet: str) -> list[tuple[str, str]]:
    """זוגות (מילה בתמלול ← מילה במקור) לתיקון: רק החלפה של מילה במילה, ורק כשההבדל אינו כתיב.

    מה לא נוגעים בו: מילה ששונה רק בכתיב ("שישים" מול "ששים" — זהות אחרי ניקוי); מילים שהמגיד
    הוסיף או דילג עליהן (תוספת או השמטה — מותר למגיד לקצר ציטוט); החלפה של כמה מילים בכמה אחרות
    במספר שונה.
    """
    import difflib
    said, written = quote.split(), snippet.split()
    # היישור נעשה בלי ו' וי', כדי שהבדל כתיב לא יפריע להתאמת המילים
    said_keys = [normalize(word) for word in said]
    written_keys = [normalize(word) for word in written]
    fixes = []
    matcher = difflib.SequenceMatcher(None, said_keys, written_keys, autojunk=False)
    for op, a1, a2, b1, b2 in matcher.get_opcodes():
        if op == "equal":
            # זהות בלי ו' וי' — הבדל כתיב בלבד, חוץ מזוגות שבהם ו' או י' משנים את המשמעות
            for i, j in zip(range(a1, a2), range(b1, b2)):
                full_said, full_written = normalize(said[i], True), normalize(written[j], True)
                if full_said != full_written and {full_said, full_written} in MEANINGFUL_MATRES:
                    fixes.append((said[i], written[j]))
            continue
        if op != "replace" or (a2 - a1) != (b2 - b1):
            continue
        for i, j in zip(range(a1, a2), range(b1, b2)):
            if said_keys[i] and written_keys[j] and said_keys[i] != written_keys[j]:
                fixes.append((said[i], written[j]))
    return fixes


def apply_source_fixes(text: str, sources: list[dict], min_score: float = VERIFIED_AT) -> tuple[str, int]:
    """מתקן בתמלול מילים שנשמעו לא נכון בתוך ציטוטים מאומתים. מחזיר טקסט ומספר מילים שתוקנו."""
    out, count = text, 0
    for source in sources:
        if source.get("status") not in (VERIFIED, EXACT) or source.get("score", 0) < min_score:
            continue
        fixes = word_fixes(source["quote"], source.get("snippet", ""))
        if not fixes:
            continue
        start = out.find(source["quote"])
        if start < 0:
            continue
        fixed_quote = source["quote"]
        for said, written in fixes:
            fixed_quote = re.sub(rf"(?<!\S){re.escape(said)}(?!\S)", written, fixed_quote, count=1)
        if fixed_quote != source["quote"]:
            out = out[:start] + fixed_quote + out[start + len(source["quote"]):]
            count += len(fixes)
    return out, count


# ── זיהוי בקלוד ──────────────────────────────────────────────────────────────────

SYSTEM = """אתה תלמיד חכם ובקי בש"ס, במשנה ובתנ"ך. לפניך קטע מתמלול של שיעור תורה בעל פה.
מצא את המקומות שבהם המגיד מצטט מקור: גמרא, משנה, ברייתא, פסוק, רש"י או תוספות.

החזר רק מערך בפורמט JSON, בלי שום טקסט לפניו או אחריו. כל איבר:
{"quote": "המילים מתוך התמלול, בדיוק כפי שהן כתובות בו, לפחות 3 מילים",
 "ref": "הפניה בכתיב של ספריא באנגלית, למשל Chullin 19b או Leviticus 5:8 או Mishnah Chullin 1:4",
 "label": "ההפניה בעברית, למשל חולין יט ע\\"ב או ויקרא ה, ח",
 "kind": "גמרא" או "משנה" או "מקרא" או "רש\\"י" או "תוספות" או "אחר"}

כללים:
- ציטוט בלבד: מקום שבו המגיד קורא או מביא את לשון המקור. לא הסברים שלו.
- quote חייב להיות העתקה מדויקת מהתמלול (אותן מילים ואותו כתיב), כדי שאפשר יהיה למצוא אותו.
- אם אינך יודע את המקור בוודאות סבירה — אל תכלול את הציטוט. עדיף פחות מקורות מאשר מקור שגוי.
- בשיעור דף יומי, הדף שנלמד מוזכר בדרך כלל בתחילת השיעור; ציטוטי גמרא הם לרוב מאותו דף או מהסמוך.
- אם אין ציטוטים, החזר []."""


def parse_answer(answer: str) -> list[dict]:
    """המערך מתוך תשובת המודל; פריטים פגומים נזרקים."""
    start, end = (answer or "").find("["), (answer or "").rfind("]")
    if start < 0 or end <= start:
        return []
    try:
        items = json.loads(answer[start:end + 1])
    except ValueError:
        return []
    out = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        quote, ref = str(item.get("quote") or "").strip(), str(item.get("ref") or "").strip()
        if len(quote.split()) >= 3 and ref:
            out.append({"quote": quote, "ref": ref, "label": str(item.get("label") or ref).strip(),
                        "kind": str(item.get("kind") or "").strip()})
    return out


def quote_in_text(quote: str, text: str) -> bool:
    """הציטוט באמת מופיע בתמלול (אחרי ניקוי) — כדי לא להציג ציטוט שהמודל המציא."""
    return f" {normalize(quote)} " in f" {normalize(text)} "


def find_sources(client, model: str, text: str, ask, fetch=fetch_text) -> dict:
    """ask(client, model, system, chunk) ← (תשובה, יחידות נכנסות, יחידות יוצאות). מחזיר מקורות ואימות."""
    from text_correction import split_into_chunks  # noqa: E402
    chunks = split_into_chunks(text, CHUNK_WORDS)
    found: list[dict] = []
    seen: set[tuple[str, str]] = set()
    went_in = came_out = 0
    for number, chunk in enumerate(chunks):
        answer, tokens_in, tokens_out = ask(client, model, SYSTEM, chunk)
        went_in += tokens_in
        came_out += tokens_out
        for item in parse_answer(answer):
            key = (normalize(item["quote"]), item["ref"])
            if key in seen or not quote_in_text(item["quote"], chunk):
                continue
            seen.add(key)
            check = verify(item["quote"], item["ref"], fetch)
            corrected = check.get("neighbor") and check["status"] in (EXACT, VERIFIED)
            entry = {**item, "chunk": number, **check, "corrected_ref": check["found_ref"] if corrected else ""}
            if corrected and hebrew_label(check["found_ref"]):
                # ההפניה תוקנה לעמוד השכן — גם השם בעברית מתעדכן, והמקורי נשמר לשקיפות
                entry["proposed_label"] = item["label"]
                entry["label"] = hebrew_label(check["found_ref"])
            found.append(entry)
    return {"sources": found, "tokens": {"in": went_in, "out": came_out}}


def register_source_routes(app, allowed) -> None:
    """הנתיב ‎/sources/find‎. מוציא כסף (קלוד), ולכן רק מהמחשב הזה או עם מפתח שרת."""
    from flask import jsonify, request
    from text_correction import (MissingKey, PRICES, api_key, correct_chunk, cost_in_dollars,  # noqa: E402
                                 make_client)

    clients: dict[str, object] = {}

    def ask(client, model, system, chunk):
        answer, tokens_in, tokens_out, _cut = correct_chunk(client, model, system, chunk, 8000)
        return answer, tokens_in, tokens_out

    @app.route("/sources/find", methods=["POST"])
    def sources_find():
        if not allowed(request):
            return jsonify({"error": "זיהוי מקורות זמין רק כשהאתר פתוח מהמחשב הזה עצמו."}), 403
        data = request.get_json(silent=True) or {}
        text = str(data.get("text") or "").strip()
        model = str(data.get("model") or "claude-fable-5-2").replace("anthropic/", "")
        if not text:
            return jsonify({"error": "לא התקבל טקסט"}), 400
        if len(text) > MAX_TEXT_CHARS:
            return jsonify({"error": "הטקסט ארוך מדי לבקשה אחת"}), 413
        if model not in PRICES:
            return jsonify({"error": f"מודל לא מוכר: {model}"}), 400
        try:
            key = api_key()
        except MissingKey as error:
            return jsonify({"error": str(error), "missing_key": True}), 503
        try:
            client = clients.get(key) or make_client(key)
            clients[key] = client
            result = find_sources(client, model, text, ask)
        except Exception as error:      # שגיאה מהממשק: מפתח פסול, עומס, יתרה
            return jsonify({"error": f"הפנייה לקלוד נכשלה: {str(error)[:300]}"}), 502
        dollars = cost_in_dollars(model, result["tokens"]["in"], result["tokens"]["out"])
        return jsonify({**result, "model": model, "dollars": round(dollars, 4)})
