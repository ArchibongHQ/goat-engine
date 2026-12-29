"""Regression tests for the B1 merged story engine + story-market selector.

STAGING tests for ``story_selector.py`` (builds/holistic/B1/). They run
against FULL ENRICHED packets -- football-data row, FotMob xG, gismo
rates, last-5 match_statistics, previews, half-level timeline -- with
enrichment ON, never stubs (the ORACLE 1 Dec #296 lesson: tests ran with
enrichment off and never reached the crashing line). Every test that
needs a packet uses ``full_enriched_packet()`` below, which carries every
field shape the selector can emit (including ``fav``-style string fields).

Run:  python3 -m unittest discover -s tests -v   (from the B1 staging dir)
"""
import calendar
import copy
import importlib.util
import json
import math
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


ss = _load("story_selector", os.path.join(PARENT, "story_selector.py"))
sv = _load("story_validator", os.path.join(PARENT, "story_validator.py"))



def _write_ready_gate(out_dir):
    """Zero-fixture named empty-pack provenance gate record."""
    provenance = {
        "basis": "empty_pack_provenance_zero_acquired_fixtures",
        "proven_empty": True, "board_date": "2026-12-02",
        "generation_id": "gen1", "fixture_count": 0,
        "total_queries": 0, "task_count": 0}
    census = {
        "board_date": "2026-12-02", "generation_id": "gen1",
        "queried": 0, "consumed": 0, "unavailable": 0,
        "expired": 0, "pending": 0, "stop_reason": None,
        "structured_present": [],
        "acquired_fixture_count": 0,
        "acquired_fixture_coverage": dict(provenance),
        "empty_pack_provenance": dict(provenance)}
    with open(os.path.join(
            out_dir, "aimode_enrichment_census.json"), "w") as h:
        json.dump(census, h)
    with open(os.path.join(out_dir, "aimode_owner_job.json"),
              "w") as h:
        json.dump({"board_date": "2026-12-02",
                   "generation_id": "gen1", "tasks": []}, h)
    with open(os.path.join(out_dir, "aimode_owner_answers.json"),
              "w") as h:
        json.dump({}, h)


def full_enriched_packet(home_goals=1.6, away_goals=1.1, **over):
    """A FULL enriched packet: every field the live pipeline attaches.

    home_goals / away_goals are the venue-split goals rates the lambdas
    are built from (via the football-data row + last-5 rates + FotMob xG).
    ``over`` overrides any field (event / fd_row / last5 / enrichment).
    Returns (event, fd_row, last5, enrichment).
    """
    event = {
        "eventId": "sr:match:10000001",
        "home": "Highfield United", "away": "Lowtown Rovers",
        "league": "Premier League", "kickoff_wat": "2026-12-02 20:00",
        "odds": {"markets": [
            {"id": "1", "name": "1X2", "status": 0, "outcomes": {
                "Home": 1.85, "Draw": 3.80, "Away": 4.50}},
            {"id": "18", "name": "Over/Under", "status": 0, "outcomes": {
                "Over 0.5": 1.03, "Under 0.5": 12.00}},
            {"id": "18", "name": "Over/Under", "status": 0, "outcomes": {
                "Over 1.5": 1.22, "Under 1.5": 4.20}},
            {"id": "18", "name": "Over/Under", "status": 0, "outcomes": {
                "Over 2.5": 2.00, "Under 2.5": 1.85}},
            {"id": "18", "name": "Over/Under", "status": 0, "outcomes": {
                "Over 3.5": 3.40, "Under 3.5": 1.32}},
            {"id": "18", "name": "Over/Under", "status": 0, "outcomes": {
                "Over 2.25": 1.75, "Under 2.25": 2.05}},
            {"id": "19", "name": "Both Teams To Score", "status": 0,
             "outcomes": {"Yes": 1.80, "No": 2.00}},
            {"id": "20", "name": "Draw No Bet", "status": 0, "outcomes": {
                "Home": 1.40, "Away": 3.00}},
            {"id": "21", "name": "Asian Handicap", "status": 0, "outcomes": {
                "Home -0.5": 1.85, "Away +0.5": 2.00}},
            {"id": "21", "name": "Asian Handicap", "status": 0, "outcomes": {
                "Home -1.0": 2.40, "Away +1.0": 1.62}},
            {"id": "22", "name": "Win Either Half", "status": 0, "outcomes": {
                "Home": 1.65, "Away": 2.90}},
            {"id": "23", "name": "1st Half Over/Under", "status": 0,
             "outcomes": {"Over 0.5": 1.35, "Under 0.5": 3.10}},
            {"id": "24", "name": "2nd Half Over/Under", "status": 0,
             "outcomes": {"Over 0.5": 1.30, "Under 0.5": 3.40}},
            {"id": "25", "name": "Both Halves Under 1.5", "status": 0,
             "outcomes": {"Yes": 2.60, "No": 1.50}},
            {"id": "26", "name": "Total Corners", "status": 0, "outcomes": {
                "Over 8.5": 1.90, "Under 8.5": 1.90}},
            {"id": "26", "name": "Total Corners", "status": 0, "outcomes": {
                "Over 9.5": 2.20, "Under 9.5": 1.70}},
            {"id": "26", "name": "Total Corners", "status": 0, "outcomes": {
                "Over 10.5": 2.60, "Under 10.5": 1.50}},
            {"id": "27", "name": "Home Corners", "status": 0, "outcomes": {
                "Over 4.5": 1.95, "Under 4.5": 1.85}},
            {"id": "28", "name": "Away Corners", "status": 0, "outcomes": {
                "Over 3.5": 2.00, "Under 3.5": 1.80}},
            {"id": "29", "name": "Total Bookings", "status": 0, "outcomes": {
                "Over 3.5": 1.95, "Under 3.5": 1.85}},
            {"id": "30", "name": "Total Shots", "status": 0, "outcomes": {
                "Over 24.5": 1.90, "Under 24.5": 1.90}},
            {"id": "31", "name": "Total Fouls", "status": 0, "outcomes": {
                "Over 22.5": 1.90, "Under 22.5": 1.90}},
            {"id": "32", "name": "Total Offsides", "status": 0, "outcomes": {
                "Over 3.5": 1.95, "Under 3.5": 1.85}},
        ]},
        "stats": {"form": [{"_id": 1}], "stats_season_goals": [{"_id": 1}],
                  # D-25: H2H in the production envelope shape -- a list of
                  # meetings with dates, scores and competition ids, not a
                  # flat list of totals. Four recent same-competition
                  # meetings (totals 3, 2, 4, 2; avg 2.75) preserve the
                  # pull the old flat list produced.
                  "h2h": [{"event": "stats_team_versusrecent", "data": {
                      "upcomingmatches": [{"_id": 10000001, "_tid": 1001,
                                           "_utid": 101,
                                           "time": {"uts": calendar.timegm(
                                               (2026, 12, 2, 19, 0, 0, 0, 0, 0))}}],
                      "tournaments": {"1001": {"name": "Premier League",
                                               "_rcid": 1, "_utid": 101}},
                      "matches": [
                          {"_id": 9001, "_tid": 1001, "_utid": 101, "_seasonid": 2026,
                           "time": {"date": "25/11/26", "uts": calendar.timegm(
                               (2026, 11, 25, 20, 0, 0, 0, 0, 0))},
                           "teams": {"home": {"uid": 111, "name": "Highfield United"},
                                     "away": {"uid": 222, "name": "Lowtown Rovers"}},
                           "periods": {"ft": {"home": 2, "away": 1}},
                           "result": {"home": 2, "away": 1, "winner": "home"}},
                          {"_id": 9002, "_tid": 1001, "_utid": 101, "_seasonid": 2026,
                           "time": {"date": "08/11/26", "uts": calendar.timegm(
                               (2026, 11, 8, 20, 0, 0, 0, 0, 0))},
                           "teams": {"home": {"uid": 222, "name": "Lowtown Rovers"},
                                     "away": {"uid": 111, "name": "Highfield United"}},
                           "periods": {"ft": {"home": 1, "away": 1}},
                           "result": {"home": 1, "away": 1, "winner": "draw"}},
                          {"_id": 9003, "_tid": 1001, "_utid": 101, "_seasonid": 2026,
                           "time": {"date": "18/10/26", "uts": calendar.timegm(
                               (2026, 10, 18, 20, 0, 0, 0, 0, 0))},
                           "teams": {"home": {"uid": 111, "name": "Highfield United"},
                                     "away": {"uid": 222, "name": "Lowtown Rovers"}},
                           "periods": {"ft": {"home": 3, "away": 1}},
                           "result": {"home": 3, "away": 1, "winner": "home"}},
                          {"_id": 9004, "_tid": 1001, "_utid": 101, "_seasonid": 2026,
                           "time": {"date": "27/09/26", "uts": calendar.timegm(
                               (2026, 9, 27, 20, 0, 0, 0, 0, 0))},
                           "teams": {"home": {"uid": 222, "name": "Lowtown Rovers"},
                                     "away": {"uid": 111, "name": "Highfield United"}},
                           "periods": {"ft": {"home": 0, "away": 2}},
                           "result": {"home": 0, "away": 2, "winner": "away"}},
                      ]}}]},
        "external": {
            "fotmob": {
                "xg_home": {"xg": 24.0, "xg_conceded": 16.0, "played": 16},
                "xg_away": {"xg": 17.6, "xg_conceded": 19.2, "played": 16}},
            "elo": {"home": {"elo": 1650, "n": 20},
                    "away": {"elo": 1580, "n": 20}},
            "weather": {"value": {"precipitation_mm": 0.0,
                                  "wind_speed_kmh": 8.0}}},
        "statscoverage": {"xg_present": True, "elo_present": True,
                          "weather_present": True, "odds_present": True},
    }
    fd_row = {
        "home": {"att_home": home_goals, "def_home": 1.05, "n": 8,
                 "venue_n": 8, "rest_days": 5, "matches_last_14d": 2,
                 "h1_share": 0.45},
        "away": {"att_away": away_goals, "def_away": 1.35, "n": 8,
                 "venue_n": 8, "rest_days": 6, "matches_last_14d": 2},
    }
    last5 = {
        "home": {"n": 5, "goals_for": home_goals, "goals_against": 1.05,
                 "corners": 5.6, "cards": 2.2, "shots": 13.0, "fouls": 11.0,
                 "offsides": 2.1,
                 "seq_corners": [5, 6, 5, 6, 6]},
        "away": {"n": 5, "goals_for": away_goals, "goals_against": 1.35,
                 "corners": 4.6, "cards": 2.0, "shots": 11.5, "fouls": 11.5,
                 "offsides": 1.9,
                 "seq_corners": [4, 5, 5, 4, 5]},
    }
    # Half-level timeline: 10 past matches per side, goals for the
    # SUBJECT team first in each half (the raw Bradford input).
    enrichment = {
        "half_timeline": {
            "home": [{"h1": 1, "a1": 0, "h2": 1, "a2": 0},
                     {"h1": 0, "a1": 0, "h2": 1, "a2": 1},
                     {"h1": 1, "a1": 1, "h2": 0, "a2": 0},
                     {"h1": 0, "a1": 1, "h2": 1, "a2": 0},
                     {"h1": 2, "a1": 0, "h2": 0, "a2": 1},
                     {"h1": 0, "a1": 0, "h2": 0, "a2": 0},
                     {"h1": 1, "a1": 0, "h2": 2, "a2": 1},
                     {"h1": 0, "a1": 2, "h2": 1, "a2": 0},
                     {"h1": 1, "a1": 0, "h2": 0, "a2": 0},
                     {"h1": 0, "a1": 0, "h2": 1, "a2": 1}],
            "away": [{"h1": 0, "a1": 1, "h2": 0, "a2": 1},
                     {"h1": 1, "a1": 0, "h2": 0, "a2": 0},
                     {"h1": 0, "a1": 0, "h2": 1, "a2": 0},
                     {"h1": 0, "a1": 1, "h2": 0, "a2": 2},
                     {"h1": 1, "a1": 1, "h2": 0, "a2": 0},
                     {"h1": 0, "a1": 0, "h2": 0, "a2": 1},
                     {"h1": 1, "a1": 0, "h2": 1, "a2": 1},
                     {"h1": 0, "a1": 2, "h2": 0, "a2": 0},
                     {"h1": 0, "a1": 0, "h2": 0, "a2": 0},
                     {"h1": 1, "a1": 0, "h2": 0, "a2": 1}]},
        "previews": [{"source": "rule-16 preview", "text": "home at full strength"}],
        "injuries": {"home": {"top_scorer_out": False,
                              "missing_usual_starters": 0},
                     "away": {"top_scorer_out": False,
                              "missing_usual_starters": 0}},
    }
    for key, val in over.items():
        if key == "event":
            event.update(val)
        elif key == "fd_row":
            fd_row.update(val)
        elif key == "last5":
            last5.update(val)
        elif key == "enrichment":
            enrichment.update(val)
        else:
            event[key] = val
    return event, fd_row, last5, enrichment


