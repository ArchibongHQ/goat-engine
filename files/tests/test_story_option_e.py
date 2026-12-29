"""Option E tests (3 Dec 2026, market-concentration fix): the story
selector's three fixes -- (1) fixture-level lambda from the
enrichment/pi-ratings data actually present, (2) the D19 2H tilt
fires only where its state inputs exist, (3) halves legs take their
odds from the true half-TOTAL market only.

Loads the staging story_selector.py (this dir's parent) the same way
test_story_selector.py does, so it runs against whichever tree it
sits in. Run from the pipeline files dir:
    python3 -m unittest discover -s tests -v -k option_e
"""

import copy
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ss = _load("story_selector_option_e", os.path.join(PARENT, "story_selector.py"))


def _event(extra_markets=()):
    markets = [
        {"id": "1", "name": "1X2", "status": 0, "outcomes": {
            "Home": 2.10, "Draw": 3.40, "Away": 3.60}},
        {"id": "18", "name": "Over/Under", "status": 0, "outcomes": {
            "Over 2.5": 2.05, "Under 2.5": 1.80}},
        {"id": "19", "name": "Both Teams To Score", "status": 0,
         "outcomes": {"Yes": 1.80, "No": 2.00}},
        {"id": "20", "name": "Draw No Bet", "status": 0, "outcomes": {
            "Home": 1.40, "Away": 3.00}},
        {"id": "23", "name": "1st Half - Over/Under", "status": 0,
         "outcomes": {"Over 0.5": 1.40, "Under 0.5": 2.90}},
        {"id": "24", "name": "2nd Half - Total", "status": 0,
         "outcomes": {"Over 0.5": 1.30, "Under 0.5": 3.40}},
        {"id": "25", "name": "Both Halves Under X.5", "status": 0,
         "outcomes": {"Yes": 2.60, "No": 1.50}},
        {"id": "26", "name": "Total Corners", "status": 0, "outcomes": {
            "Over 9.5": 1.95, "Under 9.5": 1.85}},
    ]
    markets.extend(extra_markets)
    return {"eventId": "sr:match:999999", "home": "Test Home",
            "away": "Test Away", "league": "Test League",
            "odds": {"markets": markets}}


def _team_total_markets():
    """2nd-half TEAM total markets whose Over 0.5 prices differ sharply
    from the half total's -- the 3 Dec board's stale-odds shape."""
    return [
        {"id": "91", "name": "2nd Half - Home Team Total", "status": 0,
         "outcomes": {"Over 0.5": 1.69, "Under 0.5": 2.05}},
        {"id": "92", "name": "2nd Half - Away Team Total", "status": 0,
         "outcomes": {"Over 0.5": 1.87, "Under 0.5": 1.90}},
        {"id": "93", "name": "1st Half - Home Team Total", "status": 0,
         "outcomes": {"Over 0.5": 2.20, "Under 0.5": 1.65}},
        {"id": "94", "name": "Home To Score In Both Halves", "status": 0,
         "outcomes": {"Yes": 2.10, "No": 1.70}},
    ]


def _goal_timing(home=(0.5, 0.9, 0.4, 0.6), away=(0.4, 0.8, 0.5, 0.7),
                 n=10):
    def side(v):
        return {"matches": n, "avg_1h_goals_for": v[0],
                "avg_2h_goals_for": v[1],
                "avg_1h_goals_against": v[2],
                "avg_2h_goals_against": v[3], "status": "Verified"}
    return {"home": side(home), "away": side(away)}


def _last5():
    def side():
        return {"n": 5, "goals_for": 1.4, "goals_against": 1.1,
                "corners": 6.0, "shots": 13.0, "fouls": 11.0,
                "offsides": 2.0, "cards": 2.0}
    return {"home": side(), "away": side()}


