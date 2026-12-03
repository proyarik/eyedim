"""Tests for the pure brightness spring (phase 3)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_brightness import advance_brightness, spring_step  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
