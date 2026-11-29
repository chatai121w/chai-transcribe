# -*- coding: utf-8 -*-
import threading
import time
import unittest

from server.background_value import BackgroundValue


class BackgroundValueTests(unittest.TestCase):
    """חישוב שנתקע לא תוקע את מי שמבקש את הערך."""

    def test_fast_computation_returns_its_value(self):
        value = BackgroundValue(lambda: ["מהיר", "מדויק"], wait_seconds=2)
        self.assertEqual(value.get([]), ["מהיר", "מדויק"])
        self.assertTrue(value.ready)

    def test_the_value_is_computed_once(self):
        calls = []
        value = BackgroundValue(lambda: calls.append(1) or len(calls), wait_seconds=2)
        self.assertEqual(value.get(0), 1)
        self.assertEqual(value.get(0), 1)
        self.assertEqual(len(calls), 1)

    def test_a_stuck_computation_does_not_block_the_caller(self):
        """המקרה שהפיל את השרת: קריאה מדיסק שלא מגיב אינה חוזרת לעולם."""
        never = threading.Event()
        value = BackgroundValue(lambda: never.wait() or ["x"], wait_seconds=0.2)
        began = time.time()
        self.assertEqual(value.get([]), [])
        self.assertLess(time.time() - began, 1.5)
        self.assertFalse(value.ready)
        self.assertTrue(value.running)
        never.set()

    def test_a_stuck_computation_is_not_started_again_and_again(self):
        """שש-עשרה בקשות לא פותחות שש-עשרה סריקות תקועות."""
        never = threading.Event()
        started = []

        def compute():
            started.append(1)
            never.wait()
            return ["x"]

        value = BackgroundValue(compute, wait_seconds=0.05)
        for _ in range(16):
            self.assertEqual(value.get([]), [])
        self.assertEqual(len(started), 1)
        never.set()

    def test_the_value_arrives_once_the_computation_finishes(self):
        gate = threading.Event()
        value = BackgroundValue(lambda: gate.wait() and ["מוכן"], wait_seconds=0.05)
        self.assertEqual(value.get([]), [])
        gate.set()
        deadline = time.time() + 3
        while not value.ready and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(value.get([]), ["מוכן"])

    def test_refresh_keeps_the_old_value_until_the_new_one_is_ready(self):
        gate = threading.Event()
        results = iter([["ישן"], ["חדש"]])

        def compute():
            item = next(results)
            if item == ["חדש"]:
                gate.wait()
            return item

        value = BackgroundValue(compute, wait_seconds=1)
        self.assertEqual(value.get([]), ["ישן"])
        value.refresh()
        self.assertEqual(value.get([]), ["ישן"])
        gate.set()
        deadline = time.time() + 3
        while value.get([]) != ["חדש"] and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(value.get([]), ["חדש"])

    def test_a_failing_computation_leaves_the_default_and_can_be_retried(self):
        attempts = []

        def compute():
            attempts.append(1)
            if len(attempts) == 1:
                raise OSError("הדיסק מנותק")
            return ["x"]

        value = BackgroundValue(compute, wait_seconds=0.3)
        self.assertEqual(value.get([]), [])
        deadline = time.time() + 2
        while value.running and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(value.get([]), ["x"])

    def test_set_overrides_with_a_value_computed_elsewhere(self):
        value = BackgroundValue(lambda: ["x"], wait_seconds=1)
        value.set(["a", "b"])
        self.assertEqual(value.get([]), ["a", "b"])


if __name__ == "__main__":
    unittest.main()
