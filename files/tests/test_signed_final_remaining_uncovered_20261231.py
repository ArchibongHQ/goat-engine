"""Remaining uncovered signed finals, 31 Dec 2026 board.

Three named residuals from the exact-final hybrid fix:
a nonsenior final below the clean floor deadlocked between
seniority routing and Lottery only, a thin handicap final
fenced by a 1X2 placeholder suppression that never priced
its market, and a GG/NG final whose signed lower bound
carried an impossible push and split from the builder leg.
No fence is lowered: each final reaches a lawful home or
the named Lottery fence exception on one lb basis.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import goat_pricing as gp
import leg_parity as parity
import slip_builder


def _cfg():
    return slip_builder.load_config(os.path.join(
        os.path.dirname(__file__), "..", "slips_config.json"))


def _cats(cfg):
    return {c["name"]: c for c in cfg["categories"]}


class RemainingUncovered(unittest.TestCase):
    def test_nonsenior_below_floor_final_reaches_lottery(self):
        row = {
            "eventId": "sr:match:73928224",
            "home": "Central Coast Mariners",
            "away": "Melbourne City FC",
            "league": "A-League, Women", "level": "Women",
            "verdict": "SELECTION", "arbiter_final": True,
            "market": "Home O/U", "specifier": "total=0.5",
            "outcome": "Over 0.5", "odds": 1.44,
            "confidence": 64.9, "c_hat": 64.9,
            "confidence_calibrated": 64.9, "raw_prob": 64.9,
            "implied_prob": 62.5, "lb_ev": -0.2327,
            "lower_bound_ev": -0.2327,
            "lb_basis": "push_included_v2", "p_push": 0.0,
            "thin_data": False, "ev_value": -6.5, "odds_age_hours": 0.0,
            "evidence_verdict": "SUPPORTED",
            "arbiter": {"chosen_engine": "goat", "final_pick": {
                "event_id": "sr:match:73928224",
                "market": "Home O/U", "specifier": "total=0.5",
                "outcome": "Over 0.5", "odds": 1.44,
                "probability": 0.649, "lb_ev": -0.2327,
                "lower_bound_ev": -0.2327,
                "lb_basis": "push_included_v2", "p_push": 0.0}},
        }
        cfg = _cfg()
        refusals = slip_builder._exact_leg_refusals(
            "lottery_ticket", _cats(cfg)["lottery_ticket"],
            slip_builder._exact_final_leg(row), row, cfg, None)
        self.assertEqual(refusals, [])

    def test_uniform_1x2_placeholder_does_not_suppress_handicap(self):
        row = {
            "verdict": "SELECTION", "market": "Handicap",
            "market_family": "asian_handicap",
            "specifier": "hcp=-6.5", "outcome": "Away (+6.5)",
            "odds": 1.22, "c_hat": 78.3946, "raw_prob": 78.3946,
            "implied_prob": 76.6284, "p_push_pct": 0.0,
            "slip_eligible": True,
            "evaluated_families": {"1x2": {"reason":
                "margin-removed implied H 34.0% / D 34.0% / "
                "A 34.0%. Not offered."}},
        }
        repaired = gp.repair_verdict_pricing(row)
        self.assertFalse(repaired["edge_suppressed"])
        self.assertTrue(repaired["slip_eligible"])
        self.assertIsNotNone(repaired["ev_value"])

    def test_stored_uniform_suppression_clears_on_exact_final(self):
        row = {
            "eventId": "sr:match:72522264",
            "home": "The New Saints FC", "away": "Holywell Town",
            "league": "Cymru Premier", "level": "Senior",
            "verdict": "SELECTION", "arbiter_final": True,
            "market": "Handicap", "market_family": "asian_handicap",
            "specifier": "hcp=-6.5", "outcome": "Away (+6.5)",
            "odds": 1.22, "confidence": 78.3946,
            "c_hat": 78.3946, "confidence_calibrated": 78.3946,
            "raw_prob": 78.3946, "implied_prob": 76.6284,
            "lb_ev": -0.1646, "lower_bound_ev": -0.1646,
            "lb_basis": "push_included_v2", "p_push": 0.0,
            "thin_data": True, "edge_suppressed": True,
            "edge_suppressed_reason": "uniform_implied_placeholder",
            "slip_eligible": False,
            "slip_ineligible_reason":
                "edge suppressed: uniform_implied_placeholder",
            "ev_value": None, "value_edge": None, "raw_edge": None,
            "evidence_verdict": "SUPPORTED", "odds_age_hours": 0.0,
            "arbiter": {"chosen_engine": "oracle", "final_pick": {
                "event_id": "sr:match:72522264",
                "market": "Handicap", "specifier": "hcp=-6.5",
                "outcome": "Away (+6.5)", "odds": 1.22,
                "probability": 0.783946, "lb_ev": -0.1646,
                "lower_bound_ev": -0.1646,
                "lb_basis": "push_included_v2", "p_push": 0.0}},
        }
        leg = slip_builder._exact_final_leg(row)
        self.assertFalse(leg.get("edge_suppressed"))
        self.assertIsNot(leg.get("slip_eligible"), False)
        self.assertIsNotNone(leg.get("ev_value"))
        cfg = _cfg()
        homes = [name for name, cat in _cats(cfg).items()
                 if not slip_builder._exact_leg_refusals(
                     name, cat, slip_builder._exact_final_leg(row),
                     row, cfg, None)]
        self.assertTrue(homes)

    def test_gg_final_lb_basis_one_number_no_impossible_push(self):
        row = {
            "eventId": "sr:match:77756500",
            "home": "Pyramids FC",
            "away": "National Bank of Egypt SC",
            "league": "Egypt Cup", "level": "Senior",
            "verdict": "SELECTION", "arbiter_final": True,
            "market": "GG/NG", "specifier": "", "outcome": "Yes",
            "odds": 2.05, "confidence": 39.7, "c_hat": 55.5,
            "confidence_calibrated": 55.5, "raw_prob": 44.5,
            "implied_prob": 43.2, "lb_ev": -0.1704,
            "lb_basis": "push_included_v2", "p_push": 0.201,
            "thin_data": True, "ev_value": 33.9,
            "evidence_verdict": "SUPPORTED",
            "arbiter": {"chosen_engine": "goat", "final_pick": {
                "event_id": "sr:match:77756500",
                "market": "GG/NG", "specifier": "",
                "outcome": "Yes", "odds": 2.05,
                "probability": 0.397, "lb_ev": -0.1867,
                "lower_bound_ev": -0.1867,
                "lb_basis": "push_included_v2", "p_push": 0.201}},
        }
        leg = slip_builder._exact_final_leg(row)
        # Signed probability stands, push a GG market cannot
        # pay is zero, and lb_ev is the one compute_lb number
        # on that basis, never the point-EV signed stamp.
        self.assertAlmostEqual(leg["confidence"], 39.7, places=1)
        self.assertAlmostEqual(leg["c_hat"], 39.7, places=1)
        self.assertEqual(leg.get("p_push"), 0.0)
        expected = parity.compute_lb(leg)["lb_ev"]
        self.assertAlmostEqual(leg["lb_ev"], expected, places=4)
        self.assertAlmostEqual(
            leg["lower_bound_ev"], leg["lb_ev"], places=6)


if __name__ == "__main__":
    unittest.main()
