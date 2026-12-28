"""Failing-first tests for the endpoint pipeline wiring guard.

The 28 December 2026 shape must refuse: attach written before the
MSport and consensus producers. The lawful shape must pass: producers,
then attach, then census, with every zero-consumption family carrying
a named lawful unavailable reason.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import endpoint_pipeline_wiring as wiring


def _touch(folder, name, stamp):
    path = os.path.join(folder, name)
    with open(path, "w") as handle:
        handle.write("{}")
    os.utime(path, (stamp, stamp))


class StageOrderTest(unittest.TestCase):
    def test_attach_before_producers_refuses_by_name(self):
        with tempfile.TemporaryDirectory() as folder:
            _touch(folder, "restored_endpoint_inputs.json", 100)
            _touch(folder, "restored_endpoint_coverage.json", 200)
            _touch(folder, "msport_comparison.json", 300)
            _touch(folder, "consensus.json", 400)
            _touch(folder, "endpoint_consumption_census.json", 500)
            result = wiring.check_stage_order(folder)
            self.assertFalse(result["ok"])
            self.assertTrue(any("re-attach owed" in r
                                for r in result["refusals"]))

    def test_lawful_order_passes(self):
        with tempfile.TemporaryDirectory() as folder:
            _touch(folder, "restored_endpoint_inputs.json", 100)
            _touch(folder, "msport_comparison.json", 200)
            _touch(folder, "consensus.json", 300)
            _touch(folder, "restored_endpoint_coverage.json", 400)
            _touch(folder, "endpoint_consumption_census.json", 500)
            self.assertTrue(wiring.check_stage_order(folder)["ok"])

    def test_missing_artefacts_refuse_by_name(self):
        with tempfile.TemporaryDirectory() as folder:
            result = wiring.check_stage_order(folder)
            self.assertFalse(result["ok"])
            self.assertEqual(len(result["refusals"]), 5)


class CensusVerdictTest(unittest.TestCase):
    def test_silent_zero_refuses(self):
        verdict = {"families": [{"family": "sky_news", "consumed": 0}]}
        self.assertFalse(wiring.check_census_verdict(verdict)["ok"])

    def test_named_unavailable_passes(self):
        verdict = {"families": [
            {"family": "ai_mode", "consumed": 0,
             "unavailable_reason": "captcha blocked route"},
            {"family": "sky_news", "consumed": 12}]}
        self.assertTrue(wiring.check_census_verdict(verdict)["ok"])


if __name__ == "__main__":
    unittest.main()
