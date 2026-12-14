"""Unit tests for the pure Eyedim helpers.

Run from the repository root with Python 3.13:

    python -m unittest discover -s tests -p "test_*.py" -v
"""

import os
import sys
import unittest
from array import array

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import eyedim_core as core  # noqa: E402


class TestBrightnessValidation(unittest.TestCase):
    def test_zero_is_valid(self):
        self.assertEqual(core.valid_original_brightness(0), 0)

    def test_bounds(self):
        self.assertEqual(core.valid_original_brightness(1), 1)
        self.assertEqual(core.valid_original_brightness(100), 100)
        self.assertIsNone(core.valid_original_brightness(-1))
        self.assertIsNone(core.valid_original_brightness(101))

    def test_coercion(self):
        self.assertEqual(core.valid_original_brightness("50"), 50)
        self.assertIsNone(core.valid_original_brightness(None))
        self.assertIsNone(core.valid_original_brightness("abc"))

    def test_clamp_percent(self):
        self.assertEqual(core.clamp_percent(-5, 0), 0)
        self.assertEqual(core.clamp_percent(150, 0), 100)
        self.assertEqual(core.clamp_percent("50", 0), 50)
        self.assertEqual(core.clamp_percent(None, 7), 7)


class TestInputCodeValidation(unittest.TestCase):
    def test_valid_range(self):
        self.assertEqual(core.valid_input_code(0), 0)
        self.assertEqual(core.valid_input_code(15), 15)
        self.assertEqual(core.valid_input_code(255), 255)

    def test_rejects_out_of_range_and_wrong_types(self):
        for value in (-1, 256, True, False, "15", None, 1.5):
            self.assertIsNone(core.valid_input_code(value), value)


class TestGammaTargets(unittest.TestCase):
    # [brightness, night_light, contrast]
    MONITORS = {"m1": [70, 70, 60], "m2": [20, 20, 40]}

    def test_all_target_keeps_per_monitor_values(self):
        pairs = core.gamma_pairs_for_monitors(
            self.MONITORS, "all", True)
        self.assertEqual(pairs, {"m1": (70.0, 60.0), "m2": (20.0, 40.0)})

    def test_static_restore_does_not_flatten_to_max(self):
        # Regression for the request_gamma_static bug: with target "all"
        # the old code applied (70, 60) to both monitors.
        pairs = core.gamma_pairs_for_monitors(
            self.MONITORS, "all", True, all_monitors=True)
        self.assertEqual(pairs["m2"], (20.0, 40.0))

    def test_single_target_override_uses_other_monitor_contrast(self):
        # Regression for the global _gamma["to"] fallback: changing only
        # night light on m2 must not pull m1's contrast.
        pairs = core.gamma_pairs_for_monitors(
            self.MONITORS, "m2", True, nl=30)
        self.assertEqual(pairs, {"m1": (70.0, 60.0), "m2": (30.0, 40.0)})

    def test_contrast_override_applies_to_all(self):
        pairs = core.gamma_pairs_for_monitors(
            self.MONITORS, "all", True, c=80)
        self.assertEqual(pairs, {"m1": (70.0, 80.0), "m2": (20.0, 80.0)})

    def test_hidden_contrast_is_neutral(self):
        hidden = core.gamma_pairs_for_monitors(
            self.MONITORS, "all", False)
        self.assertEqual(hidden, {"m1": (70.0, 50.0), "m2": (20.0, 50.0)})

    def test_unknown_target_keeps_stored_values(self):
        pairs = core.gamma_pairs_for_monitors(
            self.MONITORS, "missing", True, nl=30)
        self.assertEqual(pairs, {"m1": (70.0, 60.0), "m2": (20.0, 40.0)})

    def test_empty_monitors(self):
        self.assertEqual(
            core.gamma_pairs_for_monitors({}, "all", True), {})

    def test_monitor_gamma_pair(self):
        self.assertEqual(core.monitor_gamma_pair([10, 25, 75], True),
                         (25.0, 75.0))
        self.assertEqual(core.monitor_gamma_pair([10, 25, 75], False),
                         (25.0, 50.0))


