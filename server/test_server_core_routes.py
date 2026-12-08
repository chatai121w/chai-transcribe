# -*- coding: utf-8 -*-
"""בדיקות לליבת השרת: כתובות שעד 08.12.2026 אף בדיקה לא קראה להן.

בלי כרטיס מסך ובלי מנוע אמיתי. הבדיקות כאן על מה שהשרת מבטיח לדף ולמשתמש:

  קבצים לא יוצאים מהתיקייה    ‎/yt/file‎ הגיש כל קובץ שביקשו ממנו: "‎/yt/file/../x‎"
                              קרא מתיקיית הזמניים, ובחלונות שם כמו "C:/Users/..."
                              קרא כל קובץ במחשב. השרת מאזין לכל הרשת.

  קובץ מוכן יורד פעם אחת      תוצאת המרה יורדת, ואז נמחקת מהכונן ומהרשימה.

  משימה מוכרת ולא מוכרת       משימה שאינה קיימת עונה 404, לא נופלת ולא ממציאה מצב.

  מצב השרת                    ‎/health‎, ‎/models‎, ‎/presets‎, ‎/memory‎ עונים בלי מנוע טעון.

  חיתוך ומיזוג לא משאירים     כל בקשה פותחת תיקיית עבודה עם הקבצים שהועלו. היא חייבת
  קבצים בכונן                 להימחק גם כשהבקשה נכשלת. מיזוג שנכשל השאיר אותה (תוקן).
"""
import io
import json
import os
import contextlib
import shutil
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import transcribe_server as server


class _ServerCase(unittest.TestCase):
    """מגביל הקצב של השרת (30 בקשות בדקה) משותף לכל הבדיקות שרצות יחד. בלי איפוס,
    הבדיקות כאן "אוכלות" את המכסה של בדיקות אחרות, ואלה מקבלות 429 בלי קשר למה שהן בודקות."""

    def setUp(self):
        server._rate_limit_store.clear()
        self.addCleanup(server._rate_limit_store.clear)
        super().setUp()


class ContainedPathTest(unittest.TestCase):
    """הבדיקה שמחליטה אם נתיב נשאר בתוך התיקייה."""

    def setUp(self):
        self._folder = tempfile.TemporaryDirectory()
        self.root = Path(self._folder.name) / "lovable_yt"
        (self.root / "job1" / "sub").mkdir(parents=True)

    def tearDown(self):
        self._folder.cleanup()

    def test_files_inside_are_allowed(self):
        self.assertEqual(server._contained_path(self.root, "job1", "a.mp3"),
                         (self.root / "job1" / "a.mp3").resolve())
        self.assertEqual(server._contained_path(self.root, "job1", "sub/a.mp3"),
                         (self.root / "job1" / "sub" / "a.mp3").resolve())
        self.assertEqual(server._contained_path(self.root, "job1", "שיעור ד.mp3"),
                         (self.root / "job1" / "שיעור ד.mp3").resolve())

    def test_parent_and_empty_parts_are_refused(self):
        for parts in (("..", "secret.txt"), ("job1", "../../secret.txt"), ("job1", "..\\..\\secret.txt"),
                      ("", "a.mp3"), (".", "a.mp3"), ("job1", "")):
            with self.subTest(parts=parts):
                self.assertIsNone(server._contained_path(self.root, *parts))

    def test_absolute_drive_and_network_paths_are_refused(self):
        # בחלונות Path(root) / "C:/x" שווה ל-"C:/x": הבדיקה חייבת לתפוס את זה גם בלינוקס.
        for name in ("/etc/passwd", "C:/Users/me/.ssh/id_rsa", "C:\\Windows\\win.ini", "C:secret.txt",
                     "\\\\server\\share\\x", "//server/share/x"):
            with self.subTest(name=name):
                self.assertIsNone(server._contained_path(self.root, "job1", name))

    def test_a_link_that_points_outside_is_refused(self):
        outside = Path(self._folder.name) / "secret.txt"
        outside.write_text("SECRET", encoding="utf-8")
        link = self.root / "job1" / "link.mp3"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("אין הרשאה ליצור קיצור דרך")
        self.assertIsNone(server._contained_path(self.root, "job1", "link.mp3"))


