# -*- coding: utf-8 -*-
"""נרמול עוצמה דינמי לפני התמלול (normalize=dynamic), 08.12.2026.

נמדד בענן על הקלטה ארוכה של משפטים בעוצמות שונות: משפטים שקטים שישבו ליד משפט חזק
נעלמו מהתמלול כולו; הנרמול הדינמי החזיר אותם. כאן בודקים שהמסנן עובד, שהוא מופעל רק
כשמבקשים, ושהקובץ שנוצר נמחק בסוף.
"""
import io
import math
import os
import struct
import tempfile
import unittest
import wave
from unittest.mock import patch

import transcribe_server as server


def write_wav(path: str, loud_seconds: float = 2.0, quiet_seconds: float = 2.0) -> None:
    """צליל חזק ואחריו אותו צליל שקט פי 100 — כמו משפט שקט ליד משפט חזק."""
    frames = []
    for i in range(int(16000 * (loud_seconds + quiet_seconds))):
        amplitude = 16000 if i < 16000 * loud_seconds else 160
        frames.append(struct.pack("<h", int(amplitude * math.sin(2 * math.pi * 300 * i / 16000))))
    with wave.open(path, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"".join(frames))


def rms(path: str, start: float, end: float) -> float:
    with wave.open(path, "rb") as wav:
        rate = wav.getframerate()
        wav.setpos(int(start * rate))
        data = wav.readframes(int((end - start) * rate))
    samples = struct.unpack(f"<{len(data) // 2}h", data)
    return math.sqrt(sum(s * s for s in samples) / len(samples))


class NormalizeModeTest(unittest.TestCase):
    def test_only_explicit_values_turn_it_on(self):
        self.assertEqual(server._normalize_mode("1"), "loudnorm")
        self.assertEqual(server._normalize_mode("dynamic"), "dynamic")
        for value in (None, "", "0", "no", "כן"):
            self.assertIsNone(server._normalize_mode(value))


@unittest.skipUnless(server._check_ffmpeg(), "אין ffmpeg")
class DynamicFilterTest(unittest.TestCase):
    def test_dynamic_normalization_lifts_the_quiet_part(self):
        """משפט של 6 שניות ששקט פי 100 מהמשפט שלפניו. החלון של המסנן הוא כ-2.25 שניות (15 חלונות
        של 150 מילישניות), ולכן קטע שקט קצר מזה, כמו שאלה של שנייה, כמעט לא מורם. זו מגבלה ידועה."""
        with tempfile.TemporaryDirectory() as folder:
            source = os.path.join(folder, "in.wav")
            write_wav(source, 6.0, 6.0)
            before = rms(source, 2.0, 4.0) / rms(source, 8.0, 10.0)        # פי 100
            out = server._normalize_audio(source, "dynamic")
            self.assertNotEqual(out, source)
            after = rms(out, 2.0, 4.0) / rms(out, 8.0, 10.0)
            self.assertGreater(before, 50)
            self.assertLess(after, before / 5)                        # הפער קטן לפחות פי 5

    def test_default_mode_is_still_loudnorm(self):
        with tempfile.TemporaryDirectory() as folder:
            source = os.path.join(folder, "in.wav")
            write_wav(source)
            calls = []
            import subprocess

            def spy(cmd, **kwargs):
                calls.append(cmd)
                return subprocess.CompletedProcess(cmd, 1, b"", b"")

            with patch("subprocess.run", spy):
                server._normalize_audio(source)
            self.assertIn(server.LOUDNORM_CHAIN, calls[0])


class StreamRouteTest(unittest.TestCase):
    """במסלול שמדידות השיעורים משתמשות בו: הנרמול רץ רק כשמבקשים, והקובץ שנוצר נמחק."""

    def tearDown(self):
        if server._transcribe_lock.locked():
            server._gpu_job_release()

    def _post(self, **fields):
        seen = []
        made = {}

        def fake_normalize(path, mode="loudnorm"):
            seen.append(mode)
            made["path"] = path + "_norm.wav"
            with open(made["path"], "wb") as handle:
                handle.write(b"RIFF")
            return made["path"]

        class BrokenModel:              # התמלול עצמו לא חשוב כאן; נכשל מיד אחרי הנרמול
            def transcribe(self, *args, **kwargs):
                raise RuntimeError("מנוע מדומה")

        buffer = io.BytesIO()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a.wav")
            write_wav(path, 0.2, 0.0)
            buffer.write(open(path, "rb").read())
        buffer.seek(0)
        with patch.object(server, "_normalize_audio", fake_normalize), \
                patch.object(server, "load_model", lambda *a, **k: BrokenModel()):
            response = server.app.test_client().post("/transcribe-stream", data={
                "file": (buffer, "a.wav"), "language": "he", "fast_mode": "0", **fields},
                content_type="multipart/form-data")
            response.get_data()          # מריץ את כל הזרם, כולל הניקוי
        return seen, made.get("path")

    def test_dynamic_runs_only_when_asked_and_the_file_is_removed(self):
        seen, path = self._post(normalize="dynamic")
        self.assertEqual(seen, ["dynamic"])
        self.assertFalse(os.path.exists(path))

    def test_no_normalization_by_default(self):
        seen, _ = self._post()
        self.assertEqual(seen, [])
