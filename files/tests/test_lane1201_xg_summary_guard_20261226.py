#!/usr/bin/env python3
"""Lane 1201 synthetic proof for the evaluator summary guard.

A summary outside record passed directly to
evaluate_aimode_entry_breach refuses by name, never passes as
absence. Absence stays lawful. Lane 1190 blocking finding.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_consumption_census as acc  # noqa: E402


class MalformedEvaluatorSummaryTest(unittest.TestCase):
    def assert_refused(self, verdict, shape):
        self.assertFalse(verdict["passed"], shape)
        codes = [f["code"] for f in verdict["findings"]]
        self.assertIn("BE1_malformed_breach_evidence", codes, shape)
        self.assertTrue(any(
            "summary" in f["message"]
            and "aimode_malformed_input" in f["message"]
            for f in verdict["findings"]), shape)
        self.assertFalse(verdict["closes_issue_5"], shape)
        self.assertFalse(verdict["ship_permission"], shape)
        self.assertEqual(verdict["breach_consumed"], 0, shape)

    def test_summary_integer_refuses_by_name(self):
        self.assert_refused(
            acc.evaluate_aimode_entry_breach(summary=1), "integer")

    def test_summary_string_refuses_by_name(self):
        self.assert_refused(
            acc.evaluate_aimode_entry_breach(summary="summary"),
            "string")

    def test_summary_true_refuses_by_name(self):
        self.assert_refused(
            acc.evaluate_aimode_entry_breach(summary=True), "true")

    def test_summary_list_holding_breach_evidence_refuses(self):
        self.assert_refused(
            acc.evaluate_aimode_entry_breach(
                summary=[{"entry_breach": True}]),
            "list")

    def test_absent_and_record_summary_stay_lawful(self):
        absent = acc.evaluate_aimode_entry_breach()
        self.assertTrue(absent["passed"])
        self.assertEqual(absent["findings"], [])
        record = acc.evaluate_aimode_entry_breach(summary={})
        self.assertTrue(record["passed"])
        self.assertEqual(record["findings"], [])


if __name__ == "__main__":
    unittest.main()