class YoutubeFileRouteTest(_ServerCase):
    """‎/yt/file‎ מגיש רק קבצים מתיקיית ההורדות של המשימה."""

    def setUp(self):
        super().setUp()
        self._folder = tempfile.TemporaryDirectory()
        self.temp = Path(self._folder.name)
        self.root = self.temp / "lovable_yt"
        (self.root / "job1").mkdir(parents=True)
        (self.root / "job1" / "a.mp3").write_bytes(b"AUDIO")
        (self.temp / "secret.txt").write_text("SECRET", encoding="utf-8")
        self.client = server.app.test_client()
        self._patch = patch.object(server, "_YT_ROOT", self.root)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        self._folder.cleanup()

    def test_a_downloaded_file_is_served_in_the_page(self):
        response = self.client.get("/yt/file/job1/a.mp3")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, b"AUDIO")
        self.assertNotIn("attachment", response.headers.get("Content-Disposition", ""))
        response.close()

    def test_download_link_asks_for_an_attachment(self):
        response = self.client.get("/yt/file/job1/a.mp3?download=1")
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response.headers.get("Content-Disposition", ""))
        response.close()

    def test_files_outside_the_downloads_folder_are_not_served(self):
        for url in ("/yt/file/../secret.txt", "/yt/file/%2E%2E/secret.txt", "/yt/file/./secret.txt",
                    "/yt/file/job1/%2E%2E/%2E%2E/secret.txt", "/yt/file/job1/..%5C..%5Csecret.txt"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 404)
                self.assertNotIn(b"SECRET", response.data)

    def test_a_missing_file_is_404(self):
        self.assertEqual(self.client.get("/yt/file/job1/nothing.mp3").status_code, 404)
        self.assertEqual(self.client.get("/yt/file/unknown/a.mp3").status_code, 404)


class StagedFileTest(_ServerCase):
    """קובץ שהועלה מראש, ותוצאת המרה שיורדת פעם אחת."""

    def setUp(self):
        super().setUp()
        self.client = server.app.test_client()
        self._saved = dict(server._staged_files)

    def tearDown(self):
        for stage_id, info in list(server._staged_files.items()):
            if stage_id not in self._saved:
                try:
                    os.unlink(info["path"])
                except OSError:
                    pass
        server._staged_files.clear()
        server._staged_files.update(self._saved)

    def test_stage_without_a_file_is_refused(self):
        response = self.client.post("/stage-audio", data={})
        self.assertEqual(response.status_code, 400)

    def test_stage_keeps_the_upload_until_it_is_used(self):
        response = self.client.post("/stage-audio", data={"file": (io.BytesIO(b"x" * 1024), "שיעור.mp3")},
                                    content_type="multipart/form-data")
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body["filename"], "שיעור.mp3")
        self.assertEqual(body["file_size"], 1024)
        info = server._staged_files[body["stage_id"]]
        self.assertTrue(info["path"].endswith(".mp3"))
        self.assertEqual(Path(info["path"]).read_bytes(), b"x" * 1024)

    def test_a_converted_file_downloads_once_and_is_then_deleted(self):
        with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as tmp:
            tmp.write(b"MP3DATA")
            path = tmp.name
        server._staged_files["stage-1"] = {"path": path, "filename": "שיעור.mp3", "mimetype": "audio/mpeg"}

        response = self.client.get("/convert-mp3/download/stage-1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, b"MP3DATA")
        self.assertEqual(response.mimetype, "audio/mpeg")
        self.assertIn("attachment", response.headers.get("Content-Disposition", ""))
        response.close()

        self.assertFalse(os.path.exists(path), "הקובץ נשאר בכונן אחרי ההורדה")
        self.assertNotIn("stage-1", server._staged_files)
        self.assertEqual(self.client.get("/convert-mp3/download/stage-1").status_code, 404)

    def test_an_unknown_or_vanished_download_is_404(self):
        self.assertEqual(self.client.get("/convert-mp3/download/nothing").status_code, 404)
        server._staged_files["gone"] = {"path": "/no/such/file.mp3", "filename": "x.mp3"}
        self.assertEqual(self.client.get("/convert-mp3/download/gone").status_code, 404)


class TranscribeJobRoutesTest(_ServerCase):
    """המשימות שהדף שואל עליהן כשהוא נפתח, ועצירה של משימה."""

    def setUp(self):
        super().setUp()
        self.client = server.app.test_client()

    def test_unknown_jobs_are_404(self):
        self.assertEqual(self.client.get("/transcribe-job/nope").status_code, 404)
        self.assertEqual(self.client.post("/transcribe-job/nope/cancel").status_code, 404)
        self.assertEqual(self.client.get("/yt/status/nope").status_code, 404)

    def test_a_running_job_is_listed_reported_and_cancelled(self):
        job_id = server._transcribe_jobs.create(filename="שיעור.mp3")
        try:
            listed = self.client.get("/transcribe-jobs").get_json()["jobs"]
            self.assertIn(job_id, [job.get("id") or job.get("job_id") for job in listed])

            status = self.client.get(f"/transcribe-job/{job_id}")
            self.assertEqual(status.status_code, 200)

            cancelled = self.client.post(f"/transcribe-job/{job_id}/cancel")
            self.assertEqual(cancelled.status_code, 200)
            self.assertEqual(cancelled.get_json(), {"cancelled": True})
        finally:
            server._transcribe_jobs.cancel(job_id)


class ServerStateRoutesTest(_ServerCase):
    """מה שהדף בודק כדי לדעת שהשרת חי ומה טעון בו, בלי מנוע טעון."""

    def setUp(self):
        super().setUp()
        self.client = server.app.test_client()

    def test_health_answers_without_a_loaded_engine(self):
        with patch.object(server, "_model_cache", {}):
            response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body["status"], "ok")
        self.assertFalse(body["model_ready"])
        self.assertEqual(body["cached_models"], [])
        self.assertEqual(sorted(body["available_models"]), sorted(server.MODEL_REGISTRY))
        for key in ("device", "current_model", "transcribe_active", "uptime_seconds", "ffmpeg_available"):
            self.assertIn(key, body)

    def test_models_lists_the_registry(self):
        body = self.client.get("/models").get_json()
        self.assertEqual(body["models"], list(server.MODEL_REGISTRY.keys()))
        self.assertIn("current", body)
        self.assertIn("cached", body)

    def test_the_default_preset_exists(self):
        body = self.client.get("/presets").get_json()
        self.assertIn(body["default"], body["presets"])

    def test_memory_reports_without_a_loaded_engine(self):
        response = self.client.get("/memory")
        self.assertEqual(response.status_code, 200)
        self.assertIn("transcriptionModels", response.get_json())


