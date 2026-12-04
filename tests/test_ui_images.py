"""Tests for the PIL photo cache (phase 4)."""

import os
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ui.images import PhotoCache, tinted_icon  # noqa: E402


class TestPhotoCache(unittest.TestCase):
    def _cache(self, accent="#ff0000", **kwargs):
        self.made = []

        def factory(image):
            self.made.append(image)
            return {"size": image.size, "image": image}

        return PhotoCache(accent_provider=accent, photo_factory=factory,
                          **kwargs)

    def test_renders_and_caches(self):
        cache = self._cache()
        paint_calls = []

        def paint(draw, scale):
            paint_calls.append(scale)
            draw.rectangle([0, 0, 10, 10], fill=(255, 0, 0, 255))

        first = cache.photo(("x", 1), 10, 5, paint)
        second = cache.photo(("x", 1), 10, 5, paint)
        self.assertIs(first, second)
        self.assertEqual(first["size"], (10, 5))
        self.assertEqual(len(self.made), 1)
        self.assertEqual(paint_calls, [4])

    def test_clamps_size(self):
        cache = self._cache()
        photo = cache.photo(("x", 1), 0, -2, lambda d, s: None)
        self.assertEqual(photo["size"], (1, 1))

    def test_transient_keys(self):
        cache = self._cache()
        self.assertTrue(cache.is_transient(("thumb", 1)))
        self.assertTrue(cache.is_transient(("mon", "a")))
        self.assertTrue(cache.is_transient(("link",)))
        self.assertTrue(cache.is_transient(("x", "#ff0000")))
        self.assertFalse(cache.is_transient(("x", "#00ff00")))
        self.assertFalse(cache.is_transient("x"))

    def test_eviction(self):
        cache = self._cache(cache_max=1, transient_max=1)
        a = cache.photo(("a",), 2, 2, lambda d, s: None)
        cache.photo(("b",), 2, 2, lambda d, s: None)
        # Re-requesting "a" rebuilds it after eviction.
        a2 = cache.photo(("a",), 2, 2, lambda d, s: None)
        self.assertIsNot(a, a2)

    def test_clear(self):
        cache = self._cache()
        first = cache.photo(("a",), 2, 2, lambda d, s: None)
        cache.clear()
        second = cache.photo(("a",), 2, 2, lambda d, s: None)
        self.assertIsNot(first, second)


class TestTintedIcon(unittest.TestCase):
    def _asset(self, tmp):
        path = os.path.join(tmp, "feather.png")
        img = Image.new("RGBA", (4, 4), (255, 255, 255, 128))
        img.save(path)
        return path

    def test_tints_and_clamps_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._asset(tmp)
            made = []
            photo = tinted_icon(path, 2, "#ff0000",
                                photo_factory=lambda img: made.append(img) or img)
            self.assertIs(photo, made[0])
            self.assertEqual(photo.size, (8, 8))
            r, g, b, a = photo.getpixel((0, 0))
            self.assertEqual((r, g, b), (255, 0, 0))
            self.assertEqual(a, 128)

    def test_missing_asset_returns_none(self):
        self.assertIsNone(tinted_icon("missing.png", 16, "#ffffff",
                                      photo_factory=lambda img: img))

    def test_factory_error_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._asset(tmp)

            def boom(_img):
                raise OSError("no tk")

            self.assertIsNone(tinted_icon(path, 16, "#ffffff", boom))


if __name__ == "__main__":
    unittest.main()
