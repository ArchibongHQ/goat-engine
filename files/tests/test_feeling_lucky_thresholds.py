"""Feeling Lucky thresholds approved 16 Dec 2026: edge>=5,
confidence>=65, combined>=55, point EV>0, lb_ev>=-0.20, cap 8."""
import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import build_feeling_lucky as fl  # noqa: E402

CFG = {"global": {"eligibility": {}}}
AS_OF = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def leg(home, **kw):
    v = {"verdict": "SELECTION", "home": home, "away": "B",
         "league": "Test League", "market": "Over 2.5",
         "outcome": "Yes", "market_family": "totals", "odds": 1.9,
         "value_edge": 5.0, "confidence": 65, "combined_score": 55,
         "ev_value": 0.1, "lb_ev": -0.20,
         "kickoff_wat": "2026-12-10T20:00:00+00:00",
         "goal_verifier": {"action": "KEEP",
                           "evidence_audit": {"verdict": "SUPPORTED"}}}
    v.update(kw)
    return v


class ThresholdTests(unittest.TestCase):
    def test_boundary_leg_qualifies(self):
        legs, _ = fl.select_legs([leg("Edge")], CFG, AS_OF)
        self.assertEqual([v["home"] for v in legs], ["Edge"])

    def test_each_gate_excludes(self):
        cases = [
            (leg("E", value_edge=4.9), "edge_below_5"),
            (leg("C", confidence=64), "confidence_below_65"),
            (leg("S", combined_score=54), "combined_below_55"),
            (leg("V", ev_value=0), "point_ev_not_positive"),
            (leg("V2", ev_value=None), "point_ev_not_positive"),
            (leg("L", lb_ev=-0.21), "lb_ev_below_-0.20"),
        ]
        for v, reason in cases:
            legs, ex = fl.select_legs([v], CFG, AS_OF)
            self.assertEqual(legs, [], reason)
            self.assertEqual(ex.get(reason), 1, reason)

    def test_missing_lb_ev_passes_but_is_recorded(self):
        # lb_ev is stamped only on some boards; the backtest packet
        # basis treats a missing stamp as pass, never as a value.
        legs, ex = fl.select_legs([leg("M", lb_ev=None)], CFG, AS_OF)
        self.assertEqual(len(legs), 1)
        self.assertEqual(ex.get("lb_ev_missing_passed"), 1)

    def test_cap_is_eight_ranked_by_edge(self):
        vs = [leg(f"T{i}", value_edge=5.0 + i) for i in range(12)]
        legs, _ = fl.select_legs(vs, CFG, AS_OF)
        self.assertEqual(len(legs), 8)
        self.assertEqual(legs[0]["home"], "T11")
        self.assertEqual(legs[-1]["home"], "T4")

    def test_coherence_fence_excludes_price_mismatch(self):
        # Live fence ported 20 Dec 2026: a 250.00 leg cannot carry
        # 65.1 percent confidence or 33.0 percent implied.
        v = leg("Mismatch", odds=250.0, confidence=65.1,
                implied_prob=33.0)
        legs, ex = fl.select_legs([v], CFG, AS_OF)
        self.assertEqual(legs, [])
        self.assertEqual(ex.get("coherence_price_mismatch"), 1)

    def test_coherence_fence_excludes_implied_mismatch_alone(self):
        # Confidence within 25 points of price, implied more than
        # 5 points above price implied: still excluded.
        v = leg("Implied", odds=2.0, confidence=70,
                implied_prob=56.0)
        legs, ex = fl.select_legs([v], CFG, AS_OF)
        self.assertEqual(legs, [])
        self.assertEqual(ex.get("coherence_price_mismatch"), 1)

    def test_coherence_fence_passes_coherent_leg(self):
        v = leg("Coherent", odds=1.9, confidence=65,
                implied_prob=52.0)
        legs, ex = fl.select_legs([v], CFG, AS_OF)
        self.assertEqual([x["home"] for x in legs], ["Coherent"])
        self.assertNotIn("coherence_price_mismatch", ex)

    def test_constants(self):
        self.assertEqual((fl.EDGE_MIN, fl.CONF_MIN, fl.COMBINED_MIN,
                          fl.MAX_LEGS), (5.0, 65, 55, 8))


if __name__ == "__main__":
    unittest.main()
