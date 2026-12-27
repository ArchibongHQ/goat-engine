"""Missing confidence must price at implied chance, never invent one half.

Arbiter slot 1: a GOAT row or story pick with no readable confidence
carries probability equal to the implied chance of its final signed
odds and stamps probability_source implied_fallback, so downstream
scoring can split it from measured confidence. Missing or non-numeric
implied odds also use the signed odds, and the producer carries the
fallback stamp onto the card unrelabelled.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import arbiter_producer as ap
import arbiter_producers as prod

NOW = 1797762000
CREATED = "2026-12-20T08:00:00+01:00"


def offered(market="1X2", spec="", outcome="Home", odds=2.5):
    return {(market, spec, outcome): odds}


class MissingConfidenceTests(unittest.TestCase):
    def test_row_absent_confidence_implied_fallback(self):
        row = {"market": "1X2", "outcome": "Home", "odds": 2.0}
        pick = ap.goat_pick(row, [], offered(odds=2.5))
        self.assertAlmostEqual(pick["probability"], 0.4)
        self.assertAlmostEqual(pick["implied_prob"], 0.4)
        self.assertEqual(pick["probability_source"], "implied_fallback")

    def test_story_absent_confidence_implied_fallback(self):
        row = {"story_pick": {"market": "1X2", "outcome": "Home",
                              "odds": 2.0, "story": "form"}}
        pick = ap.goat_pick(row, [], offered(odds=4.0))
        self.assertAlmostEqual(pick["probability"], 0.25)
        self.assertEqual(pick["probability_source"], "implied_fallback")

    def test_non_numeric_confidence_fallback(self):
        for bad in ("", "n/a", None):
            row = {"market": "1X2", "outcome": "Home", "odds": 2.0,
                   "confidence": bad}
            pick = ap.goat_pick(row, [], offered(odds=2.0))
            self.assertAlmostEqual(pick["probability"], 0.5)
            self.assertEqual(pick["probability_source"],
                             "implied_fallback")

    def test_measured_confidence_unchanged_verdict(self):
        row = {"market": "1X2", "outcome": "Home", "odds": 2.0,
               "confidence": 62}
        pick = ap.goat_pick(row, [], offered(odds=2.5))
        self.assertAlmostEqual(pick["probability"], 0.62)
        self.assertEqual(pick["probability_source"], "verdict")

    def test_stamp_survives_bucket_verdict(self):
        row = {"market": "1X2", "outcome": "Home", "odds": 2.0,
               "verdict": "SELECTION"}
        pick = ap.goat_pick(row, [], offered(odds=2.5))
        verdict = ap._bucket_verdict(row, pick, 0)
        self.assertEqual(
            verdict["analysis_pick"]["probability_source"],
            "implied_fallback")

    def test_missing_or_non_numeric_implied_odds_use_signed_odds(self):
        for bad in (None, "", "n/a"):
            row = {"market": "1X2", "outcome": "Home", "odds": 2.0,
                   "confidence": 62, "implied_prob": bad}
            pick = ap.goat_pick(row, [], offered(odds=2.5))
            self.assertAlmostEqual(pick["implied_prob"], 0.4)
            self.assertAlmostEqual(pick["probability"], 0.62)
            self.assertEqual(pick["probability_source"], "verdict")

    def test_story_implied_odds_use_signed_odds(self):
        row = {"story_pick": {"market": "1X2", "outcome": "Home",
                              "odds": 4.0, "story": "form"}}
        pick = ap.goat_pick(row, [], offered(odds=4.0))
        self.assertAlmostEqual(pick["implied_prob"], 0.25)
        self.assertAlmostEqual(pick["probability"], 0.25)

    def test_measured_probability_not_repriced_by_market_move(self):
        row = {"market": "1X2", "outcome": "Home", "odds": 2.0,
               "confidence": 62, "implied_prob": 0.6}
        pick = ap.goat_pick(row, [], offered(odds=2.5))
        self.assertAlmostEqual(pick["probability"], 0.62)
        self.assertAlmostEqual(pick["implied_prob"], 0.4)
        self.assertEqual(pick["probability_source"], "verdict")

    def test_producer_carries_implied_fallback_source(self):
        event = {
            "eventId": "sr:match:1", "home": "Home FC",
            "away": "Away FC", "league": "Test League",
            "kickoff_wat": "2026-12-20T15:00:00+01:00",
            "odds": {"markets": [{
                "name": "1X2", "specifier": "",
                "outcomes": {"Home": 2.5, "Draw": 3.4, "Away": 3.0}}]},
        }
        verdict = {
            "eventId": "sr:match:1",
            "analysis_pick": {"market": "1X2", "specifier": "",
                              "outcome": "Home", "odds": 2.5,
                              "confidence": 40.0,
                              "probability_source": "implied_fallback"},
            "one_engine": {"coverage": {"present": {
                "stats": True, "markets": True}}},
            "slip_eligible": True,
        }
        packet = prod.build_bucket([event], [verdict], CREATED)
        card = prod.produce_goat_card(packet, "sr:match:1", NOW)
        self.assertEqual(card["decision"], "pick")
        self.assertAlmostEqual(card["probability"], 0.4)
        self.assertEqual(card["core"]["probability_source"],
                         "implied_fallback")

    def test_neighbour_behaviours_unchanged(self):
        # Percent, clamp and boolean shapes belong to decisions 3
        # and 5; slot 1 must not move them.
        self.assertAlmostEqual(ap._prob(62), 0.62)
        self.assertAlmostEqual(ap._prob(150), 0.99)
        self.assertAlmostEqual(ap._prob(True), 0.99)


if __name__ == "__main__":
    unittest.main()
