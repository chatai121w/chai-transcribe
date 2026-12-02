# -*- coding: utf-8 -*-
"""שתי בקשות לאותו מנוע באותו רגע טוענות אותו פעם אחת."""
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

SERVER_DIR = Path(__file__).resolve().parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

import transcribe_server as server  # noqa: E402


class EngineLoadQueueTests(unittest.TestCase):
    def test_loads_never_overlap_and_the_second_request_reuses_the_first(self):
        cache, running, most, loads = {}, [], [], []

        def fake_load(model_id, compute_type=None):
            running.append(model_id)
            most.append(len(running))
            if model_id not in cache:
                time.sleep(0.05)
                loads.append(model_id)
                cache[model_id] = object()
            running.remove(model_id)
            return cache[model_id]

        results = []
        with mock.patch.object(server, "_load_model_now", fake_load):
            workers = [threading.Thread(target=lambda: results.append(server.load_model("engine"))) for _ in range(4)]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(timeout=10)
        self.assertEqual((max(most), loads, len(set(map(id, results)))), (1, ["engine"], 1))

    def test_a_failed_load_does_not_block_the_next_one(self):
        with mock.patch.object(server, "_load_model_now", side_effect=[RuntimeError("x"), "ok"]):
            with self.assertRaises(RuntimeError):
                server.load_model("engine")
            done = []
            worker = threading.Thread(target=lambda: done.append(server.load_model("engine")))
            worker.start()
            worker.join(timeout=5)
        self.assertEqual(done, ["ok"])


if __name__ == "__main__":
    unittest.main()
