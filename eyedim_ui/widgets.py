"""Tk widgets for Eyedim (phase 4)."""

from __future__ import annotations

import tkinter as tk

from eyedim_ui.slider import (
    resolve_accent,
    slider_has_usable_width,
    slider_thumb_x,
    slider_value_from_x,
    slider_wheel_value,
)


def round_rect(canvas, x0, y0, x1, y1, r, fill, outline="",
               width=1, tags=()):
    r = max(0.5, min(r, (x1 - x0) / 2.0, (y1 - y0) / 2.0))
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
           x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return canvas.create_polygon(
        pts, smooth=True, fill=fill, outline=outline,
        width=width, tags=tags)


def draw_round_rect(canvas, w, h, color, scale, photo_factory, radius=6):
    if w < 2 or h < 2:
        return
    radius = int(round(radius * scale()))
    photo = photo_factory(int(w), int(h), color, radius)
    canvas.create_image(0, 0, image=photo, anchor="nw")


def draw_vector_eyedropper(canvas, x, y, color, scale, feather_factory,
                           fallback_factory):
    size = int(round(26 * scale()))
    photo = feather_factory(size, color=color)
    if photo is None:
        photo = fallback_factory(size, color=color)
    canvas.create_image(x, y, image=photo, anchor="center")


class ThinSlider(tk.Canvas):
    def __init__(self, parent, from_=0, to=100, command=None, initial=0, *,
                 scale=1.0, accent="#d98a12", track="#d9d9d9",
                 background="#ffffff", thumb_factory=None):
        self._scale = float(scale)
        self._accent = accent
        self._track = track
        self._thumb = thumb_factory
        super().__init__(
            parent, height=int(22 * self._scale),
            bg=background, highlightthickness=0)
        self.from_ = from_
        self.to = to
        self.command = command
        self._value = initial

        self.bind("<Configure>", self.draw)
        self.bind("<Button-1>", self.on_click)
        self.bind("<B1-Motion>", self.on_drag)
        self.bind("<MouseWheel>", self.on_wheel)
        self.bind("<Button-4>", self.on_wheel)
        self.bind("<Button-5>", self.on_wheel)

    def get(self):
        return self._value

    def set(self, val, update_command=True):
        val = max(self.from_, min(self.to, int(val)))
        if val == self._value:
            return
        self._value = val
        self.draw()
        if update_command and self.command:
            self.command(self._value)

    def _margin(self):
        thumb_size = int(12 * self._scale)
        return thumb_size // 2 + int(2 * self._scale)

    def draw(self, event=None):
        self.delete("all")
        w = self.winfo_width()
        h = self.winfo_height()
        margin = self._margin()
        line_y = h // 2
        accent = resolve_accent(self._accent)
        pos = slider_thumb_x(
            self._value, self.from_, self.to, w, margin)

        if pos > margin:
            self.create_rectangle(
                margin, line_y - 1, pos, line_y + 1,
                fill=accent, outline="")
        if pos < w - margin:
            self.create_rectangle(
                pos, line_y - 1, w - margin, line_y + 1,
                fill=self._track, outline="")

        thumb_px = int(12 * self._scale)
        image = (self._thumb(thumb_px, accent)
                 if self._thumb is not None else None)
        self.create_image(pos, line_y, image=image, anchor="center")

    def _update_from_event(self, event):
        width = self.winfo_width()
        margin = self._margin()
        if not slider_has_usable_width(width, margin):
            return
        val = slider_value_from_x(
            event.x, self.from_, self.to, width, margin)
        self.set(val, update_command=True)

    def on_click(self, event):
        self._update_from_event(event)

    def on_drag(self, event):
        self._update_from_event(event)

    def on_wheel(self, event):
        delta = 1 if event.delta > 0 or event.num == 4 else -1
        self.set(slider_wheel_value(
            self._value, delta, self.from_, self.to), update_command=True)
