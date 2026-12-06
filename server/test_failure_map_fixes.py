# -*- coding: utf-8 -*-
"""בדיקות לתיקוני השרת ממפת הכשלים של 06.12.2026: כתיבה בטוחה, ניקוי ברקע שלא מת, ומחיקת קבצים זמניים."""
import io
import os
import tempfile
import time
import unittest
import wave
from pathlib import Path
import unittest.mock
from unittest.mock import patch

import transcribe_server as server
import training_routes


def make_wav(seconds: float = 0.2) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * int(16000 * seconds))
    return buffer.getvalue()


class SafeWriteTest(unittest.TestCase):
    def test_failed_write_keeps_the_old_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "trained_models.json"
            path.write_text("[\"ישן\"]", encoding="utf-8")
            real_write = Path.write_text

            def crash_midway(self, text, **kwargs):
                real_write(self, text[:3], **kwargs)          # נכתב חלק, ואז נפילה
                raise OSError("הכונן מלא")

            with patch.object(Path, "write_text", crash_midway):
                with self.assertRaises(OSError):
                    training_routes._write_text_safely(path, "[\"חדש\"]")
            self.assertEqual(path.read_text(encoding="utf-8"), "[\"ישן\"]")

    def test_write_replaces_and_leaves_no_temporary_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "active_model.json"
            training_routes._write_text_safely(path, "{\"active\": \"א\"}")
            training_routes._write_text_safely(path, "{\"active\": \"ב\"}")
            self.assertEqual(path.read_text(encoding="utf-8"), "{\"active\": \"ב\"}")
            self.assertEqual(sorted(os.listdir(folder)), ["active_model.json"])


