"""Tests for the UI scale helper (phase 4)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.scale import ui_scale  # noqa: E402


class FakeRoot:
    def __init__(self, value=None, error=None):
        self.value = value
        self.error = error

    def winfo_fpixels(self, _unit):
        if self.error is not None:
            raise self.error
        return self.value


class TestUiScale(unittest.TestCase):
    def test_96_dpi(self):
        self.assertEqual(ui_scale(FakeRoot(96)), 1.0)

    def test_144_dpi(self):
        self.assertEqual(ui_scale(FakeRoot(144)), 1.5)

    def test_low_dpi_is_clamped(self):
        self.assertEqual(ui_scale(FakeRoot(48)), 1.0)

    def test_error_falls_back(self):
        self.assertEqual(ui_scale(FakeRoot(error=RuntimeError("no tk"))), 1.0)

    def test_none_falls_back(self):
        self.assertEqual(ui_scale(None), 1.0)


if __name__ == "__main__":
    unittest.main()