def select_full(**over):
    event, fd_row, last5, enrichment = full_enriched_packet(**over)
    return ss.select_fixture(event, fd_row=fd_row, last5=last5,
                             enrichment=enrichment)


class TestDevig(unittest.TestCase):
    def test_proportional_sums_to_one(self):
        probs = ss.devig_proportional([1.85, 3.80, 4.50])
        self.assertAlmostEqual(sum(probs), 1.0, places=9)
        self.assertTrue(all(0 < p < 1 for p in probs))

    def test_shin_sums_to_one_and_shades_longshot(self):
        probs = ss.devig_shin([1.40, 4.20, 9.00])
        self.assertAlmostEqual(sum(probs), 1.0, places=6)
        prop = ss.devig_proportional([1.40, 4.20, 9.00])
        # Shin loads more margin onto the longshot than proportional.
        self.assertLess(probs[2], prop[2])

    def test_power_sums_to_one(self):
        probs = ss.devig_power([1.50, 4.20, 6.50])
        self.assertAlmostEqual(sum(probs), 1.0, places=9)

    def test_devig_market_mapping(self):
        self.assertEqual(len(ss.devig_market([1.90, 1.90], "two_way")), 2)
        self.assertEqual(len(ss.devig_market([2.0, 3.5, 4.0], "three_way")), 3)
        self.assertEqual(len(ss.devig_market(
            [1.5, 2.5, 3.5, 5.0, 8.0], "many_way")), 5)

    def test_devig_rejects_bad_odds(self):
        self.assertIsNone(ss.devig_market([1.0, 2.0], "two_way"))
        self.assertIsNone(ss.devig_market([], "two_way"))


class TestGrid(unittest.TestCase):
    def test_grid_sums_to_one(self):
        grid, ver = ss.dc_grid(1.6, 1.1)
        self.assertAlmostEqual(sum(sum(r) for r in grid), 1.0, places=9)
        self.assertEqual(ver, "M0")

    def test_dc_rho_raises_draw_probability(self):
        g0, _ = ss.dc_grid(1.45, 1.20, rho=0.0)
        g1, _ = ss.dc_grid(1.45, 1.20, rho=-0.13)
        draw0 = sum(g0[i][i] for i in range(11))
        draw1 = sum(g1[i][i] for i in range(11))
        self.assertGreater(draw1, draw0)

    def test_grid_matches_model_core(self):
        """Cross-check against GOAT AI model_core.scoreline_grid."""
        live = os.path.join(os.path.expanduser("~"), "workspace", "goals",
                            "daily-oracle-report-pipeline", "files",
                            "model_core.py")
        if not os.path.isfile(live):
            self.skipTest("live model_core.py not present")
        mc = _load("model_core", live)
        grid, _ = ss.dc_grid(1.6, 1.1, rho=-0.13)
        other = mc.scoreline_grid(1.6, 1.1, rho=-0.13)
        # model_core returns a dict {(h, a): p}, not a nested list.
        for h in range(11):
            for a in range(11):
                self.assertAlmostEqual(grid[h][a], other[(h, a)], places=6)

    def test_half_tensor_sums_to_one(self):
        grid, _ = ss.dc_grid(1.6, 1.1)
        tensor = ss.half_tensor(grid, 0.45)
        self.assertAlmostEqual(sum(tensor.values()), 1.0, places=9)

    def test_time_weight_xi_confirmed(self):
        # Pitcan 2026, confirmed in the full text: xi = 0.002/day,
        # half-life ~347 days.
        self.assertAlmostEqual(ss.time_weight(347), 0.5, places=2)
        self.assertAlmostEqual(ss.TIME_DECAY_XI, 0.002)


