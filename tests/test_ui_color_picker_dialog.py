"""Lifecycle tests for ColorPickerDialog (phase 4)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.color_picker_dialog import ColorPickerDialog  # noqa: E402


class FakeWindow:
    def __init__(self):
        self.destroyed = False
        self.focused = False
        self.alpha = []

    def destroy(self):
        self.destroyed = True

    def focus_force(self):
        self.focused = True

    def attributes(self, *args):
        self.alpha.append(args)


class FakeRoot:
    def after_cancel(self, _job):
        pass


class TestColorPickerDialog(unittest.TestCase):
    def _dialog(self):
        self.suppressed = []
        self.accents = []
        return ColorPickerDialog(
            tk=object(),
            root=FakeRoot(),
            translate=lambda key: key,
            lang=lambda: "en",
            scale=lambda: 1.0,
            colors={name: (lambda: "#000000") for name in (
                "panel", "border", "text", "muted", "field_bg",
                "field_fg", "btn", "btn_hover", "accent_soft",
                "accent_soft_hover")},
            accent=lambda: "#d98a12",
            history=lambda: [],
            max_history=5,
            default_accent="#d98a12",
            set_dim_suppressed=lambda flag: self.suppressed.append(flag),
            set_accent_color=lambda *a, **k: self.accents.append((a, k)),
            build_spectrum=lambda *a: None,
            build_lum=lambda *a: None,
            feather_photo=lambda *a, **k: None,
            draw_round_rect=lambda *a, **k: None,
            draw_vector=lambda *a, **k: None,
            sample_cursor_rgb=lambda: None,
            user32=None,
            dwmapi=None,
            dwm_corner=0,
            apply_dark_titlebar=lambda *a: None,
            work_area=lambda: (0, 0, 100, 100),
            popup=lambda: None,
            resource_path=lambda name: name,
            normalize_hex=lambda value, default: value,
            extract_hex=lambda value: value,
        )

    def test_initial_state(self):
        dialog = self._dialog()
        self.assertFalse(dialog.is_open())
        self.assertFalse(dialog.picking)

    def test_close_no_window_clears_suppression(self):
        dialog = self._dialog()
        dialog.close()
        self.assertEqual(self.suppressed, [False])
        self.assertFalse(dialog.is_open())

    def test_close_destroys_window(self):
        dialog = self._dialog()
        win = FakeWindow()
        dialog.window = win
        dialog.picking = True
        dialog.close()
        self.assertTrue(win.destroyed)
        self.assertEqual(win.alpha, [("-alpha", 1.0)])
        self.assertFalse(dialog.is_open())
        self.assertFalse(dialog.picking)

    def test_open_focuses_existing_window(self):
        dialog = self._dialog()
        win = FakeWindow()
        dialog.window = win
        dialog.open()
        self.assertTrue(win.focused)

    def test_open_calls_show_without_window(self):
        dialog = self._dialog()
        called = []
        dialog.show = lambda: called.append(1)
        dialog.open()
        self.assertEqual(called, [1])


if __name__ == "__main__":
    unittest.main()
