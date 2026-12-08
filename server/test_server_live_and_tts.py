# -*- coding: utf-8 -*-
"""בדיקות לליבת השרת, סבב שלישי: תמלול חי (‎/transcribe-live‎) והקראה (‎/tts/speak‎).

בלי כרטיס מסך, בלי מנוע תמלול ובלי מנוע הקראה: מנועים מדומים. מה שנבדק:

  תמלול חי    קטע שקט קטן לא מגיע למנוע; כשהכרטיס תפוס עונים 429 מהר ולא נתקעים;
              ההקשר מהקטע הקודם נכנס להנחיה; הסבב הסופי מדויק יותר (רוחב חיפוש 3, חותמות
              זמן); התור משתחרר והקובץ הזמני נמחק בכל מקרה.

  הקראה      קלט שגוי נדחה לפני כל עבודה; צלילים שהמנוע לא מכיר עוצרים את ההקראה במקום
              לזרוק אותם בשקט; הקובץ שחוזר הוא WAV תקין, עם הכותרות שהדף קורא.
"""
import io
import os
import tempfile
import types
import unittest
import wave
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import transcribe_server as server


def make_wav(seconds: float = 1.0) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x01" * int(16000 * seconds))
    return buffer.getvalue()


def lock_is_free() -> bool:
    if server._transcribe_lock.acquire(blocking=False):
        server._transcribe_lock.release()
        return True
    return False


