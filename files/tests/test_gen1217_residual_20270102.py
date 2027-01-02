"""Replay3 residual fixes, gen1217, 2 Jan 2027.

Replay3 validator rebuilt: R33 19 (15 plain Double Chance with
the margin removed implied already exact but the method stamp
cleared, 4 Double Chance and Total filed as plain cover),
R27 3 claimed mirror mismatch, release reconciliation
agreement_best_40 best40_probability_mismatch 1. Each test
names the producer cause. No validator is weakened.
"""
import copy
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import arbiter_producer  # noqa: E402
import claimed_probability  # noqa: E402
import goat_pricing  # noqa: E402
import leg_parity  # noqa: E402
import release_gates  # noqa: E402


def claimed(probability, market, specifier, outcome):
    return claimed_probability.build_claimed_probability(
        probability_fraction=probability, chosen_engine="oracle",
        identity={"event_id": "sr:1", "market": market,
                  "specifier": specifier, "outcome": outcome},
        board_date="2027-01-02", generation_id=None,
        generation_binding_limit="generation_not_minted_at_signing",
        signed_at_wat="2027-01-02T12:17:00+01:00",
        source_card_field="clean.probability",
        probability_source="oracle_p_stats",
        push_probability_fraction=0.0,
        odds_snapshot_id="bucket:abc123")


def apply_same_leg(row, final):
    result = {"fixtures": [{
        "event_id": "sr:1", "final_pick": final,
        "record": {"path": "deterministic"},
        "goat_card": {"leg": None, "decision": "pick", "core": {}},
        "oracle_card": {"leg": None, "decision": "pick",
                        "core": {"fair_probability": 0.603}},
        "engine_legs": {"goat": None, "oracle": None,
                        "agreement": {"exact": True}},
        "presentation": {}}]}
    return arbiter_producer.apply_to_verdicts(result, [row])[0]


def final_pick(market, specifier, outcome, odds, probability,
               market_id):
    return {
        "event_id": "sr:1", "market": market,
        "specifier": specifier, "outcome": outcome,
        "odds": odds, "probability": probability,
        "chosen_engine": "oracle", "source": "arbiter_final",
        "slip_score": 80, "tags": [], "market_id": market_id,
        "booking_identity_fault": None,
        "odds_snapshot_id": "bucket:abc123",
        "odds_source": "bookie:event",
        "lower_bound_ev": -0.05, "lb_ev": -0.05,
        "lb_basis": "push_included_v2", "p_push": 0.0,
        "claimed_probability": claimed(
            probability, market, specifier, outcome),
        "claimed_probability_status": "present",
        "claimed_probability_reason": None,
    }