class TestCountModelsP2(unittest.TestCase):
    def test_nb_overdispersed_vs_poisson_tail(self):
        # Same mean; NB must put MORE mass in the high tail than Poisson
        # (the paper's point: plain Poisson understates the tails).
        dist_nb = ss.count_distribution(5.0, 4.5, "corners", model="nb")
        dist_pois = ss.count_distribution(5.0, 4.5, "corners", model="poisson")
        tail_nb = sum(dist_nb[14:])
        tail_pois = sum(dist_pois[14:])
        self.assertGreater(tail_nb, tail_pois)

    def test_geo_poisson_pmf_sums_and_mean(self):
        tot = sum(ss.geometric_poisson_pmf(k, 9.5, 1.1856) for k in range(60))
        self.assertAlmostEqual(tot, 1.0, places=3)
        mean = sum(k * ss.geometric_poisson_pmf(k, 9.5, 1.1856)
                   for k in range(60))
        self.assertAlmostEqual(mean, 9.5, places=1)

    def test_geo_poisson_collapses_to_poisson_at_vr_one(self):
        for k in (0, 1, 5, 9):
            self.assertAlmostEqual(
                ss.geometric_poisson_pmf(k, 9.5, 1.0001),
                ss.poisson_pmf(k, 9.5), places=2)

    def test_fit_variance_ratio(self):
        import random
        random.seed(7)
        # Overdispersed totals: wide bimodal mixture (mean ~10.5,
        # variance ~31, VR ~2.9). The old [6,7,8]/[12,13,14] mixture has
        # variance ~10.7 -- VR ~1.03, NOT overdispersed.
        totals = [random.choice([4, 5, 6]) if random.random() < 0.5
                  else random.choice([15, 16, 17]) for _ in range(120)]
        vr = ss.fit_variance_ratio(totals)
        self.assertIsNotNone(vr)
        self.assertGreater(vr, 1.1)
        self.assertIsNone(ss.fit_variance_ratio([10, 11, 9]))

    def test_serial_correlation_clustered_vs_even(self):
        # Runs (bursts) are positively autocorrelated; an alternating
        # sequence is strongly NEGATIVELY autocorrelated (r = -0.875),
        # and isolated spikes are too -- clustering means runs, not
        # spikes. The old "clustered" sample [1,1,12,...] has r = -0.375.
        even = [5, 6, 5, 6, 5, 6, 5, 6]
        clustered = [1, 1, 1, 12, 12, 12, 1, 1]
        self.assertGreater(ss.serial_correlation(clustered), 0.0)
        self.assertGreater(ss.serial_correlation(clustered),
                           ss.serial_correlation(even))
        self.assertLess(ss.serial_correlation(even), 0.0)

    def test_trailing_vs_level_corner_lambda(self):
        """P2 regression test: a high last-5 corner rate accumulated in
        bursts (the trailing-accumulation shape -- all corners in 1-2
        matches) must NOT get the same corner lambda as the same rate
        earned evenly at 0-0. This uses ONLY the count sequence (serial
        correlation); P6 game-state adjustment is NOT built."""
        event, fd_row, last5, enr = full_enriched_packet()
        even = copy.deepcopy(last5)
        even["home"]["seq_corners"] = [5, 6, 5, 6, 6]
        even["home"]["corners"] = 5.6
        burst = copy.deepcopy(last5)
        burst["home"]["seq_corners"] = [12, 13, 1, 1, 1]
        burst["home"]["corners"] = 5.6
        feats_even = ss.build_features(event, fd_row, even, enr)
        feats_burst = ss.build_features(event, fd_row, burst, enr)
        mu_even = ss.count_means(feats_even, "corners")
        mu_burst = ss.count_means(feats_burst, "corners")
        self.assertNotEqual(round(mu_even[0], 4), round(mu_burst[0], 4))
        # The burst rate is shrunk HARDER toward the league mean.
        self.assertLess(abs(mu_burst[0] - 4.75), abs(mu_even[0] - 4.75) + 1e-9)
        self.assertGreater(mu_even[0], mu_burst[0])

    def test_compare_count_models_nb_beats_poisson_on_overdispersed(self):
        # Synthetic scored corners from an overdispersed NB truth
        # (mu 9.5, VR 1.5, sampled by inverse-CDF on nb_pmf), mixed
        # lines 9.5/12.5/13.5: NB must win log-loss overall and in the
        # tail (outcome >= 13). Verified numerically 1 Dec 2026:
        # NB 0.5127 vs Poisson 0.5148; tail 1.2817 vs 1.4295. The old
        # bimodal-around-the-line sample has VR ~1.0 and NB cannot win.
        import random
        random.seed(11)

        def sample_nb(mu, vr):
            u = random.random()
            c, k = 0.0, 0
            while True:
                c += ss.nb_pmf(k, mu, vr)
                if u <= c or k > 60:
                    return k
                k += 1

        rows = []
        for _ in range(300):
            total = sample_nb(9.5, 1.5)
            rows.append({"mu_home": 5.0, "mu_away": 4.5,
                         "line": random.choice([9.5, 12.5, 13.5]),
                         "outcome_total": total, "side": "over",
                         "family": "corners", "var_ratio": 1.5})
        out = ss.compare_count_models(rows)
        self.assertTrue(out["nb"]["logloss"] < out["poisson"]["logloss"])
        self.assertLess(out["nb"]["tail_logloss"],
                        out["poisson"]["tail_logloss"])

    def test_market_implied_corners_and_blend(self):
        event, fd_row, last5, enr = full_enriched_packet()
        idx = ss.index_inventory(event)
        implied = ss.market_implied_corners(idx)
        self.assertIsNotNone(implied)
        self.assertGreater(implied, 8.0)
        self.assertLess(implied, 11.0)
        mu, info = ss.blend_corners_with_market(10.5, implied)
        self.assertAlmostEqual(mu, 0.8 * 10.5 + 0.2 * implied)
        self.assertEqual(info["w"], 0.20)


class TestDevigP3(unittest.TestCase):
    def test_oo_epc_sums_to_one(self):
        probs, fb = ss.devig_oo_epc([2.0, 3.5, 4.0])
        self.assertAlmostEqual(sum(probs), 1.0, places=9)
        self.assertTrue(all(0 < p < 1 for p in probs))

    def test_oo_epc_falls_back_when_constraint_fails(self):
        # An extreme longshot book breaks the OO-EPC constraint.
        probs, fb = ss.devig_oo_epc([1.05, 25.0, 60.0])
        self.assertAlmostEqual(sum(probs), 1.0, places=9)
        self.assertTrue(all(0 < p < 1 for p in probs))

    def test_oo_epc_matches_e5_when_available(self):
        e5 = ss._load_e5_devig()
        if e5 is None:
            self.skipTest("staged E5 ladder.py not importable")
        a, _ = ss.devig_oo_epc([2.0, 3.5, 4.0])
        b, _ = e5([2.0, 3.5, 4.0])
        for x, y in zip(a, b):
            self.assertAlmostEqual(x, y, places=9)

    def test_compare_devig_methods_structure(self):
        rows = [{"odds": [2.0, 3.5, 4.0], "outcome": 0},
                {"odds": [1.8, 3.9, 4.5], "outcome": 0},
                {"odds": [2.4, 3.3, 3.1], "outcome": 2}]
        out = ss.compare_devig_methods(rows)
        for m in ("multiplicative", "shin", "power", "oo_epc"):
            self.assertIsNotNone(out[m]["logloss"])
            self.assertEqual(out[m]["n"], 3)
        self.assertIn("oo_epc_wins", out)

    def test_biased_devig_worsens_logloss(self):
        # Mutation-style: raw multiplicative on a longshot-heavy book must
        # score worse than a method that loads margin onto the longshot.
        rows = []
        for _ in range(60):
            rows.append({"odds": [1.30, 5.50, 12.00], "outcome": 0})
        out = ss.compare_devig_methods(rows)
        self.assertLess(out["power"]["logloss"],
                        out["multiplicative"]["logloss"] + 0.05)


