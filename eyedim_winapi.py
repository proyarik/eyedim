"""Win32 gamma adapters (phase 3).

Kept free of Tk and app state; ``win32gui``/``gdi32`` are injected so the
CreateDC fallback and ramp submission can be tested with fakes.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

VCP_BRIGHTNESS = 0x10
VCP_INPUT_SOURCE = 0x60


class PHYSICAL_MONITOR(ctypes.Structure):
    _fields_ = [("handle", wintypes.HANDLE),
                ("description", wintypes.WCHAR * 128)]


def init_dxva2(dxva2, logger=None) -> None:
    """Define 64-bit safe DXVA2 prototypes once, before any DDC/CI use."""
    if dxva2 is None:
        return
    try:
        dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [
            wintypes.HMONITOR, ctypes.POINTER(wintypes.DWORD)]
        dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.restype = wintypes.BOOL
        dxva2.GetPhysicalMonitorsFromHMONITOR.argtypes = [
            wintypes.HMONITOR, wintypes.DWORD,
            ctypes.POINTER(PHYSICAL_MONITOR)]
        dxva2.GetPhysicalMonitorsFromHMONITOR.restype = wintypes.BOOL
        dxva2.SetVCPFeature.argtypes = [
            wintypes.HANDLE, wintypes.BYTE, wintypes.DWORD]
        dxva2.SetVCPFeature.restype = wintypes.BOOL
        dxva2.GetVCPFeatureAndVCPFeatureReply.argtypes = [
            wintypes.HANDLE, wintypes.BYTE, ctypes.POINTER(ctypes.c_uint),
            ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD)]
        dxva2.GetVCPFeatureAndVCPFeatureReply.restype = wintypes.BOOL
        dxva2.DestroyPhysicalMonitor.argtypes = [wintypes.HANDLE]
        dxva2.DestroyPhysicalMonitor.restype = wintypes.BOOL
    except Exception as exc:
        if logger is not None:
            logger(f"dxva2 prototypes failed: {exc!r}")


def open_physical_monitor(dxva2, hmon):
    """Open the single physical monitor behind an HMONITOR.

    Returns the DXVA2 handle (owned by the caller, must be passed to
    ``DestroyPhysicalMonitor``) or ``None`` when the display has no
    controllable physical monitor.
    """
    if dxva2 is None or not hmon:
        return None
    try:
        count = wintypes.DWORD(0)
        if not dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(
                wintypes.HMONITOR(hmon), ctypes.byref(count)):
            return None
        if count.value != 1:
            return None
        monitors = (PHYSICAL_MONITOR * 1)()
        if not dxva2.GetPhysicalMonitorsFromHMONITOR(
                wintypes.HMONITOR(hmon), 1, monitors):
            return None
        return monitors[0].handle
    except Exception:
        return None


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


def sample_cursor_rgb(user32, gdi32):
    """Return the RGB color under the cursor, or None."""
    if user32 is None or gdi32 is None:
        return None
    pt = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(pt)):
        return None
    hdc = user32.GetDC(None)
    if not hdc:
        return None
    try:
        colorref = gdi32.GetPixel(hdc, pt.x, pt.y)
        if colorref == 0xFFFFFFFF:
            return None
        return (colorref & 0xFF, (colorref >> 8) & 0xFF,
                (colorref >> 16) & 0xFF)
    finally:
        user32.ReleaseDC(None, hdc)


def dim_root_hwnd(window, user32):
    try:
        child = window.winfo_id()
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
        root = user32.GetAncestor(child, 2)  # GA_ROOT
        return root or child
    except Exception:
        return None


def make_click_through(hwnd, user32, get_long=None, set_long=None,
                       hwnd_top=0):
    if not hwnd:
        return
    try:
        gwl_exstyle = -20
        ws_ex_layered = 0x00080000
        ws_ex_transparent = 0x00000020
        ws_ex_toolwindow = 0x00000080
        ws_ex_noactivate = 0x08000000
        hwnd_value = wintypes.HWND(int(hwnd))
        get_long = get_long or user32.GetWindowLongW
        set_long = set_long or user32.SetWindowLongW
        ex = get_long(hwnd_value, gwl_exstyle)
        set_long(
            hwnd_value, gwl_exstyle,
            ex | ws_ex_layered | ws_ex_transparent |
            ws_ex_toolwindow | ws_ex_noactivate)
        user32.SetWindowPos(
            hwnd_value, hwnd_top, 0, 0, 0, 0,
            0x0002 | 0x0001 | 0x0004 | 0x0020 | 0x0010)
    except Exception:
        pass
