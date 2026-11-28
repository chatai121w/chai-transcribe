# -*- coding: utf-8 -*-
import json
import os
import queue
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from server import diarizen_bridge as bridge
from server.diarizen_bridge import DiarizenError


def fake_install(root: Path) -> Path:
    """יוצר תיקיית התקנה דמה, כדי שהגשר ימצא "פייתון" של המנוע."""
    python = root / ".venv-diarizen" / "Scripts" / "python.exe"
    python.parent.mkdir(parents=True)
    python.write_text("")
    return python


def fake_convert(_input, target):
    Path(target).write_bytes(b"RIFF")
    return target


class AvailabilityTests(unittest.TestCase):
    def test_missing_install_is_not_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(bridge.diarizen_python(Path(tmp), env={}))
            self.assertFalse(bridge.is_available(Path(tmp), env={}))

    def test_install_is_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            python = fake_install(Path(tmp))
            self.assertEqual(bridge.diarizen_python(Path(tmp), env={}), python)
            self.assertTrue(bridge.is_available(Path(tmp), env={}))

    def test_explicit_override_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_install(Path(tmp))
            other = Path(tmp) / "elsewhere.exe"
            other.write_text("")
            found = bridge.diarizen_python(Path(tmp), env={"DIARIZEN_PYTHON": str(other)})
            self.assertEqual(found, other)


class DeviceChoiceTests(unittest.TestCase):
    """זה מה שמונע תקיעה של המחשב: לא מריצים על כרטיס מסך שאין בו מקום."""

    def test_enough_free_memory_uses_gpu(self):
        self.assertEqual(bridge.choose_device(6000), "cuda")
        self.assertEqual(bridge.choose_device(bridge.MIN_FREE_GPU_MB), "cuda")

    def test_busy_gpu_falls_back_to_cpu(self):
        self.assertEqual(bridge.choose_device(900), "cpu")

    def test_unknown_memory_is_treated_as_no_gpu(self):
        self.assertEqual(bridge.choose_device(None), "cpu")

    def test_cpu_run_hides_the_gpu_from_the_engine(self):
        env = bridge.child_env("cpu", base={"PATH": "x"})
        self.assertEqual(env["CUDA_VISIBLE_DEVICES"], "-1")

    def test_gpu_run_does_not_inherit_a_hidden_gpu(self):
        env = bridge.child_env("cuda", base={"CUDA_VISIBLE_DEVICES": "-1"})
        self.assertNotIn("CUDA_VISIBLE_DEVICES", env)


class CommandTests(unittest.TestCase):
    def test_command_carries_the_safety_limits(self):
        cmd = bridge.build_command(Path("py"), Path("runner.py"), "a.wav", "o.json")
        self.assertIn("--batch-size", cmd)
        self.assertEqual(cmd[cmd.index("--batch-size") + 1], str(bridge.BATCH_SIZE))
        self.assertEqual(cmd[cmd.index("--memory-fraction") + 1], f"{bridge.MEMORY_FRACTION:.2f}")
        # ההגדרות הבטוחות: מנה קטנה, ותקרה שמשאירה מקום לשאר התוכנות
        self.assertLessEqual(bridge.BATCH_SIZE, 4)
        self.assertLess(bridge.MEMORY_FRACTION, 0.5)

    def test_speaker_count_is_passed_only_when_given(self):
        self.assertNotIn("--num-speakers", bridge.build_command(Path("py"), Path("r"), "a", "o"))
        cmd = bridge.build_command(Path("py"), Path("r"), "a", "o", num_speakers=4)
        self.assertEqual(cmd[cmd.index("--num-speakers") + 1], "4")


