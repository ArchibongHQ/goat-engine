"""End-to-end wiring tests for Slice C (D4/D17/D18/D19) in story_selector.

Covers the staging story_selector.py copy: build_features (P6 state
adjustment, shots split, formation), stats_lambdas (D18), central_estimate
(D17), story_scores (D18 signals), build_legs (D17 corners term), and
select_fixture (D19 halves priors). Plus the no-behaviour-change
regression: with none of the new inputs present, the staging selector's
verdict matches the LIVE selector's verdict on the same fixture.
Run from the staging dir:
    python3 -m unittest test_story_selector_slice_c
"""

import copy
import importlib.util
import os
import sys
import unittest

LIVE_DIR = "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files"
# Stage 1 (5 Dec 2026): in THIS staging dir the story_selector.py copy
# lives in the parent of tests/ — the same layout as the live dir — so
# STAGING_DIR is the parent of this file's directory, NOT LIVE_DIR. The
# old value loaded the LIVE (pre-Stage-1) copy and the tests silently
# verified the wrong module.
STAGING_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(0, LIVE_DIR)

import story_selector as live_ss  # noqa: E402  (live, read-only reference)

# Load the STAGING copy under its own module name (a plain second
# ``import story_selector`` would return the already-imported live
# module). The staging dir goes first on sys.path so the staging copy's
# ``from corners_model import ...`` resolves to the new Slice C modules.
sys.path.insert(0, STAGING_DIR)
# The live selector import above caches the live game_state_priors.
# Drop that cache entry so the staging selector loads the staging
# copy beside it, including state_adjusted_half_tensor.
sys.modules.pop("game_state_priors", None)
_spec = importlib.util.spec_from_file_location(
    "story_selector_slice_c", STAGING_DIR + "/story_selector.py")
ss = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ss)


def _event():
    return {
        "eventId": "sr:match:999999",
        "home": "Test Home",
        "away": "Test Away",
        "league": "Test League",
        "odds": {"markets": [
            {"name": "1X2", "outcomes": {"Home": 2.10, "Draw": 3.40,
                                         "Away": 3.60}},
            {"name": "Over/Under", "outcomes": {"Over 2.5": 2.05,
                                                "Under 2.5": 1.80}},
            {"name": "Total Corners", "outcomes": {"Over 9.5": 1.95,
                                                   "Under 9.5": 1.85}},
            {"name": "1st Half - Total Goals",
             "outcomes": {"Over 0.5": 1.40, "Under 0.5": 2.90}},
            {"name": "2nd Half - Total Goals",
             "outcomes": {"Over 0.5": 1.35, "Under 0.5": 3.10}},
            {"name": "Win Either Half",
             "outcomes": {"Home": 1.65, "Away": 2.30}},
        ]},
    }


def _last5(home_corners=6.0, away_corners=4.5, home_shots=13.0,
           away_shots=11.0, state_mix_home=None, state_mix_away=None,
           shots_split_home=None, shots_split_away=None):
    def side(corners, shots, mix, split):
        d = {"n": 5, "goals_for": 1.4, "goals_against": 1.1,
             "corners": corners, "shots": shots, "fouls": 11.0,
             "offsides": 2.0, "cards": 2.0,
             "seq_corners": [5, 7, 6, 6, 6],
             "seq_shots": [12, 14, 13, 13, 13]}
        if mix is not None:
            d["state_mix"] = mix
        if split is not None:
            d.update(split)
        return d
    return {"home": side(home_corners, home_shots, state_mix_home,
                         shots_split_home),
            "away": side(away_corners, away_shots, state_mix_away,
                         shots_split_away)}


def _fd_row():
    return {"home": {"att_home": 1.5, "def_home": 1.0, "n": 10,
                     "venue_n": 8},
            "away": {"att_away": 1.2, "def_away": 1.3, "n": 10,
                     "venue_n": 8}}


