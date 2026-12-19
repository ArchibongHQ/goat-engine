"""Early integrity shadow: record-only, zero pick changes.

Four lessons, shadow/integrity only: verifier swap record coherence,
lambda inconsistency flag, handicap win/push/lose split, second-half
game-state shadow instrumentation. Nothing here selects, gates, books
or mutates a verdict.
"""
import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import early_integrity_shadow as eis


def verdict(**kw):
    v = {
        "eventId": "sr:match:1", "home": "A", "away": "B",
        "verdict": "SELECTION", "market": "Asian Handicap",
        "market_family": "asian_handicap", "market_id": "16",
        "specifier": "hcp=-1", "outcome": "Home -1", "odds": 1.9,
        "confidence": 62.0, "raw_prob": 71.0, "p_push": 0.19,
        "rationale": ("Model lambda H 1.80 / A 0.90 (total 2.70; "
                      "book-implied total 2.65 where available; "
                      "league mean 2.60) from de-vigged odds."),
        "evaluated_families": {
            "halves": {"reason": "Half lambdas 1H 1.21 / 2H 1.49 (halves n=8)."},
            "second_half_goals": {"reason": "2nd-half lambda 1.49: priced."},
        },
        "bookAs": {"market_name": "Asian Handicap", "specifier": "hcp=-1",
                   "selection_desc": "Home -1", "market_id": "16"},
    }
    v.update(kw)
    return v


class TestSwapCoherence(unittest.TestCase):
    def test_coherent_swap_passes(self):
        v = verdict(goal_verifier={
            "action": "SWAP", "trigger": "M1",
            "swap": {"market": "Double Chance", "outcome": "Home or Draw",
                     "odds": 1.3, "specifier": "", "reason": "chat gain"},
            "swap_target_audit": {"verdict": "SUPPORTED"}})
        row = eis.integrity_row(v)
        self.assertEqual(row["swap"]["flags"], [])
        self.assertTrue(row["swap"]["coherent"])

    def test_swap_without_original_record_flagged(self):
        v = verdict(goal_verifier={"action": "SWAP", "trigger": "M1"})
        flags = eis.integrity_row(v)["swap"]["flags"]
        self.assertIn("swap_missing_original_record", flags)
        self.assertIn("swap_missing_target_audit", flags)

    def test_swap_that_did_not_change_pick_flagged(self):
        v = verdict(goal_verifier={
            "action": "SWAP",
            "swap": {"market": "Asian Handicap", "outcome": "Home -1",
                     "odds": 1.9, "specifier": "hcp=-1"},
            "swap_target_audit": {"verdict": "SUPPORTED"}})
        self.assertIn("swap_final_equals_original",
                      eis.integrity_row(v)["swap"]["flags"])

    def test_swap_target_named_in_reason_but_not_final_flagged(self):
        # Real early-board shape (19 Dec 2026): swap block holds the
        # final pick while the reason names a different swap target.
        v = verdict(goal_verifier={
            "action": "SWAP",
            "swap": {"market": "Asian Handicap", "outcome": "Home -1",
                     "odds": 1.9, "specifier": "hcp=-1",
                     "reason": "M1: swap to Double Chance Home or Draw "
                               "@1.30 (gain +5.0 pts)"},
            "swap_target_audit": {"verdict": "SUPPORTED"}})
        flags = eis.integrity_row(v)["swap"]["flags"]
        self.assertIn("swap_final_equals_original", flags)
        self.assertIn("swap_target_not_applied", flags)

    def test_swap_block_without_swap_action_flagged(self):
        v = verdict(goal_verifier={
            "action": "KEEP",
            "swap": {"market": "Double Chance", "outcome": "Home or Draw",
                     "odds": 1.3, "specifier": ""}})
        self.assertIn("swap_record_without_swap_action",
                      eis.integrity_row(v)["swap"]["flags"])

    def test_bookas_mismatch_with_final_pick_flagged(self):
        v = verdict(bookAs={"market_name": "Double Chance", "specifier": "",
                            "selection_desc": "Home or Draw",
                            "market_id": "10"})
        self.assertIn("bookas_mismatch_final_pick",
                      eis.integrity_row(v)["swap"]["flags"])


