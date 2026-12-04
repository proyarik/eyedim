"""Tests for Tk widget helpers that do not create a display (phase 4)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.widgets import (  # noqa: E402
    draw_round_rect,
    draw_vector_eyedropper,
    round_rect,
)


class FakeCanvas:
    def __init__(self):
        self.calls = []
        self.images = []

    def create_polygon(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return 42

    def create_image(self, *args, **kwargs):
        self.images.append((args, kwargs))
        return 7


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


class TestDrawHelpers(unittest.TestCase):
    def test_round_rect_skips_tiny(self):
        canvas = FakeCanvas()
        draw_round_rect(canvas, 1, 10, "red", lambda: 1,
                        lambda *a: "img")
        self.assertEqual(canvas.images, [])

    def test_round_rect_scales_and_draws(self):
        canvas = FakeCanvas()
        calls = []
        draw_round_rect(
            canvas, 100, 40, "red", lambda: 1.5,
            lambda w, h, c, r: calls.append((w, h, c, r)) or "img",
            radius=6)
        self.assertEqual(calls, [(100, 40, "red", 9)])
        self.assertEqual(canvas.images[0][0], (0, 0))
        self.assertEqual(canvas.images[0][1]["anchor"], "nw")

    def test_eyedropper_uses_feather(self):
        canvas = FakeCanvas()
        calls = []
        draw_vector_eyedropper(
            canvas, 5, 6, "#112233", lambda: 1.0,
            lambda size, color=None: f"feather-{size}-{color}",
            lambda size, color=None: "fallback")
        self.assertEqual(canvas.images[0][1]["image"], "feather-26-#112233")
        self.assertEqual(canvas.images[0][0], (5, 6))

    def test_eyedropper_falls_back(self):
        canvas = FakeCanvas()
        draw_vector_eyedropper(
            canvas, 0, 0, "#112233", lambda: 1.0,
            lambda size, color=None: None,
            lambda size, color=None: "fallback")
        self.assertEqual(canvas.images[0][1]["image"], "fallback")


if __name__ == "__main__":
    unittest.main()
