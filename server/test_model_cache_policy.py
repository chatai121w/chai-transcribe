# -*- coding: utf-8 -*-
import unittest

from server.model_cache_policy import HEADROOM_MB, cache_key, estimate_vram_mb, plan_model_load

MODEL = "ivrit-ai/whisper-large-v3-ct2"
OTHER = "ivrit-ai/whisper-large-v3-turbo-ct2"


class PlanModelLoadTests(unittest.TestCase):
    """לא מחזיקים שני עותקים של אותו מנוע תמלול בכרטיס המסך."""

    def test_nothing_cached_loads_the_default(self):
        plan = plan_model_load([], MODEL, None, "int8_float16")
        self.assertEqual(plan.action, "load")
        self.assertEqual(plan.key, cache_key(MODEL, "int8_float16"))
        self.assertEqual(plan.evict, ())

    def test_exact_copy_is_reused(self):
        cached = [cache_key(MODEL, "float16")]
        plan = plan_model_load(cached, MODEL, "float16", "int8_float16")
        self.assertEqual((plan.action, plan.key, plan.evict), ("reuse", cached[0], ()))

    def test_other_precision_replaces_the_copy_instead_of_adding_one(self):
        """המקרה שמילא את כרטיס המסך: השרת טען עותק אחד, הדף ביקש עותק אחר."""
        cached = [cache_key(MODEL, "int8_float16")]
        plan = plan_model_load(cached, MODEL, "float16", "int8_float16")
        self.assertEqual(plan.action, "load")
        self.assertEqual(plan.key, cache_key(MODEL, "float16"))
        self.assertEqual(plan.evict, (cached[0],))

    def test_no_preference_uses_whatever_copy_is_loaded(self):
        cached = [cache_key(MODEL, "float16")]
        plan = plan_model_load(cached, MODEL, None, "int8_float16")
        self.assertEqual((plan.action, plan.key, plan.compute_type), ("reuse", cached[0], "float16"))

    def test_no_preference_prefers_the_most_recently_used_copy(self):
        older, newer = cache_key(MODEL, "int8_float16"), cache_key(MODEL, "float16")
        plan = plan_model_load([older, newer], MODEL, None, "int8_float16",
                               last_used={older: 10.0, newer: 20.0})
        self.assertEqual(plan.key, newer)

    def test_a_different_model_is_left_alone(self):
        cached = [cache_key(OTHER, "float16")]
        plan = plan_model_load(cached, MODEL, "float16", "int8_float16")
        self.assertEqual(plan.action, "load")
        self.assertEqual(plan.evict, ())

    def test_no_preference_and_only_another_model_cached_loads_default(self):
        plan = plan_model_load([cache_key(OTHER, "float16")], MODEL, None, "int8")
        self.assertEqual((plan.action, plan.compute_type), ("load", "int8"))

    def test_model_names_containing_the_separator_are_not_confused(self):
        local = "C::models::mine"
        cached = [cache_key(local, "float16")]
        plan = plan_model_load(cached, local, "int8", "int8")
        self.assertEqual(plan.evict, (cached[0],))


class RoomForAnotherModelTests(unittest.TestCase):
    """מנוע אחר נשאר בכרטיס רק אם יש מקום לשניהם."""

    FAST = cache_key(OTHER, "int8_float16")

    def test_the_case_that_took_751_seconds(self):
        """המנוע המהיר טעון, 3,861 מגה פנויים, ומבקשים את המדויק (כ-3,090 מגה).
        בלי פינוי שניהם לא נכנסים, והטעינה גלשה לזיכרון הרגיל של המחשב."""
        plan = plan_model_load([self.FAST], MODEL, "float16", "int8_float16", free_mb=3861, needed_mb=3090)
        self.assertEqual(plan.action, "load")
        self.assertEqual(plan.evict, (self.FAST,))

    def test_when_both_fit_the_other_model_stays(self):
        plan = plan_model_load([self.FAST], MODEL, "float16", "int8_float16", free_mb=16000, needed_mb=3090)
        self.assertEqual(plan.evict, ())

    def test_exactly_enough_room_keeps_the_other_model(self):
        plan = plan_model_load([self.FAST], MODEL, "float16", "int8_float16",
                               free_mb=3090 + HEADROOM_MB, needed_mb=3090)
        self.assertEqual(plan.evict, ())
        plan = plan_model_load([self.FAST], MODEL, "float16", "int8_float16",
                               free_mb=3090 + HEADROOM_MB - 1, needed_mb=3090)
        self.assertEqual(plan.evict, (self.FAST,))

    def test_without_a_measurement_nothing_else_is_evicted(self):
        for free_mb, needed_mb in ((None, 3090), (3861, None), (None, None)):
            plan = plan_model_load([self.FAST], MODEL, "float16", "int8_float16", free_mb=free_mb, needed_mb=needed_mb)
            self.assertEqual(plan.evict, ())

    def test_reusing_a_loaded_model_never_evicts_anything(self):
        cached = [self.FAST, cache_key(MODEL, "float16")]
        plan = plan_model_load(cached, MODEL, "float16", "int8_float16", free_mb=100, needed_mb=3090)
        self.assertEqual((plan.action, plan.evict), ("reuse", ()))

    def test_duplicate_copy_and_other_models_are_all_evicted_when_there_is_no_room(self):
        duplicate = cache_key(MODEL, "int8_float16")
        plan = plan_model_load([self.FAST, duplicate], MODEL, "float16", "int8_float16", free_mb=500, needed_mb=3090)
        self.assertEqual(set(plan.evict), {self.FAST, duplicate})
        self.assertEqual(len(plan.evict), 2)

    def test_no_preferred_precision_also_makes_room(self):
        plan = plan_model_load([self.FAST], MODEL, None, "int8_float16", free_mb=1000, needed_mb=1700)
        self.assertEqual((plan.action, plan.evict), ("load", (self.FAST,)))

    def test_least_recently_used_is_evicted_first(self):
        third = cache_key("large-v3", "float16")
        plan = plan_model_load([self.FAST, third], MODEL, "float16", "int8_float16",
                               last_used={self.FAST: 50.0, third: 10.0}, free_mb=200, needed_mb=3090)
        self.assertEqual(plan.evict, (third, self.FAST))


class EstimateVramTests(unittest.TestCase):
    def test_sixteen_bit_load_takes_about_the_file_size(self):
        self.assertEqual(estimate_vram_mb(3087 * 1024 * 1024, "float16"), 3087)

    def test_eight_bit_load_takes_about_half(self):
        self.assertEqual(estimate_vram_mb(3000 * 1024 * 1024, "int8_float16"), 1650)

    def test_unknown_size_gives_no_estimate(self):
        self.assertIsNone(estimate_vram_mb(None, "float16"))
        self.assertIsNone(estimate_vram_mb(0, "float16"))


if __name__ == "__main__":
    unittest.main()