def make_wav(seconds: float = 1.0, rate: int = 16000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x01" * int(rate * seconds))
    return buffer.getvalue()


def _open_paths() -> set:
    """הקבצים שהתהליך מחזיק פתוחים כרגע (לינוקס)."""
    found = set()
    fd_dir = "/proc/self/fd"
    for fd in os.listdir(fd_dir):
        try:
            found.add(os.path.realpath(os.readlink(os.path.join(fd_dir, fd))))
        except OSError:
            pass
    return found


@contextlib.contextmanager
def windows_like_deletes():
    """מחיקה של קובץ פתוח נכשלת, כמו בחלונות. בלינוקס היא מצליחה, ולכן תקלה כזו לא נראית בבדיקות רגילות.

    os.unlink על קובץ פתוח זורק PermissionError; shutil.rmtree על תיקייה שיש בה קובץ פתוח
    משאיר את התיקייה (עם ignore_errors, כמו שהשרת קורא לו).
    """
    if not os.path.isdir("/proc/self/fd"):
        raise unittest.SkipTest("הדמיית חלונות דורשת /proc")
    real_unlink, real_rmtree = os.unlink, shutil.rmtree

    def unlink(path, *args, **kwargs):
        if not kwargs.get("dir_fd") and os.path.realpath(path) in _open_paths():
            raise PermissionError(32, "The process cannot access the file because it is being used", path)
        return real_unlink(path, *args, **kwargs)

    def rmtree(path, ignore_errors=False, *args, **kwargs):
        folder = os.path.realpath(path)
        if any(item.startswith(folder + os.sep) for item in _open_paths()):
            if ignore_errors:
                return None
            raise PermissionError(32, "The process cannot access the file because it is being used", path)
        return real_rmtree(path, ignore_errors, *args, **kwargs)

    with patch.object(os, "unlink", unlink), patch.object(shutil, "rmtree", rmtree):
        yield


class _TempFolderCase(_ServerCase):
    """כל תיקיית עבודה של השרת נפתחת בתיקייה של הבדיקה, כדי לראות מה נשאר אחרי הבקשה."""

    def setUp(self):
        super().setUp()
        # addCleanup ולא tearDown: tearDown לא רץ כש-setUp של מחלקה יורשת מדלג (למשל כשאין ffmpeg),
        # ואז תיקיית הזמניים נשארת "מוחלפת" גם לבדיקות שאחרי. כך זה נכשל בגיטהאב.
        self._folder = tempfile.TemporaryDirectory()
        self.addCleanup(self._folder.cleanup)
        self.temp = self._folder.name
        self._patch = patch.object(tempfile, "tempdir", self.temp)
        self._patch.start()
        self.addCleanup(self._patch.stop)
        self.client = server.app.test_client()

    def leftovers(self):
        return sorted(os.listdir(self.temp))


class CutAudioTest(_TempFolderCase):
    """‎/cut-audio‎: קטעים מקובץ אחד, בקובץ zip אחד."""

    def post(self, segments, name="שיעור.wav", payload=None):
        data = {"file": (io.BytesIO(payload if payload is not None else make_wav(3.0)), name)}
        if segments is not None:
            data["segments"] = segments if isinstance(segments, str) else json.dumps(segments)
        with patch.object(server, "_check_ffmpeg", return_value=True):
            return self.client.post("/cut-audio", data=data, content_type="multipart/form-data")

    def test_bad_requests_are_refused_before_any_work(self):
        cases = [
            ("bad json", "{not json", "שיעור.wav", 400),
            ("no segments", [], "שיעור.wav", 400),
            ("too many", [{"startSec": 0, "endSec": 1}] * 201, "שיעור.wav", 400),
            ("missing end", [{"startSec": 0}], "שיעור.wav", 400),
            ("end before start", [{"startSec": 2, "endSec": 1}], "שיעור.wav", 400),
            ("negative start", [{"startSec": -1, "endSec": 1}], "שיעור.wav", 400),
            ("over 12 hours", [{"startSec": 0, "endSec": 12 * 3600 + 1}], "שיעור.wav", 400),
            ("unknown format", [{"startSec": 0, "endSec": 1}], "שיעור.exe", 415),
        ]
        for label, segments, name, status in cases:
            with self.subTest(label):
                self.assertEqual(self.post(segments, name).status_code, status)
        self.assertEqual(self.leftovers(), [])

    def test_no_file_and_no_ffmpeg(self):
        with patch.object(server, "_check_ffmpeg", return_value=True):
            self.assertEqual(self.client.post("/cut-audio", data={}).status_code, 400)
        with patch.object(server, "_check_ffmpeg", return_value=False):
            self.assertEqual(self.client.post("/cut-audio", data={}).status_code, 503)

    def test_a_failed_cut_leaves_nothing_on_disk(self):
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("אין ffmpeg")
        response = self.post([{"startSec": 0, "endSec": 1}], payload=b"not audio at all")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.leftovers(), [])

    def test_cut_returns_every_segment_and_cleans_up(self):
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("אין ffmpeg")
        response = self.post([{"startSec": 0, "endSec": 1, "index": 7}, {"startSec": 1.5, "endSec": 2.5}])
        self.assertEqual(response.status_code, 200, response.data[:300])
        archive = zipfile.ZipFile(io.BytesIO(response.data))
        manifest = json.loads(archive.read("manifest.json"))
        self.assertEqual([item["name"] for item in manifest["files"]], ["segment-001.wav", "segment-002.wav"])
        self.assertEqual([item["segmentIndex"] for item in manifest["files"]], [7, 1])
        self.assertAlmostEqual(manifest["durationSec"], 3.0, delta=0.1)
        response.close()
        self.assertEqual(self.leftovers(), [])


