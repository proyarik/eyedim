"""Tests for the pure brightness spring (phase 3)."""

import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_brightness import (  # noqa: E402
    BrightnessWorker,
    VcpWriter,
    advance_brightness,
    restore_brightness,
    spring_step,
)


class TestSpringStep(unittest.TestCase):
    def test_exact_target_snaps(self):
        self.assertEqual(spring_step(50, 0, 50, 0.025, 7), (50.0, 0.0))

    def test_close_position_and_velocity_snap(self):
        self.assertEqual(spring_step(49.2, 2.5, 50, 0.025, 7), (50.0, 0.0))

    def test_moves_toward_target(self):
        p, v = spring_step(0, 0, 100, 1 / 40, 7)
        self.assertGreater(p, 0)
        self.assertGreater(v, 0)
        self.assertLess(p, 100)

    def test_converges_and_snaps(self):
        p, v = 0.0, 0.0
        for _ in range(500):
            p, v = spring_step(p, v, 100, 1 / 40, 7)
        self.assertEqual((p, v), (100.0, 0.0))

    def test_dt_is_clamped(self):
        a = spring_step(0, 0, 100, 1.0, 7)
        b = spring_step(0, 0, 100, 0.05, 7)
        self.assertAlmostEqual(a[0], b[0])
        self.assertAlmostEqual(a[1], b[1])


class TestAdvanceBrightness(unittest.TestCase):
    def test_snap_uses_new_position(self):
        # The old worker rounded the pre-step position (99), leaving the
        # hardware one step short after the spring had already snapped.
        value, p, v = advance_brightness(99.2, 2.5, 100, 1 / 40, 7)
        self.assertEqual(value, 100)
        self.assertEqual((p, v), (100.0, 0.0))

    def test_value_is_clamped(self):
        value, p, v = advance_brightness(0, 0, 100, 1 / 40, 7)
        self.assertGreaterEqual(value, 0)
        self.assertLessEqual(value, 100)
        self.assertGreater(p, 0)


class FakeLock:
    def __init__(self, available=True):
        self.available = available
        self.acquired = 0
        self.released = 0

    def acquire(self, timeout=None):
        if self.available:
            self.acquired += 1
            return True
        return False

    def release(self):
        self.released += 1


class TestRestoreBrightness(unittest.TestCase):
    def test_restores_all(self):
        calls = []
        lock = FakeLock()
        ok = restore_brightness(
            [("a", 0, 10), ("b", 1, 20)],
            lambda value, idx: calls.append((value, idx)),
            lock)
        self.assertTrue(ok)
        self.assertEqual(calls, [(10, 0), (20, 1)])
        self.assertEqual(lock.acquired, 2)
        self.assertEqual(lock.released, 2)

    def test_write_failure_returns_false_and_logs(self):
        logged = []
        lock = FakeLock()

        def write(value, idx):
            raise OSError("ddc")

        self.assertFalse(restore_brightness(
            [("a", 0, 10)], write, lock, logger=logged.append))
        self.assertTrue(logged)
        self.assertEqual(lock.released, 1)

    def test_busy_lock_returns_false(self):
        calls = []
        lock = FakeLock(available=False)
        self.assertFalse(restore_brightness(
            [("a", 0, 10)], lambda v, i: calls.append(v), lock))
        self.assertEqual(calls, [])
        self.assertEqual(lock.acquired, 0)

    def test_empty_plan_is_true(self):
        self.assertTrue(restore_brightness([], lambda v, i: None, FakeLock()))


class FakeDisplayLock:
    def __init__(self):
        self.acquired = 0
        self.released = 0

    def __enter__(self):
        self.acquired += 1
        return self

    def __exit__(self, *exc):
        self.released += 1
        return False


class FakeDxva2:
    def __init__(self, results):
        self.results = list(results)
        self.calls = []
        self.destroyed = []

    def SetVCPFeature(self, handle, code, value):
        self.calls.append((handle, code, value))
        return self.results.pop(0)

    def DestroyPhysicalMonitor(self, handle):
        self.destroyed.append(handle)


