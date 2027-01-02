"""PR1341 review blocks, gen1217, 2 Jan 2027.

Three producer and validator causes, each named by the review.
One, the same leg claimed restamp wrote the signed cover chance
into p_win on a Double Chance leg, where p_win is the selected
side win split beside p_draw, so the split no longer summed to
the cover. Two, the stale de-vig clearer exemption and validator
R33 accepted a Double Chance triple whose cover odds were not
the shipped odds, so margin removed proof from another price
stood beside the shipped pick. Three, the board provenance
exemption validated a claimed probability against itself, so a
claim signed for another leg or another engine was exempt from
snapshot clearing. No validator is weakened.
"""
import copy
import os
import sys
import unittest
from datetime import datetime, timezone

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import arbiter_producer  # noqa: E402
import claimed_probability  # noqa: E402
import goat_pricing  # noqa: E402
import validate_board  # noqa: E402


def claimed(probability, market, specifier, outcome,
            engine="oracle", event_id="sr:1"):
    return claimed_probability.build_claimed_probability(
        probability_fraction=probability, chosen_engine=engine,
        identity={"event_id": event_id, "market": market,
                  "specifier": specifier, "outcome": outcome},
        board_date="2027-01-02", generation_id=None,
        generation_binding_limit="generation_not_minted_at_signing",
        signed_at_wat="2027-01-02T12:17:00+01:00",
        source_card_field="clean.probability",
        probability_source=("oracle_p_stats" if engine == "oracle"
                            else "verdict"),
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


def dc_row(**over):
    row = {
        "eventId": "sr:1", "home": "Home FC", "away": "Away FC",
        "verdict": "SELECTION", "market": "Double Chance",
        "specifier": "", "outcome": "Home or Draw",
        "market_id": "10", "market_family": "double_chance",
        "family": "double_chance", "odds": 1.14,
        "confidence": 80.0, "c_hat": 80.0,
        "confidence_calibrated": 80.0, "raw_prob": 80.0,
        "implied_prob": 80.3937, "value_edge": -0.3937,
        "raw_edge": -0.3937, "claimed_raw_edge_pts": -0.3937,
        "edge_live_pts": -0.3937, "ev_value": -8.8,
        "ev_printed_pts": -8.8, "negative_ev": True,
        "p_win": 0.55, "p_draw": 0.25, "p_win_pct": 80.0,
        "p_push_pct": 0.0, "p_lose_pct": 20.0,
        "dc_odds": {"1X": 1.14, "12": 1.25, "X2": 1.98},
        "devig_method_live": "dc_margin_removed",
        "devig_pick_key": ["Double Chance", "Home or Draw",
                           "10", "", 1.14],
        "slip_eligible": True, "gate_labels": ["negative_ev"],
        "combined_score": 60.0,
        "kickoff_wat": "2027-01-02T18:00:00+01:00",
        "evaluated_families": {
            "double_chance": {"selected": True, "reason": "x"}},
    }
    row.update(over)
    return row


class SameLegPWinSplitTest(unittest.TestCase):
    def test_dc_same_leg_keeps_side_split(self):
        # Both engines picked Home or Draw at 1.14. The board
        # split is home 55 percent and draw 25 percent, cover
        # 80 percent. The Arbiter signed the Oracle cover claim
        # of 82 percent. Mirrors move to 82, but p_win is the
        # home split, never the cover, so it stays 0.55 beside
        # p_draw 0.25 instead of corrupting the split to 0.82.
        out = apply_same_leg(
            dc_row(),
            final_pick("Double Chance", "", "Home or Draw",
                       1.14, 0.82, "10"))
        for key in ("confidence", "c_hat",
                    "confidence_calibrated", "p_win_pct",
                    "raw_prob"):
            self.assertAlmostEqual(out[key], 82.0, places=4,
                                   msg=key)
        self.assertAlmostEqual(out["p_win"], 0.55, places=6)
        self.assertAlmostEqual(out["p_draw"], 0.25, places=6)

    def test_dc_absent_split_stays_absent(self):
        # A bound combined cover row carries no split. Creating
        # p_win from the cover alone would ship a partial split,
        # one half recorded and one half missing.
        row = dc_row()
        del row["p_win"]
        del row["p_draw"]
        out = apply_same_leg(
            row,
            final_pick("Double Chance", "", "Home or Draw",
                       1.14, 0.82, "10"))
        self.assertNotIn("p_win", out)
        self.assertNotIn("p_draw", out)

    def test_dnb_same_leg_keeps_side_split(self):
        # Draw No Bet p_win is the selected side win split and
        # confidence is conditional on no draw, so the signed
        # conditional claim must not overwrite the split either.
        row = dc_row(
            market="Draw No Bet", outcome="Home",
            market_id="11", market_family="draw_no_bet",
            family="draw_no_bet", odds=1.8, confidence=70.0,
            c_hat=70.0, confidence_calibrated=70.0,
            raw_prob=70.0, implied_prob=55.6, value_edge=14.4,
            raw_edge=14.4, claimed_raw_edge_pts=14.4,
            edge_live_pts=14.4, ev_value=26.0,
            ev_printed_pts=26.0, negative_ev=False,
            p_win=0.56, p_draw=0.20, p_win_pct=70.0,
            p_push_pct=20.0, p_lose_pct=10.0,
            gate_labels=[],
            evaluated_families={
                "draw_no_bet": {"selected": True, "reason": "x"}})
        for key in ("dc_odds", "devig_method_live",
                    "devig_pick_key"):
            del row[key]
        out = apply_same_leg(
            row,
            final_pick("Draw No Bet", "", "Home", 1.8, 0.72,
                       "11"))
        self.assertAlmostEqual(out["confidence"], 72.0, places=4)
        self.assertAlmostEqual(out["p_win"], 0.56, places=6)
        self.assertAlmostEqual(out["p_draw"], 0.20, places=6)

    def test_totals_same_leg_restamps_p_win(self):
        # On a totals leg p_win is the selection chance itself,
        # so the signed claim restamps it with the mirrors.
        row = dc_row(
            market="Over/Under", specifier="total=2.5",
            outcome="Over 2.5", market_id="18",
            market_family="totals", family="totals", odds=1.58,
            confidence=54.3, c_hat=54.3,
            confidence_calibrated=54.3, raw_prob=54.3,
            implied_prob=60.3, value_edge=-6.0, raw_edge=-6.0,
            claimed_raw_edge_pts=-6.0, edge_live_pts=-6.0,
            ev_value=-14.2, ev_printed_pts=-14.2,
            p_win=0.543, p_win_pct=54.3, p_lose_pct=45.7,
            evaluated_families={
                "totals": {"selected": True, "reason": "x"}})
        del row["p_draw"]
        for key in ("dc_odds", "devig_method_live",
                    "devig_pick_key"):
            del row[key]
        out = apply_same_leg(
            row,
            final_pick("Over/Under", "total=2.5", "Over 2.5",
                       1.58, 0.603103, "18"))
        self.assertAlmostEqual(out["p_win"], 0.603103, places=6)


class DcTripleCoverOddsTest(unittest.TestCase):
    def _clearer_row(self, triple):
        fair = goat_pricing.dc_margin_removed_implied(
            triple["1X"], triple["12"], triple["X2"])
        return {
            "market": "Double Chance", "outcome": "Home or Draw",
            "market_id": "10", "specifier": "", "odds": 1.14,
            "implied_prob": round(fair["p_1x"] * 100.0, 4),
            "dc_odds": triple,
            "devig_pick_key": ["2nd Half - Double Chance",
                               "Home or Draw", "85", "", 1.16],
            "devig_method_live": "dc_margin_removed",
        }

    def test_clearer_rejects_triple_priced_at_other_odds(self):
        # The implied matches the triple margin removed fair
        # exactly, but the triple cover is 1.20 while the
        # shipped odds are 1.14. That proof priced another
        # price, so the stale key exemption must not stand.
        row = self._clearer_row(
            {"1X": 1.20, "12": 1.25, "X2": 1.98})
        self.assertTrue(
            arbiter_producer._clear_stale_devig(row))
        self.assertIsNone(row["devig_method_live"])
        self.assertNotIn("devig_pick_key", row)

    def test_clearer_keeps_triple_at_shipped_odds(self):
        row = self._clearer_row(
            {"1X": 1.14, "12": 1.25, "X2": 1.98})
        self.assertFalse(
            arbiter_producer._clear_stale_devig(row))
        self.assertEqual(row["devig_method_live"],
                         "dc_margin_removed")
        self.assertEqual(
            row["devig_pick_key"],
            ["Double Chance", "Home or Draw", "10", "", 1.14])

    def _validator_row(self, triple):
        fair = goat_pricing.dc_margin_removed_implied(
            triple["1X"], triple["12"], triple["X2"])
        implied = round(fair["p_1x"] * 100.0, 4)
        edge = round(80.0 - implied, 4)
        return {
            "market": "Double Chance",
            "market_family": "double_chance",
            "outcome": "Home or Draw", "market_id": "10",
            "specifier": "", "odds": 1.14, "c_hat": 80.0,
            "raw_prob": 80.0, "p_win_pct": 80.0,
            "p_push_pct": 0.0, "implied_prob": implied,
            "value_edge": edge, "raw_edge": edge,
            "claimed_raw_edge_pts": edge, "edge_live_pts": edge,
            "ev_value": -8.8, "ev_printed_pts": -8.8,
            "dc_odds": triple,
            "devig_method_live": "dc_margin_removed",
            "devig_pick_key": ["Double Chance", "Home or Draw",
                               "10", "", 1.14],
            "slip_eligible": True,
        }

    def test_r33_rejects_triple_priced_at_other_odds(self):
        msgs = []
        validate_board._check_pricing_ev(
            self._validator_row(
                {"1X": 1.20, "12": 1.25, "X2": 1.98}),
            "tag", True, lambda m, b: msgs.append(m))
        self.assertTrue(
            any("cover odds" in m for m in msgs), msgs)

    def test_r33_keeps_triple_at_shipped_odds(self):
        msgs = []
        validate_board._check_pricing_ev(
            self._validator_row(
                {"1X": 1.14, "12": 1.25, "X2": 1.98}),
            "tag", True, lambda m, b: msgs.append(m))
        self.assertEqual(msgs, [])


def provenance_row(obj, chosen="goat"):
    return {
        "eventId": "sr:1", "verdict": "SELECTION",
        "market": "Over/Under", "specifier": "total=1.5",
        "outcome": "Over 1.5", "odds": 1.5,
        "odds_retrieved_at": "2027-01-01T22:00:00+00:00",
        "odds_snapshot_id": "bucket:abc123",
        "arbiter": {
            "chosen_engine": chosen,
            "odds_snapshot_id": "bucket:abc123",
            "claimed_probability": copy.deepcopy(obj),
            "final_pick": {
                "event_id": "sr:1", "market": "Over/Under",
                "specifier": "total=1.5",
                "outcome": "Over 1.5", "odds": 1.5,
                "chosen_engine": chosen,
                "odds_retrieved_at": "2027-01-01T22:00:00+00:00",
                "odds_snapshot_id": "bucket:abc123",
                "claimed_probability": copy.deepcopy(obj),
            },
        },
    }


class ProvenanceClaimedExemptionTest(unittest.TestCase):
    def _refuse(self, row):
        # Retrieval is far outside the sweep window, so
        # provenance refuses and clears snapshot surfaces.
        arbiter_producer.stamp_board_provenance(
            [row], now=datetime(2027, 1, 2, 11, 17,
                                tzinfo=timezone.utc))
        return row

    def test_claim_for_other_leg_is_not_exempt(self):
        # The claim is internally valid and signed for Under
        # 1.5, while the row ships Over 1.5. Validating it
        # against itself exempted it from clearing.
        obj = claimed(0.80, "Over/Under", "total=1.5",
                      "Under 1.5", engine="goat")
        row = self._refuse(provenance_row(obj))
        self.assertNotIn(
            "odds_snapshot_id",
            row["arbiter"]["claimed_probability"])
        self.assertNotIn(
            "odds_snapshot_id",
            row["arbiter"]["final_pick"]["claimed_probability"])

    def test_claim_for_other_engine_is_not_exempt(self):
        # Identity matches the row, but the claim was signed
        # for the Oracle while the Arbiter chose GOAT.
        obj = claimed(0.80, "Over/Under", "total=1.5",
                      "Over 1.5", engine="oracle")
        row = self._refuse(provenance_row(obj, chosen="goat"))
        self.assertNotIn(
            "odds_snapshot_id",
            row["arbiter"]["claimed_probability"])

    def test_matching_claim_stays_byte_identical(self):
        obj = claimed(0.80, "Over/Under", "total=1.5",
                      "Over 1.5", engine="goat")
        row = self._refuse(provenance_row(obj))
        self.assertEqual(
            row["arbiter"]["claimed_probability"], obj)
        self.assertEqual(
            row["arbiter"]["final_pick"]["claimed_probability"],
            obj)


if __name__ == "__main__":
    unittest.main()
