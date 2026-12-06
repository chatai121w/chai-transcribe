# -*- coding: utf-8 -*-
"""שרשרת הגיבוי בטעינת מנוע (מפת הכשלים 06.12.2026, ממצא 16).

כשהטעינה נכשלת השרת מנסה בסדר קבוע: בלי האצה מיוחדת, פינוי הכרטיס, דיוק נמוך יותר,
ובסוף המעבד. עד היום לא הייתה לזה אף בדיקה. כאן המנוע מוחלף בזיוף שנכשל לפי תסריט.
"""
import unittest
from unittest.mock import patch

import transcribe_server as server


class FakeModel:
    def __init__(self, device, compute_type, flash):
        self.device, self.compute_type, self.flash = device, compute_type, flash


class LoadFallbackTest(unittest.TestCase):
    def setUp(self):
        self.saved_cache = dict(server._model_cache)
        self.saved_used = dict(server._model_last_used)
        self.saved_flash = server._flash_attention_disabled
        server._model_cache.clear()
        server._model_last_used.clear()
        server._flash_attention_disabled = False
        self.calls = []

    def tearDown(self):
        server._model_cache.clear()
        server._model_cache.update(self.saved_cache)
        server._model_last_used.clear()
        server._model_last_used.update(self.saved_used)
        server._flash_attention_disabled = self.saved_flash

    def load(self, script, model_id="מנוע-בדיקה"):
        """script: רשימת שגיאות לפי סדר הניסיונות; None = הניסיון מצליח."""
        steps = iter(script)

        def fake_whisper(path, device, compute_type, flash_attention):
            self.calls.append((device, compute_type, flash_attention))
            error = next(steps)
            if error:
                raise RuntimeError(error)
            return FakeModel(device, compute_type, flash_attention)

        with patch.object(server.faster_whisper, "WhisperModel", fake_whisper), \
                patch.object(server, "get_device", lambda: "cuda"), \
                patch.object(server, "_evict_all_whisper_models", lambda: None), \
                patch.object(server, "_unload_ollama_models", lambda: 0), \
                patch.object(server, "_cleanup_gpu_memory", lambda: None), \
                patch.object(server, "_patch_feature_extractor", lambda model, model_id: None):
            return server._load_model_now(model_id)

    def test_loads_normally_on_the_card(self):
        model = self.load([None])
        self.assertEqual((model.device, model.compute_type), ("cuda", "int8_float16"))
        self.assertIn("מנוע-בדיקה::int8_float16", server._model_cache)

    def test_flash_attention_failure_retries_without_it_and_remembers(self):
        model = self.load(["Flash Attention is not supported", None])
        self.assertFalse(model.flash)
        self.assertTrue(server._flash_attention_disabled)

    def test_out_of_memory_frees_the_card_and_retries(self):
        model = self.load(["CUDA out of memory", None])
        self.assertEqual((model.device, model.compute_type), ("cuda", "int8_float16"))
        self.assertEqual(len(self.calls), 2)

    def test_still_out_of_memory_tries_lighter_precision_then_the_processor(self):
        model = self.load(["out of memory", "out of memory", None])
        self.assertEqual((model.device, model.compute_type), ("cuda", "int8"))
        self.assertIn("מנוע-בדיקה::int8", server._model_cache)

        server._model_cache.clear()
        self.calls.clear()
        model = self.load(["out of memory", "out of memory", "out of memory", None])
        self.assertEqual((model.device, model.compute_type), ("cpu", "int8"))
        self.assertEqual([call[0] for call in self.calls], ["cuda", "cuda", "cuda", "cpu"])

    def test_missing_card_libraries_fall_back_to_the_processor_under_the_right_key(self):
        model = self.load(["Library cublas64_12.dll is not found or cannot be loaded", None])
        self.assertEqual((model.device, model.compute_type), ("cpu", "int8"))
        self.assertIn("מנוע-בדיקה::int8", server._model_cache)
        self.assertNotIn("מנוע-בדיקה::int8_float16", server._model_cache)   # היה הבאג

    def test_unknown_error_is_not_swallowed(self):
        with self.assertRaises(RuntimeError):
            self.load(["קובץ המנוע פגום"])
        self.assertEqual(server._model_cache, {})


if __name__ == "__main__":
    unittest.main()