class TestGammaRamp(unittest.TestCase):
    def _values(self, nl, c):
        data = core.build_gamma_ramp(nl, c)
        values = array("H")
        values.frombytes(data)
        if sys.byteorder != "little":
            values.byteswap()
        return data, values

    def test_length(self):
        data, _ = self._values(0, 50)
        self.assertEqual(len(data), 768 * 2)

    def test_neutral_is_identity(self):
        _, values = self._values(0, 50)
        self.assertEqual(values[0], 0)
        self.assertEqual(values[255], 65535)
        self.assertEqual(values[256], 0)
        self.assertEqual(values[511], 65535)
        self.assertEqual(values[512], 0)
        self.assertEqual(values[767], 65535)

    def test_night_light_tints_green_and_blue(self):
        _, values = self._values(100, 50)
        red, green, blue = values[255], values[511], values[767]
        self.assertEqual(red, 65535)
        self.assertEqual(green, int(65535 * 0.70))
        self.assertEqual(blue, int(65535 * 0.55))
        self.assertLess(blue, green)
        self.assertLess(green, red)

    def test_contrast_expands_midtones(self):
        _, values = self._values(0, 100)
        self.assertEqual(values[128], 32960)
        self.assertEqual(values[0], 0)
        self.assertEqual(values[255], 65535)

    def test_cache_returns_same_bytes(self):
        self.assertIs(core.build_gamma_ramp(10, 50),
                      core.build_gamma_ramp(10, 50))


class TestGammaInterpolation(unittest.TestCase):
    def test_instant(self):
        state = {"from": (0.0, 0.0), "to": (100.0, 50.0),
                 "t0": 0.0, "dur": 0.0}
        self.assertEqual(core.gamma_state_value(state, 0.0), (100.0, 50.0))

    def test_after_end(self):
        state = {"from": (0.0, 0.0), "to": (100.0, 50.0),
                 "t0": 10.0, "dur": 1.0}
        self.assertEqual(core.gamma_state_value(state, 11.0), (100.0, 50.0))

    def test_midpoint_smoothstep(self):
        state = {"from": (0.0, 0.0), "to": (100.0, 50.0),
                 "t0": 0.0, "dur": 1.0}
        self.assertEqual(core.gamma_state_value(state, 0.5), (50.0, 25.0))

    def test_progress_is_monotonic(self):
        state = {"from": (0.0, 0.0), "to": (100.0, 50.0),
                 "t0": 0.0, "dur": 1.0}
        previous = None
        for step in range(11):
            value = core.gamma_state_value(state, step / 10.0)
            if previous is not None:
                self.assertGreaterEqual(value[0], previous[0])
            previous = value


class TestDimAlpha(unittest.TestCase):
    def test_bounds(self):
        self.assertEqual(core.dim_alpha(0), 0.0)
        self.assertEqual(core.dim_alpha(-5), 0.0)
        self.assertEqual(core.dim_alpha(100), 0.995)
        self.assertEqual(core.dim_alpha(150), 0.995)

    def test_midpoint(self):
        self.assertEqual(core.dim_alpha(50), 0.4975)

    def test_invalid(self):
        self.assertEqual(core.dim_alpha("abc"), 0.0)


class TestBrightnessRestorePlan(unittest.TestCase):
    def test_zero_is_restored(self):
        original = {"a": 0, "b": 50}
        plan = core.plan_brightness_restore(
            original, {"a", "b"}, lambda key: {"a": 0, "b": 1}.get(key))
        self.assertEqual(plan, [("a", 0, 0), ("b", 1, 50)])

    def test_invalid_and_disconnected_are_skipped(self):
        original = {"a": None, "b": 101, "c": -1, "d": 40, "e": 30}
        plan = core.plan_brightness_restore(
            original, {"a", "b", "c", "d"},
            lambda key: {"a": 0, "b": 1, "c": 2, "d": 3, "e": 4}.get(key))
        self.assertEqual(plan, [("d", 3, 40)])

    def test_missing_index_is_skipped(self):
        original = {"a": 40}
        plan = core.plan_brightness_restore(
            original, {"a"}, lambda key: None)
        self.assertEqual(plan, [])


if __name__ == "__main__":
    unittest.main()
