"""Tests for popup close lifecycle (phase 4)."""

import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.popup import close_popup  # noqa: E402


class FakeWindow:
    def __init__(self):
        self.withdrawn = False
        self.destroyed = False

    def withdraw(self):
        self.withdrawn = True

    def update_idletasks(self):
        pass

    def destroy(self):
        self.destroyed = True


class FakeApp:
    def __init__(self):
        self.popup_window = None
        self._last_popup_close_at = 0.0
        self._mini_hover_key = "x"
        self._popup_refresh_ref = object()
        self._popup_icons_ref = object()
        self.mini_map_canvas_ref = object()
        self.target_name_ref = object()
        self.target_sub_ref = object()
        self.all_link_ref = object()
        self.dim_slider_ref = object()
        self.dim_label_ref = object()
        self.mode_btn_redraw_ref = object()
        self.palette_btn_redraw_ref = object()
        self.brightness_slider_ref = object()
        self.night_slider_ref = object()
        self.contrast_slider_ref = object()
        self.brightness_label_ref = object()
        self.night_label_ref = object()
        self.contrast_label_ref = object()
        self.calls = []
        self.time = time

    def _cancel_popup_autoclose(self):
        self.calls.append("autoclose")

    def _cancel_popup_watch(self):
        self.calls.append("watch")

    def _cancel_mouse_watch(self):
        self.calls.append("mouse")

    def _hide_tooltip(self):
        self.calls.append("tooltip")

    def close_color_picker(self):
        self.calls.append("picker")

    def _hide_monitor_outline(self):
        self.calls.append("outline")

    def _tray_debug(self, message):
        self.calls.append(("debug", message))

    def _destroy_orphan_popups(self):
        self.calls.append("orphans")


class TestClosePopup(unittest.TestCase):
    def test_closes_and_clears_refs(self):
        app = FakeApp()
        win = FakeWindow()
        app.popup_window = win
        before = time.monotonic()
        close_popup(app)
        self.assertTrue(win.withdrawn)
        self.assertTrue(win.destroyed)
        self.assertIsNone(app.popup_window)
        self.assertGreaterEqual(app._last_popup_close_at, before)
        for name in ("brightness_slider_ref", "night_slider_ref",
                     "contrast_slider_ref", "dim_slider_ref",
                     "mini_map_canvas_ref", "target_name_ref",
                     "_popup_refresh_ref", "_popup_icons_ref"):
            self.assertIsNone(getattr(app, name), name)
        self.assertIn("picker", app.calls)
        self.assertIn("orphans", app.calls)

    def test_no_window_still_clears_refs(self):
        app = FakeApp()
        close_popup(app)
        self.assertIsNone(app.popup_window)
        self.assertIsNone(app._popup_refresh_ref)
        self.assertIn("orphans", app.calls)


if __name__ == "__main__":
    unittest.main()