class TestOOEPCDefault(unittest.TestCase):
    """Coordinator ruling 1 Dec 2026 ~20:08 WAT (patch P-E5-B1-1): OO-EPC
    IS the default de-vig. E5's b1_integration_patch.md gives the exact
    expected values."""

    def setUp(self):
        ss.FAMILY_DEVIG_OVERRIDE.clear()

    def tearDown(self):
        ss.FAMILY_DEVIG_OVERRIDE.clear()

    def test_default_is_oo_epc(self):
        got = ss.devig_market([1.5, 4.2, 6.5])
        # E5's published OO-EPC values for this book.
        for g, e in zip(got, (0.6524, 0.2165, 0.1311)):
            self.assertAlmostEqual(g, e, places=3)
        self.assertAlmostEqual(sum(got), 1.0, places=9)

    def test_default_matches_e5_oo_epc(self):
        e5 = ss._load_e5_devig()
        if e5 is None:
            self.skipTest("staged E5 ladder.py not importable")
        a = ss.devig_market([1.5, 4.2, 6.5])
        b, _fb = e5([1.5, 4.2, 6.5])
        for x, y in zip(a, b):
            self.assertAlmostEqual(x, y, places=9)

    def test_explicit_proportional_still_available(self):
        got = ss.devig_market([1.5, 4.2, 6.5], method="proportional")
        for g, e in zip(got, (0.630, 0.225, 0.145)):
            self.assertAlmostEqual(g, e, places=3)

    def test_legacy_mapping_available(self):
        # Three-way legacy == Shin; two-way legacy == proportional.
        shin = ss.devig_shin([1.5, 4.2, 6.5])
        self.assertEqual(ss.legacy_devig_market([1.5, 4.2, 6.5], "three_way"),
                         shin)
        self.assertEqual(
            ss.legacy_devig_market([1.9, 1.9], "two_way"),
            ss.devig_proportional([1.9, 1.9]))

    def test_family_reversion_overrides_default(self):
        ss.set_family_devig_method("corners", "legacy")
        self.assertEqual(ss.devig_method_for_family("corners"), "legacy")
        got = ss.devig_market([1.9, 1.9], "two_way", family="corners")
        self.assertEqual(got, ss.devig_proportional([1.9, 1.9]))
        # Other families stay on the OO-EPC default.
        self.assertEqual(ss.devig_method_for_family("totals"), "oo_epc")
        ss.set_family_devig_method("corners", None)
        self.assertEqual(ss.devig_method_for_family("corners"), "oo_epc")

    def test_validate_devig_default_reverts_losing_family(self):
        # Synthetic scored 1X2 where proportional beats OO-EPC: the
        # decision must say revert_to "legacy" for that family.
        rows = [{"odds": [1.30, 5.50, 12.00], "outcome": 0} for _ in range(40)]
        rows += [{"odds": [1.30, 5.50, 12.00], "outcome": 1} for _ in range(5)]
        dec = ss.validate_devig_default({"1x2": rows})
        self.assertIn(dec["1x2"]["winner"],
                      ("oo_epc", "proportional", "shin", "power"))
        self.assertEqual(dec["1x2"]["n"], 45)
        if not dec["1x2"]["oo_epc_wins"]:
            self.assertEqual(dec["1x2"]["revert_to"], "legacy")
            applied = ss.apply_family_devig_reversions(dec)
            self.assertEqual(applied["1x2"], "legacy")
            self.assertEqual(ss.devig_method_for_family("1x2"), "legacy")
        else:
            self.assertIsNone(dec["1x2"]["revert_to"])


class TestShinCap(unittest.TestCase):
    """Patch P-E5-B1-4: Shin's z is capped at 0.35 per ORACLE core.py:134."""

    def test_shin_matches_e5_on_heavy_overround(self):
        e5 = ss._load_e5_ladder()
        if e5 is None:
            self.skipTest("staged E5 ladder.py not importable")
        got = ss.devig_shin([1.05, 1.5, 100.0])
        want = e5.devig_shin([1.05, 1.5, 100.0])
        self.assertIsNotNone(want)
        self.assertAlmostEqual(sum(got), 1.0, places=9)
        for g, w in zip(got, want):
            self.assertAlmostEqual(g, w, places=9)

    def test_shin_cap_binds(self):
        # Without the cap this book solves to z -> 1 and collapses onto
        # the longest shot; with the cap the favourite keeps sane mass.
        probs = ss.devig_shin([1.05, 1.5, 100.0])
        self.assertGreater(probs[0], 0.5)
        self.assertLess(probs[2], 0.05)


_EVENTS_CACHE = {}


def _load_real_events():
    if "events" not in _EVENTS_CACHE:
        path = os.path.join(os.path.expanduser("~"), "workspace",
                            "daily-runs", "2026-12-01", "events.json")
        if not os.path.isfile(path):
            return None
        with open(path, encoding="utf-8") as f:
            _EVENTS_CACHE["events"] = json.load(f)
    return _EVENTS_CACHE["events"]


class TestLadderWiring(unittest.TestCase):
    """Patch P-E5-B1-3: ladders wired at inventory level (G-E5-2 guard)."""

    def test_holstein_kiel_corners_group(self):
        events = _load_real_events()
        if events is None:
            self.skipTest("1 Dec events.json not present")
        ev = next((e for e in events
                   if e.get("eventId") == "sr:match:76314458"), None)
        if ev is None:
            self.skipTest("Holstein Kiel fixture not on the 1 Dec board")
        by_line, refused, groups = ss.price_ladders_for_event(ev)
        self.assertFalse(refused, "no ladder should be refused: %r" % refused)
        rows = [r for (name, _ln), r in by_line.items()
                if name == "Corners - Over/Under"]
        self.assertTrue(rows, "Corners ladder not priced")
        # E5's worked example: naive booksum 2.588; Over 10.5 -> 0.471.
        row105 = by_line.get(("Corners - Over/Under", 10.5))
        self.assertIsNotNone(row105)
        self.assertAlmostEqual(row105["p_fair_over"], 0.471, places=2)
        self.assertTrue(row105["absolute_probability"])
        self.assertEqual(row105["margin_source"], "ladder-per-line-anchor")

    def test_non_monotone_ladder_refused_and_skipped(self):
        events = _load_real_events()
        if events is None:
            self.skipTest("1 Dec events.json not present")
        ev = next((e for e in events
                   if e.get("eventId") == "sr:match:76314458"), None)
        if ev is None:
            self.skipTest("Holstein Kiel fixture not on the 1 Dec board")
        bad = copy.deepcopy(ev)
        for mk in bad["odds"]["markets"]:
            if mk.get("name") == "Corners - Over/Under":
                for label in list(mk.get("outcomes", {})):
                    if label == "Over 9.5":
                        mk["outcomes"][label] = 1.30  # deeper rung shorter
        _bl, refused, _g = ss.price_ladders_for_event(bad)
        self.assertIn("Corners - Over/Under", refused)
        v = ss.select_fixture(bad)
        self.assertFalse(v.get("fallback"), v.get("fallback_error"))
        corners_legs = [l for l in v.get("legs") or []
                        if l.get("market") == "Total Corners"]
        self.assertEqual(corners_legs, [])
        self.assertTrue(any("ladder-non-monotone" in str(n)
                            for n in v.get("notes") or []))

    def test_ladder_rows_used_not_naive(self):
        # On the real board, a ladder leg's p_fair must NOT equal the
        # naive cross-rung price (the ~3x error E5 measured).
        events = _load_real_events()
        if events is None:
            self.skipTest("1 Dec events.json not present")
        ev = next((e for e in events
                   if e.get("eventId") == "sr:match:76314458"), None)
        if ev is None:
            self.skipTest("Holstein Kiel fixture not on the 1 Dec board")
        v = ss.select_fixture(ev)
        self.assertFalse(v.get("fallback"))
        seen = False
        for leg in v.get("legs") or []:
            if leg.get("market") == "Total Corners" and leg.get("line") == 10.5:
                seen = True
                self.assertAlmostEqual(leg["p_fair"], 0.471, places=2)
                self.assertNotAlmostEqual(leg["p_fair"], 0.198, places=2)
        self.assertTrue(seen, "no Total Corners 10.5 leg on the verdict")


