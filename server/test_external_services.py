# -*- coding: utf-8 -*-
"""בדיקות להשוואה לשירותים חיצוניים: אותו סרגל, ייבוא מכל סוג קובץ, ושמירת השיא."""
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import external_services as ext  # noqa: E402

REF = "אמר רבי אליעזר הלכה כדברי חכמים בכל מקום ואין חולקים על זה בשום פנים ואופן כלל ועיקר אמן"


@pytest.fixture()
def place(tmp_path, monkeypatch):
    lessons = tmp_path / "daf-yomi"
    (lessons / "runs" / "מהיר").mkdir(parents=True)
    for name in ext.FIXED_LESSONS:
        (lessons / f"{name}.txt").write_text(REF, encoding="utf-8")
        (lessons / "runs" / "מהיר" / f"{name}.json").write_text(json.dumps({"text": REF}), encoding="utf-8")
    monkeypatch.setattr(ext, "LESSONS", str(lessons))
    monkeypatch.setattr(ext, "STORE", str(tmp_path / "external"))
    monkeypatch.setattr(ext, "GOLD", str(tmp_path / "gold"))
    monkeypatch.setattr(ext, "ROOT", str(tmp_path))
    return tmp_path


def test_the_ruler_is_the_project_ruler():
    perfect = ext.score(REF, REF)
    assert perfect["percent"] == 100.0 and perfect["lenient_percent"] == 100.0
    spelling = ext.score("קורבן אחד", "קרבן אחד")
    assert spelling["percent"] == 50.0 and spelling["lenient_percent"] == 100.0


def test_subtitles_lose_their_times():
    srt = "1\n00:00:01,000 --> 00:00:03,000\nאמר רבי\n\n2\n00:00:03,000 --> 00:00:05,000\n<b>אליעזר</b>\n"
    assert ext.text_from_upload("x.srt", srt.encode("utf-8")).split() == ["אמר", "רבי", "אליעזר"]


def test_word_file_is_read_without_extra_libraries():
    xml = ('<w:document><w:body><w:p><w:r><w:t>אמר רבי</w:t></w:r></w:p>'
           '<w:p><w:r><w:t xml:space="preserve">אליעזר &amp; חכמים</w:t></w:r></w:p></w:body></w:document>')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", xml)
    assert ext.text_from_upload("x.docx", buffer.getvalue()) == "אמר רבי\nאליעזר & חכמים"


def test_import_scores_saves_and_warns_below_record(place):
    first = ext.import_text("milai", "general_151849", REF)
    assert first["scores"]["dataset"]["percent"] == 100.0 and first["previous_record"] is None
    worse = ext.import_text("milai", "general_151849", REF.replace("אליעזר", "אלעזר"))
    assert worse["below_record"] is True and worse["previous_record"] == 100.0
    table = ext.results()
    milai = next(row for row in table["rows"] if row["id"] == "milai")
    assert milai["lessons"]["general_151849"]["dataset"]["percent"] < 100.0
    ours = next(row for row in table["rows"] if row["id"] == "מהיר")
    assert ours["kind"] == "ours" and ours["lessons"]["israeli_33626"]["dataset"]["percent"] == 100.0
    assert table["best"]["milai|general_151849"]["percent"] == 100.0


def test_gold_reference_is_used_when_it_exists(place):
    gold = place / "gold"
    gold.mkdir()
    (gold / "general_151849.txt").write_text(REF.replace("אליעזר", "אלעזר"), encoding="utf-8")
    result = ext.import_text("milai", "general_151849", REF)
    assert set(result["scores"]) == {"dataset", "gold"}
    assert result["scores"]["gold"]["percent"] < 100.0


def test_bad_input_is_refused(place):
    with pytest.raises(ValueError):
        ext.import_text("no-such-service", "general_151849", REF)
    with pytest.raises(ValueError):
        ext.import_text("milai", "no-such-lesson", REF)
    with pytest.raises(ValueError):
        ext.import_text("milai", "general_151849", "קצר")


def test_a_new_service_can_be_added(place):
    services = ext.save_service({"name": "שירות חדש", "url": "https://example.org"})
    assert any(item["name"] == "שירות חדש" for item in services)
    with pytest.raises(ValueError):
        ext.save_service({"name": " "})
