"""Tests for UI color/image helpers (phase 4)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.colors import (  # noqa: E402
    build_excel_spectrum_image,
    build_lum_bar_image,
    clear_spectrum_cache,
    extract_hex_code,
    hex_to_rgb,
    hsv_to_rgb,
    normalize_hex_color,
    push_history,
    rgb_to_hex,
    rgb_to_hsv,
    sanitize_history,
)


class TestColorConversions(unittest.TestCase):
    def test_normalize_hex(self):
        self.assertEqual(normalize_hex_color("#AABBCC"), "#aabbcc")
        self.assertEqual(normalize_hex_color("nope", "#112233"), "#112233")
        self.assertEqual(normalize_hex_color("#GGGGGG", "#112233"), "#112233")

    def test_hex_rgb(self):
        self.assertEqual(hex_to_rgb("#ff8000"), (255, 128, 0))
        self.assertEqual(hex_to_rgb("bad", "#000000"), (0, 0, 0))

    def test_rgb_hex_clamps_and_rounds(self):
        self.assertEqual(rgb_to_hex(255.4, -5, 127.6), "#ff0080")

    def test_hsv_primaries(self):
        self.assertEqual(hsv_to_rgb(0, 1, 1), (255.0, 0.0, 0.0))
        r, g, b = hsv_to_rgb(120, 1, 1)
        self.assertAlmostEqual(r, 0.0)
        self.assertAlmostEqual(g, 255.0)
        self.assertAlmostEqual(b, 0.0)

    def test_hsv_roundtrip(self):
        h, s, v = rgb_to_hsv(*[int(round(c)) for c in hsv_to_rgb(210, 0.5, 0.8)])
        self.assertAlmostEqual(h, 210, delta=1)
        self.assertAlmostEqual(s, 0.5, delta=0.02)
        self.assertAlmostEqual(v, 0.8, delta=0.02)


class TestSpectrumImages(unittest.TestCase):
    def tearDown(self):
        clear_spectrum_cache()

    def test_excel_image_size_and_cache(self):
        img = build_excel_spectrum_image(16, 8, 1.0)
        self.assertEqual(img.size, (16, 8))
        self.assertIs(build_excel_spectrum_image(16, 8, 1.0), img)

    def test_lum_bar_rows_are_constant(self):
        img = build_lum_bar_image(8, 8, 120, 1.0)
        self.assertEqual(img.size, (8, 8))
        for y in range(8):
            row = [img.getpixel((x, y)) for x in range(8)]
            self.assertEqual(len(set(row)), 1)

    def test_clear_cache_forces_rebuild(self):
        first = build_excel_spectrum_image(8, 8, 0.5)
        clear_spectrum_cache()
        second = build_excel_spectrum_image(8, 8, 0.5)
        self.assertIsNot(first, second)


class TestColorHistory(unittest.TestCase):
    def test_extract_hex(self):
        self.assertEqual(extract_hex_code("#AABBCC"), "#aabbcc")
        self.assertEqual(extract_hex_code("color #123456!"), "#123456")
        self.assertEqual(extract_hex_code("nope"), "")
        self.assertEqual(extract_hex_code(None), "")

    def test_sanitize_dedupes_and_caps(self):
        out = sanitize_history(
            ["#AABBCC", "bad", "#aabbcc", "#112233"],
            "#445566", "#d98a12", 4)
        self.assertEqual(out, ["#445566", "#d98a12", "#aabbcc", "#112233"])

    def test_sanitize_non_list(self):
        self.assertEqual(
            sanitize_history("bad", "#445566", "#d98a12", 4),
            ["#445566", "#d98a12"])

    def test_push_prepends_and_dedupes(self):
        self.assertEqual(
            push_history(["#111111", "#222222"], "#222222", 3),
            ["#222222", "#111111"])
        self.assertEqual(
            push_history(["#111111", "#222222", "#333333"], "#444444", 3),
            ["#444444", "#111111", "#222222"])

    def test_push_invalid_is_noop(self):
        self.assertEqual(push_history(["#111111"], "bad", 3), ["#111111"])


if __name__ == "__main__":
    unittest.main()