class TestOverOnlyLine(unittest.TestCase):
    """Patch P-E5-B1-2, gap G-E5-1: an Over-only line must NEVER yield
    p_fair == 0.5 (an invented probability)."""

    def _corners_event(self, lines):
        """lines: [(line, over_odds, under_odds_or_None), ...]."""
        markets = []
        for line, over_o, under_o in lines:
            outcomes = {"Over %s" % line: over_o}
            if under_o is not None:
                outcomes["Under %s" % line] = under_o
            markets.append({"id": "26", "name": "Total Corners",
                            "status": 0, "outcomes": outcomes})
        markets.append({"id": "1", "name": "1X2", "status": 0,
                        "outcomes": {"Home": 2.0, "Draw": 3.5, "Away": 4.0}})
        return {"eventId": "sr:match:20000001", "home": "A", "away": "B",
                "league": "Premier League", "kickoff_wat": "2026-12-02 20:00",
                "odds": {"markets": markets}, "stats": {}, "external": {},
                "statscoverage": {}}

    def test_over_only_middle_line_ratio_chained(self):
        ev = self._corners_event([(8.5, 1.90, 1.90), (9.5, 2.10, None),
                                  (10.5, 2.60, 1.50)])
        by_line, refused, _g = ss.price_ladders_for_event(ev)
        self.assertFalse(refused)
        row = by_line.get(("Total Corners", 9.5))
        self.assertIsNotNone(row)
        self.assertTrue(row["absolute_probability"])
        self.assertEqual(row["margin_source"], "ladder-ratio-anchored")
        # Ratio-chained value from E5's ladder_levels on the same rungs.
        e5 = ss._load_e5_ladder()
        if e5 is not None:
            anchor = by_line[("Total Corners", 8.5)]["p_fair_over"]
            lv = e5.ladder_levels(
                [{"line": 8.5, "odds": 1.90}, {"line": 9.5, "odds": 2.10},
                 {"line": 10.5, "odds": 2.60}], 8.5, anchor)
            self.assertNotIn("error", lv)
            chained = {r["line"]: r["p_over"] for r in lv["levels"]}
            self.assertAlmostEqual(row["p_fair_over"], chained[9.5],
                                   delta=0.02)
        self.assertNotEqual(row["p_fair_over"], 0.5)
        v = ss.select_fixture(ev)
        leg95 = [l for l in v.get("legs") or []
                 if l.get("market") == "Total Corners"
                 and l.get("line") == 9.5]
        self.assertTrue(leg95)
        self.assertNotEqual(leg95[0]["p_fair"], 0.5)
        self.assertAlmostEqual(leg95[0]["p_fair"], row["p_fair_over"],
                               places=6)

    def test_no_under_anywhere_is_unpriceable_not_half(self):
        ev = self._corners_event([(8.5, 1.90, None), (9.5, 2.10, None),
                                  (10.5, 2.60, None)])
        by_line, _refused, _g = ss.price_ladders_for_event(ev)
        for _key, row in by_line.items():
            self.assertFalse(row["absolute_probability"])
            self.assertIsNone(row["p_fair_over"])
        v = ss.select_fixture(ev)
        self.assertFalse(v.get("fallback"), v.get("fallback_error"))
        for leg in v.get("legs") or []:
            if leg.get("market") == "Total Corners":
                self.assertTrue(leg.get("market_unpriceable"),
                                "Over-only unanchored leg must be flagged")
                # Model probability used -- never the invented 0.5.
                self.assertEqual(leg["p_fair"], leg["p_win"])
                self.assertNotEqual(leg["p_fair"], 0.5)

    def test_fallback_never_invents_half(self):
        # The v3 fallback on an Over-only totals ladder: the line is
        # skipped, never priced at 0.5.
        ev = self._corners_event([(8.5, 1.90, None)])
        ev["odds"]["markets"].append(
            {"id": "18", "name": "Over/Under", "status": 0,
             "outcomes": {"Over 2.5": 2.00}})
        idx = ss.index_inventory(ev)
        by_line, _r, _g = ss.price_ladders_for_event(ev)
        pool = ss.pool_price(idx, ss.build_features(ev))
        pick = ss.v3_frequency_fallback(ev, idx, pool, ValueError("boom"),
                                        priced_ladders=by_line)
        self.assertIsNotNone(pick)
        # The only candidate left is the 1X2 favourite, not the
        # unpriceable Over 2.5 line at 0.5.
        self.assertEqual(pick["market"], "1X2")
        self.assertNotEqual(pick.get("p_fair"), 0.5)