class TestBuildFeaturesSliceC(unittest.TestCase):
    def test_no_new_inputs_no_adjustment(self):
        feats = ss.build_features(_event(), _fd_row(), _last5())
        self.assertFalse(
            feats["counts"]["corners"]["state_adj_home"]["game_state_adjusted"])
        self.assertEqual(feats["counts"]["corners"]["home"], 6.475)  # F-356 +0.95 home split
        self.assertIsNotNone(feats["formation"])
        self.assertTrue(feats["formation"]["home"]["missing"])
        self.assertTrue(feats["formation_thin"])
        # The global thin_data flag is NOT set by missing formation
        # (V-T1 binds it to data_100 < 40); the dedicated flag is.
        self.assertFalse(feats["thin_data"])

    def test_p6_trailing_heavy_corners_pulled_down(self):
        l5 = _last5(state_mix_home={"trailing_1": 0.7,
                                    "trailing_2plus": 0.2, "tied": 0.1})
        feats = ss.build_features(_event(), _fd_row(), l5)
        adj = feats["counts"]["corners"]["state_adj_home"]
        self.assertTrue(adj["game_state_adjusted"])
        self.assertLess(feats["counts"]["corners"]["home"], 6.0)
        # Away side had no state mix: unchanged, flagged.
        self.assertFalse(
            feats["counts"]["corners"]["state_adj_away"]["game_state_adjusted"])
        self.assertEqual(feats["counts"]["corners"]["away"], 4.025)  # F-356 split, total unchanged

    def test_p6_leading_heavy_corners_pulled_up(self):
        l5 = _last5(state_mix_home={"leading_1": 0.7,
                                    "leading_2plus": 0.2, "tied": 0.1})
        feats = ss.build_features(_event(), _fd_row(), l5)
        self.assertGreater(feats["counts"]["corners"]["home"], 6.0)

    def test_p6_applies_to_shots_too(self):
        l5 = _last5(state_mix_home={"trailing_1": 1.0})
        feats = ss.build_features(_event(), _fd_row(), l5)
        self.assertTrue(
            feats["counts"]["shots"]["state_adj_home"]["game_state_adjusted"])
        self.assertLess(feats["counts"]["shots"]["home"], 13.0)

    def test_shots_split_recorded(self):
        l5 = _last5(shots_split_home={"shots_on_target": 4.5,
                                      "shots_off_target": 6.5,
                                      "shots_blocked": 2.0})
        feats = ss.build_features(_event(), _fd_row(), l5)
        split = feats["shots_split"]["home"]
        self.assertEqual(split["total"], 13.0)
        self.assertTrue(split["split_known"])
        self.assertEqual(split["off_target"], 6.5)

    def test_formation_from_enrichment_lineups(self):
        enr = {"lineups": {
            "home": {"formation": "4-3-3", "confirmed": True},
            "away": {"formation": "5-4-1", "confirmed": True}}}
        feats = ss.build_features(_event(), _fd_row(), _last5(), enr)
        self.assertEqual(feats["formation"]["home"]["category"], "offensive")
        self.assertEqual(feats["formation"]["away"]["category"], "defensive")
        self.assertFalse(feats["formation_thin"])

    def test_red_card_base_rates_carried(self):
        l5 = _last5()
        l5["home"]["red_cards"] = 0.20
        l5["away"]["red_cards"] = 0.05
        feats = ss.build_features(_event(), _fd_row(), l5)
        self.assertEqual(feats["red_card_rates"],
                         {"home": 0.20, "away": 0.05})

    def test_red_card_base_rates_absent_is_none(self):
        feats = ss.build_features(_event(), _fd_row(), _last5())
        self.assertIsNone(feats["red_card_rates"])


class TestStatsLambdasD18(unittest.TestCase):
    def test_high_shooting_team_lifts_lambda(self):
        feats_plain = ss.build_features(_event(), _fd_row(), _last5())
        lh0, la0 = ss.stats_lambdas(feats_plain)
        # Home shoots far above the league mean (13 -> 20 per match).
        feats_hot = ss.build_features(_event(), _fd_row(),
                                      _last5(home_shots=20.0))
        lh1, la1 = ss.stats_lambdas(feats_hot)
        self.assertGreater(lh1, lh0)
        self.assertAlmostEqual(la1, la0, places=6)
        info = feats_hot["shots_attack_adj_home"]
        self.assertTrue(info["applied"])
        # Bounded: the lift is at most ~4% (no xG present here).
        self.assertLessEqual(lh1 / lh0, 1.04 + 1e-9)

    def test_no_shots_data_leaves_lambda(self):
        feats = ss.build_features(_event(), _fd_row(), _last5())
        # Force league-mean fallback shots.
        feats["counts"]["shots"]["src_home"] = "league-mean"
        feats["counts"]["shots"]["src_away"] = "league-mean"
        lh, la = ss.stats_lambdas(feats)
        self.assertFalse(feats["shots_attack_adj_home"]["applied"])


