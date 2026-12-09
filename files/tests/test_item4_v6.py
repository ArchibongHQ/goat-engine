#!/usr/bin/env python3
"""Tests for backtest_v6_goat.py and odds_open.py (ORACLE import item 4,
precise entry-4 spec).

Standalone: python3 tests/test_item4_v6.py  (stdlib unittest only).
Synthetic archives/results are clearly labelled SYNTHETIC.
"""
import json
import math
import os
import shutil
import sys
import tempfile
import unittest
from ci_skip import requires_fixture

HERE = os.path.dirname(os.path.abspath(__file__))
ITEM4 = os.path.dirname(HERE)
RUN_1DEC = "/home/hatch/workspace/daily-runs/2026-12-01"
FD_DIR = os.path.join(RUN_1DEC, "football_data")

sys.path.insert(0, ITEM4)

import backtest_v6_goat as v6
from odds_open import stamp_odds_open, movement


class TestDevig(unittest.TestCase):
    def test_proportional_sums_to_k(self):
        p = v6.devig((2.0, 3.5, 4.0), "proportional", k=1)
        self.assertAlmostEqual(sum(p), 1.0, places=9)
        self.assertAlmostEqual(p[0], (1 / 2.0) / (0.5 + 1 / 3.5 + 0.25), places=9)

    def test_power_and_shin_agree_with_scipy_oracle(self):
        # Where scipy exists, the bisection port must match ORACLE's
        # brentq implementation (tools/hfpts_devig.py) to ~1e-9.
        try:
            sys.path.insert(0, "/tmp/oracle_head")
            import hfpts_devig as oracle_devig
        except ImportError:
            self.skipTest("scipy/ORACLE devig not importable here")
        for odds in [(2.0, 3.5, 4.0), (1.3, 5.0, 9.0), (1.8, 1.9),
                     (2.44, 3.59, 3.03)]:
            for method in ("power", "shin"):
                want = oracle_devig.devig(list(odds), method, k=1)
                got = v6.devig(odds, method, k=1)
                self.assertIsNotNone(got, (odds, method))
                for a, b in zip(got, want):
                    self.assertAlmostEqual(a, b, places=8)

    def test_shin_undefined_for_k2_falls_back(self):
        # DC is a 3-outcome market with k=2 (exactly two outcomes win).
        self.assertIsNone(v6.devig((1.15, 1.25, 1.35), "shin", k=2))
        self.assertIsNotNone(v6.devig((1.15, 1.25, 1.35), "power", k=2))

    def test_devig_rejects_no_margin(self):
        self.assertIsNone(v6.devig((2.0, 2.0), "proportional", k=1))


class TestQuarterGrading(unittest.TestCase):
    def test_over_225_at_2_is_half_loss_not_loss(self):
        # The split matters: half Over 2.0 pushes, half Over 2.5 loses.
        res = {"home_goals": 1, "away_goals": 1}
        out, ret = v6.grade_leg("18", res, 2.25, "Over", 1.90)
        self.assertEqual(out, "half-loss")
        self.assertAlmostEqual(ret, -0.5)

    def test_over_275_at_3_is_half_win(self):
        res = {"home_goals": 2, "away_goals": 1}
        out, ret = v6.grade_leg("18", res, 2.75, "Over", 1.90)
        self.assertEqual(out, "half-win")
        self.assertAlmostEqual(ret, (1.90 - 1.0) * 0.5)

    def test_over_25_and_whole_lines(self):
        self.assertEqual(v6.grade_leg("18", {"home_goals": 1, "away_goals": 1},
                                      2.5, "Over", 2.0)[0], "loss")
        self.assertEqual(v6.grade_leg("18", {"home_goals": 1, "away_goals": 1},
                                      2.0, "Over", 2.0)[0], "push")
        self.assertEqual(v6.grade_leg("18", {"home_goals": 1, "away_goals": 1},
                                      2.0, "Over", 2.0)[1], 0.0)

    def test_feed_bug_line_is_none(self):
        res = {"home_goals": 1, "away_goals": 1}
        self.assertEqual(v6.grade_leg("18", res, 2.1, "Over", 2.0), (None, None))

    def test_ah_quarter_lines(self):
        res = {"home_goals": 1, "away_goals": 1}
        # Home AH -0.25 at a draw: half -0.5 loses, half 0.0 pushes.
        self.assertEqual(v6.grade_leg("fd_ah", res, -0.25, "Home", 1.90)[0],
                         "half-loss")
        res2 = {"home_goals": 2, "away_goals": 0}
        self.assertEqual(v6.grade_leg("fd_ah", res2, -0.25, "Home", 1.90)[0], "win")
        # Whole-line AH push.
        self.assertEqual(v6.grade_leg("fd_ah", res, -1.0, "Home", 1.90)[0], "loss")
        self.assertEqual(v6.grade_leg("fd_ah", {"home_goals": 2, "away_goals": 1},
                                      -1.0, "Home", 1.90)[0], "push")
        # Real corpus case: Liverpool v Bournemouth, AHCh -1.75, 4-2
        # (diff 2): half -1.5 wins, half -2.0 pushes -> half-win.
        self.assertEqual(v6.grade_ah(2, -1.75), "half-win")
        # Underdog getting +1.5, losing 0-1 (diff -1): covers.
        self.assertEqual(v6.grade_ah(-1, 1.5), "win")

    def test_quarter_split_rule(self):
        self.assertEqual(v6.quarter_split(2.25), (2.0, 2.5))
        self.assertEqual(v6.quarter_split(2.75), (2.5, 3.0))
        self.assertEqual(v6.quarter_split(-0.25), (-0.5, 0.0))
        self.assertEqual(v6.quarter_split(-0.75), (-1.0, -0.5))
        self.assertIsNone(v6.quarter_split(2.5))
        self.assertIsNone(v6.quarter_split(2.0))


