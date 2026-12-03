"""Dim overlay controller (phase 3).

Tk window creation and Win32 click-through stay in the application; this
controller owns the per-monitor window registry and applies/deletes overlays.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping, Sequence

from eyedim_core import dim_alpha


class DimController:
    def __init__(self,
                 window_factory: Callable[[Mapping[str, Any]], Any],
                 monitors: Callable[[], Sequence[Mapping[str, Any]]],
                 dim_for: Callable[[str], int],
                 click_through: Callable[[Any], None],
                 root_hwnd: Callable[[Any], Any],
                 raise_popup: Callable[[], None] | None = None,
                 logger: Callable[[str], None] | None = None):
        self._factory = window_factory
        self._monitors = monitors
        self._dim_for = dim_for
        self._click_through = click_through
        self._root_hwnd = root_hwnd
        self._raise_popup = raise_popup
        self._logger = logger
        self.windows: dict[str, Any] = {}
        self.suppressed = False

    def _log(self, message: str) -> None:
        if self._logger is not None:
            self._logger(message)

    def apply(self) -> None:
        for monitor in self._monitors():
            key = monitor["key"]
            window = self.windows.get(key)
            if window is None:
                continue
            pct = 0 if self.suppressed else self._dim_for(key)
            try:
                window.attributes("-alpha", dim_alpha(pct))
                self._click_through(self._root_hwnd(window))
            except Exception as exc:
                self._log(f"dim: apply failed for {key!r}: {exc!r}")

    def rebuild(self) -> None:
        monitors = list(self._monitors())
        keys = {monitor["key"] for monitor in monitors}
        for key in list(self.windows):
            if key not in keys:
                window = self.windows.pop(key)
                try:
                    window.destroy()
                except Exception:
                    pass
        for monitor in monitors:
            key = monitor["key"]
            left, top, right, bottom = monitor["rect"]
            window = self.windows.get(key)
            if window is not None:
                try:
                    if window.winfo_exists():
                        window.geometry(
                            f"{right - left}x{bottom - top}+{left}+{top}")
                        continue
                except Exception:
                    pass
            try:
                self.windows[key] = self._factory(monitor)
            except Exception as exc:
                self._log(f"dim: create failed for {key!r}: {exc!r}")
        self.apply()
        if self._raise_popup is not None:
            self._raise_popup()

    def set_suppressed(self, flag: bool) -> None:
        self.suppressed = bool(flag)
        self.apply()

    def destroy(self) -> None:
        for window in list(self.windows.values()):
            try:
                window.destroy()
            except Exception:
                pass
        self.windows.clear()
