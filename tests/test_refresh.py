"""Tests for the pure refresh planner (phase 1)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_refresh import (  # noqa: E402
    MonitorView,
    RefreshInput,
    plan_refresh,
)


def view(key, values=(80, 10, 50), dim=0, original=16, online=True):
    return MonitorView(
        key=key, values=tuple(values), dim=dim, original=original,
        online=online)


def state(monitors, target="all", all_values=(80, 10, 50),
          originals=None):
    return RefreshInput(
        monitors=monitors,
        target=target,
        all_values=tuple(all_values),
        originals=originals,
    )


def monitor(key, sbc_index=0, name="Monitor"):
    return {"key": key, "sbc_index": sbc_index, "name": name}


class TestRefreshNoChange(unittest.TestCase):
    def test_same_monitors_reads_nothing(self):
        reads = []
        s = state({
            "a": view("a", (10, 20, 30), dim=5, original=15),
            "b": view("b", (40, 50, 60), dim=0, original=0),
        })
        out = plan_refresh(
            s, [monitor("a", 0), monitor("b", 1)],
            lambda idx: reads.append(idx) or 99)
        self.assertEqual(reads, [])
        self.assertFalse(out.changed)
        self.assertEqual(out.added, ())
        self.assertEqual(out.removed, ())
        self.assertEqual(out.target, "all")
        self.assertEqual(out.monitors["a"].values, (10, 20, 30))
        self.assertEqual(out.monitors["a"].dim, 5)
        self.assertEqual(out.monitors["a"].original, 15)
        self.assertEqual(out.monitors["b"].original, 0)

    def test_incomplete_empty_enumeration_is_noop(self):
        s = state({"a": view("a")})
        out = plan_refresh(s, [], lambda idx: 0, complete=False)
        self.assertFalse(out.changed)
        self.assertEqual(out.monitors["a"].values, (80, 10, 50))
        self.assertTrue(any("empty" in w for w in out.warnings))

    def test_incomplete_enumeration_keeps_state(self):
        reads = []
        s = state({
            "a": view("a", (10, 20, 30), original=9),
            "b": view("b", (40, 50, 60), original=8),
        }, target="b")
        out = plan_refresh(
            s, [monitor("a", 0)], lambda idx: reads.append(idx) or 0,
            complete=False)
        self.assertFalse(out.changed)
        self.assertEqual(reads, [])
        self.assertEqual(set(out.monitors), {"a", "b"})
        self.assertEqual(out.target, "b")
        self.assertEqual(out.removed, ())
        self.assertEqual(out.originals, {"a": 9, "b": 8})
        self.assertTrue(any("incomplete" in w for w in out.warnings))

    def test_incomplete_enumeration_preserves_originals_without_monitor(self):
        s = state(
            {"a": view("a", original=9)},
            originals={"a": 9, "gone": 12},
        )
        out = plan_refresh(
            s, [monitor("a", 0)], lambda idx: 0, complete=False)
        self.assertEqual(out.originals["gone"], 12)
        self.assertNotIn("gone", out.monitors)

    def test_incomplete_enumeration_without_old_state_proceeds(self):
        out = plan_refresh(
            state({}), [monitor("a", 0)], lambda idx: 0, complete=False)
        self.assertEqual(set(out.monitors), {"a"})
        self.assertTrue(out.changed)


class TestRefreshAddRemove(unittest.TestCase):
    def test_new_monitor_inherits_all_values_and_reads_original(self):
        reads = []
        s = state({"a": view("a", original=15)}, all_values=(70, 20, 40))
        out = plan_refresh(
            s, [monitor("a", 0), monitor("b", 1)],
            lambda idx: reads.append(idx) or 0)
        self.assertEqual(reads, [1])
        self.assertEqual(out.added, ("b",))
        self.assertEqual(out.monitors["b"].values, (70, 20, 40))
        self.assertEqual(out.monitors["b"].dim, 0)
        self.assertEqual(out.monitors["b"].original, 0)
        self.assertEqual(out.reloaded, ("b",))
        self.assertTrue(out.changed)

    def test_existing_monitor_with_original_none_is_reloaded(self):
        reads = []
        s = state({"a": view("a", original=None)})
        out = plan_refresh(
            s, [monitor("a", 0)], lambda idx: reads.append(idx) or 42)
        self.assertEqual(reads, [0])
        self.assertEqual(out.monitors["a"].original, 42)
        self.assertEqual(out.reloaded, ("a",))

    def test_existing_zero_original_is_not_reloaded(self):
        reads = []
        s = state({"a": view("a", original=0)})
        out = plan_refresh(
            s, [monitor("a", 0)], lambda idx: reads.append(idx) or 50)
        self.assertEqual(reads, [])
        self.assertEqual(out.monitors["a"].original, 0)

    def test_offline_monitor_is_kept_with_original(self):
        s = state({
            "a": view("a", original=11),
            "b": view("b", original=12),
        })
        out = plan_refresh(s, [monitor("a", 0)], lambda idx: 0)
        self.assertEqual(out.removed, ())
        self.assertEqual(out.offline, ("b",))
        self.assertFalse(out.monitors["b"].online)
        self.assertEqual(out.monitors["b"].values, (80, 10, 50))
        self.assertEqual(out.originals["b"], 12)
        self.assertEqual(out.originals["a"], 11)
        self.assertTrue(out.changed)

    def test_offline_monitor_returns_online_with_saved_values(self):
        s = state({
            "a": view("a"),
            "b": view("b", values=(1, 2, 3), dim=7, original=5,
                      online=False),
        })
        out = plan_refresh(
            s, [monitor("a", 0), monitor("b", 1)], lambda idx: 0)
        b = out.monitors["b"]
        self.assertTrue(b.online)
        self.assertEqual(out.returned, ("b",))
        self.assertEqual(b.values, (1, 2, 3))
        self.assertEqual(b.dim, 7)
        self.assertEqual(b.original, 5)
        self.assertTrue(out.changed)

    def test_stable_offline_monitor_does_not_keep_changing(self):
        s = state({
            "a": view("a"),
            "b": view("b", online=False),
        })
        out = plan_refresh(s, [monitor("a", 0)], lambda idx: 0)
        self.assertEqual(out.offline, ())
        self.assertFalse(out.monitors["b"].online)
        self.assertFalse(out.changed)

    def test_complete_empty_enumeration_marks_all_offline(self):
        s = state({"a": view("a"), "b": view("b")}, target="b")
        out = plan_refresh(s, [], lambda idx: 0, complete=True)
        self.assertEqual(out.offline, ("a", "b"))
        self.assertEqual(out.target, "all")
        self.assertTrue(out.monitors["a"].online is False)
        self.assertTrue(out.monitors["b"].online is False)
        self.assertTrue(out.changed)

    def test_target_resets_when_selected_monitor_disappears(self):
        s = state({"a": view("a"), "b": view("b")}, target="b")
        out = plan_refresh(s, [monitor("a", 0)], lambda idx: 0)
        self.assertEqual(out.target, "all")
        self.assertTrue(any("disappeared" in w for w in out.warnings))

    def test_target_is_kept_when_selected_monitor_survives(self):
        s = state({"a": view("a"), "b": view("b")}, target="b")
        out = plan_refresh(s, [monitor("a", 0), monitor("b", 1)],
                           lambda idx: 0)
        self.assertEqual(out.target, "b")

    def test_two_new_monitors_get_their_own_reads(self):
        reads = []
        s = state({}, all_values=(60, 10, 50))
        out = plan_refresh(
            s, [monitor("a", 0), monitor("b", 1)],
            lambda idx: reads.append(idx) or (10 + idx))
        self.assertEqual(reads, [0, 1])
        self.assertEqual(out.monitors["a"].original, 10)
        self.assertEqual(out.monitors["b"].original, 11)
        self.assertEqual(out.added, ("a", "b"))

    def test_duplicate_new_keys_are_skipped_with_warning(self):
        s = state({})
        out = plan_refresh(
            s, [monitor("a", 0), monitor("a", 1)], lambda idx: 0)
        self.assertEqual(set(out.monitors), {"a"})
        self.assertTrue(any("duplicate" in w for w in out.warnings))

    def test_non_mapping_entries_do_not_delete_current_state(self):
        s = state({"a": view("a", (10, 20, 30), original=9)})
        out = plan_refresh(s, [None, "bad"], lambda idx: 0)
        self.assertFalse(out.changed)
        self.assertEqual(set(out.monitors), {"a"})
        self.assertEqual(out.monitors["a"].values, (10, 20, 30))
        self.assertTrue(any("non-mapping" in w for w in out.warnings))

    def test_entries_without_keys_do_not_delete_current_state(self):
        s = state({"a": view("a", original=9)})
        for bad in ([{}], [{"key": None}], [{"key": ""}]):
            out = plan_refresh(s, bad, lambda idx: 0)
            self.assertFalse(out.changed)
            self.assertEqual(set(out.monitors), {"a"})
            self.assertTrue(any("no valid monitors" in w
                                for w in out.warnings))

    def test_empty_originals_override_falls_back_to_view_original(self):
        s = state({"a": view("a", original=7)}, originals={})
        out = plan_refresh(s, [monitor("a", 0)], lambda idx: 99)
        self.assertEqual(out.originals["a"], 7)
        self.assertEqual(out.monitors["a"].original, 7)


class TestRefreshErrors(unittest.TestCase):
    def test_invalid_original_is_none_with_warning(self):
        s = state({"a": view("a", original=None)})
        out = plan_refresh(s, [monitor("a", 0)], lambda idx: 101)
        self.assertIsNone(out.monitors["a"].original)
        self.assertTrue(any("invalid" in w for w in out.warnings))

    def test_read_exception_is_none_with_warning(self):
        s = state({"a": view("a", original=None)})

        def read(idx):
            raise OSError("ddc hang")

        out = plan_refresh(s, [monitor("a", 0)], read)
        self.assertIsNone(out.monitors["a"].original)
        self.assertTrue(any("read failed" in w for w in out.warnings))
        self.assertEqual(out.reloaded, ("a",))

    def test_read_none_is_none_without_warning(self):
        s = state({"a": view("a", original=None)})
        out = plan_refresh(s, [monitor("a", 0)], lambda idx: None)
        self.assertIsNone(out.monitors["a"].original)
        self.assertFalse(any("invalid" in w for w in out.warnings))

    def test_string_original_is_coerced(self):
        s = state({"a": view("a", original=None)})
        out = plan_refresh(s, [monitor("a", 0)], lambda idx: "50")
        self.assertEqual(out.monitors["a"].original, 50)
        self.assertFalse(any("invalid" in w for w in out.warnings))

    def test_bad_string_original_is_none_with_warning(self):
        s = state({"a": view("a", original=None)})
        out = plan_refresh(s, [monitor("a", 0)], lambda idx: "bad")
        self.assertIsNone(out.monitors["a"].original)
        self.assertTrue(any("invalid" in w for w in out.warnings))

    def test_missing_index_is_not_read(self):
        reads = []
        s = state({"a": view("a", original=None)})
        out = plan_refresh(
            s, [{"key": "a", "sbc_index": None}],
            lambda idx: reads.append(idx) or 30)
        self.assertEqual(reads, [])
        self.assertIsNone(out.monitors["a"].original)
        self.assertEqual(out.reloaded, ())

    def test_bad_sbc_index_is_not_read(self):
        reads = []
        s = state({"a": view("a", original=None)})
        out = plan_refresh(
            s, [{"key": "a", "sbc_index": -1}],
            lambda idx: reads.append(idx) or 30)
        self.assertEqual(reads, [])
        self.assertIsNone(out.monitors["a"].original)
        self.assertEqual(out.reloaded, ())


class TestRefreshIdempotency(unittest.TestCase):
    def test_second_plan_after_outcome_reads_nothing(self):
        reads = []
        s = state({"a": view("a", original=15)})
        new = [monitor("a", 0), monitor("b", 1)]
        first = plan_refresh(s, new, lambda idx: reads.append(idx) or 20)
        self.assertEqual(reads, [1])
        second_input = RefreshInput(
            monitors={
                key: MonitorView(
                    key=m.key, values=m.values, dim=m.dim,
                    original=m.original)
                for key, m in first.monitors.items()
            },
            target=first.target,
            all_values=(80, 10, 50),
            originals=first.originals,
        )
        second = plan_refresh(second_input, new,
                              lambda idx: reads.append(idx) or 999)
        self.assertEqual(reads, [1])
        self.assertFalse(second.changed)
        self.assertEqual(
            {k: (v.values, v.dim, v.original)
             for k, v in second.monitors.items()},
            {k: (v.values, v.dim, v.original)
             for k, v in first.monitors.items()},
        )


if __name__ == "__main__":
    unittest.main()
