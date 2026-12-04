"""Tests for the UI font helper (phase 4)."""

import os
import sys
import unittest
from unittest import mock

from PIL import ImageFont

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.fonts import ui_font  # noqa: E402


class TestUiFont(unittest.TestCase):
    def test_returns_usable_font(self):
        font = ui_font(12, bold=True)
        self.assertTrue(font.getbbox("A"))

    def test_non_bold(self):
        self.assertTrue(ui_font(10, bold=False).getbbox("A"))

    def test_fallback_when_truetype_fails(self):
        default = ImageFont.load_default()
        with mock.patch("eyedim_ui.fonts.ImageFont.truetype",
                        side_effect=OSError("missing")), \
                mock.patch("eyedim_ui.fonts.ImageFont.load_default",
                           return_value=default):
            font = ui_font(12)
        self.assertIs(font, default)

    def test_small_size_is_clamped(self):
        default = ImageFont.load_default()
        with mock.patch("eyedim_ui.fonts.ImageFont.truetype",
                        side_effect=OSError("missing")), \
                mock.patch("eyedim_ui.fonts.ImageFont.load_default",
                           return_value=default):
            font = ui_font(-5)
        self.assertIs(font, default)


if __name__ == "__main__":
    unittest.main()
