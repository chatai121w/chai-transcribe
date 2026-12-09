# -*- coding: utf-8 -*-
"""בדיקות למונה הדילוגים השקטים (skip_monitor.py)."""
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from skip_monitor import SkipMonitor  # noqa: E402

WINDOW = 3000      # 30 שניות, ביחידות של 10 מילישניות, כמו במנוע


class FakeModel:
    """מחזיר לכל חלון את מה שנקבע מראש, כמו _split_segments_by_timestamps של המנוע."""

    def __init__(self, plan):
        self.plan = list(plan)      # (קטעים, קפיצת המצביע, חותמת בודדת בסוף)
        self.calls = 0

    def _split_segments_by_timestamps(self, tokenizer, tokens, time_offset, segment_size, segment_duration, seek):
        segments, advance, single = self.plan[self.calls]
        self.calls += 1
        return segments, seek + advance, single

    def run(self, windows):
        """מדמה את הלולאה של המנוע: חלון אחרי חלון, ואז שחזור הזמנים."""
        seek, out = 0, []
        for duration in windows:
            segments, seek, _ = self._split_segments_by_timestamps(
                tokenizer=None, tokens=[], time_offset=seek / 100, segment_size=WINDOW,
                segment_duration=duration, seek=seek)
            out += segments
        return out


def fake_module(chunks, rate=16000):
    module = types.SimpleNamespace()
    module.restore_speech_timestamps = lambda segments, speech_chunks, sampling_rate: segments
    module.chunks, module.rate = chunks, rate
    return module


def run(model, windows, module, chunks=None, rate=16000, **options):
    with SkipMonitor(model, transcribe_module=module, **options) as monitor:
        segments = model.run(windows)
        if chunks is not None:
            module.restore_speech_timestamps(segments, chunks, rate)
    return monitor


def test_a_window_that_ends_with_one_timestamp_drops_the_rest_of_the_window():
    model = FakeModel([([{"start": 0.0, "end": 12.0}], WINDOW, True)])
    monitor = run(model, [30.0], fake_module([]))
    assert monitor.events == [{"kind": "single_timestamp", "start": 12.0, "end": 30.0, "speech_only": False}]


def test_the_output_of_the_engine_is_not_changed():
    plan = [([{"start": 0.0, "end": 12.0}], WINDOW, True)]
    plain = FakeModel(plan).run([30.0])
    model = FakeModel(plan)
    with SkipMonitor(model, transcribe_module=fake_module([])):
        watched = model.run([30.0])
    assert watched == plain
    assert "_split_segments_by_timestamps" not in model.__dict__     # העטיפה הוסרה ביציאה


def test_no_event_when_the_text_reaches_the_end_of_the_window_or_the_pointer_did_not_jump():
    model = FakeModel([
        ([{"start": 0.0, "end": 29.5}], WINDOW, True),     # נגמר חצי שנייה לפני הסוף: לא דילוג
        ([{"start": 30.0, "end": 41.0}], 1100, False),     # המצביע זז רק עד החותמת האחרונה
    ])
    assert run(model, [30.0, 30.0], fake_module([])).events == []


def test_one_segment_window_counts_only_without_word_timestamps():
    plan = [([{"start": 0.0, "end": 10.0}], WINDOW, False)]
    assert run(FakeModel(plan), [30.0], fake_module([]), word_timestamps=True).events == []
    events = run(FakeModel(plan), [30.0], fake_module([]), word_timestamps=False).events
    assert [event["kind"] for event in events] == ["one_segment"]


def test_times_are_mapped_back_to_the_original_recording():
    # שני קטעי דיבור: 0–20 ו-50–80 שניות. בשמע המחובר, שנייה 25 היא שנייה 55 בהקלטה.
    rate = 16000
    chunks = [{"start": 0, "end": 20 * rate}, {"start": 50 * rate, "end": 80 * rate}]
    model = FakeModel([([{"start": 0.0, "end": 25.0}], WINDOW, True)])
    monitor = run(model, [30.0], fake_module(chunks), chunks=chunks, rate=rate)
    assert monitor.events == [{"kind": "single_timestamp", "speech_only": True, "seconds": 5.0,
                               "start": 55.0, "end": 60.0}]
    assert monitor.dropped_seconds() == 5.0


def test_batched_mode_counts_every_chunk_whose_text_ends_early():
    """במנות כל קטע מפוענח פעם אחת: גם קטע לא גמור (בלי חותמת בודדת) הולך לאיבוד."""
    model = FakeModel([
        ([{"start": 0.0, "end": 20.0}], 0, False),        # נגמר 10 שניות לפני סוף הקטע
        ([{"start": 30.0, "end": 59.6}], 0, True),        # הגיע כמעט לסוף: לא דילוג
    ])
    with SkipMonitor(model, transcribe_module=fake_module([]), batched=True) as monitor:
        for offset in (0.0, 30.0):
            model._split_segments_by_timestamps(tokenizer=None, tokens=[], time_offset=offset,
                                                segment_size=WINDOW, segment_duration=30.0, seek=0)
    assert [(e["kind"], e["start"], e["end"]) for e in monitor.events] == [("batched_chunk_tail", 20.0, 30.0)]


class FakeTokenizer:
    eot = 50257

    def decode(self, tokens):
        return " ".join(f"מילה{token}" for token in tokens)


def test_batched_without_timestamps_catches_a_chunk_that_came_out_almost_empty():
    """בלי חותמות זמן (ברירת המחדל במנות) כל קטע יוצא קטע אחד עד הסוף, ואת המשפט שנעלם רואים רק
    בצפיפות: 30 שניות של דיבור ו-8 מילים. נמדד בהקלטה ארוכה: משפטים שלמים נעלמו כך."""
    full = ([{"start": 0.0, "end": 30.0}], 0, False)
    model = FakeModel([full, ([{"start": 30.0, "end": 60.0}], 0, False)])
    with SkipMonitor(model, transcribe_module=fake_module([]), batched=True) as monitor:
        for offset, words in ((0.0, 8), (30.0, 70)):
            model._split_segments_by_timestamps(tokenizer=FakeTokenizer(), tokens=list(range(words)) + [50257],
                                                time_offset=offset, segment_size=WINDOW, segment_duration=30.0, seek=0)
    kinds = [event["kind"] for event in monitor.events]
    assert kinds == ["batched_sparse_chunk"]                      # רק הקטע הדליל; הצפוף תקין
    assert monitor.events[0]["words"] == 8
    assert abs(monitor.dropped_seconds() - (30.0 - 8 / 2.6)) < 0.01
    assert [chunk["words"] for chunk in monitor.chunks] == [8, 70]


def test_batched_chunk_that_hits_the_224_token_cap_is_counted():
    """CTranslate2 מגביל את הפלט של חלון ל-224 יחידות. בדיבור צפוף חלון מגיע לתקרה, וסופו נחתך."""
    model = FakeModel([([{"start": 0.0, "end": 30.0}], 0, False), ([{"start": 30.0, "end": 60.0}], 0, False)])
    with SkipMonitor(model, transcribe_module=fake_module([]), batched=True) as monitor:
        for offset, count in ((0.0, 224), (30.0, 150)):
            model._split_segments_by_timestamps(tokenizer=FakeTokenizer(), tokens=list(range(count)),
                                                time_offset=offset, segment_size=WINDOW, segment_duration=30.0, seek=0)
    assert monitor.cap_hits == [{"start": 0.0, "seconds": 30.0, "tokens": 224}]
    assert [chunk["tokens"] for chunk in monitor.chunks] == [224, 150]
