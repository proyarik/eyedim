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
    Win32GammaApi,
    init_dxva2,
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
        self.assertEqual(len(dxva2.DestroyPhysicalMonitor.argtypes), 1)
        self.assertEqual(VCP_BRIGHTNESS, 0x10)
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


if __name__ == "__main__":
    unittest.main()
