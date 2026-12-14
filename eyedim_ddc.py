"""Monitor input-source control over DDC/CI (VCP 0x60).

Pure tables and orchestration plus a thin DXVA2 adapter; no Tk and no app
state.  ``switch_input`` writes the new input once and then verifies it by
reading the value back after the monitor has had time to re-sync.

Hardware notes (measured on iiyama ProLite XUB2492HSU / PL2492H):

- the monitor reports DisplayPort as 0x0F and HDMI as the non-standard
  0x04 (MCCS would use 0x11), and advertises VGA as 0x01;
- its capabilities string (``vcp(60(01 03 04))``) omits DisplayPort, so the
  model/vendor table decides which inputs are offered;
- ``SetVCPFeature`` returns TRUE even when the monitor is re-syncing, so a
  write is only trusted after a successful read-back;
- writing the input again while the monitor settles resets the DDC link and
  delays the read-back by many seconds, hence exactly one write per switch;
- a monitor that keeps its link and DDC responder alive on the inactive input
  (the iiyama above does) reports the new code even when that input has no
  signal, so "the screen is dark" is not observable from the PC: only an
  unconfirmed switch can be detected and rolled back.
"""

from __future__ import annotations

import ctypes
import re
import time
from contextlib import nullcontext
from ctypes import wintypes
from dataclasses import dataclass
from typing import Any, Protocol

from eyedim_core import valid_input_code
from eyedim_winapi import VCP_INPUT_SOURCE, open_physical_monitor

INPUT_VGA = 0x01
INPUT_DVI = 0x03
INPUT_HDMI = 0x04
INPUT_DP = 0x0F
INPUT_DP2 = 0x10
INPUT_HDMI1 = 0x11
INPUT_HDMI2 = 0x12
INPUT_USB_C = 0x13

MODEL_INPUTS = {
    "IVM612F": (
        (INPUT_VGA, "VGA"),
        (INPUT_HDMI, "HDMI"),
        (INPUT_DP, "DisplayPort"),
    ),
}
VENDOR_INPUTS = {
    "IVM": (
        (INPUT_VGA, "VGA"),
        (INPUT_DVI, "DVI"),
        (INPUT_HDMI, "HDMI"),
        (INPUT_DP, "DisplayPort"),
    ),
}
MCCS_INPUTS = (
    (INPUT_VGA, "VGA"),
    (INPUT_DVI, "DVI"),
    (INPUT_HDMI1, "HDMI"),
    (INPUT_DP, "DisplayPort"),
    (INPUT_DP2, "DisplayPort 2"),
    (INPUT_HDMI2, "HDMI 2"),
    (INPUT_USB_C, "USB-C"),
)
_SHORT_LABELS = {
    "VGA": "VGA",
    "DVI": "DVI",
    "HDMI": "HDMI",
    "DisplayPort": "DP",
    "DisplayPort 2": "DP2",
    "HDMI 2": "HDMI2",
    "USB-C": "USB",
}
_MODEL_RE = re.compile(
    r"(?:DISPLAY|MONITOR)#([A-Za-z]{3}[A-Za-z0-9]{4})#", re.IGNORECASE)


@dataclass(frozen=True)
class InputOption:
    code: int
    label: str


@dataclass(frozen=True)
class SwitchResult:
    # confirmed | other | no-reply | write-failed | rolled-back |
    # rollback-failed
    status: str
    code: int
    observed: int | None = None
    previous: int | None = None
    elapsed: float = 0.0


def model_id(iface: str) -> str | None:
    """Return the PnP model id from a monitor interface path.

    An interface id such as ``DISPLAY#IVM612F#5&73ad490&0&UID24835#...``
    describes the model ``IVM612F``.
    """
    if not isinstance(iface, str):
        return None
    match = _MODEL_RE.search(iface)
    return match.group(1).upper() if match else None


def input_options(iface: str,
                  current: int | None) -> tuple[InputOption, ...]:
    """Inputs to offer for one monitor, aligned with the active code.

    Precedence: exact model table, vendor table, generic MCCS list.  The
    active code is always included so a monitor with an unexpected code can
    still show (and keep) its current input.
    """
    model = model_id(iface)
    table = None
    if model is not None:
        table = MODEL_INPUTS.get(model) or VENDOR_INPUTS.get(model[:3])
    if table is None:
        table = MCCS_INPUTS
    options = [InputOption(code, label) for code, label in table]
    code = valid_input_code(current)
    if code is not None and not any(option.code == code for option in options):
        options.append(InputOption(code, f"0x{code:02X}"))
    return tuple(options)


def label_for(code: int | None, iface: str = "") -> str | None:
    code = valid_input_code(code)
    if code is None:
        return None
    for option in input_options(iface, code):
        if option.code == code:
            return option.label
    return None


