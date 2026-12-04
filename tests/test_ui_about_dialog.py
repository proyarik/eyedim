"""Tests for the about dialog state helpers (phase 4)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.about_dialog import AboutDialog, qr_target  # noqa: E402


class FakeWindow:
    def __init__(self):
        self.destroyed = False

    def destroy(self):
        self.destroyed = True


class TestQrTarget(unittest.TestCase):
    def test_donate_url(self):
        self.assertEqual(
            qr_target("https://donate.example", "https://project"),
            "https://donate.example")

    def test_placeholder_falls_back(self):
        self.assertEqual(
            qr_target("https://your-donation-link.com", "https://project"),
            "https://project")

    def test_non_http_falls_back(self):
        self.assertEqual(qr_target("", "https://project"), "https://project")


class TestAboutDialogState(unittest.TestCase):
    def _dialog(self):
        return AboutDialog(
            tk=None, translate=lambda key: key, version="v1",
            project_url="p", donate_url="d",
            colors={"panel": "#fff", "muted": "#000",
                    "accent": "#111", "accent_hover": "#222"},
            scale=lambda: 1.0, ui_call=lambda *a: None,
            resource_path=lambda p: p, decorate_window=lambda w: None,
            root_provider=lambda: None)

    def test_initially_closed(self):
        self.assertFalse(self._dialog().is_open())

    def test_close_destroys_and_clears(self):
        dialog = self._dialog()
        window = FakeWindow()
        dialog.window = window
        self.assertTrue(dialog.is_open())
        dialog.close()
        self.assertTrue(window.destroyed)
        self.assertFalse(dialog.is_open())

    def test_close_without_window(self):
        dialog = self._dialog()
        dialog.close()
        self.assertFalse(dialog.is_open())


if __name__ == "__main__":
    unittest.main()
