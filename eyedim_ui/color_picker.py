"""Color-picker pure helpers (phase 4)."""

from __future__ import annotations

from eyedim_ui.colors import (
    hex_to_rgb,
    hsv_to_rgb,
    rgb_to_hex,
    rgb_to_hsv,
)


def initial_color_state(accent: str) -> dict:
    init_r, init_g, init_b = hex_to_rgb(accent)
    h0, s0, v0 = rgb_to_hsv(init_r, init_g, init_b)
    return {
        "hue": h0 if (s0 > 0.02 and v0 > 0.02) else 32.0,
        "sat": max(0.08, min(1.0, s0 if s0 > 0.02 else 0.9)),
        "val": max(0.22, min(1.0, v0 if v0 > 0.02 else 0.85)),
        "lum": 1.0,
        "hex": accent,
        "sampling": False,
        "wait_release": False,
        "sample_job": None,
        "sample_prev_hex": accent,
    }


def picker_layout(scale: float) -> dict:
    return {
        "spec_w": int(264 * scale),
        "spec_h": int(136 * scale),
        "lum_w": int(18 * scale),
        "swatch_sz": int(76 * scale),
        "ctrl_h": int(30 * scale),
    }


def state_hex(state: dict) -> str:
    r, g, b = hsv_to_rgb(
        state["hue"], state["sat"], state["val"] * state["lum"])
    return rgb_to_hex(r, g, b)


def apply_hsv_from_hex(state: dict, norm_hex: str) -> None:
    r, g, b = hex_to_rgb(norm_hex)
    h, sat_v, v_v = rgb_to_hsv(r, g, b)
    if sat_v > 0.02 and v_v > 0.02:
        state["hue"] = h
    state["sat"] = max(0.08, min(1.0, sat_v))
    if v_v >= 0.22:
        state["val"] = min(1.0, v_v)
        state["lum"] = 1.0
    else:
        state["val"] = 0.22
        state["lum"] = max(0.12, v_v / 0.22)


def update_from_spectrum(state: dict, x: float, y: float,
                         spec_w: int, spec_h: int) -> None:
    x = max(0.0, min(float(spec_w - 1), float(x)))
    y = max(0.0, min(float(spec_h - 1), float(y)))
    state["hue"] = (x / max(1, spec_w - 1)) * 359.0
    ty = y / max(1, spec_h - 1)
    state["sat"] = max(0.08, min(1.0, 1.0 - 0.92 * (ty ** 1.25)))
    state["val"] = max(0.22, min(1.0, 1.0 - 0.55 * (ty ** 1.15)))


def update_from_lum(state: dict, y: float, spec_h: int) -> None:
    y = max(0.0, min(float(spec_h - 1), float(y)))
    state["lum"] = max(
        0.12, min(1.0, 1.0 - 0.88 * (y / max(1, spec_h - 1))))


def update_lum_wheel(state: dict, raw_delta: float, num: int,
                     step: float = 0.015) -> None:
    if raw_delta:
        notches = raw_delta / 120.0
    else:
        notches = 1.0 if num == 4 else -1.0
    state["lum"] = max(0.12, min(1.0, state["lum"] + notches * step))


def eyedropper_action(l_down: bool, l_pressed: bool, r_pressed: bool,
                      esc_pressed: bool, wait_release: bool) -> str:
    """Return the next eyedropper action from polled mouse/key states."""
    if wait_release:
        return "wait" if l_down else "release_done"
    if esc_pressed or r_pressed:
        return "cancel"
    if l_pressed:
        return "sample_finish"
    return "sample"


def picker_position(pw: int, ph: int, popup_rect, work_area):
    """Place the picker near the popup or centered in the work area."""
    wl, wt, wr, wb = work_area
    if popup_rect is not None:
        px, py, pw_popup, ph_popup = popup_rect
        x_pos = max(wl + 10, min(wr - pw - 10, px + pw_popup - pw))
        if py - ph - 8 >= wt:
            y_pos = py - ph - 8
        elif px - pw - 8 >= wl:
            x_pos = px - pw - 8
            y_pos = max(wt + 10, min(wb - ph - 10, py))
        else:
            y_pos = min(wb - ph - 10, py + ph_popup + 8)
    else:
        x_pos = max(wl + 10, (wr - pw) // 2)
        y_pos = max(wt + 10, (wb - ph) // 2)
    return int(x_pos), int(y_pos)
