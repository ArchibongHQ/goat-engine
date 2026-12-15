"""F-328 corners coverage: indexing, all-market shadow pricing,
line-exact validator, coverage table, record-only contract."""
import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import corners_pricing as cp
import market_coverage as mc
import story_selector as ss


def _event(names_outcomes):
    return {"odds": {"markets": [
        {"name": n, "desc": n, "status": 0, "outcomes": o}
        for n, o in names_outcomes]}}


NGR = {side: {"matches_with_data": 10, "per_match": [
    {"corners_for": 6, "corners_against": 4}] * 10}
    for side in ("home", "away")}

MARKETS = {
    "Corners - Over/Under": {"Over 7.5": 1.5, "Under 7.5": 2.5,
                             "Over 8.5": 1.9, "Under 8.5": 1.9,
                             "Over 10.5": 3.2, "Under 10.5": 1.35},
    "Home Team Total Corners": {"Over 2.5": 1.25, "Under 2.5": 3.8,
                                "Over 3.5": 1.7, "Under 3.5": 2.1,
                                "Over 5.5": 3.4, "Under 5.5": 1.3},
    "Away Team Total Corners": {"Over 3.5": 2.0, "Under 3.5": 1.8},
    "Corner Handicap": {"Home (-1.5)": 2.5, "Away (+1.5)": 1.47},
    "Corners 1X2": {"Home": 1.96, "Draw": 7.7, "Away": 2.2},
    "Corner Range": {"0-8": 2.0, "9-11": 2.85, "12+": 4.0},
    "Odd/Even Corners": {"Odd": 1.85, "Even": 1.85},
    "1st Half - Total Corners": {"Over 3.5": 1.55, "Under 3.5": 2.3},
}


class TestIndexing(unittest.TestCase):
    def test_corner_markets_never_in_ah_or_halves(self):
        idx = ss.index_inventory(_event([
            ("Corner Handicap", {"Home (-1.5)": 2.5, "Away (+1.5)": 1.47}),
            ("1st Half - Corner Handicap",
             {"Home (-1.5)": 3.25, "Away (+1.5)": 1.29}),
            ("1st Half - Total Corners",
             {"Over 3.5": 1.55, "Under 3.5": 2.3}),
            ("Corners 1X2", {"Home": 1.96, "Draw": 7.7, "Away": 2.2}),
            ("Corner Range", {"0-8": 2.0, "9-11": 2.85, "12+": 4.0}),
            ("Home Team Total Corners",
             {"Over 3.5": 1.7, "Under 3.5": 2.1}),
            ("Asian Handicap", {"Home (-0.5)": 1.9, "Away (+0.5)": 1.9}),
        ]))
        names = [m["name"] for m in idx["corners_markets"]]
        self.assertEqual(len(names), 6)
        self.assertEqual([m.get("desc") for m in idx["ah_asian"]],
                         ["Asian Handicap"])
        self.assertEqual(idx["ah_euro"], [])
        self.assertEqual(idx["halves"], {})
        # full-time team line in corners, 1H line separate
        self.assertTrue(any(r[3] == "Home Team Total Corners"
                            for r in idx["counts"]["corners"]))
        self.assertTrue(any(r[3] == "1st Half - Total Corners"
                            for r in idx["counts"]["corners_1h"]))
        self.assertFalse(any("1st Half" in r[3]
                             for r in idx["counts"]["corners"]))


class TestAllMarketsShadow(unittest.TestCase):
    def setUp(self):
        self.rows = cp.price_all_corner_markets(MARKETS, NGR)
        self.priced = [r for r in self.rows if r.get("outcome")]

    def test_every_market_priced_record_only(self):
        markets = {r["market"] for r in self.priced}
        self.assertTrue({"Corners - Over/Under",
                         "Home Team Total Corners", "Corner Handicap",
                         "Corners 1X2", "Corner Range",
                         "Odd/Even Corners"} <= markets)
        for r in self.rows:
            self.assertTrue(r["record_only"])
            self.assertNotIn("in_set", r)
            self.assertNotIn("selectable", r)

    def test_1h_not_priced_named(self):
        row = [r for r in self.rows
               if r["market"].startswith("1st Half")][0]
        self.assertFalse(row["priced"])
        self.assertIn("no measured 1H", row["reason"])

    def test_probs_coherent(self):
        x2 = {r["outcome"]: r["raw"] for r in self.priced
              if r["market"] == "Corners 1X2"}
        self.assertAlmostEqual(sum(x2.values()), 1.0, places=5)
        rng = [r["raw"] for r in self.priced
               if r["market"] == "Corner Range"]
        self.assertAlmostEqual(sum(rng), 1.0, places=5)
        overs = [r for r in self.priced
                 if r["market"] == "Home Team Total Corners"
                 and r["outcome"].startswith("Over")]
        raws = [r["raw"] for r in sorted(overs, key=lambda r: r["line"])]
        self.assertEqual(raws, sorted(raws, reverse=True))

    def test_rung_above_mu_can_would_select(self):
        above = [r for r in self.priced if r.get("rung_vs_mu") == "above_mu"]
        self.assertTrue(above)
        # anti-trivial: far-below line never would_select
        for r in self.priced:
            if r.get("line") is not None and \
                    r["line"] < r["model_mu"] - 2.0:
                self.assertFalse(r["would_select"])


