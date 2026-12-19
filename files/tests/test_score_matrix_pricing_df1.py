"""DF-1 score-matrix pricing tests (19 Dec 2026).

The 12 full-match score-matrix market names that were logged only on
the 19 Dec shipped board (4,089 market instances) must price from the
existing home/away lambdas, record-only: never selectable, never a
pick. The census must move when the enriched candidate files are read.
"""
import importlib.util
import json
import math
import os
import shutil
import sys
import tempfile
import unittest

REPO_FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_FILES not in sys.path:
    sys.path.insert(0, REPO_FILES)


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(REPO_FILES, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


smp = _load("score_matrix_pricing")
ss = _load("scored_share")
mr = _load("market_register")

LH, LA = 1.6, 1.1

# Outcome sets copied from the 19 Dec 2026 shipped payload shapes.
MARKETS = {
    "Odd/Even": {"Odd": 1.96, "Even": 1.85},
    "Correct Score": {"0:0": 16.5, "1:0": 10.5, "1:1": 7.3, "2:1": 8.75,
                      "Other": 16.0},
    "Correct score [x:y]": {"0:0": 16.0, "1:0": 10.0, "2:2": 11.5},
    "Exact Goals": {"0": 17.0, "1": 6.4, "2": 3.9, "3": 3.9, "4": 4.7,
                    "5": 7.5, "6+": 8.0},
    "Goal Range": {"0-1": 4.8, "2-3": 2.1, "4-6": 2.55, "7+": 19.5},
    "Home Team Exact Goals": {"0": 5.5, "1": 3.0, "2": 3.3, "3+": 3.2},
    "Away Team Exact Goals": {"0": 3.3, "1": 2.55, "2": 3.8, "3+": 6.0},
    "Which Team To Score": {"None": 16.5, "Only Home": 3.8,
                            "Only Away": 7.4, "Both teams": 1.48},
    "GG/NG 2+": {"Yes": 3.99, "No": 1.21},
    "Multigoals": {"1-2": 1.96, "2-3": 1.66, "7+": 12.5, "No goal": 11.0},
    "Multiscores": {"1:0, 2:0 or 3:0": 4.12, "0:1, 0:2 or 0:3": 7.26,
                    "Other Homewin": 37.34, "Other Awaywin": 100.0,
                    "Draw": 3.19},
    "Winning Margin": {"Home by 1": 4.3, "Home by 2": 6.2, "Home by 3+": 7.3,
                       "Away by 1": 6.0, "Away by 2": 12.0,
                       "Away by 3+": 24.0, "Draw": 3.7},
}

PARTITIONS = ["Odd/Even", "Correct Score", "Exact Goals", "Goal Range",
              "Home Team Exact Goals", "Away Team Exact Goals",
              "Which Team To Score", "GG/NG 2+", "Multiscores",
              "Winning Margin"]


def pois(lam, k):
    return math.exp(-lam) * lam ** k / math.factorial(k)


class PriceMarketTest(unittest.TestCase):
    def test_all_twelve_names_price_every_outcome(self):
        self.assertEqual(set(MARKETS), set(smp.MARKET_FAMILIES))
        for name, outcomes in MARKETS.items():
            priced = smp.price_market(name, outcomes, LH, LA)
            self.assertEqual(set(priced), set(outcomes), name)
            for p in priced.values():
                self.assertGreater(p, 0.0, name)
                self.assertLess(p, 1.0, name)

    def test_partitions_sum_to_one(self):
        for name in PARTITIONS:
            priced = smp.price_market(name, MARKETS[name], LH, LA)
            self.assertAlmostEqual(sum(priced.values()), 1.0, places=9,
                                   msg=name)

    def test_correct_score_cells_match_matrix(self):
        priced = smp.price_market("Correct Score", MARKETS["Correct Score"],
                                  LH, LA)
        self.assertAlmostEqual(priced["1:0"], pois(LH, 1) * pois(LA, 0),
                               places=12)
        self.assertAlmostEqual(priced["2:1"], pois(LH, 2) * pois(LA, 1),
                               places=12)

    def test_odd_even_complements(self):
        priced = smp.price_market("Odd/Even", MARKETS["Odd/Even"], LH, LA)
        even = sum(pois(LH + LA, k) for k in range(0, 40, 2))
        self.assertAlmostEqual(priced["Even"], even, places=9)

    def test_gg_ng_2plus_is_both_teams_two_or_more(self):
        priced = smp.price_market("GG/NG 2+", MARKETS["GG/NG 2+"], LH, LA)
        yes = (1 - pois(LH, 0) - pois(LH, 1)) * \
            (1 - pois(LA, 0) - pois(LA, 1))
        self.assertAlmostEqual(priced["Yes"], yes, places=12)

    def test_missing_or_bad_lambdas_price_nothing(self):
        for lh, la in ((None, LA), (LH, None), (0, LA), (-1, LA),
                       (float("nan"), LA)):
            self.assertEqual(
                smp.price_market("Odd/Even", MARKETS["Odd/Even"], lh, la),
                {})

    def test_unknown_outcome_is_unpriced_not_invented(self):
        priced = smp.price_market("Odd/Even",
                                  {"Odd": 1.9, "Even": 1.9, "Maybe": 2.0},
                                  LH, LA)
        self.assertEqual(set(priced), {"Odd", "Even"})


class RecordOnlyCandidateTest(unittest.TestCase):
    def _markets(self):
        return [{"id": str(i), "name": name, "desc": name, "status": 0,
                 "specifier": "", "outcomes": dict(outcomes)}
                for i, (name, outcomes) in enumerate(MARKETS.items())]

    def test_candidates_are_record_only_and_never_selectable(self):
        cands = smp.build_record_only_candidates("sr:match:1",
                                                 self._markets(), LH, LA)
        self.assertTrue(cands)
        for c in cands:
            self.assertTrue(c["record_only"], c)
            self.assertFalse(c["in_set"], c)
            self.assertFalse(c["eligible"], c)
            self.assertGreater(c["raw"], 0.0)
            self.assertLess(c["raw"], 1.0)
        priced_markets = {c["market"] for c in cands}
        self.assertEqual(priced_markets, set(MARKETS))

    def test_no_gg_no_direction_candidate(self):
        cands = smp.build_record_only_candidates("sr:match:1",
                                                 self._markets(), LH, LA)
        gg = [c for c in cands if c["market"] == "GG/NG 2+"]
        self.assertEqual([c["outcome"] for c in gg], ["Yes"])

    def test_dead_odds_outcome_skipped(self):
        markets = [{"id": "1", "name": "Odd/Even", "desc": "Odd/Even",
                    "status": 0, "specifier": "",
                    "outcomes": {"Odd": 0.0, "Even": 1.85}}]
        cands = smp.build_record_only_candidates("sr:match:1", markets,
                                                 LH, LA)
        self.assertEqual([c["outcome"] for c in cands], ["Even"])


class EnrichRunTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        os.makedirs(os.path.join(self.dir, "analysis_results"))
        self.eid = "sr:match:1"
        markets = [{"id": str(i), "name": name, "desc": name, "status": 0,
                    "specifier": "", "outcomes": dict(outcomes)}
                   for i, (name, outcomes) in enumerate(MARKETS.items())]
        self.events = [{"eventId": self.eid, "home": "H", "away": "A",
                        "odds": {"markets": markets}}]
        self.verdicts = [{"eventId": self.eid, "verdict": "NO_BET"}]
        cand_path = os.path.join(self.dir, "analysis_results",
                                 "batch_1_candidates.json")
        with open(cand_path, "w", encoding="utf-8") as f:
            json.dump({self.eid: {"model": {"lh": LH, "la": LA},
                                  "cands": []}}, f)

    def test_census_moves_from_logged_only_to_scored(self):
        before = ss.compute_scored_share(
            self.dir, events=self.events, verdicts=self.verdicts)
        self.assertEqual(before["markets_scored"], 0)
        self.assertEqual(before["markets_logged_only"], len(MARKETS))
        summary = smp.enrich_candidate_files(self.dir, self.events)
        self.assertGreater(summary["added"], 0)
        after = ss.compute_scored_share(
            self.dir, events=self.events, verdicts=self.verdicts)
        self.assertEqual(after["markets_scored"], len(MARKETS))
        self.assertEqual(after["markets_logged_only"], 0)

    def test_enrich_is_idempotent(self):
        first = smp.enrich_candidate_files(self.dir, self.events)
        second = smp.enrich_candidate_files(self.dir, self.events)
        self.assertGreater(first["added"], 0)
        self.assertEqual(second["added"], 0)

    def test_fixture_without_lambdas_stays_logged_only(self):
        cand_path = os.path.join(self.dir, "analysis_results",
                                 "batch_1_candidates.json")
        with open(cand_path, "w", encoding="utf-8") as f:
            json.dump({self.eid: {"model": {}, "cands": []}}, f)
        summary = smp.enrich_candidate_files(self.dir, self.events)
        self.assertEqual(summary["added"], 0)
        self.assertEqual(summary["fixtures_without_lambdas"], 1)


class RegisterStageTest(unittest.TestCase):
    def test_df1_names_are_never_selectable_in_register(self):
        for name in MARKETS:
            cls = mr.classify_market(name)
            self.assertNotEqual(cls["stage"], "selectable",
                                "%s -> %s" % (name, cls))


if __name__ == "__main__":
    unittest.main()