def wait_for(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return False


class TestVcpWriter(unittest.TestCase):
    def _writer(self, results, on_fail=None):
        self.dxva2 = FakeDxva2(results)
        self.lock = FakeDisplayLock()
        self.gamma = []
        writer = VcpWriter(
            7, on_fail or (lambda: None),
            dxva2=self.dxva2, display_lock=self.lock,
            gamma_restore=lambda: self.gamma.append(1),
            vcp_code=0x10, sleep=lambda _: None)
        return writer

    def test_writes_value_and_calls_gamma(self):
        writer = self._writer([True])
        writer.post(10)
        self.assertTrue(wait_for(lambda: writer.written == 10))
        writer.close()
        writer.thread.join(1)
        self.assertEqual(self.dxva2.calls, [(7, 0x10, 10)])
        self.assertEqual(self.gamma, [1])
        self.assertEqual(self.dxva2.destroyed, [7])
        self.assertGreaterEqual(self.lock.acquired, 1)

    def test_retries_before_success(self):
        writer = self._writer([False, False, True])
        writer.post(20)
        self.assertTrue(wait_for(lambda: writer.written == 20))
        writer.close()
        writer.thread.join(1)
        self.assertEqual(len(self.dxva2.calls), 3)

    def test_fail_after_retries(self):
        failed = threading.Event()
        writer = self._writer([False, False, False], failed.set)
        writer.post(20)
        self.assertTrue(failed.wait(2))
        writer.thread.join(1)
        self.assertEqual(len(self.dxva2.calls), 3)
        self.assertEqual(self.dxva2.destroyed, [7])

    def test_none_dxva2_calls_fail(self):
        failed = threading.Event()
        writer = VcpWriter(
            7, failed.set, dxva2=None, display_lock=FakeDisplayLock(),
            gamma_restore=lambda: None)
        self.assertTrue(failed.wait(2))
        writer.thread.join(1)

    def test_close_before_post_destroys(self):
        writer = self._writer([True])
        writer.close()
        writer.thread.join(1)
        self.assertEqual(self.dxva2.calls, [])
        self.assertEqual(self.dxva2.destroyed, [7])


class TestBrightnessWorker(unittest.TestCase):
    def _worker(self, targets, monitors, write=None):
        self.writes = []
        self.marks = []
        self.gamma = []
        self.opened = []
        self.closed = []
        self.stop = threading.Event()
        self.dirty = threading.Event()
        worker = BrightnessWorker(
            snapshot=lambda: (dict(targets), dict(monitors)),
            write_sbc=write or (lambda idx, value: self.writes.append(
                (idx, value))),
            open_writers=lambda on_fail: self.opened.append(on_fail) or None,
            close_writers=lambda writers: self.closed.append(writers),
            gamma_restore=lambda: self.gamma.append(1),
            mark_applied=lambda key, value: self.marks.append((key, value)),
            stop_event=self.stop,
            dirty_event=self.dirty,
            sbc_index=lambda monitor: monitor.get("sbc_index"),
            max_retries=0,
        )
        return worker

    def test_apply_hard_writes_and_marks(self):
        worker = self._worker(
            {"a": 50}, {"a": {"key": "a", "sbc_index": 0}})
        self.assertTrue(worker._apply_hard())
        self.assertEqual(self.writes, [(0, 50)])
        self.assertEqual(self.marks, [("a", 50)])
        self.assertEqual(self.gamma, [1])
        self.assertEqual(len(self.opened), 1)

    def test_apply_hard_failure_returns_false(self):
        def write(idx, value):
            raise OSError("ddc")

        worker = self._worker(
            {"a": 50}, {"a": {"key": "a", "sbc_index": 0}}, write)
        self.assertFalse(worker._apply_hard())
        self.assertEqual(self.marks, [])
        self.assertEqual(self.opened, [])

    def test_run_writes_and_stops(self):
        worker = self._worker(
            {"a": 100}, {"a": {"key": "a", "sbc_index": 0}})
        thread = worker.start()
        self.assertTrue(wait_for(lambda: self.writes))
        self.stop.set()
        self.dirty.set()
        thread.join(2)
        self.assertFalse(thread.is_alive())

    def test_stop_before_start(self):
        worker = self._worker(
            {"a": 100}, {"a": {"key": "a", "sbc_index": 0}})
        self.stop.set()
        thread = worker.start()
        thread.join(2)
        self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