class _LiveEngine:
    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail

    def transcribe(self, path, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise self.fail
        word = lambda w, s, e, p: SimpleNamespace(word=f" {w}", start=s, end=e, probability=p)
        segments = [
            SimpleNamespace(text=" אמר רבא ", words=[word("אמר", 0.0, 0.3, 0.9), word("רבא", 0.35, 0.6, 0.7)]),
            SimpleNamespace(text="   ", words=None),                      # קטע ריק: לא נכנס לטקסט
            SimpleNamespace(text=" הלכה ", words=None),
        ]
        return iter(segments), SimpleNamespace(language="he", duration=5.0)


class LiveTranscriptionTest(unittest.TestCase):
    def setUp(self):
        self._folder = tempfile.TemporaryDirectory()
        self.addCleanup(self._folder.cleanup)
        self.temp = self._folder.name
        self.engine = _LiveEngine()
        for stub in (patch.object(tempfile, "tempdir", self.temp),
                     patch.object(server, "load_model", return_value=self.engine),
                     patch.object(server, "_fit_whisper_prompt_budget", side_effect=lambda m, p, h: (p, h))):
            stub.start()
            self.addCleanup(stub.stop)
        self.client = server.app.test_client()

    def post(self, payload=None, **form):
        data = {"file": (io.BytesIO(make_wav() if payload is None else payload), "chunk.wav"), "language": "he", **form}
        return self.client.post("/transcribe-live", data=data, content_type="multipart/form-data")

    def test_no_file(self):
        self.assertEqual(self.client.post("/transcribe-live", data={}).status_code, 400)

    def test_a_tiny_chunk_is_treated_as_silence_without_the_engine(self):
        body = self.post(payload=b"x" * 500).get_json()
        self.assertTrue(body["silent"])
        self.assertEqual(body["text"], "")
        self.assertEqual(self.engine.calls, [])
        self.assertEqual(os.listdir(self.temp), [])

    def test_a_tiny_final_chunk_is_still_transcribed(self):
        self.post(payload=b"x" * 500, final="1")
        self.assertEqual(len(self.engine.calls), 1)

    def test_when_the_card_is_busy_the_answer_is_quick_and_clean(self):
        busy = SimpleNamespace(acquire=lambda timeout=None, blocking=True: False,
                               release=lambda: self.fail("שחרור של תור שלא נתפס"))
        with patch.object(server, "_transcribe_lock", busy):
            response = self.post()
        self.assertEqual(response.status_code, 429)
        self.assertIn("retry_after_ms", response.get_json())
        self.assertEqual(self.engine.calls, [])
        self.assertEqual(os.listdir(self.temp), [])

    def test_a_live_chunk_carries_the_previous_words(self):
        body = self.post(context="ואמר רב פפא").get_json()
        call = self.engine.calls[0]
        self.assertTrue(call["initial_prompt"].endswith(" ואמר רב פפא"), call["initial_prompt"])
        self.assertEqual(call["beam_size"], 2)
        self.assertFalse(call["word_timestamps"])
        self.assertFalse(call["condition_on_previous_text"])
        self.assertEqual(body["text"], "אמר רבא הלכה")
        self.assertFalse(body["final"])
        self.assertTrue(lock_is_free(), "התור לא שוחרר")
        self.assertEqual(os.listdir(self.temp), [])

    def test_the_final_pass_is_the_accurate_one(self):
        body = self.post(final="1", context="לא אמור להיכנס").get_json()
        call = self.engine.calls[0]
        self.assertEqual(call["beam_size"], 3)
        self.assertTrue(call["word_timestamps"])
        self.assertTrue(call["condition_on_previous_text"])
        self.assertNotIn("לא אמור להיכנס", call["initial_prompt"] or "")
        self.assertTrue(body["final"])
        self.assertEqual(body["confidence"], 0.8)
        self.assertEqual([w["word"] for w in body["wordTimings"]], ["אמר", "רבא"])

    def test_an_engine_failure_releases_the_card_and_cleans_up(self):
        self.engine.fail = RuntimeError("CUDA out of memory")
        response = self.post()
        self.assertEqual(response.status_code, 500)
        self.assertTrue(lock_is_free(), "תקלה במנוע השאירה את הכרטיס תפוס")
        self.assertEqual(os.listdir(self.temp), [])


class _PhonemeResult(SimpleNamespace):
    pass


class _TtsEngine:
    def __init__(self, available=True, fail=None, samples=None):
        self._available = available
        self.fail = fail
        self.samples = samples
        self.calls = []

    def available(self):
        return self._available

    def missing_files(self):
        return ["model.onnx"]

    def synthesize(self, ipa, **kwargs):
        self.calls.append((ipa, kwargs))
        if self.fail:
            raise self.fail
        wav = self.samples if self.samples is not None else np.array([0.0, 0.5, -0.5, 1.5, -2.0], dtype=np.float32)
        return wav, 24000


class _TtsError(Exception):
    pass


class TtsSpeakTest(unittest.TestCase):
    def setUp(self):
        self.engine = _TtsEngine()
        self.phonemize_result = _PhonemeResult(ipa="ʃaˈlom", warnings=["w"], per_word=[("שָׁלוֹם", "ʃaˈlom")], unsupported=[])
        self.nikud_calls = []
        hp = types.SimpleNamespace(phonemize=lambda text, **kw: self.phonemize_result)
        be = types.SimpleNamespace(get_engine=lambda: self.engine, BlueTtsError=_TtsError)
        nikud = SimpleNamespace(available=lambda: True,
                                add_nikud_if_missing=lambda text: (self.nikud_calls.append(text) or ("שָׁלוֹם", True)))
        hn = types.SimpleNamespace(get_nikud=lambda: nikud)
        stub = patch.object(server, "_tts_modules", return_value=(hp, be, hn))
        stub.start()
        self.addCleanup(stub.stop)
        self.client = server.app.test_client()

    def speak(self, **body):
        return self.client.post("/tts/speak", json=body)

    def test_bad_input_is_refused_before_any_work(self):
        self.assertEqual(self.speak().status_code, 400)
        for field, value in (("steps", "many"), ("cfg", "x"), ("speed", "fast")):
            with self.subTest(field=field):
                self.assertEqual(self.speak(text="שלום", **{field: value}).status_code, 400)
        self.assertEqual(self.engine.calls, [])

    def test_missing_engine_files_are_reported(self):
        self.engine._available = False
        response = self.speak(text="שלום")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["missingFiles"], ["model.onnx"])

    def test_unknown_sounds_stop_the_reading_instead_of_being_dropped(self):
        self.phonemize_result.unsupported = ["ʕ"]
        response = self.speak(text="עולם")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.get_json()["unsupported"], ["ʕ"])
        self.assertEqual(self.engine.calls, [])

    def test_the_answer_is_a_valid_clipped_wav_with_the_headers_the_page_reads(self):
        response = self.speak(text="שלום", speed=9, steps=1000, cfg=0)
        self.assertEqual(response.status_code, 200, response.data[:200])
        self.assertEqual(response.mimetype, "audio/wav")
        with wave.open(io.BytesIO(response.data)) as handle:
            self.assertEqual(handle.getframerate(), 24000)
            self.assertEqual(handle.getnchannels(), 1)
            frames = np.frombuffer(handle.readframes(handle.getnframes()), dtype="<i2")
        self.assertEqual(frames.tolist(), [0, 16383, -16383, 32767, -32767])
        for header in ("X-Tts-Seconds", "X-Tts-Elapsed", "X-Tts-Ipa-Length", "X-Tts-Warnings"):
            self.assertIn(header, response.headers)
        self.assertIn("X-Tts-Seconds", response.headers["Access-Control-Expose-Headers"])
        ipa, kwargs = self.engine.calls[0]
        self.assertEqual(ipa, "ʃaˈlom")
        self.assertEqual((kwargs["speed"], kwargs["steps"], kwargs["cfg"]), (2.0, 64, 3.0))
        self.assertEqual(self.nikud_calls, ["שלום"])

    def test_sounds_sent_directly_skip_nikud_and_conversion(self):
        response = self.speak(ipa="ʃaˈlom", text="")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.nikud_calls, [])

    def test_engine_errors(self):
        self.engine.fail = _TtsError("קול לא מוכר")
        self.assertEqual(self.speak(text="שלום").status_code, 422)
        self.engine.fail = RuntimeError("boom")
        self.assertEqual(self.speak(text="שלום").status_code, 500)


if __name__ == "__main__":
    unittest.main()
