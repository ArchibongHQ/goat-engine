#!/usr/bin/env python3
"""Dead-data wiring tests (audit 14 Dec 2026, section 6).

Elo was weight-0 on 107/107 (beyondELO has no games count; the
selector gated on n>=5), livescore was fetched 107/107 and dropped
at the packet adapter, previews were hard-coded [] in the adapter
so the news bonus never fired, and weather rationales printed a
stale hard-coded retrieved_at at zero weight. These tests pin the
live wiring and the honest-missing labels.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import story_selector as ss
from ne2_packet_adapter import enrichment_for
import goat_merge


def _event(home="Atalanta", away="Genoa", elo=None, weather=None):
    ev = {"eventId": "sr:match:1", "home": home, "away": away,
          "league": "Serie A", "odds": {"markets": []}, "stats": {},
          "external": {}}
    if elo is not None:
        ev["external"]["elo"] = elo
    if weather is not None:
        ev["external"]["weather"] = weather
    return ev


ELO_RD = {"retrieved_at": "2026-12-14T00:16:40Z", "source": "beyondelo",
          "home": {"elo": 1756, "rank": 51, "rd": 67.6,
                   "is_ranked": True, "matched_name": "Atalanta",
                   "last_match_date": "2026-12-10"},
          "away": {"elo": 1658, "rank": 100, "rd": 74.5,
                   "is_ranked": True, "matched_name": "Genoa",
                   "last_match_date": "2026-12-10"}}

LIVESCORE = {
    "source": "livescore.sportybet.com match page (SSR)",
    "retrieved_at": "2026-12-14T00:16:50Z", "status": "Verified",
    "referee": {"name": "Harrington, Tony", "id": 84853},
    "matchday": 15, "stadium": {"name": "MKM Stadium"},
    "teams": {
        "home": {"league_position": {"position": 11, "of": 20},
                 "form_rating": 67,
                 "form_last5": [{"result": "W"}, {"result": "D"}]},
        "away": {"league_position": {"position": 12, "of": 20},
                 "form_rating": 53,
                 "form_last5": [{"result": "L"}]}},
    "missing_fields": []}


class TestEloWiring(unittest.TestCase):
    def test_rd_weight_nonzero_where_data_exists(self):
        feats = ss.build_features(_event(elo=ELO_RD))
        self.assertGreater(feats["elo_w"], 0.0)
        self.assertEqual(feats["elo_w_basis"], "rating_deviation")
        # worst rd 74.5 -> 0.25 * (1 - 74.5/160)
        self.assertAlmostEqual(feats["elo_w"],
                               0.25 * (1 - 74.5 / 160.0), places=6)
        self.assertIsNone(feats["elo_missing_reason"])

    def test_games_path_unchanged_and_preferred(self):
        elo = {"home": {"elo": 1800, "n": 20, "rd": 70},
               "away": {"elo": 1600, "games": 20, "rd": 70}}
        feats = ss.build_features(_event(elo=elo))
        self.assertEqual(feats["elo_w_basis"], "games")
        self.assertAlmostEqual(feats["elo_w"], 0.25 * 20 / 30.0)

    def test_no_games_no_rd_is_labelled_zero(self):
        elo = {"home": {"elo": 1756, "rank": 51},
               "away": {"elo": 1658, "rank": 100}}
        feats = ss.build_features(_event(elo=elo))
        self.assertEqual(feats["elo_w"], 0.0)
        self.assertIn("neither a games count nor rating deviation",
                      feats["elo_missing_reason"])
        cites = ss.data_citations(feats)
        self.assertTrue(any("NOT blended" in c for c in cites))

    def test_unranked_and_high_rd_zero(self):
        elo = {"home": {"elo": 1631, "rd": 289.8, "is_ranked": False},
               "away": {"elo": 1600, "rd": 70, "is_ranked": True}}
        feats = ss.build_features(_event(elo=elo))
        self.assertEqual(feats["elo_w"], 0.0)
        self.assertIn("unranked", feats["elo_missing_reason"])
        self.assertEqual(ss.elo_weight_rd(160.0, 70.0), 0.0)
        self.assertEqual(ss.elo_weight_rd(None, 70.0), 0.0)

    def test_senior_elo_not_applied_to_youth_side(self):
        elo = {"home": {"elo": 1890, "rd": 68.6, "is_ranked": True,
                        "matched_name": "Leeds United"},
               "away": {"elo": 1939, "rd": 65.0, "is_ranked": True,
                        "matched_name": "Brentford"}}
        feats = ss.build_features(_event(
            home="Leeds United U21", away="Brentford U21", elo=elo))
        self.assertEqual(feats["elo_w"], 0.0)
        self.assertIn("youth/reserve", feats["elo_missing_reason"])

    def test_grid_blend_moves_with_rd_weight(self):
        grid = [[0.10, 0.05, 0.02], [0.08, 0.12, 0.04],
                [0.20, 0.15, 0.24]]
        tot = sum(sum(r) for r in grid)
        grid = [[v / tot for v in r] for r in grid]
        new, w = ss.apply_elo_blend(grid, 1756, 1658, 0, 0,
                                    w_override=0.13)
        self.assertEqual(w, 0.13)
        self.assertNotEqual(new, grid)
        self.assertAlmostEqual(sum(sum(r) for r in new), 1.0)


class TestLivescoreWiring(unittest.TestCase):
    def test_adapter_passes_livescore_and_previews(self):
        enr = enrichment_for({
            "livescore": LIVESCORE,
            "livescore_prep": {"status": "ok", "referee_avg": {
                "coverage": "referee_pending_enrich"}},
            "livescore_phaseb": {"status": "ok", "squads": {
                "coverage": "no_lineup_coverage"}},
            "previews": [{"title": "Team news: striker fit"}],
            "previews_found": 12})
        self.assertEqual(enr["livescore"], LIVESCORE)
        self.assertEqual(
            enr["livescore_prep"]["referee_avg"]["coverage"],
            "referee_pending_enrich")
        self.assertEqual(enr["previews_found"], 12)
        self.assertEqual(len(enr["previews"]), 1)

    def test_selector_reads_livescore_and_cites_it(self):
        enr = enrichment_for({"livescore": LIVESCORE})
        feats = ss.build_features(_event(), enrichment=enr)
        self.assertTrue(feats["livescore_form_present"])
        self.assertEqual(feats["livescore"]["referee"],
                         "Harrington, Tony")
        cites = ss.data_citations(feats)
        self.assertTrue(any("form rating 67 vs 53" in c
                            for c in cites))
        self.assertTrue(any("referee Harrington, Tony" in c
                            for c in cites))

    def test_livescore_form_signal_in_story_scores(self):
        enr = enrichment_for({"livescore": LIVESCORE})
        feats = ss.build_features(_event(), enrichment=enr)
        central = {"mu_home": 1.4, "mu_away": 1.1, "mu_total": 2.5,
                   "mu_corners": 10.0}
        grid = [[0.1] * 4 for _ in range(4)]
        grid = [[v / 1.6 for v in r] for r in grid]
        half = {"p_h2_home": 0.4, "p_h2_draw": 0.3, "p_h2_away": 0.3,
                "p_1h_over05": 0.7, "p_weh_home": 0.6,
                "p_weh_away": 0.5}
        scores = ss.story_scores(feats, central, grid, half)
        sig = scores["RESULT_HANDICAP"]["signals"]
        self.assertIn("livescore_form_diff", sig)
        self.assertAlmostEqual(sig["livescore_form_diff"],
                               1.0 + 14 / 200.0)


class TestPreviewsWiring(unittest.TestCase):
    def test_news_bonus_fires_on_rows_and_count(self):
        base = ss.build_features(_event())
        self.assertEqual(ss.news_score(base), 0.5)
        rows = ss.build_features(_event(), enrichment={
            "previews": [{"title": "Preview A"}],
            "previews_found": 10})
        self.assertAlmostEqual(ss.news_score(rows), 0.7)
        count_only = ss.build_features(_event(), enrichment={
            "previews": [], "previews_found": 19})
        self.assertAlmostEqual(ss.news_score(count_only), 0.7)
        cites = ss.data_citations(count_only)
        self.assertTrue(any("count only" in c for c in cites))
        cites = ss.data_citations(rows)
        self.assertTrue(any("Preview A" in c for c in cites))

    def test_load_previews_file_shapes(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "preview_search_2026-12-14.json")
            with open(path, "w") as f:
                json.dump({"searched_ok": {"sr:match:1": 20},
                           "previews": {"sr:match:2": [
                               {"title": "T", "source": "x"}]}},
                          f)
            out = ss.load_previews_file(path)
        self.assertEqual(out["sr:match:1"],
                         {"rows": [], "count": 20,
                          "status": "searched"})
        self.assertEqual(out["sr:match:2"]["count"], 1)
        self.assertEqual(out["sr:match:2"]["rows"][0]["title"], "T")
        self.assertEqual(ss.load_previews_file("/nonexistent.json"),
                         {})


class TestWeatherHonesty(unittest.TestCase):
    def test_real_retrieved_at_and_zero_weight(self):
        wx = {"source": "open-meteo",
              "retrieved_at": "2026-12-14T00:13:53Z",
              "value": {"precipitation_mm": 0.0,
                        "wind_speed_kmh": 15.8,
                        "temperature_c": 11.5, "venue": "MKM"}}
        feats = ss.build_features(_event(weather=wx))
        self.assertEqual(feats["weather"]["retrieved_at"],
                         "2026-12-14T00:13:53Z")
        self.assertEqual(feats["weather"]["weight"], 0.0)
        cites = ss.data_citations(feats)
        self.assertTrue(any("2026-12-14T00:13:53Z" in c
                            and "zero weight" in c for c in cites))
        self.assertFalse(any("2026-12-02" in c for c in cites))


class TestMergeCitations(unittest.TestCase):
    def test_citations_reach_rationale_once(self):
        v = {"rationale": "Assigned market: X Home @ 1.50."}
        sv = {"data_citations": ["Elo (beyondELO): 1756 vs 1658, "
                                 "blended at weight 0.134."],
              "elo_w": 0.134, "elo_w_basis": "rating_deviation",
              "previews_found": 12,
              "livescore_form_present": True}
        goat_merge._append_data_citations(v, sv)
        goat_merge._append_data_citations(v, sv)
        self.assertEqual(v["rationale"].count("blended at weight"),
                         1)
        self.assertEqual(v["elo_w"], 0.134)
        self.assertEqual(v["previews_found"], 12)


if __name__ == "__main__":
    unittest.main()
