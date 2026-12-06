#!/usr/bin/env python3
"""Tests for pi_ratings.py (E1 + P4) — run from the pipeline files dir:

    python3 tests/test_e1_pi_ratings.py
    python3 -m unittest discover -s tests -v

The algorithm tests use the published SmartBet worked example as the oracle
(home rating 0.300, away rating -0.100, 3-0 win -> home 0.359, away -0.159,
cross-spill +0.041) and the Constantinou & Fenton (2013) constants.
"""

import json
import math
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGING = os.path.dirname(HERE)
# Live layout: pi_ratings.py lives beside acquire.py in the run folder, not
# in files/. Resolve from the LIVE files/ dir ONLY — the test must exercise
# the code that ships. There is deliberately NO fallback to the 1 Dec run
# folder (or any other copy): if the live module is missing the import
# must fail loudly here, never silently test a stale copy. (Fixed 3 Dec
# 2026: the old candidate order put the 1 Dec copy first, so chunked runs
# tested the old module while the single-process suite got the live one
# from sys.modules and errored 23/23.)
_CANDIDATES = [
    STAGING,
]
def _find_script(name):
    for _d in _CANDIDATES:
        _p = os.path.join(_d, name)
        if os.path.exists(_p):
            return _p
    return os.path.join(STAGING, name)
PI_SCRIPT = _find_script("pi_ratings.py")
# Force the live module even if an earlier test module already imported a
# pi_ratings under this name from elsewhere: drop any cached entry whose
# file is not the live one, so `import pi_ratings` below binds the code
# that ships, in single-process discovery as well as standalone.
_live_path = os.path.abspath(PI_SCRIPT)
_cached = sys.modules.get("pi_ratings")
if _cached is not None:
    _cached_file = getattr(_cached, "__file__", None)
    if _cached_file is None or os.path.abspath(_cached_file) != _live_path:
        del sys.modules["pi_ratings"]
sys.path.insert(0, os.path.dirname(PI_SCRIPT))

import pi_ratings as pr  # noqa: E402


class TestExpectedGoals(unittest.TestCase):
    def test_zero(self):
        self.assertEqual(pr.expected_goals(0.0), 0.0)

    def test_positive(self):
        # 10^(0.3/3) - 1 = 10^0.1 - 1
        self.assertAlmostEqual(pr.expected_goals(0.3),
                               10 ** 0.1 - 1, places=6)

    def test_negative_is_mirror(self):
        self.assertAlmostEqual(pr.expected_goals(-0.3),
                               -pr.expected_goals(0.3), places=9)

    def test_expected_goal_diff(self):
        # SmartBet example: home 0.300, away -0.100 -> ~0.34
        self.assertAlmostEqual(
            pr.expected_goal_diff(0.300, -0.100), 0.3387, places=3)


class TestDampedStep(unittest.TestCase):
    def test_zero_error(self):
        self.assertEqual(pr.damped_step(0), 0.0)

    def test_values(self):
        # psi(1) = 3*log10(2) = 0.903; psi(2) = 1.431; psi(5) = 2.334
        self.assertAlmostEqual(pr.damped_step(1), 0.90309, places=4)
        self.assertAlmostEqual(pr.damped_step(2), 1.43136, places=4)
        self.assertAlmostEqual(pr.damped_step(5), 2.33445, places=4)

    def test_damping_is_sublinear(self):
        # An error five times as large gives roughly twice the step.
        self.assertLess(pr.damped_step(5) / pr.damped_step(1), 3.0)


class TestUpdateRatings(unittest.TestCase):
    def test_smartbet_worked_example(self):
        # Published worked example (SmartBet): home ratings [0.300, 0.100],
        # away ratings [0.000, -0.100]; match ends 3-0.
        home = [0.300, 0.100]
        away = [0.000, -0.100]
        pr.update_ratings(home, away, 3, 0)
        self.assertAlmostEqual(home[0], 0.359, places=3)
        self.assertAlmostEqual(away[1], -0.159, places=3)
        self.assertAlmostEqual(home[1], 0.141, places=3)
        self.assertAlmostEqual(away[0], -0.041, places=3)

    def test_zero_sum_preserved(self):
        home = [0.5, -0.2]
        away = [0.1, 0.4]
        before = sum(home) + sum(away)
        pr.update_ratings(home, away, 2, 2)
        self.assertAlmostEqual(sum(home) + sum(away), before, places=9)

    def test_draw_when_expected_is_home_win_moves_ratings_down_for_home(self):
        home = [0.8, 0.8]
        away = [-0.8, -0.8]
        pr.update_ratings(home, away, 0, 0)
        self.assertLess(home[0], 0.8)
        self.assertGreater(away[1], -0.8)

    def test_four_arg_dict_call_still_raises_type_error(self):
        # The D5 dict form needs away_goals: a 4-arg call whose first
        # args are not rating-pair lists is a mistake, and must fail
        # exactly as the old 5-arg signature did (pins the overload
        # guard added with the E1 pair form, 3 Dec 2026).
        with self.assertRaises(TypeError):
            pr.update_ratings({}, "A", "B", 1)

    def test_big_win_counts_less_than_proportionally(self):
        h1, a1 = [0.0, 0.0], [0.0, 0.0]
        h5, a5 = [0.0, 0.0], [0.0, 0.0]
        pr.update_ratings(h1, a1, 1, 0)
        pr.update_ratings(h5, a5, 5, 0)
        self.assertLess(h5[0] / h1[0], 5.0)
        self.assertGreater(h5[0] / h1[0], 1.0)