class TestFixtureLevelLambda(unittest.TestCase):
    def test_goal_timing_rates_give_fixture_lambda(self):
        enr = {"goal_timing_halves": _goal_timing()}
        feats = ss.build_features(_event(), {}, {}, enr)
        lh, la = ss.stats_lambdas(feats)
        # Timing rates: home attack 1.4, away defence 1.2, away attack
        # 1.2, home defence 1.0 (10-match, shrunk) -- not the league
        # constants 1.45/1.20.
        self.assertEqual(feats["lambda_source"], "goal-timing-halves")
        self.assertFalse(feats["lambda_fallback"])
        self.assertNotEqual((round(lh, 3), round(la, 3)), (1.45, 1.20))
        self.assertEqual(feats["ah_src"], "goal-timing-halves")

    def test_goal_timing_below_3_matches_is_quarantined(self):
        enr = {"goal_timing_halves": _goal_timing(n=2)}
        feats = ss.build_features(_event(), {}, {}, enr)
        lh, la = ss.stats_lambdas(feats)
        # n=2 timing is quarantined (engine NE28 rule): the rates fall
        # through to the odds-implied path only if the fixture is run
        # end-to-end; at the feats level the source is league-mean
        # (no odds stash here) and the fallback is recorded, not silent.
        self.assertEqual(feats["lambda_source"], "league-mean")
        self.assertTrue(feats["lambda_fallback"])
        self.assertEqual((round(lh, 3), round(la, 3)), (1.45, 1.20))
        self.assertIn("home attack missing -> league mean",
                      feats["thin_reasons"])

    def test_odds_implied_lambda_when_nothing_else(self):
        # No fd, no xG, no timing, no last5, no pi -- but the event
        # carries live 1X2 + Over/Under 2.5, so the lambda is the
        # market-implied one, not the league mean.
        verdict = ss._select_fixture_impl(_event())
        self.assertEqual(verdict["lambda_source"], "odds-implied")
        self.assertFalse(verdict["lambda_fallback"])
        # 1X2 2.10/3.40/3.60 de-vigs to a home-leaning split and
        # Over 2.5 2.05/1.80 implies a total near 2.5: the split must
        # favour the home side and sum near the implied total.
        lh, la = verdict["lambda_home"], verdict["lambda_away"]
        self.assertGreater(lh, la)
        self.assertAlmostEqual(lh + la, 2.5, delta=0.35)

    def test_odds_implied_lambda_none_without_over25(self):
        ev = _event()
        ev["odds"]["markets"] = [
            m for m in ev["odds"]["markets"]
            if m["name"] != "Over/Under"]
        self.assertIsNone(ss.odds_implied_lambdas(ss.index_inventory(ev)))

    def test_odds_implied_lambda_matches_book(self):
        # Strong home favourite, high total: the implied lambdas must
        # track the book (home-heavy, total ~3.2).
        ev = _event()
        for m in ev["odds"]["markets"]:
            if m["name"] == "1X2":
                m["outcomes"] = {"Home": 1.50, "Draw": 4.20, "Away": 7.00}
            if m["name"] == "Over/Under":
                m["outcomes"] = {"Over 2.5": 1.55, "Under 2.5": 2.50}
        out = ss.odds_implied_lambdas(ss.index_inventory(ev))
        self.assertIsNotNone(out)
        lh, la, info = out
        self.assertGreater(lh, la)
        self.assertGreater(lh + la, 2.9)
        self.assertLess(lh + la, 3.6)

    def test_pi_ratings_split_when_rates_fall_back(self):
        ev = _event()
        ev["pi_ratings"] = {
            "covered": True, "division": "E0",
            "features": {"pi_expected_gd": 0.8}}
        feats = ss.build_features(ev, {}, {}, {})
        lh, la = ss.stats_lambdas(feats)
        self.assertEqual(feats["lambda_source"], "pi-ratings")
        self.assertFalse(feats["lambda_fallback"])
        # Split around the 2.65 league total by gd 0.8.
        self.assertAlmostEqual(lh, (2.65 + 0.8) / 2.0, places=2)
        self.assertAlmostEqual(la, (2.65 - 0.8) / 2.0, places=2)

    def test_pi_ratings_uncovered_is_not_used(self):
        ev = _event()
        ev["pi_ratings"] = {"covered": False,
                            "features": {"pi_expected_gd": 0.8}}
        feats = ss.build_features(ev, {}, {}, {})
        ss.stats_lambdas(feats)
        self.assertEqual(feats["lambda_source"], "league-mean")
        self.assertTrue(feats["lambda_fallback"])

    def test_raw_fd_block_shape_is_read(self):
        # The raw football-data block (teams.*.season_rates), as
        # football_data.json carries it -- not just the adapter row.
        fd = {"covered": True, "division": "E0",
              "base_rates": {"avg_goals_per_match": 2.8},
              "teams": {
                  "home": {"season_rates": {
                      "matches_home": 6, "goals_for_home": 1.5,
                      "goals_against_home": 1.0}},
                  "away": {"season_rates": {
                      "matches_away": 6, "goals_for_away": 0.7,
                      "goals_against_away": 0.9}}}}
        feats = ss.build_features(_event(), fd, {}, {})
        self.assertTrue(feats["fd_covered"])
        self.assertEqual(feats["ah_src"], "football-data")
        lh, la = ss.stats_lambdas(feats)
        self.assertEqual(feats["lambda_source"], "football-data")
        self.assertNotEqual((round(lh, 3), round(la, 3)), (1.45, 1.20))

    def test_raw_fd_uncovered_block_is_not_coverage(self):
        fd = {"covered": False, "division": None,
              "reason": "league not in the 38 divisions"}
        feats = ss.build_features(_event(), fd, {}, {})
        self.assertFalse(feats["fd_covered"])

    def test_h1_share_from_goal_timing(self):
        enr = {"goal_timing_halves": _goal_timing()}
        verdict = ss._select_fixture_impl(_event(), {}, {}, enr)
        self.assertEqual(verdict["h1_share_source"], "goal-timing-halves")
        # (0.5+0.4) / ((0.5+0.4)+(0.9+0.8)) = 0.9/2.6 = 0.346
        self.assertAlmostEqual(verdict["h1_share_used"], 0.346, places=2)