class EvictionLoopTest(unittest.TestCase):
    def test_one_bad_round_does_not_kill_the_loop(self):
        calls = []

        def once():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("dictionary changed size during iteration")
            if len(calls) == 3:
                raise KeyboardInterrupt      # רק כדי לצאת מהלולאה האינסופית בבדיקה

        with patch.object(server, "_evict_stale_models_once", side_effect=once), \
                patch.object(server.time, "sleep", lambda _seconds: None):
            with self.assertRaises(KeyboardInterrupt):
                server._evict_stale_models()
        self.assertEqual(len(calls), 3)      # אחרי התקלה בסבב הראשון — הלולאה המשיכה

    def test_old_video_downloads_are_removed(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old, fresh = root / "ישן", root / "חדש"
            old.mkdir()
            fresh.mkdir()
            (old / "a.mp4").write_bytes(b"x")
            past = time.time() - server.YT_JOB_TTL_SECONDS - 60
            os.utime(old, (past, past))
            with patch.object(server, "_YT_ROOT", root):
                server._evict_stale_models_once()
            self.assertFalse(old.exists())
            self.assertTrue(fresh.exists())


class RejectedUploadTest(unittest.TestCase):
    def test_unknown_model_does_not_leave_the_upload_behind(self):
        before = set(os.listdir(tempfile.gettempdir()))
        client = server.app.test_client()
        response = client.post("/transcribe-stream", data={
            "file": (io.BytesIO(make_wav()), "a.wav"), "model": "מנוע-שלא-קיים", "language": "he"},
            content_type="multipart/form-data")
        self.assertEqual(response.status_code, 400)
        left = {name for name in set(os.listdir(tempfile.gettempdir())) - before if name.endswith(".wav")}
        self.assertEqual(left, set())


class GpuQueueTest(unittest.TestCase):
    """תור אחד לכרטיס המסך (מפת הכשלים, ממצא 9)."""

    def tearDown(self):
        if server._transcribe_lock.locked():
            server._gpu_job_release()

    def test_busy_card_answers_busy_instead_of_running_in_parallel(self):
        self.assertTrue(server._gpu_job_acquire("עבודה אחרת", timeout=1))
        response = server.app.test_client().post("/transcribe", data={
            "file": (io.BytesIO(make_wav()), "a.wav"), "queue_wait": "0"}, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 503)
        self.assertTrue(response.get_json()["busy"])
        self.assertTrue(server._transcribe_lock.locked())      # העבודה האחרת עדיין מחזיקה בתור

    def test_queue_is_released_even_when_the_job_fails(self):
        @server.gpu_exclusive("בדיקה", timeout=1)
        def failing():
            self.assertTrue(server._transcribe_lock.locked())
            raise RuntimeError("נפל")

        with server.app.test_request_context("/", method="POST"):
            with self.assertRaises(RuntimeError):
                failing()
        self.assertFalse(server._transcribe_lock.locked())

    def test_stream_holds_the_queue_until_it_ends_or_is_closed(self):
        def events():
            yield "א"
            yield "ב"

        stream = server.gpu_exclusive_stream(events(), "בדיקה", timeout=1)
        self.assertEqual(next(stream), "א")
        self.assertTrue(server._transcribe_lock.locked())
        stream.close()                                          # הדפדפן נסגר באמצע
        self.assertFalse(server._transcribe_lock.locked())
        self.assertEqual(list(server.gpu_exclusive_stream(events(), "בדיקה", timeout=1)), ["א", "ב"])
        self.assertFalse(server._transcribe_lock.locked())

    def test_stream_on_a_busy_card_sends_a_busy_message(self):
        self.assertTrue(server._gpu_job_acquire("עבודה אחרת", timeout=1))
        out = list(server.gpu_exclusive_stream(iter(["לא אמור לרוץ"]), "בדיקה", timeout=0))
        self.assertEqual(len(out), 1)
        self.assertIn("busy", out[0])

    def test_watchdog_sees_any_gpu_job_as_busy(self):
        import activity_marker
        self.assertTrue(server._gpu_job_acquire("זיהוי דוברים", timeout=1))
        self.assertNotEqual(activity_marker.describe(server._transcribe_lock.locked(), None),
                            activity_marker.describe(False, None))


class PreloadTest(unittest.TestCase):
    """הטעינה המוקדמת מזהה מנוע שכבר טעון בכל דיוק, ולא מפנה מנועים באמצע עבודה (ממצא 13)."""

    def setUp(self):
        self.saved = dict(server._model_cache)
        server._model_cache.clear()

    def tearDown(self):
        server._model_cache.clear()
        server._model_cache.update(self.saved)
        if server._transcribe_lock.locked():
            server._gpu_job_release()

    def events(self, body):
        response = server.app.test_client().post("/preload-stream", json=body)
        return [line for line in response.get_data(as_text=True).splitlines() if line.startswith("data: ")]

    def test_engine_loaded_in_another_precision_counts_as_ready(self):
        server._model_cache["מנוע-בדיקה::int8_float16"] = object()
        out = self.events({"model": "מנוע-בדיקה"})
        self.assertEqual(len(out), 1)
        self.assertIn("ready", out[0])

    def test_preload_waits_its_turn_and_does_not_evict(self):
        server._model_cache["מנוע-אחר::int8_float16"] = object()
        self.assertTrue(server._gpu_job_acquire("תמלול שרץ", timeout=1))
        with unittest.mock.patch.object(server, "_gpu_job_acquire", lambda label, timeout=0: False):
            out = self.events({"model": "מנוע-בדיקה"})
        self.assertIn("busy", out[-1])
        self.assertIn("מנוע-אחר::int8_float16", server._model_cache)     # לא פונה באמצע התמלול


class DefaultModelTest(unittest.TestCase):
    """בקשה בלי מנוע מקבלת תמיד את אותו מנוע — לא "מה שנטען אחרון" (ממצא 14)."""

    def test_default_does_not_depend_on_the_last_loaded_engine(self):
        with patch("training_routes.recommended_trained_model", return_value=None):
            first = server._request_default_model("he")
            with patch.object(server, "_current_model_id", "large-v3"):
                self.assertEqual(server._request_default_model("he"), first)
        self.assertEqual(first, "ivrit-ai/whisper-large-v3-turbo-ct2")

    def test_hebrew_uses_the_engine_recommended_on_this_computer(self):
        with patch("training_routes.recommended_trained_model", return_value="lora:בדיקה"):
            self.assertEqual(server._request_default_model("he"), "lora:בדיקה")
            self.assertEqual(server._request_default_model("en"), "large-v3-turbo")

    def test_recommended_engine_must_pass_the_gate(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "trained_models.json"
            path.write_text("[{\"model_id\": \"lora:x\", \"recommended\": true, \"ct2_path\": \"לא-קיים\"}]",
                            encoding="utf-8")
            with patch.object(training_routes, "TRAINED_MODELS_FILE", path):
                self.assertIsNone(training_routes.recommended_trained_model())


class TranscribeRouteSettingsTest(unittest.TestCase):
    """כתובת התמלול הרגילה בונה את ההגדרות באותו מקור כמו התמלול הזורם (ממצא 14)."""

    def post(self, **fields):
        seen = {}

        def fake_load(model_id, compute_type_override=None):
            seen["compute_type"] = compute_type_override
            raise RuntimeError("עוצרים כאן — רק בודקים מה הגיע לטעינה")

        with patch.object(server, "load_model", fake_load):
            server.app.test_client().post("/transcribe", data={
                "file": (io.BytesIO(make_wav()), "a.wav"), "language": "he",
                "model": "ivrit-ai/whisper-large-v3-ct2", **fields}, content_type="multipart/form-data")
        return seen

    def test_requested_precision_reaches_the_engine(self):
        self.assertEqual(self.post(compute_type="float16")["compute_type"], "float16")

    def test_without_a_request_the_precision_is_left_to_the_engine_default(self):
        self.assertIsNone(self.post()["compute_type"])

    def test_route_defaults_match_what_it_did_before(self):
        self.assertEqual(server.TRANSCRIBE_ROUTE_DEFAULTS["beam_size"], 3)
        self.assertTrue(server.TRANSCRIBE_ROUTE_DEFAULTS["no_condition_prev"])


if __name__ == "__main__":
    unittest.main()
