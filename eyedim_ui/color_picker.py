"""Color-picker pure helpers (phase 4)."""

from __future__ import annotations

from eyedim_ui.colors import hex_to_rgb, rgb_to_hsv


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