class TestCentralEstimateD17(unittest.TestCase):
    def test_formation_adjustments_logged(self):
        enr = {"lineups": {
            "home": {"formation": "4-3-3", "confirmed": True},
            "away": {"formation": "5-4-1", "confirmed": True}}}
        feats = ss.build_features(_event(), _fd_row(), _last5(), enr)
        lh, la = ss.stats_lambdas(feats)
        central, adjustments = ss.central_estimate(feats, lh, la)
        names = [a["name"] for a in adjustments]
        self.assertIn("formation-home", names)
        self.assertIn("formation-away", names)
        # Corners total carries the per-team formation terms:
        # 6.475*1.04 + 4.025*0.97 = 10.638 (F-356 split; before shots term,
        # the corners total is independent of the goals lambdas).
        self.assertAlmostEqual(central["mu_corners"], 10.638, places=3)

    def test_no_formation_no_formation_adjustment(self):
        feats = ss.build_features(_event(), _fd_row(), _last5())
        lh, la = ss.stats_lambdas(feats)
        central, adjustments = ss.central_estimate(feats, lh, la)
        names = [a["name"] for a in adjustments]
        self.assertNotIn("formation-home", names)
        self.assertAlmostEqual(central["mu_corners"], 10.5, places=6)


class TestStoryScoresD18(unittest.TestCase):
    def _scores(self, **kw):
        feats = ss.build_features(_event(), _fd_row(), _last5(**kw))
        lh, la = ss.stats_lambdas(feats)
        central, _ = ss.central_estimate(feats, lh, la)
        grid, _ = ss.dc_grid(central["mu_home"], central["mu_away"])
        tensor = ss.half_tensor(grid)
        hp = ss.half_probs_from_tensor(tensor)
        return ss.story_scores(feats, central, grid, hp)

    def test_goals_shot_pace_present(self):
        scores = self._scores()
        self.assertIn("shot_pace",
                      scores["GOALS"]["signals"])

    def test_shots_story_splits_on_and_off_target(self):
        # Stage 1 (§6 step 5): the SHOTS story is RETIRED — the count
        # ladders are cut. The shots SPLIT still feeds the GOALS
        # shot-pace signal (test_goals_shot_pace_present), so the
        # split inputs are still recorded in features even though no
        # SHOTS story is scored.
        scores = self._scores(
            shots_split_home={"shots_on_target": 4.5,
                              "shots_off_target": 6.5,
                              "shots_blocked": 2.0},
            shots_split_away={"shots_on_target": 4.0,
                              "shots_off_target": 5.0,
                              "shots_blocked": 2.0})
        self.assertNotIn("SHOTS", scores)
        self.assertIn("shot_pace", scores["GOALS"]["signals"])