class DoubleChancePricingProofTest(unittest.TestCase):
    def test_repair_stamps_devig_key_for_shipped_pick(self):
        # Repair priced the cover from the actual triple but
        # left the board leg de-vig key in place, so the stale
        # key clearer then wiped the fresh method stamp.
        row = {
            "eventId": "sr:1", "verdict": "SELECTION",
            "market": "Double Chance", "specifier": "",
            "outcome": "Home or Draw", "market_id": "10",
            "market_family": "double_chance", "odds": 1.14,
            "c_hat": 80.0373, "raw_prob": 80.0373,
            "implied_prob": 87.7, "p_push_pct": 0.0,
            "devig_pick_key": ["2nd Half - Double Chance",
                               "Home or Draw", "85", "", 1.16],
            "devig_method_live": "shin",
        }
        out = goat_pricing.repair_verdict_pricing(
            row, dc_odds={"1X": 1.14, "12": 1.25, "X2": 1.98})
        self.assertEqual(out["devig_method_live"],
                         "dc_margin_removed")
        self.assertEqual(
            out["devig_pick_key"],
            ["Double Chance", "Home or Draw", "10", "", 1.14])
        self.assertAlmostEqual(out["implied_prob"], 80.3937,
                               places=3)

    def test_stale_clearer_keeps_proven_dc_pricing(self):
        # Fifteen replay3 covers carried dc_odds and the exact
        # margin removed implied, method dc_margin_removed,
        # beside the superseded board leg key. Clearing the
        # method made R33 fail a priced claim. The triple
        # proves the pricing, so the key restamps to the
        # shipped pick. Oracle slipPolicy carries marketFair
        # as the de-vigged fair chance and null when unknown;
        # proven fair proof stands, unproven clears.
        row = {
            "market": "Double Chance", "outcome": "Home or Draw",
            "market_id": "10", "specifier": "", "odds": 1.14,
            "implied_prob": 80.3937,
            "dc_odds": {"1X": 1.14, "12": 1.25, "X2": 1.98},
            "devig_pick_key": ["2nd Half - Double Chance",
                               "Home or Draw", "85", "", 1.16],
            "devig_method_live": "dc_margin_removed",
            "devig_stale_cleared": "pick changed at Arbiter final",
        }
        self.assertFalse(
            arbiter_producer._clear_stale_devig(row))
        self.assertEqual(row["devig_method_live"],
                         "dc_margin_removed")
        self.assertEqual(
            row["devig_pick_key"],
            ["Double Chance", "Home or Draw", "10", "", 1.14])
        self.assertNotIn("devig_stale_cleared", row)

    def test_stale_clearer_still_clears_unproven_dc(self):
        # Same shape, implied not the margin removed cover:
        # no proof, the clear stands exactly as before.
        row = {
            "market": "Double Chance", "outcome": "Home or Draw",
            "market_id": "10", "specifier": "", "odds": 1.14,
            "implied_prob": 87.7193,
            "dc_odds": {"1X": 1.14, "12": 1.25, "X2": 1.98},
            "devig_pick_key": ["2nd Half - Double Chance",
                               "Home or Draw", "85", "", 1.16],
            "devig_method_live": "dc_margin_removed",
        }
        self.assertTrue(
            arbiter_producer._clear_stale_devig(row))
        self.assertIsNone(row["devig_method_live"])
        self.assertNotIn("devig_pick_key", row)


class SameLegClaimedMirrorTest(unittest.TestCase):
    def test_oracle_same_leg_restamps_mirrors_and_claims(self):
        # Qilwah shape: both engines picked Over 2.5 at 1.58,
        # Arbiter signed the Oracle 60.3103 percent claim, the
        # board mirrors stayed at the GOAT 54.3 percent because
        # the signed odds equalled the row odds and the odds
        # restamp returned early. R27 claimed mirror mismatch.
        row = {
            "eventId": "sr:1", "home": "Home FC",
            "away": "Away FC", "verdict": "SELECTION",
            "market": "Over/Under", "specifier": "total=2.5",
            "outcome": "Over 2.5", "market_id": "18",
            "market_family": "totals", "family": "totals",
            "odds": 1.58, "confidence": 54.3, "c_hat": 54.3,
            "confidence_calibrated": 54.3, "raw_prob": 59.3,
            "implied_prob": 60.3, "value_edge": -6.0,
            "raw_edge": -1.0, "claimed_raw_edge_pts": -1.0,
            "edge_live_pts": -1.0, "ev_value": -14.2,
            "ev_printed_pts": -14.2, "negative_ev": True,
            "p_win_pct": 54.3, "p_push_pct": 0.0,
            "p_lose_pct": 45.7, "slip_eligible": True,
            "gate_labels": ["negative_ev"],
            "ranking_penalty_pts": 25.0,
            "combined_score": 60.0,
            "kickoff_wat": "2027-01-02T18:00:00+01:00",
            "evaluated_families": {
                "totals": {"selected": True, "reason": "x"}},
        }
        final = final_pick("Over/Under", "total=2.5",
                           "Over 2.5", 1.58, 0.603103, "18")
        out = apply_same_leg(copy.deepcopy(row), final)
        for key in ("confidence", "c_hat",
                    "confidence_calibrated", "p_win_pct",
                    "raw_prob"):
            self.assertAlmostEqual(out[key], 60.3103, places=4,
                                   msg=key)
        self.assertAlmostEqual(
            out["ev_value"], 60.3103 * 1.58 - 100.0, places=3)
        self.assertAlmostEqual(out["value_edge"], 0.0103,
                               places=3)
        self.assertAlmostEqual(out["raw_edge"], 0.0103,
                               places=3)
        self.assertTrue(
            out["claimed_probability_conflict"]["conflict"])

    def test_compound_dc_family_reconciles_on_same_leg(self):
        # Four replay3 Double Chance and Total finals kept the
        # double_chance family stamp on the same leg path, so
        # R33 and R25 judged a compound outcome as a plain
        # cover. Family is a function of market identity.
        row = {
            "eventId": "sr:1", "home": "Home FC",
            "away": "Away FC", "verdict": "SELECTION",
            "market": "Double Chance & Total",
            "specifier": "total=1.5",
            "outcome": "Home/Away & Over 1.5",
            "market_id": "547",
            "market_family": "double_chance",
            "family": "double_chance",
            "odds": 1.71, "confidence": 59.7, "c_hat": 59.7,
            "confidence_calibrated": 59.7, "raw_prob": 59.7,
            "implied_prob": 58.5, "value_edge": 1.2,
            "raw_edge": 1.2, "ev_value": 2.1,
            "p_win_pct": 59.7, "p_push_pct": 0.0,
            "slip_eligible": True, "gate_labels": [],
            "kickoff_wat": "2027-01-02T18:00:00+01:00",
            "evaluated_families": {
                "double_chance": {"selected": True,
                                  "reason": "Selected: x."},
                "result_and_totals": {"selected": False,
                                      "reason": "Not selected."}},
        }
        final = final_pick("Double Chance & Total", "total=1.5",
                           "Home/Away & Over 1.5", 1.71, 0.597,
                           "547")
        out = apply_same_leg(copy.deepcopy(row), final)
        self.assertEqual(out["market_family"],
                         "result_and_totals")
        self.assertEqual(out["family"], "result_and_totals")
        self.assertTrue(
            out["evaluated_families"]["result_and_totals"]
            ["selected"])
        self.assertFalse(
            out["evaluated_families"]["double_chance"]
            ["selected"])


