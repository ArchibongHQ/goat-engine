#!/usr/bin/env python3
"""xG gaps 20 Dec 2026: football-data join, APWin identity, FotMob
403 discipline, engine consumption. No live calls, no board files."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import apwin_xg
import football_data_loader as fd_loader
import football_data_refresh as fd_refresh


class FootballDataJoin(unittest.TestCase):
    def test_fixtures_shape_category_name_maps_division(self):
        cases = [
            ({"category_name": "England", "league": "Premier League"}, "E0"),
            ({"category_name": "England", "league": "National League"}, "EC"),
            ({"category_name": "Scotland", "league": "League 1"}, "SC2"),
            ({"category_name": "Scotland", "league": "League 2"}, "SC3"),
            ({"category_name": "Belgium", "league": "Pro League"}, "B1"),
            ({"category_name": "Turkiye", "league": "Super Lig"}, "T1"),
            ({"category_name": "Spain", "league": "LaLiga"}, "SP1"),
            ({"category_name": "Portugal", "league": "Liga Portugal"}, "P1"),
        ]
        for ev, want in cases:
            self.assertEqual(fd_refresh.division_for_event(ev)[0], want, ev)

    def test_wrong_country_same_league_name_not_mapped(self):
        ev = {"category_name": "Nigeria", "league": "Premier League"}
        self.assertIsNone(fd_refresh.division_for_event(ev)[0])

    def test_loader_prefers_slim_fixtures_over_huge_events(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "fixtures.json"), "w") as f:
                json.dump([], f)
            with open(os.path.join(td, "events.json"), "w") as f:
                f.write("[]")
            got = fd_loader.resolve_events_path(td)
            self.assertTrue(got.endswith("fixtures.json"), got)

    def test_packet_xg_stamp_truthful(self):
        raw = {"covered": True, "division": "SC1",
               "home_team": {}, "away_team": {},
               "xg": {"home_season_xg_for": None,
                      "away_season_xg_for": None}}
        blk = fd_loader.build_packet_block(raw)
        self.assertEqual(blk["xg"]["xg_kind"], "none")
        self.assertEqual(blk["xg"]["xg_src"], "none")
        raw["xg"] = {"home_season_xg_for": 1.6,
                     "home_season_xg_against": 1.1,
                     "away_season_xg_for": 1.2,
                     "away_season_xg_against": 1.4}
        blk = fd_loader.build_packet_block(raw)
        self.assertEqual(blk["xg"]["xg_kind"], "real")
        self.assertEqual(blk["xg"]["xg_src"], "football-data")
        self.assertEqual(blk["xg"]["xg_share"], 1.0)


class ApwinIdentity(unittest.TestCase):
    def test_short_title_subset_with_slug_identity(self):
        self.assertTrue(apwin_xg.title_ok(
            "FC Twente Enschede", "Twente Standings, Matches, Stats | APWin",
            slug="fc-twente"))
        self.assertTrue(apwin_xg.title_ok(
            "Casa Pia Lisbon", "Casa Pia Standings, Matches, Stats | APWin",
            slug="casa-pia-ac"))
        self.assertTrue(apwin_xg.title_ok(
            "Albacete Balompie", "Albacete Standings, Matches, Stats | APWin",
            slug="albacete-balompie"))

    def test_wrong_team_title_still_rejected(self):
        self.assertFalse(apwin_xg.title_ok(
            "Royal Charleroi SC",
            "Royal Antwerp FC Standings, Matches, Stats | APWin",
            slug="royal-antwerp-fc"))
        self.assertFalse(apwin_xg.title_ok(
            "Cardiff City",
            "Cardiff MU Standings, Matches, Stats and Results",
            slug="cardiff-metropolitan-university-fc"))

    def test_league_aliases_with_category(self):
        self.assertTrue(apwin_xg.league_ok(
            "Turkish league 2026/27", "Super Lig", category="Turkiye"))
        self.assertTrue(apwin_xg.league_ok(
            "NPFL 2026/27", "Premier League", category="Nigeria"))
        self.assertFalse(apwin_xg.league_ok(
            "NPFL 2026/27", "Premier League", category="England"))
        self.assertTrue(apwin_xg.league_ok(
            "Liga 1 2026/27", "Superliga", category="Romania"))

    def test_candidate_ranking_prefers_more_token_overlap(self):
        slugs = {"casa-sport", "casa-pia-ac"}
        cands = apwin_xg.candidate_slugs("Casa Pia Lisbon", slugs,
                                         aliases={})
        self.assertEqual(cands[0], "casa-pia-ac")

    def test_shadow_stamp_logs_lambda_diff(self):
        verdicts = [{"eventId": "sr:match:1", "home": "Alpha",
                     "league": "Test League",
                     "away": "Beta", "lambda_home": 1.4,
                     "lambda_away": 1.1}]
        shadow = {"fixtures": {"sr:match:1": {
            "home_team": "Alpha", "away_team": "Beta",
            "league": "Test League",
            "home": {"apwin_xg": 1.8, "apwin_xga": 1.0,
                     "slug": "alpha-fc",
                     "page_title": "Alpha Standings",
                     "identity": "verified", "season": "2026/27", "matches_played": 14,
             "performance": "Test League 2026/27",
             "as_of": "2026-12-19"},
            "away": {"apwin_xg": 1.2, "apwin_xga": 1.5,
                     "slug": "beta-fc",
                     "page_title": "Beta Standings",
                     "identity": "verified", "season": "2026/27", "matches_played": 14,
             "performance": "Test League 2026/27",
             "as_of": "2026-12-19"},
            "shadow_lambda_home": 1.643, "shadow_lambda_away": 1.095}}}
        apwin_xg.stamp_shadow_on_verdicts(verdicts, shadow)
        self.assertAlmostEqual(verdicts[0]["shadow_lambda_diff_home"],
                               0.243, places=3)
        self.assertEqual(verdicts[0]["apwin_xg"]["label"],
                         "shadow_only_unpromoted")


class EngineConsumption(unittest.TestCase):
    def test_fd_xg_consumed_when_fotmob_absent(self):
        import story_selector as ss
        event = {"eventId": "sr:match:1", "home": "Brighton",
                 "away": "Ipswich Town", "league": "Premier League",
                 "stats": {}, "external": {}, "statscoverage": {}}
        fd_row = {
            "covered": True,
            "home": {"goals_for_home": 1.5, "goals_against_home": 1.2,
                     "n": 8, "venue_n": 8},
            "away": {"goals_for_away": 1.0, "goals_against_away": 1.6,
                     "n": 8, "venue_n": 8},
            "xg": {"home_season_xg_for": 2.0,
                   "home_season_xg_against": 0.8,
                   "away_season_xg_for": 0.7,
                   "away_season_xg_against": 2.1,
                   "xg_src": "football-data", "xg_kind": "real"}}
        feats = ss.build_features(event, fd_row, {}, {})
        self.assertEqual(feats["xg_kind"], "real")
        self.assertEqual(feats["xg_source"], "football-data")
        self.assertEqual(feats["xg_share"], 1.0)
        self.assertEqual(feats["xg_home_pg"], 2.0)
        lh, la = ss.stats_lambdas(feats)
        fd_row2 = dict(fd_row)
        fd_row2.pop("xg")
        feats2 = ss.build_features(event, fd_row2, {}, {})
        self.assertEqual(feats2["xg_kind"], "none")
        self.assertEqual(feats2["xg_share"], 0.0)
        lh2, la2 = ss.stats_lambdas(feats2)
        self.assertGreater(lh, lh2)
        self.assertLess(la, la2)


class FotmobDiscipline(unittest.TestCase):
    def test_kill_switch_honest_unavailable(self):
        import fotmob_xg_refresh as fm
        with tempfile.TemporaryDirectory() as td:
            old = os.environ.get("GOAT_FOTMOB_XG")
            os.environ["GOAT_FOTMOB_XG"] = "off"
            try:
                code, hb = fm.run(td, "2026-12-20")
            finally:
                if old is None:
                    os.environ.pop("GOAT_FOTMOB_XG", None)
                else:
                    os.environ["GOAT_FOTMOB_XG"] = old
            self.assertEqual(code, 2)
            self.assertEqual(hb["status"], "unavailable")
            self.assertIn("Not publicly available", hb["failure"])

    def test_403_detected(self):
        import fotmob_xg_refresh as fm
        self.assertTrue(fm._has_403("chunk 0: HTTP 403"))
        self.assertFalse(fm._has_403("chunk 0: HTTP 200"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
