# -*- coding: utf-8 -*-
"""בדיקות לתיקוני השרת ממפת הכשלים של 06.12.2026: כתיבה בטוחה, ניקוי ברקע שלא מת, ומחיקת קבצים זמניים."""
import io
import os
import tempfile
import time
import unittest
import wave
from pathlib import Path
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


if __name__ == "__main__":
    unittest.main()