class Best40AgreementProbabilityTest(unittest.TestCase):
    def test_parity_binds_claimed_not_stale_verdict_claim(self):
        # Braintree shape: agreement leg probability is the
        # Oracle 0.855428, raw_prob carried it, then parity
        # bound the exact signed leg to the verdict c_hat
        # 86.9, the GOAT number, and release reconciliation
        # failed best40_probability_mismatch. The signed
        # claimed probability is the one claim.
        leg = {
            "eventId": "sr:1", "event_id": "sr:1",
            "market": "Away O/U", "specifier": "total=0.5",
            "outcome": "Over 0.5", "market_id": "20",
            "odds": 1.1, "raw_prob": 85.5428,
            "confidence": 85.5428, "c_hat": 85.5428,
            "confidence_calibrated": 85.5428,
            "probability": 0.855428,
            "goat_probability": 0.869,
            "oracle_probability": 0.855428,
            "engine_origin": "agreement",
            "sourced_from": "best40:agreement",
            "implied_prob": 88.9, "ev_value": -5.9,
            "lb_ev": -0.15, "lower_bound_ev": -0.15,
            "lb_basis": "push_included_v2", "p_push": 0.0,
            "p_push_pct": 0.0,
        }
        verdict = {
            "eventId": "sr:1", "verdict": "SELECTION",
            "market": "Away O/U", "specifier": "total=0.5",
            "outcome": "Over 0.5", "market_id": "20",
            "odds": 1.1, "confidence": 86.9, "c_hat": 86.9,
            "arbiter_final": True,
            "confidence_calibrated": 86.9, "raw_prob": 86.9,
            "arbiter": {
                "chosen_engine": "oracle",
                "claimed_probability": claimed(
                    0.855428, "Away O/U", "total=0.5",
                    "Over 0.5"),
                "engine_legs": {
                    "goat": {"market": "Away O/U",
                             "specifier": "total=0.5",
                             "outcome": "Over 0.5",
                             "market_id": "20", "odds": 1.1,
                             "probability": 0.869},
                    "oracle": {"market": "Away O/U",
                               "specifier": "total=0.5",
                               "outcome": "Over 0.5",
                               "market_id": "20", "odds": 1.1,
                               "probability": 0.855428},
                },
            },
        }
        leg_parity.stamp_parity(leg, verdict)
        for key in ("raw_prob", "confidence", "c_hat",
                    "confidence_calibrated"):
            self.assertAlmostEqual(leg[key], 85.5428, places=4,
                                   msg=key)
        self.assertEqual(
            release_gates.best40_leg_reconciliation(
                leg, verdict, category="agreement_best_40"),
            [])


if __name__ == "__main__":
    unittest.main()