class MergeAudioTest(_TempFolderCase):
    """‎/merge-audio‎: כמה קטעים לקובץ אחד, לפי הסדר."""

    def post(self, clips, output_name=None):
        data = {"files": [(io.BytesIO(payload), name) for name, payload in clips]}
        if output_name is not None:
            data["outputName"] = output_name
        with patch.object(server, "_check_ffmpeg", return_value=True):
            return self.client.post("/merge-audio", data=data, content_type="multipart/form-data")

    def test_bad_requests_are_refused(self):
        self.assertEqual(self.post([("a.wav", make_wav())]).status_code, 400)
        self.assertEqual(self.post([("a.wav", make_wav()), ("b.exe", b"x")]).status_code, 415)
        self.assertEqual(self.leftovers(), [])

    def test_a_failed_merge_leaves_nothing_on_disk(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("אין ffmpeg")
        response = self.post([("a.wav", b"not audio"), ("b.wav", b"garbage")])
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.leftovers(), [], "תיקיית המיזוג נשארה בכונן עם הקטעים שהועלו")

    def test_merge_returns_one_file_with_a_safe_name_and_cleans_up(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("אין ffmpeg")
        response = self.post([("a.wav", make_wav(1.0)), ("b.wav", make_wav(1.0))], output_name="../שיעור ד: חלק א")
        self.assertEqual(response.status_code, 200, response.data[:300])
        self.assertEqual(response.mimetype, "audio/mp4")
        disposition = response.headers.get("Content-Disposition", "")
        self.assertIn("attachment", disposition)
        self.assertNotIn("..", disposition)
        self.assertGreater(len(response.data), 1000)
        response.close()
        self.assertEqual(self.leftovers(), [])


class SensitiveRoutesTest(_ServerCase):
    """כיבוי השרת ודפי האבחון: רק מהמחשב עצמו, או עם מפתח הגישה.

    השרת מאזין לכל הרשת (0.0.0.0). בלי ההגנה הזאת, כל מכשיר בבית יכול לכבות אותו.
    """

    LAN = {"REMOTE_ADDR": "192.168.1.23"}
    LOCAL = {"REMOTE_ADDR": "127.0.0.1"}

    def setUp(self):
        super().setUp()
        self.client = server.app.test_client()

    def test_another_device_cannot_shut_down_or_read_diagnostics(self):
        with patch.object(server, "_api_key", None), patch.object(server.threading, "Timer") as timer:
            for method, path in (("post", "/shutdown"), ("get", "/debug"), ("get", "/diagnostics")):
                with self.subTest(path=path):
                    response = getattr(self.client, method)(path, environ_base=self.LAN)
                    self.assertEqual(response.status_code, 403)
            timer.assert_not_called()

    def test_with_a_key_the_right_key_is_required(self):
        with patch.object(server, "_api_key", "secret-key"), patch.object(server.threading, "Timer") as timer:
            wrong = self.client.post("/shutdown", environ_base=self.LOCAL, headers={"X-API-Key": "nope"})
            self.assertEqual(wrong.status_code, 401)
            missing = self.client.post("/transcribe", environ_base=self.LAN)
            self.assertEqual(missing.status_code, 401)
            timer.assert_not_called()
            health = self.client.get("/health", environ_base=self.LAN)
            self.assertEqual(health.status_code, 200, "בדיקת החיים חייבת לענות גם בלי מפתח")

    def test_the_computer_itself_can_shut_down(self):
        with patch.object(server, "_api_key", None), \
                patch.object(server.threading, "Timer") as timer, \
                patch.object(server, "_model_cache", {"x": object()}), \
                patch.object(server.diarizen_bridge, "shutdown_worker"):
            response = self.client.post("/shutdown", environ_base=self.LOCAL)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.get_json(), {"status": "shutting_down"})
            self.assertEqual(server._model_cache, {})
            timer.assert_called_once()
            timer.return_value.start.assert_called_once()


