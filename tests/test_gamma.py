"""Tests for gamma hardware application (phase 3)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_core import build_gamma_ramp  # noqa: E402
from eyedim_gamma import apply_gamma_pairs  # noqa: E402


class FakeGammaApi:
    def __init__(self, hdc=1, set_ok=True, create_error=None):
        self.hdc = hdc
        self.set_ok = set_ok
        self.create_error = create_error
        self.created = []
        self.ramps = []
        self.deleted = []

    def create_dc(self, device):
        self.created.append(device)
        if self.create_error is not None:
            raise self.create_error
        return self.hdc

    def set_ramp(self, hdc, ramp_bytes):
        self.ramps.append((hdc, ramp_bytes))
        return self.set_ok

    def delete_dc(self, hdc):
        self.deleted.append(hdc)


def monitor(key, device="DISPLAY1"):
    return {"key": key, "device": device}


class TestApplyGammaPairs(unittest.TestCase):
    def test_applies_only_matching_monitors(self):
        api = FakeGammaApi()
        apply_gamma_pairs(
            [monitor("a"), monitor("b")],
            {"b": (10, 20)},
            api)
        self.assertEqual(api.created, ["DISPLAY1"])
        self.assertEqual(len(api.ramps), 1)
        self.assertEqual(api.ramps[0][0], 1)
        self.assertEqual(api.ramps[0][1], build_gamma_ramp(10, 20))
        self.assertEqual(api.deleted, [1])

    def test_missing_pair_is_skipped(self):
        api = FakeGammaApi()
        apply_gamma_pairs([monitor("a")], {}, api)
        self.assertEqual(api.created, [])
        self.assertEqual(api.ramps, [])
        self.assertEqual(api.deleted, [])

    def test_null_dc_logs_and_skips(self):
        api = FakeGammaApi(hdc=None)
        logged = []
        apply_gamma_pairs([monitor("a")], {"a": (10, 20)}, api,
                          lambda key, msg: logged.append((key, msg)))
        self.assertEqual(api.ramps, [])
        self.assertEqual(api.deleted, [])
        self.assertEqual(logged[0][0], "a")
        self.assertIn("CreateDC", logged[0][1])

    def test_failed_ramp_logs_and_deletes(self):
        api = FakeGammaApi(set_ok=False)
        logged = []
        apply_gamma_pairs([monitor("a")], {"a": (10, 20)}, api,
                          lambda key, msg: logged.append((key, msg)))
        self.assertEqual(api.deleted, [1])
        self.assertEqual(logged[0][0], "a")
        self.assertIn("SetDeviceGammaRamp", logged[0][1])

    def test_exception_logs_and_deletes(self):
        api = FakeGammaApi(create_error=RuntimeError("boom"))
        logged = []
        apply_gamma_pairs([monitor("a")], {"a": (10, 20)}, api,
                          lambda key, msg: logged.append((key, msg)))
        self.assertEqual(api.deleted, [])
        self.assertIn("boom", logged[0][1])

    def test_rounds_pair_values(self):
        api = FakeGammaApi()
        apply_gamma_pairs([monitor("a")], {"a": (10.4, 20.6)}, api)
        self.assertEqual(api.ramps[0][1], build_gamma_ramp(10, 21))


if __name__ == "__main__":
    unittest.main()