def _synthetic_event(i, date, kickoff="14:00", level="Senior",
                     home="Home FC", away="Away FC", league="Premier League"):
    return {
        "eventId": f"sr:match:900000{i}",
        "home": home, "away": away, "league": league, "level": level,
        "kickoff_wat": f"{date} {kickoff}:00+01:00",
        "odds": {
            "retrieved_at": f"{date}T00:30:00Z",
            "markets": [
                {"id": "1", "name": "1X2", "desc": "1X2", "specifier": "",
                 "outcomes": {"Home": 2.0, "Draw": 3.5, "Away": 4.0}},
                {"id": "18", "name": "Total Goals", "desc": "Total Goals",
                 "specifier": "total=2.5",
                 "outcomes": {"Over": 1.9, "Under": 1.9}},
            ],
        },
    }


def _synthetic_archive(root, dates, n_per_date=65):
    """SYNTHETIC archive: per-date events.json + results.json."""
    for di, date in enumerate(dates):
        d = os.path.join(root, date)
        os.makedirs(d)
        events = []
        results = []
        for i in range(n_per_date):
            ev = _synthetic_event(di * 1000 + i, date)
            events.append(ev)
            hg = (i % 3)  # 0,1,2 home goals cycling
            ag = ((i + 1) % 2)  # 0,1 away goals cycling
            results.append({"event_id": ev["eventId"],
                            "home_goals": hg, "away_goals": ag,
                            "home_goals_ht": 0, "away_goals_ht": 0})
        with open(os.path.join(d, "events.json"), "w") as f:
            json.dump(events, f)
        with open(os.path.join(d, "results.json"), "w") as f:
            json.dump({"results": results}, f)
    return root


class TestLoadDaysGoat(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="goat_item4_v6_")
        _synthetic_archive(self.tmp, ["2026-12-01", "2026-12-02"])

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_loads_both_days_with_min_fixtures(self):
        days, counts = v6.load_days_goat(self.tmp)
        self.assertEqual(sorted(days), ["2026-12-01", "2026-12-02"])
        self.assertEqual(counts["2026-12-01"], 65)
        # 65 fixtures x (3x 1X2 + 2x totals) legs each
        self.assertEqual(len(days["2026-12-01"]), 65 * 5)

    def test_day_below_min_fixtures_dropped(self):
        _synthetic_archive(self.tmp, ["2026-12-03"], n_per_date=59)
        days, counts = v6.load_days_goat(self.tmp)
        self.assertNotIn("2026-12-03", days)

    def test_senior_filter_and_kickoff_after_snapshot(self):
        d = os.path.join(self.tmp, "2026-12-04")
        os.makedirs(d)
        events = [_synthetic_event(7000 + i, "2026-12-04") for i in range(65)]
        # U21 fixture: excluded by the senior filter
        events[0] = _synthetic_event(7000, "2026-12-04", level="U21",
                                     league="U21 Professional Development League")
        # already-kicked-off fixture: excluded by the snapshot rule
        events[1] = _synthetic_event(7001, "2026-12-04", kickoff="00:15")
        with open(os.path.join(d, "events.json"), "w") as f:
            json.dump(events, f)
        results = [{"event_id": e["eventId"], "home_goals": 1, "away_goals": 0,
                    "home_goals_ht": 0, "away_goals_ht": 0} for e in events]
        with open(os.path.join(d, "results.json"), "w") as f:
            json.dump({"results": results}, f)
        days, counts = v6.load_days_goat(self.tmp)
        self.assertEqual(counts["2026-12-04"], 63)

    def test_rescheduled_fixture_counts_once(self):
        # The same eventId on both dates: the second date must not
        # count it again (first-date-only rule).
        d2 = os.path.join(self.tmp, "2026-12-02")
        events = json.load(open(os.path.join(d2, "events.json")))
        first = json.load(open(os.path.join(self.tmp, "2026-12-01", "events.json")))[0]
        first = dict(first)
        first["kickoff_wat"] = "2026-12-02 14:00:00+01:00"
        events.append(first)
        with open(os.path.join(d2, "events.json"), "w") as f:
            json.dump(events, f)
        results = json.load(open(os.path.join(d2, "results.json")))["results"]
        results.append({"event_id": first["eventId"], "home_goals": 2,
                        "away_goals": 0, "home_goals_ht": 1, "away_goals_ht": 0})
        with open(os.path.join(d2, "results.json"), "w") as f:
            json.dump({"results": results}, f)
        days, counts = v6.load_days_goat(self.tmp)
        self.assertEqual(counts["2026-12-02"], 65)  # not 66


