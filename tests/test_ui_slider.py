"""Tests for pure slider geometry (phase 4)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.slider import (  # noqa: E402
    resolve_accent,
    slider_has_usable_width,
    slider_thumb_x,
    slider_value_from_x,
    slider_wheel_value,
)


class TestSliderGeometry(unittest.TestCase):
    def test_thumb_endpoints_and_middle(self):
        self.assertAlmostEqual(slider_thumb_x(0, 0, 100, 110, 10), 10)
        self.assertAlmostEqual(slider_thumb_x(100, 0, 100, 110, 10), 100)
        self.assertAlmostEqual(slider_thumb_x(50, 0, 100, 110, 10), 55)

    def test_thumb_empty_range(self):
        self.assertEqual(slider_thumb_x(50, 100, 100, 110, 10), 10)
        self.assertEqual(slider_thumb_x(50, 0, 100, 20, 10), 10)

    def test_value_from_x(self):
        self.assertAlmostEqual(slider_value_from_x(10, 0, 100, 110, 10), 0)
        self.assertAlmostEqual(slider_value_from_x(100, 0, 100, 110, 10), 100)
        self.assertAlmostEqual(slider_value_from_x(55, 0, 100, 110, 10), 50)

    def test_value_from_x_clamps_outside(self):
        self.assertAlmostEqual(slider_value_from_x(-50, 0, 100, 110, 10), 0)
        self.assertAlmostEqual(slider_value_from_x(500, 0, 100, 110, 10), 100)

    def test_value_from_x_no_inner_width(self):
        self.assertEqual(slider_value_from_x(5, 10, 20, 20, 10), 10)

    def test_wheel_value_clamps(self):
        self.assertEqual(slider_wheel_value(50, 1, 0, 100), 53)
        self.assertEqual(slider_wheel_value(50, -1, 0, 100), 47)
        self.assertEqual(slider_wheel_value(99, 1, 0, 100), 100)
        self.assertEqual(slider_wheel_value(1, -1, 0, 100), 0)

    def test_usable_width(self):
        self.assertFalse(slider_has_usable_width(20, 10))
        self.assertFalse(slider_has_usable_width(5, 10))
        self.assertTrue(slider_has_usable_width(21, 10))

    def test_resolve_accent_provider(self):
        self.assertEqual(resolve_accent("#123456"), "#123456")
        value = ["#abcdef"]
        self.assertEqual(resolve_accent(lambda: value[0]), "#abcdef")
        value[0] = "#000000"
        self.assertEqual(resolve_accent(lambda: value[0]), "#000000")


if __name__ == "__main__":
    unittest.main()
