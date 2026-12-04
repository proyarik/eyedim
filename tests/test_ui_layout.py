"""Tests for pure mini-map / position layout (phase 4)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.layout import (  # noqa: E402
    box_key_at,
    mini_map_boxes,
    monitor_position_text,
)


def monitor(key, rect):
    return {"key": key, "rect": rect}


def translate(key):
    return key


class TestMonitorPosition(unittest.TestCase):
    def test_empty_monitors(self):
        self.assertEqual(monitor_position_text(monitor("a", (0, 0, 1, 1)),
                                               [], translate), "")

    def test_left_right(self):
        monitors = [monitor("a", (0, 0, 100, 100)),
                    monitor("b", (100, 0, 200, 100))]
        self.assertEqual(monitor_position_text(monitors[0], monitors,
                                               translate), "pos_left")
        self.assertEqual(monitor_position_text(monitors[1], monitors,
                                               translate), "pos_right")

    def test_top_bottom(self):
        monitors = [monitor("a", (0, 0, 100, 100)),
                    monitor("b", (0, 100, 100, 200))]
        self.assertEqual(monitor_position_text(monitors[0], monitors,
                                               translate), "pos_top")
        self.assertEqual(monitor_position_text(monitors[1], monitors,
                                               translate), "pos_bottom")


class TestMiniMapBoxes(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(mini_map_boxes([], 80, 40), [])

    def test_three_monitors_grid(self):
        monitors = [monitor("a", (0, 0, 100, 100)),
                    monitor("b", (100, 0, 200, 100)),
                    monitor("c", (200, 0, 300, 100))]
        boxes = mini_map_boxes(monitors, 80, 40)
        self.assertEqual(len(boxes), 3)
        self.assertEqual([b[0]["key"] for b in boxes], ["a", "b", "c"])
        # Last odd monitor is centered horizontally.
        last = boxes[-1]
        self.assertAlmostEqual((last[1] + last[3]) / 2, 40)
        for b in boxes:
            self.assertLessEqual(b[1], b[3])
            self.assertLessEqual(b[2], b[4])

    def test_two_monitors_fit_aspect(self):
        monitors = [monitor("a", (0, 0, 100, 100)),
                    monitor("b", (100, 0, 300, 100))]
        boxes = mini_map_boxes(monitors, 80, 40)
        self.assertEqual(len(boxes), 2)
        self.assertGreaterEqual(boxes[0][1], 0)
        self.assertLessEqual(boxes[1][3], 80)

    def test_box_key_at(self):
        monitors = [monitor("a", (0, 0, 10, 10))]
        boxes = mini_map_boxes(monitors, 80, 40)
        b = boxes[0]
        self.assertEqual(box_key_at(boxes, b[1], b[2]), "a")
        self.assertIsNone(box_key_at(boxes, -1, -1))


if __name__ == "__main__":
    unittest.main()
