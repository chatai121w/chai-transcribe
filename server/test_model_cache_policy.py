# -*- coding: utf-8 -*-
import unittest

from server.model_cache_policy import cache_key, plan_model_load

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


if __name__ == "__main__":
    unittest.main()