class ParseTests(unittest.TestCase):
    def test_turns_are_sorted_and_cleaned(self):
        turns = bridge.parse_result({"turns": [
            {"speaker": "B", "start": 5, "end": 7},
            {"speaker": "A", "start": 0, "end": 2.5},
            {"speaker": "A", "start": 3, "end": 3},        # אורך אפס — נזרק
            {"speaker": "", "start": 1, "end": 2},          # בלי דובר — נזרק
            {"start": 1, "end": 2},                          # חסר שדה — נזרק
        ]})
        self.assertEqual([t["speaker"] for t in turns], ["A", "B"])
        self.assertEqual(turns[0], {"speaker": "A", "start": 0.0, "end": 2.5})

    def test_overlapping_turns_are_kept(self):
        """המנוע החדש מסמן גם דיבור ביחד; לא מוחקים את זה."""
        turns = bridge.parse_result({"turns": [
            {"speaker": "A", "start": 0, "end": 5},
            {"speaker": "B", "start": 3, "end": 6},
        ]})
        self.assertEqual(len(turns), 2)

    def test_empty_or_broken_result_is_an_error(self):
        for payload in ({}, {"turns": []}, {"turns": "x"}, None, {"turns": [{"speaker": "A", "start": 2, "end": 1}]}):
            with self.assertRaises(DiarizenError):
                bridge.parse_result(payload)


class ErrorMessageTests(unittest.TestCase):
    def test_engine_error_line_is_extracted(self):
        msg = bridge.error_message("noise\nDIARIZEN_ERROR ValueError: bad file\n", 1)
        self.assertEqual(msg, "ValueError: bad file")

    def test_out_of_memory_is_explained_in_hebrew(self):
        msg = bridge.error_message("DIARIZEN_ERROR OutOfMemoryError: CUDA out of memory. Tried to allocate", 1)
        self.assertIn("זיכרון", msg)
        self.assertNotRegex(msg, r"[A-Za-z]")

    def test_unknown_failure_still_says_something(self):
        self.assertIn("נכשל", bridge.error_message("", 3))