def short_label(code: int | None, iface: str = "") -> str:
    """Compact port badge text: ``DP``/``HDMI``/``VGA``/``0x4F``/``?``."""
    code = valid_input_code(code)
    if code is None:
        return "?"
    label = label_for(code, iface)
    if label is None:
        return f"0x{code:02X}"
    return _SHORT_LABELS.get(label, label if len(label) <= 5
                             else f"0x{code:02X}")


class InputApi(Protocol):
    def read_input(self, hmon) -> int | None: ...

    def write_input(self, hmon, code) -> bool: ...


class Win32InputApi:
    """DXVA2 implementation; opens and closes a physical monitor per call."""

    def __init__(self, dxva2: Any):
        self._dxva2 = dxva2

    def read_input(self, hmon) -> int | None:
        dxva2 = self._dxva2
        if dxva2 is None:
            return None
        handle = open_physical_monitor(dxva2, hmon)
        if not handle:
            return None
        try:
            code_type = ctypes.c_uint(0)
            current = wintypes.DWORD(0)
            maximum = wintypes.DWORD(0)
            ok = dxva2.GetVCPFeatureAndVCPFeatureReply(
                handle, VCP_INPUT_SOURCE, code_type, current, maximum)
            return int(current.value) if ok else None
        except Exception:
            return None
        finally:
            _destroy(dxva2, handle)

    def write_input(self, hmon, code) -> bool:
        code = valid_input_code(code)
        dxva2 = self._dxva2
        if dxva2 is None or code is None:
            return False
        handle = open_physical_monitor(dxva2, hmon)
        if not handle:
            return False
        try:
            return bool(dxva2.SetVCPFeature(handle, VCP_INPUT_SOURCE, code))
        except Exception:
            return False
        finally:
            _destroy(dxva2, handle)


def _destroy(dxva2: Any, handle) -> None:
    try:
        dxva2.DestroyPhysicalMonitor(handle)
    except Exception:
        pass


def switch_input(api: InputApi, hmon, code: int, *,
                 previous: int | None = None,
                 settle: float = 2.0, timeout: float = 5.0,
                 poll_delay: float = 0.5,
                 rollback_settle: float | None = None,
                 rollback_timeout: float = 5.0,
                 rollback_delay: float = 0.5,
                 sleep=time.sleep,
                 clock=time.monotonic,
                 lock=None,
                 signal_ok=None) -> SwitchResult:
    """Switch one monitor's input and confirm it by reading the value back.

    The monitor has ``timeout`` seconds (including the initial ``settle``) to
    report the new code.  If it never does, or if the optional ``signal_ok``
    check fails right after confirmation, the previous input is written back
    and verified, so a monitor that ignores the command (or drops its link)
    does not stay stuck on an unusable port.

    ``lock`` (the app's display I/O lock) is held around each DDC call, never
    while sleeping, so brightness writes are not blocked during the settle.
    """
    code = valid_input_code(code)
    previous = valid_input_code(previous)
    started = clock()
    if code is None:
        return SwitchResult("write-failed", -1, previous=previous)
    guard = lock if lock is not None else nullcontext()

    def elapsed() -> float:
        return clock() - started

    def read() -> int | None:
        try:
            with guard:
                return valid_input_code(api.read_input(hmon))
        except Exception:
            return None

    def write(target: int) -> bool:
        try:
            with guard:
                return bool(api.write_input(hmon, target))
        except Exception:
            return False

    def wait_for(deadline: float, delay: float) -> int | None:
        """Poll until a value is reported or the deadline passes."""
        observed = None
        while True:
            observed = read()
            if observed is not None:
                return observed
            if clock() >= deadline:
                return None
            sleep(delay)

    if not write(code):
        return SwitchResult("write-failed", code, previous=previous,
                            elapsed=elapsed())

    deadline = started + max(0.0, timeout)
    sleep(settle)
    observed = None
    signal_lost = False
    while True:
        raw = read()
        if raw is not None:
            observed = raw
            if observed == code:
                if signal_ok is None or _safe_signal_ok(signal_ok):
                    return SwitchResult("confirmed", code, observed, previous,
                                        elapsed())
                signal_lost = True
                break
        if clock() >= deadline:
            break
        sleep(poll_delay)

    if previous is None or previous == code:
        # Nothing safe to write back to; report the failure honestly.
        status = "no-reply" if (observed is None or signal_lost) else "other"
        return SwitchResult(status, code, observed, previous, elapsed())
    if observed == previous and not signal_lost:
        return SwitchResult("other", code, observed, previous, elapsed())

    if not write(previous):
        return SwitchResult("rollback-failed", code, observed, previous,
                            elapsed())
    sleep(settle if rollback_settle is None else rollback_settle)
    restored = wait_for(clock() + max(0.0, rollback_timeout), rollback_delay)
    if restored == previous:
        return SwitchResult("rolled-back", code, restored, previous,
                            elapsed())
    return SwitchResult("rollback-failed", code, restored, previous,
                        elapsed())


def _safe_signal_ok(signal_ok) -> bool:
    try:
        return bool(signal_ok())
    except Exception:
        return True
