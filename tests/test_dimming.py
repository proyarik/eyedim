"""Tests for the dim overlay controller (phase 3)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_core import dim_alpha  # noqa: E402
from eyedim_dimming import DimController  # noqa: E402


class FakeWindow:
    def __init__(self, key):
        self.key = key
        self.alpha = None
        self.exists = True
        self.destroyed = False
        self.geometries = []

    def attributes(self, name, value):
        if name == "-alpha":
            self.alpha = value

    def winfo_exists(self):
        return self.exists

    def geometry(self, value):
        self.geometries.append(value)

    def destroy(self):
        self.destroyed = True
        self.exists = False


def monitor(key, rect=(0, 0, 100, 100)):
    return {"key": key, "rect": rect}


class TestDimController(unittest.TestCase):
    def _controller(self, monitors, dims=None, factory=None):
        self.created = []
        self.clicked = []
        self.roots = []

        def default_factory(mon):
            self.created.append(mon["key"])
            return FakeWindow(mon["key"])

        self.windows = {}
        ctrl = DimController(
            factory or default_factory,
            lambda: list(monitors),
            lambda key: (dims or {}).get(key, 0),
            lambda hwnd: self.clicked.append(hwnd),
            lambda window: self.roots.append(window) or window,
        )
        return ctrl

    def test_rebuild_creates_all_monitors(self):
        ctrl = self._controller([monitor("a"), monitor("b")])
        ctrl.rebuild()
        self.assertEqual(self.created, ["a", "b"])
        self.assertEqual(set(ctrl.windows), {"a", "b"})
        self.assertEqual(len(self.clicked), 2)

    def test_apply_uses_dim_alpha_and_suppression(self):
        ctrl = self._controller([monitor("a")], dims={"a": 20})
        ctrl.rebuild()
        self.assertAlmostEqual(ctrl.windows["a"].alpha, dim_alpha(20))
        ctrl.set_suppressed(True)
        self.assertEqual(ctrl.windows["a"].alpha, dim_alpha(0))
        ctrl.set_suppressed(False)
        self.assertAlmostEqual(ctrl.windows["a"].alpha, dim_alpha(20))

    def test_rebuild_updates_geometry_and_keeps_window(self):
        ctrl = self._controller([monitor("a", (0, 0, 10, 10))])
        ctrl.rebuild()
        window = ctrl.windows["a"]
        monitors = [monitor("a", (5, 6, 20, 30))]
        ctrl._monitors = lambda: monitors
        ctrl.rebuild()
        self.assertIs(ctrl.windows["a"], window)
        self.assertEqual(window.geometries[-1], "15x24+5+6")
        self.assertEqual(self.created, ["a"])

    def test_removed_monitor_is_destroyed(self):
        ctrl = self._controller([monitor("a"), monitor("b")])
        ctrl.rebuild()
        removed = ctrl.windows["b"]
        ctrl._monitors = lambda: [monitor("a")]
        ctrl.rebuild()
        self.assertTrue(removed.destroyed)
        self.assertEqual(set(ctrl.windows), {"a"})

    def test_create_failure_is_logged(self):
        logged = []

        def factory(mon):
            raise RuntimeError("no window")

        ctrl = DimController(
            factory,
            lambda: [monitor("a")],
            lambda key: 10,
            lambda hwnd: None,
            lambda window: None,
            logger=logged.append,
        )
        ctrl.rebuild()
        self.assertEqual(ctrl.windows, {})
        self.assertTrue(logged)

    def test_destroy_all(self):
        ctrl = self._controller([monitor("a"), monitor("b")])
        ctrl.rebuild()
        windows = list(ctrl.windows.values())
        ctrl.destroy()
        self.assertTrue(all(w.destroyed for w in windows))
        self.assertEqual(ctrl.windows, {})


if __name__ == "__main__":
    unittest.main()
