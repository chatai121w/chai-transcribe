# -*- coding: utf-8 -*-
"""בדיקות לזיהוי ואימות מקורות: ניקוי, שכנים, החלטה, ותשובת מודל פגומה."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import source_finder as sf  # noqa: E402

DAF = {
    "Menachot 106a": "אמר רב חסדא במותר להכניס חולין לעזרה קא מיפלגי רבי סבר אסור להכניס חולין לעזרה",
    "Menachot 105b": "פירשתי ואיני יודע מה פירשתי יביא ששים עשרון",
    "Menachot 106b": "",
}


def fetch(ref):
    return DAF.get(ref, "")


def test_spelling_differences_do_not_matter():
    assert sf.normalize("שִׁשִּׁים עשרונים, קא מיפלגי") == sf.normalize("ששים עשרונים קמיפלגי")
    assert sf.normalize('ת"ש') == sf.normalize("תא שמע")


def test_neighbours_of_a_page_and_of_a_verse():
    assert sf.candidate_refs("Chullin 19b") == ["Chullin 19b", "Chullin 19a", "Chullin 20a"]
    assert sf.candidate_refs("Leviticus 5:8") == ["Leviticus 5"]
    assert sf.candidate_refs("Mishnah Chullin 1:4") == ["Mishnah Chullin 1"]


def test_an_exact_quote_is_exact():
    result = sf.verify("אמר רב חסדא במותר להכניס חולין לעזרה קמיפלגי", "Menachot 106a", fetch)
    assert result["status"] == sf.EXACT and result["found_ref"] == "Menachot 106a"


def test_a_wrong_page_is_corrected_to_the_neighbour():
    result = sf.verify("יביא שישים עשרון", "Menachot 106a", fetch)
    assert result["status"] == sf.EXACT and result["found_ref"] == "Menachot 105b" and result["neighbor"]


def test_the_speakers_own_words_are_not_verified():
    result = sf.verify("זאת אומרת המנחה הראשונה תהיה של עשרון אחד", "Menachot 106a", fetch)
    assert result["status"] in (sf.UNVERIFIED, sf.APPROX)
    assert result["score"] < sf.VERIFIED_AT


def test_unknown_source_is_marked_unchecked():
    assert sf.verify("כל שהוא כאן", "Some Book 3", lambda ref: "")["status"] == sf.UNCHECKED


def test_model_answer_is_parsed_defensively():
    answer = 'הנה: [{"quote": "אמר רב חסדא במותר", "ref": "Menachot 106a", "label": "מנחות קו ע\\"א"}, {"quote": "קצר", "ref": "x"}, 5]'
    items = sf.parse_answer(answer)
    assert [item["ref"] for item in items] == ["Menachot 106a"]
    assert sf.parse_answer("לא מצאתי") == []


def test_find_sources_drops_quotes_that_are_not_in_the_transcript():
    text = "אומרת הגמרא אמר רב חסדא במותר להכניס חולין לעזרה קמיפלגי וזה מה שלמדנו"
    answer = ('[{"quote": "אמר רב חסדא במותר להכניס חולין לעזרה קמיפלגי", "ref": "Menachot 106a", "label": "מנחות קו"},'
              ' {"quote": "ציטוט שאינו קיים בכלל בטקסט", "ref": "Menachot 106a", "label": "מנחות קו"}]')
    result = sf.find_sources(None, "m", text, lambda *args: (answer, 10, 5), fetch)
    assert len(result["sources"]) == 1
    assert result["sources"][0]["status"] == sf.EXACT
    assert result["tokens"] == {"in": 10, "out": 5}


def test_hebrew_labels_for_talmud_pages():
    assert sf.hebrew_label("Menachot 106b") == "מנחות קו ע״ב"
    assert sf.hebrew_label("Chullin 15a") == "חולין טו ע״א"
    assert sf.hebrew_label("Berakhot 2a") == "ברכות ב ע״א"
    assert sf.hebrew_label("Leviticus 5") == ""


def test_a_corrected_page_also_corrects_the_hebrew_label():
    text = "ואז אומרים יביא שישים עשרון וזהו"
    answer = '[{"quote": "יביא שישים עשרון", "ref": "Menachot 106a", "label": "מנחות קו ע\\"א"}]'
    source = sf.find_sources(None, "m", text, lambda *args: (answer, 1, 1), fetch)["sources"][0]
    assert source["label"] == "מנחות קה ע״ב" and source["proposed_label"] == 'מנחות קו ע"א'
