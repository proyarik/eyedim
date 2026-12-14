"""Tests for popup close lifecycle (phase 4)."""

import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.popup import (  # noqa: E402
    _mouse_watch_check,
    _popup_autoclose_check,
    _popup_watch_check,
    close_popup,
    input_panel_open,
    popup_key,
)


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


class FakeRoot:
    def __init__(self):
        self.jobs = []

    def after(self, ms, callback):
        self.jobs.append((ms, callback))
        return len(self.jobs)

    def after_cancel(self, _job):
        pass


class FakePicker:
    def __init__(self):
        self.picking = False
        self.opened_at = time.monotonic()

    def is_open(self):
        return True


class FakeUser32:
    def __init__(self):
        self.down = False

    def GetAsyncKeyState(self, _code):
        return 0x8000 if self.down else 0

    def GetCursorPos(self, _ref):
        return 1

    def WindowFromPoint(self, _point):
        return 1


class FakeApp:
    def __init__(self):
        self.popup_window = None
        self._last_popup_close_at = 0.0
        self._popup_opened_at = time.monotonic()
        self._popup_close_job = None
        self._popup_watch_job = None
        self._mouse_watch_job = None
        self._mouse_watch_armed = True
        self._mouse_was_down = False
        self._input_panel_key = None
        self.color_picker_dialog = None
        self.root_window = FakeRoot()
        self._user32 = FakeUser32()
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

    def _dim_root_hwnd(self, window):
        return 1

    def close_popup(self):
        self.calls.append("close_popup")

    def _popup_autoclose_check(self):
        self.calls.append("autoclose_check")

    def _popup_watch_check(self):
        self.calls.append("watch_check")

    def _mouse_watch_check(self):
        self.calls.append("mouse_check")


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
                     "popup_head_ref", "_input_panel_key",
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


class TestPopupWatchers(unittest.TestCase):
    def test_autoclose_waits_for_color_picker(self):
        app = FakeApp()
        app.popup_window = FakeWindow()
        app.color_picker_dialog = FakePicker()
        _popup_autoclose_check(app)
        self.assertEqual(app.root_window.jobs, [])

    def test_watch_waits_for_color_picker(self):
        app = FakeApp()
        app.popup_window = FakeWindow()
        app.color_picker_dialog = FakePicker()
        _popup_watch_check(app)
        self.assertEqual(app.root_window.jobs[-1][0], 180)

    def test_mouse_without_popup_cleans_orphans(self):
        app = FakeApp()
        _mouse_watch_check(app)
        self.assertIn("orphans", app.calls)

    def test_mouse_with_recent_picker_returns(self):
        app = FakeApp()
        app.popup_window = FakeWindow()
        app.color_picker_dialog = FakePicker()
        app._user32.down = True
        _mouse_watch_check(app)
        self.assertEqual(app.root_window.jobs[-1][0], 70)


class TestPopupKey(unittest.TestCase):
    class Event:
        def __init__(self, keysym, state=0):
            self.keysym = keysym
            self.state = state

    def _app(self):
        app = FakeApp()
        app.MONITORS = [{"key": "a"}, {"key": "b"}]
        app.targets = []
        app.quiet = []
        app._set_target = lambda target: app.targets.append(target)
        app.quit_app = lambda *a: app.quiet.append(a)
        return app

    def test_escape_closes_input_panel_first(self):
        app = self._app()
        app._input_panel_key = "a"
        app._close_input_panel = lambda: app.calls.append("close_panel")
        self.assertEqual(popup_key(app, self.Event("Escape")), "break")
        self.assertIn("close_panel", app.calls)
        self.assertNotIn("close_popup", app.calls)

    def test_escape_closes(self):
        app = self._app()
        self.assertEqual(popup_key(app, self.Event("Escape")), "break")
        self.assertIn("close_popup", app.calls)

    def test_ctrl_alt_q_quits(self):
        app = self._app()
        self.assertEqual(popup_key(app, self.Event("q", 0x5)), "break")
        self.assertEqual(app.quiet, [(None, None)])

    def test_zero_selects_all(self):
        app = self._app()
        self.assertEqual(popup_key(app, self.Event("0")), "break")
        self.assertEqual(app.targets, ["all"])

    def test_digit_selects_monitor(self):
        app = self._app()
        self.assertEqual(popup_key(app, self.Event("2")), "break")
        self.assertEqual(app.targets, ["b"])


class TestInputPanelState(unittest.TestCase):
    def test_open_flag(self):
        app = FakeApp()
        self.assertFalse(input_panel_open(app))
        app._input_panel_key = "a"
        self.assertTrue(input_panel_open(app))


if __name__ == "__main__":
    unittest.main()