class TestShrink(unittest.TestCase):
    def test_zero_matches_shrinks_to_mean(self):
        self.assertEqual(pr.shrink(1.5, 0), 0.0)

    def test_half_weight_at_k(self):
        self.assertAlmostEqual(pr.shrink(1.0, 6, k=6), 0.5)

    def test_large_n_keeps_rating(self):
        self.assertAlmostEqual(pr.shrink(1.0, 6000, k=6), 1.0, places=2)


class TestComputeRatings(unittest.TestCase):
    def _matches(self):
        from datetime import date
        return {"E0": [
            (date(2026, 8, 15), "Alpha", "Beta", 2, 0),
            (date(2026, 8, 22), "Beta", "Alpha", 1, 1),
            (date(2026, 12, 1), "Alpha", "Beta", 3, 0),  # on run date: excluded
            (date(2026, 12, 5), "Alpha", "Beta", 0, 4),  # after: excluded
        ]}

    def test_no_look_ahead(self):
        from datetime import date
        ratings, replayed = pr.compute_ratings(
            self._matches(), date(2026, 12, 1))
        self.assertEqual(replayed["E0"], 2)
        self.assertEqual(ratings["E0"]["Alpha"]["matches"], 2)

    def test_new_team_starts_at_zero(self):
        from datetime import date
        ratings, _ = pr.compute_ratings(
            {"E0": [(date(2026, 8, 15), "Alpha", "Beta", 1, 0)]},
            date(2026, 9, 1))
        # pred_gd 0, error 1, step 3*log10(2), lambda 0.035.
        self.assertAlmostEqual(
            ratings["E0"]["Alpha"]["pi_home"],
            0.035 * 3 * math.log10(2), places=6)
        self.assertEqual(ratings["E0"]["Beta"]["matches"], 1)

    def test_deterministic(self):
        from datetime import date
        r1, _ = pr.compute_ratings(self._matches(), date(2026, 12, 1))
        r2, _ = pr.compute_ratings(self._matches(), date(2026, 12, 1))
        self.assertEqual(r1, r2)

    def test_thin_flag(self):
        from datetime import date
        ratings, _ = pr.compute_ratings(
            {"E0": [(date(2026, 8, 15), "Alpha", "Beta", 1, 0)]},
            date(2026, 9, 1))
        self.assertTrue(ratings["E0"]["Alpha"]["thin_data"])
        self.assertTrue(ratings["E0"]["Beta"]["thin_data"])


class TestFixtureBlock(unittest.TestCase):
    def _ratings(self):
        return {"E0": {
            "Alpha": {"pi_home": 0.6, "pi_away": 0.4, "matches": 50,
                      "last_match_date": "2026-11-28", "thin_data": False},
            "Beta": {"pi_home": -0.5, "pi_away": -0.3, "matches": 50,
                     "last_match_date": "2026-11-28", "thin_data": False},
        }}

    def test_covered_block(self):
        b = pr.build_fixture_block(self._ratings(), "E0", "Alpha", "Beta",
                                   "2026-12-01")
        self.assertTrue(b["covered"])
        f = b["features"]
        # The module rounds the shrunk inputs to 6dp before the transform,
        # so the test must do the same (float rounding edge, not a bug).
        hh = round(pr.shrink(0.6, 50), 6)
        aa = round(pr.shrink(-0.3, 50), 6)
        self.assertAlmostEqual(f["pi_expected_gd"],
                               round(pr.expected_goal_diff(hh, aa), 6),
                               places=6)
        self.assertTrue(f["pi_covered"])
        self.assertFalse(f["pi_any_thin"])
        self.assertFalse(f["pi_any_stale"])

    def test_uncovered_division(self):
        b = pr.build_fixture_block(self._ratings(), None, "Alpha", "Beta",
                                   "2026-12-01")
        self.assertFalse(b["covered"])
        self.assertIn("reason", b)
        f = b["features"]
        self.assertEqual(f["pi_home_home"], 0.0)
        self.assertFalse(f["pi_covered"])
        self.assertTrue(f["pi_any_thin"])
        self.assertIsNone(f["pi_expected_gd_raw"])

    def test_one_side_unrated(self):
        b = pr.build_fixture_block(self._ratings(), "E0", "Alpha", "Gamma",
                                   "2026-12-01")
        self.assertFalse(b["covered"])
        self.assertIn("Gamma", b["reason"])

    def test_stale_flag(self):
        ratings = {"E0": {
            "Old": {"pi_home": 0.5, "pi_away": 0.5, "matches": 90,
                    "last_match_date": "2023-05-07", "thin_data": False},
            "Beta": {"pi_home": -0.5, "pi_away": -0.3, "matches": 50,
                     "last_match_date": "2026-11-28", "thin_data": False},
        }}
        b = pr.build_fixture_block(ratings, "E0", "Old", "Beta", "2026-12-01")
        self.assertTrue(b["covered"])
        self.assertTrue(b["home"]["stale"])
        self.assertTrue(b["features"]["pi_home_stale"])
        self.assertTrue(b["features"]["pi_any_stale"])


