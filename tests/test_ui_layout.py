"""Tests for pure mini-map / position layout (phase 4)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.layout import (  # noqa: E402
    box_key_at,
    mini_map_boxes,
    monitor_position_text,
    order_panel_rects,
    popup_position,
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


class TestPopupPosition(unittest.TestCase):
    area = (0, 0, 1000, 800)

    def test_no_icon_bottom_right(self):
        x, y = popup_position(300, 400, None, self.area, 1.0)
        self.assertEqual(x, 690)
        self.assertEqual(y, 340)

    def test_top_taskbar_places_below(self):
        icon = (950, 0, 990, 30)
        x, y = popup_position(300, 400, icon, self.area, 1.0)
        self.assertEqual(y, 38)
        self.assertEqual(x, 692)

    def test_bottom_taskbar_places_above(self):
        icon = (950, 770, 990, 800)
        x, y = popup_position(300, 400, icon, self.area, 1.0)
        self.assertEqual(y, 362)
        self.assertEqual(x, 692)

    def test_right_vertical_taskbar(self):
        icon = (1000, 700, 1030, 740)
        x, y = popup_position(300, 400, icon, self.area, 1.0)
        self.assertEqual(x, 692)
        self.assertEqual(y, 392)

    def test_left_vertical_taskbar(self):
        icon = (-30, 700, 0, 740)
        x, y = popup_position(300, 400, icon, self.area, 1.0)
        self.assertEqual(x, 8)
        self.assertEqual(y, 392)

    def test_positions_are_clamped(self):
        x, y = popup_position(2000, 2000, (950, 770, 990, 800),
                              self.area, 1.0)
        self.assertGreaterEqual(x, 6)
        self.assertGreaterEqual(y, 6)


class TestPanelRects(unittest.TestCase):
    RECTS = [(0, 0, 100, 100), (100, 0, 200, 100), (200, 0, 300, 100)]

    def test_cursor_monitor_first(self):
        self.assertEqual(
            order_panel_rects(self.RECTS, (150, 50)),
            [self.RECTS[1], self.RECTS[0], self.RECTS[2]])

    def test_no_cursor_keeps_order(self):
        self.assertEqual(order_panel_rects(self.RECTS, None), self.RECTS)

    def test_cursor_outside_keeps_order(self):
        self.assertEqual(order_panel_rects(self.RECTS, (999, 999)),
                         self.RECTS)


if __name__ == "__main__":
    unittest.main()
