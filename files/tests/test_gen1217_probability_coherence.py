"""Generation 1217 probability coherence slice A, 2 Jan 2027.

One selection must carry one probability basis through every
pick change. A swap must not leave the old pick calibrated
chance, push chance or lower bound beside the new pick. An
exact signed leg repaired from the signed record must not be
overwritten by an incoherent verdict card. Exact completion
must judge the clean floor on the same basis the category
pool judges, so a final probability recomputation cannot
walk a below floor leg onto a clean slip.
"""
import copy
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import arbiter_live  # noqa: E402
import claimed_probability  # noqa: E402
import goat_merge  # noqa: E402
import leg_parity  # noqa: E402
import p0_live  # noqa: E402
import slip_builder  # noqa: E402
import slip_eligibility  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")
WAT = timezone(timedelta(hours=1))


def signed_verdict(card_pct=52.0, final_probability=0.65,
                   odds=1.8, implied=55.0):
    """Coherent gated card beside a different signed final.

    The card basis sits below the clean floor. The signed
    final probability basis sits above it. That split is the
    exact completion escape under test.
    """
    row = {
        "eventId": "sr:match:prob1", "home": "Home",
        "away": "Away", "league": "Premier League",
        "level": "Senior",
        "kickoff_wat": "2027-01-02 20:00:00+01:00",
        "verdict": "SELECTION", "arbiter_final": True,
        "market": "GG/NG", "market_id": "29", "specifier": "",
        "outcome": "Yes", "odds": odds,
        "implied_prob": implied, "raw_prob": card_pct,
        "confidence": card_pct, "c_hat": card_pct,
        "confidence_calibrated": card_pct,
        "ev_value": round(card_pct * odds - 100.0, 4),
        "raw_edge": round(card_pct - implied, 4),
        "value_edge": round(card_pct - implied, 4),
        "claimed_raw_edge_pts": round(card_pct - implied, 4),
        "p_win_pct": card_pct, "p_push_pct": 0.0,
        "p_lose_pct": round(100.0 - card_pct, 4),
        "p_push": 0.0, "thin_data": False,
        "combined_score": 60.0,
        "evidence_verdict": "SUPPORTED", "gate_labels": [],
        "odds_age_hours": 0.1,
        "bookAs": {"market_id": "29", "market_name": "GG/NG",
                   "specifier": "", "selection_desc": "Yes"},
        "goal_verifier": {
            "action": "KEEP",
            "evidence_audit": {
                "verdict": "SUPPORTED",
                "audited_market": "GG/NG",
                "audited_specifier": "",
                "audited_outcome": "Yes",
                "audited_odds": odds,
            },
        },
        "arbiter": {
            "mode": "live", "chosen_engine": "oracle",
            "final_pick": {
                "event_id": "sr:match:prob1", "market": "GG/NG",
                "specifier": "", "outcome": "Yes", "odds": odds,
                "probability": final_probability,
                "chosen_engine": "oracle",
            },
        },
    }
    row.update(leg_parity.compute_lb(row))
    row["lower_bound_ev"] = row["lb_ev"]
    return row


class TestSignedAtWholeSeconds(unittest.TestCase):
    def test_fractional_now_signs_whole_seconds(self):
        signed_at = arbiter_live._signed_at_wat(1767225600.123456)
        self.assertNotIn(".", signed_at)
        self.assertTrue(signed_at.endswith("+01:00"), signed_at)
        claim = claimed_probability.build_claimed_probability(
            probability_fraction=0.65, chosen_engine="oracle",
            identity={"event_id": "sr:match:prob1",
                      "market": "GG/NG", "specifier": "",
                      "outcome": "Yes"},
            board_date=signed_at[:10], generation_id="gen-1217",
            generation_binding_limit=None,
            signed_at_wat=signed_at,
            source_card_field="clean.probability",
            probability_source="oracle_p_stats")
        self.assertEqual(claim["signed_at_wat"], signed_at)


