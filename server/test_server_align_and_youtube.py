# -*- coding: utf-8 -*-
"""בדיקות לליבת השרת, סבב שני: יישור טקסט לשמע, זיהוי דוברים, וכתובות יוטיוב.

בלי כרטיס מסך, בלי whisperx אמיתי ובלי yt-dlp אמיתי. מה שנבדק:

  יישור טקסט     הטקסט שהמשתמש תיקן נשמר מילה במילה; המקטעים תקינים (התחלה לפני סוף);
                 המנוע הקודם חוזר אחרי היישור; הקובץ הזמני נמחק בכל מקרה.

  יוטיוב         רק כתובת יוטיוב אמיתית עוברת, והכתובת מגיעה ל-yt-dlp כארגומנט אחד,
                 בלי מעטפת: אי אפשר להזריק לה אפשרויות כמו ‎--exec‎.
"""
import io
import os
import sys
import tempfile
import types
import unittest
import wave
from types import SimpleNamespace
from unittest.mock import patch

import transcribe_server as server


def make_wav(seconds: float = 0.5) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x01" * int(16000 * seconds))
    return buffer.getvalue()


class _Case(unittest.TestCase):
    def setUp(self):
        server._rate_limit_store.clear()
        self.addCleanup(server._rate_limit_store.clear)
        self._folder = tempfile.TemporaryDirectory()
        self.addCleanup(self._folder.cleanup)
        self.temp = self._folder.name
        stub = patch.object(tempfile, "tempdir", self.temp)
        stub.start()
        self.addCleanup(stub.stop)
        self.client = server.app.test_client()

    def leftovers(self):
        return sorted(os.listdir(self.temp))


def timings(words, start=0.0, step=0.5, gap_after=None):
    out, t = [], start
    for index, _ in enumerate(words):
        out.append({"start": round(t, 3), "end": round(t + step * 0.8, 3)})
        t += step
        if gap_after is not None and index == gap_after:
            t += 2.0
    return out


class AlignmentSegmentsTest(unittest.TestCase):
    """בניית המקטעים ש-whisperx מקבל: הטקסט לא משתנה, והמקטעים תקינים."""

    def joined(self, segments):
        return " ".join(segment["text"] for segment in segments)

    def test_no_words(self):
        self.assertEqual(server._alignment_segments("   ", None, 10.0), [])

    def test_without_timings_the_whole_text_is_one_segment(self):
        text = "אמר רבא הלכה כרבי יוחנן"
        self.assertEqual(server._alignment_segments(text, None, 12.3456),
                         [{"start": 0.0, "end": 12.346, "text": text}])
        wrong_count = timings(text.split()[:3])
        self.assertEqual(len(server._alignment_segments(text, wrong_count, 12.0)), 1)

    def test_splits_on_a_pause_and_keeps_every_word(self):
        words = "שבת דף ב עמוד א מתניתין יציאות השבת שתים שהן ארבע".split()
        segments = server._alignment_segments(" ".join(words), timings(words, gap_after=4), 30.0)
        self.assertEqual(len(segments), 2)
        self.assertEqual(self.joined(segments), " ".join(words))
        self.assertEqual(segments[0]["start"], 0.0, "ריפוד של 0.6 לא יורד מתחת לאפס")

    def test_long_speech_is_split_by_time_and_by_word_count(self):
        words = [f"מילה{index}" for index in range(300)]
        segments = server._alignment_segments(" ".join(words), timings(words, step=0.1), 40.0)
        self.assertTrue(all(len(segment["text"].split()) <= 120 for segment in segments))
        self.assertEqual(self.joined(segments), " ".join(words))
        long_words = [f"מילה{index}" for index in range(60)]
        by_time = server._alignment_segments(" ".join(long_words), timings(long_words, step=1.0), 70.0)
        self.assertTrue(all(segment["end"] - segment["start"] <= 24.0 + 1.2 + 1.0 for segment in by_time))

    def test_every_segment_ends_after_it_starts(self):
        """תזמונים שהדף שלח מעבר לאורך השמע (למשל אחרי חיתוך) לא יוצרים מקטע הפוך."""
        words = "אמר רבא הלכה כרבי יוחנן ואמר רב פפא".split()
        beyond = timings(words, start=9.0, step=1.0)
        for duration in (10.0, 5.0, 0.1):
            with self.subTest(duration=duration):
                segments = server._alignment_segments(" ".join(words), beyond, duration)
                self.assertEqual(self.joined(segments), " ".join(words))
                for segment in segments:
                    self.assertLessEqual(segment["start"], segment["end"], segment)
                    self.assertLessEqual(segment["end"], round(duration, 3), segment)


