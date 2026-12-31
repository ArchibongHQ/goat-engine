"""Send-back 1305 G1: odds preflight threshold fails closed.

Failing-first regressions against head e19c4eff. Missing, zero, negative
or non-numeric odds_age_slip_reprice_hours disabled the stale check and
let stale odds reach judge routing. Every invalid threshold must stop by
named reason with codes zero and no judge spend; a lawful threshold still
passes fresh odds and refuses stale odds as needs_odds_refresh.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import arbiter_producer as producer
import arbiter_producers
import oracle_adapter
import release_gates


def row(age=1.0):
    kickoff = datetime.now(producer.WAT) + timedelta(hours=4)
    return {
        "eventId": "sr:match:1", "home": "Home FC", "away": "Away FC",
        "league": "Premier League", "level": "Senior",
        "kickoff_wat": kickoff.isoformat(), "verdict": "SELECTION",
        "market": "Over/Under", "specifier": "total=1.5",
        "outcome": "Over 1.5", "odds": 1.40, "confidence": 72.0,
        "raw_prob": 72, "implied_prob": 64.0, "combined_score": 60.0,
        "value_edge": 8.0, "ev_value": 0.8, "lb_ev": 0.05,
        "thin_data": False, "slip_eligible": True,
        "gate_labels": ["clean"], "data_score_published": 65,
        "odds_retrieved_at": "2026-12-31T09:00:00+00:00",
        "odds_age_hours": age,
        "evaluated_families": {"totals": {"best_line": {
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": 1.40, "confidence": 72.0,
            "combined_score": 60.0, "implied_prob": 64.0}}},
    }


def cfg(threshold):
    return {"thresholds": {"odds_age_slip_reprice_hours": threshold}}


class _ExplodingChecker(object):
    called = 0

    def __call__(self, *args, **kwargs):
        type(self).called += 1
        raise AssertionError("judge checker must not be called")


class ThresholdFailClosedTests(unittest.TestCase):
    def test_missing_zero_negative_non_numeric_fail_closed_named(self):
        cases = (
            ("missing", {}, "threshold_missing"),
            ("zero", cfg(0), "threshold_not_positive"),
            ("negative", cfg(-4), "threshold_not_positive"),
            ("non_numeric", cfg("four"), "threshold_non_numeric"),
        )
        for label, config, reason in cases:
            with self.assertRaises(producer.NeedsOddsRefresh) as caught:
                producer.odds_refresh_preflight([row(age=0.5)], cfg=config)
            details = caught.exception.details
            self.assertEqual(details.get("reason"), reason, label)
            self.assertEqual(details.get("codes"), 0, label)
            self.assertIn(reason, str(caught.exception), label)

    def test_build_with_missing_threshold_stops_before_judge(self):
        _ExplodingChecker.called = 0
        no_pick = [{
            "status": "no_bet", "chosen": None,
            "no_bet_reason": "no pick", "reason": "no pick",
            "story_scores": {}, "story_unscored": {}, "coverage": {},
            "stats_src": None, "fixture_class": "senior",
            "priced_market_keys": [], "missing_features": [],
            "warnings": [], "oracle_version": oracle_adapter.ORACLE_VERSION}]
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "verdicts.json"), "w",
                      encoding="utf-8") as fh:
                json.dump({"verdicts": [row(age=0.5)]}, fh)
            with mock.patch.object(
                    release_gates, "load_config",
                    return_value={"thresholds": {}}), \
                    mock.patch.object(
                        arbiter_producers.oracle_adapter,
                        "run_oracle_many", return_value=no_pick):
                with self.assertRaises(producer.NeedsOddsRefresh) as caught:
                    producer.build(run, checker=_ExplodingChecker())
        self.assertEqual(caught.exception.details.get("reason"),
                         "threshold_missing")
        self.assertEqual(caught.exception.details.get("codes"), 0)
        self.assertNotIn("codes.json", os.listdir(run)
                         if os.path.isdir(run) else [])
        self.assertEqual(_ExplodingChecker.called, 0)

    def test_lawful_threshold_passes_fresh_and_refuses_stale(self):
        report = producer.odds_refresh_preflight(
            [row(age=1.0)], cfg=cfg(4))
        self.assertEqual(report["stale_count"], 0)
        self.assertEqual(report["threshold_hours"], 4.0)
        with self.assertRaises(producer.NeedsOddsRefresh) as caught:
            producer.odds_refresh_preflight([row(age=12.0)], cfg=cfg(4))
        self.assertIn("needs_odds_refresh", str(caught.exception))
        self.assertEqual(caught.exception.details["stale_count"], 1)
        self.assertEqual(caught.exception.details["codes"], 0)


if __name__ == "__main__":
    unittest.main()
