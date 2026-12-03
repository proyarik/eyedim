"""Gamma hardware application (phase 3).

The Win32 details live behind ``GammaApi`` so the mapping/skip/error logic is
unit-testable without touching a real display.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping, Sequence

from eyedim_core import build_gamma_ramp


class GammaApi:
    def create_dc(self, device: str) -> int | None:
        raise NotImplementedError

    def set_ramp(self, hdc: int, ramp_bytes: bytes) -> bool:
        raise NotImplementedError

    def delete_dc(self, hdc: int) -> None:
        raise NotImplementedError


def apply_gamma_pairs(monitors: Sequence[Mapping[str, Any]],
                      values: Mapping[str, tuple[int, int]],
                      api: GammaApi,
                      logger: Callable[[str, str], None] | None = None) -> None:
    """Apply ``values[key] = (night_light, contrast)`` to matching monitors."""
    for monitor in monitors:
        key = str(monitor.get("key") or "")
        pair = values.get(key)
        if pair is None:
            continue
        hdc = None
        try:
            hdc = api.create_dc(str(monitor.get("device") or ""))
            if not hdc:
                if logger is not None:
                    logger(key, "CreateDC returned NULL")
                continue
            ramp_bytes = build_gamma_ramp(
                int(round(pair[0])), int(round(pair[1])))
            if not api.set_ramp(hdc, ramp_bytes):
                if logger is not None:
                    logger(key, "SetDeviceGammaRamp failed")
        except Exception as exc:
            if logger is not None:
                logger(key, f"gamma error: {exc}")
        finally:
            if hdc:
                try:
                    api.delete_dc(hdc)
                except Exception:
                    pass
