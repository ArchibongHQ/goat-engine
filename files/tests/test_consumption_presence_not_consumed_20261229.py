#!/usr/bin/env python3
"""Failing-first regression: presence is not consumption.

29 December 2026, Task 1. On main the restored endpoint
consumption ledger set consumed true whenever present was greater
than zero. A present record that no named reader read was reported
as consumed. These tests pin the corrected rule: consumed counts
only explicit reader evidence, affected counts only non-zero
contributions, audit-only families stay at zero, and present,
synthetic, failure and missing reconcile against eligible.

Every payload is synthetic. No network, booking, code or payment
path is touched. Run from files with pytest or unittest.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import restored_endpoint_families as ref  # noqa: E402

NOW = "2026-12-21T05:30:00+00:00"


def event(**kw):
    base = {"eventId": "sr:match:12345678", "home": "Alpha FC",
            "away": "Beta United", "league": "Synthetic League"}
    base.update(kw)
    return base


def record(family, **kw):
    base = {"eventId": "sr:match:12345678", "home": "Alpha FC",
            "away": "Beta United", "retrieved_at": NOW,
            "source": "synthetic lawful route",
            "value": {"note": "synthetic context"}}
    base.update(kw)
    return {family: [base]}


def entry(out, family):
    return [e for e in out["consumption_ledger"]
            if e["family"] == family][0]


class PresenceIsNotConsumedTests(unittest.TestCase):
    """One regression per presence-based consumed claim fixed."""

    def test_present_context_record_not_consumed(self):
        events = [event()]
        out = ref.attach_restored_context(
            events, record("espn_fixture_discovery"),
            retrieved_at=NOW)
        row = entry(out, "espn_fixture_discovery")
        self.assertEqual(row["present"], 1)
        self.assertEqual(row["consumed"], 0)
        self.assertEqual(row["affected"], 0)
        self.assertEqual(row["unread"], 1)

    def test_present_audit_role_not_consumed(self):
        events = [event()]
        out = ref.attach_restored_context(
            events, record("gemini_odds_gap_fill",
                           value={"lean": "home"}),
            retrieved_at=NOW)
        row = entry(out, "gemini_odds_gap_fill")
        self.assertEqual(row["role"], "audit")
        self.assertEqual((row["present"], row["consumed"],
                          row["affected"], row["unread"]),
                         (1, 0, 0, 1))
        self.assertEqual(
            events[0]["restored_decision_signal"]["contributions"], [])
        self.assertFalse(
            events[0]["restored_decision_signal"]["affects_selections"])

    def test_decision_family_read_by_named_reader_consumed(self):
        events = [event()]
        out = ref.attach_restored_context(
            events, record("betfair_exchange",
                           value={"lean": "home"}),
            retrieved_at=NOW)
        row = entry(out, "betfair_exchange")
        self.assertEqual((row["present"], row["consumed"],
                          row["affected"], row["unread"]),
                         (1, 1, 1, 0))
        self.assertEqual(row["consumed_basis"],
                         "rows read into decision contributions")

    def test_decision_family_zero_contribution_not_affected(self):
        events = [event()]
        out = ref.attach_restored_context(
            events,
            record("live_odds_consensus",
                   value={"market": "1X2",
                          "fair_probs": {"Home": 0.6}}),
            retrieved_at=NOW)
        row = entry(out, "live_odds_consensus")
        self.assertEqual((row["present"], row["consumed"],
                          row["affected"], row["unread"]),
                         (1, 1, 0, 0))
        signal = events[0]["restored_decision_signal"]
        self.assertEqual(signal["rows_read"], 1)
        self.assertFalse(signal["affects_selections"])

    def test_missing_and_failure_reconcile(self):
        events = [event()]
        out = ref.attach_restored_context(
            events,
            record("betfair_exchange", eventId="sr:match:999"),
            retrieved_at=NOW)
        row = entry(out, "betfair_exchange")
        self.assertEqual((row["present"], row["failure"],
                          row["missing"], row["consumed"]),
                         (0, 1, 0, 0))
        self.assertEqual(row["display"], "Not publicly available")

    def test_census_equations_hold_for_every_family(self):
        events = [event(), event(eventId="sr:match:2",
                                 home="Gamma", away="Delta")]
        records = record("betfair_exchange",
                         value={"lean": "home"})
        records.update(record("espn_fixture_discovery"))
        out = ref.attach_restored_context(events, records,
                                          retrieved_at=NOW)
        for row in out["consumption_ledger"]:
            self.assertEqual(
                row["present"] + row["synthetic"] +
                row["failure"] + row["missing"],
                row["eligible"])
            self.assertEqual(row["consumed"] + row["unread"],
                             row["present"])
            self.assertLessEqual(row["affected"], row["consumed"])

    def test_named_producer_and_evaluator_must_differ(self):
        for kwargs in ({"producer": ""}, {"evaluator": " "},
                       {"producer": "same", "evaluator": "SAME"}):
            with self.assertRaises(ValueError):
                ref.attach_restored_context(
                    [event()], {}, retrieved_at=NOW, **kwargs)


if __name__ == "__main__":
    unittest.main()
