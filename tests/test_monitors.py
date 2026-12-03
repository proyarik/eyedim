"""Tests for monitor enumeration and SBC index mapping (phase 0)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_monitors import (  # noqa: E402
    EnumerationResult,
    RawMonitor,
    SbcMatch,
    enumerate_monitor_dicts,
    enumerate_monitors,
    map_sbc_indices,
    monitor_dicts,
    monitor_key,
    sbc_index,
)
from fakes import FakeBrightnessApi, FakeMonitorApi, RecordingLogger  # noqa: E402


class TestEnumerateMonitors(unittest.TestCase):
    def test_complete_flag(self):
        self.assertTrue(EnumerationResult(()).complete)
        self.assertFalse(EnumerationResult((), ("boom",)).complete)
        self.assertFalse(
            EnumerationResult((), used_fallback=True).complete)

    def _two_display_api(self, logger=None):
        return FakeMonitorApi(
            raw=[(1, (1920, 0, 3840, 1080)),
                 (2, (0, 0, 1920, 1080))],
            info={
                1: {"Device": r"\\.\DISPLAY2", "Flags": 0},
                2: {"Device": r"\\.\DISPLAY1", "Flags": 1},
            },
            iface={
                r"\\.\DISPLAY1": "IFACE-PRIMARY",
                r"\\.\DISPLAY2": "IFACE-SECOND",
            },
            names={
                r"\\.\DISPLAY1": "Primary Monitor",
                r"\\.\DISPLAY2": "Second Monitor",
            },
        )

    def test_primary_first_and_indexes(self):
        result = enumerate_monitors(api=self._two_display_api())
        self.assertFalse(result.failures)
        self.assertFalse(result.used_fallback)
        self.assertEqual([m.index for m in result.monitors], [0, 1])
        primary, second = result.monitors
        self.assertTrue(primary.primary)
        self.assertEqual(primary.rect, (0, 0, 1920, 1080))
        self.assertEqual(primary.name, "Primary Monitor")
        self.assertEqual(primary.key, monitor_key("IFACE-PRIMARY"))
        self.assertFalse(second.primary)
        self.assertEqual(second.rect, (1920, 0, 3840, 1080))

    def test_one_monitor_info_failure_is_isolated(self):
        api = self._two_display_api()
        api.info_errors.add(1)
        logger = RecordingLogger()
        result = enumerate_monitors(api=api, logger=logger)
        self.assertEqual(len(result.monitors), 1)
        self.assertEqual(result.monitors[0].device, r"\\.\DISPLAY1")
        self.assertEqual(len(result.failures), 1)
        self.assertFalse(result.used_fallback)
        self.assertTrue(logger.contains("skipped 1 display"))

    def test_all_monitors_fail_uses_fallback(self):
        api = FakeMonitorApi(
            raw=[(1, (0, 0, 10, 10))],
            info_errors={1},
            screen=(1280, 720),
        )
        logger = RecordingLogger()
        result = enumerate_monitors(api=api, logger=logger)
        self.assertTrue(result.used_fallback)
        self.assertEqual(len(result.monitors), 1)
        m = result.monitors[0]
        self.assertEqual(m.iface, "primary")
        self.assertEqual(m.name, "Display")
        self.assertEqual(m.rect, (0, 0, 1280, 720))
        self.assertIsNone(m.handle)
        self.assertEqual(m.key, monitor_key("primary"))
        self.assertEqual(len(result.failures), 1)

    def test_enumeration_call_failure_uses_fallback(self):
        api = FakeMonitorApi(enum_error=OSError("boom"), screen=(800, 600))
        logger = RecordingLogger()
        result = enumerate_monitors(api=api, logger=logger)
        self.assertTrue(result.used_fallback)
        self.assertEqual(result.monitors[0].rect, (0, 0, 800, 600))
        self.assertEqual(len(result.failures), 1)
        self.assertTrue(logger.contains("monitor enumeration failed"))

    def test_fallback_failure_returns_empty(self):
        api = FakeMonitorApi(
            enum_error=OSError("enum boom"),
            screen_error=OSError("screen boom"),
        )
        result = enumerate_monitors(api=api, logger=RecordingLogger())
        self.assertEqual(result.monitors, ())
        self.assertFalse(result.used_fallback)
        self.assertEqual(len(result.failures), 1)

    def test_interface_and_name_lookup_fall_back(self):
        device = r"\\.\DISPLAY1"
        api = FakeMonitorApi(
            raw=[(1, (0, 0, 1920, 1080))],
            info={1: {"Device": device, "Flags": 1}},
            iface={device: OSError("no edid")},
            names={device: OSError("no name")},
        )
        logger = RecordingLogger()
        result = enumerate_monitors(api=api, logger=logger)
        m = result.monitors[0]
        self.assertEqual(m.iface, device)
        self.assertEqual(m.name, device)
        self.assertFalse(result.failures)
        self.assertTrue(logger.contains("interface lookup failed"))
        self.assertTrue(logger.contains("name lookup failed"))

    def test_non_string_device_is_skipped(self):
        api = FakeMonitorApi(
            raw=[(1, (0, 0, 10, 10))],
            info={1: {"Device": None, "Flags": 1}},
            screen=(640, 480),
        )
        result = enumerate_monitors(api=api, logger=RecordingLogger())
        self.assertTrue(result.used_fallback)
        self.assertEqual(len(result.failures), 1)
        self.assertEqual(result.monitors[0].iface, "primary")

    def test_generator_failure_mid_iteration_uses_fallback(self):
        class BadIterApi(FakeMonitorApi):
            def enum_display_monitors(self):
                def gen():
                    yield (1, (0, 0, 10, 10))
                    raise OSError("iterator boom")

                return gen()

        api = BadIterApi(screen=(800, 600))
        result = enumerate_monitors(api=api, logger=RecordingLogger())
        self.assertTrue(result.used_fallback)
        self.assertEqual(len(result.failures), 1)

    def test_non_string_interface_id_is_skipped(self):
        api = FakeMonitorApi(
            raw=[(1, (0, 0, 10, 10))],
            info={1: {"Device": "D", "Flags": 1}},
            iface={"D": 123},
            screen=(640, 480),
        )
        result = enumerate_monitors(api=api, logger=RecordingLogger())
        self.assertTrue(result.used_fallback)
        self.assertEqual(len(result.failures), 1)
        self.assertEqual(result.monitors[0].iface, "primary")

    def test_zero_screen_size_is_normalized(self):
        api = FakeMonitorApi(
            enum_error=OSError("boom"), screen=(0, 0))
        result = enumerate_monitors(api=api, logger=RecordingLogger())
        self.assertTrue(result.used_fallback)
        self.assertEqual(result.monitors[0].rect, (0, 0, 1920, 1080))

    def test_non_string_friendly_name_falls_back_to_device(self):
        device = r"\\.\DISPLAY1"
        api = FakeMonitorApi(
            raw=[(1, (0, 0, 10, 10))],
            info={1: {"Device": device, "Flags": 1}},
            names={device: 123},
        )
        result = enumerate_monitors(api=api, logger=RecordingLogger())
        self.assertEqual(result.monitors[0].name, device)

    def test_non_primary_sorted_by_top_then_left(self):
        api = FakeMonitorApi(
            raw=[(1, (0, 500, 100, 600)),
                 (2, (0, 100, 100, 200)),
                 (3, (50, 100, 150, 200))],
            info={
                1: {"Device": "D1", "Flags": 0},
                2: {"Device": "D2", "Flags": 0},
                3: {"Device": "D3", "Flags": 0},
            },
        )
        result = enumerate_monitors(api=api)
        self.assertEqual([m.rect[1] for m in result.monitors], [100, 100, 500])
        self.assertEqual([m.rect[0] for m in result.monitors], [0, 50, 0])


class TestSbcMapping(unittest.TestCase):
    def _monitor(self, iface="IFACE-UID24835", device="DEV",
                 name="Iiyama"):
        return RawMonitor(
            handle=1, rect=(0, 0, 10, 10), device=device,
            iface=iface, name=name, primary=True,
        )

    def test_map_by_serial(self):
        m = self._monitor(iface="5&73ad490&0&UID24835")
        matches = map_sbc_indices(
            [m],
            [{"serial": "5&73ad490&0&UID24835", "name": "Iiyama",
              "method": "VCP"}],
        )
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].index, 0)
        self.assertEqual(matches[0].method, "VCP")
        self.assertEqual(matches[0].name, "Iiyama")

    def test_map_by_uid(self):
        m = self._monitor(iface="5&73ad490&0&UID24837")
        matches = map_sbc_indices(
            [m],
            [{"uid": "24837", "name": "Iiyama", "method": "VCP"}],
        )
        self.assertEqual(matches[0].index, 0)

    def test_map_by_name_and_model(self):
        m = self._monitor(iface="no-serial-here", name="Iiyama 612F")
        matches = map_sbc_indices(
            [m],
            [{"name": "Iiyama", "model": "612F", "method": "WMI"}],
        )
        self.assertEqual(matches[0].index, 0)
        self.assertEqual(matches[0].method, "WMI")

    def test_ambiguous_mapping_is_rejected(self):
        m = self._monitor(iface="no-serial", name="Iiyama")
        logger = RecordingLogger()
        matches = map_sbc_indices(
            [m],
            [{"name": "Iiyama"}, {"name": "Iiyama"}],
            logger=logger,
        )
        self.assertIsNone(matches[0].index)
        self.assertTrue(logger.contains("ambiguous mapping"))

    def test_duplicate_index_is_rejected(self):
        m1 = self._monitor(iface="first", name="Same")
        m2 = self._monitor(iface="second", name="Same")
        logger = RecordingLogger()
        matches = map_sbc_indices(
            [m1, m2], [{"name": "Same"}], logger=logger)
        self.assertEqual(matches[0].index, 0)
        self.assertIsNone(matches[1].index)
        self.assertTrue(logger.contains("duplicate index 0"))

    def test_single_monitor_single_info_fallback(self):
        m = self._monitor(iface="unknown", name="Unknown")
        matches = map_sbc_indices([m], [{"name": "Different"}])
        self.assertEqual(matches[0].index, 0)
        self.assertIsNone(matches[0].method)

    def test_no_infos(self):
        m = self._monitor()
        logger = RecordingLogger()
        matches = map_sbc_indices([m], [], logger=logger)
        self.assertIsNone(matches[0].index)
        self.assertTrue(logger.contains("no reliable mapping"))

    def test_non_dict_info_is_ignored(self):
        m = self._monitor()
        matches = map_sbc_indices([m], [None, "bad", {"name": "Iiyama"}])
        # A non-dict entry occupies its original SBC index, exactly like
        # the old implementation did.
        self.assertEqual(matches[0].index, 2)

    def test_non_dict_prefix_does_not_shift_serial_match(self):
        m = self._monitor(iface="UID24835")
        matches = map_sbc_indices(
            [m], [None, {"uid": "24835", "method": "VCP"}])
        self.assertEqual(matches[0].index, 1)
        self.assertEqual(matches[0].method, "VCP")

    def test_none_infos_is_safe(self):
        m = self._monitor()
        self.assertEqual(map_sbc_indices([m], None)[0].index, None)

    def test_serial_and_uid_min_length_boundaries(self):
        m = self._monitor(iface="SER abc UID 12", name="MonitorX")
        # serial length 3 and uid length 2 are below the thresholds, and the
        # name does not match either, so only the single fallback applies.
        matches = map_sbc_indices(
            [m], [{"serial": "abc", "uid": "12", "name": "Iiyama"}])
        self.assertEqual(matches[0].index, 0)
        self.assertIsNone(matches[0].method)

    def test_method_none_is_preserved_as_empty_string(self):
        m = self._monitor(iface="UID24835")
        matches = map_sbc_indices(
            [m], [{"uid": "24835", "name": "Iiyama", "method": None}])
        self.assertEqual(matches[0].index, 0)
        self.assertEqual(matches[0].method, "")

    def test_generic_name_is_not_applied(self):
        m = self._monitor(iface="UID123", name="Generic PnP Monitor")
        matches = map_sbc_indices(
            [m], [{"uid": "123", "name": "Generic PnP Monitor"}])
        self.assertEqual(matches[0].index, 0)
        self.assertIsNone(matches[0].name)


class TestSbcIndexHelper(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(sbc_index({"sbc_index": 0}), 0)
        self.assertEqual(sbc_index({"sbc_index": 3}), 3)

    def test_invalid(self):
        self.assertIsNone(sbc_index(None))
        self.assertIsNone(sbc_index({}))
        self.assertIsNone(sbc_index({"sbc_index": -1}))
        self.assertIsNone(sbc_index({"sbc_index": "2"}))
        self.assertIsNone(sbc_index({"sbc_index": True}))

    def test_object_attribute(self):
        class Monitor:
            sbc_index = 4

        self.assertEqual(sbc_index(Monitor()), 4)


class TestEnumerateMonitorDicts(unittest.TestCase):
    def test_end_to_end_dict_shape(self):
        device = r"\\.\DISPLAY1"
        api = FakeMonitorApi(
            raw=[(7, (0, 0, 1920, 1080))],
            info={7: {"Device": device, "Flags": 1}},
            iface={device: "IFACE-UID24835"},
            names={device: "Generic PnP Monitor"},
        )
        brightness = FakeBrightnessApi(
            infos=[{"uid": "24835", "name": "Iiyama", "method": "VCP"}])
        logger = RecordingLogger()
        monitors = enumerate_monitor_dicts(
            logger=logger, api=api, brightness_api=brightness)
        self.assertEqual(len(monitors), 1)
        m = monitors[0]
        self.assertEqual(m["key"], monitor_key("IFACE-UID24835"))
        self.assertEqual(m["name"], "Iiyama")
        self.assertEqual(m["sbc_index"], 0)
        self.assertEqual(m["sbc_method"], "VCP")
        self.assertEqual(m["hmon"], 7)
        self.assertEqual(m["rect"], (0, 0, 1920, 1080))
        self.assertEqual(m["index"], 0)

    def test_brightness_info_failure_is_logged(self):
        api = FakeMonitorApi(
            raw=[(1, (0, 0, 10, 10))],
            info={1: {"Device": "D", "Flags": 1}},
        )
        brightness = FakeBrightnessApi(info_error=OSError("sbc down"))
        logger = RecordingLogger()
        monitors = enumerate_monitor_dicts(
            logger=logger, api=api, brightness_api=brightness)
        self.assertIsNone(monitors[0]["sbc_index"])
        self.assertTrue(logger.contains("list_monitors_info failed"))

    def test_fallback_monitor_dict(self):
        api = FakeMonitorApi(
            enum_error=OSError("enum boom"), screen=(1024, 768))
        monitors = enumerate_monitor_dicts(
            logger=RecordingLogger(), api=api,
            brightness_api=FakeBrightnessApi())
        self.assertEqual(len(monitors), 1)
        m = monitors[0]
        self.assertEqual(m["iface"], "primary")
        self.assertEqual(m["name"], "Display")
        self.assertEqual(m["rect"], (0, 0, 1024, 768))
        self.assertIsNone(m["hmon"])
        self.assertIsNone(m["sbc_index"])

    def test_two_distinct_keys_keep_vcp_mapping(self):
        api = FakeMonitorApi(
            raw=[(1, (0, 0, 100, 100)), (2, (100, 0, 200, 100))],
            info={
                1: {"Device": "D1", "Flags": 1},
                2: {"Device": "D2", "Flags": 0},
            },
            iface={"D1": "IFACE-1", "D2": "IFACE-2"},
            names={"D1": "Left", "D2": "Right"},
        )
        brightness = FakeBrightnessApi(
            infos=[{"name": "Left", "method": "VCP"},
                   {"name": "Right", "method": "WMI"}])
        logger = RecordingLogger()
        monitors = enumerate_monitor_dicts(
            logger=logger, api=api, brightness_api=brightness)
        self.assertEqual(len(monitors), 2)
        self.assertNotEqual(monitors[0]["key"], monitors[1]["key"])
        self.assertEqual(monitors[0]["sbc_index"], 0)
        self.assertEqual(monitors[1]["sbc_index"], 1)
        self.assertEqual(monitors[0]["sbc_method"], "VCP")
        self.assertEqual(monitors[1]["sbc_method"], "WMI")
        self.assertFalse(logger.contains("duplicate key"))

    def test_duplicate_keys_are_reported_and_sbc_disabled(self):
        api = FakeMonitorApi(
            raw=[(1, (0, 0, 100, 100)), (2, (100, 0, 200, 100))],
            info={
                1: {"Device": "D1", "Flags": 1},
                2: {"Device": "D2", "Flags": 0},
            },
            iface={"D1": "SAME-IFACE", "D2": "SAME-IFACE"},
            names={"D1": "Left", "D2": "Right"},
        )
        brightness = FakeBrightnessApi(
            infos=[{"name": "Left", "method": "VCP"}])
        logger = RecordingLogger()
        monitors = enumerate_monitor_dicts(
            logger=logger, api=api, brightness_api=brightness)
        self.assertEqual(len(monitors), 2)
        self.assertEqual(monitors[0]["key"], monitors[1]["key"])
        self.assertIsNone(monitors[0]["sbc_index"])
        self.assertIsNone(monitors[1]["sbc_index"])
        self.assertIsNone(monitors[0]["sbc_method"])
        self.assertTrue(logger.contains("duplicate key"))
        self.assertTrue(logger.contains("SBC control disabled"))


class TestMonitorDictsContract(unittest.TestCase):
    def test_length_mismatch_is_rejected(self):
        result = EnumerationResult((
            RawMonitor(handle=1, rect=(0, 0, 1, 1), device="D",
                       iface="I", name="N", primary=True),
        ))
        with self.assertRaises(ValueError):
            monitor_dicts(result, [])


if __name__ == "__main__":
    unittest.main()
