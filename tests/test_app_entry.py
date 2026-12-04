"""Smoke tests for the thin entry point (phase 4)."""

import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestEntryPoint(unittest.TestCase):
    def test_app_module_import_does_not_start_ui(self):
        code = (
            "import eyedim_app; "
            "print(eyedim_app.root_window, eyedim_app.tray_icon_ref); "
            "eyedim_app.quit_app(None, None)")
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=ROOT,
            capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "None None")

    def test_entry_is_thin(self):
        with open(os.path.join(ROOT, "eyedim.pyw"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("from eyedim_app import main", text)
        self.assertLess(len(text.splitlines()), 15)

    def test_popup_proxy_forwards_globals(self):
        code = (
            "import eyedim_app; "
            "eyedim_app._popup_app._probe_value = 123; "
            "print(eyedim_app._popup_app._probe_value, "
            "eyedim_app._probe_value)")
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=ROOT,
            capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "123 123")

    def test_popup_key_wrapper_returns_break(self):
        code = (
            "import eyedim_app; "
            "eyedim_app._popup_impl.popup_key = lambda app, event: 'break'; "
            "print(eyedim_app._popup_key(None))")
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=ROOT,
            capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "break")


if __name__ == "__main__":
    unittest.main()
