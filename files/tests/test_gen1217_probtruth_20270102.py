"""Probability truth producer fixes, gen1217 replay2, 2 Jan 2027.

Replay2 validator: R27 245 claimed_probability_invalid, R31 257
Best 40 parity and proof failures, R33 55 stale devig keys,
R25 10 Double Chance failures. Each test names the producer
cause found in the replay artefacts. The validator is not
weakened anywhere here.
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
import goat_merge  # noqa: E402
import leg_parity  # noqa: E402
import slip_builder  # noqa: E402


def claimed_obj():
    return claimed_probability.build_claimed_probability(
        probability_fraction=0.80, chosen_engine="goat",
        identity={"event_id": "sr:1", "market": "Over/Under",
                  "specifier": "total=1.5",
                  "outcome": "Over 1.5"},
        board_date="2027-01-02", generation_id=None,
        generation_binding_limit="generation_not_minted_at_signing",
        signed_at_wat="2027-01-02T12:17:00+01:00",
        source_card_field="clean.probability",
        probability_source="verdict",
        push_probability_fraction=0.0,
        odds_snapshot_id="bucket:abc123")


def provenance_row(retrieved):
    obj = claimed_obj()
    return {
        "eventId": "sr:1", "verdict": "SELECTION",
        "market": "Over/Under", "specifier": "total=1.5",
        "outcome": "Over 1.5", "odds": 1.5,
        "odds_retrieved_at": retrieved,
        "odds_snapshot_id": "bucket:abc123",
        "arbiter": {
            "chosen_engine": "goat",
            "odds_snapshot_id": "bucket:abc123",
            "claimed_probability": copy.deepcopy(obj),
            "final_pick": {
                "event_id": "sr:1", "market": "Over/Under",
                "specifier": "total=1.5",
                "outcome": "Over 1.5", "odds": 1.5,
                "odds_retrieved_at": retrieved,
                "odds_snapshot_id": "bucket:abc123",
                "claimed_probability": copy.deepcopy(obj),
            },
        },
    }


class ClaimedImmutableTest(unittest.TestCase):
    def test_provenance_refusal_never_mutates_signed_claim(self):
        # Replay2: retrieval span 14.3 hours, so provenance
        # refuses and clears snapshot surfaces. Clearing the
        # snapshot inside the signed claim broke its hash on
        # all 245 signed selections, R27 on every one.
        row = provenance_row("2027-01-01T22:00:00+00:00")
        before = copy.deepcopy(
            row["arbiter"]["claimed_probability"])
        arbiter_producer.stamp_board_provenance(
            [row], now=datetime(2027, 1, 2, 11, 17,
                                tzinfo=timezone.utc))
        self.assertIsNone(row.get("odds_snapshot_id"))
        self.assertEqual(
            row["arbiter"]["claimed_probability"], before)
        self.assertEqual(
            row["arbiter"]["final_pick"]["claimed_probability"],
            before)
        status, _reason = (
            claimed_probability.validate_claimed_probability(
                before,
                {"event_id": "sr:1", "market": "Over/Under",
                 "specifier": "total=1.5",
                 "outcome": "Over 1.5"}, "goat"))
        self.assertEqual(status, "present")

    def test_provenance_success_never_mutates_signed_claim(self):
        # A fresh sweep stamps the acquisition identity on the
        # row surfaces. Writing it into the signed claim broke
        # the same hash on the success branch.
        row = provenance_row("2027-01-02T11:10:00+00:00")
        before = copy.deepcopy(
            row["arbiter"]["claimed_probability"])
        arbiter_producer.stamp_board_provenance(
            [row], now=datetime(2027, 1, 2, 11, 17,
                                tzinfo=timezone.utc))
        self.assertTrue(
            str(row.get("odds_snapshot_id") or "")
            .startswith("acquisition:"))
        self.assertEqual(
            row["arbiter"]["claimed_probability"], before)
        self.assertEqual(
            row["arbiter"]["final_pick"]["claimed_probability"],
            before)


class LbProofAtomicTest(unittest.TestCase):
    def test_recorded_triple_gains_consistent_lb_chance(self):
        # Engine and final legs carried a recorded lb_ev with
        # no lb_chance, so Best 40 legs shipped proof missing
        # or borrowed a verdict lb_chance on another basis.
        leg = {"market": "Over/Under", "specifier": "total=1.5",
               "outcome": "Over 1.5", "odds": 1.5,
               "probability": 0.80, "implied_prob": 0.75,
               "lower_bound_ev": -0.05, "lb_ev": -0.05,
               "lb_basis": "push_included_v2", "p_push": 0.0}
        fault = leg_parity.stamp_lb_proof(leg)
        self.assertIsNone(fault)
        self.assertEqual(leg["lb_ev"], -0.05)
        self.assertIsNotNone(leg.get("lb_chance"))
        self.assertAlmostEqual(
            leg["lb_chance"] * 1.5 - 1.0, -0.05, places=3)

    def test_inconsistent_recorded_triple_recomputes(self):
        # A recorded lb_ev implying a lower bound chance above
        # the leg probability is not proof. Recompute the whole
        # stamp from the leg own probability and odds.
        leg = {"market": "Over/Under", "specifier": "total=1.5",
               "outcome": "Over 1.5", "odds": 1.5,
               "probability": 0.80, "implied_prob": 0.75,
               "lower_bound_ev": 0.40, "lb_ev": 0.40,
               "lb_basis": "push_included_v2", "p_push": 0.0}
        fault = leg_parity.stamp_lb_proof(leg)
        self.assertIsNone(fault)
        self.assertNotEqual(leg["lb_ev"], 0.40)
        self.assertAlmostEqual(
            leg["lb_chance"] * 1.5 - 1.0, leg["lb_ev"],
            places=3)

    def test_parity_refuses_push_out_of_range_proof(self):
        # Oracle Over 1 at odds 1.03 carried probability 93.878
        # percent beside push 13.8772 percent. Win plus push
        # above 100 percent is a mixed basis, never proof.
        leg = {"eventId": "sr:2", "market": "Over/Under",
               "specifier": "total=1", "outcome": "Over 1",
               "odds": 1.03, "confidence": 93.878,
               "c_hat": 93.878, "confidence_calibrated": 93.878,
               "ev_value": 10.5715, "p_push": 0.138772,
               "p_push_pct": 13.8772,
               "sourced_from": "best40:oracle"}
        verdict = {"eventId": "sr:2", "verdict": "SELECTION",
                   "market": "GG/NG", "specifier": "",
                   "outcome": "Yes", "odds": 1.66}
        record = leg_parity.stamp_parity(leg, verdict)
        self.assertFalse(record["ok"])
        self.assertIn("push_out_of_range", record["reasons"])


class Best40ParityStampTest(unittest.TestCase):
    def test_best40_legs_ship_with_parity_and_proof(self):
        # The canonical slip build exempted Best 40 from the
        # parity gate every other category passes, so all 146
        # Best 40 legs shipped parity absent in replay2.
        verdict = {
            "eventId": "sr:1", "home": "Home FC",
            "away": "Away FC", "league": "League",
            "kickoff_wat": "2027-01-02T18:00:00+01:00",
            "verdict": "SELECTION", "market": "Over/Under",
            "specifier": "total=1.5", "outcome": "Over 1.5",
            "market_id": "18", "odds": 1.5,
            "confidence": 80.0, "c_hat": 80.0,
            "confidence_calibrated": 80.0, "raw_prob": 80.0,
            "implied_prob": 75.0, "value_edge": 5.0,
            "raw_edge": 5.0, "ev_value": 20.0,
            "combined_score": 80.0, "slip_eligible": True,
            "odds_age_hours": 1.0,
            "market_family": "totals", "family": "totals",
            "arbiter_final": True,
            "arbiter": {
                "chosen_engine": "goat",
                "engine_legs": {
                    "goat": {
                        "engine": "goat", "source": "goat",
                        "event_id": "sr:1",
                        "market": "Over/Under",
                        "specifier": "total=1.5",
                        "outcome": "Over 1.5",
                        "market_id": "18",
                        "booking_identity_fault": None,
                        "odds": 1.5, "probability": 0.80,
                        "confidence": 80.0, "c_hat": 80.0,
                        "confidence_calibrated": 80.0,
                        "ev_value": 20.0,
                        "implied_prob": 0.75,
                        "kickoff": "2027-01-02T18:00:00+01:00",
                        "lower_bound_ev": -0.05,
                        "lb_ev": -0.05,
                        "lb_basis": "push_included_v2",
                        "p_push": 0.0, "odds_age_hours": 1.0,
                        "goal_verifier": {"evidence_audit": {
                            "verdict": "SUPPORTED",
                            "faults": [],
                            "audited_eventId": "sr:1",
                            "audited_market": "Over/Under",
                            "audited_specifier": "total=1.5",
                            "audited_outcome": "Over 1.5",
                            "audited_odds": 1.5}},
                    },
                    "oracle": None,
                    "agreement": {"exact": False,
                                  "stamped": False,
                                  "strong": False},
                },
            },
        }
        verdicts = []
        for index, price in enumerate([1.5 + 0.1 * i for i in range(12)], 1):
            row = copy.deepcopy(verdict)
            event = "sr:%d" % index
            row["eventId"] = event
            row["home"] = "Home %d FC" % index
            row["odds"] = price
            leg = row["arbiter"]["engine_legs"]["goat"]
            leg["event_id"] = event
            leg["odds"] = price
            leg["goal_verifier"]["evidence_audit"][
                "audited_eventId"] = event
            leg["goal_verifier"]["evidence_audit"][
                "audited_odds"] = price
            verdicts.append(row)
        slips = slip_builder.build_slips(verdicts)
        if isinstance(slips, dict) and isinstance(
                slips.get("slips"), list):
            rows = slips["slips"]
        elif isinstance(slips, dict):
            rows = [dict(row, category=name)
                    for name, row in slips.items()
                    if isinstance(row, dict)]
        else:
            rows = slips or []
        best40 = [s for s in rows
                  if "best_40" in str(s.get("category") or "")
                  or "Best 40" in str(s.get("name") or "")]
        shipped = [leg for s in best40
                   for leg in s.get("legs") or []]
        self.assertTrue(shipped, [s.get('shortfall') for s in best40])
        for leg in shipped:
            self.assertTrue(
                (leg.get("parity") or {}).get("ok"), leg)
            self.assertEqual(
                leg_parity.leg_probability_truth_violations(leg),
                [], leg)


class FamilyAndDevigTest(unittest.TestCase):
    def test_double_chance_and_total_is_result_and_totals(self):
        # Four replay2 verdicts filed Double Chance and Total
        # under double_chance, so R25 judged a compound outcome
        # as a plain cover. The compound family is settled in
        # closing odds, story selection and grading.
        self.assertEqual(
            goat_merge._infer_family(
                "Double Chance & Total",
                "Home/Away & Over 1.5"),
            "result_and_totals")
        self.assertEqual(
            goat_merge._infer_family(
                "Double Chance & GG/NG", "Home/Draw & Yes"),
            "result_and_totals")
        self.assertEqual(
            goat_merge._infer_family(
                "Double Chance", "Home or Draw"),
            "double_chance")

    def test_arbiter_pick_change_clears_stale_devig(self):
        # Fifty one replay2 verdicts kept the board leg de-vig
        # key beside the Arbiter final pick, R33 stale key.
        # A pick change clears de-vig proof for the old leg,
        # the same rule board gate and merge swaps follow.
        final = {
            "event_id": "sr:1", "market": "Goal Bounds",
            "specifier": "", "outcome": "0-4", "odds": 1.08,
            "probability": 0.90, "chosen_engine": "oracle",
            "source": "arbiter_final", "slip_score": 80,
            "tags": [], "market_id": "450001",
            "booking_identity_fault": None,
            "odds_snapshot_id": "bucket:abc123",
            "odds_source": "bookie:event",
            "lower_bound_ev": -0.05, "lb_ev": -0.05,
            "lb_basis": "push_included_v2", "p_push": 0.0,
        }
        result = {"fixtures": [{
            "event_id": "sr:1", "final_pick": final,
            "record": {"path": "deterministic"},
            "goat_card": {"leg": None, "decision": "pick",
                          "core": {}},
            "oracle_card": {"leg": None, "decision": "pick",
                            "core": {"fair_probability": 0.88}},
            "engine_legs": {"goat": None, "oracle": None,
                            "agreement": {"exact": False}},
            "presentation": {}}]}
        row = {
            "eventId": "sr:1", "home": "Home FC",
            "away": "Away FC", "verdict": "SELECTION",
            "market": "1st Half - Double Chance",
            "specifier": "", "outcome": "Home or Draw",
            "market_id": "63", "odds": 1.22,
            "kickoff_wat": "2027-01-02T18:00:00+01:00",
            "devig_pick_key": [
                "1st Half - Double Chance", "Home or Draw",
                "63", "", 1.22],
            "devig_method_live": "shin",
            "devig_fallback": None,
            "devig_partition": True,
            "p_fair_live": 0.80,
            "evaluated_families": {},
        }
        applied = arbiter_producer.apply_to_verdicts(
            result, [row])
        out = applied[0]
        self.assertEqual(out["market"], "Goal Bounds")
        self.assertNotIn("devig_pick_key", out)
        self.assertIsNone(out.get("devig_method_live"))


if __name__ == "__main__":
    unittest.main()
