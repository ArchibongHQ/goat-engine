"""Lane 4484: prior leakage cutoff, lane 4459 item 5.

The run-wide season pool let a match played after fixture A kickoff,
fetched for later fixture B, enter fixture A prior. These tests pin the
lawful replacement: strict kickoff cutoff, suspect exclusion, printed
denominator and own-window overlap, labelled global fallback, labelled
prior missing.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from prior_cutoff import build_prior  # noqa: E402

KO = 1_000_000


def row(mid, sid, uts, home_corners, away_corners):
    return {"match_id": mid, "season_id": sid, "uts": uts,
            "home": {"corners": home_corners, "fouls": 10.0},
            "away": {"corners": away_corners, "fouls": 12.0}}


class PriorCutoffTest(unittest.TestCase):
    def test_excludes_match_on_or_after_kickoff(self):
        rows = [row(1, 7, KO - 10, 4.0, 6.0),
                row(2, 7, KO, 100.0, 100.0),
                row(3, 7, KO + 10, 100.0, 100.0)]
        p = build_prior(rows, 7, KO, ["corners"])["corners"]
        self.assertEqual(p["value"], 5.0)
        self.assertEqual(p["denominator"], 2)
        self.assertEqual(p["source"], "season")
        self.assertEqual(p["cutoff_uts"], KO)

    def test_suspect_zero_excluded_for_that_family_only(self):
        rows = [row(1, 7, KO - 10, 0.0, 0.0), row(2, 7, KO - 20, 4.0, 6.0)]
        out = build_prior(rows, 7, KO, ["corners", "fouls"],
                          suspect={1: {"corners"}})
        self.assertEqual(out["corners"]["value"], 5.0)
        self.assertEqual(out["corners"]["suspect_excluded"], 1)
        self.assertEqual(out["fouls"]["denominator"], 4)
        self.assertEqual(out["fouls"]["suspect_excluded"], 0)

    def test_global_fallback_labelled(self):
        rows = [row(1, 99, KO - 10, 4.0, 6.0)]
        p = build_prior(rows, 7, KO, ["corners"])["corners"]
        self.assertEqual(p["source"], "global_fallback")
        self.assertEqual(p["value"], 5.0)
        self.assertEqual(p["denominator"], 2)

    def test_prior_missing_labelled_value_none(self):
        rows = [row(1, 7, KO + 10, 4.0, 6.0)]
        p = build_prior(rows, 7, KO, ["corners"])["corners"]
        self.assertEqual(p["source"], "prior_missing")
        self.assertIsNone(p["value"])
        self.assertEqual(p["denominator"], 0)

    def test_denominator_and_own_window_overlap_printed(self):
        rows = [row(1, 7, KO - 10, 4.0, 6.0), row(2, 7, KO - 20, 5.0, 5.0)]
        p = build_prior(rows, 7, KO, ["corners"],
                        own_match_ids=[1])["corners"]
        self.assertEqual(p["denominator"], 4)
        self.assertEqual(p["own_window_overlap"], 1)

    def test_missing_uts_row_excluded_and_counted(self):
        rows = [row(1, 7, None, 100.0, 100.0), row(2, 7, KO - 10, 4.0, 6.0)]
        p = build_prior(rows, 7, KO, ["corners"])["corners"]
        self.assertEqual(p["value"], 5.0)
        self.assertEqual(p["missing_uts_rows"], 1)

    def test_season_pool_preferred_over_global(self):
        rows = [row(1, 7, KO - 10, 4.0, 6.0), row(2, 99, KO - 10, 20.0, 20.0)]
        p = build_prior(rows, 7, KO, ["corners"])["corners"]
        self.assertEqual(p["source"], "season")
        self.assertEqual(p["value"], 5.0)


if __name__ == "__main__":
    unittest.main()
