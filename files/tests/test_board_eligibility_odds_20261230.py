"""Board blockers, 30 Dec 2026.

Jordan against Lebanon reached the verifier as a No bet row
with no eligibility stamp, and the Lottery ticket carried
St Johnstone against Hearts at odds 2.88 beside the signed
final odds 2.94. Eligibility is derived in one place for
selection and No bet rows alike: a No bet row is stamped
not eligible, never undecided. An exact signed leg restamps
its odds and every odds-derived claim field from the signed
final odds, never from another priced line, and restamping
again changes nothing.
"""
import copy
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_board_verifier as verifier
import arbiter_producer as producer
import leg_parity
import slip_builder

WAT = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 30, 12, 0, tzinfo=WAT)
KICKOFF = "2026-12-30 20:45:00+01:00"


def result_for(final, event="sr:match:st-johnstone"):
    card = {"leg": {"market": final["market"],
                    "specifier": final["specifier"],
                    "outcome": final["outcome"]}, "core": {}}
    return {"fixtures": [{
        "event_id": event, "final_pick": final,
        "record": {"slip_eligible": True, "path": "agreement",
                   "reason": "agree", "gate_failures": {}},
        "goat_card": dict(card), "oracle_card": dict(card),
        "presentation": None}]}


def signed_final():
    return {
        "event_id": "sr:match:st-johnstone",
        "market": "Over/Under", "specifier": "total=2.5",
        "outcome": "Over 2.5", "odds": 2.94,
        "probability": 0.38, "chosen_engine": "goat",
        "agreement": True, "thin_data": False,
        "data_tier": "full",
        "odds_snapshot_id": "snap-signed",
        "odds_retrieved_at": "2026-12-30T11:00:00+01:00",
        "odds_source": "signed_snapshot",
    }


def st_johnstone_row():
    # Board row priced from another line snapshot at 2.88.
    # The gated probability claim is 41 percent; the signed
    # engine probability is 38 percent on its own basis.
    implied = round(100.0 / 2.88 * 0.96, 4)
    return {
        "eventId": "sr:match:st-johnstone",
        "home": "St Johnstone", "away": "Hearts",
        "league": "League", "level": "Senior",
        "kickoff_wat": KICKOFF, "verdict": "SELECTION",
        "market": "Over/Under", "market_id": "18",
        "specifier": "total=2.5", "outcome": "Over 2.5",
        "odds": 2.88, "implied_prob": implied,
        "p_fair_live": implied / 100.0,
        "raw_prob": 43.0, "confidence": 41.0, "c_hat": 41.0,
        "confidence_calibrated": 41.0, "p_model_pct": 41.0,
        "p_win_pct": 41.0, "p_push_pct": 0.0,
        "p_lose_pct": 59.0,
        "value_edge": round(41.0 - implied, 4),
        "raw_edge": round(43.0 - implied, 4),
        "claimed_raw_edge_pts": round(43.0 - implied, 4),
        "edge_live_pts": round(43.0 - implied, 4),
        "ev_value": round(41.0 * 2.88 - 100.0, 4),
        "ev_printed_pts": round(41.0 * 2.88 - 100.0, 1),
        "negative_ev": True,
        "lb_chance": 0.30, "lb_ev": -0.136,
        "lower_bound_ev": -0.136, "lb_sd": 0.08,
        "lb_shrink_weight": 0.7, "lb_basis": "push_included_v2",
        "lb_rank_score": 0.30,
        "thin_data": False, "data_tier": "full",
        "data_score_published": 80.0,
        "slip_eligible": True, "gate_labels": [],
        "odds_age_hours": 2.0,
        "odds_snapshot_id": "snap-priced-line",
        "bookAs": {"market_id": "18",
                   "market_name": "Over/Under",
                   "specifier": "total=2.5",
                   "selection_desc": "Over 2.5"},
        # Another priced line on the exact identity, carrying
        # a different price and a different claim. It must
        # never price the signed leg.
        "evaluated_families": {"totals": {"priced_legs": [{
            "market": "Over/Under", "specifier": "total=2.5",
            "outcome": "Over 2.5", "odds": 2.88,
            "confidence": 99.0, "raw_prob": 99.0,
            "implied_prob": 34.72}]}},
    }


