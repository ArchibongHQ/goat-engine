#!/usr/bin/env python3
"""Tests for verify_football_data_uses.py (E1) — run from the E1 staging dir:

    python3 tests/test_verify_football_data_uses.py
    python3 -m unittest discover -s tests -v

Includes MUTATION tests: each test corrupts one artifact and asserts the
verifier goes red on exactly that use (a gate that has never been seen
going red is not a gate).
"""

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from ci_skip import require_fixture_or_skip

HERE = os.path.dirname(os.path.abspath(__file__))
STAGING = os.path.dirname(HERE)
# Live layout: the script lives beside acquire.py in the run folder, not in
# files/. Resolve from candidates in order (1 Dec run folder first).
_CANDIDATES = [
    os.path.expanduser("~/workspace/daily-runs/2026-12-01"),
    STAGING,
    os.path.expanduser("~/workspace/daily-runs/2026-12-01/builds/holistic/E1"),
]
require_fixture_or_skip("runs_2026_12_01")

def _find_script(name):
    for _d in _CANDIDATES:
        _p = os.path.join(_d, name)
        if os.path.exists(_p):
            return _p
    return os.path.join(STAGING, name)

VERIFIER = _find_script("verify_football_data_uses.py")
RUN_DATE = "2026-12-01"


def _base_rates(**over):
    br = {
        "matches": 191, "home_win_pct": 0.40, "draw_pct": 0.30,
        "away_win_pct": 0.30, "over_1_5_pct": 0.79, "over_2_5_pct": 0.53,
        "under_2_5_pct": 0.47, "btts_pct": 0.57,
        "both_halves_under_1_5_pct": 0.37,
        "both_halves_under_1_5_no_pct": 0.63,
        "avg_goals_per_match": 2.80, "avg_corners_per_match": 11.0,
        "avg_cards_per_match": 3.9, "avg_shots_per_match": 27.0,
        "avg_shots_on_target_per_match": 8.6,
        "avg_fouls_per_match": 24.0, "avg_home_xg": 1.48,
        "avg_away_xg": 1.33, "xg_populated": 191, "referee_populated": 191,
    }
    br.update(over)
    return br


def _covered_block(event_id, **over):
    block = {
        "source": "football-data.co.uk", "covered": True,
        "division": "E2", "division_label": "England League One",
        "stale": False, "data_through": "2026-11-28",
        "base_rates": _base_rates(),
        "measured_both_halves": {
            "league_under_1_5_pct": 0.37,
            "league_under_1_5_no_pct": 0.63,
            "matches_basis": 191,
            "measured_from": "half-time goals (HTHG/HTAG) in this division",
            "home_team": {"under_1_5_pct": 0.33, "under_1_5_no_pct": 0.67,
                          "matches": 15},
            "away_team": {"under_1_5_pct": 0.40, "under_1_5_no_pct": 0.60,
                          "matches": 14}},
        "shrinkage_targets": {
            "league_avg_goals_per_match": 2.80,
            "league_avg_corners_per_match": 11.0,
            "league_avg_cards_per_match": 3.9,
            "league_avg_shots_per_match": 27.0,
            "league_avg_shots_on_target_per_match": 8.6,
            "league_avg_fouls_per_match": 24.0,
            "league_over_2_5_pct": 0.53, "league_btts_pct": 0.57,
            "league_both_halves_under_1_5_pct": 0.37,
            "note": "x", "raw_block_values": {}},
        "xg": {
            "home_season_xg_for": 1.38, "home_season_xg_against": 1.74,
            "away_season_xg_for": 1.38, "away_season_xg_against": 1.73,
            "league_avg_home_xg": 1.48, "league_avg_away_xg": 1.33,
            "xg_populated": 191, "fotmob_xg_already_present": False,
            "note": "football-data xG fills the gap where FotMob has none"},
        "teams": {"home": {"football_data_name": "Alpha"},
                  "away": {"football_data_name": "Beta"}},
        "closing_consensus": {
            "available": True, "matches_with_avg_odds": 191,
            "mean_avg_1x2_overround": 1.07,
            "note": "Avg/Max/Betfair Exchange closing odds; "
                    "no Pinnacle in 2026/27 files"},
        "referee": {"division_carries_referee": True,
                    "referees_tracked_5_plus_games": 5, "note": "x"},
    }
    block.update(over)
    return block


def _uncovered_block():
    return {"source": "football-data.co.uk", "covered": False,
            "division": None, "reason": "cup fixture — never covered",
            "note": "Football-data covers 21 European league divisions only"}


