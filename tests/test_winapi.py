"""Tests for the Win32 gamma adapter (phase 3)."""

import os
import sys
import unittest
from ctypes import wintypes

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_core import build_gamma_ramp  # noqa: E402
from eyedim_winapi import (  # noqa: E402
    PHYSICAL_MONITOR,
    VCP_BRIGHTNESS,
    VCP_INPUT_SOURCE,
    Win32GammaApi,
    dim_root_hwnd,
    init_dxva2,
    make_click_through,
    open_physical_monitor,
    sample_cursor_rgb,
)


class FakeWin32Gui:
    def __init__(self, results):
        self.results = list(results)
        self.calls = []
        self.deleted = []

    def CreateDC(self, *args):
        self.calls.append(args)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    def DeleteDC(self, hdc):
        self.deleted.append(hdc)


class FakeGdi32:
    def __init__(self, result=1, error=None):
        self.result = result
        self.error = error
        self.ramps = []

    def SetDeviceGammaRamp(self, hdc, ramp):
        if self.error is not None:
            raise self.error
        self.ramps.append((hdc, ramp))
        return self.result


class TestWin32GammaApi(unittest.TestCase):
    def test_primary_create_dc(self):
        gui = FakeWin32Gui([7])
        gdi = FakeGdi32()
        api = Win32GammaApi(gui, gdi)
        self.assertEqual(api.create_dc("DEV"), 7)
        self.assertEqual(gui.calls, [("DISPLAY", "DEV", None)])
        api.set_ramp(7, build_gamma_ramp(10, 20))
        self.assertEqual(gdi.ramps[0][0], 7)
        self.assertEqual(len(gdi.ramps[0][1]), 768)
        api.delete_dc(7)
        self.assertEqual(gui.deleted, [7])

    def test_legacy_fallback(self):
        gui = FakeWin32Gui([None, 9])
        api = Win32GammaApi(gui, FakeGdi32())
        self.assertEqual(api.create_dc("DEV"), 9)
        self.assertEqual(gui.calls, [("DISPLAY", "DEV", None),
                                     ("DEV", "DEV", None)])

    def test_fallback_after_exception(self):
        gui = FakeWin32Gui([RuntimeError("nope"), 11])
        api = Win32GammaApi(gui, FakeGdi32())
        self.assertEqual(api.create_dc("DEV"), 11)

    def test_both_create_forms_fail(self):
        gui = FakeWin32Gui([None, None])
        api = Win32GammaApi(gui, FakeGdi32())
        self.assertIsNone(api.create_dc("DEV"))

    def test_set_ramp_bool(self):
        api = Win32GammaApi(FakeWin32Gui([]), FakeGdi32(result=0))
        self.assertFalse(api.set_ramp(1, build_gamma_ramp(50, 50)))


class FakeFunction:
    def __init__(self):
        self.argtypes = None
        self.restype = None


class FakeDxva2:
    def __init__(self):
        self.GetNumberOfPhysicalMonitorsFromHMONITOR = FakeFunction()
        self.GetPhysicalMonitorsFromHMONITOR = FakeFunction()
        self.SetVCPFeature = FakeFunction()
        self.GetVCPFeatureAndVCPFeatureReply = FakeFunction()
        self.DestroyPhysicalMonitor = FakeFunction()


class TestDxva2Init(unittest.TestCase):
    def test_sets_prototypes(self):
        dxva2 = FakeDxva2()
        init_dxva2(dxva2)
        self.assertIsNotNone(
            dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes)
        self.assertIsNotNone(dxva2.GetPhysicalMonitorsFromHMONITOR.argtypes)
        self.assertEqual(len(dxva2.SetVCPFeature.argtypes), 3)
        self.assertIs(dxva2.SetVCPFeature.restype, wintypes.BOOL)
        self.assertEqual(
            len(dxva2.GetVCPFeatureAndVCPFeatureReply.argtypes), 5)
        self.assertIs(dxva2.GetVCPFeatureAndVCPFeatureReply.restype,
                      wintypes.BOOL)
        self.assertEqual(len(dxva2.DestroyPhysicalMonitor.argtypes), 1)
        self.assertEqual(VCP_BRIGHTNESS, 0x10)
        self.assertEqual(VCP_INPUT_SOURCE, 0x60)
        self.assertEqual(PHYSICAL_MONITOR._fields_[0][0], "handle")

    def test_none_is_noop(self):
        init_dxva2(None)

    def test_failure_is_logged(self):
        class Broken:
            @property
            def GetNumberOfPhysicalMonitorsFromHMONITOR(self):
                raise RuntimeError("no dxva2")

        logged = []
        init_dxva2(Broken(), logged.append)
        self.assertTrue(logged)