class _FakeEngine:
    """מנוע מדומה: מחזיר מקטעים קבועים, וזוכר עם אילו הגדרות קראו לו."""

    def __init__(self, fail_first_with: Exception | None = None, fail_always_with: Exception | None = None):
        self.calls = []
        self.fail_first_with = fail_first_with
        self.fail_always_with = fail_always_with

    def transcribe(self, path, **kwargs):
        self.calls.append({"path": path, **kwargs})
        if self.fail_always_with is not None:
            raise self.fail_always_with
        if self.fail_first_with is not None and len(self.calls) == 1:
            raise self.fail_first_with
        words = [SimpleNamespace(word=" שלום", start=0.1234, end=0.5678, probability=0.98765),
                 SimpleNamespace(word=" עולם ", start=0.6, end=1.0, probability=0.9)]
        segments = [SimpleNamespace(text=" שלום עולם ", words=words),
                    SimpleNamespace(text=" ושוב ", words=None)]
        return iter(segments), SimpleNamespace(duration=2.5, language="he")


class TranscribeRouteTest(_TempFolderCase):
    """‎/transcribe‎ עם מנוע מדומה: התוצאה, המטמון, השגיאות, ומחיקת הקבצים הזמניים."""

    def setUp(self):
        super().setUp()
        self.engine = _FakeEngine()
        self.loads = []
        self._cache = patch.multiple(server, _result_cache={}, _result_cache_ts={})
        self._cache.start()
        self.addCleanup(self._cache.stop)
        stubs = [
            patch.object(server, "load_model", side_effect=lambda model_id, compute_type_override=None:
                         self.loads.append(model_id) or self.engine),
            patch.object(server, "_fit_whisper_prompt_budget", side_effect=lambda m, p, h: (p, h)),
            patch.object(server.engine_report, "machine_pressure", return_value={}),
            patch.object(server, "_record_metric"),
        ]
        for stub in stubs:
            stub.start()
            self.addCleanup(stub.stop)

    def post(self, **form):
        data = {"file": (io.BytesIO(make_wav(0.5)), "שיעור.wav"), "language": "he", **form}
        return self.client.post("/transcribe", data=data, content_type="multipart/form-data")

    def test_no_file_is_refused(self):
        self.assertEqual(self.client.post("/transcribe", data={}).status_code, 400)

    def test_the_result_joins_segments_and_rounds_word_timings(self):
        response = self.post(model="ivrit-ai/whisper-large-v3-turbo-ct2")
        self.assertEqual(response.status_code, 200, response.data[:300])
        body = response.get_json()
        self.assertEqual(body["text"], "שלום עולם ושוב")
        self.assertEqual(body["wordTimings"], [
            {"word": "שלום", "start": 0.123, "end": 0.568, "probability": 0.988},
            {"word": "עולם", "start": 0.6, "end": 1.0, "probability": 0.9},
        ])
        self.assertEqual(body["duration"], 2.5)
        self.assertEqual(body["language"], "he")
        self.assertIn("run_report", body)
        call = self.engine.calls[0]
        self.assertTrue(call["word_timestamps"])
        self.assertEqual(call["language"], "he")
        self.assertEqual(call["temperature"], 0.0)
        self.assertEqual(self.leftovers(), [], "קובץ ההעלאה נשאר בכונן")

    def test_auto_language_is_sent_as_no_language(self):
        self.post(language="auto")
        self.assertIsNone(self.engine.calls[0]["language"])

    def test_an_identical_request_comes_from_the_cache(self):
        first = self.post()
        second = self.post()
        self.assertEqual(first.status_code, 200)
        self.assertTrue(second.get_json().get("cache_hit"))
        self.assertEqual(len(self.engine.calls), 1)
        self.assertEqual(second.get_json()["text"], first.get_json()["text"])

    def test_a_request_with_different_decoding_is_not_served_from_the_cache(self):
        self.post(no_condition_on_previous="1")
        self.post(no_condition_on_previous="0")
        self.post(beam_size="1")
        self.post(compression_ratio_threshold="2.8")
        self.post(vad_filter="0")
        self.post(initial_prompt="שיעור בגמרא")
        self.assertEqual(len(self.engine.calls), 6, "תוצאה של הגדרות אחרות חזרה מהמטמון")
        self.assertEqual([call["condition_on_previous_text"] for call in self.engine.calls[:2]], [False, True])

    def test_a_result_affected_by_load_is_not_cached(self):
        with patch.object(server.engine_report, "run_report", return_value={"status": "affected"}):
            self.post()
            self.post()
        self.assertEqual(len(self.engine.calls), 2)

    def test_a_corrupt_file_is_400_without_leaking_paths(self):
        self.engine.fail_always_with = RuntimeError("Invalid data found when processing input: /tmp/secret/x.wav")
        response = self.post()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json(), {"error": "Invalid or corrupt audio file"})
        self.assertEqual(self.leftovers(), [])

    def test_an_engine_failure_is_500_and_cleans_up(self):
        self.engine.fail_always_with = RuntimeError("CUDA out of memory at /home/user/model")
        response = self.post()
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.get_json(), {"error": "Transcription failed"})
        self.assertEqual(self.leftovers(), [])

    def test_a_flash_attention_failure_reloads_and_retries(self):
        self.engine.fail_first_with = RuntimeError("Flash attention is not supported on this device")
        with patch.object(server, "_reload_model_without_flash", return_value=self.engine) as reload:
            response = self.post()
        self.assertEqual(response.status_code, 200)
        reload.assert_called_once()
        self.assertEqual(response.get_json()["text"], "שלום עולם ושוב")


