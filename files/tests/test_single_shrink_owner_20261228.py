#!/usr/bin/env python3
"""Single shrink owner for count rates (lane 4459 audit, lane 4468).

The selector pricing chain used to shrink thin count rates three
times: enrichment, story_selector._count_rate, then
selector_grid.count_means, with corners paths adding k=5 or k=15
before the last layer. These tests pin the repaired contract:
adapter ships raw rates with per-family n, _count_rate does not
shrink, corners sources enter raw, and count_means shrinks exactly
once and stamps the effective raw weight.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import ne2_packet_adapter as adapter
import selector_grid as grid
import story_selector as ss


def _feats(family, home, away, n_home, n_away, **extra):
    block = {"home": home, "away": away,
             "n_home": n_home, "n_away": n_away}
    block.update(extra)
    return {"counts": {family: block}}


class TestCountMeansSingleShrink(unittest.TestCase):
    def test_thin_rate_shrinks_exactly_once(self):
        # Corners raw 8.0 at n=2, league 4.75, k=12: one shrink only.
        feats = _feats("corners", 8.0, 4.75, 2, 5)
        mu_h, _ = grid.count_means(feats, "corners")
        expected = (8.0 * 2 + 4.75 * 12) / 14.0
        self.assertAlmostEqual(mu_h, expected, places=9)
        c = feats["counts"]["corners"]
        self.assertEqual(c["shrink_owner"], "count_means")
        self.assertAlmostEqual(c["raw_weight_home"], 2.0 / 14.0, places=9)

    def test_no_weight_cliff_at_n5(self):
        for family, k in (("corners", 12), ("fouls", 6)):
            w4 = 4.0 / (4.0 + k)
            w5 = 5.0 / (5.0 + k)
            self.assertLess(w5 / w4, 1.6, family)
            feats = _feats(family, 20.0, 20.0, 4, 5)
            grid.count_means(feats, family)
            c = feats["counts"][family]
            self.assertAlmostEqual(c["raw_weight_home"], w4, places=9)
            self.assertAlmostEqual(c["raw_weight_away"], w5, places=9)

    def test_against_shrinks_symmetrically_with_n(self):
        # Away conceded rate 9.5 at n=2 shrinks toward league 4.75
        # at the same corners k=12 before it multiplies the home mu.
        feats = _feats("corners", 4.75, 4.75, 5, 5,
                       against_home=9.5, n_against_home=2)
        mu_h, _ = grid.count_means(feats, "corners")
        shrunk_against = (9.5 * 2 + 4.75 * 12) / 14.0
        self.assertAlmostEqual(mu_h, 4.75 * shrunk_against / 4.75,
                               places=9)
        self.assertEqual(feats["counts"]["corners"]["against_shrink"],
                         "home:shrunk_same_k away:league_mean_labelled")

    def test_against_without_n_refused_to_league_mean_labelled(self):
        feats = _feats("corners", 4.75, 4.75, 5, 5, against_home=9.5)
        mu_h, _ = grid.count_means(feats, "corners")
        self.assertAlmostEqual(mu_h, 4.75, places=9)
        self.assertEqual(feats["counts"]["corners"]["against_shrink"],
                         "home:refused_n_missing away:league_mean_labelled")

    def test_absent_against_is_league_mean_labelled(self):
        feats = _feats("fouls", 11.5, 11.5, 5, 5)
        grid.count_means(feats, "fouls")
        self.assertEqual(feats["counts"]["fouls"]["against_shrink"],
                         "league_mean_labelled")

    def test_docstring_names_the_owner(self):
        self.assertIn("single shrink owner", grid.count_means.__doc__.lower())


class TestAdapterRawAndPerFamilyN(unittest.TestCase):
    def _entry(self):
        side = {
            "matches_with_data": 5,
            "corners": {"for_avg": 5.0, "for_avg_raw": 8.0, "for_n": 2},
            "fouls": {"for_avg": 11.0, "for_avg_raw": 14.0, "for_n": 5},
            "offsides": {"for_avg": 2.0, "for_n": 3},
            "yellow_cards": {"for_avg_raw": 2.0, "for_n": 4},
            "red_cards": {"for_avg_raw": 0.5, "for_n": 5},
            "shots_on_target": {"for_avg_raw": 4.0, "for_n": 5},
            "shots_off_target": {"for_avg_raw": 5.0, "for_n": 3},
            "shots_blocked": {"for_avg_raw": 3.0, "for_n": 5},
            "per_match": [],
        }
        return {"non_goal_rates": {"home": side, "away": dict(side)},
                "goal_timing_halves": {}}

    def test_raw_preferred_and_per_family_n_survives(self):
        out = adapter.last5_for(self._entry())
        home = out["home"]
        # Raw wins over the enrichment-shrunk for_avg.
        self.assertEqual(home["corners"], 8.0)
        self.assertEqual(home["fouls"], 14.0)
        # Family missing in usable matches keeps its own n, never 5.
        self.assertEqual(home["n_corners"], 2)
        self.assertEqual(home["n_fouls"], 5)
        self.assertEqual(home["n_offsides"], 3)
        # Aggregates rest on their thinnest component.
        self.assertEqual(home["cards"], 2.5)
        self.assertEqual(home["n_cards"], 4)
        self.assertEqual(home["shots"], 12.0)
        self.assertEqual(home["n_shots"], 3)
        # Side n stays for goals paths.
        self.assertEqual(home["n"], 5)

    def test_raw_absent_falls_back_to_for_avg(self):
        out = adapter.last5_for(self._entry())
        self.assertEqual(out["home"]["offsides"], 2.0)


class TestBuildFeaturesNoSecondShrink(unittest.TestCase):
    def test_thin_fouls_rate_enters_counts_raw(self):
        last5 = {
            "home": {"n": 5, "fouls": 20.0, "n_fouls": 2},
            "away": {"n": 5, "fouls": 11.5, "n_fouls": 5},
        }
        feats = ss.build_features({"eventId": "sr:match:1"},
                                  last5=last5)
        c = feats["counts"]["fouls"]
        self.assertEqual(c["home"], 20.0)
        self.assertEqual(c["n_home"], 2)
        self.assertEqual(c["src_home"], "last5-thin")

    def test_corners_lastx_enters_raw_equal_weight(self):
        def side(f, a):
            return {"corners_lastxextended": {
                "for_avg": f, "against_avg": a,
                "for_n": 5, "against_n": 5}}
        enr = {"non_goal_rates": {"home": side(6.2, 4.2),
                                  "away": side(7.0, 5.0)}}
        feats = ss.build_features({"eventId": "sr:match:1"},
                                  enrichment=enr)
        c = feats["counts"]["corners"]
        # Raw mean of for and opponent against, venue split only.
        self.assertAlmostEqual(c["home"], (6.2 + 5.0) / 2.0 + 0.475,
                               places=9)
        self.assertAlmostEqual(c["away"], (7.0 + 4.2) / 2.0 - 0.475,
                               places=9)
        self.assertEqual(c["src_home"], "corners_lastxextended")


if __name__ == "__main__":
    unittest.main()
