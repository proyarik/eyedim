"""Генератор макетов выбора монитора для Eyedim (без зависимостей от приложения)."""
import os
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont, ImageFilter

S = 2  # supersampling
ACCENT = "#d98a12"
ACCENT_SOFT = "#f3d9ae"
PANEL = "#f4f4f6"
TEXT = "#222222"
MUTED = "#7a7a80"
BTN = "#dcdce0"
TRACK = "#c9c9d0"
BORDER = "#e3e3e9"
FONT_DIR = r"C:\Windows\Fonts"

FONTS = {
    "regular": os.path.join(FONT_DIR, "segoeui.ttf"),
    "semibold": os.path.join(FONT_DIR, "seguisb.ttf"),
    "bold": os.path.join(FONT_DIR, "segoeuib.ttf"),
}


def px(v):
    return int(round(v * S))


@lru_cache(maxsize=None)
def font(size, weight="regular"):
    return ImageFont.truetype(FONTS[weight], px(size))


def text(d, xy, s, size=9, weight="regular", fill=TEXT, anchor="la"):
    d.text((px(xy[0]), px(xy[1])), s, font=font(size, weight), fill=fill, anchor=anchor)


def rr(d, box, r, fill=None, outline=None, width=1):
    x0, y0, x1, y1 = (px(v) for v in box)
    d.rounded_rectangle([x0, y0, x1, y1], radius=px(r), fill=fill,
                        outline=outline, width=px(width))


def sun(d, cx, cy, color="#f2a93b"):
    import math
    d.ellipse([px(cx - 4.2), px(cy - 4.2), px(cx + 4.2), px(cy + 4.2)], fill=color)
    for i in range(8):
        a = math.pi / 4 * i
        x0, y0 = cx + math.cos(a) * 6.2, cy + math.sin(a) * 6.2
        x1, y1 = cx + math.cos(a) * 8.2, cy + math.sin(a) * 8.2
        d.line([px(x0), px(y0), px(x1), px(y1)], fill=color, width=px(1.4))


def moon(d, cx, cy, color="#2f5fd0"):
    d.ellipse([px(cx - 5.2), px(cy - 5.2), px(cx + 5.2), px(cy + 5.2)], fill=color)
    d.ellipse([px(cx - 2.6), px(cy - 6.6), px(cx + 5.4), px(cy + 1.0)], fill=PANEL)


def contrast(d, cx, cy):
    rr(d, (cx - 5.2, cy - 5.2, cx + 5.2, cy + 5.2), 5.2, fill=None, outline="#444444", width=1.2)
    d.pieslice([px(cx - 5.2), px(cy - 5.2), px(cx + 5.2), px(cy + 5.2)], 90, 270, fill="#444444")


def gear(d, cx, cy, color="#5a5a60"):
    import math
    d.ellipse([px(cx - 5.6), px(cy - 5.6), px(cx + 5.6), px(cy + 5.6)],
              outline=color, width=px(1.4))
    for i in range(8):
        a = math.pi / 4 * i
        d.line([px(cx + math.cos(a) * 5.6), px(cy + math.sin(a) * 5.6),
                px(cx + math.cos(a) * 7.6), px(cy + math.sin(a) * 7.6)],
               fill=color, width=px(1.6))
    d.ellipse([px(cx - 1.6), px(cy - 1.6), px(cx + 1.6), px(cy + 1.6)], fill=color)


def palette(d, cx, cy):
    d.ellipse([px(cx - 7), px(cy - 6.2), px(cx + 7), px(cy + 7.8)], fill="#5f6068")
    for (dx, dy), col in (((-2.6, -2.4), ACCENT), ((1.8, -2.8), "#2f5fd0"),
                          ((-3.0, 1.6), "#d94f4f"), ((2.4, 2.0), "#3aa06a")):
        d.ellipse([px(cx + dx - 1.3), px(cy + dy - 1.3),
                   px(cx + dx + 1.3), px(cy + dy + 1.3)], fill=col)


def cursor(d, x, y):
    pts = [(x, y), (x, y + 13), (x + 3.4, y + 9.6), (x + 5.8, y + 14.4),
           (x + 8.2, y + 13.2), (x + 5.8, y + 8.4), (x + 10.4, y + 8.0)]
    d.polygon([px(a) for pt in pts for a in pt], fill="#ffffff", outline="#333333")