class WindowsLikeCleanupTest(_TempFolderCase):
    """קבצים שהשרת שולח נמחקים גם כשמחיקה של קובץ פתוח נכשלת (חלונות).

    בעבר המחיקה רצה כשהקובץ עדיין פתוח לשליחה: בחלונות היא נכשלה בשקט, וכל המרה, חיתוך,
    מיזוג או הורדה השאירו קובץ בתיקיית הזמניים לתמיד.
    """

    def setUp(self):
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("אין ffmpeg")
        super().setUp()
        self._windows = windows_like_deletes()
        self._windows.__enter__()
        self.addCleanup(self._windows.__exit__, None, None, None)

    def assert_nothing_left(self, response):
        self.assertEqual(response.status_code, 200, response.data[:300])
        _ = response.data
        response.close()
        self.assertEqual(self.leftovers(), [], "קובץ נשאר בתיקיית הזמניים")

    def test_cut(self):
        data = {"file": (io.BytesIO(make_wav(2.0)), "a.wav"), "segments": json.dumps([{"startSec": 0, "endSec": 1}])}
        self.assert_nothing_left(self.client.post("/cut-audio", data=data, content_type="multipart/form-data"))

    def test_merge(self):
        data = {"files": [(io.BytesIO(make_wav(1.0)), "a.wav"), (io.BytesIO(make_wav(1.0)), "b.wav")]}
        self.assert_nothing_left(self.client.post("/merge-audio", data=data, content_type="multipart/form-data"))

    def test_convert(self):
        data = {"file": (io.BytesIO(make_wav(1.0)), "a.wav"), "output_format": "mp3"}
        self.assert_nothing_left(self.client.post("/convert-mp3", data=data, content_type="multipart/form-data"))

    def test_enhance(self):
        data = {"file": (io.BytesIO(make_wav(1.0)), "a.wav"), "output_format": "mp3", "preset": "clean"}
        self.assert_nothing_left(self.client.post("/enhance-audio", data=data, content_type="multipart/form-data"))

    def test_streamed_convert_then_download(self):
        data = {"file": (io.BytesIO(make_wav(1.0)), "a.wav"), "output_format": "mp3"}
        stream = self.client.post("/convert-mp3", data=data, content_type="multipart/form-data",
                                  headers={"Accept": "text/event-stream"})
        events = [json.loads(line[5:]) for line in stream.get_data(as_text=True).splitlines() if line.startswith("data:")]
        stream.close()
        download_id = events[-1]["download_id"]
        self.assert_nothing_left(self.client.get(f"/convert-mp3/download/{download_id}"))


