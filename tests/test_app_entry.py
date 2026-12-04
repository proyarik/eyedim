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


if __name__ == "__main__":
    unittest.main()
