"""Tests for independent_lambda.py (F6 — the independent lambda).

Covers: the flag defaults OFF and fails closed on a missing table;
rho comes from the fitted tables (never the hand-set -0.1); the DC
grid matches an independent Poisson reference at rho=0 and inflates
the low scorelines at the fitted rho; the ensemble blends Elo 45% /
DC 55% and degrades gracefully (no Elo, no fd coverage, no xG).

The synthetic fd block is built in the REAL packet-block shape
(teams[].season_rates with per-venue goals/xG rates, xg season rates,
base_rates) as carried by football_data.json; one test also loads a
real covered block from the 2 Dec run folder when it is on disk.

Run:  python3 -m unittest test_f6_independent_lambda -v   (from files/tests/)
"""
import json
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import independent_lambda as il  # noqa: E402

REAL_FD_PATH = ("/home/hatch/workspace/daily-runs/2026-12-02"
                "/football_data.json")


def _fd_block(division="E0", covered=True):
    """A real-shaped covered block: home side strong at home, away
    side weak away (Chelsea-like numbers from the 2 Dec packet)."""
    return {
        "covered": covered,
        "division": division,
        "base_rates": {"avg_goals_per_match": 2.7,
                       "avg_home_xg": 1.5, "avg_away_xg": 1.2},
        "teams": {
            "home": {"season_rates": {
                "matches_home": 6, "matches_away": 6, "matches": 12,
                "goals_for_home": 2.33, "goals_against_home": 2.0,
                "goals_for_away": 1.33, "goals_against_away": 1.83,
                "xg_for_home": 1.51, "xg_against_home": 1.49,
                "xg_for_away": 1.04, "xg_against_away": 1.70}},
            "away": {"season_rates": {
                "matches_home": 6, "matches_away": 6, "matches": 12,
                "goals_for_home": 1.10, "goals_against_home": 1.20,
                "goals_for_away": 0.90, "goals_against_away": 1.80,
                "xg_for_home": 1.05, "xg_against_home": 1.30,
                "xg_for_away": 0.85, "xg_against_away": 1.75}},
        },
        "xg": {"league_avg_home_xg": 1.61, "league_avg_away_xg": 1.35},
    }


def _pois(lam, k):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def _independent_1x2(lh, la):
    """Independent Poisson 1X2 from first principles (no model_core).

    The model_core grid covers 0..10 goals inclusive (max_goals=10),
    so this reference sums the same 11x11 grid."""
    ph = pd = pa = 0.0
    for h in range(11):
        for a in range(11):
            p = _pois(lh, h) * _pois(la, a)
            if h > a:
                ph += p
            elif h == a:
                pd += p
            else:
                pa += p
    return ph, pd, pa


class TestFlag(unittest.TestCase):
    def setUp(self):
        self._env = os.environ.pop(il.F6_ENV_VAR, None)
        il._TABLES = None

    def tearDown(self):
        if self._env is None:
            os.environ.pop(il.F6_ENV_VAR, None)
        else:
            os.environ[il.F6_ENV_VAR] = self._env
        il._TABLES = None

    def test_flag_off_by_default(self):
        self.assertFalse(il.F6_ENABLED)
        self.assertFalse(il.is_enabled())

    def test_flag_on_with_env_and_table(self):
        os.environ[il.F6_ENV_VAR] = "1"
        self.assertTrue(il.is_enabled())

    def test_flag_off_when_table_missing(self):
        os.environ[il.F6_ENV_VAR] = "1"
        old_path = il._TABLES_PATH
        il._TABLES_PATH = "/nonexistent/f6_tables.json"
        try:
            self.assertFalse(il.is_enabled())
        finally:
            il._TABLES_PATH = old_path


class TestRho(unittest.TestCase):
    def test_rho_fitted_per_division(self):
        rho, source = il.rho_for("E1")
        self.assertEqual(source, "fitted")
        self.assertAlmostEqual(rho, -0.029, places=3)

    def test_rho_pooled_for_unknown_division(self):
        rho, source = il.rho_for("ZZ")
        self.assertEqual(source, "pooled")
        self.assertAlmostEqual(rho, -0.042, places=3)

    def test_rho_never_the_hand_set_value(self):
        table = il.load_tables()
        self.assertIsNotNone(table)
        self.assertEqual(len(table["rho_per_division"]), 38)
        for div, rho in table["rho_per_division"].items():
            self.assertNotEqual(rho, -0.1, "division %s" % div)
        self.assertNotEqual(table["rho_pooled"], -0.1)


class TestModelProbabilities(unittest.TestCase):
    def test_1x2_sums_to_one(self):
        mp = il.model_probabilities(1.5, 1.2, -0.042)
        total = mp["p_home"] + mp["p_draw"] + mp["p_away"]
        # The 0..10 grid truncates a ~6e-7 tail (recorded as
        # grid_total); the triple sums to exactly the grid total.
        self.assertAlmostEqual(total, mp["grid_total"], places=12)
        self.assertGreater(mp["grid_total"], 0.999999)

    def test_rho_zero_matches_independent_poisson(self):
        mp = il.model_probabilities(1.5, 1.2, 0.0)
        ph, pd, pa = _independent_1x2(1.5, 1.2)
        self.assertAlmostEqual(mp["p_home"], ph, places=9)
        self.assertAlmostEqual(mp["p_draw"], pd, places=9)
        self.assertAlmostEqual(mp["p_away"], pa, places=9)

    def test_fitted_rho_inflates_low_scorelines(self):
        base = il.model_probabilities(1.5, 1.2, 0.0)
        fitted = il.model_probabilities(1.5, 1.2, -0.042)
        # rho < 0 inflates 0-0 and 1-1 (Dixon-Coles tau), so the draw
        # probability rises and the low scorelines rise.
        self.assertGreater(fitted["p_0_0"], base["p_0_0"])
        self.assertGreater(fitted["p_1_1"], base["p_1_1"])
        self.assertGreater(fitted["p_draw"], base["p_draw"])