class TestSwapRepairsCoherence(unittest.TestCase):
    def test_swap_clears_old_pick_probability_fields(self):
        verdict = {
            "eventId": "sr:match:x", "verdict": "SELECTION",
            "market": "1X2", "outcome": "Home",
            "market_family": "1x2", "odds": 1.5,
            "confidence": 80.0, "c_hat": 90.0,
            "confidence_calibrated": 90.0, "raw_prob": 85.0,
            "raw_prob_unshrunk": 95.0, "implied_prob": 66.0,
            "p_push": 0.2, "p_push_pct": 20.0,
            "lb_ev": 0.5, "lb_chance": 0.9, "ev_value": 30.0,
            "evaluated_families": {},
        }
        candidate = {
            "market": "GG/NG", "outcome": "Yes",
            "family": "btts", "specifier": "", "odds": 1.8,
            "confidence": 60.0, "implied_prob": 50.0,
            "raw_prob": 60.0, "edge": 10.0, "raw_edge": 10.0,
            "combined_score": 70.0, "score_breakdown": {},
            "ref": {"market_id": "29", "family": "btts",
                    "outcome": "Yes"},
        }
        counts = {}
        swapped = goat_merge._swap_pick(
            verdict, candidate,
            {"ph": 0.6, "pd": 0.2, "pa": 0.2}, None,
            "probability coherence test", counts)
        self.assertTrue(swapped, counts)
        self.assertEqual(verdict["market"], "GG/NG")
        self.assertEqual(verdict["confidence"], 60.0)
        self.assertEqual(verdict["c_hat"], 60.0)
        self.assertEqual(verdict["confidence_calibrated"], 60.0)
        self.assertEqual(verdict["p_push"], 0.0)
        self.assertEqual(verdict["ev_value"], 8.0)
        self.assertNotEqual(verdict["lb_ev"], 0.5)
        self.assertEqual(
            leg_parity.leg_probability_truth_violations(verdict),
            [])

    def test_p0_swap_and_devig_reprice_stay_coherent(self):
        verdict = {
            "eventId": "sr:match:1", "verdict": "SELECTION",
            "home": "A", "away": "B", "market": "1X2",
            "outcome": "Home", "market_id": "1",
            "specifier": "", "odds": 2.0, "confidence": 80.0,
            "c_hat": 90.0, "confidence_calibrated": 90.0,
            "implied_prob": 47.0, "raw_prob": 85.0,
            "raw_prob_unshrunk": 95.0, "p_push": 0.2,
            "lb_ev": 0.5, "lb_chance": 0.9,
            "value_edge": 1.0, "raw_edge": 5.0,
            "combined_score": 40.0, "market_family": "1x2",
            "rationale": "old",
            "story_pick": {"market": "1X2", "outcome": "Home"},
            "evaluated_families": {},
        }
        candidates = {"sr:match:1": {
            "model": {"ph": 0.5, "pd": 0.25, "pa": 0.25},
            "cands": [{
                "market_name": "Over/Under",
                "outcome": "Over 1.5", "family": "totals",
                "specifier": "total=1.5", "odds": 1.35,
                "raw_pct": 78.0, "imp_pct": 72.0,
                "value_edge": 4.0, "raw_edge": 6.0,
                "conf": 74.0, "combined_score": 55.0,
                "market_id": "18", "direction": "over",
            }],
        }}
        events = {"sr:match:1": {
            "eventId": "sr:match:1", "markets": [{
                "id": "18", "specifier": "total=1.5",
                "outcomes": [
                    {"desc": "Over 1.5", "odds": 1.9},
                    {"desc": "Under 1.5", "odds": 1.9},
                ],
            }],
        }}
        report, _shadow, _devig = p0_live.apply_global_argmax(
            [verdict], candidates, events, "2027-01-02",
            env={"GOAT_DOCTRINE_STORY_FIRST": "0"})
        self.assertEqual(report["swapped"], 1, report)
        self.assertEqual(verdict["market"], "Over/Under")
        self.assertEqual(verdict["c_hat"],
                         verdict["confidence"])
        self.assertEqual(verdict["p_push"], 0.0)
        self.assertEqual(
            leg_parity.leg_probability_truth_violations(verdict),
            [])

    def test_merge_main_repairs_after_p0_before_audit_live(self):
        with open(os.path.join(STAGE, "merge_main.py"),
                  encoding="utf-8") as handle:
            source = handle.read()
        p0_at = source.index("apply_global_argmax")
        repair_at = source.index(
            "repair_probability_coherence_after_pick_change")
        audit_at = source.index("audit_live_wiring")
        self.assertLess(p0_at, repair_at)
        self.assertLess(repair_at, audit_at)