def slider_row(d, y, icon, value, label, vmin=0, vmax=100):
    icon(d, 27, y + 11)
    x0, x1 = 44, 266
    cy = y + 11
    frac = (value - vmin) / (vmax - vmin)
    pos = x0 + 6 + (x1 - x0 - 12) * frac
    d.rectangle([px(x0 + 6), px(cy - 1), px(x1 - 6), px(cy + 1)], fill=TRACK)
    if pos > x0 + 7:
        d.rectangle([px(x0 + 6), px(cy - 1), px(pos), px(cy + 1)], fill=ACCENT)
    d.ellipse([px(pos - 6), px(cy - 6), px(pos + 6), px(cy + 6)], fill=ACCENT)
    text(d, (302, cy), label, 9, "semibold", TEXT, "rm")


def minimap(d, x, y, active):  # active: "all", "left", "right", "hover-left", "hover-right"
    w, h = 35, 30
    left_box = (x, y, x + w, y + h)
    right_box = (x + w + 4, y, x + 2 * w + 4, y + h)
    for box, side, num in ((left_box, "left", "2"), (right_box, "right", "1")):
        if active == "all" or active == side:
            fill, fg, outline = ACCENT, "#ffffff", None
        elif active == "hover-" + side:
            fill, fg, outline = ACCENT_SOFT, ACCENT, ACCENT
        else:
            fill, fg, outline = "#dcdce2", "#6b6b70", None
        rr(d, box, 3, fill=fill, outline=outline, width=1.6)
        text(d, ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), num, 8.5, "bold", fg, "mm")
    if active == "hover-left":
        cursor(d, x + w - 12, y + h - 13)


def bottom_row(d, y, mode_text):
    rr(d, (21, y, 223, y + 30), 8, fill=BTN)
    gear(d, 37, y + 15)
    text(d, (49, y + 15), mode_text, 8.5, "regular", TEXT, "lm")
    rr(d, (229, y, 259, y + 30), 8, fill=BTN)
    palette(d, 244, y + 15)
    rr(d, (265, y, 295, y + 30), 8, fill=BTN)
    contrast(d, 280, y + 15)


