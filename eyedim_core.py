"""Pure helpers shared by Eyedim and its tests.

This module deliberately has no Windows, Tk or hardware dependencies.
Everything here is a pure function or a constant, so it can be imported
on any platform and covered by unit tests without starting the tray app.
"""

import functools
import sys
from array import array

GAMMA_GREEN_MIN = 0.70
GAMMA_BLUE_MIN = 0.55


def clamp_percent(value, default=0):
    try:
        return max(0, min(100, int(value)))
    except Exception:
        return default


def valid_original_brightness(value):
    """Return an integer brightness in 0..100, or None if value is unusable.

    0 is a legitimate brightness (the app's sliders go down to 0), so it
    must be preserved and restored like any other value.
    """
    try:
        value = int(value)
    except Exception:
        return None
    if 0 <= value <= 100:
        return value
    return None


def valid_input_code(value):
    """Return a DDC/CI VCP input-source code (0..255), or None.

    Monitor input codes are single bytes (VCP 0x60); anything else would be
    sent to the monitor as an invalid command, so it is rejected up front.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if 0 <= value <= 255:
        return value
    return None


def monitor_gamma_pair(values, show_contrast):
    """Return (night_light, contrast) for one monitor's stored values."""
    contrast = values[2] if show_contrast else 50
    return (float(values[1]), float(contrast))


def gamma_pairs_for_monitors(monitor_values, target, show_contrast,
                             nl=None, c=None, all_monitors=False):
    """Build the desired gamma pair for every monitor.

    The base pair always comes from that monitor's own stored values.
    ``nl``/``c`` are overrides applied only to the targeted monitors:
    every monitor when ``all_monitors`` is true or the target is "all",
    otherwise just ``target``.
    """
    apply_to_all = bool(all_monitors) or target == "all"
    pairs = {}
    for key, values in monitor_values.items():
        pair = monitor_gamma_pair(values, show_contrast)
        if apply_to_all or key == target:
            if nl is not None:
                pair = (float(nl), pair[1])
            if c is not None:
                pair = (pair[0], float(c))
        pairs[key] = pair
    return pairs


@functools.lru_cache(maxsize=128)
def build_gamma_ramp(nl, c):
    nl_factor = nl / 100.0
    c_factor = (c - 50) / 50.0

    gf = max(GAMMA_GREEN_MIN, 1.0 - 0.40 * nl_factor)
    bf = max(GAMMA_BLUE_MIN, 1.0 - 0.75 * nl_factor)
    scale = 1.0 + c_factor * (0.5 if c_factor > 0 else 0.4)

    base = []
    for i in range(256):
        v = i * 257
        if c_factor != 0:
            v = max(0, min(65535, int(
                32768 + (v - 32768) / 32768.0 * scale * 32768)))
        base.append(v)

    ramp = array('H', base)
    ramp.extend(min(65535, int(v * gf)) for v in base)
    ramp.extend(min(65535, int(v * bf)) for v in base)
    if sys.byteorder != 'little':
        ramp.byteswap()
    return ramp.tobytes()


def gamma_state_value(state, now):
    if state["dur"] <= 0 or now >= state["t0"] + state["dur"]:
        return state["to"]
    p = (now - state["t0"]) / state["dur"]
    p = p * p * (3 - 2 * p)
    (a0, b0), (a1, b1) = state["from"], state["to"]
    return a0 + (a1 - a0) * p, b0 + (b1 - b0) * p


def dim_alpha(pct):
    try:
        p = max(0.0, min(100.0, float(pct)))
    except Exception:
        p = 0.0
    return 0.0 if p <= 0.0 else min(0.995, p / 100.0 * 0.995)


def plan_brightness_restore(original_brightness, live_keys, index_of):
    """Return [(key, sbc_index, value)] for monitors worth restoring.

    Values outside 0..100, unknown values, disconnected monitors and
    monitors without a reliable SBC index are skipped. Brightness 0 is
    restored like any other value.
    """
    plan = []
    for key, value in original_brightness.items():
        if value is None:
            continue
        try:
            value = int(value)
        except Exception:
            continue
        if value < 0 or value > 100:
            continue
        if key not in live_keys:
            continue
        idx = index_of(key)
        if idx is None:
            continue
        plan.append((key, idx, value))
    return plan
