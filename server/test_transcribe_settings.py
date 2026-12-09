# -*- coding: utf-8 -*-
import unittest

from server.transcribe_settings import (
    DIARIZE_DEFAULTS,
    STREAM_DEFAULTS,
    build_transcribe_kwargs,
    resolve_transcribe_settings,
    vad_parameters,
)

PRESETS = {
    "fast": {"fast_mode": True, "beam_size": 1, "batch_size": 24, "condition_on_previous_text": False,
             "vad_aggressive": True, "compute_type": "int8_float16"},
    "balanced": {"fast_mode": True, "beam_size": 3, "batch_size": 16, "condition_on_previous_text": True,
                 "vad_aggressive": False, "compute_type": "int8_float16"},
    "accurate": {"fast_mode": False, "beam_size": 5, "batch_size": 8, "condition_on_previous_text": True,
                 "vad_aggressive": False, "compute_type": "float16"},
}


def fake_prompt(language, user_prompt, hotwords, loshon_kodesh):
    prompt = user_prompt or ("רמז לשון הקודש" if loshon_kodesh else ("רמז עברית" if language == "he" else None))
    return prompt, hotwords


def resolve(form, language="he", defaults=STREAM_DEFAULTS):
    return resolve_transcribe_settings(form, language, presets=PRESETS, auto_batch_size=lambda: 8,
                                       resolve_prompt=fake_prompt, defaults=defaults)


class PresetTests(unittest.TestCase):
    def test_preset_sets_everything(self):
        s = resolve({"preset": "accurate"})
        self.assertFalse(s.fast_mode)
        self.assertEqual(s.beam_size, 5)
        self.assertEqual(s.batch_size, 8)
        self.assertTrue(s.condition_on_previous)
        self.assertFalse(s.vad_aggressive)
        self.assertEqual(s.compute_type, "float16")

    def test_explicit_value_overrides_the_preset(self):
        s = resolve({"preset": "balanced", "fast_mode": "0", "beam_size": "5", "no_condition_on_previous": "1"})
        self.assertFalse(s.fast_mode)
        self.assertEqual(s.beam_size, 5)
        self.assertFalse(s.condition_on_previous)
        # מה שלא נדרס נשאר מרמת הדיוק
        self.assertEqual(s.compute_type, "int8_float16")

    def test_unknown_preset_is_ignored(self):
        s = resolve({"preset": "לא-קיים"})
        self.assertTrue(s.fast_mode)
        self.assertEqual(s.batch_size, 8)


class DefaultsTests(unittest.TestCase):
    """ברירות המחדל של התמלול הרגיל חייבות להישאר בדיוק כמו שהיו."""

    def test_stream_defaults_are_unchanged(self):
        s = resolve({})
        self.assertTrue(s.fast_mode)
        self.assertTrue(s.no_condition_prev)
        self.assertTrue(s.vad_aggressive)
        self.assertEqual(s.batch_size, 8)
        self.assertIsNone(s.beam_size)
        self.assertIsNone(s.compute_type)

    def test_diarization_defaults_are_sequential_without_context(self):
        s = resolve({}, defaults=DIARIZE_DEFAULTS)
        self.assertFalse(s.fast_mode)
        self.assertFalse(s.condition_on_previous)
        self.assertFalse(s.vad_aggressive)
        # רוחב החיפוש שהיה לפני האיחוד נשמר, כדי שהדיוק לא ייפגע
        self.assertEqual(s.beam_size, 5)

    def test_preset_beam_wins_over_the_diarization_default(self):
        self.assertEqual(resolve({"preset": "balanced"}, defaults=DIARIZE_DEFAULTS).beam_size, 3)

    def test_old_mode_field_still_works(self):
        self.assertTrue(resolve({"transcribe_mode": "fast"}, defaults=DIARIZE_DEFAULTS).fast_mode)
        self.assertFalse(resolve({"transcribe_mode": "accurate"}).fast_mode)

    def test_explicit_fast_mode_wins_over_old_field(self):
        self.assertFalse(resolve({"transcribe_mode": "fast", "fast_mode": "0"}).fast_mode)


class BeamTests(unittest.TestCase):
    def test_valid_beam_is_used(self):
        self.assertEqual(resolve({"beam_size": "3"}).beam_size, 3)

    def test_invalid_beam_is_dropped(self):
        for raw in ("0", "11", "99", "abc", ""):
            self.assertIsNone(resolve({"beam_size": raw}).beam_size)


