#!/usr/bin/env python3
"""Lane 1178 synthetic proof for census crash shapes.

Malformed top-level input shapes refuse by name with no
traceback, grant no credit, and keep closes Issue 5 false and
ship permission false. Lane 1171 blocking finding.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import aimode_consumption_census as acc  # noqa: E402
from test_lane1130_xg_breach_evaluator_20261226 import (
    PROOF_EVENTS, lawful)  # noqa: E402


def alarm_codes(census):
    return [a["code"] for a in census["alarms"]]


class MalformedBuilderInputTest(unittest.TestCase):
    def assert_refused(self, census, name):
        self.assertFalse(census["passed"], name)
        self.assertIn("aimode_malformed_input", alarm_codes(census),
                      name)
        self.assertTrue(any(
            name in a["message"] for a in census["alarms"]), name)
        # No credit: no field carries any consumed count.
        self.assertEqual(
            sum(f["consumed"] for f in census["fields"]), 0, name)
        verdict = census["breach_evaluation"]
        self.assertFalse(verdict["closes_issue_5"], name)
        self.assertFalse(verdict["ship_permission"], name)
        self.assertEqual(verdict["breach_consumed"], 0, name)

    def test_records_integer_and_float_refuse_by_name(self):
        for bad in (7, 7.5, "records", True):
            census = acc.build_aimode_consumption_census(records=bad)
            self.assert_refused(census, "records")

    def test_verdicts_and_events_integer_refuse_by_name(self):
        for name in ("verdicts", "events"):
            census = acc.build_aimode_consumption_census(
                records=[lawful("Home FC", "sr:1", 1.62)],
                **{name: 7})
            self.assert_refused(census, name)

    def test_slips_and_summary_malformed_refuse_by_name(self):
        for name, bad in (("slips", 7), ("summary", 7),
                          ("summary", "summary")):
            census = acc.build_aimode_consumption_census(
                records=[lawful("Home FC", "sr:1", 1.62)],
                **{name: bad})
            self.assert_refused(census, name)

    def test_lawful_shapes_still_build(self):
        census = acc.build_aimode_consumption_census(
            records=[lawful("Home FC", "sr:1", 1.62)],
            verdicts=[], events=PROOF_EVENTS, slips=[], summary={})
        self.assertEqual(census["fields"][0]["consumed"], 1)
        empty = acc.build_aimode_consumption_census()
        self.assertTrue(empty["passed"])


class MalformedFormatterCensusTest(unittest.TestCase):
    def test_breach_block_malformed_census_refuses_by_name(self):
        for bad in (7, "census", ["census"], 7.5, True):
            lines = acc.format_aimode_entry_breach_block(bad)
            face = "\n".join(lines)
            self.assertIn("aimode_malformed_input", face, bad)
            self.assertIn("closes Issue 5 false", face, bad)
            self.assertIn("ship permission false", face, bad)
            self.assertIn("Evaluator failed", face, bad)

    def test_census_formatter_malformed_census_refuses_by_name(self):
        for bad in (7, "census", ["census"], 7.5, True):
            lines = acc.format_aimode_consumption_census(bad)
            face = "\n".join(lines)
            self.assertIn("aimode_malformed_input", face, bad)
            self.assertIn("no consumption count is claimed", face,
                          bad)
            self.assertIn("closes Issue 5 false", face, bad)
            self.assertIn("ship permission false", face, bad)

    def test_html_renderers_malformed_census_refuse_by_name(self):
        for bad in (7, "census", ["census"]):
            face = acc.render_aimode_consumption_html(bad)
            self.assertIn("aimode_malformed_input", face, bad)
            self.assertIn("no consumption count is claimed", face,
                          bad)
            appendix = acc.render_provenance_appendix_html(bad)
            self.assertIn("aimode_malformed_input", appendix, bad)

    def test_none_census_still_lawful_absence(self):
        face = "\n".join(acc.format_aimode_consumption_census(None))
        self.assertIn("no consumption count is claimed", face)
        self.assertNotIn("aimode_malformed_input", face)
        block = "\n".join(acc.format_aimode_entry_breach_block(None))
        self.assertIn("beside breach 0", block)


if __name__ == "__main__":
    unittest.main()