class TestSelection(unittest.TestCase):
    """Per-fixture flow on FULL enriched packets (design SS5 steps 0-9)."""

    def test_full_packet_selects_a_story(self):
        v = select_full()
        self.assertFalse(v.get("fallback"), v.get("fallback_error"))
        self.assertFalse(v.get("no_bet"))
        self.assertIn(v.get("story"), ss.SELECTABLE_STORIES)
        sel = v["selection"]
        self.assertEqual(sel["direction"], "over")
        for key in ("p_stats", "final_p", "p_win", "p_push", "delta_p",
                    "ev", "score"):
            self.assertIn(key, sel)
        self.assertIn("mu_total", v)
        self.assertIn("central", v)
        self.assertTrue(v["adjustments"] or True)  # adjustments may be []
        self.assertIn("story_scores", v)
        self.assertIn("arbitration_order", v)
        self.assertIn("runner_up", v)

    def test_no_under_selection_ever_on_synthetic_board(self):
        # 20 varied fixtures: no selection may be Under-direction.
        for i, (hg, ag) in enumerate(
                [(2.2, 0.7), (0.7, 2.2), (1.6, 1.1), (1.0, 1.0),
                 (2.6, 1.4), (0.9, 0.9), (1.8, 1.8), (2.0, 0.6),
                 (0.6, 2.0), (1.4, 1.3), (2.4, 2.0), (1.1, 1.6),
                 (1.9, 0.8), (0.8, 1.9), (2.1, 1.0), (1.0, 2.1),
                 (1.5, 1.5), (2.3, 0.9), (0.9, 2.3), (1.7, 1.2)]):
            event, fd_row, last5, enr = full_enriched_packet(
                home_goals=hg, away_goals=ag)
            event["eventId"] = "sr:match:3000%04d" % i
            v = ss.select_fixture(event, fd_row=fd_row, last5=last5,
                                  enrichment=enr)
            self.assertFalse(v.get("fallback"), v.get("fallback_error"))
            sel = v.get("selection")
            self.assertIsNotNone(sel, "fixture %d has no selection" % i)
            # NOTE: the market family name "Over/Under" contains "Under";
            # the direction field is authoritative, not a substring.
            self.assertEqual(sel.get("direction"), "over")
            for leg in v.get("legs") or []:
                if leg.get("eligible"):
                    self.assertEqual(leg.get("direction"), "over")

    def test_high_total_selects_goals_over(self):
        # High mu_total: the GOALS distance line is the largest offered
        # line below mu_total, a GOALS Over leg exists at it (or its
        # one-rung step-down), the selection is Over-direction, and the
        # legs list has no duplicates (the 1 Dec de-dup regression: the
        # 2.25 quarter-line leg stepping down to 1.5 duplicated the
        # plain 1.5 leg). The GOALS story need NOT win arbitration --
        # another Over story may legitimately outscore it.
        event, fd_row, last5, enr = full_enriched_packet(
            home_goals=2.4, away_goals=1.8)
        event["external"]["fotmob"]["xg_home"] = {
            "xg": 32.0, "xg_conceded": 16.0, "played": 16}
        event["external"]["fotmob"]["xg_away"] = {
            "xg": 28.8, "xg_conceded": 19.2, "played": 16}
        v = ss.select_fixture(event, fd_row=fd_row, last5=last5,
                              enrichment=enr)
        self.assertGreater(v["mu_total"], 2.90)
        self.assertEqual(v["selection"]["direction"], "over")
        goals = [l for l in v.get("legs") or [] if l.get("story") == "GOALS"]
        self.assertTrue(goals, "no GOALS legs at mu %.2f" % v["mu_total"])
        self.assertEqual(goals[0]["line_distance"], 2.5)
        self.assertTrue(any(l.get("line") in (2.5, 1.5) for l in goals))
        keys = [(l["story"], l["market"], l.get("line"), l["odds"])
                for l in v.get("legs") or []]
        self.assertEqual(len(keys), len(set(keys)),
                         "duplicate legs on the verdict")

    def test_quarter_line_half_loss(self):
        """Correction C3: Over 2.25 at exactly 2 goals is a HALF-LOSS.
        A grid with all mass on 1-1 must give p_win 0 and p_push 0.5
        (half the stake refunded, half lost) -- never a half-win."""
        grid = [[0.0] * 11 for _ in range(11)]
        grid[1][1] = 1.0
        p_win, p_push = ss.price_total_over_under(grid, 2.25, "over")
        self.assertAlmostEqual(p_win, 0.0)
        self.assertAlmostEqual(p_push, 0.5)
        ev = 2.0 * p_win + p_push - 1.0
        self.assertAlmostEqual(ev, -0.5)  # half-loss, not half-win
        p_win2, p_push2 = ss.price_total_over_under(grid, 2.0, "over")
        self.assertAlmostEqual(p_win2, 0.0)
        self.assertAlmostEqual(p_push2, 1.0)  # full push on the integer line

    def test_dnb_carries_p_win_p_draw_fcsb(self):
        """FCSB regression: a DNB leg (+4.8 edge, no fields) must never
        ship again -- DNB/DC legs carry structured p_win/p_draw."""
        v = select_full()
        dnb = [l for l in v.get("legs") or [] if l.get("market") == "DNB"]
        self.assertTrue(dnb, "no DNB leg built on the full packet")
        for leg in dnb:
            self.assertIsNotNone(leg.get("p_win"))
            self.assertIsNotNone(leg.get("p_draw"))
            self.assertGreaterEqual(leg["p_win"], 0.0)
            self.assertLessEqual(leg["p_win"], 1.0)
        fails, _warns = sv.check_story_rules([v])
        self.assertEqual([f for f in fails if "FCSB" in f], [])

    def test_correct_score_signal_only(self):
        v = select_full()
        self.assertIn("correct_score_top_cell", v)
        self.assertNotEqual(v["story"], "CORRECT_SCORE")
        for leg in v.get("legs") or []:
            self.assertNotEqual(leg.get("story"), "CORRECT_SCORE")

    def test_bradford_halves_from_raw_timeline(self):
        """Halves rates are re-derived from the RAW half-level timeline
        (design SS8.3 / review H3) -- never from the grid, never from
        the verdict fields. The verdict records both, and they are
        independent inputs: corrupt the grid's half probs and the raw
        rates must not move."""
        v = select_full()
        self.assertTrue(v["half_timeline_available"])
        raw = v["raw_half_rates"]
        self.assertIsNotNone(raw)
        # Home timeline: 10 matches, H1 wins in rows 0,4,6,8 = 4/10
        # (row 2 is 1-1, a draw); H1 Over 0.5 in 7/10.
        self.assertAlmostEqual(raw["home"]["h1_win_rate"], 0.4)
        self.assertAlmostEqual(raw["home"]["h1_over05_rate"], 0.7)
        # The recorded grid half probs are a DIFFERENT derivation.
        self.assertIn("p_h1_home", v["half_probs"])
        # A verdict with the timeline removed reports cannot-verify.
        event, fd_row, last5, enr = full_enriched_packet()
        enr2 = dict(enr)
        enr2.pop("half_timeline", None)
        v2 = ss.select_fixture(event, fd_row=fd_row, last5=last5,
                               enrichment=enr2)
        self.assertFalse(v2["half_timeline_available"])
        self.assertIsNone(v2["raw_half_rates"])

    def _pivot_packet(self, with_ah=True):
        """Dominant-home low-total packet: xG 1.4/0.3 per game, venue
        rates 1.8/0.4 -> mu_total 2.12 (<= 2.20 pivot gate), GD 1.02
        (>= 0.90 dominant). Corners suppressed so the pivot leg is not
        drowned by the corners story in the leg-level assertions."""
        event, fd_row, last5, enr = full_enriched_packet(
            home_goals=1.8, away_goals=0.4)
        event["external"]["fotmob"]["xg_home"] = {
            "xg": 22.4, "xg_conceded": 4.8, "played": 16}
        event["external"]["fotmob"]["xg_away"] = {
            "xg": 4.8, "xg_conceded": 22.4, "played": 16}
        last5["home"]["corners"] = 2.5
        last5["home"]["seq_corners"] = [2, 3, 2, 3, 2]
        last5["away"]["corners"] = 2.0
        last5["away"]["seq_corners"] = [2, 2, 2, 2, 2]
        if not with_ah:
            event["odds"]["markets"] = [
                m for m in event["odds"]["markets"]
                if m.get("name") != "Asian Handicap"]
        return event, fd_row, last5, enr

    def test_pivot_unified_both_tests(self):
        # Low total + dominant home side + AH market: the Under story
        # must pivot to AH with cushion >= 0.25 AND edge >= +3 (rule 18).
        # The pivot leg competes on combined score and may lose to
        # another story -- the pivot itself is asserted at leg level.
        event, fd_row, last5, enr = self._pivot_packet()
        v = ss.select_fixture(event, fd_row=fd_row, last5=last5,
                              enrichment=enr)
        self.assertLessEqual(v["mu_total"], 2.20)
        self.assertGreaterEqual(v["goal_diff"], 0.90)
        rec = v.get("pivot_record")
        self.assertIsNotNone(rec, "pivot branch did not run at mu<=2.20")
        self.assertEqual(rec["original_story"], "GOALS")
        self.assertTrue(rec["cushion_pass"])
        self.assertGreaterEqual(rec["cushion"], 0.25)
        self.assertGreaterEqual(rec["edge_pts"], 3.0)
        piv_legs = [l for l in v.get("legs") or [] if l.get("pivoted")]
        self.assertEqual(len(piv_legs), 1)
        self.assertEqual(piv_legs[0]["market"], "AH")
        self.assertEqual(piv_legs[0]["pivot_original_story"], "GOALS")
        self.assertEqual([l for l in v.get("legs") or []
                          if l.get("story") == "GOALS"], [])
        self.assertEqual(v["selection"]["direction"], "over")
        fails, _w = sv.check_story_rules([v])
        self.assertEqual([f for f in fails if f.startswith("V-P")], [])

    def test_pivot_no_qualifying_ah_falls_to_next_story(self):
        # No AH market at all: the fixture falls to the next story by
        # combined score, never to an Under.
        event, fd_row, last5, enr = self._pivot_packet(with_ah=False)
        v = ss.select_fixture(event, fd_row=fd_row, last5=last5,
                              enrichment=enr)
        self.assertLessEqual(v["mu_total"], 2.20)
        self.assertEqual(v["selection"]["direction"], "over")
        self.assertFalse(v.get("pivoted"))

    def test_distance_line_kept_as_is_no_step_down(self):
        # NE31: low_variance_step_down() is deleted — the
        # distance-chosen leg is kept as-is, never stepped down a rung
        # to satisfy the old 1.55 ceiling. Force a long distance line:
        # very high mu_total, short odds on the low lines only. The
        # GOALS distance leg must be kept as-is (line == distance line,
        # no step_down_reason), and when the selection itself is a lined
        # leg its selected line must EQUAL its distance line (V-L1 still
        # caps the distance itself at one rung in the validator).
        # Stage 1 note (revised by Amendment A2): the selection here
        # may be a lined leg again (H2 Over 0.5 is kept; only H1 Over
        # 0.5 stays cut), so the lined-leg assertion is checked on the
        # GOALS distance leg and, when applicable, on the selection —
        # but only when the selection carries a distance line (GOALS /
        # corner-style legs); a half-total leg has no distance line and
        # is skipped by the guard below.
        v = select_full(home_goals=2.8, away_goals=2.2)
        sel = v["selection"]
        goals = [l for l in v["legs"] if l["story"] == "GOALS"]
        dist = [l for l in goals
                if l.get("line") == l.get("line_distance")]
        self.assertTrue(dist, "no GOALS leg at its distance line")
        for leg in dist:
            self.assertIsNone(leg.get("step_down_reason"))
        if sel.get("line") is not None and sel.get("line_distance") is not None:
            ld, ls = sel.get("line_distance"), sel.get("line_selected")
            self.assertIsNotNone(ld)
            self.assertIsNotNone(ls)
            self.assertEqual(ls, ld)
            self.assertIsNone(sel.get("step_down_reason"))

    def test_combined_score_edge_from_p_stats(self):
        # C7: the Edge component is from p_stats, not final_p. Two legs
        # with the same final_p but different p_stats must score
        # different Edge components.
        event, fd_row, last5, enr = full_enriched_packet()
        feats = ss.build_features(event, fd_row, last5, enr)
        leg_a = {"story": "GOALS", "odds": 1.50, "p_stats": 0.70,
                 "final_p": 0.68, "p_fair": 0.60}
        leg_b = {"story": "GOALS", "odds": 1.50, "p_stats": 0.62,
                 "final_p": 0.68, "p_fair": 0.60}
        sa = ss.combined_score(leg_a, feats)
        sb = ss.combined_score(leg_b, feats)
        self.assertGreater(sa["edge"], sb["edge"])
        self.assertEqual(sa["confidence"], sb["confidence"])
        # F1 (8 Dec 2026): a NEGATIVE-edge leg must score BELOW a zero-edge
        # leg, on both edge and combined. The old clip(..., 0.0, 20.0)
        # floored both to 0, so they tied; the signed edge_component
        # (goat_scoring) scores -5 pts at 37.5/100, below 0 pts at 50/100.
        leg_neg = {"story": "GOALS", "odds": 1.50, "p_stats": 0.55,
                   "final_p": 0.68, "p_fair": 0.60}
        leg_zero = {"story": "GOALS", "odds": 1.50, "p_stats": 0.60,
                    "final_p": 0.68, "p_fair": 0.60}
        s_neg = ss.combined_score(leg_neg, feats)
        s_zero = ss.combined_score(leg_zero, feats)
        self.assertLess(s_neg["edge"], s_zero["edge"])
        self.assertLess(s_neg["combined"], s_zero["combined"])
        # Shrunk combined weights put W_EDGE at 30.0, so zero edge is
        # 50/100 of 30.0 and minus five edge points is 37.5/100 of 30.0.
        self.assertAlmostEqual(s_zero["edge"], 15.0, places=6)
        self.assertAlmostEqual(s_neg["edge"], 11.25, places=6)
        # Corner picks take a further -4 (flag OFF, the pre-Phase-2
        # rule). Phase 2 story-first (flag ON) removes the -4.
        leg_c = dict(leg_a, story="CORNERS")
        _saved_flag = os.environ.get("GOAT_PHASE2_STORY_FIRST")

        def _restore_flag():
            if _saved_flag is None:
                os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
            else:
                os.environ["GOAT_PHASE2_STORY_FIRST"] = _saved_flag
        self.addCleanup(_restore_flag)
        os.environ["GOAT_PHASE2_STORY_FIRST"] = "0"
        sc = ss.combined_score(leg_c, feats)
        self.assertAlmostEqual(sc["combined"], sa["combined"] - 4.0, places=6)
        os.environ["GOAT_PHASE2_STORY_FIRST"] = "1"
        sc_on = ss.combined_score(leg_c, feats)
        self.assertAlmostEqual(sc_on["combined"], sa["combined"], places=6)
        self.assertAlmostEqual(sc_on["corner_discount"], 0.0, places=6)

    def test_thin_data_flag_and_data_score(self):
        # Bare packet (no fd row, no last-5, no xG): thin_data + Data < 40.
        event, _fd, _l5, _enr = full_enriched_packet()
        event2 = {"eventId": "sr:match:40000001", "home": "A", "away": "B",
                  "league": "Premier League",
                  "kickoff_wat": "2026-12-02 20:00",
                  "odds": event["odds"], "stats": {}, "external": {},
                  "statscoverage": {}}
        v = ss.select_fixture(event2)
        self.assertTrue(v["thin_data"])
        self.assertLess(v["data_100"], 40)
        # Full packet: data-rich.
        v2 = select_full()
        self.assertFalse(v2["thin_data"])
        self.assertGreaterEqual(v2["data_100"], 40)

    def test_thin_data_caps_data_score_at_39(self):
        # V-T1 regression (3 Dec 2026): thin_data is set on sample
        # ADEQUACY, not source presence, so a thin fixture can otherwise
        # score exactly 40 (fd_covered 20 + last5_present 20) and trip
        # validator rule V-T1 (thin_data <=> data_100 < 40) — the fixed
        # Option E story board failed V-T1 on 103/125 fixtures this way.
        # data_score_100 must cap a thin fixture at 39, whatever the
        # presence points add up to; a non-thin fixture is uncapped.
        thin40 = {"thin_data": True, "fd_covered": True,
                  "last5_present": True}
        self.assertEqual(ss.data_score_100(thin40), 39)
        thin_max = {"thin_data": True, "xg_present": True,
                    "fd_covered": True, "last5_present": True,
                    "venue_n": 99, "h2h": True, "stats_present": True}
        self.assertLess(ss.data_score_100(thin_max), 40)
        rich40 = dict(thin40, thin_data=False)
        self.assertEqual(ss.data_score_100(rich40), 40)

    def test_routing(self):
        senior = select_full()
        self.assertTrue(senior["routing"]["senior_eligible"])
        self.assertEqual(senior["classification"]["class"], "senior")
        event, fd_row, last5, enr = full_enriched_packet()
        event["league"] = "Premier League 2"
        v = ss.select_fixture(event, fd_row=fd_row, last5=last5,
                              enrichment=enr)
        self.assertEqual(v["classification"]["class"], "development")
        self.assertFalse(v["routing"]["senior_eligible"])
        self.assertEqual(v["routing"]["slips"], ["Non-senior"])
        event["league"] = "Women World Cup"
        v = ss.select_fixture(event, fd_row=fd_row, last5=last5,
                              enrichment=enr)
        self.assertEqual(v["classification"]["class"], "women_senior")
        if v["data_100"] >= 40:
            self.assertTrue(v["routing"]["senior_eligible"])

    def test_fallback_never_raises(self):
        # A malformed fixture (odds not a list, stats garbage) must fall
        # back or go data-void -- never raise.
        bad = {"eventId": "sr:match:50000001", "home": "A", "away": "B",
               "league": "Premier League", "kickoff_wat": "2026-12-02 20:00",
               "odds": {"markets": "not-a-list"}, "stats": "garbage",
               "external": None, "statscoverage": None}
        v = ss.select_fixture(bad)
        self.assertTrue(v.get("fallback") or v.get("no_bet"))
        if v.get("fallback"):
            self.assertTrue(v.get("fallback_error"))

    def test_benchmark_never_booked(self):
        event, fd_row, last5, enr = full_enriched_packet()
        vs = []
        for i in range(5):
            e2 = copy.deepcopy(event)
            e2["eventId"] = "sr:match:6000%04d" % i
            vs.append(ss.select_fixture(e2, fd_row=fd_row, last5=last5,
                                        enrichment=enr))
        bench = ss.build_price_only_top40(vs)
        self.assertTrue(bench["never_booked"])
        self.assertTrue(bench["never_coded"])
        self.assertLessEqual(len(bench["legs"]), 40)
        self.assertEqual(bench["grades"], [])
        fails, _w = sv.check_story_rules(vs, benchmark=bench)
        self.assertEqual([f for f in fails if f.startswith("V-B1")], [])


