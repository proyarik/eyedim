"""Pure brightness spring step (phase 3).

The worker keeps per-monitor position/velocity; this function advances one
frame without touching hardware, timers or Tk.
"""

from __future__ import annotations

import math


def spring_step(pos: float, vel: float, target: float, dt: float,
                w: float) -> tuple[float, float]:
    """Advance a damped spring one frame and snap when close enough."""
    p = float(pos)
    v = float(vel)
    target = float(target)
    dt = max(0.0, min(0.05, float(dt)))
    w = float(w)
    if abs(p - target) <= 1.0 and abs(v) <= 3.0:
        return target, 0.0
    x = p - target
    k = v + w * x
    e = math.exp(-w * dt)
    p = target + (x + k * dt) * e
    v = (v - k * w * dt) * e
    if abs(p - target) < 1.0 and abs(v) < 3.0:
        return target, 0.0
    return p, v


def advance_brightness(pos: float, vel: float, target: float, dt: float,
                       w: float) -> tuple[int, float, float]:
    """One spring frame -> (clamped rounded value, new pos, new vel)."""
    p, v = spring_step(pos, vel, target, dt, w)
    value = max(0, min(100, int(round(p))))
    return value, p, v