class TestSelectFixtureSliceC(unittest.TestCase):
    def test_full_run_with_all_new_inputs(self):
        enr = {"lineups": {
            "home": {"formation": "4-3-3", "confirmed": True},
            "away": {"formation": "4-4-2", "confirmed": True}}}
        l5 = _last5(
            state_mix_home={"trailing_1": 0.6, "tied": 0.4},
            shots_split_home={"shots_on_target": 4.5,
                              "shots_off_target": 6.5,
                              "shots_blocked": 2.0})
        verdict = ss._select_fixture_impl(_event(), _fd_row(), l5, enr)
        self.assertFalse(verdict["no_bet"])
        self.assertIsNotNone(verdict["selection"])
        self.assertIsNotNone(verdict["halves_state_priors"])
        self.assertTrue(verdict["halves_state_priors"]["applied"])
        # A leg is never removed: the fixture still gets its legs.
        self.assertGreater(len(verdict["legs"]), 0)
        stories = {leg["story"] for leg in verdict["legs"]}
        self.assertIn("CORNERS", stories)
        self.assertIn("HALVES", stories)
        # The corners leg carries the formation term.
        cleg = next(leg for leg in verdict["legs"]
                    if leg["story"] == "CORNERS")
        self.assertIsNotNone(cleg.get("formation"))
        self.assertEqual(cleg["formation"]["home"], "offensive")

    def test_d19_halves_probs_move_vs_untilted(self):
        # Option E (3 Dec 2026): the D19 tilt is conditional now -- it
        # fires only where the state inputs exist. This fixture's tilt
        # needs real half-level state data, so the enrichment carries
        # goal-timing halves (last-10, both sides n=10, Verified);
        # without it the gate stays shut and the test would assert a
        # tilt that must not fire. The untilted baseline is the SAME
        # module with the D19 tilt stubbed out (returns no adjustment,
        # so step 4b keeps the raw tensor probs).
        enr = {"goal_timing_halves": {
            "home": {"matches": 10, "avg_1h_goals_for": 0.5,
                     "avg_2h_goals_for": 0.9,
                     "avg_1h_goals_against": 0.4,
                     "avg_2h_goals_against": 0.6,
                     "status": "Verified"},
            "away": {"matches": 10, "avg_1h_goals_for": 0.4,
                     "avg_2h_goals_for": 0.8,
                     "avg_1h_goals_against": 0.5,
                     "avg_2h_goals_against": 0.7,
                     "status": "Verified"}}}
        verdict = ss._select_fixture_impl(_event(), _fd_row(), _last5(), enr)
        # Untilted baseline: the SAME module with the D19 tilt stubbed out
        # (returns no adjustment, so step 4b keeps the raw tensor probs).
        # Post-landing there is no separate "live" selector to compare
        # against — live_ss IS this module now — so the baseline is the
        # tilt function disabled, not a second copy.
        _orig_tilt = ss.state_adjusted_half_tensor
        ss.state_adjusted_half_tensor = lambda t, g, rc: (
            None, {"applied": False}, t)
        try:
            live = ss._select_fixture_impl(_event(), _fd_row(), _last5(), enr)
        finally:
            ss.state_adjusted_half_tensor = _orig_tilt
        self.assertTrue(verdict["halves_state_priors"]["applied"])
        self.assertGreater(
            verdict["halves_state_priors"]["mult_h2_home"], 1.0)
        # Chasing + stoppage uplift: the 2H Over 0.5 probability rises
        # vs the untilted value. The 1H probability moves only a
        # little: tilting reweights the JOINT tensor by 2H goals, so the
        # 1H marginal shifts through the total-goals correlation -- a
        # small second-order move, not a 1H adjustment.
        self.assertGreater(verdict["half_probs"]["p_2h_over05"],
                           live["half_probs"]["p_2h_over05"])
        self.assertLess(abs(verdict["half_probs"]["p_1h_over05"]
                            - live["half_probs"]["p_1h_over05"]), 0.005)

    def test_no_new_inputs_matches_live_verdict(self):
        # REGRESSION, re-scoped for Stage 1 (5 Dec 2026) as revised by
        # Amendments A2 + A3: the old assertion ("same legs as the live
        # selector") no longer holds by design — Stage 1 retires the
        # count legs, restores BTTS / TEAM_GOALS / H2 Over 0.5 (A2) and
        # adds the five new arms, so the leg lists differ. What must
        # still match the live selector is every KEPT family's leg:
        # same market/line/odds and same p_stats (except HALVES legs,
        # which the D19 tilt moves by design). The retired families
        # produce no legs and the new arms produce legs.
        def _bare_last5():
            d = _last5()
            for side in ("home", "away"):
                d[side]["n"] = 0
            return d
        event = _event()
        fd = _fd_row()
        l5 = _bare_last5()
        live = live_ss._select_fixture_impl(copy.deepcopy(event),
                                      copy.deepcopy(fd), copy.deepcopy(l5))
        new = ss._select_fixture_impl(copy.deepcopy(event),
                                copy.deepcopy(fd), copy.deepcopy(l5))
        self.assertEqual(new["no_bet"], live["no_bet"])
        self.assertEqual(new["lambda_home"], live["lambda_home"])
        self.assertEqual(new["lambda_away"], live["lambda_away"])
        self.assertEqual(new["mu_total"], live["mu_total"])
        self.assertEqual(new["mu_corners"], live["mu_corners"])
        self.assertEqual(new["goal_diff"], live["goal_diff"])
        # Kept families agree leg-for-leg (market/line/odds).
        # Test-change-reason: H1 Over 0.5 competes again (Peter,
        # 16 Dec 2026 market breadth), so it is kept on both sides
        # and must agree like H2 Over 0.5.
        _kept = {"GOALS", "RESULT_HANDICAP", "CORNERS", "HALVES"}
        _key = lambda leg: (leg["story"], leg["market"], leg["line"],
                            leg["odds"])
        self.assertEqual(
            [_key(leg) for leg in new["legs"]
             if leg["story"] in _kept],
            [_key(leg) for leg in live["legs"]
             if leg["story"] in _kept])
        self.assertTrue(
            [leg for leg in new["legs"]
             if leg["market"] == "H1 Over 0.5"])
        # p_stats per kept leg agrees to 4dp except HALVES (D19 tilt).
        _new_kept = [l for l in new["legs"] if l["story"] in _kept]
        _live_kept = [l for l in live["legs"]
                      if l["story"] in _kept]
        for nl, ll in zip(_new_kept, _live_kept):
            if nl["story"] == "HALVES":
                continue
            self.assertAlmostEqual(nl["p_stats"], ll["p_stats"], places=4,
                                   msg=nl["story"])
        # Retired families produce no legs. (BTTS / TEAM_GOALS produce
        # no legs on this packet either — it offers none of their
        # markets — and neither do the new arms; leg-building for both
        # is covered by test_story_fix_stage1, which supplies the book
        # inventory for each arm.)
        _new_stories = {leg["story"] for leg in new["legs"]}
        for retired in ("SHOTS", "OFFSIDES", "CARDS", "FOULS"):
            self.assertNotIn(retired, _new_stories)


if __name__ == "__main__":
    unittest.main()