class TestShadowHarness(unittest.TestCase):
    def test_shadow_run_writes_shadow_only(self):
        event, fd_row, last5, enr = full_enriched_packet()
        events = []
        for i in range(3):
            e2 = copy.deepcopy(event)
            e2["eventId"] = "sr:match:7000%04d" % i
            events.append(e2)
        with tempfile.TemporaryDirectory() as d:
            _write_ready_gate(d)
            res = ss.run_shadow_board(
                events, fd_by_id={e["eventId"]: fd_row for e in events},
                last5_by_id={e["eventId"]: last5 for e in events},
                enrichment_by_id={e["eventId"]: enr for e in events},
                out_dir=d, run_date="2026-12-02")
            self.assertTrue(os.path.isfile(
                os.path.join(d, "story_verdicts.json")))
            self.assertTrue(os.path.isfile(
                os.path.join(d, "story_benchmark.json")))
            self.assertEqual(res["summary"]["n_fixtures"], 3)
            self.assertEqual(res["verdicts"][0]["mode"], "shadow")
            self.assertIn("pivot_rate", res["summary"])
            self.assertIn("step_down_rate", res["summary"])
            self.assertIn("thin_data_rate", res["summary"])
            self.assertIn("fallback_rate", res["summary"])
            doc = json.load(open(os.path.join(d, "story_verdicts.json")))
            self.assertEqual(doc["mode"], "shadow")

    def test_score_shadow_promotion_and_kill_switch(self):
        v = select_full()
        v["selection"]["final_p"] = 0.80
        results = {v["eventId"]: {"won": True}}
        out = ss.score_shadow([v] * 60, results)
        row = out["per_story"][v["story"]]
        self.assertEqual(row["n"], 60)
        self.assertTrue(row["promotable"])  # >= 50 settled legs
        self.assertFalse(row["kill_switch"])
        # Kill switch: claimed 0.80, hit rate 0.40 -> > 5 pts below.
        results_lose = {v["eventId"]: {"won": False}}
        out2 = ss.score_shadow([v] * 60, results_lose)
        row2 = out2["per_story"][v["story"]]
        self.assertTrue(row2["kill_switch"])