def draw_popup(variant="minimap", state="all", b=25, nl=80, c=50, show_contrast=False):
    W = 316
    bottom_y = 130 if show_contrast else 104
    H = bottom_y + 30 + 12
    img = Image.new("RGBA", (px(W), px(H)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    border = ACCENT if state in ("left", "right") else BORDER
    rr(d, (0, 0, W - 1, H - 1), 10, fill=PANEL, outline=border, width=1.4)

    if variant == "minimap":
        minimap(d, 14, 8, state)
        if state == "all":
            text(d, (97, 9), "Все мониторы", 9.5, "semibold")
            text(d, (97, 25), "одни настройки для всех", 7.5, "regular", MUTED)
        elif state == "left":
            text(d, (97, 9), "Монитор 2", 9.5, "semibold")
            text(d, (97, 25), "Iiyama 612F · левее", 7.5, "regular", MUTED)
            text(d, (302, 10), "Все", 7.5, "regular", "#6b6b70", "ra")
        elif state == "right":
            text(d, (97, 9), "Монитор 1", 9.5, "semibold")
            text(d, (97, 25), "Iiyama 612F · основной", 7.5, "regular", MUTED)
            text(d, (302, 10), "Все", 7.5, "regular", "#6b6b70", "ra")
        elif state == "hover-left":
            text(d, (97, 9), "Монитор 2", 9.5, "semibold")
            text(d, (97, 25), "клик — выбрать только его", 7.5, "regular", MUTED)
    else:  # chips
        chips = [("Все", 56), ("2", 36), ("1", 36)]
        x = 14
        for label, w in chips:
            selected = (label == "Все" and state == "all") or \
                       (label == "2" and state == "left") or \
                       (label == "1" and state == "right")
            rr(d, (x, 8, x + w, 36), 14, fill=ACCENT if selected else "#e4e4ea")
            text(d, (x + w / 2, 22), label, 9, "semibold",
                 "#ffffff" if selected else "#5b5b62", "mm")
            x += w + 6
        text(d, (302, 12), "клик по чипу", 7.5, "regular", MUTED, "ra")

    slider_row(d, 44, sun, b, str(b))
    slider_row(d, 70, moon, nl, str(nl))
    if show_contrast:
        slider_row(d, 96, contrast, c, str(c))
    bottom_row(d, bottom_y, "Режим: Пользователь")
    return img


def shadowed(img, blur=14, dy=6, alpha=90):
    pad = px(blur * 2)
    mask = Image.new("L", (img.width + pad * 2, img.height + pad * 2), 0)
    mask.paste(img.split()[3], (pad, pad))
    sh = Image.new("RGBA", mask.size, (10, 12, 18, alpha))
    sh.putalpha(mask.filter(ImageFilter.GaussianBlur(px(blur))))
    return sh, pad


def compose(bg, popup, xy):
    sh, pad = shadowed(popup)
    bg.alpha_composite(sh, (px(xy[0]) - pad, px(xy[1]) - pad + px(6)))
    bg.alpha_composite(popup, (px(xy[0]), px(xy[1])))


def sheet(states):
    margin, top = 44, 96
    gap = 54
    pop_h = 146
    width = margin * 2 + 316
    height = top + len(states) * (pop_h + gap) + 24
    bg = Image.new("RGBA", (px(width), px(height)), "#eceef2")
    d = ImageDraw.Draw(bg)
    text(d, (margin, 30), "Eyedim · выбор монитора", 15, "bold")
    text(d, (margin, 52), "Один клик по схеме. Выбор запоминается: повторно кликать не нужно.",
         9, "regular", MUTED)
    y = top
    for st, caption, sub in states:
        compose(bg, draw_popup("minimap", **st), (margin, y))
        text(d, (margin + 4, y + pop_h + 10), caption, 10, "semibold")
        text(d, (margin + 4, y + pop_h + 26), sub, 8.5, "regular", MUTED)
        y += pop_h + gap
    return bg


def desktop():
    W, H = 1600, 720
    img = Image.new("RGBA", (px(W), px(H)), "#14161b")
    d = ImageDraw.Draw(img)
    for yy in range(px(H)):
        t = yy / px(H)
        d.line([(0, yy), (px(W), yy)],
               fill=(int(26 + 10 * t), int(30 + 10 * t), int(38 + 12 * t)))

    def monitor(x, y, active=False, primary=False):
        sw, sh = 660, 371
        rr(d, (x - 12, y - 12, x + sw + 12, y + sh + 12), 9, fill="#0b0c0f",
           outline="#3a4048", width=1.2)
        rr(d, (x, y, x + sw, y + sh), 3, fill="#0f1217")
        for yy in range(px(y), px(y + sh)):
            t = (yy - px(y)) / px(sh)
            if primary:
                col = (int(30 + 30 * t), int(46 + 34 * t), int(66 + 44 * t))
            else:
                col = (int(34 + 22 * t), int(30 + 20 * t), int(56 + 34 * t))
            d.line([(px(x), yy), (px(x + sw), yy)], fill=col)
        if primary:
            d.rectangle([px(x), px(y + sh - 34), px(x + sw), px(y + sh)], fill="#0c0e12")
            cx = x + sw / 2
            for i in range(6):
                bx = cx - 5 * 26 + i * 26
                rr(d, (bx, y + sh - 27, bx + 18, y + sh - 9), 5, fill="#252a33")
            rr(d, (x + sw - 34, y + sh - 27, x + sw - 16, y + sh - 9), 5, fill=ACCENT)
            text(d, (x + sw / 2, y + sh - 17), "12:41", 7.5, "regular", "#9aa0aa", "mm")
        else:
            wx, wy, ww, wh = x + 110, y + 90, 430, 230
            rr(d, (wx, wy, wx + ww, wy + wh), 7, fill="#20242c", outline="#343a44")
            d.rectangle([px(wx), px(wy), px(wx + ww), px(wy + 24)], fill="#2a303a")
            for i, col in enumerate(("#e06c5b", "#e2b04a", "#68b36b")):
                d.ellipse([px(wx + 9 + i * 12), px(wy + 8),
                           px(wx + 15 + i * 12), px(wy + 14)], fill=col)
            for i in range(5):
                d.rectangle([px(wx + 20), px(wy + 44 + i * 22),
                             px(wx + 20 + (ww - 60) * (0.9 - 0.1 * (i % 3))),
                             px(wy + 52 + i * 22)], fill="#2f3640")
        if active:
            glow = Image.new("RGBA", (px(sw + 60), px(sh + 60)), (0, 0, 0, 0))
            gd = ImageDraw.Draw(glow)
            gd.rounded_rectangle([30, 30, px(sw + 30), px(sh + 30)], radius=px(10),
                                 fill=None, outline=ACCENT, width=px(10))
            img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(px(9))),
                                (px(x - 30), px(y - 30)))
            rr(d, (x + 4, y + 4, x + sw - 4, y + sh - 4), 4, outline=ACCENT, width=2.4)
            label = "Монитор 2"
            tw = d.textlength(label, font=font(9, "semibold")) / S + 18
            bx = x + sw / 2 - tw / 2
            rr(d, (bx, y + 14, bx + tw, y + 36), 11, fill=ACCENT)
            text(d, (bx + tw / 2, y + 25), label, 9, "semibold", "#ffffff", "mm")

    monitor(96, 214, active=True, primary=False)
    monitor(816, 214, primary=True)

    pop = draw_popup("minimap", state="left", b=0, nl=100)
    pop_x = 816 + 660 - 316 - 18
    pop_y = 214 + 371 - 34 - 146 - 12
    compose(img, pop, (pop_x, pop_y))

    text(d, (96, 56), "Eyedim · точечная настройка монитора", 17, "bold", "#e8eaef")
    text(d, (96, 82), "Попап в трее на основном экране — меняет монитор 2, не трогая остальные.",
         10, "regular", "#9aa0aa")
    text(d, (96, 638), "Наведение на схему подсвечивает реальный экран; клик закрепляет цель.",
         11, "regular", "#c7cbd3")
    text(d, (96, 662), "Монитор 2 — 0 % яркости и 100 % ночного света: второй экран можно гасить отдельно.",
         9.5, "regular", "#8d93a0")
    return img.resize((W, H), Image.LANCZOS)