class RunDirBuilder:
    """Builds a minimal valid run folder in a temp dir."""

    def __init__(self, td):
        self.td = td
        self.run_dir = os.path.join(td, RUN_DATE)
        os.makedirs(self.run_dir)
        self.fd_dir = os.path.join(self.run_dir, "football_data")
        os.makedirs(self.fd_dir)
        self.events = [
            {"eventId": "sr:match:1", "home": "Alpha", "away": "Beta"},
            {"eventId": "sr:match:2", "home": "Gamma", "away": "Delta"},
            {"eventId": "sr:match:3", "home": "CupA", "away": "CupB"},
        ]
        self.blocks = {
            "sr:match:1": _covered_block("sr:match:1"),
            "sr:match:2": _covered_block("sr:match:2"),
            "sr:match:3": _uncovered_block(),
        }

    def write(self, scores=None, pi=False):
        fd_doc = {"generated_at": RUN_DATE + "T06:00:00",
                  "run_date": RUN_DATE, "status": "ok", "reason": None,
                  "coverage": {"fixtures": 3, "covered": 2,
                               "coverage_pct": 66.7,
                               "by_division": {"E2": 2},
                               "stale_divisions": []},
                  "blocks": copy.deepcopy(self.blocks)}
        with open(os.path.join(self.run_dir, "football_data.json"), "w") as f:
            json.dump(fd_doc, f)
        events = copy.deepcopy(self.events)
        for ev in events:
            ev["football_data"] = copy.deepcopy(self.blocks[ev["eventId"]])
        with open(os.path.join(self.run_dir, "events.json"), "w") as f:
            json.dump(events, f)
        dry = {"run_date": RUN_DATE,
               "blocks": [{"eventId": eid,
                           "covered": b.get("covered", False)}
                          for eid, b in self.blocks.items()]}
        with open(os.path.join(self.fd_dir,
                               "dryrun_%s.json" % RUN_DATE), "w") as f:
            json.dump(dry, f)
        parsed = {"generated_at": RUN_DATE + "T02:00:00",
                  "divisions": {"E2": {"rows": [
                      {"Date": RUN_DATE, "HomeTeam": "Alpha",
                       "AwayTeam": "Beta", "AvgCH": 2.44, "AvgCD": 3.59,
                       "AvgCA": 3.03, "AvgC>2.5": 1.9, "AvgC<2.5": 1.95}]}}}
        with open(os.path.join(self.fd_dir, "parsed.json"), "w") as f:
            json.dump(parsed, f)
        results = {
            "first_half_share": 0.4469,
            "seasons": ["2122", "2223", "2324", "2425", "2526"],
            "matches_loaded": 36064,
            "estimator": "poisson", "prices": "AvgC",
            "runs": {"all_rules_on": {
                "fixture_pick": {"picks": 32688, "wins": 12269,
                                 "hit_rate": 0.3753, "roi_avg": -0.1131},
                "band_calib": {b: {"n": 100, "est_sum": 50.0, "wins": 40}
                               for b in ("0-10%", "10-20%", "20-30%",
                                         "30-40%", "40-50%", "50-60%",
                                         "60-70%", "70-80%")},
            }}}
        with open(os.path.join(self.fd_dir, "backtest_results.json"),
                  "w") as f:
            json.dump(results, f)
        with open(os.path.join(self.fd_dir, "backtest_report.md"),
                  "w") as f:
            f.write("# backtest report\n\n36,064 matches.\n")
        if scores is not None:
            with open(os.path.join(self.run_dir, "scores.json"), "w") as f:
                json.dump(scores, f)
        if pi:
            pi_doc = {"generated_at": RUN_DATE + "T06:00:00",
                      "run_date": RUN_DATE, "as_of": RUN_DATE,
                      "seasons": ["2122", "2223", "2324", "2425", "2526",
                                  "2627"],
                      "constants": {"lambda": 0.035, "gamma": 0.7, "c": 3,
                                    "thin_matches": 20, "shrink_k": 6},
                      "matches_replayed": 38674, "teams_rated": 636,
                      "ratings": {}}
            with open(os.path.join(self.run_dir, "pi_ratings.json"),
                      "w") as f:
                json.dump(pi_doc, f)
            cov = {"generated_at": RUN_DATE + "T06:00:00",
                   "run_date": RUN_DATE, "as_of": RUN_DATE,
                   "coverage": {"by_division": {},
                                "teams_rated": 636, "thin_teams": 37,
                                "stale_teams": 187,
                                "fixtures": {"total": 3, "covered": 2,
                                           "covered_both_non_thin": 2,
                                           "covered_one_thin": 0,
                                           "covered_any_stale": 0,
                                           "uncovered": 1}}}
            with open(os.path.join(self.run_dir,
                                   "pi_ratings_coverage.json"), "w") as f:
                json.dump(cov, f, indent=1)
            events = json.load(open(os.path.join(self.run_dir,
                                                 "events.json")))
            for ev in events:
                ev["pi_ratings"] = {
                    "source": "football-data.co.uk pi-ratings",
                    "covered": ev["eventId"] != "sr:match:3",
                    "division": "E2" if ev["eventId"] != "sr:match:3" else None,
                    "as_of": RUN_DATE,
                    "features": {"pi_covered":
                                 ev["eventId"] != "sr:match:3"}}
            with open(os.path.join(self.run_dir, "events.json"), "w") as f:
                json.dump(events, f)
        return self.run_dir


