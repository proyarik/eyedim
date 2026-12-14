"""Tests for the AppState/MonitorState model (phase 2 foundation)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_state import (  # noqa: E402
    AppState,
    DimMap,
    LastAppliedMap,
    MonitorState,
    MonitorValuesMap,
    OriginalMap,
    Selection,
    bootstrap_last_applied,
    bootstrap_original_brightness,
)


def mon(key, name=None, iface=None, device=None, rect=(0, 0, 100, 100),
        primary=False, sbc_index=0, sbc_method="VCP", hmon=1):
    return {
        "key": key,
        "name": name or f"Monitor {key}",
        "iface": iface or f"IFACE-{key}",
        "device": device or f"DEV-{key}",
        "rect": rect,
        "primary": primary,
        "sbc_index": sbc_index,
        "sbc_method": sbc_method,
        "hmon": hmon,
    }


class TestMonitorStateFromEntry(unittest.TestCase):
    def test_metadata_and_values(self):
        entry = {
            "key": "a", "iface": "I", "device": "D", "name": "N",
            "rect": [1, 2, 3, 4], "hmon": 9, "primary": True,
            "sbc_index": 2, "sbc_method": "VCP",
        }
        m = MonitorState.from_entry(
            entry, values=[1, 2, 3], dim=7, original=16,
            last_applied=17, order=3)
        self.assertEqual(m.key, "a")
        self.assertEqual(m.iface, "I")
        self.assertEqual(m.device, "D")
        self.assertEqual(m.name, "N")
        self.assertEqual(m.rect, (1, 2, 3, 4))
        self.assertEqual(m.hmon, 9)
        self.assertTrue(m.primary)
        self.assertEqual(m.sbc_index, 2)
        self.assertEqual(m.sbc_method, "VCP")
        self.assertEqual(m.values, [1, 2, 3])
        self.assertEqual(m.dim, 7)
        self.assertEqual(m.original_brightness, 16)
        self.assertEqual(m.last_applied_brightness, 17)
        self.assertEqual(m.order, 3)

    def test_invalid_fields(self):
        m = MonitorState.from_entry(
            {"key": "a", "sbc_index": True, "sbc_method": None,
             "rect": "bad"},
            values=[150, -1, 50], dim=150, order=-1)
        self.assertIsNone(m.sbc_index)
        self.assertIsNone(m.sbc_method)
        self.assertEqual(m.rect, (0, 0, 0, 0))
        self.assertEqual(m.values, [100, 0, 50])
        self.assertEqual(m.dim, 100)
        self.assertEqual(m.order, -1)


class TestDimMap(unittest.TestCase):
    def _state(self):
        state = AppState()
        state.monitors["a"] = MonitorState(key="a", dim=5)
        state.monitors["b"] = MonitorState(key="b", dim=0)
        state.order = ["a", "b"]
        return state

    def test_view_is_backed_by_monitor_state(self):
        state = self._state()
        dims = DimMap(state)
        self.assertEqual(dims["a"], 5)
        self.assertEqual(dims.get("b"), 0)
        self.assertEqual(dims.get("missing", 7), 7)
        dims["a"] = 50
        self.assertEqual(state.monitors["a"].dim, 50)
        dims["b"] = 150
        self.assertEqual(state.monitors["b"].dim, 100)
        self.assertEqual(dict(dims), {"a": 50, "b": 100})
        self.assertEqual(len(dims), 2)
        self.assertIn("a", dims)

    def test_iteration_and_values(self):
        state = self._state()
        dims = DimMap(state)
        self.assertEqual(list(dims), ["a", "b"])
        self.assertEqual(sorted(dims.values()), [0, 5])
        self.assertEqual(dict(dims.items()), {"a": 5, "b": 0})

    def test_online_only_filters_offline(self):
        state = self._state()
        state.monitors["b"].online = False
        state.monitors["b"].dim = 7
        dims = DimMap(state, online_only=True)
        self.assertIn("a", dims)
        self.assertNotIn("b", dims)
        self.assertEqual(list(dims), ["a"])
        self.assertEqual(len(dims), 1)
        self.assertEqual(dict(dims), {"a": 5})
        self.assertEqual(dims.get("b", 0), 0)
        with self.assertRaises(KeyError):
            _ = dims["b"]
        with self.assertRaises(KeyError):
            dims["b"] = 9


class TestOriginalAndLastAppliedMaps(unittest.TestCase):
    def _state(self):
        state = AppState()
        state.monitors["a"] = MonitorState(
            key="a", original_brightness=10, last_applied_brightness=11)
        state.monitors["b"] = MonitorState(
            key="b", original_brightness=0, last_applied_brightness=0)
        state.order = ["a", "b"]
        state.orphan_originals = {"gone": 12}
        state.orphan_last_applied = {"gone": 13}
        return state

    def test_original_map_reads_live_and_orphans(self):
        state = self._state()
        originals = OriginalMap(state)
        self.assertEqual(originals["a"], 10)
        self.assertEqual(originals["gone"], 12)
        self.assertEqual(dict(originals), {"a": 10, "b": 0, "gone": 12})
        self.assertEqual(len(originals), 3)

    def test_original_map_writes(self):
        state = self._state()
        originals = OriginalMap(state)
        originals["a"] = 50
        self.assertEqual(state.monitors["a"].original_brightness, 50)
        originals["gone"] = 0
        self.assertEqual(state.orphan_originals["gone"], 0)
        originals["new"] = 101
        self.assertIsNone(state.orphan_originals["new"])

    def test_last_applied_map(self):
        state = self._state()
        last = LastAppliedMap(state)
        self.assertEqual(last["a"], 11)
        self.assertEqual(last["gone"], 13)
        last["a"] = 25
        self.assertEqual(state.monitors["a"].last_applied_brightness, 25)
        self.assertEqual(dict(last), {"a": 25, "b": 0, "gone": 13})

    def test_set_original_and_last_maps_move_orphans(self):
        state = self._state()
        state.set_original_map({"a": 1, "gone": 2, "new": 3})
        self.assertEqual(state.monitors["a"].original_brightness, 1)
        self.assertEqual(state.orphan_originals, {"gone": 2, "new": 3})
        state.set_last_applied_map({"a": 4, "gone": 5})
        self.assertEqual(state.monitors["a"].last_applied_brightness, 4)
        self.assertEqual(state.orphan_last_applied, {"gone": 5})

    def test_to_config_includes_orphans(self):
        state = self._state()
        out = state.to_config()
        self.assertEqual(out["original_brightness"]["gone"], 12)
        self.assertEqual(out["last_applied_brightness"]["gone"], 13)
        self.assertEqual(out["original_brightness"]["a"], 10)

    def test_orphans_roundtrip_through_config(self):
        state = self._state()
        out = state.to_config()
        state2 = AppState.from_config(
            out, [mon("a")], current_brightness={"a": 10})
        self.assertEqual(state2.orphan_originals.get("gone"), 12)
        self.assertEqual(state2.orphan_last_applied.get("gone"), 13)
        self.assertEqual(OriginalMap(state2)["gone"], 12)
        self.assertEqual(LastAppliedMap(state2)["gone"], 13)
        # b was live before the restart but is missing from the enumeration
        # now, so it is kept as an offline monitor with its saved values.
        self.assertFalse(state2.monitors["b"].online)
        self.assertEqual(state2.monitors["b"].original_brightness, 0)
        self.assertEqual(state2.monitors["b"].last_applied_brightness, 0)
        self.assertNotIn("b", state2.orphan_originals)


class TestMonitorValuesMap(unittest.TestCase):
    def _state(self):
        state = AppState()
        state.monitors["a"] = MonitorState(key="a", values=[1, 2, 3])
        state.monitors["b"] = MonitorState(
            key="b", values=[4, 5, 6], online=False)
        state.order = ["a", "b"]
        return state

    def test_live_view(self):
        state = self._state()
        values = MonitorValuesMap(state)
        self.assertEqual(values["a"], [1, 2, 3])
        self.assertIn("a", values)
        self.assertNotIn("b", values)
        self.assertEqual(list(values), ["a"])
        self.assertEqual(len(values), 1)
        self.assertEqual(dict(values), {"a": [1, 2, 3]})
        with self.assertRaises(KeyError):
            _ = values["b"]

    def test_mutation_is_shared_with_state(self):
        state = self._state()
        MonitorValuesMap(state)["a"][0] = 50
        self.assertEqual(state.monitors["a"].values, [50, 2, 3])


class TestBootstrapBrightness(unittest.TestCase):
    def test_first_run_or_clean_start_uses_current(self):
        for first_run, clean in ((True, False), (False, True)):
            self.assertEqual(
                bootstrap_original_brightness(
                    40, 80, 40, clean_start=clean, first_run=first_run),
                40)

    def test_missing_current_uses_saved_original(self):
        self.assertEqual(
            bootstrap_original_brightness(
                None, 80, None, clean_start=False, first_run=False),
            80)

    def test_current_equals_last_applied_uses_saved_original(self):
        self.assertEqual(
            bootstrap_original_brightness(
                40, 80, 40, clean_start=False, first_run=False),
            80)

    def test_current_differs_from_last_applied_uses_current(self):
        self.assertEqual(
            bootstrap_original_brightness(
                40, 80, 60, clean_start=False, first_run=False),
            40)

    def test_zero_is_valid(self):
        self.assertEqual(
            bootstrap_original_brightness(
                0, 80, 60, clean_start=False, first_run=False), 0)
        self.assertEqual(
            bootstrap_original_brightness(
                None, 0, None, clean_start=False, first_run=False), 0)

    def test_invalid_saved_original_is_none(self):
        self.assertIsNone(
            bootstrap_original_brightness(
                None, 101, None, clean_start=False, first_run=False))
        self.assertIsNone(
            bootstrap_original_brightness(
                "bad", None, None, clean_start=False, first_run=False))

    def test_last_applied(self):
        self.assertEqual(bootstrap_last_applied(40, 80), 40)
        self.assertEqual(bootstrap_last_applied(None, 80), 80)
        self.assertIsNone(bootstrap_last_applied(None, None))


class TestFromConfig(unittest.TestCase):
    def test_two_monitors(self):
        raw = {
            "all": [70, 20, 60],
            "monitors": {
                "a": {"name": "A", "values": [10, 11, 12]},
                "b": {"name": "B", "values": [20, 21, 22]},
            },
            "dim_all": 5,
            "dim_monitors": {"a": 7},
            "target": "b",
            "original_brightness": {"a": 30, "b": 40},
            "last_applied_brightness": {"a": 10, "b": 20},
            "show_contrast": True,
            "clean_exit": True,
        }
        state = AppState.from_config(
            raw,
            [mon("a", primary=True, rect=(0, 0, 100, 100)),
             mon("b", rect=(100, 0, 200, 100), sbc_index=1)],
            current_brightness={"a": 50, "b": 50},
            first_run=False,
        )
        self.assertEqual(state.order, ["a", "b"])
        self.assertEqual(state.target, "b")
        self.assertTrue(state.show_contrast)
        self.assertEqual(state.all_values, [70, 20, 60])
        self.assertEqual(state.dim_all, 5)
        a = state.monitors["a"]
        self.assertEqual(a.values, [10, 11, 12])
        self.assertEqual(a.dim, 7)
        self.assertEqual(a.original_brightness, 50)  # clean_start
        self.assertEqual(a.last_applied_brightness, 50)
        self.assertEqual(a.rect, (0, 0, 100, 100))
        self.assertTrue(a.primary)
        b = state.monitors["b"]
        self.assertEqual(b.values, [20, 21, 22])
        self.assertEqual(b.dim, 5)
        self.assertEqual(b.sbc_index, 1)

    def test_missing_records_use_defaults(self):
        state = AppState.from_config(
            {"all": [70, 20, 60], "dim_all": 9},
            [mon("a", sbc_index=None)],
            current_brightness={},
            first_run=True,
        )
        m = state.monitors["a"]
        self.assertEqual(m.values, [70, 20, 60])
        self.assertEqual(m.dim, 9)
        self.assertIsNone(m.sbc_index)
        self.assertIsNone(m.original_brightness)

    def test_invalid_all_falls_back_to_user_then_default(self):
        state = AppState.from_config(
            {"all": [1, 2], "user": [40, 41, 42]}, [mon("a")],
            current_brightness={})
        self.assertEqual(state.all_values, [40, 41, 42])
        state = AppState.from_config(
            {"all": [1, 2], "user": [1, 2]}, [mon("a")],
            current_brightness={})
        self.assertEqual(state.all_values, [80, 10, 50])

    def test_values_are_clamped(self):
        # all_different from DEFAULT on purpose: invalid components of a
        # length-3 monitor value must fall back to DEFAULT_PRESET, not all.
        state = AppState.from_config(
            {"all": [70, 20, 60],
             "monitors": {"a": {"values": [None, 20, 60]}}},
            [mon("a")], current_brightness={})
        self.assertEqual(state.all_values, [70, 20, 60])
        self.assertEqual(state.monitors["a"].values, [80, 20, 60])

        state = AppState.from_config(
            {"all": [70, 20, 60],
             "monitors": {"a": {"values": [-5, "x", 200]}}},
            [mon("a")], current_brightness={})
        self.assertEqual(state.monitors["a"].values, [0, 10, 100])

    def test_missing_or_short_values_use_all_values(self):
        state = AppState.from_config(
            {"all": [70, 20, 60],
             "monitors": {"a": {"values": [1, 2]}}},
            [mon("a")], current_brightness={})
        self.assertEqual(state.monitors["a"].values, [70, 20, 60])
        state = AppState.from_config(
            {"all": [70, 20, 60], "monitors": {"a": {"name": "A"}}},
            [mon("a")], current_brightness={})
        self.assertEqual(state.monitors["a"].values, [70, 20, 60])

    def test_all_values_are_clamped(self):
        state = AppState.from_config(
            {"all": [150, -5, 50]}, [mon("a")], current_brightness={})
        self.assertEqual(state.all_values, [100, 0, 50])

    def test_invalid_target_falls_back_to_all(self):
        state = AppState.from_config(
            {"target": "missing"}, [mon("a")], current_brightness={})
        self.assertEqual(state.target, "all")

    def test_original_bootstrap_from_saved_last(self):
        raw = {
            "clean_exit": False,
            "original_brightness": {"a": 80},
            "last_applied_brightness": {"a": 40},
        }
        state = AppState.from_config(
            raw, [mon("a")], current_brightness={"a": 40})
        self.assertEqual(state.monitors["a"].original_brightness, 80)
        state = AppState.from_config(
            raw, [mon("a")], current_brightness={"a": 55})
        self.assertEqual(state.monitors["a"].original_brightness, 55)

    def test_legacy_list_originals(self):
        raw = {
            "clean_exit": False,
            "original_brightness": [80, 90],
        }
        state = AppState.from_config(
            raw, [mon("a", sbc_index=0), mon("b", sbc_index=1)],
            current_brightness={"a": None, "b": None})
        self.assertEqual(state.monitors["a"].original_brightness, 80)
        self.assertEqual(state.monitors["b"].original_brightness, 90)

    def test_tuple_originals_are_ignored_like_old_list_only(self):
        raw = {
            "clean_exit": False,
            "original_brightness": (0, 20, 80),
        }
        state = AppState.from_config(
            raw, [mon("a", sbc_index=0)], current_brightness={"a": None})
        self.assertIsNone(state.monitors["a"].original_brightness)

    def test_none_raw_and_non_mapping_entries(self):
        state = AppState.from_config(
            None, [None, {"key": ""}, mon("a")], current_brightness={})
        self.assertEqual(state.order, ["a"])

    def test_duplicate_keys_have_unique_order(self):
        state = AppState.from_config(
            {}, [mon("a", name="First"), mon("a", name="Second")],
            current_brightness={})
        self.assertEqual(state.order, ["a"])
        self.assertEqual(len(state.monitors), 1)

    def test_sbc_index_validation(self):
        state = AppState.from_config(
            {}, [mon("a", sbc_index=True), mon("b", sbc_index=-1)],
            current_brightness={})
        self.assertIsNone(state.monitors["a"].sbc_index)
        self.assertIsNone(state.monitors["b"].sbc_index)

    def test_saved_offline_monitor_is_loaded_with_values(self):
        raw = {
            "target": "b",
            "all": [16, 0, 50],
            "monitors": {
                "a": {"name": "A", "values": [10, 20, 30]},
                "b": {"name": "B", "values": [1, 2, 3]},
            },
            "dim_monitors": {"b": 7},
            "original_brightness": {"b": 5},
            "last_applied_brightness": {"b": 6},
        }
        state = AppState.from_config(
            raw, [mon("a")], current_brightness={"a": 16})
        b = state.monitors["b"]
        self.assertFalse(b.online)
        self.assertEqual(b.name, "B")
        self.assertEqual(b.values, [1, 2, 3])
        self.assertEqual(b.dim, 7)
        self.assertEqual(b.original_brightness, 5)
        self.assertEqual(b.last_applied_brightness, 6)
        self.assertEqual(state.target, "all")


class TestSelection(unittest.TestCase):
    def _state(self):
        return AppState.from_config(
            {
                "all": [50, 10, 50],
                "monitors": {
                    "a": {"values": [10, 20, 30]},
                    "b": {"values": [40, 5, 60]},
                },
                "dim_monitors": {"a": 10, "b": 20},
            },
            [mon("a"), mon("b")],
            current_brightness={},
            first_run=True,
        )

    def test_all_uses_max_over_live(self):
        state = self._state()
        self.assertEqual(state.selection(), Selection(40, 20, 60, 20))
        self.assertTrue(state.values_are_mixed(0))
        self.assertTrue(state.values_are_mixed(1))
        self.assertTrue(state.dim_is_mixed())

    def test_single_target(self):
        state = self._state()
        state.target = "a"
        self.assertEqual(state.selection(), Selection(10, 20, 30, 10))
        self.assertFalse(state.values_are_mixed(0))
        self.assertFalse(state.dim_is_mixed())

    def test_offline_monitor_is_excluded(self):
        state = self._state()
        state.monitors["b"].online = False
        self.assertEqual(state.selection(), Selection(10, 20, 30, 10))
        self.assertEqual(state.live_keys(), {"a"})
        state.target = "b"
        self.assertEqual(state.selection(), Selection(50, 10, 50, 0))

    def test_no_live_monitors_uses_all_values(self):
        state = self._state()
        for m in state.monitors.values():
            m.online = False
        self.assertEqual(state.selection(), Selection(50, 10, 50, 0))

    def test_preset_active_property(self):
        state = self._state()
        self.assertFalse(state.preset_active)


class TestToConfig(unittest.TestCase):
    def test_roundtrip(self):
        raw = {
            "all": [70, 20, 60],
            "monitors": {"a": {"name": "A", "values": [10, 11, 12]}},
            "dim_all": 5,
            "dim_monitors": {"a": 7},
            "target": "a",
            "original_brightness": {"a": 30},
            "last_applied_brightness": {"a": 10},
            "show_contrast": True,
            "lang": "ru",
            "theme": "dark",
            "accent_color": "#43c85b",
        }
        state = AppState.from_config(
            raw, [mon("a")], current_brightness={"a": 30}, first_run=True)
        out = state.to_config(
            {"lang": "ru", "theme": "dark", "accent_color": "#43c85b"},
            clean_exit=True)
        self.assertEqual(out["target"], "a")
        self.assertEqual(out["all"], [70, 20, 60])
        self.assertEqual(out["monitors"]["a"]["values"], [10, 11, 12])
        self.assertEqual(out["dim_monitors"]["a"], 7)
        self.assertEqual(out["original_brightness"]["a"], 30)
        self.assertTrue(out["show_contrast"])
        self.assertTrue(out["clean_exit"])
        self.assertEqual(out["lang"], "ru")
        self.assertEqual(out["mode"], "user")
        state2 = AppState.from_config(
            out, [mon("a")], current_brightness={"a": 30})
        self.assertEqual(state2.target, "a")
        self.assertEqual(state2.monitors["a"].values, [10, 11, 12])

    def test_none_values_are_preserved(self):
        state = AppState.from_config(
            {"original_brightness": {"a": None}},
            [mon("a")], current_brightness={"a": 30}, first_run=True)
        out = state.to_config()
        self.assertEqual(out["original_brightness"]["a"], 30)

    def test_preset_active_override(self):
        state = AppState.from_config(
            {}, [mon("a")], current_brightness={})
        self.assertEqual(state.to_config()["mode"], "user")
        self.assertEqual(
            state.to_config(preset_active=True)["mode"], "default")


class TestInputSourceState(unittest.TestCase):
    def test_from_entry_accepts_input_source(self):
        m = MonitorState.from_entry(mon("a"), values=[1, 2, 3],
                                    input_source=0x11)
        self.assertEqual(m.input_source, 0x11)
        m = MonitorState.from_entry(mon("a"), values=[1, 2, 3],
                                    input_source="x")
        self.assertIsNone(m.input_source)

    def test_online_monitor_reads_saved_input(self):
        state = AppState.from_config(
            {"monitors": {"a": {"values": [10, 11, 12],
                                "input_source": 0x0F}}},
            [mon("a")], current_brightness={})
        self.assertEqual(state.monitors["a"].input_source, 0x0F)

    def test_offline_monitor_keeps_saved_input(self):
        state = AppState.from_config(
            {"monitors": {"a": {"values": [10, 11, 12],
                                "input_source": 0x04}}},
            [], current_brightness={})
        self.assertFalse(state.monitors["a"].online)
        self.assertEqual(state.monitors["a"].input_source, 0x04)

    def test_invalid_input_codes_are_dropped(self):
        for value in ("hdmi", True, 300, -1):
            state = AppState.from_config(
                {"monitors": {"a": {"input_source": value}}},
                [mon("a")], current_brightness={})
            self.assertIsNone(state.monitors["a"].input_source, value)

    def test_to_config_omits_unknown_and_keeps_known(self):
        state = AppState.from_config({}, [mon("a")], current_brightness={})
        self.assertNotIn("input_source", state.to_config()["monitors"]["a"])
        state.monitors["a"].input_source = 0x0F
        self.assertEqual(
            state.to_config()["monitors"]["a"]["input_source"], 0x0F)

    def test_roundtrip(self):
        state = AppState.from_config(
            {"monitors": {"a": {"values": [10, 11, 12],
                                "input_source": 0x0F}}},
            [mon("a")], current_brightness={})
        again = AppState.from_config(
            state.to_config(), [mon("a")], current_brightness={})
        self.assertEqual(again.monitors["a"].input_source, 0x0F)


if __name__ == "__main__":
    unittest.main()