class _FakeWhisperX(types.ModuleType):
    def __init__(self, word_segments=None, fail=None):
        super().__init__("whisperx")
        self.word_segments = word_segments
        self.fail = fail
        self.align_calls = []

    def load_audio(self, path):
        return [0.0] * (16000 * 3)        # שלוש שניות

    def load_align_model(self, language_code, device):
        return object(), {"language": language_code}

    def align(self, segments, model, meta, path, device, return_char_alignments=False):
        self.align_calls.append(segments)
        if self.fail:
            raise self.fail
        return {"word_segments": self.word_segments or []}


class AlignTextRouteTest(_Case):
    TEXT = "אמר רבא הלכה כרבי יוחנן"

    def setUp(self):
        super().setUp()
        for stub in (patch.object(server, "_evict_all_whisper_models"),
                     patch.object(server, "_cleanup_gpu_memory"),
                     patch.object(server, "_current_model_id", "previous-engine")):
            stub.start()
            self.addCleanup(stub.stop)
        self.restored = []
        stub = patch.object(server, "load_model", side_effect=lambda model_id, *a, **k: self.restored.append(model_id))
        stub.start()
        self.addCleanup(stub.stop)

    def post(self, whisperx_module, **form):
        data = {"file": (io.BytesIO(make_wav()), "a.wav"), "text": self.TEXT, **form}
        with patch.dict(sys.modules, {"whisperx": whisperx_module}):
            return self.client.post("/align-text", data=data, content_type="multipart/form-data")

    def test_bad_requests(self):
        self.assertEqual(self.client.post("/align-text", data={"text": "x"}).status_code, 400)
        self.assertEqual(self.post(_FakeWhisperX(), text="   ").status_code, 400)
        self.assertEqual(self.post(_FakeWhisperX(), approximate_timings="{bad").status_code, 400)
        self.assertEqual(self.leftovers(), [])

    def test_without_whisperx_the_answer_says_how_to_install(self):
        response = self.post(None)
        self.assertEqual(response.status_code, 503)
        self.assertIn("install", response.get_json())
        self.assertEqual(self.leftovers(), [])
        self.assertEqual(self.restored, ["previous-engine"])

    def test_alignment_with_the_page_timings(self):
        import json
        words = self.TEXT.split()
        fake = _FakeWhisperX(word_segments=[
            {"word": "אמר", "start": 0.1, "end": 0.3, "score": 0.9},
            {"word": "רבא", "start": 0.35, "end": 0.6, "score": 0.8},
            {"word": "הלכה", "start": 0.7, "end": 0.5, "score": 0.9},       # סוף לפני התחלה: מסונן
            {"word": "", "start": 0.8, "end": 0.9},                          # מילה ריקה: מסוננת
            {"word": "כרבי", "start": None, "end": 1.0},                     # בלי זמן: מסונן
            {"word": "יוחנן", "start": 1.1, "end": 1.4, "score": 0.7},
        ])
        response = self.post(fake, approximate_timings=json.dumps(timings(words)))
        self.assertEqual(response.status_code, 200, response.data[:300])
        body = response.get_json()
        self.assertEqual(body["alignmentSource"], "provided-timings")
        self.assertEqual([item["word"] for item in body["wordTimings"]], ["אמר", "רבא", "יוחנן"])
        self.assertEqual(body["inputWordCount"], 5)
        self.assertEqual(body["alignedWordCount"], 3)
        self.assertEqual(body["coverage"], 0.6)
        self.assertTrue(body["monotonic"])
        self.assertEqual(" ".join(segment["text"] for segment in fake.align_calls[0]), self.TEXT)
        self.assertEqual(self.restored, ["previous-engine"], "המנוע הקודם לא חזר אחרי היישור")
        self.assertEqual(self.leftovers(), [])

    def test_without_timings_the_server_bootstraps_them(self):
        fake = _FakeWhisperX(word_segments=[{"word": "אמר", "start": 0.1, "end": 0.2, "score": 0.5}])
        with patch.object(server, "_bootstrap_alignment_timings", return_value=(None, 0.42)) as bootstrap:
            response = self.post(fake)
        self.assertEqual(response.status_code, 200)
        bootstrap.assert_called_once()
        self.assertEqual(response.get_json()["alignmentSource"], "local-whisper-bootstrap")
        self.assertEqual(response.get_json()["evidenceCoverage"], 0.42)

    def test_a_failed_alignment_restores_the_engine_and_cleans_up(self):
        import json
        fake = _FakeWhisperX(fail=RuntimeError("CUDA out of memory"))
        response = self.post(fake, approximate_timings=json.dumps(timings(self.TEXT.split())))
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.restored, ["previous-engine"])
        self.assertEqual(self.leftovers(), [])


