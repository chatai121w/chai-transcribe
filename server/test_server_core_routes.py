# -*- coding: utf-8 -*-
"""בדיקות לליבת השרת: כתובות שעד 08.12.2026 אף בדיקה לא קראה להן.

בלי כרטיס מסך ובלי מנוע אמיתי. הבדיקות כאן על מה שהשרת מבטיח לדף ולמשתמש:

  קבצים לא יוצאים מהתיקייה    ‎/yt/file‎ הגיש כל קובץ שביקשו ממנו: "‎/yt/file/../x‎"
                              קרא מתיקיית הזמניים, ובחלונות שם כמו "C:/Users/..."
                              קרא כל קובץ במחשב. השרת מאזין לכל הרשת.

  קובץ מוכן יורד פעם אחת      תוצאת המרה יורדת, ואז נמחקת מהכונן ומהרשימה.

  משימה מוכרת ולא מוכרת       משימה שאינה קיימת עונה 404, לא נופלת ולא ממציאה מצב.

  מצב השרת                    ‎/health‎, ‎/models‎, ‎/presets‎, ‎/memory‎ עונים בלי מנוע טעון.
"""
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import transcribe_server as server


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


class YoutubeFileRouteTest(unittest.TestCase):
    """‎/yt/file‎ מגיש רק קבצים מתיקיית ההורדות של המשימה."""

    def setUp(self):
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


class StagedFileTest(unittest.TestCase):
    """קובץ שהועלה מראש, ותוצאת המרה שיורדת פעם אחת."""

    def setUp(self):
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


class TranscribeJobRoutesTest(unittest.TestCase):
    """המשימות שהדף שואל עליהן כשהוא נפתח, ועצירה של משימה."""

    def setUp(self):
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


class ServerStateRoutesTest(unittest.TestCase):
    """מה שהדף בודק כדי לדעת שהשרת חי ומה טעון בו, בלי מנוע טעון."""

    def setUp(self):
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


if __name__ == "__main__":
    unittest.main()
