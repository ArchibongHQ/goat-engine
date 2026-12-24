"""Phase 0 slice 1 (15 Dec 2026 board audit): one probability truth.

Golden fixtures are the exact shipped fields from the 15 Dec revised
board for the three fixtures Peter flagged. c_hat is the only printed
confidence; EV, value edge, rationale and ranking recompute from
c_hat plus the push split. The board gate FAILs (never label-WARNs)
on confidence fields differing over 1 point, an EV basis mismatch,
or a shipped c_hat of 0.
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate
import coherence_gate
import doctrine
import leg_parity

ZARAGOZA = {
    "verdict": "SELECTION", "home": "Real Zaragoza", "away": "Barcelona",
    "eventId": "golden-zaragoza", "market": "Double Chance & Total",
    "outcome": "Home/Draw & Over 4.5", "market_family": "result_and_totals",
    "odds": 39.0, "raw_prob": 3.6, "implied_prob": 2.2743676149863714,
    "confidence": 0.0, "c_hat": 0.0, "confidence_calibrated": 84.0,
    "c_hat_value_prob": 0.0, "value_edge": -2.3, "raw_edge": 1.3,
    "ev_value": 40.4, "p_push": 0.0, "thin_data": True,
    "gate_labels": ["negative_value_edge", "below_confidence_floor"],
}
PETERBOROUGH = {
    "verdict": "SELECTION", "home": "Peterborough United",
    "away": "Notts County", "eventId": "golden-peterborough",
    "market": "Handicap", "outcome": "Away (+1.0)",
    "market_family": "asian_handicap", "odds": 1.32, "raw_prob": 74.7,
    "implied_prob": 71.42857142857143, "confidence": 64.4, "c_hat": 64.4,
    "confidence_calibrated": 90.0, "c_hat_value_prob": 74.7,
    "value_edge": 3.3, "raw_edge": 3.3, "ev_value": 5.6,
    "p_push": 0.2063, "p_win": 0.6438, "thin_data": False,
    "gate_labels": ["audit_unverifiable"],
}
ALVECHURCH = {
    "verdict": "SELECTION", "home": "Alvechurch", "away": "Leighton Town",
    "eventId": "golden-alvechurch", "market": "Double Chance",
    "outcome": "Home or Draw", "market_family": "double_chance",
    "odds": 1.11, "raw_prob": 75.7, "implied_prob": 82.60849970706205,
    "confidence": 75.7, "c_hat": 75.7, "confidence_calibrated": 52.3,
    "c_hat_value_prob": 75.7, "value_edge": -6.9, "raw_edge": -6.9,
    "ev_value": -16.0, "p_push": 0.0, "thin_data": False,
    "gate_labels": ["negative_value_edge", "negative_ev"],
}
GOLDEN = (ZARAGOZA, PETERBOROUGH, ALVECHURCH)


class TestGoldenNormalise(unittest.TestCase):
    def test_zaragoza_ev_recomputes_from_c_hat_zero(self):
        v = copy.deepcopy(ZARAGOZA)
        coherence_gate.normalise(v)
        self.assertEqual(v["c_hat"], 0.0)
        self.assertEqual(v["confidence"], 0.0)
        self.assertEqual(v["confidence_calibrated"], 0.0)
        # Raw basis printed +40.4; c_hat basis is -100.
        self.assertEqual(v["ev_value"], -100.0)
        self.assertEqual(v["value_edge"], -2.3)
        self.assertEqual(v["ev_basis"], "c_hat_plus_push")
        text = coherence_gate.regenerate_rationale(v)
        self.assertIn("Confidence (c_hat) 0.0%", text)
        self.assertIn("EV -100.0 pts (c_hat plus push split)", text)

    def test_peterborough_push_split_ev_from_c_hat(self):
        v = copy.deepcopy(PETERBOROUGH)
        coherence_gate.normalise(v)
        self.assertEqual(v["c_hat"], 64.4)
        self.assertEqual(v["confidence"], 64.4)
        self.assertEqual(v["confidence_calibrated"], 64.4)
        # 64.4 * 1.32 + 20.6 push - 100 = +5.6.
        self.assertEqual(v["ev_value"], 5.6)
        self.assertEqual(v["value_edge"], 3.3)
        self.assertEqual(coherence_gate.probability_truth_violations(v), [])

    def test_alvechurch_single_confidence(self):
        v = copy.deepcopy(ALVECHURCH)
        coherence_gate.normalise(v)
        self.assertEqual(v["c_hat"], 75.7)
        self.assertEqual(v["confidence_calibrated"], 75.7)
        self.assertEqual(v["ev_value"], -16.0)
        self.assertEqual(v["value_edge"], -6.9)
        self.assertEqual(coherence_gate.probability_truth_violations(v), [])


class TestGateFailsBoard(unittest.TestCase):
    def test_shipped_golden_boards_fail_truth_gate(self):
        for golden in GOLDEN:
            v = copy.deepcopy(golden)
            viols = coherence_gate.probability_truth_violations(v)
            self.assertIn("confidence_field_mismatch", viols, v["home"])
        z = coherence_gate.probability_truth_violations(
            copy.deepcopy(ZARAGOZA))
        self.assertIn("ev_basis_mismatch", z)
        self.assertIn("c_hat_zero_shipped", z)

    def test_truth_violations_fail_even_when_labelled(self):
        for golden in GOLDEN:
            v = copy.deepcopy(golden)
            v["gate_labels"] = list(v["gate_labels"]) + \
                coherence_gate.probability_truth_violations(v)
            findings = board_gate.reason_findings([v])
            fails = [m for sev, m in findings if sev == "FAIL"]
            self.assertTrue(
                any("confidence_field_mismatch" in m for m in fails),
                (v["home"], findings))
        v = copy.deepcopy(ZARAGOZA)
        coherence_gate.normalise(v)
        v["gate_labels"] = ["c_hat_zero_shipped", "below_confidence_floor"]
        fails = [m for sev, m in board_gate.reason_findings([v])
                 if sev == "FAIL"]
        self.assertTrue(any("c_hat_zero_shipped" in m for m in fails), fails)

    def test_sub_one_percent_confidence_is_percent_not_fraction(self):
        # Besiktas v Eskisehirspor, 24 Dec 2026: confidence 0.7
        # means 0.7 percent. Reading it as a 70 percent fraction
        # invented an ev_basis_mismatch board failure.
        v = {"confidence": 0.7, "c_hat": 0.7,
             "confidence_calibrated": 0.7, "odds": 24.0,
             "ev_value": -83.2, "raw_prob": 5.7,
             "push_split_known": True, "p_push_pct": 0.0}
        self.assertEqual(
            coherence_gate.probability_truth_violations(v), [])
        leg = dict(v, lb_chance=0.007, lb_ev=-0.832, p_push=0.0)
        self.assertEqual(
            leg_parity.leg_probability_truth_violations(leg), [])

    def test_legacy_fraction_confidence_is_named_not_converted(self):
        # Legacy row: 0.7 was stamped as a fraction meaning
        # 70 percent, and EV proves that reading. Percent is
        # the board contract now, so name the migration defect
        # instead of silently converting or reading 0.7 percent.
        v = {"confidence": 0.7, "c_hat": 0.7,
             "confidence_calibrated": 0.7, "odds": 1.5,
             "ev_value": 5.0, "raw_prob": 72.0,
             "push_split_known": True, "p_push_pct": 0.0}
        self.assertIn(
            "confidence_fraction_scale_legacy",
            coherence_gate.probability_truth_violations(v))
        leg = dict(v, lb_chance=0.65, lb_ev=-0.025, p_push=0.0)
        self.assertIn(
            "confidence_fraction_scale_legacy",
            leg_parity.leg_probability_truth_violations(leg))

    def test_one_point_tolerance(self):
        v = copy.deepcopy(ALVECHURCH)
        v["confidence_calibrated"] = 76.7  # exactly 1.0 over c_hat
        self.assertNotIn("confidence_field_mismatch",
                         coherence_gate.probability_truth_violations(v))
        v["confidence_calibrated"] = 76.8
        self.assertIn("confidence_field_mismatch",
                      coherence_gate.probability_truth_violations(v))


class TestRankingRecomputes(unittest.TestCase):
    def test_candidate_ev_uses_c_hat_not_raw(self):
        leg = copy.deepcopy(ZARAGOZA)
        self.assertEqual(coherence_gate.candidate_ev(leg), -100.0)
        # No c_hat yet: thin discount still applies before ranking.
        cand = {"market": "Double Chance & Total",
                "outcome": "Home/Draw & Over 4.5", "odds": 39.0,
                "raw_prob": 3.6, "implied_prob": 2.27, "thin_data": True}
        self.assertEqual(coherence_gate.candidate_ev(cand), -100.0)

    def test_leg_labels_reprice_stale_ev(self):
        leg = copy.deepcopy(ZARAGOZA)
        labels = coherence_gate.leg_labels(leg)
        self.assertEqual(leg["ev_value"], -100.0)
        self.assertIn("negative_ev", labels)
        self.assertIn("below_confidence_floor", labels)

    def test_doctrine_ranking_uses_c_hat(self):
        leg = {"odds": 2.0, "c_hat": 10.0, "confidence": 90.0,
               "raw_prob": 90.0, "implied_prob": 50.0}
        self.assertAlmostEqual(doctrine.point_ev(leg), -0.8)
        self.assertLess(doctrine.ev_lower_bound(leg), 0.0)


if __name__ == "__main__":
    unittest.main()
