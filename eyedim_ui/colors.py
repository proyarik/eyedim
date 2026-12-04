"""Pure color conversion and spectrum image helpers (phase 4).

No Tk imports: the functions return tuples or PIL images so they can be tested
without a display.
"""

from __future__ import annotations

from collections import OrderedDict

from PIL import Image

_CACHE_MAX = 16
_spectrum_photo_cache: "OrderedDict[tuple, Image.Image]" = OrderedDict()


def normalize_hex_color(value, fallback="#d98a12"):
    if isinstance(value, str):
        s = value.strip()
        if len(s) == 7 and s.startswith("#"):
            try:
                int(s[1:], 16)
                return s.lower()
            except ValueError:
                pass
    return fallback


def hex_to_rgb(hex_color, fallback="#d98a12"):
    h = normalize_hex_color(hex_color, fallback).lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def rgb_to_hex(r, g, b):
    return "#{:02x}{:02x}{:02x}".format(
        max(0, min(255, int(round(r)))),
        max(0, min(255, int(round(g)))),
        max(0, min(255, int(round(b)))),
    )


def hsv_to_rgb(h, s, v):
    h = h % 360.0
    s = max(0.0, min(1.0, s))
    v = max(0.0, min(1.0, v))
    c = v * s
    x = c * (1.0 - abs((h / 60.0) % 2.0 - 1.0))
    m = v - c
    if h < 60:
        rp, gp, bp = c, x, 0.0
    elif h < 120:
        rp, gp, bp = x, c, 0.0
    elif h < 180:
        rp, gp, bp = 0.0, c, x
    elif h < 240:
        rp, gp, bp = 0.0, x, c
    elif h < 300:
        rp, gp, bp = x, 0.0, c
    else:
        rp, gp, bp = c, 0.0, x
    return ((rp + m) * 255.0, (gp + m) * 255.0, (bp + m) * 255.0)


def rgb_to_hsv(r, g, b):
    rn, gn, bn = r / 255.0, g / 255.0, b / 255.0
    mx = max(rn, gn, bn)
    mn = min(rn, gn, bn)
    diff = mx - mn
    if diff == 0:
        h = 0.0
    elif mx == rn:
        h = (60.0 * ((gn - bn) / diff) + 360.0) % 360.0
    elif mx == gn:
        h = (60.0 * ((bn - rn) / diff) + 120.0) % 360.0
    else:
        h = (60.0 * ((rn - gn) / diff) + 240.0) % 360.0
    s = 0.0 if mx == 0 else diff / mx
    return (h, s, mx)


def clear_spectrum_cache() -> None:
    _spectrum_photo_cache.clear()


def extract_hex_code(raw_text):
    import re
    if not raw_text:
        return ""
    match = re.search(r"#?([0-9a-fA-F]{6})", str(raw_text).strip())
    if not match:
        return ""
    return ("#" + match.group(1)).lower()


def sanitize_history(raw_list, current_col, default_accent, max_items):
    out = []
    seen = set()
    candidates = [current_col, default_accent]
    if isinstance(raw_list, list):
        candidates.extend(raw_list)
    for item in candidates:
        norm = normalize_hex_color(item, "")
        if norm and norm not in seen:
            seen.add(norm)
            out.append(norm)
        if len(out) >= max_items:
            break
    return out


def push_history(history, hex_color, max_items):
    norm = normalize_hex_color(hex_color, "")
    if not norm:
        return list(history)
    updated = [norm] + [c for c in history if c != norm]
    return updated[:max_items]


def build_excel_spectrum_image(w, h, lum=1.0):
    lum_q = int(round(max(0.1, min(1.0, lum)) * 100))
    key = ("excel_sv", w, h, lum_q)
    if key in _spectrum_photo_cache:
        return _spectrum_photo_cache[key]
    img = Image.new("RGB", (w, h))
    px = img.load()
    lum_f = lum_q / 100.0
    for y in range(h):
        t_y = y / max(1, h - 1)
        sat = max(0.08, 1.0 - 0.92 * (t_y ** 1.25))
        val = max(0.22, (1.0 - 0.55 * (t_y ** 1.15)) * lum_f)
        for x in range(w):
            hue = (x / max(1, w - 1)) * 359.0
            r, g, b = hsv_to_rgb(hue, sat, val)
            px[x, y] = (int(round(r)), int(round(g)), int(round(b)))
    _spectrum_photo_cache[key] = img
    if len(_spectrum_photo_cache) > _CACHE_MAX:
        _spectrum_photo_cache.popitem(last=False)
    return img


def build_lum_bar_image(w, h, hue_deg, sat):
    key = ("excel_lum", w, h, int(round(hue_deg)) % 360,
           int(round(sat * 100)))
    if key in _spectrum_photo_cache:
        return _spectrum_photo_cache[key]
    img = Image.new("RGB", (w, h))
    px = img.load()
    h_deg = key[3]
    s_f = key[4] / 100.0
    for y in range(h):
        v = 1.0 - 0.88 * (y / max(1, h - 1))
        r, g, b = hsv_to_rgb(h_deg, s_f, v)
        row_col = (int(round(r)), int(round(g)), int(round(b)))
        for x in range(w):
            px[x, y] = row_col
    _spectrum_photo_cache[key] = img
    if len(_spectrum_photo_cache) > _CACHE_MAX:
        _spectrum_photo_cache.popitem(last=False)
    return img