class TestLambdaFlag(unittest.TestCase):
    def test_consistent_lambdas_no_flag(self):
        row = eis.integrity_row(verdict())
        self.assertEqual(row["lambda"]["flags"], [])
        self.assertAlmostEqual(row["lambda"]["lambda_home"], 1.80)
        self.assertAlmostEqual(row["lambda"]["lambda_total"], 2.70)

    def test_split_not_summing_to_total_flagged(self):
        v = verdict(rationale=("Model lambda H 1.80 / A 0.90 (total 3.40; "
                               "book-implied total 2.65 where available)."))
        self.assertIn("lambda_split_total_mismatch",
                      eis.integrity_row(v)["lambda"]["flags"])

    def test_half_lambdas_not_summing_flagged(self):
        v = verdict(evaluated_families={
            "halves": {"reason": "Half lambdas 1H 1.21 / 2H 2.49 (n=8)."}})
        self.assertIn("lambda_halves_total_mismatch",
                      eis.integrity_row(v)["lambda"]["flags"])

    def test_book_model_divergence_flagged_shadow_only(self):
        v = verdict(rationale=("Model lambda H 1.80 / A 0.90 (total 2.70; "
                               "book-implied total 1.60 where available)."))
        row = eis.integrity_row(v)
        self.assertIn("lambda_book_model_divergence", row["lambda"]["flags"])
        self.assertTrue(row["record_only"])

    def test_string_family_values_do_not_crash(self):
        # Golden corpus shape: evaluated_families values can be strings.
        v = verdict(evaluated_families={"halves": "Half lambdas 1H 1.21 / 2H 1.49"})
        row = eis.integrity_row(v)
        self.assertAlmostEqual(row["lambda"]["lambda_2h"], 1.49)

    def test_missing_lambda_is_gap_not_invented(self):
        v = verdict(rationale="No numbers here.", evaluated_families={})
        row = eis.integrity_row(v)
        self.assertIn("lambda_not_recorded", row["lambda"]["flags"])
        self.assertIsNone(row["lambda"]["lambda_home"])

    def test_early_total_only_lambda_split_gap_flagged(self):
        # Early-board shape: totals reason carries lambda_total and the
        # second-half reason the 2H lambda; no home/away split exists.
        v = verdict(rationale="Assigned market.", evaluated_families={
            "totals": {"reason": "Poisson lambda_total 2.60: Over 2.5."},
            "second_half_goals": {"reason": "2nd-half lambda 1.43: priced."}})
        row = eis.integrity_row(v)
        self.assertAlmostEqual(row["lambda"]["lambda_total"], 2.60)
        self.assertIn("lambda_split_not_recorded", row["lambda"]["flags"])
        self.assertNotIn("lambda_not_recorded", row["lambda"]["flags"])

    def test_second_half_lambda_above_total_flagged(self):
        v = verdict(rationale="Assigned market.", evaluated_families={
            "totals": {"reason": "Poisson lambda_total 2.60: Over 2.5."},
            "second_half_goals": {"reason": "2nd-half lambda 2.90: priced."}})
        self.assertIn("lambda_second_half_above_total",
                      eis.integrity_row(v)["lambda"]["flags"])


class TestHandicapSplit(unittest.TestCase):
    def test_win_push_lose_split_from_cover_raw(self):
        # raw_prob is the cover probability (win + half the push, the
        # goat_pricing ah_cover_prob convention): win = raw - push/2,
        # lose = 100 - raw - push/2.
        split = eis.integrity_row(verdict())["handicap_split"]
        self.assertAlmostEqual(split["p_win_pct"], 61.5)
        self.assertAlmostEqual(split["p_push_pct"], 19.0)
        self.assertAlmostEqual(split["p_lose_pct"], 19.5)
        self.assertEqual(split["flags"], [])

    def test_whole_line_missing_push_flagged(self):
        v = verdict()
        del v["p_push"]
        split = eis.integrity_row(v)["handicap_split"]
        self.assertIn("handicap_push_not_recorded", split["flags"])
        self.assertIsNone(split["p_win_pct"])

    def test_incoherent_recorded_split_flagged(self):
        v = verdict(p_win_pct=70.0, p_push_pct=19.0, p_lose_pct=29.0)
        self.assertIn("handicap_recorded_split_sum_mismatch",
                      eis.integrity_row(v)["handicap_split"]["flags"])

    def test_non_handicap_no_split(self):
        v = verdict(market="Over/Under", market_family="totals",
                    specifier="total=2.5", outcome="Over 2.5")
        del v["p_push"]
        self.assertIsNone(eis.integrity_row(v)["handicap_split"])


