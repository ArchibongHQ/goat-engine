#!/usr/bin/env python3
"""Tests for feature_discipline.py (D6). Unittest, stdlib only."""
import unittest

from feature_discipline import (demote_form, discipline_summary,
                                feature_cell, injury_lambda_factor,
                                require_as_of, rest_factor_thresholded,
                                stamp_as_of)


class TestDemoteForm(unittest.TestCase):
    def test_form_equals_baseline_is_baseline(self):
        self.assertEqual(demote_form(1.5, 1.5), 1.5)

    def test_hot_run_moves_only_a_quarter_capped(self):
        # Form 2.60 vs baseline 2.03 (the research's hot-team example,
        # in ppg units): deviation 0.57 * 0.25 = 0.1425, capped at 0.10.
        self.assertAlmostEqual(demote_form(2.60, 2.03), 2.13)
        # A small deviation survives at quarter weight, uncapped.
        self.assertAlmostEqual(demote_form(1.70, 1.50), 1.55)

    def test_cold_run_symmetrical(self):
        self.assertAlmostEqual(demote_form(0.50, 1.50), 1.40)

    def test_rejects_non_numeric(self):
        with self.assertRaises(ValueError):
            demote_form("hot", 1.5)


class TestRestThresholded(unittest.TestCase):
    def test_none_is_neutral(self):
        self.assertEqual(rest_factor_thresholded(None), 1.0)
        self.assertEqual(rest_factor_thresholded(None, 6), 1.0)

    def test_mid_range_days_have_no_effect(self):
        # 4-5 days: the evidence gives no effect — exactly 1.0.
        self.assertEqual(rest_factor_thresholded(4), 1.0)
        self.assertEqual(rest_factor_thresholded(5), 1.0)
        self.assertEqual(rest_factor_thresholded(5, 6), 1.0)

    def test_short_rest_thresholded(self):
        self.assertEqual(rest_factor_thresholded(3), 0.99)
        self.assertEqual(rest_factor_thresholded(2), 0.99)
        self.assertEqual(rest_factor_thresholded(1, 2), 0.99)
        # Short rest AND congested: the full -2%.
        self.assertEqual(rest_factor_thresholded(3, 4), 0.98)
        self.assertEqual(rest_factor_thresholded(2, 5), 0.98)

    def test_recovered_capped_at_plus_one(self):
        self.assertEqual(rest_factor_thresholded(6), 1.01)
        self.assertEqual(rest_factor_thresholded(9), 1.01)

    def test_range_bounded(self):
        for days in range(0, 11):
            for m in (None, 0, 3, 4, 7):
                f = rest_factor_thresholded(days, m)
                self.assertGreaterEqual(f, 0.98)
                self.assertLessEqual(f, 1.01)

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            rest_factor_thresholded("tired")


class TestInjuryReplacementGap(unittest.TestCase):
    def test_no_absences_is_neutral(self):
        self.assertEqual(injury_lambda_factor([])["factor"], 1.0)
        self.assertEqual(injury_lambda_factor(None)["factor"], 1.0)

    def test_vendor_illustration_reproduces(self):
        # 0.50 xG/90 striker, team 1.50 xG/90 -> share 1/3, no adequate
        # replacement (gap 1.0), confirmed, fresh: cut = 1/3*1*1*0.30.
        out = injury_lambda_factor(
            [{"name": "Striker", "xg_xa_per90": 0.50, "replacement_gap": 1.0,
              "status": "confirmed", "fresh": True}], team_xg_pg=1.50)
        self.assertAlmostEqual(out["cut"], 0.10)
        self.assertAlmostEqual(out["factor"], 0.90)

    def test_doubtful_counts_half(self):
        full = injury_lambda_factor(
            [{"share": 0.30, "replacement_gap": 1.0, "status": "confirmed"}])
        half = injury_lambda_factor(
            [{"share": 0.30, "replacement_gap": 1.0, "status": "doubtful"}])
        self.assertAlmostEqual(half["cut"], full["cut"] / 2)

    def test_long_term_mostly_priced_in(self):
        fresh = injury_lambda_factor(
            [{"share": 0.30, "replacement_gap": 1.0, "fresh": True}])
        stale = injury_lambda_factor(
            [{"share": 0.30, "replacement_gap": 1.0, "fresh": False}])
        self.assertAlmostEqual(stale["cut"], fresh["cut"] * 0.25)

    def test_equal_replacement_is_no_cut(self):
        out = injury_lambda_factor(
            [{"share": 0.30, "replacement_gap": 0.0}])
        self.assertEqual(out["factor"], 1.0)

    def test_total_cut_capped_at_twenty_percent(self):
        out = injury_lambda_factor(
            [{"share": 1.0, "replacement_gap": 1.0} for _ in range(5)])
        self.assertEqual(out["cut"], 0.20)
        self.assertEqual(out["factor"], 0.80)

    def test_unquantified_share_raises_not_invented(self):
        with self.assertRaises(ValueError):
            injury_lambda_factor([{"name": "Mystery", "replacement_gap": 1.0}])
        with self.assertRaises(ValueError):
            injury_lambda_factor([{"share": 1.5, "replacement_gap": 1.0}])
        with self.assertRaises(ValueError):
            injury_lambda_factor([{"share": 0.3, "replacement_gap": 1.0,
                                   "status": "maybe"}])


class TestAsOf(unittest.TestCase):
    def test_stamp_adds_as_of_without_mutating(self):
        block = {"goals_for": 1.5}
        stamped = stamp_as_of(block, as_of="2026-12-03T06:00:00+00:00",
                              source="football-data")
        self.assertEqual(stamped["as_of"], "2026-12-03T06:00:00+00:00")
        self.assertEqual(stamped["as_of_source"], "football-data")
        self.assertNotIn("as_of", block)

    def test_stamp_defaults_to_now(self):
        stamped = stamp_as_of({"x": 1})
        self.assertIn("as_of", stamped)
        self.assertIn("T", stamped["as_of"])

    def test_require_as_of(self):
        self.assertEqual(require_as_of({"as_of": "2026-12-03T00:00:00Z"}),
                         "2026-12-03T00:00:00Z")
        with self.assertRaises(ValueError):
            require_as_of({"goals_for": 1.5})
        with self.assertRaises(ValueError):
            require_as_of({})

    def test_feature_cell_shape(self):
        cell = feature_cell(1.5, as_of="2026-12-03T00:00:00Z",
                            source="gismo")
        self.assertEqual(cell, {"value": 1.5,
                               "as_of": "2026-12-03T00:00:00Z",
                               "source": "gismo"})

    def test_discipline_summary_names_the_rule(self):
        s = discipline_summary(form=1.5, rest=1.0, injuries={"factor": 1.0})
        self.assertIn("D6", s["rule"])
        self.assertEqual(s["form"], 1.5)


if __name__ == "__main__":
    unittest.main()