def chips_vs_cards():
    bg = Image.new("RGBA", (px(760), px(680)), "#eceef2")
    d = ImageDraw.Draw(bg)
    text(d, (44, 28), "Вариант B — чипы с номерами мониторов", 14, "bold")
    text(d, (44, 48), "Компактно, но цифры нужно сопоставлять с физическим расположением.",
         9, "regular", MUTED)
    compose(bg, draw_popup("chips", state="left", b=0, nl=100), (44, 80))
    text(d, (48, 236), "Выбран монитор 2 (чип «2» подсвечен)", 9.5, "semibold")
    text(d, (48, 252), "На 3+ мониторах номера в чипах становятся тесными.", 8.5, "regular", MUTED)

    text(d, (44, 300), "Вариант C — панель «Мониторы» без переключений", 14, "bold")
    text(d, (44, 320), "Все регулировки обоих экранов сразу на виду; кликов выбора нет вообще.",
         9, "regular", MUTED)

    PW, PH = 340, 252
    panel = Image.new("RGBA", (px(PW), px(PH)), (0, 0, 0, 0))
    pd = ImageDraw.Draw(panel)
    rr(pd, (0, 0, PW - 1, PH - 1), 10, fill=PANEL, outline=BORDER, width=1.2)
    text(pd, (16, 12), "Мониторы", 10, "bold")
    text(pd, (16, 28), "у каждого экрана — свой набор", 7.5, "regular", MUTED)
    blocks = [
        ("Монитор 2 · левее", 0, 100, 50),
        ("Монитор 1 · основной", 25, 80, 50),
    ]
    by = 48
    for name, bb, nn, cc in blocks:
        rr(pd, (14, by, PW - 14, by + 92), 8, fill="#ececef")
        text(pd, (24, by + 8), name, 8.5, "semibold")
        yy = by + 26
        for icon, val in ((sun, bb), (moon, nn), (contrast, cc)):
            icon(pd, 30, yy + 7)
            frac = val / 100
            x0, x1 = 42, 270
            pos = x0 + 4 + (x1 - x0 - 8) * frac
            pd.rectangle([px(x0 + 4), px(yy + 6), px(x1 - 4), px(yy + 8)], fill=TRACK)
            pd.rectangle([px(x0 + 4), px(yy + 6), px(pos), px(yy + 8)], fill=ACCENT)
            pd.ellipse([px(pos - 4), px(yy + 3), px(pos + 4), px(yy + 11)], fill=ACCENT)
            text(pd, (PW - 24, yy + 7), str(val), 8, "semibold", TEXT, "rm")
            yy += 20
        by += 100
    compose(bg, panel, (44, 348))
    text(d, (48, 610), "Вариант для 3–4 мониторов: правка всех сразу, но окно крупнее.",
         8.5, "regular", MUTED)
    return bg


if __name__ == "__main__":
    out = os.path.dirname(os.path.abspath(__file__))
    sheet([
        ({"state": "all", "b": 25, "nl": 80},
         "1. «Все мониторы» — поведение по умолчанию",
         "Один набор значений, как сегодня. Ничего не выбираем."),
        ({"state": "left", "b": 0, "nl": 100},
         "2. Выбран монитор 2",
         "Один клик по левому прямоугольнику. Слайдеры правят только его."),
        ({"state": "hover-left", "b": 0, "nl": 100},
         "3. Наведение без клика",
         "Целевой экран подсвечивается рамкой — видно, куда применится."),
    ]).convert("RGB").save(os.path.join(out, "01-minimap-states.png"), quality=95)
    chips_vs_cards().convert("RGB").save(os.path.join(out, "02-chips-and-cards.png"), quality=95)
    desktop().convert("RGB").save(os.path.join(out, "03-desktop-preview.png"), quality=95)
    print("ok")
