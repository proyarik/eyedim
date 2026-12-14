"""Tests for DDC/CI input-source control (VCP 0x60)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_ddc import (  # noqa: E402
    INPUT_DP,
    INPUT_HDMI,
    INPUT_VGA,
    InputOption,
    Win32InputApi,
    input_options,
    label_for,
    model_id,
    short_label,
    switch_input,
)

IFACE = ("\\\\?\\DISPLAY#IVM612F#5&73ad490&0&UID24835#"
         "{e6f07b5f-ee97-4a90-b076-33f57bf4eaa7}")
OTHER_IFACE = "\\\\?\\DISPLAY#DELA0B1#5&1&0&UID1#{guid}"


class TestModelId(unittest.TestCase):
    def test_parses_display_path(self):
        self.assertEqual(model_id(IFACE), "IVM612F")

    def test_parses_monitor_prefix(self):
        self.assertEqual(model_id("MONITOR#DELA0B1#x"), "DELA0B1")

    def test_uppercases(self):
        self.assertEqual(model_id("display#ivm612f#x"), "IVM612F")

    def test_rejects_junk(self):
        for value in ("", "\\\\.\\DISPLAY1", "DISPLAY#IVM#x", None, 5):
            self.assertIsNone(model_id(value), value)


class TestInputOptions(unittest.TestCase):
    def test_model_table_for_iiyama(self):
        self.assertEqual(
            [opt.code for opt in input_options(IFACE, INPUT_DP)],
            [INPUT_VGA, INPUT_HDMI, INPUT_DP])

    def test_vendor_table_when_model_unknown(self):
        options = input_options("DISPLAY#IVM9999#x", None)
        self.assertEqual([opt.code for opt in options],
                         [0x01, 0x03, 0x04, 0x0F])

    def test_mccs_for_unknown_vendor(self):
        options = input_options(OTHER_IFACE, None)
        self.assertEqual(len(options), 7)
        self.assertEqual(options[0], InputOption(INPUT_VGA, "VGA"))

    def test_current_code_appended_once(self):
        options = input_options(IFACE, 0x4F)
        self.assertEqual(options[-1], InputOption(0x4F, "0x4F"))
        self.assertEqual([opt.code for opt in options].count(0x4F), 1)

    def test_known_current_code_not_duplicated(self):
        options = input_options(IFACE, INPUT_HDMI)
        self.assertEqual([opt.code for opt in options],
                         [INPUT_VGA, INPUT_HDMI, INPUT_DP])

    def test_invalid_current_ignored(self):
        for value in (True, "4", 300, None):
            self.assertEqual(len(input_options(IFACE, value)), 3, value)

    def test_labels(self):
        self.assertEqual(label_for(INPUT_DP, IFACE), "DisplayPort")
        self.assertEqual(label_for(0x4F, IFACE), "0x4F")
        self.assertIsNone(label_for(None, IFACE))


class TestShortLabel(unittest.TestCase):
    def test_known(self):
        self.assertEqual(short_label(INPUT_DP, IFACE), "DP")
        self.assertEqual(short_label(INPUT_HDMI, IFACE), "HDMI")
        self.assertEqual(short_label(INPUT_VGA, IFACE), "VGA")
        self.assertEqual(short_label(0x11, OTHER_IFACE), "HDMI")

    def test_unknown_and_missing(self):
        self.assertEqual(short_label(0x4F, IFACE), "0x4F")
        self.assertEqual(short_label(None, IFACE), "?")
        self.assertEqual(short_label("x", IFACE), "?")


class FakeInputApi:
    def __init__(self, reads=None, write=True, write_error=None,
                 read_error=None):
        self.reads = list(reads or [])
        self.write_result = write
        self.write_error = write_error
        self.read_error = read_error
        self.writes = []
        self.read_count = 0

    def write_input(self, hmon, code):
        self.writes.append((hmon, code))
        if self.write_error is not None:
            raise self.write_error
        return self.write_result

    def read_input(self, hmon):
        self.read_count += 1
        if self.read_error is not None:
            raise self.read_error
        if self.reads:
            return self.reads.pop(0)
        return None


class FakeLock:
    def __init__(self):
        self.entered = 0
        self.exited = 0

    def __enter__(self):
        self.entered += 1
        return self

    def __exit__(self, *exc):
        self.exited += 1
        return False


class FakeClock:
    def __init__(self, start=1000.0):
        self.value = start
        self.sleeps = []

    def now(self):
        return self.value

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.value += max(0.0, seconds)


class TestSwitchInput(unittest.TestCase):
    def _switch(self, api, code=INPUT_DP, previous=None, **kwargs):
        self.lock = FakeLock()
        self.clock = FakeClock()
        options = dict(settle=0.0, timeout=1.0, poll_delay=0.5,
                       rollback_settle=0.0, rollback_timeout=1.0,
                       rollback_delay=0.5)
        options.update(kwargs)
        return switch_input(api, 5, code, previous=previous,
                            sleep=self.clock.sleep, clock=self.clock.now,
                            lock=self.lock, **options)

    def test_confirmed(self):
        api = FakeInputApi(reads=[INPUT_DP])
        result = self._switch(api)
        self.assertEqual(result.status, "confirmed")
        self.assertEqual(result.observed, INPUT_DP)
        self.assertEqual(result.previous, None)
        self.assertEqual(api.writes, [(5, INPUT_DP)])
        self.assertEqual(api.read_count, 1)
        self.assertEqual(self.lock.entered, 2)
        self.assertEqual(self.lock.exited, 2)

    def test_confirmed_after_transient_read_failures(self):
        api = FakeInputApi(reads=[None, None, INPUT_DP])
        result = self._switch(api)
        self.assertEqual(result.status, "confirmed")
        self.assertEqual(api.read_count, 3)
        self.assertEqual(self.clock.sleeps, [0.0, 0.5, 0.5])

    def test_other_input_reported(self):
        api = FakeInputApi(reads=[INPUT_HDMI])
        result = self._switch(api, previous=INPUT_HDMI)
        self.assertEqual(result.status, "other")
        self.assertEqual(result.observed, INPUT_HDMI)
        self.assertEqual(api.writes, [(5, INPUT_DP)])

    def test_other_third_input_rolls_back(self):
        api = FakeInputApi(reads=[0x01, 0x01, 0x01, INPUT_HDMI])
        result = self._switch(api, previous=INPUT_HDMI)
        self.assertEqual(result.status, "rolled-back")
        self.assertEqual(api.writes, [(5, INPUT_DP), (5, INPUT_HDMI)])

    def test_no_reply_retries_reads_until_timeout(self):
        api = FakeInputApi(reads=[])
        result = self._switch(api)
        self.assertEqual(result.status, "no-reply")
        self.assertEqual(api.read_count, 3)
        self.assertEqual(api.writes, [(5, INPUT_DP)])

    def test_timeout_rolls_back_to_previous(self):
        api = FakeInputApi(reads=[None, None, None, INPUT_HDMI])
        result = self._switch(api, previous=INPUT_HDMI)
        self.assertEqual(result.status, "rolled-back")
        self.assertEqual(result.previous, INPUT_HDMI)
        self.assertEqual(result.observed, INPUT_HDMI)
        self.assertEqual(api.writes, [(5, INPUT_DP), (5, INPUT_HDMI)])

    def test_rollback_failure_is_reported(self):
        api = FakeInputApi(reads=[None] * 6)
        result = self._switch(api, previous=INPUT_HDMI)
        self.assertEqual(result.status, "rollback-failed")
        self.assertEqual(api.writes, [(5, INPUT_DP), (5, INPUT_HDMI)])

    def test_signal_lost_after_confirmation_rolls_back(self):
        api = FakeInputApi(reads=[INPUT_DP, INPUT_HDMI])
        result = self._switch(
            api, previous=INPUT_HDMI, signal_ok=lambda: False)
        self.assertEqual(result.status, "rolled-back")
        self.assertEqual(api.writes, [(5, INPUT_DP), (5, INPUT_HDMI)])

    def test_signal_ok_keeps_confirmed(self):
        api = FakeInputApi(reads=[INPUT_DP])
        result = self._switch(api, previous=INPUT_HDMI,
                              signal_ok=lambda: True)
        self.assertEqual(result.status, "confirmed")

    def test_same_previous_does_not_roll_back(self):
        api = FakeInputApi(reads=[])
        result = self._switch(api, previous=INPUT_DP)
        self.assertEqual(result.status, "no-reply")
        self.assertEqual(api.writes, [(5, INPUT_DP)])

    def test_write_failure_skips_reads_and_rollback(self):
        api = FakeInputApi(write=False)
        result = self._switch(api, previous=INPUT_HDMI)
        self.assertEqual(result.status, "write-failed")
        self.assertEqual(api.read_count, 0)
        self.assertEqual(api.writes, [(5, INPUT_DP)])
        self.assertEqual(self.clock.sleeps, [])

    def test_write_exception(self):
        api = FakeInputApi(write_error=OSError("ddc"))
        self.assertEqual(self._switch(api).status, "write-failed")
        self.assertEqual(api.read_count, 0)

    def test_read_exception_is_no_reply(self):
        api = FakeInputApi(read_error=OSError("ddc"))
        self.assertEqual(self._switch(api).status, "no-reply")

    def test_invalid_code_not_sent(self):
        api = FakeInputApi()
        result = self._switch(api, code=0x100)
        self.assertEqual(result.status, "write-failed")
        self.assertEqual(api.writes, [])

    def test_invalid_read_value_ignored(self):
        api = FakeInputApi(reads=[999, INPUT_DP])
        result = self._switch(api)
        self.assertEqual(result.status, "confirmed")
        self.assertEqual(api.read_count, 2)

    def test_settle_and_poll_delays(self):
        api = FakeInputApi(reads=[None, None, INPUT_DP])
        self.clock = FakeClock()
        switch_input(api, 5, INPUT_DP, settle=1.5, timeout=10.0,
                     poll_delay=0.5, sleep=self.clock.sleep,
                     clock=self.clock.now)
        self.assertEqual(self.clock.sleeps, [1.5, 0.5, 0.5])


class FakeDxva2:
    def __init__(self, value=INPUT_DP, read_ok=True, write_ok=True,
                 count=1):
        self.value = value
        self.read_ok = read_ok
        self.write_ok = write_ok
        self.count = count
        self.opened = 0
        self.destroyed = []
        self.reads = []
        self.writes = []

    def GetNumberOfPhysicalMonitorsFromHMONITOR(self, hmon, ref):
        ref._obj.value = self.count
        return 1

    def GetPhysicalMonitorsFromHMONITOR(self, hmon, count, arr):
        self.opened += 1
        arr[0].handle = 9
        return 1

    def GetVCPFeatureAndVCPFeatureReply(self, handle, code, code_type,
                                        current, maximum):
        self.reads.append((handle, code))
        if not self.read_ok:
            return 0
        current.value = self.value
        return 1

    def SetVCPFeature(self, handle, code, value):
        self.writes.append((handle, code, value))
        return 1 if self.write_ok else 0

    def DestroyPhysicalMonitor(self, handle):
        self.destroyed.append(handle)
        return 1


class TestWin32InputApi(unittest.TestCase):
    def test_read_input(self):
        dxva2 = FakeDxva2(value=INPUT_HDMI)
        api = Win32InputApi(dxva2)
        self.assertEqual(api.read_input(123), INPUT_HDMI)
        self.assertEqual(dxva2.reads, [(9, 0x60)])
        self.assertEqual(dxva2.destroyed, [9])

    def test_read_failure(self):
        dxva2 = FakeDxva2(read_ok=False)
        api = Win32InputApi(dxva2)
        self.assertIsNone(api.read_input(123))
        self.assertEqual(dxva2.destroyed, [9])

    def test_write_input(self):
        dxva2 = FakeDxva2()
        api = Win32InputApi(dxva2)
        self.assertTrue(api.write_input(123, INPUT_DP))
        self.assertEqual(dxva2.writes, [(9, 0x60, INPUT_DP)])
        self.assertEqual(dxva2.destroyed, [9])

    def test_write_failure(self):
        dxva2 = FakeDxva2(write_ok=False)
        api = Win32InputApi(dxva2)
        self.assertFalse(api.write_input(123, INPUT_DP))
        self.assertEqual(dxva2.destroyed, [9])

    def test_write_invalid_code(self):
        dxva2 = FakeDxva2()
        api = Win32InputApi(dxva2)
        self.assertFalse(api.write_input(123, 999))
        self.assertEqual(dxva2.writes, [])

    def test_no_dxva2(self):
        api = Win32InputApi(None)
        self.assertIsNone(api.read_input(1))
        self.assertFalse(api.write_input(1, INPUT_DP))

    def test_no_physical_monitor(self):
        dxva2 = FakeDxva2(count=0)
        api = Win32InputApi(dxva2)
        self.assertIsNone(api.read_input(1))
        self.assertFalse(api.write_input(1, INPUT_DP))
        self.assertEqual(dxva2.destroyed, [])


if __name__ == "__main__":
    unittest.main()