class FakePhysicalDxva2:
    def __init__(self, count=1, count_ok=True, get_ok=True):
        self.count = count
        self.count_ok = count_ok
        self.get_ok = get_ok

    def GetNumberOfPhysicalMonitorsFromHMONITOR(self, hmon, ref):
        if not self.count_ok:
            return 0
        ref._obj.value = self.count
        return 1

    def GetPhysicalMonitorsFromHMONITOR(self, hmon, count, arr):
        if not self.get_ok:
            return 0
        arr[0].handle = 7
        return 1


class TestOpenPhysicalMonitor(unittest.TestCase):
    def test_returns_handle(self):
        self.assertEqual(open_physical_monitor(FakePhysicalDxva2(), 123), 7)

    def test_zero_physical_monitors(self):
        self.assertIsNone(open_physical_monitor(FakePhysicalDxva2(count=0), 1))

    def test_multiple_physical_monitors_rejected(self):
        self.assertIsNone(open_physical_monitor(FakePhysicalDxva2(count=2), 1))

    def test_count_failure(self):
        self.assertIsNone(
            open_physical_monitor(FakePhysicalDxva2(count_ok=False), 1))

    def test_open_failure(self):
        self.assertIsNone(
            open_physical_monitor(FakePhysicalDxva2(get_ok=False), 1))

    def test_missing_dxva2_or_hmon(self):
        self.assertIsNone(open_physical_monitor(None, 1))
        self.assertIsNone(open_physical_monitor(FakePhysicalDxva2(), 0))


class FakeWindow:
    def __init__(self, value=5):
        self.value = value

    def winfo_id(self):
        return self.value


class FakeAncestor:
    def __init__(self, root):
        self.root = root

    def __call__(self, child, flag):
        return self.root


class FakeUser32:
    def __init__(self, root=77):
        self.root = root
        self.GetAncestor = FakeAncestor(root)
        self.positions = []

    def SetWindowPos(self, hwnd, top, x, y, cx, cy, flags):
        self.positions.append((hwnd, top, x, y, cx, cy, flags))


class TestDimWindowHelpers(unittest.TestCase):
    def test_root_hwnd_returns_root(self):
        self.assertEqual(dim_root_hwnd(FakeWindow(), FakeUser32(77)), 77)

    def test_root_hwnd_falls_back_to_child(self):
        self.assertEqual(dim_root_hwnd(FakeWindow(5), FakeUser32(0)), 5)

    def test_root_hwnd_error_returns_none(self):
        class Broken:
            def winfo_id(self):
                raise RuntimeError("no tk")

        self.assertIsNone(dim_root_hwnd(Broken(), FakeUser32()))

    def test_make_click_through_sets_ex_style(self):
        user32 = FakeUser32()
        calls = {}
        result = {}

        def get_long(hwnd, index):
            calls["get"] = (hwnd, index)
            return 0x1

        def set_long(hwnd, index, value):
            calls["set"] = (hwnd, index, value)

        make_click_through(9, user32, get_long, set_long, hwnd_top=1)
        self.assertEqual(calls["get"][1], -20)
        self.assertTrue(calls["set"][2] & 0x00080000)
        self.assertTrue(calls["set"][2] & 0x00000020)
        self.assertEqual(user32.positions[0][1], 1)

    def test_make_click_through_none_hwnd_is_noop(self):
        user32 = FakeUser32()
        make_click_through(0, user32)
        self.assertEqual(user32.positions, [])


class FakeUser32Sample:
    def __init__(self, cursor_ok=True, hdc=123):
        self.cursor_ok = cursor_ok
        self.hdc = hdc
        self.released = []

    def GetCursorPos(self, _ref):
        return self.cursor_ok

    def GetDC(self, _hwnd):
        return self.hdc

    def ReleaseDC(self, hwnd, hdc):
        self.released.append((hwnd, hdc))
        return 1


class FakeGdi32Sample:
    def __init__(self, pixel=0x00112233):
        self.pixel = pixel
        self.args = []

    def GetPixel(self, hdc, x, y):
        self.args.append((hdc, x, y))
        return self.pixel


class TestSampleCursorRgb(unittest.TestCase):
    def test_none_apis(self):
        self.assertIsNone(sample_cursor_rgb(None, None))

    def test_cursor_failure(self):
        self.assertIsNone(sample_cursor_rgb(
            FakeUser32Sample(cursor_ok=False), FakeGdi32Sample()))

    def test_no_dc(self):
        self.assertIsNone(sample_cursor_rgb(
            FakeUser32Sample(hdc=0), FakeGdi32Sample()))

    def test_pixel_failure(self):
        self.assertIsNone(sample_cursor_rgb(
            FakeUser32Sample(), FakeGdi32Sample(0xFFFFFFFF)))

    def test_rgb_and_release(self):
        user32 = FakeUser32Sample()
        gdi32 = FakeGdi32Sample(0x00112233)
        self.assertEqual(sample_cursor_rgb(user32, gdi32), (0x33, 0x22, 0x11))
        self.assertEqual(user32.released, [(None, 123)])
        self.assertEqual(gdi32.args, [(123, 0, 0)])


if __name__ == "__main__":
    unittest.main()
