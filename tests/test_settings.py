"""Tests for the settings/config-file helpers (phase 3)."""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_settings import (  # noqa: E402
    atomic_write_json,
    config_path,
    default_config_dir,
    load_config,
)


class TestPaths(unittest.TestCase):
    def test_default_config_dir_uses_appdata(self):
        self.assertEqual(
            default_config_dir(r"C:\Users\test\AppData\Roaming"),
            os.path.join(r"C:\Users\test\AppData\Roaming", "Eyedim"))

    def test_config_path(self):
        self.assertEqual(
            config_path(r"C:\cfg"), os.path.join(r"C:\cfg", "config.json"))


class TestLoadConfig(unittest.TestCase):
    def test_missing_file_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(load_config(os.path.join(tmp, "missing.json")))

    def test_valid_object(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"target": "all"}, f)
            self.assertEqual(load_config(path), {"target": "all"})

    def test_utf8_bom(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            with open(path, "w", encoding="utf-8-sig") as f:
                f.write('{"a": 1}')
            self.assertEqual(load_config(path), {"a": 1})

    def test_corrupt_json_logs_and_returns_none(self):
        logged = []
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            with open(path, "w", encoding="utf-8") as f:
                f.write("{not json")
            self.assertIsNone(load_config(path, logged.append))
            self.assertTrue(logged)

    def test_non_object_returns_none(self):
        logged = []
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump([1, 2], f)
            self.assertIsNone(load_config(path, logged.append))
            self.assertTrue(logged)


class TestAtomicWrite(unittest.TestCase):
    def test_creates_directory_and_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "sub", "config.json")
            self.assertTrue(atomic_write_json(path, {"a": 1}))
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f), {"a": 1})
            self.assertFalse(os.path.exists(path + ".tmp"))

    def test_replaces_existing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            self.assertTrue(atomic_write_json(path, {"a": 1}))
            self.assertTrue(atomic_write_json(path, {"a": 2}))
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f), {"a": 2})

    def test_failure_returns_false_and_logs(self):
        logged = []
        with tempfile.TemporaryDirectory() as tmp:
            # A directory at the target path makes os.replace fail.
            path = os.path.join(tmp, "config.json")
            os.mkdir(path)
            self.assertFalse(atomic_write_json(path, {"a": 1}, logged.append))
            self.assertTrue(logged)
            leftovers = [name for name in os.listdir(tmp)
                         if name.startswith("config.json.")]
            self.assertEqual(leftovers, [])
            self.assertFalse(os.path.exists(path + ".tmp"))


if __name__ == "__main__":
    unittest.main()
