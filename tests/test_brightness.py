"""Tests for the pure brightness spring (phase 3)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_brightness import (  # noqa: E402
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


if __name__ == "__main__":
    unittest.main()