class TestSecondHalfGameState(unittest.TestCase):
    def test_second_half_pick_gets_game_state_shadow(self):
        v = verdict(market="2nd Half - Total",
                    market_family="second_half_goals",
                    specifier="total=0.5", outcome="Over 0.5")
        del v["p_push"]
        gs = eis.integrity_row(v)["second_half_game_state"]
        self.assertTrue(gs["record_only"])
        total = (gs["p_home_leading_ht"] + gs["p_level_ht"]
                 + gs["p_away_leading_ht"])
        self.assertAlmostEqual(total, 1.0, places=3)
        self.assertGreater(gs["p_home_leading_ht"], gs["p_away_leading_ht"])
        self.assertAlmostEqual(gs["lambda_2h"], 1.49)
        self.assertGreater(gs["p_2h_goal"], 0.7)

    def test_non_second_half_pick_no_game_state(self):
        self.assertIsNone(
            eis.integrity_row(verdict())["second_half_game_state"])

    def test_second_half_without_lambdas_is_gap(self):
        v = verdict(market="2nd Half - Total",
                    market_family="second_half_goals",
                    rationale="none", evaluated_families={})
        gs = eis.integrity_row(v)["second_half_game_state"]
        self.assertIn("second_half_lambda_not_recorded", gs["flags"])


class TestRecordOnlyContract(unittest.TestCase):
    def test_inputs_never_mutated_and_no_pick_fields_emitted(self):
        vs = [verdict(), verdict(eventId="sr:match:2", verdict="NO_BET",
                                 market=None, outcome=None)]
        before = copy.deepcopy(vs)
        rows = eis.integrity_rows(vs)
        self.assertEqual(vs, before)
        for row in rows:
            self.assertTrue(row["record_only"])
            for banned in ("selection", "confidence", "odds", "eligible",
                           "slip_eligible"):
                self.assertNotIn(banned, row)

    def test_summary_counts_flags(self):
        vs = [verdict(goal_verifier={"action": "SWAP"}), verdict()]
        s = eis.summarise(eis.integrity_rows(vs))
        self.assertEqual(s["fixtures"], 2)
        self.assertEqual(s["flag_counts"]["swap_missing_original_record"], 1)
        self.assertTrue(s["record_only"])

    def test_run_writes_sidecar_fail_open(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(eis.run(d)["status"], "inputs_missing")
            json.dump({"verdicts": [verdict()]},
                      open(os.path.join(d, "early_verdicts.json"), "w"))
            s = eis.run(d)
            self.assertEqual(s["status"], "ok")
            self.assertTrue(os.path.exists(
                os.path.join(d, "early_integrity_shadow.json")))
            # The verdicts file itself is untouched.
            doc = json.load(open(os.path.join(d, "early_verdicts.json")))
            self.assertNotIn("integrity", json.dumps(doc))


class TestMergeEarlyWiring(unittest.TestCase):
    def test_helper_writes_sidecar_and_never_raises(self):
        import merge_early
        with tempfile.TemporaryDirectory() as d:
            # Missing input: named, fail-open, no exception.
            self.assertEqual(
                merge_early._run_early_integrity_or_report(d)["status"],
                "inputs_missing")
            with open(os.path.join(d, "early_verdicts.json"), "w") as fh:
                json.dump({"verdicts": [verdict()]}, fh)
            out = merge_early._run_early_integrity_or_report(d)
            self.assertEqual(out["status"], "ok")
            self.assertTrue(os.path.exists(
                os.path.join(d, "early_integrity_shadow.json")))


if __name__ == "__main__":
    unittest.main()