class RunTests(unittest.TestCase):
    def _run_ok(self, payload, calls):
        def run(command, **kwargs):
            calls.append((command, kwargs))
            out = command[command.index("--out") + 1]
            with open(out, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)
            return SimpleNamespace(returncode=0, stdout="DIARIZEN_OK", stderr="")
        return run

    def test_not_installed_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(DiarizenError):
                bridge.run_diarizen("a.mp4", root=Path(tmp), convert=fake_convert)

    def test_successful_run_returns_turns(self):
        payload = {"device": "cuda", "seconds": 12.5, "peak_gpu_mb": 1031,
                   "turns": [{"speaker": "SPEAKER_00", "start": 0, "end": 4},
                             {"speaker": "SPEAKER_01", "start": 4, "end": 9}]}
        calls = []
        with tempfile.TemporaryDirectory() as tmp:
            fake_install(Path(tmp))
            result = bridge.run_diarizen("a.mp4", root=Path(tmp), free_gpu_mb=6000, num_speakers=2,
                                         run=self._run_ok(payload, calls), convert=fake_convert)
        self.assertEqual(len(result["turns"]), 2)
        self.assertEqual(result["speakers"], ["SPEAKER_00", "SPEAKER_01"])
        self.assertEqual(result["requested_device"], "cuda")
        command, kwargs = calls[0]
        self.assertIn("--num-speakers", command)
        self.assertNotIn("CUDA_VISIBLE_DEVICES", kwargs["env"])

    def test_busy_gpu_runs_on_cpu(self):
        payload = {"device": "cpu", "turns": [{"speaker": "A", "start": 0, "end": 1}]}
        calls = []
        with tempfile.TemporaryDirectory() as tmp:
            fake_install(Path(tmp))
            result = bridge.run_diarizen("a.wav", root=Path(tmp), free_gpu_mb=500,
                                         run=self._run_ok(payload, calls), convert=fake_convert)
        self.assertEqual(result["requested_device"], "cpu")
        self.assertEqual(calls[0][1]["env"]["CUDA_VISIBLE_DEVICES"], "-1")

    def test_engine_failure_becomes_a_clear_error(self):
        def run(command, **kwargs):
            return SimpleNamespace(returncode=1, stdout="", stderr="DIARIZEN_ERROR RuntimeError: boom")
        with tempfile.TemporaryDirectory() as tmp:
            fake_install(Path(tmp))
            with self.assertRaises(DiarizenError) as ctx:
                bridge.run_diarizen("a.wav", root=Path(tmp), free_gpu_mb=6000, run=run, convert=fake_convert)
        self.assertIn("boom", str(ctx.exception))

    def test_timeout_becomes_a_clear_error(self):
        def run(command, **kwargs):
            raise subprocess.TimeoutExpired(command, 1)
        with tempfile.TemporaryDirectory() as tmp:
            fake_install(Path(tmp))
            with self.assertRaises(DiarizenError):
                bridge.run_diarizen("a.wav", root=Path(tmp), free_gpu_mb=6000, run=run, convert=fake_convert)

    def test_missing_result_file_is_an_error(self):
        def run(command, **kwargs):
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        with tempfile.TemporaryDirectory() as tmp:
            fake_install(Path(tmp))
            with self.assertRaises(DiarizenError):
                bridge.run_diarizen("a.wav", root=Path(tmp), free_gpu_mb=6000, run=run, convert=fake_convert)

    def test_temporary_files_are_removed(self):
        payload = {"turns": [{"speaker": "A", "start": 0, "end": 1}]}
        seen = []

        def run(command, **kwargs):
            out = command[command.index("--out") + 1]
            seen.append(os.path.dirname(out))
            with open(out, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        with tempfile.TemporaryDirectory() as tmp:
            fake_install(Path(tmp))
            bridge.run_diarizen("a.wav", root=Path(tmp), free_gpu_mb=6000, run=run, convert=fake_convert)
        self.assertFalse(os.path.exists(seen[0]))



class FakeProcess:
    """מחקה את diarizen_runner.py --serve: שורת בקשה נכנסת, שורת תשובה יוצאת."""

    def __init__(self, behavior="ok", ready="ok"):
        self.behavior = behavior
        self.requests = []
        self.returncode = None
        self._out = queue.Queue()
        self.stdin = self
        self.stdout = self
        if ready == "ok":
            self._out.put('DIARIZEN_READY {"device": "cuda", "load_seconds": 21.5}\n')
        elif ready == "error":
            self._out.put("DIARIZEN_ERROR OSError: model files are missing\n")
            self._finish()

    # stdin
    def write(self, text):
        if self.returncode is not None:
            raise OSError("pipe closed")
        request = json.loads(text)
        self.requests.append(request)
        if self.behavior == "ok":
            with open(request["out"], "w", encoding="utf-8") as handle:
                json.dump({"device": "cuda", "seconds": 13.4, "peak_gpu_mb": 1031,
                           "turns": [{"speaker": "SPEAKER_00", "start": 0.0, "end": 2.0},
                                     {"speaker": "SPEAKER_01", "start": 2.0, "end": 4.0}]}, handle)
            self._out.put('DIARIZEN_DONE {"turns": 2}\n')
        elif self.behavior == "oom":
            self._out.put("DIARIZEN_FAIL OutOfMemoryError: CUDA out of memory. Tried to allocate\n")
        elif self.behavior == "die":
            self._finish()
        # "silent" — לא עונה בכלל

    def flush(self):
        pass

    def close(self):
        self._finish()

    # stdout
    def __iter__(self):
        while True:
            item = self._out.get()
            if item is None:
                return
            yield item

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self._finish()

    def _finish(self):
        if self.returncode is None:
            self.returncode = 0
            self._out.put(None)


class FakePopen:
    def __init__(self, behavior="ok", ready="ok"):
        self.behavior, self.ready = behavior, ready
        self.started = []

    def __call__(self, command, **kwargs):
        process = FakeProcess(self.behavior, self.ready)
        self.started.append(SimpleNamespace(command=command, env=kwargs.get("env"), process=process))
        return process


class WorkerTests(unittest.TestCase):
    """המנוע הטעון: משלמים על הטעינה פעם אחת, ולא בכל הקלטה."""

    def make(self, behavior="ok", ready="ok"):
        popen = FakePopen(behavior, ready)
        worker = bridge.DiarizenWorker(["python", "runner", "--serve"], {}, "cuda", popen=popen)
        worker.start()
        self.addCleanup(worker.stop)
        return worker, popen

    def test_two_requests_share_one_process(self):
        worker, popen = self.make()
        with tempfile.TemporaryDirectory() as tmp:
            first = worker.request("a.wav", os.path.join(tmp, "1.json"))
            second = worker.request("b.wav", os.path.join(tmp, "2.json"), num_speakers=3)
        self.assertEqual(len(popen.started), 1)
        self.assertEqual(len(first["turns"]), 2)
        self.assertEqual(len(second["turns"]), 2)
        self.assertEqual(popen.started[0].process.requests[1]["num_speakers"], 3)
        self.assertEqual(worker.load_seconds, 21.5)
        self.assertTrue(worker.is_ready())

    def test_out_of_memory_is_reported_in_plain_words(self):
        worker, _ = self.make("oom")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(DiarizenError) as caught:
                worker.request("a.wav", os.path.join(tmp, "1.json"))
        self.assertIn("זיכרון", str(caught.exception))
        self.assertTrue(worker.alive(), "כישלון של הקלטה אחת אינו סוגר את המנוע")

    def test_process_dying_mid_request_raises(self):
        worker, _ = self.make("die")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(DiarizenError):
                worker.request("a.wav", os.path.join(tmp, "1.json"))
        self.assertFalse(worker.alive())

    def test_no_answer_in_time_raises_and_stops_the_worker(self):
        worker, _ = self.make("silent")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(DiarizenError) as caught:
                worker.request("a.wav", os.path.join(tmp, "1.json"), timeout=0.2)
        self.assertIn("זמן", str(caught.exception))
        self.assertFalse(worker.alive())

    def test_load_failure_is_raised_on_first_use(self):
        worker, _ = self.make(ready="error")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(DiarizenError) as caught:
                worker.request("a.wav", os.path.join(tmp, "1.json"))
        self.assertIn("missing", str(caught.exception))

    def test_stop_ends_the_process(self):
        worker, popen = self.make()
        worker.stop()
        self.assertFalse(worker.alive())
        self.assertEqual(popen.started[0].process.returncode, 0)


class SharedWorkerTests(unittest.TestCase):
    """המנוע הטעון היחיד של השרת."""

    def setUp(self):
        bridge.shutdown_worker()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # הניקוי רץ בסדר הפוך: קודם סוגרים את המנוע (ואת קובץ היומן שלו), ואז מוחקים את התיקייה
        self.addCleanup(bridge.shutdown_worker)
        self.root = Path(self.tmp.name)
        fake_install(self.root)

    def test_same_device_reuses_the_worker(self):
        popen = FakePopen()
        first = bridge.get_worker("cuda", root=self.root, popen=popen)
        second = bridge.get_worker("cuda", root=self.root, popen=popen)
        self.assertIs(first, second)
        self.assertEqual(len(popen.started), 1)
        self.assertIn("--serve", popen.started[0].command)
        self.assertEqual(bridge.worker_device(), "cuda")

    def test_other_device_restarts_the_worker(self):
        popen = FakePopen()
        first = bridge.get_worker("cuda", root=self.root, popen=popen)
        second = bridge.get_worker("cpu", root=self.root, popen=popen)
        self.assertIsNot(first, second)
        self.assertFalse(first.alive())
        self.assertEqual(popen.started[1].env.get("CUDA_VISIBLE_DEVICES"), "-1")

    def test_missing_install_raises(self):
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(DiarizenError):
                bridge.get_worker("cuda", root=Path(empty), popen=FakePopen())

    def test_warm_up_starts_once_and_reports_device(self):
        popen = FakePopen()
        self.assertEqual(bridge.warm_up(6000, root=self.root, popen=popen), "cuda")
        self.assertEqual(bridge.warm_up(6000, root=self.root, popen=popen), "cuda")
        self.assertEqual(len(popen.started), 1)
        self.assertTrue(bridge.worker_status()["running"])

    def test_warm_up_without_install_does_nothing(self):
        with tempfile.TemporaryDirectory() as empty:
            self.assertIsNone(bridge.warm_up(6000, root=Path(empty), popen=FakePopen()))
        self.assertFalse(bridge.worker_status()["running"])

    def test_run_diarizen_goes_through_the_worker(self):
        popen = FakePopen()

        def never(*_args, **_kwargs):
            raise AssertionError("הרצה רגילה לא אמורה לקרות כשיש מנוע טעון")

        result = bridge.run_diarizen("lesson.mp4", free_gpu_mb=6000, root=self.root, run=never,
                                     convert=fake_convert, use_worker=True, popen=popen)
        again = bridge.run_diarizen("lesson.mp4", free_gpu_mb=6000, root=self.root, run=never,
                                    convert=fake_convert, use_worker=True, popen=popen)
        self.assertTrue(result["warm"] and again["warm"])
        self.assertEqual(len(popen.started), 1)
        self.assertEqual(result["speakers"], ["SPEAKER_00", "SPEAKER_01"])

    def test_idle_worker_is_closed(self):
        popen = FakePopen()
        worker = bridge.get_worker("cuda", root=self.root, popen=popen)
        worker.last_used = time.time() - 100
        bridge._schedule_idle_shutdown(idle_sec=0.1)
        deadline = time.time() + 3
        while bridge.worker_status()["running"] and time.time() < deadline:
            time.sleep(0.05)
        self.assertFalse(bridge.worker_status()["running"])
        self.assertFalse(worker.alive())

    def test_shutdown_closes_the_worker(self):
        worker = bridge.get_worker("cuda", root=self.root, popen=FakePopen())
        bridge.shutdown_worker()
        self.assertFalse(worker.alive())
        self.assertIsNone(bridge.worker_device())


class ParallelDecisionTests(unittest.TestCase):
    """מתי מותר להריץ זיהוי דוברים במקביל לתמלול על אותו כרטיס מסך."""

    def test_plenty_of_memory_runs_in_parallel(self):
        self.assertTrue(bridge.can_run_in_parallel(5000))
        self.assertTrue(bridge.can_run_in_parallel(bridge.PARALLEL_MIN_FREE_GPU_MB))

    def test_tight_memory_waits_for_transcription(self):
        self.assertFalse(bridge.can_run_in_parallel(2000))
        self.assertFalse(bridge.can_run_in_parallel(None))

    def test_loaded_worker_needs_less(self):
        self.assertTrue(bridge.can_run_in_parallel(2000, worker_on_gpu=True))
        self.assertFalse(bridge.can_run_in_parallel(1000, worker_on_gpu=True))

    def test_serve_command_keeps_the_safety_limits(self):
        command = bridge.build_serve_command(Path("py"), Path("runner.py"))
        self.assertIn("--serve", command)
        self.assertEqual(command[command.index("--batch-size") + 1], str(bridge.BATCH_SIZE))
        self.assertEqual(command[command.index("--memory-fraction") + 1], f"{bridge.MEMORY_FRACTION:.2f}")



class FastModeTests(unittest.TestCase):
    """ "זיהוי מהיר": חצי מהחלונות, חצי מהזמן. בחירה של המשתמש, לא ברירת מחדל."""

    def setUp(self):
        bridge.shutdown_worker()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(bridge.shutdown_worker)
        self.root = Path(self.tmp.name)
        fake_install(self.root)

    def test_default_keeps_the_accurate_step(self):
        self.assertEqual(bridge.segmentation_step_for(False), 0.0)
        command = bridge.build_command(Path("py"), Path("runner.py"), "a.wav", "o.json")
        self.assertNotIn("--segmentation-step", command)

    def test_fast_asks_for_the_larger_step(self):
        step = bridge.segmentation_step_for(True)
        self.assertEqual(step, bridge.FAST_SEGMENTATION_STEP)
        command = bridge.build_command(Path("py"), Path("runner.py"), "a.wav", "o.json", segmentation_step=step)
        self.assertEqual(command[command.index("--segmentation-step") + 1], "0.20")

    def test_fast_reaches_the_loaded_engine(self):
        popen = FakePopen()
        result = bridge.run_diarizen("lesson.mp4", free_gpu_mb=6000, root=self.root, convert=fake_convert,
                                     use_worker=True, popen=popen, fast=True)
        plain = bridge.run_diarizen("lesson.mp4", free_gpu_mb=6000, root=self.root, convert=fake_convert,
                                    use_worker=True, popen=popen)
        requests = popen.started[0].process.requests
        self.assertEqual(requests[0]["segmentation_step"], bridge.FAST_SEGMENTATION_STEP)
        self.assertEqual(requests[1]["segmentation_step"], 0.0)
        self.assertTrue(result["fast"])
        self.assertFalse(plain["fast"])


if __name__ == "__main__":
    unittest.main()
