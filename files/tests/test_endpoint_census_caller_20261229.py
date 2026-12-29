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
import hashlib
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
VERDICT = {"eventId": "sr:match:900001", "generation_id": "gen-test-1",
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

    def seed(self, verdicts=None, events=None, envelope=None):
        # The real verdicts envelope shape: no top level generation
        # field, generation identity lives on the verdict rows.
        rows = [VERDICT] if verdicts is None else verdicts
        write(self.folder, "events.json",
              [EVENT] if events is None else events)
        doc = {"date": "2026-12-29", "run": "main",
               "generated_at_utc": "2026-12-29T00:00:00Z",
               "fixture_universe_event_ids": [EVENT["eventId"]],
               "verdicts": rows}
        if envelope:
            doc.update(envelope)
        write(self.folder, "verdicts.json", doc)
        # Producer artefacts bound to the exact events bytes, as the
        # unavailable-reasons producer writes them before census.
        write(self.folder, "endpoint_unavailable_reasons.json", {})
        raw = Path(self.folder, "events.json").read_bytes()
        write(self.folder, "endpoint_unavailable_reasons_report.json",
              {"events_sha256": hashlib.sha256(raw).hexdigest()})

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

    def test_real_envelope_without_expected_generation_refuses(self):
        self.seed()
        result = caller.run_endpoint_census(self.folder)
        self.assertFalse(result["ok"])
        self.assertTrue(any("expected generation identity" in r
                            for r in result["refusals"]))
        self.assertFalse(
            Path(self.folder, "endpoint_consumption_census.json").exists())

    def test_row_without_generation_refuses_by_name(self):
        row = {k: v for k, v in VERDICT.items() if k != "generation_id"}
        self.seed(verdicts=[row])
        result = caller.run_endpoint_census(
            self.folder, expected_generation_id="gen-test-1")
        self.assertFalse(result["ok"])
        self.assertTrue(any("verdict rows carry no" in r
                            for r in result["refusals"]))

    def test_rows_disagreeing_on_generation_refuse(self):
        other = dict(EVENT, eventId="sr:match:900002")
        row2 = dict(VERDICT, eventId="sr:match:900002",
                    generation_id="gen-test-2")
        self.seed(verdicts=[VERDICT, row2], events=[EVENT, other],
                  envelope={"fixture_universe_event_ids":
                            [EVENT["eventId"], "sr:match:900002"]})
        result = caller.run_endpoint_census(
            self.folder, expected_generation_id="gen-test-1")
        self.assertFalse(result["ok"])
        self.assertTrue(any("generation binding conflict" in r
                            for r in result["refusals"]))

    def test_envelope_generation_disagreeing_with_rows_refuses(self):
        self.seed(envelope={"generation_id": "gen-other"})
        result = caller.run_endpoint_census(
            self.folder, expected_generation_id="gen-test-1")
        self.assertFalse(result["ok"])
        self.assertTrue(any("envelope" in r for r in result["refusals"]))

    def test_duplicate_events_refuse_by_name(self):
        self.seed(events=[EVENT, dict(EVENT)])
        result = caller.run_endpoint_census(
            self.folder, expected_generation_id="gen-test-1")
        self.assertFalse(result["ok"])
        self.assertTrue(any("event identity duplicate" in r
                            for r in result["refusals"]))
        self.assertFalse(
            Path(self.folder, "endpoint_consumption_census.json").exists())

    def test_malformed_and_missing_event_identity_refuse(self):
        self.seed(events=["not-a-record", {"home": "No identity"}])
        result = caller.run_endpoint_census(
            self.folder, expected_generation_id="gen-test-1")
        self.assertFalse(result["ok"])
        self.assertTrue(any("event row malformed" in r
                            for r in result["refusals"]))
        self.assertTrue(any("event identity missing" in r
                            for r in result["refusals"]))

    def test_verdict_outside_events_refuses_by_name(self):
        row = dict(VERDICT, eventId="sr:match:999999")
        self.seed(verdicts=[row])
        result = caller.run_endpoint_census(
            self.folder, expected_generation_id="gen-test-1")
        self.assertFalse(result["ok"])
        self.assertTrue(any("fixture population mismatch" in r
                            for r in result["refusals"]))

    def test_universe_mismatch_refuses_by_name(self):
        self.seed(envelope={"fixture_universe_event_ids":
                            ["sr:match:900001", "sr:match:900777"]})
        result = caller.run_endpoint_census(
            self.folder, expected_generation_id="gen-test-1")
        self.assertFalse(result["ok"])
        self.assertTrue(any("fixture universe" in r
                            for r in result["refusals"]))

    def test_stale_reasons_report_hash_refuses(self):
        self.seed()
        write(self.folder, "endpoint_unavailable_reasons_report.json",
              {"events_sha256": "0" * 64})
        result = caller.run_endpoint_census(
            self.folder, expected_generation_id="gen-test-1")
        self.assertFalse(result["ok"])
        self.assertTrue(any("events_sha256 mismatch" in r
                            for r in result["refusals"]))
        self.assertFalse(
            Path(self.folder, "endpoint_consumption_census.json").exists())

    def test_malformed_unavailable_family_shape_refuses(self):
        self.seed()
        write(self.folder, "endpoint_unavailable_reasons.json",
              {caller.FAMILY_WRAPPERS[0].FAMILY: ["not-a-mapping"]})
        result = caller.run_endpoint_census(
            self.folder, expected_generation_id="gen-test-1")
        self.assertFalse(result["ok"])
        self.assertTrue(any("unavailable reasons artefact shape" in r
                            for r in result["refusals"]))


    def test_cli_exits_nonzero_on_refusal(self):
        self.assertEqual(caller.main([self.folder]), 2)


if __name__ == "__main__":
    unittest.main()