class ConvertAndEnhanceTest(_TempFolderCase):
    """‎/convert-mp3‎ ו-‎/enhance-audio‎: בדיקת הקלט, תוצאה אמיתית, וכישלון בלי שאריות."""

    def post(self, path, name="שיעור.wav", payload=None, headers=None, **form):
        data = {"file": (io.BytesIO(payload if payload is not None else make_wav(1.0)), name), **form}
        with patch.object(server, "_check_ffmpeg", return_value=True):
            return self.client.post(path, data=data, content_type="multipart/form-data", headers=headers or {})

    def test_bad_requests_are_refused_before_any_work(self):
        cases = [
            ("/convert-mp3", {"name": "a.exe"}, 415),
            ("/convert-mp3", {"output_format": "flac"}, 415),
            ("/convert-mp3", {"output_quality": "ultra"}, 415),
            ("/enhance-audio", {"name": "a.exe"}, 415),
            ("/enhance-audio", {"output_format": "wav"}, 415),
            ("/enhance-audio", {"preset": "magic"}, 415),
        ]
        for path, form, status in cases:
            with self.subTest(path=path, form=form):
                self.assertEqual(self.post(path, **form).status_code, status)
        for path in ("/convert-mp3", "/enhance-audio"):
            with patch.object(server, "_check_ffmpeg", return_value=True):
                self.assertEqual(self.client.post(path, data={}).status_code, 400)
            with patch.object(server, "_check_ffmpeg", return_value=False):
                self.assertEqual(self.client.post(path, data={}).status_code, 503)
        self.assertEqual(self.leftovers(), [])

    def test_convert_returns_each_format_with_the_original_name(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("אין ffmpeg")
        for output_format, quality, mimetype, suffix in (("mp3", "recommended", "audio/mpeg", ".mp3"),
                                                         ("mp3", "maximum", "audio/mpeg", ".mp3"),
                                                         ("opus", "high", None, ".opus"),
                                                         ("aac", "high", None, ".m4a")):
            with self.subTest(output_format=output_format, quality=quality):
                response = self.post("/convert-mp3", output_format=output_format, output_quality=quality)
                self.assertEqual(response.status_code, 200, response.data[:300])
                if mimetype:
                    self.assertEqual(response.mimetype, mimetype)
                self.assertIn(suffix, response.headers.get("Content-Disposition", ""))
                self.assertGreater(len(response.data), 500)
                response.close()
        self.assertEqual(self.leftovers(), [])

    def test_streamed_convert_reports_progress_and_downloads_once(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("אין ffmpeg")
        stream = self.post("/convert-mp3", payload=make_wav(3.0), headers={"Accept": "text/event-stream"})
        self.assertEqual(stream.mimetype, "text/event-stream")
        events = [json.loads(line[5:]) for line in stream.get_data(as_text=True).splitlines() if line.startswith("data:")]
        stream.close()
        last = events[-1]
        self.assertTrue(last.get("done"), events)
        self.assertEqual(last["progress"], 100)
        self.assertEqual([item for item in self.leftovers()], [Path(server._staged_files[last["download_id"]]["path"]).name],
                         "קובץ ההעלאה נשאר; רק התוצאה המוכנה להורדה אמורה להישאר")
        download = self.client.get(f"/convert-mp3/download/{last['download_id']}")
        self.assertEqual(download.status_code, 200)
        self.assertGreater(len(download.data), 500)
        download.close()
        self.assertEqual(self.leftovers(), [])
        self.assertEqual(self.client.get(f"/convert-mp3/download/{last['download_id']}").status_code, 404)

    def test_a_failed_conversion_leaves_nothing(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("אין ffmpeg")
        direct = self.post("/convert-mp3", payload=b"not audio")
        self.assertEqual(direct.status_code, 500)
        stream = self.post("/convert-mp3", payload=b"not audio", headers={"Accept": "text/event-stream"})
        events = [json.loads(line[5:]) for line in stream.get_data(as_text=True).splitlines() if line.startswith("data:")]
        stream.close()
        self.assertIn("error", events[-1])
        self.assertEqual(self.leftovers(), [])

    def test_every_classic_enhance_preset_works_and_cleans_up(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("אין ffmpeg")
        for preset in sorted(server._ENHANCE_PRESET_FILTERS):
            with self.subTest(preset=preset):
                response = self.post("/enhance-audio", payload=make_wav(1.5), preset=preset)
                self.assertEqual(response.status_code, 200, response.data[:300])
                self.assertIn(".enhanced.mp3", response.headers.get("Content-Disposition", ""))
                response.close()
        self.assertEqual(self.leftovers(), [])

    def test_a_failed_ai_enhance_leaves_nothing(self):
        preset = sorted(server._AI_ENHANCE_PRESETS)[0]
        fake = SimpleNamespace(run_ai_enhance=lambda *args: (_ for _ in ()).throw(RuntimeError("model missing")))
        with patch.dict("sys.modules", {"ai_enhance": fake}):
            response = self.post("/enhance-audio", preset=preset)
        self.assertEqual(response.status_code, 500)
        self.assertIn("AI enhancement failed", response.get_json()["error"])
        self.assertEqual(self.leftovers(), [])


class LoadModelQueueTest(_ServerCase):
    """טעינת מנוע עומדת בתור של כרטיס המסך, כמו כל עבודה אחרת עליו."""

    def setUp(self):
        super().setUp()
        self.client = server.app.test_client()

    def test_while_a_transcription_runs_nothing_is_unloaded_or_loaded(self):
        cache = {"running-engine::float16": object()}
        with patch.object(server, "_model_cache", cache), patch.object(server, "load_model") as load:
            self.assertTrue(server._transcribe_lock.acquire(timeout=5))
            try:
                response = self.client.post("/load-model", data={"queue_wait": "0"})
            finally:
                server._transcribe_lock.release()
            self.assertEqual(response.status_code, 503)
            self.assertTrue(response.get_json()["busy"])
            load.assert_not_called()
            self.assertIn("running-engine::float16", cache, "המנוע של התמלול שרץ פונה באמצע")

    def test_when_free_it_unloads_others_and_loads_inside_the_queue(self):
        cache = {"old-engine::float16": object(), "wanted::int8": object()}
        seen = {}

        def fake_load(model_id, compute_type_override=None):
            seen["model"] = model_id
            seen["queue_held"] = server._transcribe_lock.locked()

        with patch.object(server, "_model_cache", cache), patch.object(server, "load_model", side_effect=fake_load), \
                patch.object(server, "_refresh_downloaded_models_cache"):
            response = self.client.post("/load-model", json={"model": "wanted"})
        self.assertEqual(response.status_code, 200, response.data[:200])
        self.assertEqual(response.get_json(), {"status": "loaded", "model": "wanted"})
        self.assertEqual(seen, {"model": "wanted", "queue_held": True})
        self.assertEqual(list(cache), ["wanted::int8"])
        self.assertFalse(server._transcribe_lock.locked(), "התור לא שוחרר אחרי הטעינה")


if __name__ == "__main__":
    unittest.main()