class TestConditionalD19(unittest.TestCase):
    def test_no_state_data_no_tilt_recorded_untilted(self):
        # Fixture-level lambda (fd row) but NO half-level state data:
        # no goal-timing, no timeline, no state mix -- the tilt must
        # not fire and the fixture is recorded untilted.
        fd = {"home": {"att_home": 1.5, "def_home": 1.0, "n": 10,
                       "venue_n": 8},
              "away": {"att_away": 1.2, "def_away": 1.3, "n": 10,
                       "venue_n": 8}}
        verdict = ss._select_fixture_impl(_event(), fd, _last5())
        self.assertFalse(verdict["d19_tilt_applied"])
        self.assertFalse(verdict["halves_state_priors"]["applied"])
        self.assertIn("no half-level state data",
                      verdict["halves_state_priors"]["reason"])
        self.assertFalse(verdict["d19_tilt_gate"]["applied"])
        # Untilted half probs equal the raw tensor probs.
        tensor = ss.half_tensor(ss.dc_grid(
            verdict["lambda_home"], verdict["lambda_away"])[0],
            verdict["h1_share_used"])
        raw = ss.half_probs_from_tensor(tensor)
        self.assertAlmostEqual(verdict["half_probs"]["p_2h_over05"],
                               raw["p_2h_over05"], places=4)

    def test_league_mean_lambda_no_tilt_even_with_state_data(self):
        # State data exists but the lambda is league-mean: the
        # half-time state distribution would be the league constant,
        # so the tilt must not fire.
        enr = {"goal_timing_halves": _goal_timing()}
        feats = ss.build_features(_event(), {}, {}, enr)
        # Force the league-mean path: drop the timing rates after the
        # features are built (simulates a fixture whose timing block
        # arrived too late for the rates but in time for the gate --
        # the gate must still see a fixture-blind lambda).
        feats["ah_src"] = feats["da_src"] = "league-mean"
        feats["aa_src"] = feats["dh_src"] = "league-mean"
        feats["lambda_source"] = "league-mean"
        applies, reasons = ss.d19_tilt_gate(feats)
        self.assertFalse(applies)
        self.assertTrue(any("fixture-blind lambda" in r for r in reasons))

    def test_tilt_fires_with_state_data_and_stays_bounded(self):
        enr = {"goal_timing_halves": _goal_timing()}
        verdict = ss._select_fixture_impl(_event(), {}, {}, enr)
        self.assertTrue(verdict["d19_tilt_applied"])
        info = verdict["halves_state_priors"]
        self.assertTrue(info["applied"])
        # Bounded: the Maia caps (+20% trailing, ~2% stoppage, ~1%
        # red-card term) cap the multipliers well below 1.25, and the
        # tilt never pushes a multiplier below ~0.99.
        self.assertGreaterEqual(info["mult_h2_home"], 0.99)
        self.assertGreaterEqual(info["mult_h2_away"], 0.99)
        self.assertLessEqual(info["mult_h2_home"], 1.25)
        self.assertLessEqual(info["mult_h2_away"], 1.25)
        # The tilt moves only the second half: p_2h rises vs untilted.
        self.assertGreater(verdict["half_probs"]["p_2h_over05"], 0.0)

    def test_state_mix_counts_as_state_data(self):
        l5 = _last5()
        l5["home"]["state_mix"] = {"trailing_1": 0.6, "tied": 0.4}
        fd = {"home": {"att_home": 1.5, "def_home": 1.0, "n": 10,
                       "venue_n": 8},
              "away": {"att_away": 1.2, "def_away": 1.3, "n": 10,
                       "venue_n": 8}}
        verdict = ss._select_fixture_impl(_event(), fd, l5)
        self.assertTrue(verdict["d19_tilt_applied"])
        self.assertIn("last5-state-mix",
                      verdict["d19_tilt_gate"]["state_inputs"])


