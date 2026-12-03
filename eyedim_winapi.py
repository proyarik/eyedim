"""Win32 gamma adapters (phase 3).

Kept free of Tk and app state; ``win32gui``/``gdi32`` are injected so the
CreateDC fallback and ramp submission can be tested with fakes.
"""

from __future__ import annotations

import ctypes


class Win32GammaApi:
    def __init__(self, win32gui, gdi32):
        self._win32gui = win32gui
        self._gdi32 = gdi32

    def create_dc(self, device):
        hdc = None
        try:
            hdc = self._win32gui.CreateDC("DISPLAY", device, None)
        except Exception:
            hdc = None
        if not hdc:
            # Compatibility fallback for systems/drivers where only the
            # legacy call form returns a usable display DC.
            try:
                hdc = self._win32gui.CreateDC(device, device, None)
            except Exception:
                hdc = None
        return hdc

    def set_ramp(self, hdc, ramp_bytes):
        ramp = (ctypes.c_ushort * 768).from_buffer_copy(ramp_bytes)
        return bool(self._gdi32.SetDeviceGammaRamp(int(hdc), ramp))

    def delete_dc(self, hdc):
        self._win32gui.DeleteDC(hdc)
