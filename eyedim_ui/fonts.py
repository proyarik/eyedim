"""PIL font helper for UI rendering (phase 4)."""

from __future__ import annotations

from PIL import ImageFont


def ui_font(size, bold=True):
    names = (("segoeuib.ttf", "seguisb.ttf", "arialbd.ttf") if bold else
             ("segoeui.ttf", "arial.ttf"))
    px = max(6, int(round(size)))
    for name in names:
        try:
            return ImageFont.truetype(name, px)
        except Exception:
            continue
    return ImageFont.load_default()