class TestLoadMatches(unittest.TestCase):
    def test_synthetic_corpus(self):
        with tempfile.TemporaryDirectory() as td:
            raw = os.path.join(td, "raw", "2526")
            os.makedirs(raw)
            with open(os.path.join(raw, "E0.csv"), "w") as f:
                f.write("Div,Date,HomeTeam,AwayTeam,FTHG,FTAG\n")
                f.write("E0,15/08/2025,Alpha,Beta,2,0\n")
                f.write("E0,16/08/2025,Gamma,Delta,,\n")  # bad row: skipped
                f.write("E0,not-a-date,Alpha,Beta,1,1\n")  # bad row: skipped
            matches, stats = pr.load_matches(td, ("2526",))
            self.assertEqual(len(matches["E0"]), 1)
            self.assertEqual(stats["rows_read"], 1)
            self.assertEqual(stats["rows_skipped"], 2)
            self.assertEqual(matches["E0"][0][1], "Alpha")


class TestEndToEnd(unittest.TestCase):
    def _build_run_dir(self, td):
        fd_dir = os.path.join(td, "football_data")
        raw = os.path.join(fd_dir, "raw", "2526")
        os.makedirs(raw)
        rows = [
            ("E0", "15/08/2025", "Alpha", "Beta", 2, 0),
            ("E0", "16/08/2025", "Beta", "Alpha", 1, 1),
            ("E0", "22/08/2025", "Alpha", "Gamma", 0, 1),
            ("E0", "23/08/2025", "Gamma", "Beta", 3, 1),
        ]
        with open(os.path.join(raw, "E0.csv"), "w") as f:
            f.write("Div,Date,HomeTeam,AwayTeam,FTHG,FTAG\n")
            for r in rows:
                f.write("%s,%s,%s,%s,%d,%d\n" % r)
        dry = {"run_date": "2026-12-01", "blocks": [
            {"eventId": "sr:match:1", "division": "E0",
             "home_team": {"football_data_name": "Alpha"},
             "away_team": {"football_data_name": "Beta"}},
            {"eventId": "sr:match:2", "division": "E0",
             "home_team": {"football_data_name": "Gamma"},
             "away_team": {"football_data_name": "Alpha"}},
            {"eventId": "sr:match:3", "division": None,
             "home_team": {"football_data_name": None},
             "away_team": {"football_data_name": None}},
        ]}
        with open(os.path.join(fd_dir, "dryrun_2026-12-01.json"), "w") as f:
            json.dump(dry, f)
        events = [{"eventId": "sr:match:1", "home": "Alpha", "away": "Beta"},
                  {"eventId": "sr:match:2", "home": "Gamma", "away": "Alpha"},
                  {"eventId": "sr:match:3", "home": "X", "away": "Y"}]
        with open(os.path.join(td, "events.json"), "w") as f:
            json.dump(events, f)
        return fd_dir

    def test_cli_attach_and_outputs(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = os.path.join(td, "2026-12-01")
            os.makedirs(run_dir)
            fd_dir = self._build_run_dir(run_dir)
            r = subprocess.run(
                [sys.executable, PI_SCRIPT,
                 "--date", "2026-12-01", "--run-dir", run_dir,
                 "--fd-dir", fd_dir, "--seasons", "2526", "--attach"],
                capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            summary = json.loads(r.stdout)
            self.assertEqual(summary["matches_replayed"], 4)
            self.assertEqual(summary["teams_rated"], 3)
            self.assertEqual(summary["covered_in_events"], 2)
            self.assertTrue(os.path.exists(
                os.path.join(run_dir, "pi_ratings.json")))
            cov = json.load(open(os.path.join(
                run_dir, "pi_ratings_coverage.json")))
            self.assertEqual(cov["coverage"]["fixtures"]["covered"], 2)
            self.assertEqual(cov["coverage"]["fixtures"]["uncovered"], 1)
            events = json.load(open(os.path.join(run_dir, "events.json")))
            self.assertTrue(events[0]["pi_ratings"]["covered"])
            self.assertFalse(events[2]["pi_ratings"]["covered"])
            # Thin: every team has <= 3 matches here.
            self.assertTrue(events[0]["pi_ratings"]["features"]["pi_any_thin"])

    def test_missing_corpus_exits_2(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = os.path.join(td, "2026-12-01")
            os.makedirs(run_dir)
            r = subprocess.run(
                [sys.executable, PI_SCRIPT,
                 "--date", "2026-12-01", "--run-dir", run_dir],
                capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