CLAIM_FIELDS = (
    "odds", "implied_prob", "p_fair_live", "confidence",
    "c_hat", "confidence_calibrated", "value_edge",
    "raw_edge", "claimed_raw_edge_pts", "edge_live_pts",
    "ev_value", "ev_printed_pts", "negative_ev",
    "lb_chance", "lb_ev", "lower_bound_ev", "lb_sd",
    "lb_shrink_weight", "lb_basis", "lb_rank_score",
    "odds_snapshot_id")


def claims(row):
    return {field: copy.deepcopy(row.get(field))
            for field in CLAIM_FIELDS}


class EligibilityStamp(unittest.TestCase):
    def test_no_bet_row_is_stamped_not_eligible(self):
        # Jordan against Lebanon shape: No bet, no stamp key,
        # no reason code and no final pick to lean on. The
        # derived stamp is false, never undecided.
        row = {
            "eventId": "sr:match:jordan-lebanon",
            "home": "Jordan", "away": "Lebanon",
            "kickoff_wat": KICKOFF, "verdict": "NO_BET",
            "market": None, "specifier": None,
            "outcome": None, "odds": None,
            "thin_data": False, "data_tier": "full",
            "data_score_published": 80.0, "gate_labels": [],
        }
        applied = producer.apply_to_verdicts(
            {"fixtures": []}, [row], now=NOW)[0]
        self.assertIs(applied["slip_eligible"], False)
        self.assertEqual(applied["booking_trace"]["state"],
                         "no_bet")

    def test_no_bet_stale_stamps_all_derive_false(self):
        for stamp in (True, None, False, "yes"):
            row = {"verdict": "NO_BET", "slip_eligible": stamp,
                   "arbiter": {"mode": "live"}}
            producer._stamp_eligibility(row, NOW)
            self.assertIs(row["slip_eligible"], False, stamp)
            self.assertIs(
                row["arbiter"]["slip_eligible"], False, stamp)

    def test_verifier_refuses_undecided_no_bet_stamp(self):
        # A reason and a final pick beside an undecided stamp
        # never make the stamp decided. The one stamping
        # place derives false, and the verifier fences any
        # row that bypassed it.
        row = {
            "eventId": "sr:match:jordan-lebanon",
            "home": "Jordan", "away": "Lebanon",
            "verdict": "NO_BET", "market": None,
            "specifier": None, "outcome": None, "odds": None,
            "slip_eligible": None,
            "no_bet_reason": "thin fixture",
            "no_bet_reason_code": "thin",
            "thin_data": False, "data_tier": "full",
            "data_score_published": 80.0,
            "arbiter": {"mode": "live",
                        "final_pick": {
                            "event_id": "sr:match:jordan-lebanon",
                            "market": "Over/Under",
                            "specifier": "total=1.5",
                            "outcome": "Over 1.5", "odds": 1.80}},
            "booking_trace": {"state": "no_bet",
                              "reason": "thin"},
        }
        result = verifier.verify_board(
            [row], arbiter_record={"final_picks": []},
            slips={"categories": {}}, now=NOW)
        codes = {failure["code"]
                 for failure in result["failures"]}
        self.assertIn("eligibility_unstamped", codes)

    def test_selection_missing_stamp_derives_in_same_place(self):
        row = {"verdict": "SELECTION"}
        self.assertIs(
            producer._stamp_eligibility(row, NOW), True)
        self.assertIs(row["slip_eligible"], True)


