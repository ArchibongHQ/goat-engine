"""GG-No ban (Peter, 16 Dec 2026 13:24 WAT).

BTTS/GG-No is banned exactly like Under: never select, book or ship.
Only GG-Yes is whitelisted and competes. A story pick whose best
expression is GG-No pivots to the best dominant-team market the
story supports (Asian Handicap preferred when it is that market,
Peter 18 Dec 2026 18:45 WAT), with the pivot and the original
GG-No recorded. Half GG/NG mixed outcomes (Yes/No, No/Yes) are not
flagged by this ban; that decision is recorded in the run rules.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import board_gate
import book_slips_api
import build_feeling_lucky
import goat_merge
import verify_board
import market_register as mr
import merge_main
import safety_gates
import slip_builder
import story_selector as ss
import validate_board


class TestClassifier(unittest.TestCase):
    def test_banned_spellings_and_compounds(self):
        for market, outcome in [
                ("GG/NG", "No"), ("BTTS", "No"),
                ("Both Teams To Score", "No"), ("GG/NG", "GG No"),
                ("BTTS", "BTTS No"), ("GG/NG", "N"),
                ("1X2 & GG/NG", "Home & No"),
                ("1X2 & GG/NG", "Away & no"),
                ("No Draw Both Teams To Score", "No"),
                ("GG/NG 2+", "No"), ("Draw Or GG/NG", "No")]:
            self.assertTrue(mr.is_gg_no(market, outcome), (market, outcome))

    def test_family_arm(self):
        self.assertTrue(mr.is_gg_no("Anything", "No", "btts"))
        self.assertTrue(mr.is_gg_no("Anything", "No", "gg_ng"))
        self.assertFalse(mr.is_gg_no("Anything", "Yes", "btts"))

    def test_yes_whitelisted_and_lookalikes_allowed(self):
        for market, outcome in [
                ("GG/NG", "Yes"), ("BTTS", "Yes"),
                ("Draw Or GG/NG", "Yes"),
                ("Both Halves Under 1.5", "No"),
                ("Draw No Bet", "Home"), ("Over/Under", "Over 1.5"),
                ("Which Team To Score", "Both teams"),
                ("1st Half GG/NG", "Yes/No"),
                ("1st Half GG/NG", "No/Yes")]:
            self.assertFalse(mr.is_gg_no(market, outcome), (market, outcome))


class TestEveryPathRefuses(unittest.TestCase):
    def test_board_gate_rescue_candidate_marked_under(self):
        cand = board_gate._cand_fields(
            {"market": "GG/NG", "outcome": "No", "family": "btts"})
        self.assertTrue(cand["under"])
        self.assertTrue(board_gate._is_under_market("GG/NG", "No"))
        self.assertFalse(board_gate._is_under_market("GG/NG", "Yes"))

    def test_slip_builder_compound_and_spelling(self):
        for leg in ({"market": "GG/NG", "outcome": "No"},
                    {"market": "1X2 & GG/NG", "outcome": "Home & No"},
                    {"market": "GG/NG", "outcome": "GG No"}):
            self.assertTrue(slip_builder.is_under_direction(leg), leg)
            ok, reason = slip_builder.whitelist_check(
                dict(leg, market_family="btts"))
            self.assertFalse(ok, leg)
        ok, _ = slip_builder.whitelist_check(
            {"market": "GG/NG", "outcome": "Yes", "market_family": "btts"})
        self.assertTrue(ok)

    def test_merge_main_mislabelled_family(self):
        self.assertTrue(merge_main.is_under_direction(
            {"market": "GG/NG", "outcome": "No", "market_family": "gg_ng"}))
        self.assertTrue(merge_main.is_under_direction(
            {"market": "GG/NG", "outcome": "No"}))
        self.assertFalse(merge_main.is_under_direction(
            {"market": "GG/NG", "outcome": "Yes", "market_family": "btts"}))

    def test_feeling_lucky_and_safety_gates(self):
        self.assertTrue(build_feeling_lucky._is_under_direction(
            {"market": "GG/NG", "outcome": "No"}))
        self.assertTrue(safety_gates.is_under_direction("GG/NG", "No"))
        self.assertFalse(safety_gates.is_under_direction("GG/NG", "Yes"))

    def test_validate_board_spelling(self):
        self.assertTrue(validate_board.is_under(
            {"market": "GG/NG", "outcome": "GG No",
             "market_family": "btts"}))
        self.assertFalse(validate_board.is_under(
            {"market": "GG/NG", "outcome": "Yes", "market_family": "btts"}))

    def test_verify_board_goat_merge_and_spellings(self):
        self.assertTrue(verify_board._is_under_direction(
            {"market": "GG/NG", "outcome": "No", "market_family": "gg_ng"}))
        self.assertFalse(verify_board._is_under_direction(
            {"market": "GG/NG", "outcome": "Yes", "market_family": "btts"}))
        self.assertTrue(goat_merge._is_under_candidate(
            {"market": "1X2 & GG/NG", "outcome": "Home & No",
             "market_family": "result_and_totals"}))
        self.assertTrue(mr.is_gg_no("GG/NG", "No (GG No)"))
        self.assertTrue(mr.is_gg_no("1X2 & GG/NG", "Home & GG No"))

    def test_booking_bind_drops_gg_no(self):
        bound, reason, _audit = book_slips_api.bind_leg(
            {"market": "GG/NG", "outcome": "No"}, {}, [])
        self.assertIsNone(bound)
        self.assertEqual(reason, "gg_no_banned")


class TestPivotRecordsGgNo(unittest.TestCase):
    def test_unified_pivot_from_gg_no_lands_ah_dominant(self):
        grid, _ = ss.dc_grid(2.6, 0.7)
        central = {"goal_diff": 1.9, "mu_home": 2.6, "mu_away": 0.7,
                   "mu_total": 3.3}
        idx = {"ah_asian": [{"outcomes": {"Home (-1.0)": 2.10,
                                          "Away (+1.0)": 1.80}}]}
        leg, rec = ss.unified_pivot(central, grid, idx, "BTTS", "GG/NG No")
        self.assertEqual(rec["original_story"], "BTTS")
        self.assertEqual(rec["original_market"], "GG/NG No")
        self.assertEqual(rec["dominant_team"], "home")
        if leg is not None:
            self.assertEqual(leg["story"], "RESULT_HANDICAP")
            self.assertTrue(leg["pivoted"])
            self.assertEqual(leg["pivot_original_market"], "GG/NG No")


if __name__ == "__main__":
    unittest.main()
