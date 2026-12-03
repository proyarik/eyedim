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


class VcpWriter:
    """One worker thread that writes brightness via DXVA2 SetVCPFeature."""

    def __init__(self, handle: int, on_fail: Callable[[], None], *,
                 dxva2: Any, display_lock: Any,
                 gamma_restore: Callable[[], None],
                 vcp_code: int = 0x10,
                 sleep: Callable[[float], None] = time.sleep):
        self.handle = handle
        self.on_fail = on_fail
        self.value: int | None = None
        self.written: int | None = None
        self.alive = True
        self._dxva2 = dxva2
        self._display_lock = display_lock
        self._gamma_restore = gamma_restore
        self._vcp_code = vcp_code
        self._sleep = sleep
        self.event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def post(self, value: int) -> None:
        self.value = value
        self.event.set()

    def close(self) -> None:
        self.alive = False
        self.event.set()

    def _run(self) -> None:
        dxva2 = self._dxva2
        if dxva2 is None:
            self.on_fail()
            return
        try:
            while True:
                self.event.wait()
                self.event.clear()
                if not self.alive:
                    return
                value = self.value
                if value is None or value == self.written:
                    continue
                for _ in range(3):
                    with self._display_lock:
                        ok = dxva2.SetVCPFeature(
                            self.handle, self._vcp_code, value)
                    if ok:
                        self.written = value
                        self._gamma_restore()
                        break
                    self._sleep(0.02)
                else:
                    self.on_fail()
                    return
        finally:
            try:
                dxva2.DestroyPhysicalMonitor(self.handle)
            except Exception:
                pass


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
