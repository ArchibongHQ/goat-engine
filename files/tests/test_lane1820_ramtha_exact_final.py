"""Lane 1820: Ramtha exact final erased by stale GOAT probability.

25 Dec 2026 held reflection: Arbiter signed Oracle Multiscores
1:0, 2:0 or 3:0 at 4.57, interim chance 17.4 percent. The row
still carried the GOAT clean sheet raw_prob_unshrunk 64.2, so
coherence normalise resurrected 64.2 beside implied 16.6, the
47.6 point gap quarantined the leg in every category, and exact
final coverage stopped at 26 of 27. The signed final must stand
as itself with its own probability. No fence is lowered.
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_producer as producer
import coherence_gate
import slip_builder


def ramtha_row():
    return {
        "eventId": "sr:match:76638436",
        "home": "Ramtha SC", "away": "Al Wehdat",
        "league": "Jordan League", "level": "Senior",
        "kickoff_wat": "2026-12-25 15:00:00+01:00",
        "verdict": "SELECTION", "arbiter_final": True,
        "market": "Multiscores", "specifier": "",
        "outcome": "1:0, 2:0 or 3:0", "odds": 4.57,
        "market_id": "551", "market_family": None,
        "confidence": 64.2, "c_hat": 64.2,
        "confidence_calibrated": 64.2,
        "raw_prob": 64.2, "raw_prob_unshrunk": 64.2,
        "halves_shrunk_prob": 60.9,
        "p_model_pct": 17.419, "implied_prob": 16.598258424446545,
        "claimed_raw_edge_pts": 47.6017, "raw_edge": 47.6017,
        "value_edge": 47.6, "ev_value": 193.4,
        "thin_data": False, "odds_age_hours": 0.0,
        "evidence_verdict": "SUPPORTED",
        "evidence_audit_stale": False,
        "goal_verifier": {"evidence_audit": {
            "verdict": "SUPPORTED",
            "audited_market": "Multiscores",
            "audited_specifier": "",
            "audited_outcome": "1:0, 2:0 or 3:0",
            "audited_odds": 4.57,
            "method": "rederived_from_bucket_evidence",
            "evidence_stale": False,
            "accepted_verdict": "SUPPORTED"}},
        "gate_labels": ["arbiter_chosen_leg_regate"],
        "bookAs": {"market_name": "Multiscores", "specifier": "",
                   "selection_desc": "1:0, 2:0 or 3:0",
                   "market_id": "551"},
        "arbiter": {
            "chosen_engine": "oracle",
            "final_pick": {
                "event_id": "sr:match:76638436",
                "market": "Multiscores", "specifier": "",
                "outcome": "1:0, 2:0 or 3:0", "odds": 4.57,
                "probability": 0.17419,
                "chosen_engine": "oracle",
            },
        },
    }


class RamthaExactFinal(unittest.TestCase):
    def test_exact_completion_places_signed_final_as_itself(self):
        # Test-change-reason: Peter 30 Dec 2026 11:02pm WAT
        # approved named exception never force. This final
        # fails Lottery fence, so it is not placed anywhere,
        # exact coverage names the exception, faults empty.
        leg = slip_builder._exact_final_leg(ramtha_row())
        self.assertAlmostEqual(leg["confidence"], 17.4, places=1)
        self.assertNotIn("raw_prob_unshrunk", leg)
        cfg = slip_builder.load_config(os.path.join(
            os.path.dirname(__file__), "..", "slips_config.json"))
        built = {c["name"]: {"legs": [], "notes": []}
                 for c in cfg["categories"]}
        record = slip_builder._complete_exact_final_coverage(
            built, [ramtha_row()], cfg,
            regen_time="2026-12-25T13:50:00+01:00")
        self.assertEqual(record["exact_covered"], 0, record)
        self.assertEqual(record["exact_uncovered_event_ids"], [])
        self.assertEqual(record["faults"], [])
        self.assertEqual(
            record["exact_named_exceptions"][0]["exception_code"],
            # rule-map: D37 effect=exclusion
            "signed_final_lottery_fence_exception")
        placed = [(name, leg) for name, info in built.items()
                  for leg in info.get("legs") or []
                  if leg.get("market") == "Multiscores"]
        self.assertEqual(placed, [])

    def test_hybrid_row_restamps_calibrated_and_lb_claims(self):
        # 31 Dec 2026 board: confidence already carried the
        # signed final probability, so the stale check passed,
        # while c_hat, confidence_calibrated and lb_ev still
        # described the other engine leg. Twelve of fourteen
        # uncovered or exception finals were such hybrids: the
        # builder routed and excepted them on the stale lower
        # bound, the verifier recomputed on the signed final
        # lower bound, and the reasons split. The signed final
        # record is the authority for every claim field.
        row = ramtha_row()
        row["confidence"] = 43.5
        row["c_hat"] = 53.1
        row["confidence_calibrated"] = 53.1
        row["lb_ev"] = -0.2331
        row["lower_bound_ev"] = -0.2331
        row["odds"] = 1.9
        row["implied_prob"] = 48.6
        final = row["arbiter"]["final_pick"]
        final.update({"odds": 1.9, "probability": 0.435,
                      "lb_ev": -0.3583,
                      "lower_bound_ev": -0.3583,
                      "lb_basis": "push_included_v2",
                      "p_push": 0.0})
        leg = slip_builder._exact_final_leg(row)
        # Coherence normalise discounts the signed probability
        # into one confidence truth: every confidence field
        # carries the same number, never the stale 53.1 beside
        # the signed 43.5, and the lower bound is recomputed
        # on that basis beside the signed final lower bound.
        self.assertAlmostEqual(
            leg["confidence"], leg["c_hat"], places=1)
        self.assertAlmostEqual(
            leg["confidence_calibrated"], leg["c_hat"], places=1)
        self.assertNotAlmostEqual(leg["c_hat"], 53.1, places=1)
        self.assertAlmostEqual(leg["lb_ev"], -0.3583, places=2)
        self.assertIn("exact_final_probability_restamped", leg)

    def test_huge_final_probability_refuses_restamp(self):
        row = ramtha_row()
        row["arbiter"]["final_pick"]["probability"] = 10 ** 400
        leg = slip_builder._exact_final_leg(row)
        self.assertEqual(leg["confidence"], 64.2)
        self.assertNotIn("exact_final_probability_restamped", leg)

    def test_huge_row_confidence_does_not_crash(self):
        row = ramtha_row()
        row["confidence"] = 10 ** 400
        leg = slip_builder._exact_final_leg(row)
        self.assertAlmostEqual(leg["confidence"], 17.4, places=1)

    def test_string_probability_refuses_restamp(self):
        row = ramtha_row()
        row["arbiter"]["final_pick"]["probability"] = "0.17419"
        leg = slip_builder._exact_final_leg(row)
        self.assertEqual(leg["confidence"], 64.2)
        self.assertNotIn("exact_final_probability_restamped", leg)

    def test_missing_implied_derives_from_final_odds(self):
        row = ramtha_row()
        row.pop("implied_prob")
        leg = slip_builder._exact_final_leg(row)
        self.assertAlmostEqual(leg["implied_prob"], 100.0 / 4.57,
                               places=1)
        self.assertLess(abs(leg["value_edge"]), 5.0)
        self.assertLess(leg["ev_value"], 0)

    def test_stale_implied_derives_from_final_odds(self):
        row = ramtha_row()
        row["implied_prob"] = 63.7
        leg = slip_builder._exact_final_leg(row)
        self.assertAlmostEqual(leg["implied_prob"], 100.0 / 4.57,
                               places=1)
        self.assertLess(abs(leg["value_edge"]), 5.0)

    def test_low_implied_derives_from_final_odds(self):
        for bad in (-50.0, 0.0, 2.0, 5.0):
            row = ramtha_row()
            row["implied_prob"] = bad
            leg = slip_builder._exact_final_leg(row)
            self.assertAlmostEqual(
                leg["implied_prob"], 100.0 / 4.57, places=1,
                msg="implied %r" % bad)
            self.assertLess(abs(leg["value_edge"]), 5.0)

    def test_lawful_devigged_implied_kept(self):
        row = ramtha_row()
        row["implied_prob"] = 17.0
        leg = slip_builder._exact_final_leg(row)
        self.assertEqual(leg["implied_prob"], 17.0)
        self.assertAlmostEqual(leg["value_edge"], 0.4, places=1)

    def test_huge_odds_do_not_crash_or_invent_edge(self):
        row = ramtha_row()
        row["odds"] = 10 ** 400
        row["arbiter"]["final_pick"]["odds"] = 10 ** 400
        row.pop("implied_prob")
        leg = slip_builder._exact_final_leg(row)
        self.assertAlmostEqual(leg["confidence"], 17.4, places=1)
        self.assertNotIn("value_edge", leg)
        self.assertNotIn("ev_value", leg)
        self.assertNotIn("implied_prob", leg)

    def test_different_event_id_returns_row_untouched(self):
        row = ramtha_row()
        row["arbiter"]["final_pick"]["event_id"] = "sr:match:999"
        leg = slip_builder._exact_final_leg(row)
        self.assertEqual(leg["confidence"], 64.2)
        self.assertNotIn("exact_final_probability_restamped", leg)

    def test_producer_clears_stale_unshrunk_on_chosen_leg(self):
        row = ramtha_row()
        row.update({
            "market": "1st Half - Home Clean Sheet",
            "outcome": "Yes", "odds": 1.57,
            "arbiter_final": False,
        })
        row.pop("arbiter")
        final = {
            "event_id": "sr:match:76638436",
            "market": "Multiscores", "specifier": "",
            "outcome": "1:0, 2:0 or 3:0", "odds": 4.57,
            "probability": 0.17419, "lower_bound_ev": -0.20395,
            "chosen_engine": "oracle", "agreement": False,
            "thin_data": False, "data_tier": "full",
            "market_family": None, "market_id": "551",
        }
        card = {
            "leg": {"market_name": "Multiscores", "specifier": "",
                    "outcome": "1:0, 2:0 or 3:0"},
            "decision": "pick", "no_bet_reason": None,
            "core": {"raw_probability": 0.17419,
                     "fair_probability": 0.16598,
                     "audit": {"status": "SUPPORTED"}},
        }
        result = {"fixtures": [{
            "event_id": "sr:match:76638436",
            "final_pick": final,
            "record": {"path": "deterministic_fallback",
                       "reason": "checker", "slip_eligible": False,
                       "gate_failures": []},
            "goat_card": {"leg": {"market_name":
                                  "1st Half - Home Clean Sheet",
                                  "specifier": "", "outcome": "Yes"},
                          "decision": "pick", "core": {}},
            "oracle_card": card, "presentation": None,
        }]}
        applied = producer.apply_to_verdicts(
            result, [copy.deepcopy(row)])[0]
        self.assertNotIn("raw_prob_unshrunk", applied)
        self.assertNotIn("halves_shrunk_prob", applied)
        coherence_gate.normalise(applied)
        self.assertAlmostEqual(applied["confidence"], 17.4,
                               places=1)


if __name__ == "__main__":
    unittest.main()