class TestLineExact(unittest.TestCase):
    def test_carried_probability_fails(self):
        win35, _ = cp.nb_over_prob(5.0, 3.5)
        bad = [{"home": "Arbroath", "away": "X",
                "market": "Home Team Total Corners",
                "outcome": "Over 4.5", "line": 4.5,
                "model_mu": 5.0, "raw_prob": win35}]
        self.assertEqual(len(cp.line_exact_violations(bad)), 1)
        win45, _ = cp.nb_over_prob(5.0, 4.5)
        good = [dict(bad[0], raw_prob=win45)]
        self.assertEqual(cp.line_exact_violations(good), [])


class TestCoverageTable(unittest.TestCase):
    def test_table_counts(self):
        table = mc.corners_coverage_table([
            ["Corner Handicap", "Corners 1X2", "1X2"],
            ["1X2", "Over/Under"]])
        self.assertIn("offered on 1/2 fixtures", table)
        self.assertIn("Corner Handicap", table)


class TestRecordOnlyContract(unittest.TestCase):
    def test_no_driver_imports_shadow(self):
        here = os.path.join(os.path.dirname(__file__), "..")
        for name in os.listdir(here):
            if name.startswith(("analyse_", "analyze_", "build_batch")) \
                    and name.endswith(".py"):
                with open(os.path.join(here, name)) as fh:
                    self.assertNotIn("corners_coverage_shadow", fh.read(),
                                     name)


if __name__ == "__main__":
    unittest.main()


class TestShadowStreamingAndReasonSplit(unittest.TestCase):
    """F-337 items 5-6: streaming shadow loaders, zero-row named
    failure, board reason split."""
    def _run_dir(self, events, enrichment):
        import json, tempfile
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        with open(os.path.join(tmp, "events.json"), "w") as fh:
            json.dump(events, fh)
        with open(os.path.join(tmp, "enrichment_v2.json"), "w") as fh:
            json.dump(enrichment, fh)
        return tmp

    def test_zero_row_shadow_is_named_failure(self):
        import json
        import corners_coverage_shadow as cov
        import corners_pressure_shadow as press
        ev = [{"eventId": "sr:match:1", "odds": {"markets": [
            {"name": "Corners - Over/Under", "status": 0,
             "outcomes": {"Over 8.5": 1.9, "Under 8.5": 1.9}}]}}]
        tmp = self._run_dir(ev, {})
        self.assertEqual(cov.main(["--run-dir", tmp]), 2)
        meta = json.loads(open(os.path.join(
            tmp, "corners_coverage_shadow.jsonl")).readline())
        self.assertIn("corners_shadow_zero_rows", meta["failure"])
        self.assertEqual(meta["corners_offered_fixtures"], 1)
        self.assertEqual(press.main(["--run-dir", tmp]), 2)
        meta = json.loads(open(os.path.join(
            tmp, "corners_pressure_shadow.jsonl")).readline())
        self.assertIn("corners_shadow_zero_rows", meta["failure"])

    def test_streaming_shadow_prices_rows(self):
        import corners_coverage_shadow as cov
        ev = [{"eventId": "sr:match:1", "odds": {"markets": [
            {"name": n, "status": 0, "outcomes": o}
            for n, o in MARKETS.items()]}}]
        tmp = self._run_dir(ev, {"sr:match:1": {"non_goal_rates": NGR,
                                                 "junk": "x" * 10000}})
        self.assertEqual(cov.main(["--run-dir", tmp]), 0)

    def test_reason_split_buckets_sum(self):
        fx = [
            {"markets_offered": ["1X2"], "evaluated_families": {}},
            {"markets_offered": ["Corners - Over/Under"],
             "evaluated_families": {"corners": {
                 "reason": "No corner data/market: ..."}}},
            {"markets_offered": ["Corners - Over/Under"],
             "corners_rates_present": True,
             "evaluated_families": {"corners": {"reason": "x"}}},
            {"markets_offered": ["Corners - Over/Under"],
             "evaluated_families": {"corners": {
                 "best_line": {"market": "Corners - Over/Under"},
                 "combined_score": 50}}},
        ]
        split = mc.corners_reason_split(fx)
        self.assertEqual(sum(split.values()), 4)
        self.assertEqual(split["offered_no_rates"], 1)
        self.assertEqual(split["offered_rates_not_priced"], 1)
        self.assertIn("Corners reason split", mc.corners_coverage_table(fx))
