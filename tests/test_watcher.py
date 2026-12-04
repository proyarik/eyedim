"""Tests for the display watcher (phase 3)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_watcher import (  # noqa: E402
    DISPLAY_STATE_ON,
    PBT_APMRESUMEAUTOMATIC,
    PBT_APMRESUMESUSPEND,
    PBT_POWERSETTINGCHANGE,
    WM_DISPLAYCHANGE,
    WM_HOTKEY,
    WM_POWERBROADCAST,
    WM_WTSSESSION_CHANGE,
    WTS_CONSOLE_CONNECT,
    WTS_SESSION_UNLOCK,
    DisplayWatcher,
    woke_from_off,
    watcher_action,
)


class Callable:
    def __init__(self, fn):
        self.fn = fn

    def __call__(self, *args, **kwargs):
        return self.fn(*args, **kwargs)


class FakeUser32:
    def __init__(self):
        self.calls = []
        self.UnregisterPowerSettingNotification = Callable(
            lambda handle: self.calls.append(("power", handle)))

    def UnregisterHotKey(self, hwnd, hotkey_id):
        self.calls.append(("hotkey", hwnd, hotkey_id))

    def PostMessageW(self, hwnd, msg, wparam, lparam):
        self.calls.append(("post", hwnd, msg))


class FakeWts:
    def __init__(self):
        self.calls = []
        self.WTSUnRegisterSessionNotification = Callable(
            lambda hwnd: self.calls.append(hwnd))


class TestWatcherActions(unittest.TestCase):
    def test_display(self):
        self.assertEqual(watcher_action(WM_DISPLAYCHANGE, 0), "display")

    def test_resume(self):
        self.assertEqual(
            watcher_action(WM_POWERBROADCAST, PBT_APMRESUMESUSPEND), "resume")
        self.assertEqual(
            watcher_action(WM_POWERBROADCAST, PBT_APMRESUMEAUTOMATIC),
            "resume")

    def test_power_setting(self):
        self.assertEqual(
            watcher_action(WM_POWERBROADCAST, PBT_POWERSETTINGCHANGE),
            "power")

    def test_unlock(self):
        self.assertEqual(
            watcher_action(WM_WTSSESSION_CHANGE, WTS_SESSION_UNLOCK), "unlock")
        self.assertEqual(
            watcher_action(WM_WTSSESSION_CHANGE, WTS_CONSOLE_CONNECT),
            "unlock")

    def test_hotkey_and_unknown(self):
        self.assertEqual(watcher_action(WM_HOTKEY, 1), "hotkey")
        self.assertIsNone(watcher_action(WM_HOTKEY, 2))
        self.assertIsNone(watcher_action(0, 0))

    def test_woke_from_off(self):
        self.assertTrue(woke_from_off(0, DISPLAY_STATE_ON))
        self.assertFalse(woke_from_off(DISPLAY_STATE_ON, DISPLAY_STATE_ON))
        self.assertFalse(woke_from_off(None, DISPLAY_STATE_ON))
        self.assertFalse(woke_from_off(0, 0))


class TestWatcherStop(unittest.TestCase):
    def test_stop_unregisters(self):
        user32 = FakeUser32()
        wts = FakeWts()
        watcher = DisplayWatcher(
            user32=user32,
            wtsapi32=wts,
            win32gui=None,
            win32api=None,
            on_display_change=lambda: None,
            on_resume=lambda: None,
            on_unlock=lambda: None,
            on_hotkey=lambda: None,
            monitors_dirty=None,
            logger=lambda msg: None,
        )
        watcher.hwnd = 42
        watcher.power_handle = 7
        watcher.hotkey_registered = True
        watcher.wts_notified = True
        watcher.stop()
        self.assertEqual(user32.calls[0][0], "hotkey")
        self.assertEqual(user32.calls[1][0], "power")
        self.assertEqual(wts.calls[0].value, 42)
        self.assertIsNone(watcher.hwnd)
        self.assertIsNone(watcher.power_handle)

    def test_stop_without_hwnd_is_noop(self):
        watcher = DisplayWatcher(
            user32=FakeUser32(),
            wtsapi32=None,
            win32gui=None,
            win32api=None,
            on_display_change=lambda: None,
            on_resume=lambda: None,
            on_unlock=lambda: None,
            on_hotkey=lambda: None,
            monitors_dirty=None,
            logger=lambda msg: None,
        )
        watcher.stop()
        self.assertIsNone(watcher.hwnd)


if __name__ == "__main__":
    unittest.main()
