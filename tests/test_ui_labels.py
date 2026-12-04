"""Tests for pure popup label helpers (phase 4)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.labels import target_name, target_subtitle  # noqa: E402


def translate(key):
    return {
        "target_all": "All displays",
        "target_all_sub": "All connected",
        "target_mon": "Display {0}",
    }.get(key, key)


def position(monitor):
    return monitor.get("pos", "")


class TestTargetLabels(unittest.TestCase):
    def test_target_name_all(self):
        self.assertEqual(target_name("all", {}, translate), "All displays")

    def test_target_name_monitor(self):
        monitors = {"a": {"index": 1}}
        self.assertEqual(target_name("a", monitors, translate), "Display 2")

    def test_target_name_missing_monitor(self):
        self.assertEqual(target_name("x", {}, translate), "Display 1")

    def test_subtitle_all(self):
        self.assertEqual(target_subtitle("all", {}, translate, position),
                         "All connected")

    def test_subtitle_monitor(self):
        monitors = {"a": {"name": "Left", "pos": "left"}}
        self.assertEqual(
            target_subtitle("a", monitors, translate, position),
            "Left · left")

    def test_subtitle_default_name(self):
        monitors = {"a": {"pos": ""}}
        self.assertEqual(
            target_subtitle("a", monitors, translate, position),
            "Display · ")


if __name__ == "__main__":
    unittest.main()
