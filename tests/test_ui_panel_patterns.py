"""Tests for panel-test image patterns (phase 4)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.panel_patterns import (  # noqa: E402
    PANEL_TEST_HINT_MS,
    PANEL_TEST_SOLIDS,
    panel_test_patterns,
    render_grid,
    render_test_card,
)


class TestPanelPatterns(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(PANEL_TEST_HINT_MS, 2500)
        self.assertEqual(len(PANEL_TEST_SOLIDS), 6)
        self.assertEqual(PANEL_TEST_SOLIDS[0], (0, 0, 0))
        self.assertEqual(PANEL_TEST_SOLIDS[-1], (128, 128, 128))

    def test_grid_image(self):
        img = render_grid(80, 60)
        self.assertEqual(img.size, (80, 60))
        self.assertEqual(img.getpixel((0, 0)), (255, 255, 255))
        self.assertEqual(img.getpixel((40, 30)), (255, 255, 255))

    def test_grid_divisor(self):
        a = render_grid(80, 60, 1)
        b = render_grid(80, 60, 8)
        self.assertNotEqual(a.tobytes(), b.tobytes())

    def test_test_card_and_font_factory(self):
        called = []

        def font(size):
            called.append(size)
            from PIL import ImageFont
            return ImageFont.load_default()

        img = render_test_card(200, 160, font)
        self.assertEqual(img.size, (200, 160))
        self.assertTrue(called)

    def test_pattern_list(self):
        patterns = panel_test_patterns()
        self.assertEqual(len(patterns), 4)
        self.assertEqual(patterns[0](32, 32).size, (32, 32))


if __name__ == "__main__":
    unittest.main()
