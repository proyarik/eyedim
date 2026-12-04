"""Panel-test image patterns (phase 4)."""

from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

PANEL_TEST_SOLIDS = [(0, 0, 0), (255, 255, 255), (255, 0, 0),
                     (0, 255, 0), (0, 0, 255), (128, 128, 128)]
PANEL_TEST_HINT_MS = 2500


def _grid_lines(draw, w, h, cell, color):
    cx, cy = w // 2, h // 2
    for x in range(cx % cell, w, cell):
        draw.line([(x, 0), (x, h - 1)], fill=color)
    for y in range(cy % cell, h, cell):
        draw.line([(0, y), (w - 1, y)], fill=color)


def render_grid(w, h, divisor=1):
    img = Image.new("RGB", (w, h), (0, 0, 0))
    d = ImageDraw.Draw(img)
    coarse = max(8, round(min(w, h) / 12))
    _grid_lines(d, w, h, max(4, coarse // divisor), (255, 255, 255))
    edge = max(2, round(w / 960))
    d.rectangle([0, 0, w - 1, h - 1], outline=(255, 255, 255), width=edge)
    cx, cy = w // 2, h // 2
    d.line([(cx, 0), (cx, h - 1)], fill=(255, 255, 255), width=edge)
    d.line([(0, cy), (w - 1, cy)], fill=(255, 255, 255), width=edge)
    return img


def render_test_card(w, h, font_factory=None):
    img = Image.new("RGB", (w, h), (60, 60, 60))
    d = ImageDraw.Draw(img)
    _grid_lines(d, w, h, max(8, round(min(w, h) / 10)), (232, 232, 232))
    cell = max(8, round(min(w, h) / 10))
    line_w = max(1, cell // 20)
    cr = round(cell * 0.9)
    for x, y in ((cr * 1.3, cr * 1.3), (w - cr * 1.3, cr * 1.3),
                 (cr * 1.3, h - cr * 1.3), (w - cr * 1.3, h - cr * 1.3)):
        d.ellipse([x - cr, y - cr, x + cr, y + cr],
                  outline=(255, 255, 255), width=line_w)

    R = round(min(w, h) * 0.44)
    S = 2 * R
    inner = Image.new("RGB", (S, S), (26, 26, 26))
    di = ImageDraw.Draw(inner)
    band = S / 6

    def box(x0, y0, x1, y1, fill):
        di.rectangle([round(x0), round(y0), round(x1) - 1, round(y1) - 1],
                     fill=fill)

    bars = [(255, 255, 255), (255, 255, 0), (0, 255, 255), (0, 255, 0),
            (255, 0, 255), (255, 0, 0), (0, 0, 255), (0, 0, 0)]
    for i, col in enumerate(bars):
        box(i * S / 8, 0, (i + 1) * S / 8, band * 1.6, col)
    for i in range(11):
        v = round(i * 25.5)
        box(i * S / 11, band * 1.6, (i + 1) * S / 11, band * 2.5, (v, v, v))
    gy0, gy1 = round(band * 2.5), round(band * 3.2)
    for x in range(S):
        v = round(x * 255 / max(1, S - 1))
        di.line([(x, gy0), (x, gy1 - 1)], fill=(v, v, v))
    fy0, fy1 = band * 3.2, band * 4.2
    for gi, p in enumerate((8, 5, 3, 2, 1)):
        gx = round(S * 0.08 + gi * S * 0.17)
        gw = round(S * 0.15)
        box(gx, fy0, gx + gw, fy1, (0, 0, 0))
        for x in range(0, gw, p * 2):
            box(gx + x, fy0, gx + min(x + p, gw), fy1, (255, 255, 255))
    for i, col in enumerate([(204, 0, 0), (0, 170, 0), (0, 0, 204)]):
        box(i * S / 3, band * 4.2, (i + 1) * S / 3, band * 5, col)
    box(0, band * 5, S, S, (255, 255, 255))
    font = ((font_factory or ImageFont.load_default)(max(10, round(R * 0.11))))
    tb = di.textbbox((0, 0), "EYEDIM", font=font)
    di.text((R - (tb[2] - tb[0]) / 2 - tb[0],
             band * 5.5 - (tb[3] - tb[1]) / 2 - tb[1]),
            "EYEDIM", fill=(0, 0, 0), font=font)

    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, S - 1, S - 1], fill=255)
    cx, cy = w // 2, h // 2
    img.paste(inner, (cx - R, cy - R), mask)
    d.ellipse([cx - R, cy - R, cx + R, cy + R], outline=(255, 255, 255),
              width=max(2, R // 80))
    d.line([(cx - R * 0.12, cy + R * 0.5),
            (cx + R * 0.12, cy + R * 0.5)],
           fill=(255, 255, 255), width=max(1, R // 150))
    return img


def panel_test_patterns(font_factory=None):
    return [
        lambda w, h: render_grid(w, h),
        lambda w, h: render_grid(w, h, 4),
        lambda w, h: render_grid(w, h, 8),
        lambda w, h: render_test_card(w, h, font_factory),
    ]