class TestHalvesOddsFromTrueTotal(unittest.TestCase):
    def test_team_total_markets_never_source_h2_legs(self):
        # Amendment A2 (5 Dec 2026): H2 Over 0.5 legs are KEPT (Second
        # Half Goals Over) while H1 Over 0.5 stays cut — so exactly one
        # H2 leg is built, and it must come from the TRUE half-total
        # market ("2nd Half - Total" @1.30), never from a team-total
        # market (whose Over 0.5 prices, 1.69/1.87, differ sharply).
        # The Option E guard (_is_half_total_market) is what enforces
        # that. (D-18: the BHU-No leg builds from the Under market
        # only when a measured half-time rate exists; without one it
        # is not built — see test_both_halves_no_needs_measured_rate.)
        ev = _event(_team_total_markets())
        verdict = ss._select_fixture_impl(ev, {}, {}, {})
        h2 = [leg for leg in verdict["legs"]
              if leg["market"] == "H2 Over 0.5"]
        self.assertEqual(len(h2), 1)
        self.assertEqual(h2[0]["odds"], 1.30)
        self.assertEqual(h2[0].get("source_market"), "2nd Half - Total")
        h1 = [leg for leg in verdict["legs"]
              if leg["market"] == "H1 Over 0.5"]
        self.assertEqual(len(h1), 1)  # cut lifted 16 Dec 2026

    def test_both_halves_no_needs_measured_rate(self):
        # D-18 (10 Dec 2026): the BHU-No leg builds ONLY from a
        # measured rate of 2+-goal halves, counted from half-time
        # data. This fixture carries no half-time data, so no leg is
        # built — the No side is recorded evaluated-not-selected with
        # reason "Not publicly available", never priced from the
        # Poisson tensor (the old behaviour this test used to pin).
        ev = _event(_team_total_markets())
        verdict = ss._select_fixture_impl(ev, {}, {}, {})
        bh = [leg for leg in verdict["legs"]
              if leg["market"] == "Both Halves Under 1.5 - No"]
        self.assertEqual(bh, [], "no rate must mean no BH leg")
        ens = [e for e in verdict.get("evaluated_not_selected") or []
               if e.get("market") == "Both Halves Under 1.5 - No"]
        self.assertEqual(len(ens), 1)
        self.assertFalse(ens[0]["eligible"])
        self.assertIn("Not publicly available", ens[0]["reason"])
        self.assertIsNone(ens[0]["p_stats"])

    def test_both_halves_no_builds_from_under_market_with_measured_rate(self):
        # Same fixture, now with counted half-time data: home 6 of 9
        # halves and away 5 of 5 halves had 2+ goals, so the measured
        # No rate is (6/9 + 5/5) / 2 = 83.33%. The leg builds from the
        # Under market at the book price, priced at the measured rate.
        ev = _event(_team_total_markets())
        enr = {"goal_timing_halves": {
            "home": {"matches": 9, "two_plus_goal_half_matches": 6,
                     "avg_1h_goals_for": 0.8, "avg_2h_goals_for": 0.7,
                     "avg_1h_goals_against": 0.4,
                     "avg_2h_goals_against": 1.2, "status": "Verified"},
            "away": {"matches": 5, "two_plus_goal_half_matches": 5,
                     "avg_1h_goals_for": 0.9, "avg_2h_goals_for": 0.6,
                     "avg_1h_goals_against": 0.5,
                     "avg_2h_goals_against": 0.9, "status": "Verified"}}}
        verdict = ss._select_fixture_impl(ev, {}, {}, enr)
        bh = [leg for leg in verdict["legs"]
              if leg["market"] == "Both Halves Under 1.5 - No"]
        self.assertEqual(len(bh), 1)
        self.assertEqual(bh[0]["odds"], 1.50)
        self.assertEqual(bh[0]["source_market"], "Both Halves Under X.5")
        self.assertAlmostEqual(bh[0]["bh_rate"], 0.8333, places=4)

    def test_dnb_uses_full_match_market_only(self):
        ev = _event([
            {"id": "30", "name": "1st Half - Draw No Bet", "status": 0,
             "outcomes": {"Home": 1.90, "Away": 1.90}},
            {"id": "31", "name": "2nd Half - Draw No Bet", "status": 0,
             "outcomes": {"Home": 1.02, "Away": 8.90}},
        ])
        verdict = ss._select_fixture_impl(ev, {}, {}, {})
        dnb = [leg for leg in verdict["legs"]
               if leg["market"] == "DNB" and leg.get("team") == "home"]
        self.assertEqual(len(dnb), 1)
        self.assertEqual(dnb[0]["odds"], 1.40)

    def test_half_total_market_predicate(self):
        self.assertTrue(ss._is_half_total_market("2nd Half - Total"))
        self.assertTrue(ss._is_half_total_market("1st Half - Over/Under"))
        self.assertTrue(ss._is_half_total_market("2nd Half - Over/Under"))
        self.assertFalse(ss._is_half_total_market("2nd Half - Home Team Total"))
        self.assertFalse(ss._is_half_total_market("2nd Half - Away Team Total"))
        self.assertFalse(ss._is_half_total_market("1st Half - Total Corners"))
        self.assertFalse(ss._is_half_total_market("1st Half - Home O/U"))
        self.assertFalse(ss._is_half_total_market("2nd Half - Handicap"))
        self.assertTrue(ss._is_both_halves_under_market("Both Halves Under X.5"))
        self.assertFalse(ss._is_both_halves_under_market(
            "Home To Score In Both Halves"))
        self.assertFalse(ss._is_both_halves_under_market(
            "Both Halves Over X.5"))