class TestCompareDevigAndRun(unittest.TestCase):
    def _legs(self):
        # SYNTHETIC legs: proportional p from fixed odds, wins cycling.
        legs = []
        for i in range(300):
            odds = (2.0, 3.5, 4.0)
            s = sum(1 / x for x in odds)
            for j, (desc, o) in enumerate(zip(("Home", "Draw", "Away"), odds)):
                legs.append({"eid": f"sr:match:800{i}", "mid": "1", "spec": None,
                             "desc": desc, "odds": o, "p": (1 / o) / s,
                             "won": (desc == "Home") if i % 2 == 0 else (desc == "Away"),
                             "outcome": "win", "ret": 0.0,
                             "grp": odds, "i": j, "k": 1, "fam": "1x2"})
        return legs

    def test_compare_devig_structure(self):
        days = {"2026-12-01": self._legs()}
        out = v6.compare_devig(days)
        self.assertIn("1x2", out)
        self.assertIn("overall", out)
        row = out["overall"]
        self.assertEqual(row["n_legs"], 900)
        self.assertEqual(row["n_fixtures"], 300)
        for m in ("power", "shin"):
            self.assertIn(m, row)
            self.assertEqual(len(row[m]["ci95"]), 2)
            self.assertLessEqual(row[m]["ci95"][0], row[m]["ci95"][1])
        self.assertIn(row["selected"], ("proportional", "power", "shin"))

    def test_run_returns_calibration_and_topn(self):
        days = {"2026-12-01": self._legs(), "2026-12-02": self._legs()}
        rep = v6.run(days)
        self.assertEqual(rep["meta"]["days"], 2)
        self.assertIn("bands", rep["calibration"])
        self.assertIn("1.0|40", rep["top_n"])
        self.assertIn("by_market", rep["calibration"])

    def test_walkforward_warmup_then_test(self):
        # SYNTHETIC: 10 days of legs; min_train_days=3 -> 3 warmup, 7 test.
        days = {f"2026-12-{d:02d}": self._legs() for d in range(1, 11)}
        rep = v6.run_v6_goat(days, min_train_days=3, window_days=120)
        self.assertEqual(rep["meta"]["test_days"], 7)
        self.assertEqual(len(rep["meta"]["warmup_days"]), 3)
        self.assertIn("overall", rep["calibration"])
        self.assertIn("top40", rep)
        self.assertEqual(rep["top40"]["n_days"], 7)
        # band maps are fitted per test day, never on the day itself
        self.assertIsNotNone(rep["pool_per_day"]["2026-12-04"]["band_map"])
        self.assertIsNone(rep["pool_per_day"]["2026-12-01"]["band_map"])


