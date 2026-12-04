"""Display/power/session watcher (phase 3)."""

from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes

WM_DISPLAYCHANGE = 0x007E
WM_POWERBROADCAST = 0x0218
WM_WTSSESSION_CHANGE = 0x02B1
WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
VK_D = 0x44
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012
PBT_POWERSETTINGCHANGE = 0x8013
WTS_CONSOLE_CONNECT = 0x1
WTS_SESSION_UNLOCK = 0x8
NOTIFY_FOR_THIS_SESSION = 0
DEVICE_NOTIFY_WINDOW_HANDLE = 0
DISPLAY_STATE_ON = 1


class GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]

    def __eq__(self, other):
        return bytes(self) == bytes(other)


GUID_CONSOLE_DISPLAY_STATE = GUID(
    0x6FE69556, 0x704A, 0x47A0,
    (ctypes.c_ubyte * 8)(0x8F, 0x24, 0xC2, 0x8D, 0x93, 0x6F, 0xDA, 0x47))


class POWERBROADCAST_SETTING(ctypes.Structure):
    _fields_ = [("PowerSetting", GUID), ("DataLength", ctypes.c_uint32),
                ("Data", ctypes.c_uint32)]


def watcher_action(msg, wparam):
    if msg == WM_DISPLAYCHANGE:
        return "display"
    if msg == WM_POWERBROADCAST:
        if wparam in (PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC):
            return "resume"
        if wparam == PBT_POWERSETTINGCHANGE:
            return "power"
    if msg == WM_WTSSESSION_CHANGE:
        if wparam in (WTS_SESSION_UNLOCK, WTS_CONSOLE_CONNECT):
            return "unlock"
    if msg == WM_HOTKEY:
        if wparam == 1:
            return "hotkey"
    return None


def woke_from_off(prev, state):
    return (state == DISPLAY_STATE_ON and prev is not None
            and prev != DISPLAY_STATE_ON)


class DisplayWatcher:
    def __init__(self, *, user32, wtsapi32, win32gui, win32api,
                 on_display_change, on_resume, on_unlock, on_hotkey,
                 monitors_dirty, logger=print):
        self._user32 = user32
        self._wtsapi32 = wtsapi32
        self._win32gui = win32gui
        self._win32api = win32api
        self._on_display_change = on_display_change
        self._on_resume = on_resume
        self._on_unlock = on_unlock
        self._on_hotkey = on_hotkey
        self._monitors_dirty = monitors_dirty
        self._logger = logger
        self.hwnd = None
        self.power_handle = None
        self.wts_notified = False
        self.hotkey_registered = False

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            display_state = {"last": None}

            def on_power_setting(lparam):
                if not lparam:
                    return
                pbs = ctypes.cast(
                    lparam, ctypes.POINTER(POWERBROADCAST_SETTING)).contents
                if pbs.PowerSetting != GUID_CONSOLE_DISPLAY_STATE:
                    return
                state = pbs.Data
                prev = display_state["last"]
                display_state["last"] = state
                if woke_from_off(prev, state):
                    self._on_resume()

            def wndproc(hwnd, msg, wparam, lparam):
                try:
                    action = watcher_action(msg, wparam)
                    if action == "display":
                        self._monitors_dirty.set()
                        self._on_display_change()
                    elif action == "resume":
                        self._on_resume()
                    elif action == "power":
                        on_power_setting(lparam)
                    elif action == "unlock":
                        self._on_unlock()
                    elif action == "hotkey":
                        self._on_hotkey()
                        return 0
                except Exception:
                    pass
                return self._win32gui.DefWindowProc(
                    hwnd, msg, wparam, lparam)

            wc = self._win32gui.WNDCLASS()
            wc.hInstance = self._win32api.GetModuleHandle(None)
            wc.lpszClassName = "EyedimWatcher"
            wc.lpfnWndProc = wndproc
            cls = self._win32gui.RegisterClass(wc)
            hwnd = self._win32gui.CreateWindow(
                cls, "EyedimWatcher", 0, 0, 0, 0, 0, 0, 0,
                wc.hInstance, None)
            self.hwnd = hwnd

            try:
                reg = self._user32.RegisterPowerSettingNotification
                reg.restype = ctypes.c_void_p
                reg.argtypes = [wintypes.HANDLE,
                                ctypes.POINTER(GUID), wintypes.DWORD]
                self.power_handle = reg(
                    hwnd, ctypes.byref(GUID_CONSOLE_DISPLAY_STATE),
                    DEVICE_NOTIFY_WINDOW_HANDLE)
            except Exception as exc:
                self._logger(f"Power setting notification error: {exc}")

            try:
                if self._wtsapi32 is not None:
                    self._wtsapi32.WTSRegisterSessionNotification.argtypes = [
                        wintypes.HWND, wintypes.DWORD]
                    self._wtsapi32.WTSRegisterSessionNotification.restype = \
                        wintypes.BOOL
                    self.wts_notified = bool(
                        self._wtsapi32.WTSRegisterSessionNotification(
                            wintypes.HWND(hwnd), NOTIFY_FOR_THIS_SESSION))
            except Exception as exc:
                self._logger(f"Session notification error: {exc}")

            try:
                user32 = self._user32
                user32.RegisterHotKey.argtypes = [
                    wintypes.HWND, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
                self.hotkey_registered = bool(user32.RegisterHotKey(
                    hwnd, 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_D))
            except Exception as exc:
                self._logger(f"Hotkey registration error: {exc}")

            self._win32gui.PumpMessages()
        except Exception as exc:
            self._logger(f"Display watcher error: {exc}")

    def stop(self):
        hwnd = self.hwnd
        if not hwnd:
            return
        if self.hotkey_registered:
            try:
                self._user32.UnregisterHotKey(wintypes.HWND(int(hwnd)), 1)
            except Exception:
                pass
            self.hotkey_registered = False
        if self.power_handle:
            try:
                self._user32.UnregisterPowerSettingNotification.argtypes = [
                    ctypes.c_void_p]
                self._user32.UnregisterPowerSettingNotification.restype = \
                    wintypes.BOOL
                self._user32.UnregisterPowerSettingNotification(
                    self.power_handle)
            except Exception:
                pass
            self.power_handle = None
        if self.wts_notified and self._wtsapi32 is not None:
            try:
                self._wtsapi32.WTSUnRegisterSessionNotification.argtypes = [
                    wintypes.HWND]
                self._wtsapi32.WTSUnRegisterSessionNotification.restype = \
                    wintypes.BOOL
                self._wtsapi32.WTSUnRegisterSessionNotification(
                    wintypes.HWND(int(hwnd)))
            except Exception:
                pass
            self.wts_notified = False
        try:
            self._user32.PostMessageW(
                wintypes.HWND(int(hwnd)), 0x0012, 0, 0)
        except Exception:
            pass
        self.hwnd = None
