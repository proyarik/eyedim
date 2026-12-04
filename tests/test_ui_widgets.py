"""Tests for Tk widget helpers that do not create a display (phase 4)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.widgets import round_rect  # noqa: E402


class FakeCanvas:
    def __init__(self):
        self.calls = []

    def create_polygon(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return 42


class TestRoundRect(unittest.TestCase):
    def test_points_and_options(self):
        canvas = FakeCanvas()
        result = round_rect(canvas, 0, 0, 100, 50, 10, "red",
                            outline="blue", width=2, tags=("t",))
        self.assertEqual(result, 42)
        args, kwargs = canvas.calls[0]
        points = args[0]
        self.assertEqual(len(points), 24)
        self.assertTrue(kwargs["smooth"])
        self.assertEqual(kwargs["fill"], "red")
        self.assertEqual(kwargs["outline"], "blue")
        self.assertEqual(kwargs["width"], 2)
        self.assertEqual(kwargs["tags"], ("t",))

    def test_radius_is_clamped(self):
        canvas = FakeCanvas()
        round_rect(canvas, 0, 0, 10, 10, 999, "red")
        points = canvas.calls[0][0][0]
        self.assertEqual(points[0], 5)
        self.assertEqual(points[1], 0)

    def test_minimum_radius(self):
        canvas = FakeCanvas()
        round_rect(canvas, 0, 0, 10, 10, 0, "red")
        points = canvas.calls[0][0][0]
        self.assertEqual(points[0], 0.5)


if __name__ == "__main__":
    unittest.main()
