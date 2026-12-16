#!/usr/bin/env python3
"""F-338 corners items 3-4: story mu from reconciled rates (not the
constant 9.5), CORNERS story_pick survives merge truthfully, NB
selectable flag OFF / extended shadow / haircut unchanged."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import story_selector as ss
import goat_merge as gm


def _enr(home_for, home_against, away_for, away_against, n=5):
    def side(f, a):
        return {"corners_lastxextended": {
            "for_avg": f, "against_avg": a, "for_n": n, "against_n": n}}
    return {"non_goal_rates": {"home": side(home_for, home_against),
                               "away": side(away_for, away_against)}}


class TestStoryMu(unittest.TestCase):
    def test_mu_from_lastx_not_constant(self):
        # Cardiff-like: raw mu 5.60 / 7.80, total 13.40 before shrinkage.
        feats = ss.build_features(
            {"eventId": "sr:match:1"}, enrichment=_enr(6.2, 4.2, 7.0, 5.0))
        c = feats["counts"]["corners"]
        self.assertTrue(feats["corners_rates_verified"])
        self.assertEqual(feats["corners_mu_source"],
                         "corners_lastxextended")
        self.assertEqual(c["src_home"], "corners_lastxextended")
        # shrunk n/(n+5) toward 4.75: home raw (6.2+5.0)/2=5.6; then
        # Slice 4 venue split +0.475/-0.475 (total unchanged)
        self.assertAlmostEqual(c["home"], (5.6 * 5 + 4.75 * 5) / 10 + 0.475)
        self.assertAlmostEqual(c["away"],
                               (7.0 + 4.2) / 2 * 0.5 + 4.75 * 0.5 - 0.475)
        self.assertNotAlmostEqual(c["home"] + c["away"], 9.5)

    def test_season_fallback_labelled(self):
        enr = {"non_goal_rates": {
            s: {"season_average_fallback": {
                "corner_kicks": {"avg": 6.0, "matches": 15}}}
            for s in ("home", "away")}}
        feats = ss.build_features({"eventId": "sr:match:2"}, enrichment=enr)
        self.assertEqual(feats["corners_mu_source"], "season_average")
        self.assertFalse(feats["corners_rates_verified"])
        self.assertGreater(feats["counts"]["corners"]["home"], 4.75)

    def test_no_rates_stays_league_mean_unverified(self):
        feats = ss.build_features({"eventId": "sr:match:3"})
        self.assertIsNone(feats["corners_mu_source"])
        self.assertFalse(feats["corners_rates_verified"])
        self.assertAlmostEqual(
            feats["counts"]["corners"]["home"]
            + feats["counts"]["corners"]["away"], 9.5)

    def test_data_credit_for_verified_rates(self):
        base = {"thin_data": False}
        self.assertEqual(
            ss.data_score_100(dict(base, corners_rates_verified=True))
            - ss.data_score_100(base), 10)


class TestStoryPickSurvives(unittest.TestCase):
    def test_propagate_complete_corners_pick(self):
        v = {"eventId": "sr:match:9", "verdict": "NO_BET",
             "story_pick": {"market": "Handicap", "outcome": "Home (-1)"}}
        sv = {"story": "CORNERS", "selection": {
            "story": "CORNERS", "market": "Team Away Corners",
            "outcome": None, "line": 2.5, "direction": "over"}}
        gm.propagate_story_data([v], {"sr:match:9": sv})
        self.assertEqual(v["story_pick"]["market"], "Team Away Corners")
        self.assertEqual(v["story_pick"]["outcome"], "Over 2.5")
        self.assertEqual(v["story_pick"]["family"], "corners")
        self.assertEqual(v["story_pick"]["story"], "CORNERS")
        # displaced fall-through record kept separately, not lost
        self.assertEqual(v["story_market_used"]["market"], "Handicap")

    def test_engine_stands_original_preserved(self):
        v = {}
        gm._record_engine_stands(
            v, {"market": "Handicap", "outcome": "Home (-1)"}, None,
            "gate", original_verdict={
                "market": "Team Home Corners", "outcome": "Over 2.5",
                "story": "CORNERS"})
        self.assertEqual(v["story_pick"]["market"], "Team Home Corners")
        self.assertEqual(v["story_pick"]["family"], "corners")
        self.assertEqual(v["story_market_used"]["market"], "Handicap")


class TestProofDisciplineUnchanged(unittest.TestCase):
    def test_nb_flag_default_on_kill_switch_off(self):
        # Test-change-reason: Peter 16 Dec 2026 09:23 WAT
        # supersedes flag-OFF; default ON, explicit 0 disables.
        import corners_pricing as cp
        old = os.environ.pop("GOAT_BATCHC_CORNERS_NB", None)
        try:
            self.assertTrue(cp.enabled())
            os.environ["GOAT_BATCHC_CORNERS_NB"] = "0"
            self.assertFalse(cp.enabled())
        finally:
            os.environ.pop("GOAT_BATCHC_CORNERS_NB", None)
            if old is not None:
                os.environ["GOAT_BATCHC_CORNERS_NB"] = old

    def test_haircut_unchanged(self):
        with open(os.path.join(os.path.dirname(__file__), "..",
                               "slip_builder.py")) as f:
            self.assertIn('"corners": 12.6', f.read())


if __name__ == "__main__":
    unittest.main()
