"""Tests for color-picker pure helpers (phase 4)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.color_picker import (  # noqa: E402
    apply_hsv_from_hex,
    eyedropper_action,
    initial_color_state,
    picker_layout,
    picker_position,
    state_hex,
    update_from_lum,
    update_from_spectrum,
    update_lum_wheel,
)


class TestInitialColorState(unittest.TestCase):
    def test_gray_uses_defaults(self):
        state = initial_color_state("#808080")
        self.assertEqual(state["hue"], 32.0)
        self.assertAlmostEqual(state["sat"], 0.9)
        self.assertAlmostEqual(state["val"], 0.5019607843)
        self.assertEqual(state["hex"], "#808080")

    def test_black_uses_full_defaults(self):
        state = initial_color_state("#000000")
        self.assertEqual(state["hue"], 32.0)
        self.assertAlmostEqual(state["sat"], 0.9)
        self.assertAlmostEqual(state["val"], 0.85)

    def test_red_preserves_hsv(self):
        state = initial_color_state("#ff0000")
        self.assertAlmostEqual(state["hue"], 0.0)
        self.assertAlmostEqual(state["sat"], 1.0)
        self.assertAlmostEqual(state["val"], 1.0)

    def test_all_keys_present(self):
        state = initial_color_state("#123456")
        for key in ("hue", "sat", "val", "lum", "hex", "sampling",
                    "wait_release", "sample_job", "sample_prev_hex"):
            self.assertIn(key, state)
        self.assertFalse(state["sampling"])
        self.assertIsNone(state["sample_job"])


class TestPickerLayout(unittest.TestCase):
    def test_scale_1(self):
        self.assertEqual(picker_layout(1.0), {
            "spec_w": 264, "spec_h": 136, "lum_w": 18,
            "swatch_sz": 76, "ctrl_h": 30})

    def test_scale_2(self):
        self.assertEqual(picker_layout(2.0), {
            "spec_w": 528, "spec_h": 272, "lum_w": 36,
            "swatch_sz": 152, "ctrl_h": 60})


class TestPickerStateMath(unittest.TestCase):
    def test_state_hex(self):
        state = {"hue": 0, "sat": 1.0, "val": 1.0, "lum": 1.0}
        self.assertEqual(state_hex(state), "#ff0000")
        state["lum"] = 0.5
        self.assertEqual(state_hex(state), "#800000")

    def test_apply_hsv_from_hex_red(self):
        state = initial_color_state("#000000")
        apply_hsv_from_hex(state, "#ff0000")
        self.assertAlmostEqual(state["hue"], 0.0)
        self.assertAlmostEqual(state["sat"], 1.0)
        self.assertAlmostEqual(state["val"], 1.0)
        self.assertAlmostEqual(state["lum"], 1.0)

    def test_apply_hsv_low_value_uses_lum(self):
        state = initial_color_state("#000000")
        apply_hsv_from_hex(state, "#101010")
        self.assertAlmostEqual(state["val"], 0.22)
        self.assertGreater(state["lum"], 0.12)

    def test_spectrum_corners_and_clamp(self):
        state = initial_color_state("#000000")
        update_from_spectrum(state, 0, 0, 100, 50)
        self.assertAlmostEqual(state["hue"], 0.0)
        self.assertAlmostEqual(state["sat"], 1.0)
        self.assertAlmostEqual(state["val"], 1.0)
        update_from_spectrum(state, 999, 999, 100, 50)
        self.assertGreater(state["hue"], 350)
        self.assertAlmostEqual(state["sat"], 0.08)
        self.assertAlmostEqual(state["val"], 0.45)

    def test_lum_top_bottom(self):
        state = initial_color_state("#000000")
        update_from_lum(state, 0, 50)
        self.assertAlmostEqual(state["lum"], 1.0)
        update_from_lum(state, 49, 50)
        self.assertAlmostEqual(state["lum"], 0.12)

    def test_lum_wheel(self):
        state = initial_color_state("#000000")
        state["lum"] = 0.5
        update_lum_wheel(state, 120, 0)
        self.assertAlmostEqual(state["lum"], 0.515)
        update_lum_wheel(state, 0, 4)
        self.assertAlmostEqual(state["lum"], 0.53)
        update_lum_wheel(state, 0, 5)
        self.assertAlmostEqual(state["lum"], 0.515)
        state["lum"] = 1.0
        update_lum_wheel(state, 120, 0)
        self.assertEqual(state["lum"], 1.0)


class TestEyedropperAction(unittest.TestCase):
    def test_wait_while_held(self):
        self.assertEqual(
            eyedropper_action(True, True, False, False, True), "wait")

    def test_wait_release(self):
        self.assertEqual(
            eyedropper_action(False, False, False, False, True),
            "release_done")

    def test_cancel_escape(self):
        self.assertEqual(
            eyedropper_action(False, False, False, True, False), "cancel")

    def test_cancel_right_click(self):
        self.assertEqual(
            eyedropper_action(False, False, True, False, False), "cancel")

    def test_sample_and_finish(self):
        self.assertEqual(
            eyedropper_action(True, True, False, False, False),
            "sample_finish")

    def test_sample(self):
        self.assertEqual(
            eyedropper_action(True, False, False, False, False), "sample")

    def test_cancel_precedes_finish(self):
        self.assertEqual(
            eyedropper_action(True, True, True, False, False), "cancel")


class TestPickerPosition(unittest.TestCase):
    area = (0, 0, 1000, 800)

    def test_centered_without_popup(self):
        self.assertEqual(picker_position(300, 400, None, self.area),
                         (350, 200))

    def test_above_popup(self):
        popup = (800, 500, 150, 200)
        self.assertEqual(picker_position(300, 400, popup, self.area),
                         (650, 92))

    def test_left_of_popup(self):
        popup = (100, 100, 150, 200)
        self.assertEqual(picker_position(300, 400, popup, self.area),
                         (10, 308))

    def test_below_when_no_space(self):
        popup = (400, 400, 150, 200)
        self.assertEqual(picker_position(300, 400, popup, self.area),
                         (92, 390))


if __name__ == "__main__":
    unittest.main()
