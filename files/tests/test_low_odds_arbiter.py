"""Regression: near-certain short legs must not fill every slip.

On 20 Dec 2026 the fresh Arbiter board had 45 of 87 final picks
below 1.20 and every booked slip leg below 1.50. The cause was
scoring that rewarded raw chance. These tests pin the central-line
and value-aware ranking that replaced it. No odds floor is pinned:
a short leg still wins when it is the only offered leg.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_producer as producer
import arbiter_slips as slips


def cand(market, specifier, outcome, odds, confidence, family):
    return {"market": market, "specifier": specifier, "outcome": outcome,
            "odds": odds, "confidence": confidence, "family": family,
            "combined_score": 50, "implied_prob": round(100.0 / odds, 1)}


class LowOdds(unittest.TestCase):
    def test_oracle_prefers_central_line_over_near_certain_short(self):
        row = {"story_pick": {"family": "totals"},
               "evaluated_families": {
                   "totals": {"best_line": cand(
                       "Over/Under", "total=0.5", "Over 0.5", 1.03,
                       97.5, "totals")},
                   "goals": {"best_line": cand(
                       "Over/Under", "total=2.5", "Over 2.5", 1.62,
                       64.0, "totals")}}}
        cands = producer.candidates(row)
        offered = {(c["market"], c["specifier"], c["outcome"]): c["odds"]
                   for c in cands}
        pick = producer.oracle_pick(row, cands, offered)
        self.assertEqual(pick["outcome"], "Over 2.5")
        self.assertGreaterEqual(pick["odds"], 1.50)

    def test_short_leg_still_wins_when_only_offered(self):
        row = {"story_pick": {"family": "totals"},
               "evaluated_families": {
                   "totals": {"best_line": cand(
                       "Over/Under", "total=0.5", "Over 0.5", 1.03,
                       97.5, "totals")}}}
        cands = producer.candidates(row)
        offered = {(c["market"], c["specifier"], c["outcome"]): c["odds"]
                   for c in cands}
        pick = producer.oracle_pick(row, cands, offered)
        self.assertEqual(pick["odds"], 1.03)

    def test_slip_ranking_is_value_aware(self):
        def pick(event, odds, score, ev):
            return {"source": "arbiter_final", "event_id": event,
                    "market": "Over/Under", "specifier": "total=1.5",
                    "outcome": "Over 1.5", "odds": odds,
                    "probability": 0.7, "slip_score": score,
                    "lower_bound_ev": ev,
                    "tags": ["singles", "verified", "lottery", "goals",
                             "value", "ev_plus"]}
        short = pick("sr:1", 1.09, 90.4, -0.105)
        central = pick("sr:2", 1.62, 88.0, 0.02)
        ranked = slips._ranked([short, central])
        self.assertEqual(ranked[0]["event_id"], "sr:2")


if __name__ == "__main__":
    unittest.main()