class _Seg(SimpleNamespace):
    pass


class _DiarizeEngine:
    """מנוע מדומה לזיהוי דוברים: ארבעה קטעים, עם שתי הפסקות ארוכות."""

    def __init__(self):
        self.calls = []

    def transcribe(self, path, **kwargs):
        self.calls.append(kwargs)
        word = lambda text, start, end: SimpleNamespace(word=f" {text}", start=start, end=end, probability=0.9)
        segments = [
            _Seg(text=" שלום לכולם ", start=0.0, end=1.0, words=[word("שלום", 0.0, 0.4), word("לכולם", 0.5, 1.0)]),
            _Seg(text=" מה שלומך ", start=1.2, end=2.0, words=None),          # הפסקה קצרה: אותו דובר
            _Seg(text=" ברוך השם ", start=4.0, end=5.0, words=None),          # הפסקה של 2 שניות: דובר אחר
            _Seg(text=" יפה מאוד ", start=7.5, end=8.0, words=None),          # עוד הפסקה ארוכה
        ]
        return iter(segments), SimpleNamespace(duration=8.0, language="he")


class DiarizeSilenceGapTest(_Case):
    """‎/diarize‎ במצב silence-gap: דובר מתחלף אחרי שתיקה ארוכה, בלי pyannote ובלי whisperx."""

    def setUp(self):
        super().setUp()
        self.engine = _DiarizeEngine()
        for stub in (patch.object(server, "load_model", return_value=self.engine),
                     patch.object(server.engine_report, "machine_pressure", return_value={})):
            stub.start()
            self.addCleanup(stub.stop)

    def post(self, **form):
        data = {"file": (io.BytesIO(make_wav()), "שיחה.wav"), "diarization_engine": "silence-gap", **form}
        return self.client.post("/diarize", data=data, content_type="multipart/form-data")

    def test_bad_requests_are_400_not_a_crash(self):
        self.assertEqual(self.client.post("/diarize", data={}).status_code, 400)
        for field, value in (("diarization_engine", "magic"), ("min_gap", "abc"), ("min_gap", "nan"),
                             ("min_gap", "-1"), ("expected_speakers", "two"), ("expected_speakers", "2.5")):
            with self.subTest(field=field, value=value):
                response = self.post(**{field: value})
                self.assertEqual(response.status_code, 400, response.data[:200])
                self.assertIn("error", response.get_json())
                server._rate_limit_store.clear()
        self.assertEqual(self.engine.calls, [], "בקשה שגויה הגיעה למנוע")
        self.assertEqual(self.leftovers(), [])

    def test_the_streamed_route_checks_the_numbers_too(self):
        for field, value in (("min_gap", "abc"), ("expected_speakers", "two"), ("min_gap", "inf")):
            with self.subTest(field=field, value=value):
                data = {"file": (io.BytesIO(make_wav()), "a.wav"), field: value}
                response = self.client.post("/diarize-stream", data=data, content_type="multipart/form-data")
                self.assertEqual(response.status_code, 400, response.data[:200])
                server._rate_limit_store.clear()
        self.assertEqual(self.leftovers(), [])

    def test_speakers_change_after_a_long_silence(self):
        response = self.post()
        self.assertEqual(response.status_code, 200, response.data[:300])
        body = response.get_json()
        self.assertEqual(body["diarization_method"], "silence-gap")
        self.assertEqual([segment["speaker_label"] for segment in body["segments"]],
                         ["דובר 1", "דובר 1", "דובר 2", "דובר 3"])
        self.assertEqual(body["speaker_count"], 3)
        self.assertEqual(body["text"], "שלום לכולם מה שלומך ברוך השם יפה מאוד")
        self.assertEqual(body["segments"][0]["words"][0], {"word": "שלום", "start": 0.0, "end": 0.4, "probability": 0.9})
        self.assertEqual(self.leftovers(), [])

    def test_expected_speakers_and_min_gap_are_respected(self):
        two = self.post(expected_speakers="2").get_json()
        self.assertEqual([segment["speaker_label"] for segment in two["segments"]],
                         ["דובר 1", "דובר 1", "דובר 2", "דובר 1"])
        server._rate_limit_store.clear()
        patient = self.post(min_gap="3").get_json()
        self.assertEqual(patient["speaker_count"], 1, "שתיקה של 2 שניות לא אמורה להחליף דובר כשהסף 3")

    def test_an_engine_failure_is_500_and_cleans_up(self):
        def broken(*_args, **_kwargs):
            raise RuntimeError("CUDA out of memory")
        self.engine.transcribe = broken
        response = self.post()
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.leftovers(), [])