class TestLambdasForFixture(unittest.TestCase):
    def test_fd_block_xg_first(self):
        out = il.lambdas_for_fixture(fd_block=_fd_block(), prev_xg=None,
                                     elo=None, league_mean=2.7,
                                     division="E0", enrichment=None)
        self.assertFalse(out["abstained"])
        self.assertEqual(out["dc_source"], "fd_rates_xg")
        self.assertTrue(out["xg_available"])
        self.assertFalse(out["npxg_available"])  # penalties not separable
        self.assertEqual(out["elo_weight_used"], 0.0)
        self.assertFalse(out["elo_available"])
        self.assertEqual(out["rho_source"], "fitted")
        self.assertAlmostEqual(out["rho"], -0.039, places=3)  # E0 fitted
        # Strong home side: home lambda above away lambda.
        self.assertGreater(out["lambda_home"], out["lambda_away"])
        self.assertGreater(out["lambda_home"], 1.0)
        self.assertGreater(out["lambda_away"], 0.3)

    def test_elo_blend_tilts_toward_stronger_side(self):
        dc_only = il.lambdas_for_fixture(
            fd_block=_fd_block(), prev_xg=None, elo=None,
            league_mean=2.7, division="E0", enrichment=None)
        with_elo = il.lambdas_for_fixture(
            fd_block=_fd_block(), prev_xg=None,
            elo={"home": {"elo": 1650}, "away": {"elo": 1450}},
            league_mean=2.7, division="E0", enrichment=None)
        self.assertTrue(with_elo["elo_available"])
        self.assertEqual(with_elo["elo_weight_used"], 0.45)
        # Elo says home is 200 points stronger: home lambda rises,
        # away lambda falls, vs the DC-only member.
        self.assertGreater(with_elo["lambda_home"], dc_only["lambda_home"])
        self.assertLess(with_elo["lambda_away"], dc_only["lambda_away"])

    def test_no_elo_dc_carries_100_percent(self):
        out = il.lambdas_for_fixture(fd_block=_fd_block(), prev_xg=None,
                                     elo=None, league_mean=2.7,
                                     division="E0", enrichment=None)
        self.assertEqual(out["elo_weight_used"], 0.0)
        self.assertTrue(any("DC member carries 100%" in p
                            for p in out["provenance"]))

    def test_abstains_when_uncovered_and_no_preview_xg(self):
        out = il.lambdas_for_fixture(
            fd_block=_fd_block(covered=False), prev_xg=None, elo=None,
            league_mean=2.7, division="E0", enrichment=None)
        self.assertTrue(out["abstained"])
        self.assertIsNone(out["lambda_home"])
        self.assertIsNone(out["lambda_away"])

    def test_preview_xg_stands_in_for_uncovered(self):
        out = il.lambdas_for_fixture(
            fd_block=_fd_block(covered=False), prev_xg=(1.8, 0.9),
            elo=None, league_mean=2.7, division="E0", enrichment=None)
        self.assertFalse(out["abstained"])
        self.assertEqual(out["dc_source"], "preview_xg")
        self.assertTrue(out["xg_available"])
        self.assertAlmostEqual(out["lambda_home"], 1.8, places=3)
        self.assertAlmostEqual(out["lambda_away"], 0.9, places=3)

    def test_bad_league_mean_raises(self):
        for bad in (None, 0, -1.0, float("nan")):
            with self.assertRaises(ValueError, msg="league_mean=%r" % bad):
                il.lambdas_for_fixture(fd_block=_fd_block(), prev_xg=None,
                                       elo=None, league_mean=bad,
                                       division="E0", enrichment=None)

    def test_malformed_fd_block_abstains_not_raises(self):
        out = il.lambdas_for_fixture(
            fd_block={"covered": True, "division": "E0"},
            prev_xg=None, elo=None, league_mean=2.7,
            division="E0", enrichment=None)
        self.assertTrue(out["abstained"])

    @unittest.skipUnless(os.path.exists(REAL_FD_PATH),
                         "2 Dec football_data.json not on disk")
    def test_real_covered_block(self):
        fd = json.load(open(REAL_FD_PATH))
        blocks = [b for b in fd.get("blocks", {}).values()
                  if b.get("covered")]
        self.assertTrue(blocks)
        block = blocks[0]
        out = il.lambdas_for_fixture(
            fd_block=block, prev_xg=None, elo=None,
            league_mean=(block.get("base_rates") or {})
            .get("avg_goals_per_match") or 2.7,
            division=block.get("division"), enrichment=None)
        self.assertFalse(out["abstained"])
        self.assertGreater(out["lambda_home"], 0.3)
        self.assertLess(out["lambda_home"], 4.0)
        self.assertGreater(out["lambda_away"], 0.3)
        self.assertLess(out["lambda_away"], 4.0)


if __name__ == "__main__":
    unittest.main()
