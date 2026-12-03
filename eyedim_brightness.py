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


class BrightnessWorker:
    """Brightness spring + DDC/VCP worker loop, with injected side effects."""

    def __init__(self, *,
                 snapshot: Callable[[], tuple[dict[str, int],
                                              dict[str, Any]]],
                 write_sbc: Callable[[int, int], None],
                 open_writers: Callable[[Callable[[], None]], Any],
                 close_writers: Callable[[Any], None],
                 gamma_restore: Callable[[], None],
                 mark_applied: Callable[[str, int], None],
                 stop_event: Any,
                 dirty_event: Any,
                 sbc_index: Callable[[Mapping[str, Any]], int | None],
                 spring_ddc: float = 3.5,
                 spring_fast: float = 7.0,
                 frame: float = 1.0 / 40,
                 max_retries: int = 3,
                 vcp_max_failures: int = 2):
        self._snapshot = snapshot
        self._write_sbc = write_sbc
        self._open_writers = open_writers
        self._close_writers = close_writers
        self._gamma_restore = gamma_restore
        self._mark_applied = mark_applied
        self._stop = stop_event
        self._dirty = dirty_event
        self._sbc_index = sbc_index
        self._spring_ddc = spring_ddc
        self._spring_fast = spring_fast
        self._frame = frame
        self._max_retries = max_retries
        self.vcp_max_failures = vcp_max_failures
        self.vcp_failures = 0
        self.force = True
        self.thread: threading.Thread | None = None
        self._fail_streak = 0
        self._pos: dict[str, float] = {}
        self._vel: dict[str, float] = {}
        self._last: dict[str, int] = {}
        self._last_time = 0.0
        self._writers = None
        self._vcp_broken = threading.Event()

    def start(self):
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()
        return self.thread

    def request(self, force: bool = False) -> None:
        if force:
            self.force = True
        self._dirty.set()

    def wake(self) -> None:
        self._dirty.set()

    def _on_vcp_fail(self) -> None:
        self._vcp_broken.set()
        self._dirty.set()

    def _schedule_retry(self) -> None:
        if self._stop.is_set():
            return
        if self._fail_streak < self._max_retries:
            self._fail_streak += 1
            timer = threading.Timer(
                0.6 * self._fail_streak,
                lambda: self.request(force=True))
            timer.daemon = True
            timer.start()

    def _apply_hard(self) -> bool:
        self._close_writers(self._writers)
        self._writers = None
        targets, monitors = self._snapshot()
        for key, value in targets.items():
            if self._stop.is_set():
                return False
            monitor = monitors.get(key)
            if monitor is None:
                continue
            idx = self._sbc_index(monitor)
            if idx is None:
                continue
            try:
                self._write_sbc(idx, int(value))
            except Exception:
                self._schedule_retry()
                return False
            self._last[key] = int(value)
            self._pos[key] = float(value)
            self._vel[key] = 0.0
            self._mark_applied(key, int(value))
        self._fail_streak = 0
        self._last_time = time.monotonic()
        self._gamma_restore()
        self._writers = self._open_writers(self._on_vcp_fail)
        return True

    def run(self) -> None:
        try:
            while not self._stop.is_set():
                if self.force:
                    self.force = False
                    if not self._apply_hard():
                        self._stop.wait(0.5)
                        continue
                if self._vcp_broken.is_set():
                    self._vcp_broken.clear()
                    self.vcp_failures += 1
                    self._close_writers(self._writers)
                    self._writers = None
                    self.force = True
                    continue

                targets, monitors = self._snapshot()
                active = [
                    key for key, value in targets.items()
                    if key not in self._last
                    or abs(self._pos.get(key, -1.0) - value) > 0.001
                ]
                if not self._writers and not active:
                    self._dirty.wait(0.25)
                    self._dirty.clear()
                    continue

                now = time.monotonic()
                dt = (max(1e-3, min(0.05, now - self._last_time))
                      if self._last_time else self._frame)
                self._last_time = now
                w = (self._spring_ddc if self._writers
                     else self._spring_fast)
                broken = False
                for key in list(targets):
                    if self._stop.is_set():
                        break
                    target_val = float(targets[key])
                    p = self._pos.get(
                        key, float(self._last.get(key, target_val)))
                    v = self._vel.get(key, 0.0)
                    value, p, v = advance_brightness(
                        p, v, target_val, dt, w)
                    self._pos[key], self._vel[key] = p, v
                    if value == self._last.get(key):
                        continue
                    monitor = monitors.get(key)
                    if self._writers and key in self._writers:
                        self._writers[key].post(value)
                        self._last[key] = value
                        self._mark_applied(key, value)
                    elif monitor:
                        idx = self._sbc_index(monitor)
                        if idx is None:
                            self._last[key] = value
                            continue
                        try:
                            self._write_sbc(idx, value)
                            self._last[key] = value
                            self._mark_applied(key, value)
                            self._fail_streak = 0
                            self._gamma_restore()
                        except Exception:
                            self._schedule_retry()
                            broken = True
                            break
                if broken:
                    self.force = True
                    self._stop.wait(0.3)
                    continue

                spent = time.monotonic() - now
                if self._stop.wait(max(0.0, self._frame - spent)):
                    break
        finally:
            self._close_writers(self._writers)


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