class YoutubeRoutesTest(_Case):
    """רק כתובת יוטיוב עוברת, והיא מגיעה ל-yt-dlp כארגומנט אחד, בלי מעטפת."""

    BAD_URLS = [
        "", "   ", "--exec=calc.exe", "-o /etc/passwd", "file:///etc/passwd",
        "https://evil.example/watch?v=abc", "https://www.youtube.com.evil.example/watch?v=abc",
        "https://evil.example/?u=https://youtube.com/watch?v=abc", "javascript:alert(1)",
        "https://www.youtube.com/playlist?list=abc",
    ]
    GOOD_URLS = [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://youtu.be/dQw4w9WgXcQ",
        "https://m.youtube.com/watch?v=dQw4w9WgXcQ", "https://www.youtube.com/shorts/abc123",
        "http://youtube.com/live/abc-123",
    ]

    def test_bad_addresses_never_reach_yt_dlp(self):
        with patch("subprocess.run") as run, patch.object(server, "_yt_has_ytdlp", return_value=True), \
                patch.object(server.threading, "Thread") as thread:
            for url in self.BAD_URLS:
                with self.subTest(url=url):
                    self.assertEqual(self.client.post("/yt/info", json={"url": url}).status_code, 400)
                    self.assertEqual(self.client.post("/yt/job", json={"url": url}).status_code, 400)
                    server._rate_limit_store.clear()
            run.assert_not_called()
            thread.assert_not_called()

    def test_a_youtube_address_is_passed_as_one_argument(self):
        import json
        info = {"id": "x", "title": "שיעור", "subtitles": {"he": []}, "automatic_captions": {"en": []},
                "formats": [{"format_id": "140", "ext": "m4a"}]}
        with patch("subprocess.run", return_value=SimpleNamespace(returncode=0, stdout=json.dumps(info), stderr="")) as run, \
                patch.object(server, "_yt_has_ytdlp", return_value=True):
            for url in self.GOOD_URLS:
                with self.subTest(url=url):
                    response = self.client.post("/yt/info", json={"url": url})
                    self.assertEqual(response.status_code, 200)
                    command = run.call_args.args[0]
                    self.assertIsInstance(command, list, "פקודה כמחרוזת עוברת דרך מעטפת")
                    self.assertEqual(command[-1], url)
                    self.assertIn("--no-playlist", command)
                    self.assertNotIn("shell", run.call_args.kwargs)
                    server._rate_limit_store.clear()
        self.assertEqual(response.get_json()["subtitles"], ["he", "en"])

    def test_invalid_mode_and_profile_are_refused(self):
        with patch.object(server, "_yt_has_ytdlp", return_value=True), patch.object(server.threading, "Thread") as thread:
            url = self.GOOD_URLS[0]
            self.assertEqual(self.client.post("/yt/job", json={"url": url, "mode": "rm -rf"}).status_code, 400)
            self.assertEqual(self.client.post("/yt/job", json={"url": url, "performance_profile": "fast"}).status_code, 400)
            thread.assert_not_called()

    def test_a_valid_job_is_queued_and_reported(self):
        with patch.object(server, "_yt_has_ytdlp", return_value=True), patch.object(server.threading, "Thread") as thread:
            response = self.client.post("/yt/job", json={"url": self.GOOD_URLS[1], "mode": "audio"})
        self.assertEqual(response.status_code, 200)
        job_id = response.get_json()["job_id"]
        try:
            thread.return_value.start.assert_called_once()
            status = self.client.get(f"/yt/status/{job_id}").get_json()
            self.assertEqual(status["status"], "pending")
            self.assertEqual(status["output_files"], [])
        finally:
            server._YT_JOBS.pop(job_id, None)

    def test_without_yt_dlp_the_answer_is_clear(self):
        with patch.object(server, "_yt_has_ytdlp", return_value=False):
            self.assertEqual(self.client.post("/yt/info", json={"url": self.GOOD_URLS[0]}).status_code, 500)


if __name__ == "__main__":
    unittest.main()