class TestFootballDataAdapter(unittest.TestCase):
    @requires_fixture("live_files")
    def test_adapter_replays_only_1x2_ou25_ah(self):
        days, counts, meta = v6.fd_csv_to_days(FD_DIR, seasons=("2526",))
        self.assertIn("METHOD VALIDATION ONLY", meta["label"])
        self.assertIn("NEVER validates G.O.A.T.'s actual prices", meta["label"])
        self.assertEqual(meta["markets"], ["1X2", "O/U 2.5", "AH"])
        self.assertGreater(meta["matches"], 5000)
        mids = {g["mid"] for legs in days.values() for g in legs}
        # 1X2 + O/U 2.5 always present; AH legs ARE yielded on real data
        # since the A4 patch_01 AH parser fix (2 Dec 2026): the raw AH
        # columns are populated — the old "0 of 36,065 rows" was a parser
        # gap, not a data gap (F-151). fd-replay re-run 2 Dec 2026:
        # 216,143 candidate legs (180,109 + 36,034 AH).
        self.assertEqual(mids, {"1", "18", "fd_ah"})
        fams = {g["fam"] for legs in days.values() for g in legs}
        self.assertEqual(fams, {"1x2", "totals", "asian_handicap"})
        rep = v6.run(days)
        self.assertIn("bands", rep["calibration"])
        self.assertGreater(rep["calibration"]["overall"]["n"], 10000)

    def test_adapter_single_match_shape(self):
        row = {"Div": "E2", "Date": "2026-08-15", "HomeTeam": "A", "AwayTeam": "B",
               "FTHG": 2, "FTAG": 1, "HTHG": 1, "HTAG": 0,
               "AvgCH": 2.0, "AvgCD": 3.5, "AvgCA": 4.0,
               "AvgC>2.5": 1.9, "AvgC<2.5": 1.9,
               "AHCh": -0.5, "AvgCAHH": 1.95, "AvgCAHA": 1.85}
        legs = v6.fd_match_to_legs(row)
        self.assertEqual({g["mid"] for g in legs}, {"1", "18", "fd_ah"})
        home = [g for g in legs if g["mid"] == "1" and g["desc"] == "Home"][0]
        self.assertTrue(home["won"])
        ah = [g for g in legs if g["mid"] == "fd_ah"][0]
        self.assertTrue(ah["won"])  # home -0.5 covers a 2-1 win

    def test_sharp_close_optional_benchmark(self):
        # SYNTHETIC Pinnacle closing triple for one match: 1X2 legs
        # carry sharp_p, and run() reports the benchmark; without it
        # there is no sharp_benchmark key at all.
        row = {"Div": "E2", "Date": "2026-08-15", "HomeTeam": "A", "AwayTeam": "B",
               "FTHG": 2, "FTAG": 1, "HTHG": 1, "HTAG": 0,
               "AvgCH": 2.0, "AvgCD": 3.5, "AvgCA": 4.0,
               "AvgC>2.5": 1.9, "AvgC<2.5": 1.9}
        legs = v6.fd_match_to_legs(row, sharp_odds=(1.9, 3.6, 4.2))
        x12 = [g for g in legs if g["mid"] == "1"]
        self.assertEqual(len(x12), 3)
        self.assertTrue(all("sharp_p" in g for g in x12))
        self.assertAlmostEqual(sum(g["sharp_p"] for g in x12), 1.0, places=9)
        rep = v6.run({"2026-08-15": legs})
        self.assertIn("sharp_benchmark", rep)
        self.assertEqual(rep["sharp_benchmark"]["n_legs"], 3)
        rep_plain = v6.run({"2026-08-15": v6.fd_match_to_legs(row)})
        self.assertNotIn("sharp_benchmark", rep_plain)


class TestOddsOpen(unittest.TestCase):
    def test_first_write_wins(self):
        tmp = tempfile.mkdtemp(prefix="goat_item4_oddsopen_")
        try:
            store = os.path.join(tmp, "odds_open_2026-12-01.json")
            verdicts = [{"eventId": "sr:match:1", "market_family": "totals",
                         "market": "Over 2.5", "outcome": "Over", "odds": 1.90}]
            stamped, fresh = stamp_odds_open(verdicts, store)
            self.assertEqual((stamped, fresh), (0, 1))
            self.assertNotIn("odds_open", verdicts[0])  # first sighting: no stamp
            # Second run of the same date, price moved: stamps run 1's price.
            verdicts[0]["odds"] = 1.75
            stamped, fresh = stamp_odds_open(verdicts, store)
            self.assertEqual((stamped, fresh), (1, 0))
            self.assertEqual(verdicts[0]["odds_open"], 1.90)
            # Third run, price moved again: the FIRST price still wins.
            verdicts[0]["odds"] = 1.70
            stamped, _ = stamp_odds_open(verdicts, store)
            self.assertEqual(verdicts[0]["odds_open"], 1.90)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_movement_formula_and_nulls(self):
        self.assertAlmostEqual(movement(2.0, 1.8), 0.10)
        self.assertAlmostEqual(movement(1.9, 2.0), -0.0526315789, places=6)
        self.assertIsNone(movement(None, 1.8))
        self.assertIsNone(movement(2.0, None))

    def test_seed_from_earlier_file(self):
        tmp = tempfile.mkdtemp(prefix="goat_item4_oddsopen_")
        try:
            seed_path = os.path.join(tmp, "verdicts_old.json")
            with open(seed_path, "w") as f:
                json.dump([{"eventId": "sr:match:2", "market_family": "1x2",
                            "market": "1X2", "outcome": "Home", "odds": 2.10}], f)
            store = os.path.join(tmp, "odds_open_2026-12-01.json")
            verdicts = [{"eventId": "sr:match:2", "market_family": "1x2",
                         "market": "1X2", "outcome": "Home", "odds": 2.00}]
            stamped, _ = stamp_odds_open(verdicts, store, seed_path=seed_path)
            self.assertEqual(stamped, 1)
            self.assertEqual(verdicts[0]["odds_open"], 2.10)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