def run_verifier(run_dir, *extra):
    r = subprocess.run([sys.executable, VERIFIER, run_dir, *extra],
                       capture_output=True, text=True)
    return r.returncode, r.stdout


class TestAllPass(unittest.TestCase):
    def test_all_pass_time_gated_use5b(self):
        # No scores.json yet: uses 1-4, 5a, 6 PASS; 5b TIME_GATED.
        with tempfile.TemporaryDirectory() as td:
            run_dir = RunDirBuilder(td).write()
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 0, out)
            for n in (1, 2, 3, 4, 6):
                self.assertIn("FD-USE%d: PASS" % n, out)
            self.assertIn("FD-USE5: TIME_GATED", out)
            self.assertIn("FD-OVERALL: PASS_WITH_TIME_GATED", out)
            self.assertNotIn("FD-USE7", out)  # pi not wired: skipped

    def test_all_pass_with_scores_and_pi(self):
        scores = {
            "date": RUN_DATE,
            "football_data_clv": {"loaded": True, "divisions": 21,
                                  "closing_rows_indexed": 2610,
                                  "parsed_generated_at": RUN_DATE},
            "picks": [
                {"eventId": "sr:match:1",
                 "clv": {"clv": "available",
                         "reference": "football_data_consensus",
                         "clv_log": 0.02}},
                {"eventId": "sr:match:2",
                 "clv": {"clv": "not_available",
                         "reference": "bookie_close"}},
            ]}
        with tempfile.TemporaryDirectory() as td:
            run_dir = RunDirBuilder(td).write(scores=scores, pi=True)
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 0, out)
            self.assertIn("FD-USE5: PASS", out)
            self.assertIn("FD-USE7: PASS", out)
            self.assertIn("FD-OVERALL: PASS", out)

    def test_write_proof(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = RunDirBuilder(td).write()
            code, out = run_verifier(run_dir, "--write-proof")
            self.assertEqual(code, 0, out)
            proof = json.load(open(os.path.join(
                run_dir, "football_data_proof.json")))
            self.assertEqual(proof["run_date"], RUN_DATE)
            self.assertEqual(proof["uses"]["use1"]["status"], "PASS")
            self.assertEqual(proof["uses"]["use5"]["status"], "TIME_GATED")
            self.assertIn("FD-PROOF-WRITTEN", out)

    def test_strict_fails_on_time_gated(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = RunDirBuilder(td).write()
            code, out = run_verifier(run_dir, "--strict")
            self.assertEqual(code, 1, out)


class TestMutations(unittest.TestCase):
    """Each mutation must turn exactly its use red — and nothing else."""

    def _mutated(self, td, mutate):
        b = RunDirBuilder(td)
        mutate(b)
        return b.write()

    def test_missing_football_data_json(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = self._mutated(td, lambda b: None)
            os.remove(os.path.join(run_dir, "football_data.json"))
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 1, out)
            self.assertIn("FD-USE1: FAIL", out)
            self.assertIn("FD-USE2: FAIL", out)
            self.assertIn("FD-OVERALL: FAIL", out)

    def test_dryrun_date_mismatch(self):
        def mutate(b):
            pass
        with tempfile.TemporaryDirectory() as td:
            run_dir = self._mutated(td, mutate)
            dry_path = os.path.join(run_dir, "football_data",
                                    "dryrun_%s.json" % RUN_DATE)
            dry = json.load(open(dry_path))
            dry["run_date"] = "2026-11-30"
            json.dump(dry, open(dry_path, "w"))
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 1, out)
            self.assertIn("FD-USE1: FAIL", out)
            self.assertIn("FD-USE2: PASS", out)  # only Use 1 goes red

    def test_event_missing_fd_block(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = self._mutated(td, lambda b: None)
            events = json.load(open(os.path.join(run_dir, "events.json")))
            del events[0]["football_data"]
            json.dump(events, open(os.path.join(run_dir, "events.json"), "w"))
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 1, out)
            self.assertIn("FD-USE1: FAIL", out)
            self.assertIn("attachment did not survive", out)

    def test_base_rates_core_key_null(self):
        def mutate(b):
            b.blocks["sr:match:1"]["base_rates"]["home_win_pct"] = None
        with tempfile.TemporaryDirectory() as td:
            run_dir = self._mutated(td, mutate)
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 1, out)
            self.assertIn("FD-USE1: FAIL", out)

    def test_both_halves_league_rate_missing(self):
        def mutate(b):
            b.blocks["sr:match:1"]["measured_both_halves"][
                "league_under_1_5_pct"] = None
        with tempfile.TemporaryDirectory() as td:
            run_dir = self._mutated(td, mutate)
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 1, out)
            self.assertIn("FD-USE2: FAIL", out)
            self.assertIn("FD-USE1: PASS", out)

    def test_shrinkage_fouls_missing(self):
        def mutate(b):
            b.blocks["sr:match:2"]["shrinkage_targets"][
                "league_avg_fouls_per_match"] = None
        with tempfile.TemporaryDirectory() as td:
            run_dir = self._mutated(td, mutate)
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 1, out)
            self.assertIn("FD-USE3: FAIL", out)

    def test_xg_populated_zero_everywhere(self):
        def mutate(b):
            for eid in ("sr:match:1", "sr:match:2"):
                b.blocks[eid]["xg"]["xg_populated"] = 0
        with tempfile.TemporaryDirectory() as td:
            run_dir = self._mutated(td, mutate)
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 1, out)
            self.assertIn("FD-USE4: FAIL", out)

    def test_closing_consensus_unavailable(self):
        def mutate(b):
            b.blocks["sr:match:1"]["closing_consensus"]["available"] = False
        with tempfile.TemporaryDirectory() as td:
            run_dir = self._mutated(td, mutate)
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 1, out)
            self.assertIn("FD-USE5: FAIL", out)

    def test_scores_exist_but_no_fd_clv_rows(self):
        scores = {
            "date": RUN_DATE,
            "football_data_clv": {"loaded": True, "divisions": 21,
                                  "closing_rows_indexed": 2610},
            "picks": [{"eventId": "sr:match:1",
                       "clv": {"clv": "available",
                               "reference": "bookie_close"}}]}
        with tempfile.TemporaryDirectory() as td:
            run_dir = RunDirBuilder(td).write(scores=scores)
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 1, out)
            self.assertIn("FD-USE5: FAIL", out)

    def test_backtest_matches_too_few(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = self._mutated(td, lambda b: None)
            p = os.path.join(run_dir, "football_data",
                             "backtest_results.json")
            d = json.load(open(p))
            d["matches_loaded"] = 500
            json.dump(d, open(p, "w"))
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 1, out)
            self.assertIn("FD-USE6: FAIL", out)
            self.assertIn("FD-USE1: PASS", out)

    def test_backtest_band_table_short(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = self._mutated(td, lambda b: None)
            p = os.path.join(run_dir, "football_data",
                             "backtest_results.json")
            d = json.load(open(p))
            del d["runs"]["all_rules_on"]["band_calib"]["70-80%"]
            json.dump(d, open(p, "w"))
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 1, out)
            self.assertIn("FD-USE6: FAIL", out)

    def test_backtest_report_missing(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = self._mutated(td, lambda b: None)
            os.remove(os.path.join(run_dir, "football_data",
                                   "backtest_report.md"))
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 1, out)
            self.assertIn("FD-USE6: FAIL", out)

    def test_corrupt_football_data_json(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = self._mutated(td, lambda b: None)
            with open(os.path.join(run_dir, "football_data.json"),
                      "w") as f:
                f.write("{not json")
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 1, out)
            self.assertIn("FD-USE1: FAIL", out)

    def test_pi_as_of_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = RunDirBuilder(td).write(pi=True)
            p = os.path.join(run_dir, "pi_ratings.json")
            d = json.load(open(p))
            d["as_of"] = "2026-11-30"
            json.dump(d, open(p, "w"))
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 1, out)
            self.assertIn("FD-USE7: FAIL", out)
            self.assertIn("FD-USE1: PASS", out)

    def test_pi_missing_coverage_report(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = RunDirBuilder(td).write(pi=True)
            os.remove(os.path.join(run_dir, "pi_ratings_coverage.json"))
            code, out = run_verifier(run_dir)
            self.assertEqual(code, 1, out)
            self.assertIn("FD-USE7: FAIL", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
