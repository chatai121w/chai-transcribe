# -*- coding: utf-8 -*-
import json
import os
import subprocess
import tempfile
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


if __name__ == "__main__":
    unittest.main()
