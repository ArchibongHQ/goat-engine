#!/usr/bin/env python3
"""Endpoint census caller: named refusals, generation bound artefact.

Purpose: prove the caller runs all thirteen family wrappers over a
run folder, writes the census bound to the board generation, and
refuses by name instead of shipping a silent zero.
Inputs: synthetic run folders in a temporary directory only.
Outputs: pass or fail only. No network, booking or cron change.
Failure behaviour: a clean check on an empty, missing, duplicate or
generation mismatched population fails this suite by name.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

FILES = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FILES))

import endpoint_census_caller as caller  # noqa: E402

EVENT = {"eventId": "sr:match:900001", "home": "Synthetic Home",
         "away": "Synthetic Away", "league": "Synthetic League"}
VERDICT = {"eventId": "sr:match:900001",
           "selection": {"market": "1X2", "outcome": "Home"}}


def write(folder, name, payload):
    """Write one synthetic JSON artefact into the run folder."""
    Path(folder, name).write_text(json.dumps(payload), encoding="utf-8")


class EndpointCensusCallerTest(unittest.TestCase):
    """The caller never reads a broken population as a clean census."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def seed(self, verdicts=None, events=None):
        write(self.folder, "events.json",
              [EVENT] if events is None else events)
        write(self.folder, "verdicts.json",
              {"generation_id": "gen-test-1", "board_date": "2026-12-29",
               "verdicts": [VERDICT] if verdicts is None else verdicts})

    def test_missing_artefacts_refuse_and_write_nothing(self):
        result = caller.run_endpoint_census(self.folder)
        self.assertFalse(result["ok"])
        self.assertTrue(any("events.json" in r
                            for r in result["refusals"]))
        self.assertFalse(
            Path(self.folder, "endpoint_consumption_census.json").exists())

    def test_empty_population_refuses_by_name(self):
        self.seed(verdicts=[], events=[])
        result = caller.run_endpoint_census(self.folder)
        self.assertFalse(result["ok"])
        self.assertTrue(any("empty" in r for r in result["refusals"]))

    def test_generation_mismatch_refuses_and_writes_nothing(self):
        self.seed()
        result = caller.run_endpoint_census(
            self.folder, expected_generation_id="gen-other")
        self.assertFalse(result["ok"])
        self.assertTrue(any("generation binding mismatch" in r
                            for r in result["refusals"]))
        self.assertFalse(
            Path(self.folder, "endpoint_consumption_census.json").exists())

    def test_duplicate_verdict_identity_refuses(self):
        self.seed(verdicts=[VERDICT, dict(VERDICT)])
        result = caller.run_endpoint_census(self.folder)
        self.assertFalse(result["ok"])
        self.assertTrue(any("duplicate" in r for r in result["refusals"]))

    def test_silent_zero_writes_bound_census_and_refuses(self):
        self.seed()
        result = caller.run_endpoint_census(
            self.folder, expected_generation_id="gen-test-1")
        self.assertFalse(result["ok"])
        payload = json.loads(Path(
            self.folder, "endpoint_consumption_census.json").read_text(
                encoding="utf-8"))
        self.assertEqual(payload["generation_id"], "gen-test-1")
        self.assertEqual(len(payload["families"]), 13)
        self.assertTrue(all(row["consumed"] == 0
                            for row in payload["families"]))
        self.assertTrue(any("silent zero" in r or "unreconciled" in r
                            for r in result["refusals"]))

    def test_lawful_unavailable_everywhere_and_stage_order_pass(self):
        self.seed()
        unavailable = {}
        for wrapper in caller.FAMILY_WRAPPERS:
            code = next(iter(wrapper.LAWFUL_UNAVAILABLE))
            unavailable[wrapper.FAMILY] = {EVENT["eventId"]: code}
        write(self.folder, "endpoint_unavailable_reasons.json", unavailable)
        for name in ("restored_endpoint_inputs.json",
                     "msport_comparison.json", "consensus.json",
                     "restored_endpoint_coverage.json"):
            write(self.folder, name, {})
        result = caller.run_endpoint_census(
            self.folder, expected_generation_id="gen-test-1")
        self.assertTrue(result["ok"], result["refusals"])
        self.assertTrue(all(
            row["unavailable_reason"] for row in result["payload"]
            ["families"]))

    def test_cli_exits_nonzero_on_refusal(self):
        self.assertEqual(caller.main([self.folder]), 2)


if __name__ == "__main__":
    unittest.main()