class PromptTests(unittest.TestCase):
    def test_hotwords_and_prompt_reach_the_settings(self):
        s = resolve({"hotwords": " טומאה, אוהל ", "initial_prompt": "שיעור גמרא"})
        self.assertEqual(s.hotwords, "טומאה, אוהל")
        self.assertEqual(s.prompt, "שיעור גמרא")

    def test_loshon_kodesh_flag_is_read(self):
        for raw in ("1", "true", "yes", "TRUE"):
            self.assertTrue(resolve({"loshon_kodesh": raw}).loshon_kodesh)
        self.assertEqual(resolve({"loshon_kodesh": "1"}).prompt, "רמז לשון הקודש")
        self.assertFalse(resolve({"loshon_kodesh": "0"}).loshon_kodesh)

    def test_hebrew_gets_a_default_prompt_and_english_does_not(self):
        self.assertEqual(resolve({}, language="he").prompt, "רמז עברית")
        self.assertIsNone(resolve({}, language="en").prompt)

    def test_bad_paragraph_threshold_does_not_crash(self):
        self.assertEqual(resolve({"paragraph_threshold": "abc"}).paragraph_threshold, 0.0)
        self.assertEqual(resolve({"paragraph_threshold": "1.5"}).paragraph_threshold, 1.5)


class KwargsTests(unittest.TestCase):
    def test_batched_mode(self):
        s = resolve({"preset": "balanced"})
        kind, kw = build_transcribe_kwargs(s, "he", prompt="רמז", hotwords="מילה")
        self.assertEqual(kind, "batched")
        self.assertEqual(kw["batch_size"], 16)
        self.assertEqual(kw["beam_size"], 3)
        self.assertTrue(kw["condition_on_previous_text"])
        self.assertEqual(kw["initial_prompt"], "רמז")
        self.assertEqual(kw["hotwords"], "מילה")
        self.assertNotIn("vad_filter", kw)

    def test_sequential_mode(self):
        s = resolve({"preset": "accurate"})
        kind, kw = build_transcribe_kwargs(s, "he", prompt=None, hotwords=None)
        self.assertEqual(kind, "sequential")
        self.assertTrue(kw["vad_filter"])
        self.assertEqual(kw["vad_parameters"], vad_parameters(False))
        self.assertNotIn("batch_size", kw)
        self.assertTrue(kw["word_timestamps"])

    def test_batch_override_for_memory_retry(self):
        s = resolve({"preset": "fast"})
        _, kw = build_transcribe_kwargs(s, "he", prompt=None, hotwords=None, batch_size=2)
        self.assertEqual(kw["batch_size"], 2)

    def test_auto_language_is_sent_as_none(self):
        _, kw = build_transcribe_kwargs(resolve({}), "auto", prompt=None, hotwords=None)
        self.assertIsNone(kw["language"])

    def test_missing_beam_falls_back_to_one(self):
        _, kw = build_transcribe_kwargs(resolve({}), "he", prompt=None, hotwords=None)
        self.assertEqual(kw["beam_size"], 1)

    def test_normal_vad_keeps_quiet_speech(self):
        """הסף הנמוך הוא מה ששומר על דיבור שקט של אנשים רחוקים מהמכשיר."""
        self.assertLess(vad_parameters(False)["threshold"], vad_parameters(True)["threshold"])



def prompt_with_general_list(language, user_prompt, hotwords, loshon_kodesh):
    """כמו השרת: כשהמשתמש לא שלח מילים, מתווספת רשימה כללית."""
    return user_prompt, hotwords or "מדיניות, ניהול, תהליך"


def resolve_general(form, defaults=STREAM_DEFAULTS):
    return resolve_transcribe_settings(form, "he", presets=PRESETS, auto_batch_size=lambda: 8,
                                       resolve_prompt=prompt_with_general_list, defaults=defaults)


class GeneralHotwordsTests(unittest.TestCase):
    """רשימת המילים הכללית שהשרת מוסיף לבד, כשהמשתמש לא שלח מילים משלו."""

    def test_general_list_is_added_when_the_route_says_so(self):
        self.assertEqual(resolve_general({}, {**STREAM_DEFAULTS, "default_hotwords": True}).hotwords,
                         "מדיניות, ניהול, תהליך")

    def test_request_can_turn_the_general_list_off(self):
        self.assertIsNone(resolve_general({"default_hotwords": "0"},
                                          {**STREAM_DEFAULTS, "default_hotwords": True}).hotwords)

    def test_request_can_turn_the_general_list_on(self):
        self.assertEqual(resolve_general({"default_hotwords": "1"},
                                         {**STREAM_DEFAULTS, "default_hotwords": False}).hotwords,
                         "מדיניות, ניהול, תהליך")

    def test_route_default_decides_when_the_request_is_silent(self):
        self.assertIsNone(resolve_general({}, {**STREAM_DEFAULTS, "default_hotwords": False}).hotwords)
        self.assertIsNone(resolve_general({"default_hotwords": ""},
                                          {**STREAM_DEFAULTS, "default_hotwords": False}).hotwords)

    def test_words_the_user_chose_are_never_dropped(self):
        for route_default in (True, False):
            for raw in ("0", "1", None):
                form = {"hotwords": "טומאה, אוהל"}
                if raw is not None:
                    form["default_hotwords"] = raw
                settings = resolve_general(form, {**STREAM_DEFAULTS, "default_hotwords": route_default})
                self.assertEqual(settings.hotwords, "טומאה, אוהל")


