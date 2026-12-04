"""Tests for color-picker pure helpers (phase 4)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.color_picker import (  # noqa: E402
    initial_color_state,
    picker_layout,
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


if __name__ == "__main__":
    unittest.main()