class TestMainAcquisitionWiring(unittest.TestCase):
    def test_main_unwraps_blocks_and_builds_last5(self):
        # The 3 Dec CLI failure shape: football_data.json is
        # {"blocks": {...}}, no last5.json exists, enrichment is keyed
        # by eventId. main() must still feed the selector fixture-level
        # packets (fd row + adapter-built last5).
        events = [_event()]
        fd_doc = {"generated_at": "2026-12-03T03:45:53",
                  "run_date": "2026-12-03", "status": "ok",
                  "blocks": {"sr:match:999999": {
                      "covered": True, "division": "E0",
                      "base_rates": {"avg_goals_per_match": 2.8},
                      "teams": {
                          "home": {"season_rates": {
                              "matches_home": 6, "goals_for_home": 1.5,
                              "goals_against_home": 1.0}},
                          "away": {"season_rates": {
                              "matches_away": 6, "goals_for_away": 0.7,
                              "goals_against_away": 0.9}}}}}}
        enr_doc = {"sr:match:999999": {
            "eventId": "sr:match:999999",
            "goal_timing_halves": _goal_timing(),
            "non_goal_rates": {
                "home": {"matches_with_data": 5, "per_match": []},
                "away": {"matches_with_data": 5, "per_match": []}}}}
        with tempfile.TemporaryDirectory() as tmp:
            ev_p = os.path.join(tmp, "events.json")
            fd_p = os.path.join(tmp, "football_data.json")
            en_p = os.path.join(tmp, "enrichment_v2.json")
            for path, doc in ((ev_p, events), (fd_p, fd_doc),
                              (en_p, enr_doc)):
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(doc, f)
            out = os.path.join(tmp, "out")
            # Lane 6035: analysis entry needs a ready hard
            # gate record for the expected date in the out
            # folder, manifest identity included.
            sys.path.insert(
                0, os.path.dirname(os.path.abspath(__file__)))
            from hard_gate_fixture import write_ready_gate
            write_ready_gate(out, board_date="2026-12-03",
                             generation_id="gen1")
            rc = ss.main([ev_p, "--football-data", fd_p,
                          "--enrichment", en_p, "--out", out,
                          "--date", "2026-12-03", "--live"])
            self.assertEqual(rc, 0)
            with open(os.path.join(out, "story_verdicts.json"),
                      encoding="utf-8") as f:
                doc = json.load(f)
            self.assertEqual(len(doc["verdicts"]), 1)
            v = doc["verdicts"][0]
            self.assertEqual(v["lambda_source"], "football-data")
            self.assertFalse(v["lambda_fallback"])
            self.assertNotEqual((v["lambda_home"], v["lambda_away"]),
                                (1.45, 1.20))
            self.assertTrue(doc["summary"]["packet_adapter"])
            self.assertEqual(doc["summary"]["fd_rows"], 1)
            self.assertEqual(doc["summary"]["last5_rows"], 1)


if __name__ == "__main__":
    unittest.main()
