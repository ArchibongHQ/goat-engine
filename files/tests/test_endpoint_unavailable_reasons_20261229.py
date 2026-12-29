#!/usr/bin/env python3
"""Endpoint unavailable-reasons producer: evidence only, no invention.

Purpose: prove codes derive only from recorded missing reasons,
identity mismatch and validation reasons stay unproven, absent
rows earn nothing, and refusals clear stale outputs.
Inputs: synthetic events in a temporary directory only.
Outputs: pass or fail only. No network, booking or cron change.
Failure behaviour: a code invented for an unproven shape fails
this suite by name.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

FILES = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FILES))

import endpoint_unavailable_reasons as producer  # noqa: E402
from endpoint_census_caller import FAMILY_WRAPPERS  # noqa: E402

EVENT_ID = "sr:match:900001"
NO_RECORD = "no lawful record acquired for this fixture yet"


def event(rows=None, event_id=EVENT_ID):
    """One synthetic event carrying the given family rows."""
    block = {}
    for wrapper in FAMILY_WRAPPERS:
        block[wrapper.FAMILY] = {
            "status": "missing", "value": None, "reason": NO_RECORD}
    if rows:
        block.update(rows)
    return {"eventId": event_id, "home": "Synthetic Home",
            "away": "Synthetic Away", "league": "Synthetic League",
            "restored_endpoint_context": block}


class DeriveTest(unittest.TestCase):
    """Only recorded lawful evidence earns a code."""

    def test_no_record_reason_codes_every_family(self):
        reasons, report = producer.derive_unavailable_reasons([event()])
        self.assertEqual(len(reasons), 13)
        for wrapper in FAMILY_WRAPPERS:
            self.assertEqual(
                reasons[wrapper.FAMILY],
                {EVENT_ID: "no_lawful_record_acquired"})
            self.assertIn("no_lawful_record_acquired",
                          wrapper.LAWFUL_UNAVAILABLE)
        self.assertEqual(report["coded_total"], 13)
        self.assertEqual(report["unproven_total"], 0)

    def test_family_specific_description_earns_its_code(self):
        wrapper = FAMILY_WRAPPERS[0]
        code, description = next(
            item for item in wrapper.LAWFUL_UNAVAILABLE.items()
            if item[0] != "no_lawful_record_acquired")
        rows = {wrapper.FAMILY: {"status": "missing", "value": None,
                                 "reason": description}}
        reasons, report = producer.derive_unavailable_reasons(
            [event(rows)])
        self.assertEqual(reasons[wrapper.FAMILY], {EVENT_ID: code})
        self.assertEqual(report["unproven_total"], 0)

    def test_identity_mismatch_and_validation_stay_unproven(self):
        first, second = FAMILY_WRAPPERS[0], FAMILY_WRAPPERS[1]
        rows = {
            first.FAMILY: {
                "status": "missing", "value": None,
                "reason": ("identity mismatch on Sportradar "
                           "event identifier")},
            second.FAMILY: {
                "status": "missing", "value": None,
                "reason": "provenance missing source"},
        }
        reasons, report = producer.derive_unavailable_reasons(
            [event(rows)])
        self.assertEqual(reasons[first.FAMILY], {})
        self.assertEqual(reasons[second.FAMILY], {})
        self.assertEqual(report["coded_total"], 11)
        self.assertEqual(report["unproven_total"], 2)
        named = {(row["family"], row["recorded_reason"])
                 for row in report["unproven"]}
        self.assertIn((first.FAMILY,
                       "identity mismatch on Sportradar "
                       "event identifier"), named)

    def test_absent_row_and_absent_block_earn_nothing(self):
        bare = {"eventId": EVENT_ID, "home": "Synthetic Home",
                "away": "Synthetic Away",
                "league": "Synthetic League"}
        reasons, report = producer.derive_unavailable_reasons([bare])
        self.assertTrue(all(not row for row in reasons.values()))
        self.assertEqual(report["unproven_total"], 13)
        partial = event()
        del partial["restored_endpoint_context"][
            FAMILY_WRAPPERS[0].FAMILY]
        reasons, report = producer.derive_unavailable_reasons([partial])
        self.assertEqual(reasons[FAMILY_WRAPPERS[0].FAMILY], {})
        self.assertEqual(report["unproven_total"], 1)

    def test_present_row_earns_no_entry_null_stays_unproven(self):
        first, second = FAMILY_WRAPPERS[0], FAMILY_WRAPPERS[1]
        rows = {
            first.FAMILY: {"status": "present",
                           "value": {"identity_cross_check": "yes"},
                           "reason": None},
            second.FAMILY: {"status": "present", "value": None,
                            "reason": None},
        }
        reasons, report = producer.derive_unavailable_reasons(
            [event(rows)])
        self.assertEqual(reasons[first.FAMILY], {})
        self.assertEqual(reasons[second.FAMILY], {})
        self.assertEqual(
            report["families"][first.FAMILY]["present"], 1)
        self.assertEqual(report["unproven_total"], 1)

    def test_simulated_fixture_is_skipped(self):
        simulated = event()
        simulated["restored_endpoint_context"] = {
            "status": "excluded_simulated_fixture",
            "reason": "simulated fixtures never enter the board"}
        reasons, report = producer.derive_unavailable_reasons(
            [simulated])
        self.assertTrue(all(not row for row in reasons.values()))
        self.assertEqual(report["skipped_simulated"], 1)
        self.assertEqual(report["unproven_total"], 0)

    def test_malformed_populations_refuse_by_name(self):
        for bad in ([], "not-a-list", ["not-a-record"],
                    [{"home": "No identity"}],
                    [event(), event()]):
            with self.assertRaises(ValueError):
                producer.derive_unavailable_reasons(bad)

    def test_padded_identity_refuses_by_name(self):
        # A padded identity coded under its raw key would never
        # match the clean census lookup, and stripping it could
        # collide two rows under one key, so it refuses instead.
        for padded in (" " + EVENT_ID, EVENT_ID + " ",
                       "\t" + EVENT_ID + "\n"):
            with self.assertRaises(ValueError) as caught:
                producer.derive_unavailable_reasons(
                    [event(event_id=padded)])
            self.assertIn("whitespace padded", str(caught.exception))
        with self.assertRaises(ValueError):
            producer.derive_unavailable_reasons(
                [event(), event(event_id=" " + EVENT_ID)])

    def test_overlong_reason_capped_in_report_earns_no_code(self):
        first = FAMILY_WRAPPERS[0]
        rows = {first.FAMILY: {"status": "missing", "value": None,
                               "reason": "x" * 100000}}
        reasons, report = producer.derive_unavailable_reasons(
            [event(rows)])
        self.assertEqual(reasons[first.FAMILY], {})
        self.assertEqual(report["unproven_total"], 1)
        recorded = report["unproven"][0]["recorded_reason"]
        self.assertEqual(len(recorded), producer.MAX_REASON_CHARS)
        self.assertEqual(recorded, "x" * producer.MAX_REASON_CHARS)


class RunProducerTest(unittest.TestCase):
    """The written mapping is census shaped and stale proof."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write_events(self, events):
        (self.folder / "events.json").write_text(
            json.dumps(events), encoding="utf-8")

    def test_written_mapping_feeds_family_census_as_lawful(self):
        self.write_events([event()])
        result = producer.run_producer(str(self.folder))
        self.assertTrue(result["ok"], result["refusals"])
        written = json.loads(
            (self.folder / producer.REASONS_NAME).read_text(
                encoding="utf-8"))
        report = json.loads(
            (self.folder / producer.REPORT_NAME).read_text(
                encoding="utf-8"))
        self.assertEqual(report["coded_total"], 13)
        self.assertTrue(report["events_sha256"])
        wrapper = FAMILY_WRAPPERS[0]
        census = wrapper.census(
            [event()], verdicts_by_event_id={},
            unavailable_by_event=written[wrapper.FAMILY])
        self.assertEqual(census["counts"]["lawful_unavailable"], 1)
        self.assertEqual(census["counts"]["unreconciled"], 0)

    def test_refusal_clears_stale_outputs_and_writes_nothing(self):
        for name in (producer.REASONS_NAME, producer.REPORT_NAME):
            (self.folder / name).write_text("{}", encoding="utf-8")
        result = producer.run_producer(str(self.folder))
        self.assertFalse(result["ok"])
        self.assertTrue(any("events.json" in refusal
                            for refusal in result["refusals"]))
        for name in (producer.REASONS_NAME, producer.REPORT_NAME):
            self.assertFalse((self.folder / name).exists())

    def test_cli_exits_nonzero_on_refusal(self):
        self.assertEqual(producer.main([str(self.folder)]), 2)


if __name__ == "__main__":
    unittest.main()