class SignedOddsRestamp(unittest.TestCase):
    def test_producer_same_leg_restamps_from_signed_odds(self):
        row = st_johnstone_row()
        old_implied = row["implied_prob"]
        applied = producer.apply_to_verdicts(
            result_for(signed_final()), [row], now=NOW)[0]
        self.assertEqual(applied["odds"], 2.94)
        implied = round(old_implied * 2.88 / 2.94, 4)
        self.assertAlmostEqual(
            applied["implied_prob"], implied, places=4)
        # Gated probability basis stands; odds-derived claim
        # fields move to the signed price. The priced line
        # claim of 99 percent never enters.
        self.assertEqual(applied["confidence"], 41.0)
        self.assertEqual(applied["c_hat"], 41.0)
        self.assertAlmostEqual(
            applied["ev_value"], 41.0 * 2.94 - 100.0, places=4)
        self.assertAlmostEqual(
            applied["value_edge"], 41.0 - implied, places=4)
        self.assertAlmostEqual(
            applied["raw_edge"], 43.0 - implied, places=4)
        self.assertAlmostEqual(
            applied["claimed_raw_edge_pts"],
            43.0 - implied, places=4)
        expected_lb = leg_parity.compute_lb(applied)
        self.assertEqual(applied["lb_ev"], expected_lb["lb_ev"])
        self.assertEqual(
            applied["lower_bound_ev"], expected_lb["lb_ev"])
        self.assertEqual(
            applied["odds_snapshot_id"], "snap-signed")
        self.assertIs(applied["slip_eligible"], True)
        self.assertIs(applied["thin_data"], False)

    def test_producer_restamp_is_idempotent(self):
        applied = producer.apply_to_verdicts(
            result_for(signed_final()),
            [st_johnstone_row()], now=NOW)[0]
        again = producer.apply_to_verdicts(
            result_for(signed_final()),
            [copy.deepcopy(applied)], now=NOW)[0]
        self.assertEqual(claims(again), claims(applied))

    def test_slip_bind_restamps_exact_leg_never_priced_line(self):
        verdict = st_johnstone_row()
        verdict["arbiter_final"] = True
        verdict["arbiter"] = {
            "mode": "live", "chosen_engine": "goat",
            "final_pick": signed_final()}
        leg = dict(verdict)
        leg["sourced_from"] = "family_priced_line:totals"
        leg["evaluated_not_selected"] = True
        slip_builder._bind_exact_signed_odds(leg, verdict)
        self.assertEqual(leg["odds"], 2.94)
        self.assertAlmostEqual(
            leg["ev_value"], 41.0 * 2.94 - 100.0, places=4)
        self.assertEqual(leg["confidence"], 41.0)
        once = claims(leg)
        slip_builder._bind_exact_signed_odds(leg, verdict)
        self.assertEqual(claims(leg), once)

    def test_slip_bind_leaves_alternative_leg_untouched(self):
        verdict = st_johnstone_row()
        verdict["arbiter_final"] = True
        verdict["arbiter"] = {
            "mode": "live", "chosen_engine": "goat",
            "final_pick": signed_final()}
        leg = dict(verdict)
        leg.update({"market": "Over/Under",
                    "specifier": "total=1.5",
                    "outcome": "Over 1.5", "odds": 1.40,
                    "ev_value": -2.0})
        slip_builder._bind_exact_signed_odds(leg, verdict)
        self.assertEqual(leg["odds"], 1.40)
        self.assertEqual(leg["ev_value"], -2.0)

    def test_exact_final_leg_restamps_odds_when_coherent(self):
        verdict = st_johnstone_row()
        verdict.update({"confidence": 38.0, "c_hat": 38.0,
                        "confidence_calibrated": 38.0,
                        "raw_prob": 38.0})
        verdict["arbiter"] = {
            "mode": "live", "chosen_engine": "goat",
            "final_pick": signed_final()}
        leg = slip_builder._exact_final_leg(verdict)
        self.assertEqual(leg["odds"], 2.94)
        self.assertAlmostEqual(
            leg["ev_value"], 38.0 * 2.94 - 100.0, places=4)
        again = slip_builder._exact_final_leg(
            copy.deepcopy(leg))
        self.assertEqual(claims(again), claims(leg))

    def test_assert_judges_leg_against_signed_final_odds(self):
        verdict = st_johnstone_row()
        verdict["arbiter_final"] = True
        verdict["arbiter"] = {
            "mode": "live", "chosen_engine": "goat",
            "final_pick": signed_final()}
        leg = dict(verdict)
        built = {"lottery_ticket": {"legs": [leg]}}
        with self.assertRaises(ValueError) as caught:
            slip_builder._assert_exact_signed_odds(
                built, [verdict])
        self.assertIn("2.88", str(caught.exception))
        self.assertIn("2.94", str(caught.exception))
        # A leg already restamped to the signed price passes
        # beside a stale row price, and the stale row claim
        # fields never overwrite it.
        slip_builder._bind_exact_signed_odds(leg, verdict)
        restamped = claims(leg)
        slip_builder._assert_exact_signed_odds(built, [verdict])
        self.assertEqual(claims(leg), restamped)

    def test_restamp_never_revives_suppressed_claim(self):
        for over in ({"edge_suppressed": True},
                     {"push_split_known": False}):
            leg = st_johnstone_row()
            leg.update(over)
            changed = leg_parity.restamp_signed_final_claims(
                leg, signed_final())
            self.assertTrue(changed, over)
            self.assertEqual(leg["odds"], 2.94)
            self.assertIsNone(leg["ev_value"], over)
            self.assertIsNone(leg["value_edge"], over)
            self.assertIsNone(leg["lb_ev"], over)
            self.assertIsNone(leg["lower_bound_ev"], over)

    def test_restamp_draw_no_bet_push_without_p_draw(self):
        # Fresh review block 1: a Draw No Bet leg may carry
        # its refund chance only as p_push, with no p_draw.
        # The restamp must read that same push definition
        # _push_frac reads, and stamp p_push beside
        # p_push_pct together, or the split and expected
        # value price a push of zero.
        leg = {
            "eventId": "sr:match:dnb-restamp",
            "market": "Draw No Bet", "specifier": "",
            "outcome": "Home", "odds": 2.88,
            "confidence": 50.0, "c_hat": 50.0,
            "raw_prob": 50.0, "p_push": 0.20,
            "p_push_pct": 0.0, "p_lose_pct": 50.0,
        }
        self.assertNotIn("p_draw", leg)
        final = {
            "event_id": "sr:match:dnb-restamp",
            "market": "Draw No Bet", "specifier": "",
            "outcome": "Home", "odds": 2.94,
            "probability": 0.50,
        }
        changed = leg_parity.restamp_signed_final_claims(
            leg, final)
        self.assertTrue(changed)
        self.assertEqual(leg["odds"], 2.94)
        self.assertEqual(leg["p_push"], 0.20)
        self.assertEqual(leg["p_push_pct"], 20.0)
        self.assertEqual(leg["p_lose_pct"], 30.0)
        self.assertEqual(leg["ev_value"], 67.0)

    def test_parity_and_projection_share_signed_odds(self):
        verdict = st_johnstone_row()
        verdict["arbiter_final"] = True
        verdict["arbiter"] = {
            "mode": "live", "chosen_engine": "goat",
            "final_pick": signed_final()}
        leg = dict(verdict)
        record = leg_parity.stamp_parity(leg, verdict)
        self.assertEqual(leg["odds"], 2.94)
        self.assertEqual(record["analysed_odds"], 2.94)
        self.assertEqual(record["bound_odds"], 2.94)
        projected = producer._repository_leg_projection(
            dict(verdict), {verdict["eventId"]: verdict})
        self.assertEqual(projected["odds"], 2.94)
        self.assertAlmostEqual(
            projected["ev_value"],
            41.0 * 2.94 - 100.0, places=4)
        self.assertEqual(
            projected["odds_snapshot_id"], "snap-signed")


if __name__ == "__main__":
    unittest.main()
