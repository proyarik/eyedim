"""Pure About-window geometry (phase 4)."""

from __future__ import annotations


def fit_about_size(scale: float, req_width: int, req_height: int):
    return (max(int(260 * scale), req_width),
            max(int(304 * scale), req_height))


def center_geometry(pw: int, ph: int, screen_width: int,
                    screen_height: int) -> str:
    return (f"{pw}x{ph}+{max(0, screen_width // 2 - pw // 2)}"
            f"+{max(0, screen_height // 2 - ph // 2)}")


def initial_about_geometry(scale: float, screen_width: int,
                           screen_height: int) -> str:
    return (f"{int(260 * scale)}x{int(304 * scale)}"
            f"+{screen_width // 2 - int(130 * scale)}"
            f"+{screen_height // 2 - int(152 * scale)}")


def initial_about_position(scale: float, screen_width: int,
                           screen_height: int) -> str:
    return (f"+{screen_width // 2 - int(130 * scale)}"
            f"+{screen_height // 2 - int(152 * scale)}")
