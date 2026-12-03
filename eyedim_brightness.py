"""Pure brightness spring step (phase 3).

The worker keeps per-monitor position/velocity; this function advances one
frame without touching hardware, timers or Tk.
"""

from __future__ import annotations

import math
import threading
import time
from typing import Any, Callable, Sequence

RestorePlan = Sequence[tuple[str, int, int | None]]


def restore_brightness(plan: RestorePlan,
                       write: Callable[[int, int], None],
                       lock: Any,
                       timeout: float = 5.0,
                       logger: Callable[[str], None] | None = None) -> bool:
    """Restore planned brightness values on a worker thread.

    ``write(value, sbc_index)`` is injected; ``lock`` is the display I/O lock
    (``acquire(timeout=...)``/``release()``). Returns True only when every
    planned monitor was written before the overall timeout.
    """
    restored: list[str] = []
    failed: list[str] = []
    done = threading.Event()

    def log(message: str) -> None:
        if logger is not None:
            logger(message)

    def work() -> None:
        deadline = time.monotonic() + timeout
        for key, idx, value in plan:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                failed.append(key)
                continue
            if not lock.acquire(timeout=min(2.0, remaining)):
                log(f"restore: display busy for {key}")
                failed.append(key)
                continue
            try:
                write(int(value), idx)
                restored.append(key)
            except Exception:
                log(f"restore: set_brightness failed for {key} idx={idx}")
                failed.append(key)
            finally:
                try:
                    lock.release()
                except Exception:
                    pass
        done.set()

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    if not done.wait(timeout + 1.0):
        log(f"restore: timeout; restored={len(restored)}/{len(plan)}")
        return False
    if failed:
        log(f"restore: incomplete; restored={len(restored)}/{len(plan)} "
            f"failed={failed}")
        return False
    return True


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