class TestExactLegCardBinding(unittest.TestCase):
    def test_incoherent_card_never_overwrites_repaired_leg(self):
        verdict = signed_verdict()
        # Stale calibrated fields from another pick sit beside
        # the gated card confidence and expected value.
        verdict["c_hat"] = 90.0
        verdict["confidence_calibrated"] = 90.0
        leg = leg_parity.exact_final_leg(verdict)
        self.assertEqual(leg["c_hat"], 65.0)
        built = {"lottery_ticket": {"legs": [leg], "notes": []}}
        slip_builder._assert_exact_signed_odds(built, [verdict])
        self.assertEqual(leg["market"], "GG/NG")
        self.assertEqual(leg["specifier"], "")
        self.assertEqual(leg["outcome"], "Yes")
        self.assertEqual(leg["odds"], 1.8)
        self.assertEqual(leg["c_hat"], 65.0)
        self.assertEqual(leg["confidence"], 65.0)
        # The repaired fields bind back to the card, so the
        # pool, verifier and shipped leg read one basis.
        self.assertEqual(verdict["c_hat"], 65.0)
        self.assertEqual(verdict["confidence"], 65.0)
        self.assertEqual(verdict["lb_ev"], leg["lb_ev"])
        self.assertEqual(
            leg_parity.leg_probability_truth_violations(leg), [])

    def test_both_incoherent_without_provenance_faults(self):
        verdict = signed_verdict()
        verdict["c_hat"] = 90.0
        verdict["confidence_calibrated"] = 90.0
        leg = dict(verdict)
        built = {"lottery_ticket": {"legs": [leg], "notes": []}}
        with self.assertRaisesRegex(
                ValueError, "provenance_missing"):
            slip_builder._assert_exact_signed_odds(
                built, [verdict])

    def test_both_incoherent_with_stamp_restamps_signed(self):
        verdict = signed_verdict()
        leg = leg_parity.exact_final_leg(verdict)
        for row in (verdict, leg):
            row["c_hat"] = 90.0
            row["confidence_calibrated"] = 90.0
        built = {"steady_5": {"legs": [leg], "notes": []}}
        slip_builder._assert_exact_signed_odds(built, [verdict])
        self.assertEqual(verdict["c_hat"], 65.0)
        self.assertEqual(leg["c_hat"], 65.0)
        self.assertEqual(
            slip_builder._probability_incoherence(verdict), [])
        self.assertEqual(
            slip_builder._probability_incoherence(leg), [])

    def test_subset_bind_recomputes_claims_at_signed_odds(self):
        # Honest coherent card at 52 percent and odds 1.8.
        # The exact leg stands at 65 percent and the signed
        # odds 1.9. Binding the card probability subset onto
        # the leg must reprice every odds-derived claim at
        # 52 percent and 1.9, never leave the 65 percent
        # expected value and edges beside it.
        verdict = signed_verdict()
        verdict["arbiter"]["final_pick"]["odds"] = 1.9
        leg = leg_parity.exact_final_leg(verdict)
        self.assertEqual(leg["c_hat"], 65.0)
        self.assertEqual(leg["odds"], 1.9)
        self.assertEqual(leg["ev_value"], 23.5)
        built = {"lottery_ticket": {"legs": [leg], "notes": []}}
        slip_builder._assert_exact_signed_odds(built, [verdict])
        self.assertEqual(leg["c_hat"], 52.0)
        self.assertEqual(leg["confidence"], 52.0)
        self.assertEqual(leg["odds"], 1.9)
        self.assertAlmostEqual(leg["ev_value"], -1.2, places=4)
        implied = leg["implied_prob"]
        self.assertAlmostEqual(
            leg["value_edge"], 52.0 - implied, places=4)
        self.assertAlmostEqual(
            leg["raw_edge"], 52.0 - implied, places=4)
        self.assertAlmostEqual(
            leg["claimed_raw_edge_pts"], 52.0 - implied,
            places=4)
        expected_lb = leg_parity.compute_lb(leg)
        self.assertEqual(leg["lb_chance"],
                         expected_lb["lb_chance"])
        self.assertEqual(leg["lb_ev"], expected_lb["lb_ev"])
        self.assertEqual(leg["lower_bound_ev"], leg["lb_ev"])
        self.assertEqual(
            slip_builder._probability_incoherence(leg), [])
        # The coherent card itself is not rewritten.
        self.assertEqual(verdict["c_hat"], 52.0)
        self.assertEqual(verdict["odds"], 1.8)

    def invented_leg(self, verdict, keep_stamp):
        leg = leg_parity.exact_final_leg(verdict)
        if not keep_stamp:
            leg.pop("exact_final_probability_restamped", None)
            leg.pop("signed_final_odds_restamped", None)
        leg.update({
            "raw_prob": 99.0, "confidence": 99.0,
            "c_hat": 99.0, "confidence_calibrated": 99.0,
            "p_win_pct": 99.0, "p_push_pct": 0.0,
            "p_lose_pct": 1.0, "p_push": 0.0,
            "ev_value": 78.2, "raw_edge": 44.0,
            "value_edge": 44.0, "claimed_raw_edge_pts": 44.0,
        })
        leg.update(leg_parity.compute_lb(leg))
        leg["lower_bound_ev"] = leg["lb_ev"]
        self.assertEqual(
            slip_builder._probability_incoherence(leg), [])
        return leg

    def test_invented_leg_without_provenance_faults_clean(self):
        # A coherent leg echo must never rewrite an
        # incoherent card to an invented 99 percent. With
        # no repair provenance bound to the signed final,
        # the check faults and touches neither row.
        verdict = signed_verdict()
        verdict["c_hat"] = 90.0
        verdict["confidence_calibrated"] = 90.0
        leg = self.invented_leg(verdict, keep_stamp=False)
        verdict_before = copy.deepcopy(verdict)
        leg_before = copy.deepcopy(leg)
        built = {"lottery_ticket": {"legs": [leg], "notes": []}}
        with self.assertRaisesRegex(
                ValueError, "provenance_missing"):
            slip_builder._assert_exact_signed_odds(
                built, [verdict])
        self.assertEqual(verdict, verdict_before)
        self.assertEqual(leg, leg_before)

    def test_stamped_invented_leg_restamps_from_signed_final(self):
        # Even with a repair stamp, the leg fields are never
        # echoed. The card and leg restamp from the signed
        # final record at 65 percent, with coherence
        # recomputed on that basis.
        verdict = signed_verdict()
        verdict["c_hat"] = 90.0
        verdict["confidence_calibrated"] = 90.0
        leg = self.invented_leg(verdict, keep_stamp=True)
        built = {"lottery_ticket": {"legs": [leg], "notes": []}}
        slip_builder._assert_exact_signed_odds(built, [verdict])
        self.assertEqual(leg["c_hat"], 65.0)
        self.assertEqual(verdict["c_hat"], 65.0)
        self.assertEqual(verdict["confidence"], 65.0)
        self.assertEqual(verdict["odds"], leg["odds"])
        self.assertEqual(
            slip_builder._probability_incoherence(leg), [])
        self.assertEqual(
            slip_builder._probability_incoherence(verdict), [])

    def test_hybrid_leg_without_stamp_restamps_signed(self):
        # Steady_5 shape: category leg built from the row,
        # no repair stamp, confidence equals signed while
        # c_hat describes the other basis.
        verdict = signed_verdict()
        leg = dict(verdict)
        for row in (verdict, leg):
            row["confidence"] = 65.0
            row["c_hat"] = 90.0
            row["confidence_calibrated"] = 90.0
        leg.pop("exact_final_probability_restamped", None)
        leg.pop("signed_final_odds_restamped", None)
        built = {"steady_5": {"legs": [leg], "notes": []}}
        slip_builder._assert_exact_signed_odds(built, [verdict])
        self.assertEqual(leg["c_hat"], 65.0)
        self.assertEqual(verdict["c_hat"], 65.0)

    def test_missing_signed_probability_faults_clean(self):
        verdict = signed_verdict()
        verdict["c_hat"] = 90.0
        verdict["confidence_calibrated"] = 90.0
        leg = leg_parity.exact_final_leg(verdict)
        verdict["arbiter"]["final_pick"].pop("probability")
        verdict_before = copy.deepcopy(verdict)
        built = {"lottery_ticket": {"legs": [leg], "notes": []}}
        with self.assertRaisesRegex(
                ValueError, "provenance_missing"):
            slip_builder._assert_exact_signed_odds(
                built, [verdict])
        self.assertEqual(verdict, verdict_before)

    def test_signed_odds_mismatch_faults_before_mutation(self):
        verdict = signed_verdict()
        verdict["c_hat"] = 90.0
        verdict["confidence_calibrated"] = 90.0
        leg = leg_parity.exact_final_leg(verdict)
        leg["odds"] = 2.0
        leg["ev_value"] = 30.0
        leg.update(leg_parity.compute_lb(leg))
        leg["lower_bound_ev"] = leg["lb_ev"]
        verdict_before = copy.deepcopy(verdict)
        built = {"lottery_ticket": {"legs": [leg], "notes": []}}
        with self.assertRaisesRegex(
                ValueError, "exact_identity_odds_mismatch"):
            slip_builder._assert_exact_signed_odds(
                built, [verdict])
        self.assertEqual(verdict, verdict_before)

    def test_coherent_card_still_binds_exact_leg(self):
        verdict = signed_verdict(
            card_pct=77.9, final_probability=0.59, odds=1.51,
            implied=63.9)
        leg = leg_parity.exact_final_leg(verdict)
        self.assertEqual(leg["c_hat"], 59.0)
        built = {"goal_rush": {"legs": [leg], "notes": []}}
        slip_builder._assert_exact_signed_odds(built, [verdict])
        self.assertEqual(leg["c_hat"], 77.9)
        self.assertEqual(leg["lb_ev"], verdict["lb_ev"])


