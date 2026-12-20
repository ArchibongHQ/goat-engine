#!/usr/bin/env python3
"""Tests for the learning integrity measurements.

Each test names the recommendation it pins, in ordinary words, so a
failure says which promise broke.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
import learning_integrity as li


class TestLearningDataset(unittest.TestCase):
    def test_stamp_carries_as_of_model_and_hash(self):
        row = li.stamp_as_of({"event_id": "e1"}, "2026-12-20T06:00:00Z",
                             "model-1", {"a": 1},
                             news_as_of="2026-12-20T05:00:00Z")
        self.assertEqual(row["model_version"], "model-1")
        self.assertEqual(len(row["parameters_hash"]), 64)
        self.assertEqual(row["board_kind"], "morning")

    def test_leakage_after_kickoff_buffer_is_named(self):
        row = {"kickoff": "2026-12-20T15:00:00Z",
               "as_of_snapshot": "2026-12-20T14:55:00Z"}
        self.assertTrue(li.leakage_violations(row))

    def test_disputed_and_void_are_counted_by_league(self):
        rows = [{"grade": "disputed", "league": "A"},
                {"grade": "void", "league": "A"},
                {"grade": "W", "league": "B"}]
        out = li.label_quality(rows)
        self.assertEqual(out["counts"]["disputed"], 1)
        self.assertEqual(out["by_league"]["A"]["void"], 1)

    def test_subset_gap_is_reported(self):
        rows = [{"p_cal": 0.8, "outcome": 1, "is_pick": True},
                {"p_cal": 0.8, "outcome": 0, "is_pick": False}]
        out = li.subset_vs_all_gap(rows)
        self.assertEqual(out["all_candidates"]["n"], 2)
        self.assertIsNotNone(out["brier_gap_selected_minus_all"])


class TestAblation(unittest.TestCase):
    def test_helpful_input_keeps_weight(self):
        rows = []
        for day in range(6):
            for _ in range(20):
                rows.append({"date": "2026-12-%02d" % (day + 1),
                             "outcome": 1, "p_with_news": 0.9,
                             "p_without_news": 0.5, "top20": True})
        out = li.ablation_report(rows)
        self.assertIn("keep the weight", out["decision"])

    def test_missing_input_is_named_not_invented(self):
        out = li.ablation_report([])
        self.assertEqual(out["status"], "missing_input")


class TestIdentityAndStaleOdds(unittest.TestCase):
    def test_precision_and_recall_per_tier(self):
        pairs = [{"tier": "top", "linked": True, "same_team": True},
                 {"tier": "top", "linked": True, "same_team": False},
                 {"tier": "top", "linked": False, "same_team": True}]
        out = li.identity_accuracy(pairs)
        self.assertEqual(out["by_tier"]["top"]["precision"], 0.5)
        self.assertEqual(out["by_tier"]["top"]["recall"], 0.5)

    def test_uncertainty_widens_for_fuzzy_and_stale(self):
        self.assertGreater(li.widened_sd(0.04, 0.5, 120), 0.04)
        self.assertEqual(li.widened_sd(0.04, 1.0, 0), 0.04)

    def test_stale_slope(self):
        rows = [{"odds_age_min": age, "model_p": 0.5,
                 "closing_p": 0.5 + age / 1000.0}
                for age in (0, 60, 120, 180)]
        out = li.stale_odds_slope(rows)
        self.assertGreater(out["slope_per_hour"], 0)


class TestPortfolioAndJointClaims(unittest.TestCase):
    def test_overlap_over_cap_is_labelled_nested(self):
        legs = [{"eventId": "e%d" % i, "market": "M", "outcome": "O"}
                for i in range(10)]
        out = li.slip_overlap({"a": legs, "b": legs[:9]})
        self.assertEqual(len(out["over_cap"]), 1)

    def test_three_joint_numbers_and_conservative_shown(self):
        legs = [{"confidence": 72, "odds": 1.4}] * 5
        out = li.slip_claim(legs)
        self.assertLess(out["conservative"], out["naive_independent"])
        self.assertEqual(out["show_to_subscriber"],
                         out["conservative"])
        self.assertTrue(out["percentage_allowed"])

    def test_joint_percentage_beyond_ten_legs_is_gated(self):
        self.assertFalse(li.joint_claim_gate([{}] * 11, {})["allowed"])
        self.assertTrue(li.joint_claim_gate(
            [{}] * 11, {"over 10 legs": {"n": 300}})["allowed"])

    def test_utility_given_up(self):
        out = li.utility_given_up([{"utility": 3}, {"utility": 2}],
                                  [{"utility": 2}, {"utility": 2}])
        self.assertEqual(out["utility_given_up"], 1)


class TestBackfill(unittest.TestCase):
    def test_price_move_is_flag_only(self):
        record = li.backfill_record(
            {"eventId": "e1", "reason": "price_move",
             "target_odds": 3.0, "final_odds": 3.4,
             "utility_before": 2.0, "utility_after": 1.5})
        self.assertIn("flag only", record["action"])
        self.assertEqual(record["utility_delta"], -0.5)
        self.assertEqual(record["band_drift"], 0.4)


class TestSelfImprovement(unittest.TestCase):
    def test_holm_and_fdr_never_shrink_a_p_value(self):
        for adjusted in (li.holm_adjust([0.01, 0.04, 0.2]),
                         li.fdr_adjust([0.01, 0.04, 0.2])):
            self.assertTrue(all(a >= p for a, p in
                                zip(adjusted, [0.01, 0.04, 0.2])))

    def test_weekly_budget(self):
        out = li.weekly_budget_check(
            ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17"])
        self.assertEqual(out["status"], "budget exceeded")

    def test_ridge_weights_are_capped(self):
        rows = [{"outcome": 1, "x": 1.0}] * 50 + \
               [{"outcome": 0, "x": -1.0}] * 50
        out = li.ridge_logistic_stack(rows, ["x"], prior_weights=[0.0],
                                      max_weekly_change=0.05)
        self.assertLessEqual(abs(out["fitted_weights"][0]), 0.05)

    def test_research_memo_needs_a_testable_hypothesis(self):
        self.assertFalse(li.research_memo_check(
            {"claim": "x"})["admissible"])


class TestVerificationAndReliability(unittest.TestCase):
    def test_swap_inside_noise_is_refused(self):
        self.assertFalse(li.swap_decision(70, 72)["allowed"])
        self.assertTrue(li.swap_decision(70, 80)["allowed"])

    def test_board_checks_name_not_run(self):
        checks = li.board_regression_checks({})
        self.assertEqual(len(checks), 9)
        self.assertTrue(all(c["status"] == "not_run" for c in checks))

    def test_ranking_tie_break_is_deterministic(self):
        rows = [{"eventId": "b", "score": 1.0},
                {"eventId": "a", "score": 1.0}]
        ranked = li.deterministic_ranking(rows)
        self.assertEqual(ranked[0]["eventId"], "a")
        self.assertEqual(ranked, li.deterministic_ranking(
            list(reversed(rows))))

    def test_hard_check_cannot_be_overridden(self):
        self.assertFalse(li.audited_override(
            "HARD", "owner", "reason", "2026-12-20")["allowed"])
        self.assertTrue(li.audited_override(
            "SOFT", "owner", "reason", "2026-12-20")["allowed"])


class TestLedgerAndReport(unittest.TestCase):
    def test_ledger_sequence_rollback_is_a_fault(self):
        out = li.ledger_sequence_check(
            [{"sequence": 2, "entry_hash": "a"},
             {"sequence": 1, "entry_hash": "b", "prev_hash": "a"}])
        self.assertEqual(out["status"], "fault found")

    def test_report_writes_beside_scores(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "outcome_rows.json"),
                      "w") as handle:
                json.dump({"rows": [{"grade": "W", "league": "A"}]},
                          handle)
            report, paths = li.write_report(folder)
            self.assertTrue(all(os.path.exists(p) for p in paths))
            self.assertIn("recommendation_twenty_five_claims_and_ledger",
                          report)



class TestLiveWiring(unittest.TestCase):
    """The measurement layer must be wired, not built and left idle."""

    def test_candidate_rows_carry_as_of_stamps(self):
        import candidate_log
        events = [{"eventId": "e1", "odds": {"retrieved_at":
                   "2026-12-20T06:00:00Z", "markets": [
                       {"name": "Over/Under", "id": 18, "status": 0,
                        "outcomes": {"Over 2.5": 1.9, "Under 2.5": 1.9}}]}}]
        rows, meta = candidate_log.build_rows(
            events, [], [], run_date="2026-12-20",
            used_at="2026-12-20T06:05:00Z")
        self.assertEqual(meta["learning_integrity"]["status"], "stamped")
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(row["as_of_snapshot"],
                             "2026-12-20T06:05:00Z")
            self.assertEqual(len(row["parameters_hash"]), 64)
            self.assertIn("identity_confidence", row)
            self.assertIsNotNone(row["uncertainty_sd"])

    def test_report_page_is_designed_and_names_missing_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            report, paths = li.write_report(folder)
            page = [p for p in paths if p.endswith(".html")]
            self.assertEqual(len(page), 1)
            with open(page[0], encoding="utf-8") as handle:
                html = handle.read()
            self.assertIn("#2E96FF", html)
            self.assertIn("Learning integrity", html)
            self.assertIn("hand labelling", html)

    def test_module_is_registered_for_staging(self):
        import stage_run_chain
        self.assertIn("learning_integrity.py",
                      stage_run_chain.STAGE_FILES)


if __name__ == "__main__":
    unittest.main()
