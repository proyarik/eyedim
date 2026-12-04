"""Panel test controller (phase 4).

Tk window creation and image photo creation are injected, so the sequence of
open/draw/close can be tested with fakes.
"""

from __future__ import annotations

from contextlib import nullcontext
from typing import Any, Callable, Sequence

from PIL import ImageTk


class PanelTestController:
    def __init__(self, *, tk, root, rects, solids, patterns, hint_ms,
                 translate, close_popup, close_about,
                 get_suppressed, set_suppressed, request_neutral,
                 restore_gamma, shutting_down, logger=None,
                 photo_factory=None, dpi_scope=None):
        self._tk = tk
        self._root = root
        self._rects = rects
        self._solids = list(solids)
        self._patterns = list(patterns)
        self._hint_ms = hint_ms
        self._t = translate
        self._close_popup = close_popup
        self._close_about = close_about
        self._get_suppressed = get_suppressed
        self._set_suppressed = set_suppressed
        self._request_neutral = request_neutral
        self._restore_gamma = restore_gamma
        self._shutting_down = shutting_down
        self._logger = logger
        self._photo = photo_factory or (
            lambda img, canvas: ImageTk.PhotoImage(img, master=canvas))
        self._dpi_scope = dpi_scope or nullcontext
        self.windows: list[Any] = []
        self.hint_job = None
        self._screens: list[Any] = []
        self._state = {"i": 0}
        self._photos: dict[Any, Any] = {}

    def is_open(self) -> bool:
        return bool(self.windows)

    def _log(self, message: str) -> None:
        if self._logger is not None:
            self._logger(message)

    def toggle(self) -> None:
        if self.windows:
            self.close()
        else:
            self.show()

    def close(self, restore_gamma: bool = True) -> None:
        wins = self.windows
        if not wins:
            return
        self.windows = []
        if self.hint_job is not None:
            try:
                self._root.after_cancel(self.hint_job)
            except Exception:
                pass
            self.hint_job = None
        for win in wins:
            try:
                win.destroy()
            except Exception:
                pass
        self._set_suppressed(False)
        if restore_gamma and not self._shutting_down.is_set():
            self._restore_gamma()

    def show(self) -> None:
        self._close_popup()
        self._close_about()
        prev_suppressed = self._get_suppressed()
        screens = []
        gamma_applied = False
        try:
            self._set_suppressed(True)
            with self._dpi_scope():
                for left, top, right, bottom in self._rects():
                    width, height = right - left, bottom - top
                    win = self._tk.Toplevel(self._root, bg="black")
                    win.overrideredirect(True)
                    win.attributes("-topmost", True)
                    win.geometry(f"{width}x{height}+{left}+{top}")
                    canvas = self._tk.Canvas(
                        win, width=width, height=height, bg="black",
                        highlightthickness=0, cursor="none")
                    canvas.pack(fill="both", expand=True)
                    screens.append((win, canvas, width, height))
                self._root.update_idletasks()
            if not screens:
                raise RuntimeError("no screens for panel test")
            self.windows = [screen[0] for screen in screens]
            self._screens = screens
            self._request_neutral()
            gamma_applied = True
            self._state["i"] = 0
            self._photos.clear()
            total = len(self._solids) + len(self._patterns)

            def hide_hint():
                self.hint_job = None
                for _win, canvas, _w, _h in screens:
                    try:
                        if canvas.winfo_exists():
                            canvas.delete("hint")
                    except Exception:
                        pass

            def draw(canvas, width, height, index):
                canvas.delete("all")
                if index < len(self._solids):
                    canvas.config(
                        bg="#%02x%02x%02x" % self._solids[index])
                    return
                key = (index, width, height)
                if key not in self._photos:
                    img = self._patterns[
                        index - len(self._solids)](width, height)
                    self._photos[key] = self._photo(img, canvas)
                canvas.config(bg="black")
                canvas.create_image(
                    0, 0, image=self._photos[key], anchor="nw")

            def draw_hint(canvas, width, height, text):
                font_px = max(11, height // 70)
                tid = canvas.create_text(
                    width // 2, height - height // 16, text=text,
                    fill="#eeeeee", font=("Segoe UI", -font_px),
                    tags="hint")
                x0, y0, x1, y1 = canvas.bbox(tid)
                pad = font_px // 2
                bg = canvas.create_rectangle(
                    x0 - pad * 2, y0 - pad, x1 + pad * 2, y1 + pad,
                    fill="#202020", outline="#3a3a3a", tags="hint")
                canvas.tag_lower(bg, tid)

            def show_current():
                index = self._state["i"]
                names = self._t("test_screens")
                text = self._t("test_hint").format(
                    index + 1, total,
                    names[index] if index < len(names) else "")
                for _win, canvas, width, height in screens:
                    draw(canvas, width, height, index)
                    draw_hint(canvas, width, height, text)
                if self.hint_job is not None:
                    try:
                        self._root.after_cancel(self.hint_job)
                    except Exception:
                        pass
                self.hint_job = self._root.after(
                    self._hint_ms, hide_hint)

            def step(delta):
                if not self.windows:
                    return
                self._state["i"] = (
                    self._state["i"] + delta) % total
                show_current()

            for win, _canvas, _w, _h in screens:
                win.bind("<Button-1>", lambda e: step(1))
                win.bind("<space>", lambda e: step(1))
                win.bind("<Right>", lambda e: step(1))
                win.bind("<Return>", lambda e: step(1))
                win.bind("<Button-3>", lambda e: step(-1))
                win.bind("<Left>", lambda e: step(-1))
                win.bind("<BackSpace>", lambda e: step(-1))
                win.bind("<Escape>", lambda e: self.close())
            show_current()
            for win, _canvas, _w, _h in screens:
                win.lift()
            screens[0][0].focus_force()
        except Exception as exc:
            self._log(f"panel test failed: {exc!r}")
            self.windows = []
            if self.hint_job is not None:
                try:
                    self._root.after_cancel(self.hint_job)
                except Exception:
                    pass
                self.hint_job = None
            for win, _canvas, _w, _h in screens:
                try:
                    win.destroy()
                except Exception:
                    pass
            self._set_suppressed(prev_suppressed)
            if gamma_applied and not self._shutting_down.is_set():
                self._restore_gamma()
