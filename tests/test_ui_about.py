"""Tests for About-window geometry (phase 4)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.about import (  # noqa: E402
    center_geometry,
    fit_about_size,
    initial_about_geometry,
    initial_about_position,
)


class TestAboutGeometry(unittest.TestCase):
    def test_fit_uses_minimums(self):
        self.assertEqual(fit_about_size(1.0, 100, 100), (260, 304))

    def test_fit_uses_required_size(self):
        self.assertEqual(fit_about_size(1.0, 400, 500), (400, 500))

    def test_fit_scales(self):
        self.assertEqual(fit_about_size(2.0, 100, 100), (520, 608))

    def test_center_geometry(self):
        self.assertEqual(
            center_geometry(260, 304, 1000, 800), "260x304+370+248")

    def test_center_clamps_to_zero(self):
        self.assertEqual(center_geometry(2000, 2000, 1000, 800),
                         "2000x2000+0+0")

    def test_initial_position(self):
        self.assertEqual(initial_about_position(1.0, 1000, 800),
                         "+370+248")

    def test_initial_geometry(self):
        self.assertEqual(initial_about_geometry(1.0, 1000, 800),
                         "260x304+370+248")


if __name__ == "__main__":
    unittest.main()
