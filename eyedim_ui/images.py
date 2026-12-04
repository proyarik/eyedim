"""PIL-backed photo cache for Tk UI (phase 4).

The Tk ``PhotoImage`` factory is injected so cache/eviction/paint logic can be
tested without creating a display.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Callable

from PIL import Image, ImageDraw


class PhotoCache:
    def __init__(self, accent_provider: Callable[[], str] | str | None = None,
                 photo_factory: Callable[[Image.Image], object] | None = None,
                 cache_max: int = 512, transient_max: int = 32):
        self._accent = accent_provider or (lambda: "")
        self._factory = photo_factory or self._tk_photo
        self._cache: "OrderedDict[tuple, object]" = OrderedDict()
        self._transient: "OrderedDict[tuple, object]" = OrderedDict()
        self._cache_max = cache_max
        self._transient_max = transient_max

    @staticmethod
    def _tk_photo(image):
        from PIL import ImageTk
        return ImageTk.PhotoImage(image)

    def _accent_value(self):
        accent = self._accent
        return accent() if callable(accent) else accent

    def is_transient(self, key) -> bool:
        if not isinstance(key, tuple) or not key:
            return False
        if key[0] in ("mon", "thumb", "link"):
            return True
        try:
            return self._accent_value() in key[1:]
        except Exception:
            return False

    def photo(self, key, w, h, paint, supersample=4):
        transient = self.is_transient(key)
        cache = self._transient if transient else self._cache
        cached = cache.get(key)
        if cached is not None:
            cache.move_to_end(key)
            return cached
        w = max(1, int(round(w)))
        h = max(1, int(round(h)))
        img = Image.new(
            "RGBA", (w * supersample, h * supersample), (0, 0, 0, 0))
        paint(ImageDraw.Draw(img), supersample)
        img = img.resize((w, h), Image.Resampling.BOX)
        photo = self._factory(img)
        cache[key] = photo
        limit = self._transient_max if transient else self._cache_max
        if len(cache) > limit:
            cache.popitem(last=False)
        return photo

    def clear(self) -> None:
        self._cache.clear()
        self._transient.clear()


def tinted_icon(path: str, size, color, photo_factory=None):
    """Tint an RGBA asset with a solid color, resized to ``size``."""
    from PIL import ImageColor
    size = max(8, int(round(size)))
    try:
        glyph = Image.open(path).convert("RGBA")
        glyph = glyph.resize((size, size), Image.Resampling.LANCZOS)
        alpha = glyph.getchannel("A")
        tint = Image.new("RGBA", (size, size),
                         ImageColor.getrgb(color) + (255,))
        tint.putalpha(alpha)
        if photo_factory is None:
            from PIL import ImageTk
            return ImageTk.PhotoImage(tint)
        return photo_factory(tint)
    except Exception:
        return None