class TestExactCompletionFloorBasis(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)
        self.regen = datetime(2027, 1, 2, 15, 0, tzinfo=WAT)

    def category(self, name):
        return [cat for cat in self.cfg["categories"]
                if cat["name"] == name][0]

    def test_clean_refusal_judges_pool_card_basis(self):
        verdict = signed_verdict()
        self.assertTrue(leg_parity.below_clean_floor(verdict))
        leg = leg_parity.exact_final_leg(verdict)
        self.assertFalse(leg_parity.below_clean_floor(leg))
        refusals = slip_builder._exact_leg_refusals(
            "steady_5", self.category("steady_5"),
            copy.deepcopy(leg), verdict, self.cfg, self.regen)
        self.assertIn(
            "contract_fence:below_clean_floor_lottery_only",
            refusals)
        lottery_refusals = slip_builder._exact_leg_refusals(
            "lottery_ticket", self.category("lottery_ticket"),
            copy.deepcopy(leg), verdict, self.cfg, self.regen)
        self.assertEqual(lottery_refusals, [])

    def test_completion_places_lottery_only_and_agrees(self):
        verdict = signed_verdict()
        built = {
            "steady_5": {"legs": [], "notes": []},
            "lottery_ticket": {"legs": [], "notes": []},
        }
        record = slip_builder._complete_exact_final_coverage(
            built, [verdict], self.cfg, regen_time=self.regen)
        self.assertEqual(record["exact_covered"], 1, record)
        self.assertEqual(built["steady_5"]["legs"], [])
        self.assertEqual(
            [leg["eventId"]
             for leg in built["lottery_ticket"]["legs"]],
            ["sr:match:prob1"])
        placed = built["lottery_ticket"]["legs"][0]
        self.assertEqual(
            (placed["market"], placed["specifier"],
             placed["outcome"], placed["odds"]),
            ("GG/NG", "", "Yes", 1.8))
        self.assertTrue(
            slip_eligibility.assert_eligibility_agreement(
                built, [verdict], self.cfg))

    def test_below_floor_lottery_fence_fail_named_exception(self):
        # Card confidence 48 fails the Lottery fence and its
        # lower bound sits below the clean floor, although the
        # signed final probability basis clears the clean
        # floor. The final is a named exception, never forced
        # clean and never forced into Lottery.
        verdict = signed_verdict(card_pct=48.0, implied=50.0)
        self.assertTrue(leg_parity.below_clean_floor(verdict))
        leg = leg_parity.exact_final_leg(verdict)
        self.assertFalse(leg_parity.below_clean_floor(leg))
        built = {
            "steady_5": {"legs": [], "notes": []},
            "lottery_ticket": {"legs": [], "notes": []},
        }
        record = slip_builder._complete_exact_final_coverage(
            built, [verdict], self.cfg, regen_time=self.regen)
        self.assertEqual(built["steady_5"]["legs"], [])
        self.assertEqual(built["lottery_ticket"]["legs"], [])
        self.assertEqual(record["exact_uncovered"], [], record)
        self.assertEqual(
            record["exact_named_exception_event_ids"],
            ["sr:match:prob1"], record)


if __name__ == "__main__":
    unittest.main()
