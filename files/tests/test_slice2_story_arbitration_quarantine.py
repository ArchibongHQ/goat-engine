"""Slice 2 P0: scored story arbitration (not first-hit), exact-by-family,
flag consistency stamped early, unsupported-evidence labels, longshot
cap. C-plus (F-350/F-351): labels are ranking penalty only, never
board-only slip exclusion."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import slip_builder
import slip_eligibility
import story_selector as ss


def leg(story, market, combined, odds=1.8, line=None):
    return {"story": story, "market": market, "line": line, "odds": odds,
            "eligible": True, "score": {"combined": combined}}


class ArbitrationScore(unittest.TestCase):
    def test_higher_scored_later_story_beats_first_hit(self):
        # First story in arbitration order has a weak leg; a later
        # story's leg scores far higher overall -> it must lead.
        verdict = {
            "arbitration_order": ["GOALS", "CORNERS"],
            "story_scores": {"GOALS": {"score": 0.55},
                             "CORNERS": {"score": 0.95}},
            "legs": [leg("GOALS", "Over/Under", 40.0, line=2.5),
                     leg("CORNERS", "Total Corners", 80.0, line=9.5)],
        }
        markets = ss._story_markets_for_verdict(verdict)
        self.assertEqual(markets[0]["story"], "CORNERS")
        self.assertIn("arbitration_score", markets[0])
        self.assertIn("family", markets[0])

    def test_arbitration_score_blends_story_and_combined(self):
        scores = {"GOALS": {"score": 1.0}, "BTTS": {"score": 0.0}}
        a = ss.arbitration_score(leg("GOALS", "Over/Under", 60.0), scores)
        b = ss.arbitration_score(leg("BTTS", "BTTS", 60.0), scores)
        self.assertGreater(a, b)
        c = ss.arbitration_score(leg("BTTS", "BTTS", 100.0), scores)
        self.assertGreater(c, a)  # combined still dominates at extremes

    def test_rank_legs_not_first_hit(self):
        scores = {"GOALS": {"score": 0.9}, "BTTS": {"score": 0.5}}
        legs = [leg("BTTS", "BTTS", 50.0), leg("GOALS", "Over/Under", 50.0)]
        ranked = ss.rank_story_legs(legs, scores, ["BTTS", "GOALS"])
        self.assertEqual(ranked[0]["story"], "GOALS")


class ExactByFamily(unittest.TestCase):
    def test_same_family_same_outcome_meaning_is_exact(self):
        v = {"market": "Total Goals", "outcome": "Over 2.5",
             "story_pick": {"market": "Over/Under", "outcome": "Over 2.5"}}
        self.assertTrue(ss.exact_match_by_family(v))

    def test_same_family_different_line_not_exact(self):
        v = {"market": "Over/Under", "outcome": "Over 1.5",
             "story_pick": {"market": "Over/Under", "outcome": "Over 2.5"}}
        self.assertFalse(ss.exact_match_by_family(v))

    def test_different_family_not_exact(self):
        v = {"market": "BTTS", "outcome": "Yes",
             "story_pick": {"market": "Over/Under", "outcome": "Over 2.5"}}
        self.assertFalse(ss.exact_match_by_family(v))

    def test_family_of_market(self):
        self.assertEqual(ss.family_of_market("Total Corners"), "corners")
        self.assertEqual(ss.family_of_market("Over/Under"), "totals")


class FlagConsistencyEarly(unittest.TestCase):
    def test_stamp_makes_flags_consistent(self):
        v = {"verdict": "SELECTION", "market": "Total Goals",
             "outcome": "Over 2.5", "story_disagrees": True,
             "story_pick": {"market": "Over/Under",
                            "outcome": "Over 2.5"},
             "data_100": 35, "thin_data": False, "thin_reasons": []}
        ss.stamp_story_flags(v)
        self.assertTrue(v["story_exact_match"])
        self.assertFalse(v["story_disagrees"])
        self.assertTrue(v["thin_data"])  # V-T1 reverse direction
        self.assertTrue(v["flag_consistency"]["consistent"])

    def test_stamp_unaligned_disagrees(self):
        v = {"verdict": "SELECTION", "market": "BTTS", "outcome": "Yes",
             "story_disagrees": False,
             "story_pick": {"market": "Over/Under",
                            "outcome": "Over 2.5"}}
        ss.stamp_story_flags(v)
        self.assertFalse(v["story_exact_match"])
        self.assertTrue(v["story_disagrees"])


def verdict(**kw):
    v = {"verdict": "SELECTION", "eventId": 1, "market": "Over/Under",
         "outcome": "Over 2.5", "market_family": "totals", "odds": 1.9,
         "confidence": 65.0, "value_edge": 4.0, "ev_value": 5.0,
         "rationale": "Model lambda H 1.80 / A 1.20 (total 3.00)"}
    v.update(kw)
    return v


CFG = None


def cfg():
    global CFG
    if CFG is None:
        CFG = slip_builder.load_config()
    return CFG


class Quarantine(unittest.TestCase):
    def assertQuarantined(self, v, needle):
        # C-plus (F-350/F-351): the unsupported-evidence label is
        # recorded (quarantine_reasons) and penalty-ranks the leg;
        # it never fences slip eligibility.
        self.assertIn(needle, slip_builder.quarantine_reasons(v, cfg()))
        ok, reason = slip_builder.eligibility(v, cfg())
        self.assertTrue(ok, reason)
        ok2, reason2 = slip_eligibility.eligibility_v2(v, cfg())
        self.assertTrue(ok2, reason2)
        self.assertTrue(slip_builder.board_only(v, cfg()))

    def test_clean_leg_eligible(self):
        ok, _ = slip_builder.eligibility(verdict(), cfg())
        self.assertTrue(ok)
        self.assertFalse(slip_builder.board_only(verdict(), cfg()))

    def test_conf_below_40(self):
        self.assertQuarantined(verdict(confidence=39.9), "conf_below_40")

    def test_edge_nonpos_and_neg_ev(self):
        self.assertQuarantined(
            verdict(value_edge=0.0, ev_value=-1.0), "edge_nonpos_neg_ev")

    def test_edge_nonpos_but_pos_ev_not_quarantined(self):
        ok, _ = slip_builder.eligibility(
            verdict(value_edge=-1.0, ev_value=3.0), cfg())
        self.assertTrue(ok)

    def test_unverifiable_and_unsupported(self):
        # Test-change-reason: audit policy 18 Dec 2026. UNVERIFIABLE
        # stays a labelled, penalty-ranked leg. NOT_SUPPORTED now
        # blocks every slip, so it is no longer eligible under
        # either eligibility function.
        v = verdict(goal_verifier={
            "evidence_audit": {"verdict": "UNVERIFIABLE"}})
        self.assertQuarantined(v, "unsupported_audit")
        v = verdict(goal_verifier={
            "evidence_audit": {"verdict": "NOT_SUPPORTED"}})
        self.assertIn("unsupported_audit",
                      slip_builder.quarantine_reasons(v, cfg()))
        self.assertTrue(slip_builder.board_only(v, cfg()))
        ok, reason = slip_builder.eligibility(v, cfg())
        self.assertFalse(ok)
        self.assertEqual(reason, "audit_not_supported")
        ok2, reason2 = slip_eligibility.eligibility_v2(v, cfg())
        self.assertFalse(ok2)
        self.assertEqual(reason2, "audit_not_supported")

    def test_lambda_below_line(self):
        v = verdict(outcome="Over 3.5",
                    rationale="Model lambda H 1.40 / A 1.10 (total 2.50)")
        self.assertQuarantined(v, "lambda_below_line")

    def test_equal_lambda_labelled_eligible(self):
        v = verdict(rationale="Model lambda H 1.30 / A 1.30 (total 2.60)")
        self.assertQuarantined(v, "equal_lambda")

    def test_longshot_cap(self):
        self.assertQuarantined(verdict(odds=4.01), "longshot_cap")
        ok, _ = slip_builder.eligibility(verdict(odds=4.0), cfg())
        self.assertTrue(ok)

    def test_quarantine_reasons_listed(self):
        reasons = slip_builder.quarantine_reasons(
            verdict(confidence=10.0, odds=9.0), cfg())
        self.assertIn("conf_below_40", reasons)
        self.assertIn("longshot_cap", reasons)


if __name__ == "__main__":
    unittest.main()