if __name__ == "__main__":
    unittest.main()


# ── הגדרות פענוח שנשלחות רק במפורש ────────────────────────────────────
from transcribe_settings import (  # noqa: E402
    TranscribeSettings as _Settings, build_transcribe_kwargs as _build, optional_flag, optional_threshold,
)


def test_without_the_new_fields_the_engine_gets_exactly_what_it_got_before():
    # זו ההבטחה שהוספת ההגדרות אינה משנה שום תמלול קיים
    kind, kwargs = _build(_Settings(), "he", prompt=None, hotwords=None)
    assert kind == "batched" and "compression_ratio_threshold" not in kwargs and "vad_filter" not in kwargs
    kind, kwargs = _build(_Settings(fast_mode=False), "he", prompt=None, hotwords=None)
    assert kind == "sequential" and kwargs["vad_filter"] is True and "vad_parameters" in kwargs
    assert "compression_ratio_threshold" not in kwargs


def test_the_compression_threshold_is_passed_only_when_sent_and_only_if_sane():
    assert optional_threshold("2.8") == 2.8
    assert optional_threshold(None) is None and optional_threshold("") is None and optional_threshold("x") is None
    assert optional_threshold("0.2") is None and optional_threshold("99") is None      # מחוץ לטווח הסביר
    for fast in (True, False):
        _, kwargs = _build(_Settings(fast_mode=fast, compression_ratio_threshold=2.8), "he", prompt=None, hotwords=None)
        assert kwargs["compression_ratio_threshold"] == 2.8


def test_the_speech_detector_can_be_switched_off_only_in_continuous_transcription():
    assert optional_flag("0") is False and optional_flag("1") is True and optional_flag(None) is None
    kind, kwargs = _build(_Settings(fast_mode=False, vad_filter=False), "he", prompt=None, hotwords=None)
    assert kind == "sequential" and kwargs["vad_filter"] is False and "vad_parameters" not in kwargs
    # בתמלול בגושים הגלאי הוא מה שחותך את ההקלטה, ולכן הבקשה אינה משנה שם דבר
    kind, kwargs = _build(_Settings(fast_mode=True, vad_filter=False), "he", prompt=None, hotwords=None)
    assert kind == "batched" and "vad_filter" not in kwargs


def test_the_batched_speech_threshold_is_passed_only_when_sent():
    # בלי השדה: מצב מנות לא מקבל הגדרות גלאי בכלל, כמו קודם
    _, kwargs = _build(_Settings(fast_mode=True), "he", prompt=None, hotwords=None)
    assert "vad_parameters" not in kwargs
    _, kwargs = _build(_Settings(fast_mode=True, vad_threshold=0.35), "he", prompt=None, hotwords=None)
    assert kwargs["vad_parameters"] == {"threshold": 0.35, "min_silence_duration_ms": 160, "speech_pad_ms": 400}
    s = resolve({"vad_threshold": "0.35"})
    assert s.vad_threshold == 0.35
    assert resolve({"vad_threshold": "5"}).vad_threshold is None       # מחוץ לטווח
    assert resolve({}).vad_threshold is None


def test_the_temperature_fallback_can_be_switched_off_only_when_sent():
    for fast in (True, False):
        _, kwargs = _build(_Settings(fast_mode=fast), "he", prompt=None, hotwords=None)
        assert "temperature" not in kwargs                       # כמו קודם: ברירת המחדל של המנוע
        _, kwargs = _build(_Settings(fast_mode=fast, no_temperature_fallback=True), "he", prompt=None, hotwords=None)
        assert kwargs["temperature"] == 0.0
    assert resolve({"no_temperature_fallback": "1"}).no_temperature_fallback is True
    assert resolve({"no_temperature_fallback": "0"}).no_temperature_fallback is None
    assert resolve({}).no_temperature_fallback is None


def test_a_wide_beam_up_to_ten_reaches_the_engine_and_beyond_falls_back():
    # 09.12: נשלח 8 והשרת חזר בשקט ל-1, והמדידה של "רוחב 8" הייתה בפועל רוחב 1
    _, kwargs = _build(resolve({"beam_size": "8"}), "he", prompt=None, hotwords=None)
    assert kwargs["beam_size"] == 8
    assert resolve({"beam_size": "10"}).beam_size == 10
    assert resolve({"beam_size": "11"}).beam_size is None       # מחוץ לטווח
    assert resolve({"beam_size": "0"}).beam_size is None
    _, kwargs = _build(resolve({}), "he", prompt=None, hotwords=None)
    assert kwargs["beam_size"] == 1                              # בלי שדה: כמו קודם
