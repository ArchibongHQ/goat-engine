#!/usr/bin/env python3
"""Regression tests for D-26: E9 xG provenance weighting + FotMob live xG.

Decision D-26 (Peter, 10 Dec 2026 ~15:51 WAT): weight xG by its
source — real pair 1.0, proxy 0.5 or 0.25, drop it if bad — and
refresh live xG from FotMob. The 8 Dec board's real-labelled xG was
mostly from a weak source, with many records on a shots proxy.

No live calls: every test uses synthetic records, fixtures and rows.
The FotMob refresh script itself is tested in
``test_d26_fotmob_refresh.py``.

Run (from files/):  python3 tests/test_d26_xg_provenance.py
or:  python3 -m unittest tests.test_d26_xg_provenance
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import xg_provenance as xgp
import model_core as mc
import story_selector as ss
import football_data_loader as fdl
import xg_join


# ---------------------------------------------------------------------------
# The rule itself (files/xg_provenance.py)
# ---------------------------------------------------------------------------

class TestProvenanceWeights(unittest.TestCase):
    def test_decision_weights(self):
        # Real pair 1.0, proxy 0.5, mirrored 0.25, none 0.0.
        self.assertEqual(xgp.weight_for_kind("real"), 1.0)
        self.assertEqual(xgp.weight_for_kind("proxy"), 0.5)
        self.assertEqual(xgp.weight_for_kind("mirrored"), 0.25)
        self.assertEqual(xgp.weight_for_kind("none"), 0.0)

    def test_modes(self):
        # drop: only a real pair feeds the model.
        self.assertEqual(xgp.weight_for_kind("proxy", "drop"), 0.0)
        self.assertEqual(xgp.weight_for_kind("mirrored", "drop"), 0.0)
        self.assertEqual(xgp.weight_for_kind("real", "drop"), 1.0)
        # full: proxy/mirrored trusted at 1.0.
        self.assertEqual(xgp.weight_for_kind("proxy", "full"), 1.0)
        self.assertEqual(xgp.weight_for_kind("mirrored", "full"), 1.0)
        # unknown mode falls back to reduce — never silently full.
        self.assertEqual(xgp.proxy_xg_mode("bogus"), "reduce")
        self.assertEqual(xgp.weight_for_kind("proxy", "bogus"), 0.5)
        # GOAT_PROXY_XG env var drives the default mode.
        old = os.environ.get("GOAT_PROXY_XG")
        try:
            os.environ["GOAT_PROXY_XG"] = "drop"
            self.assertEqual(xgp.proxy_xg_mode(), "drop")
            self.assertEqual(xgp.weight_for_kind("proxy"), 0.0)
        finally:
            if old is None:
                os.environ.pop("GOAT_PROXY_XG", None)
            else:
                os.environ["GOAT_PROXY_XG"] = old

    def test_classify_source(self):
        # Measured model sources are real.
        for source in ("fotmob", "footystats", "understat", "fbref",
                       "football-data"):
            self.assertEqual(xgp.classify_xg(source=source)["kind"], "real")
            self.assertEqual(xgp.classify_xg(source=source)["weight"], 1.0)
        # Shots-derived xG is a proxy; copied/mirrored is mirrored.
        self.assertEqual(xgp.classify_xg(source="proxy_shots")["kind"],
                         "proxy")
        self.assertEqual(xgp.classify_xg(source="shots-proxy")["weight"],
                         0.5)
        self.assertEqual(xgp.classify_xg(source="mirrored")["kind"],
                         "mirrored")
        self.assertEqual(xgp.classify_xg(source="copied")["weight"], 0.25)
        # An explicit kind wins over the source name.
        self.assertEqual(
            xgp.classify_xg(source="fotmob", kind="proxy_shots")["kind"],
            "proxy")
        # Unknown provenance is dropped, never trusted blind.
        self.assertEqual(xgp.classify_xg(source="mystery-feed")["kind"],
                         "none")
        self.assertEqual(xgp.classify_xg(source="mystery-feed")["weight"],
                         0.0)
        self.assertEqual(xgp.classify_xg()["kind"], "none")

    def test_pair_is_only_as_good_as_its_weaker_side(self):
        real = xgp.classify_xg(source="fotmob")
        proxy = xgp.classify_xg(source="proxy_shots")
        mirrored = xgp.classify_xg(source="mirrored")
        both_real = xgp.classify_xg_pair(real, real)
        self.assertEqual((both_real["kind"], both_real["weight"]),
                         ("real", 1.0))
        mixed = xgp.classify_xg_pair(real, proxy)
        self.assertEqual((mixed["kind"], mixed["weight"]),
                         ("proxy", 0.5))
        worst = xgp.classify_xg_pair(proxy, mirrored)
        self.assertEqual((worst["kind"], worst["weight"]),
                         ("mirrored", 0.25))
        incomplete = xgp.classify_xg_pair(real, None)
        self.assertEqual((incomplete["kind"], incomplete["weight"]),
                         ("none", 0.0))

    def test_blend_is_oracles_blended(self):
        # (1 - w) * rate + w * xg. w = 1 is pure xG; w = 0 drops it.
        self.assertAlmostEqual(xgp.blend(2.0, 1.5, 1.0), 1.5)
        self.assertAlmostEqual(xgp.blend(2.0, 1.5, 0.0), 2.0)
        self.assertAlmostEqual(xgp.blend(2.0, 1.5, 0.5), 1.75)
        # No xG value: the rate stands unchanged whatever the weight.
        self.assertAlmostEqual(xgp.blend(2.0, None, 1.0), 2.0)


# ---------------------------------------------------------------------------
# The goals model (files/model_core.py)
# ---------------------------------------------------------------------------

HOME = {
    "matches": 19, "matches_home": 10, "matches_away": 9,
    "goals_for_home": 2.0, "goals_against_home": 1.0,
    "goals_for_away": 1.0, "goals_against_away": 1.4,
    "xg_for_home": 1.5, "xg_against_home": 1.0,
    "xg_for_away": 1.1, "xg_against_away": 1.2,
}
AWAY = {
    "matches": 19, "matches_home": 10, "matches_away": 9,
    "goals_for_home": 1.4, "goals_against_home": 1.2,
    "goals_for_away": 1.0, "goals_against_away": 1.4,
    "xg_for_home": 1.4, "xg_against_home": 1.2,
    "xg_for_away": 1.1, "xg_against_away": 1.2,
}
LEAGUE = {"avg_home_xg": 1.6, "avg_away_xg": 1.35,
          "avg_goals_per_match": 2.7}
AVG_HOME_GOALS = 1.45
AVG_AWAY_GOALS = 1.20

# Pure-xG lambdas: 1.5*1.2/1.6 and 1.1*1.0/1.35.
XG_H, XG_A = 1.5 * 1.2 / 1.6, 1.1 * 1.0 / 1.35
# Pure-goals lambdas: 2.0*1.4/1.45 and 1.0*1.0/1.20.
G_H, G_A = 2.0 * 1.4 / 1.45, 1.0 * 1.0 / 1.20


class TestModelCoreProvenance(unittest.TestCase):
    def test_real_is_pure_xg_and_unchanged_from_before(self):
        # No provenance recorded: the feed is football-data real xG,
        # so the output is identical to the pre-D-26 pure-xG path.
        out = mc.lambdas_from_team_records(HOME, AWAY, LEAGUE)
        self.assertEqual(out["source"], "xg")
        self.assertTrue(out["xg_available"])
        self.assertEqual(out["xg_weight"], 1.0)
        self.assertEqual(out["xg_kind"], "real")
        self.assertIsNone(out["xg_note"])
        self.assertAlmostEqual(out["lambda_home"], XG_H, places=9)
        self.assertAlmostEqual(out["lambda_away"], XG_A, places=9)

    def test_proxy_is_down_weighted_to_the_blend(self):
        out = mc.lambdas_from_team_records(
            HOME, AWAY, LEAGUE, avg_home_goals=AVG_HOME_GOALS,
            avg_away_goals=AVG_AWAY_GOALS, xg_kind="proxy")
        self.assertEqual(out["source"], "xg")
        self.assertEqual(out["xg_weight"], 0.5)
        self.assertEqual(out["xg_kind"], "proxy")
        self.assertIn("down-weighted", out["xg_note"])
        self.assertAlmostEqual(out["lambda_home"], 0.5 * G_H + 0.5 * XG_H,
                               places=9)
        self.assertAlmostEqual(out["lambda_away"], 0.5 * G_A + 0.5 * XG_A,
                               places=9)

    def test_mirrored_is_down_weighted_to_a_quarter(self):
        out = mc.lambdas_from_team_records(
            HOME, AWAY, LEAGUE, avg_home_goals=AVG_HOME_GOALS,
            avg_away_goals=AVG_AWAY_GOALS, xg_kind="mirrored")
        self.assertEqual(out["xg_weight"], 0.25)
        self.assertAlmostEqual(out["lambda_home"], 0.75 * G_H + 0.25 * XG_H,
                               places=9)
        self.assertAlmostEqual(out["lambda_away"], 0.75 * G_A + 0.25 * XG_A,
                               places=9)

    def test_drop_mode_drops_weak_xg_to_goals_only(self):
        out = mc.lambdas_from_team_records(
            HOME, AWAY, LEAGUE, avg_home_goals=AVG_HOME_GOALS,
            avg_away_goals=AVG_AWAY_GOALS, xg_kind="proxy",
            proxy_xg_mode="drop")
        self.assertEqual(out["source"], "goals")
        self.assertTrue(out["xg_available"])  # the data exists; the rule dropped it
        self.assertEqual(out["xg_weight"], 0.0)
        self.assertIn("dropped", out["xg_note"])
        self.assertAlmostEqual(out["lambda_home"], G_H, places=9)
        self.assertAlmostEqual(out["lambda_away"], G_A, places=9)

    def test_full_mode_trusts_proxy_at_full_weight(self):
        out = mc.lambdas_from_team_records(
            HOME, AWAY, LEAGUE, xg_kind="proxy", proxy_xg_mode="full")
        self.assertEqual(out["xg_weight"], 1.0)
        self.assertAlmostEqual(out["lambda_home"], XG_H, places=9)

    def test_unknown_kind_is_dropped_never_trusted(self):
        out = mc.lambdas_from_team_records(
            HOME, AWAY, LEAGUE, avg_home_goals=AVG_HOME_GOALS,
            avg_away_goals=AVG_AWAY_GOALS, xg_kind="bogus-feed")
        self.assertEqual(out["source"], "goals")
        self.assertEqual(out["xg_kind"], "none")
        self.assertEqual(out["xg_weight"], 0.0)

    def test_recorded_kinds_on_the_teams_win_and_weaker_wins(self):
        home = dict(HOME, xg_kind="real")
        away = dict(AWAY, xg_kind="proxy")
        out = mc.lambdas_from_team_records(
            home, away, LEAGUE, avg_home_goals=AVG_HOME_GOALS,
            avg_away_goals=AVG_AWAY_GOALS)
        self.assertEqual(out["xg_kind"], "proxy")
        self.assertEqual(out["xg_weight"], 0.5)

    def test_blend_without_split_means_names_the_missing_input(self):
        # A down-weighted xG needs the goals side too; without the
        # split means the function raises instead of inventing them.
        with self.assertRaises(ValueError) as cm:
            mc.lambdas_from_team_records(HOME, AWAY, LEAGUE, xg_kind="proxy")
        self.assertIn("down-weighted", str(cm.exception))

    def test_xg_absent_still_reports_kind_none(self):
        no_xg_home = {k: v for k, v in HOME.items()
                      if not k.startswith("xg_")}
        no_xg_away = {k: v for k, v in AWAY.items()
                      if not k.startswith("xg_")}
        out = mc.lambdas_from_team_records(
            no_xg_home, no_xg_away, LEAGUE,
            avg_home_goals=AVG_HOME_GOALS, avg_away_goals=AVG_AWAY_GOALS)
        self.assertEqual(out["source"], "goals")
        self.assertFalse(out["xg_available"])
        self.assertEqual(out["xg_kind"], "none")
        self.assertEqual(out["xg_weight"], 0.0)


# ---------------------------------------------------------------------------
# The story selector (files/story_selector.py)
# ---------------------------------------------------------------------------

def _story_event(xg_kind=None, with_fotmob=True):
    fotmob = {}
    if with_fotmob:
        fotmob = {
            "xg_home": {"xg": 24.0, "xg_conceded": 16.0, "played": 16},
            "xg_away": {"xg": 17.6, "xg_conceded": 19.2, "played": 16},
        }
        if xg_kind is not None:
            fotmob["xg_kind"] = xg_kind
    return {
        "eventId": "sr:match:10000001",
        "home": "Highfield United", "away": "Lowtown Rovers",
        "league": "Premier League",
        "external": {"fotmob": fotmob} if fotmob else {},
        "statscoverage": {"xg_present": fotmob},
        "stats": {},
    }


# Goals rates deliberately differ from the xG rates, so the blend
# weight is visible in the lambdas: goals ah/da/aa/dh = 2.0/1.4/1.0/1.0,
# xG per-game = 1.5/1.2/1.1/1.0.
FD_ROW = {
    "home": {"att_home": 2.0, "def_home": 1.0, "n": 8, "venue_n": 8},
    "away": {"att_away": 1.0, "def_away": 1.4, "n": 8, "venue_n": 8},
}


class TestStoryProvenance(unittest.TestCase):
    def test_real_fotmob_xg_blends_at_full_weight(self):
        feats = ss.build_features(_story_event(), FD_ROW, {}, {})
        self.assertEqual(feats["xg_source"], "fotmob")
        self.assertEqual(feats["xg_kind"], "real")
        self.assertEqual(feats["xg_w_used"], 1.0)
        self.assertEqual(feats["xg_w_home"], 1.0)
        self.assertEqual(feats["xg_w_away"], 1.0)
        self.assertTrue(feats["xg_pair_complete"])
        # At w = 1.0 the rates ARE the xG values, so the lambdas are
        # the pure-xG lambdas — under the old hardcoded 0.5 they were
        # the halfway blend (lh 1.5256, not 1.3329).
        lh, la = ss.stats_lambdas(feats)
        self.assertAlmostEqual(lh, 1.3329, places=3)
        self.assertAlmostEqual(la, 1.034, places=3)

    def test_proxy_xg_is_down_weighted(self):
        feats = ss.build_features(_story_event(xg_kind="proxy_shots"),
                                  FD_ROW, {}, {})
        self.assertEqual(feats["xg_kind"], "proxy")
        self.assertEqual(feats["xg_w_used"], 0.5)
        lh, la = ss.stats_lambdas(feats)
        self.assertAlmostEqual(lh, 1.5256, places=3)
        self.assertAlmostEqual(la, 1.0082, places=3)

    def test_no_xg_means_no_blend_and_honest_zero_weight(self):
        feats = ss.build_features(_story_event(with_fotmob=False), FD_ROW, {}, {})
        self.assertEqual(feats["xg_source"], "none")
        self.assertEqual(feats["xg_kind"], "none")
        self.assertEqual(feats["xg_w_used"], 0.0)
        self.assertFalse(feats["xg_pair_complete"])
        lh, la = ss.stats_lambdas(feats)
        self.assertAlmostEqual(lh, 1.7295, places=3)
        self.assertAlmostEqual(la, 0.9823, places=3)

    def test_one_sided_xg_blends_only_the_present_side(self):
        event = _story_event()
        del event["external"]["fotmob"]["xg_away"]
        feats = ss.build_features(event, FD_ROW, {}, {})
        self.assertEqual(feats["xg_w_home"], 1.0)
        self.assertEqual(feats["xg_w_away"], 0.0)
        self.assertEqual(feats["xg_w_used"], 1.0)
        self.assertEqual(feats["xg_kind"], "real")
        self.assertFalse(feats["xg_pair_complete"])
        # The home lambda blends the home xG in (ah 2.0 -> 1.5) while
        # the away lambda stays pure-goals (aa 1.0, dh 1.0: no away xG).
        lh, la = ss.stats_lambdas(feats)
        self.assertAlmostEqual(lh, 1.4494, places=3)
        self.assertAlmostEqual(la, 0.9823, places=3)


# ---------------------------------------------------------------------------
# The loader stamp (files/football_data_loader.py)
# ---------------------------------------------------------------------------

class TestLoaderProvenance(unittest.TestCase):
    def test_use4_xg_block_carries_source_and_kind(self):
        raw_block = {
            "covered": True, "division": "E0",
            "xg": {
                "home_season_xg_for": 1.9,
                "home_season_xg_against": 1.1,
                "away_season_xg_for": 1.2,
                "away_season_xg_against": 1.4,
                "fotmob_xg_already_present": False,
            },
            "league_base_rates": {
                "avg_home_xg": 1.6, "avg_away_xg": 1.35,
                "xg_populated": 100,
            },
        }
        block = fdl.build_packet_block(raw_block, derived={}, parsed=None)
        self.assertEqual(block["xg"]["home_season_xg_for"], 1.9)
        self.assertEqual(block["xg"]["xg_src"], "football-data")
        self.assertEqual(block["xg"]["xg_kind"], "real")


# ---------------------------------------------------------------------------
# The join's second source (files/xg_join.py + xg_fetcher.attach_xg)
# ---------------------------------------------------------------------------

def _rows_for(home_team="Arsenal", away_team="Chelsea", source="footystats"):
    rows = []
    for team, side in ((home_team, "home"), (away_team, "away")):
        for i in range(5):
            rows.append({
                "source": source, "team": team,
                "home": home_team, "away": away_team,
                "home_xg": 1.6 if side == "home" else 1.1,
                "away_xg": 1.1 if side == "home" else 1.6,
                "fixture_date": "2026-12-0%d" % (i + 1),
                "fetched_at": "2026-12-08T23:10:00+00:00",
                "url": "https://example.com/%s/%d" % (source, i),
            })
    return rows


class TestJoinSecondSource(unittest.TestCase):
    def test_fotmob_rows_join_under_their_own_field(self):
        verdicts = [{"home": "Arsenal", "away": "Chelsea",
                     "verdict": "SELECTION"}]
        rows = _rows_for(source="footystats") + _rows_for(source="fotmob")
        coverage = xg_join.join_xg(verdicts, rows, source="footystats")
        self.assertEqual(coverage["verdicts_with_xg"], 1)
        self.assertEqual(verdicts[0]["xg"]["source"], "footystats")
        fotmob_coverage = xg_join.join_xg(verdicts, rows, source="fotmob",
                                          key="xg_fotmob")
        self.assertEqual(fotmob_coverage["verdicts_with_xg"], 1)
        self.assertEqual(verdicts[0]["xg_fotmob"]["source"], "fotmob")
        # No-mix: the FootyStats field is untouched by the second pass.
        self.assertEqual(verdicts[0]["xg"]["source"], "footystats")
        self.assertEqual(verdicts[0]["xg"]["home"],
                         verdicts[0]["xg_fotmob"]["home"])

    def test_attach_xg_key_param_defaults_to_xg(self):
        verdict = {"home": "Arsenal", "away": "Chelsea"}
        import xg_fetcher as xf
        xf.attach_xg(verdict, _rows_for(source="fotmob"), source="fotmob")
        self.assertIn("xg", verdict)
        self.assertNotIn("xg_fotmob", verdict)
        self.assertEqual(verdict["xg"]["source"], "fotmob")


if __name__ == "__main__":
    unittest.main(verbosity=2)