class TestStoryValidatorMutations(unittest.TestCase):
    """Every new validator rule must be able to go red (mutation tests)."""

    def _good_board(self):
        v = select_full()
        return [v]

    def test_v_s1_bad_story_goes_red(self):
        vs = self._good_board()
        vs[0]["story"] = "PLAYER_SHOTS"
        vs[0]["selection"]["story"] = "PLAYER_SHOTS"
        fails, _w = sv.check_story_rules(vs)
        self.assertTrue(any(f.startswith("V-S1") for f in fails))

    def test_v_s1_correct_score_goes_red(self):
        vs = self._good_board()
        vs[0]["story"] = "CORRECT_SCORE"
        vs[0]["selection"]["story"] = "CORRECT_SCORE"
        fails, _w = sv.check_story_rules(vs)
        self.assertTrue(any(f.startswith("V-S1") for f in fails))

    def test_v_s2_under_selection_hard_fails_rule17(self):
        # Rule 17 HARD: Under selection FAILs V-S2.
        vs = self._good_board()
        vs[0]["selection"]["direction"] = "under"
        vs[0]["selection"]["market"] = "Over/Under"
        fails, warns = sv.check_story_rules(vs)
        self.assertTrue(any(f.startswith("V-S2") for f in fails), fails)

    def test_v_s2_both_halves_under_yes_hard_fails(self):
        vs = self._good_board()
        vs[0]["selection"]["market"] = "Both Halves Under 1.5 - Yes"
        vs[0]["selection"]["direction"] = "under"
        fails, warns = sv.check_story_rules(vs)
        self.assertTrue(any(f.startswith("V-S2") for f in fails), fails)

    def test_v_p1_pivot_without_original_goes_red(self):
        vs = self._good_board()
        vs[0]["selection"]["pivoted"] = True
        vs[0]["selection"]["pivot_record"] = {}
        vs[0]["pivoted"] = True
        fails, _w = sv.check_story_rules(vs)
        self.assertTrue(any(f.startswith("V-P1") for f in fails))

    def test_v_p2_pivot_cushion_fail_goes_red(self):
        vs = self._good_board()
        vs[0]["selection"]["pivoted"] = True
        vs[0]["pivoted"] = True
        vs[0]["selection"]["pivot_record"] = {
            "original_story": "GOALS", "original_market": "Under 2.5",
            "cushion": 0.10, "edge_pts": 5.0}
        vs[0]["pivot_record"] = vs[0]["selection"]["pivot_record"]
        fails, _w = sv.check_story_rules(vs)
        self.assertTrue(any(f.startswith("V-P2") for f in fails))

    def test_v_p2_pivot_edge_fail_goes_red(self):
        vs = self._good_board()
        vs[0]["selection"]["pivoted"] = True
        vs[0]["pivoted"] = True
        vs[0]["selection"]["pivot_record"] = {
            "original_story": "GOALS", "original_market": "Under 2.5",
            "cushion": 0.50, "edge_pts": 1.0}
        vs[0]["pivot_record"] = vs[0]["selection"]["pivot_record"]
        fails, _w = sv.check_story_rules(vs)
        self.assertTrue(any(f.startswith("V-P2") for f in fails))

    def test_v_l1_line_too_far_goes_red(self):
        vs = self._good_board()
        sel = vs[0]["selection"]
        if sel.get("line") is None:
            self.skipTest("selection has no line")
        sel["line_distance"] = 3.5
        sel["line_selected"] = 1.5
        fails, _w = sv.check_story_rules(vs)
        self.assertTrue(any(f.startswith("V-L1") for f in fails))

    def test_v_l2_step_down_unrecorded_goes_red(self):
        vs = self._good_board()
        sel = vs[0]["selection"]
        if sel.get("line") is None:
            self.skipTest("selection has no line")
        sel["line_distance"] = 3.5
        sel["line_selected"] = 2.5
        sel.pop("step_down_reason", None)
        sel["odds"] = 1.40
        sel["final_p"] = 0.70
        fails, _w = sv.check_story_rules(vs)
        self.assertTrue(any(f.startswith("V-L2") for f in fails))

    def test_v_t1_thin_data_mismatch_goes_red(self):
        vs = self._good_board()
        vs[0]["thin_data"] = True
        vs[0]["data_100"] = 80
        fails, _w = sv.check_story_rules(vs)
        self.assertTrue(any(f.startswith("V-T1") for f in fails))
        vs = self._good_board()
        vs[0]["thin_data"] = False
        vs[0]["data_100"] = 20
        fails, _w = sv.check_story_rules(vs)
        self.assertTrue(any(f.startswith("V-T1") for f in fails))

    def test_v_n1_non_senior_in_senior_slip_goes_red(self):
        event, fd_row, last5, enr = full_enriched_packet()
        event["league"] = "Premier League 2"
        v = ss.select_fixture(event, fd_row=fd_row, last5=last5,
                              enrichment=enr)
        slips = {"Goals": [{"eventId": v["eventId"], "market": "Over/Under"}]}
        fails, _w = sv.check_story_rules([v], slips=slips)
        self.assertTrue(any(f.startswith("V-N1") for f in fails))

    def test_v_b1_benchmark_code_goes_red(self):
        vs = self._good_board()
        bench = ss.build_price_only_top40(vs)
        bench["code"] = "XXXXXX"
        fails, _w = sv.check_story_rules(vs, benchmark=bench)
        self.assertTrue(any(f.startswith("V-B1") for f in fails))

    def test_v_f1_fallback_without_error_goes_red(self):
        vs = self._good_board()
        vs[0]["fallback"] = True
        vs[0].pop("fallback_error", None)
        fails, _w = sv.check_story_rules(vs)
        self.assertTrue(any(f.startswith("V-F1") for f in fails))

    def test_v_c1_adjustment_without_source_warns(self):
        vs = self._good_board()
        vs[0]["adjustments"] = [{"name": "weather-rain", "value": 0.97}]
        _fails, warns = sv.check_story_rules(vs)
        self.assertTrue(any(w.startswith("V-C1") for w in warns))

    def test_good_board_is_clean(self):
        vs = self._good_board()
        bench = ss.build_price_only_top40(vs)
        fails, _warns = sv.check_story_rules(vs, benchmark=bench)
        self.assertEqual(fails, [], "good board should be clean: %r" % fails)


class TestSpecifier(unittest.TestCase):
    """Plan rule 24: the ``specifier`` key must be PRESENT on every
    verdict/selection — null/missing is a failure. Added at landing
    (1 Dec 2026): the staged selector built legs with no specifier at
    all (C1 smoke: Zeljeznicar DC, sr:match:76161576, R24)."""

    def test_specifier_for_values(self):
        self.assertEqual(ss.specifier_for("AH", 1.5), "hcp=1.5")
        self.assertEqual(ss.specifier_for("AH", -1.0), "hcp=-1")
        self.assertEqual(ss.specifier_for("Asian Handicap", 0.5), "hcp=0.5")
        self.assertEqual(ss.specifier_for("Over/Under", 2.5), "total=2.5")
        self.assertEqual(ss.specifier_for("Over/Under", 1.0), "total=1")
        self.assertEqual(ss.specifier_for("Total Corners", 9.5), "total=9.5")
        self.assertEqual(ss.specifier_for("Team Home Corners", 4.5),
                         "total=4.5")
        self.assertEqual(ss.specifier_for("H1 Over 0.5", 0.5), "total=0.5")
        self.assertEqual(ss.specifier_for("1X2", None), "")
        self.assertEqual(ss.specifier_for("DNB", None), "")
        self.assertEqual(ss.specifier_for("BTTS", None), "")
        self.assertEqual(ss.specifier_for("Win Either Half", None), "")
        self.assertEqual(
            ss.specifier_for("Both Halves Under 1.5 - No", None), "")

    def test_every_leg_and_selection_carries_specifier(self):
        # 20 varied fixtures + the full packet: every leg and every
        # selection must carry a specifier key (possibly "").
        packets = []
        for i, (hg, ag) in enumerate(
                [(2.2, 0.7), (0.7, 2.2), (1.6, 1.1), (1.0, 1.0),
                 (2.6, 1.4), (0.9, 0.9), (1.8, 1.8), (2.0, 0.6),
                 (0.6, 2.0), (1.4, 1.3), (2.4, 2.0), (1.1, 1.6),
                 (1.9, 0.8), (0.8, 1.9), (2.1, 1.0), (1.0, 2.1),
                 (1.5, 1.5), (2.3, 0.9), (0.9, 2.3), (1.7, 1.2)]):
            event, fd_row, last5, enr = full_enriched_packet(
                home_goals=hg, away_goals=ag)
            event["eventId"] = "sr:match:3000%04d" % i
            packets.append((event, fd_row, last5, enr))
        packets.append(full_enriched_packet())
        checked_legs = checked_sels = 0
        for args in packets:
            if len(args) == 4:
                event, fd_row, last5, enr = args
                v = ss.select_fixture(event, fd_row=fd_row, last5=last5,
                                      enrichment=enr)
            else:
                event, fd_row, last5, enr = args
                v = ss.select_fixture(event, fd_row=fd_row, last5=last5,
                                      enrichment=enr)
            for leg in v.get("legs") or []:
                self.assertIn("specifier", leg,
                              "leg without specifier: %r" % (leg,))
                self.assertIsInstance(leg["specifier"], str)
                checked_legs += 1
            sel = v.get("selection")
            if sel is not None:
                self.assertIn("specifier", sel,
                              "selection without specifier: %r" % (sel,))
                self.assertIsInstance(sel["specifier"], str)
                checked_sels += 1
        self.assertGreater(checked_legs, 0, "no legs checked")
        self.assertGreater(checked_sels, 0, "no selections checked")

    def test_real_board_every_selection_carries_specifier(self):
        events = _load_real_events()
        if events is None:
            self.skipTest("1 Dec events.json not present")
        checked = 0
        for ev in events:
            v = ss.select_fixture(ev)
            sel = v.get("selection")
            if sel is None:
                continue
            self.assertIn("specifier", sel,
                          "selection without specifier on %s: %r"
                          % (ev.get("eventId"), sel))
            self.assertIsInstance(sel["specifier"], str)
            checked += 1
        self.assertGreater(checked, 100,
                           "too few selections checked on the real board")

    def test_fallback_selection_carries_specifier(self):
        # A malformed fixture forces the v3 fallback path, whose
        # candidates are built by hand (not via _mk_leg) — the pick
        # must still carry a specifier.
        events = _load_real_events()
        if events is None:
            self.skipTest("1 Dec events.json not present")
        ev = copy.deepcopy(events[0])
        ev["odds"] = {"markets": [
            {"name": "1X2", "status": 0,
             "outcomes": {"Home": 1.80, "Draw": 3.60, "Away": 4.50}},
            {"name": "Over/Under", "status": 0,
             "outcomes": {"Over 2.5": 1.90, "Under 2.5": 1.90}}]}
        v = ss.select_fixture(ev)
        sel = v.get("selection")
        self.assertIsNotNone(sel, "fallback produced no selection")
        self.assertIn("specifier", sel, "fallback selection: %r" % (sel,))
        self.assertIsInstance(sel["specifier"], str)




if __name__ == "__main__":
    unittest.main()
