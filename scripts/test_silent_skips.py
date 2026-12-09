# -*- coding: utf-8 -*-
"""בדיקות לכלי הדילוגים השקטים (silent_skips.py), בלי מנוע אמיתי."""
import io
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import silent_skips as s  # noqa: E402


def test_summary_and_report_over_lessons():
    rows = [
        {"lesson": "a", "mode": "batched", "words": 100, "speech_seconds": 100.0, "dropped_seconds": 5.0,
         "events": [{"start": 1, "end": 6}]},
        {"lesson": "b", "mode": "batched", "words": 100, "speech_seconds": 300.0, "dropped_seconds": 0.0, "events": []},
    ]
    total = s.summarise(rows)
    assert total == {"lessons": 2, "speech_seconds": 400.0, "dropped_seconds": 5.0, "events": 1, "dropped_share": 1.25,
                     "cap_hits": 0, "chunks": 0}
    text = s.report(rows, total, "במנות")
    assert "1.25%" in text and text.index(" a ") < text.index(" b ")     # מהשיעור שאיבד הכי הרבה


def test_report_counts_chunks_that_hit_the_token_cap():
    rows = [{"lesson": "a", "mode": "batched", "words": 100, "speech_seconds": 60.0, "dropped_seconds": 0.0,
             "events": [], "cap_hits": 3, "chunks": 4}]
    text = s.report(rows, s.summarise(rows), "במנות")
    assert "3 מתוך 4 קטעים הגיעו לתקרת 224" in text


def test_main_runs_every_lesson_with_the_request_fields_and_saves():
    with tempfile.TemporaryDirectory() as folder:
        json.dump([{"lesson": "a"}, {"lesson": "b"}], io.open(os.path.join(folder, "index.json"), "w", encoding="utf-8"))
        for name in ("a", "b"):
            open(os.path.join(folder, name + ".mp3"), "wb").close()
        seen = []

        def fake(audio, fields):
            seen.append((os.path.basename(audio), fields))
            return {"mode": "sequential", "words": 10, "speech_seconds": 60.0, "dropped_seconds": 3.0, "events": [{}]}

        assert s.main(["--set", folder, "--field", "fast_mode=0"], transcriber=fake) == 0
        assert seen == [("a.mp3", {"fast_mode": "0"}), ("b.mp3", {"fast_mode": "0"})]
