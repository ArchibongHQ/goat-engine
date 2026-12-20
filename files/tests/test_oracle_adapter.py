"""Tests for the adapter around Oracle exactly as imported.

Doctrine under test, in Peter's words from 20 Dec 2026: Oracle
works the way it was imported, with no modifications and nothing
changed. The only work around Oracle is the joining work that makes
it work with GOAT as a whole. The Arbiter fact-checks and verifies,
then chooses between the GOAT pick and the Oracle pick whichever
aligns best with the data, at whatever odds GOAT or Oracle chose.
"""
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_core
import oracle_adapter as adapter

NOW = 1797762000  # 2026-12-20 09:00 West Africa Time


def _rows(venue, goals_for, goals_against):
    return [{"venue": venue, "gf": goals_for, "ga": goals_against,
             "htGf": 1, "htGa": 0, "date": "01/12/26",
             "cf": 6, "ca": 4} for _ in range(10)]


def rich_fixture():
    stats = {
        "recentMatchDetails": {
            "home": _rows("home", 2, 1), "away": _rows("away", 1, 2)},
        "recentMatchDetails_long": {
            "home": _rows("home", 2, 1), "away": _rows("away", 1, 2)},
        "scoringConceding": {
            "home": {"matches": 10, "gf": 2.0, "ga": 1.0,
                     "goals_for": 2.0, "goals_against": 1.0,
                     "btts_rate": 0.6, "clean_sheet_rate": 0.3,
                     "failed_to_score_rate": 0.1},
            "away": {"matches": 10, "gf": 1.0, "ga": 2.0,
                     "goals_for": 1.0, "goals_against": 2.0,
                     "btts_rate": 0.5, "clean_sheet_rate": 0.1,
                     "failed_to_score_rate": 0.3}},
        "overunder": {
            "home": {"over15_pct": 0.8, "over25_pct": 0.6,
                     "over35_pct": 0.3, "ht_over05_pct": 0.7},
            "away": {"over15_pct": 0.7, "over25_pct": 0.5,
                     "over35_pct": 0.2, "ht_over05_pct": 0.6}},
        "league": {"goals_ft_avg": 2.7, "goals_p1_avg": 1.2,
                   "corners_avg": 10.0, "home_goals_avg": 1.5,
                   "away_goals_avg": 1.2},
        "form": {"home": {"form": "WWWDW", "position": 2},
                 "away": {"form": "LLDLD", "position": 18}},
        "standings": {
            "home": {"pos": 2, "gf": 20, "ga": 10, "played": 10,
                     "points": 22, "diff": 10,
                     "venue": {"home": {"gf": 14, "ga": 4,
                                        "played": 6, "points": 16},
                               "away": {"gf": 6, "ga": 6,
                                        "played": 4, "points": 6}}},
            "away": {"pos": 18, "gf": 10, "ga": 20, "played": 10,
                     "points": 7, "diff": -10,
                     "venue": {"home": {"gf": 7, "ga": 9,
                                        "played": 5, "points": 6},
                               "away": {"gf": 3, "ga": 11,
                                        "played": 5, "points": 1}}}},
        "h2h": {"rows": []},
    }
    markets = [
        {"id": "1", "name": "1X2", "desc": "1X2", "specifier": None,
         "outcomes": [{"desc": "Home", "odds": 1.9},
                      {"desc": "Draw", "odds": 3.4},
                      {"desc": "Away", "odds": 4.2}]},
        {"id": "18", "name": "Over/Under", "desc": "Over/Under",
         "specifier": "total=2.5",
         "outcomes": [{"desc": "Over", "odds": 2.1},
                      {"desc": "Under", "odds": 1.7}]},
        {"id": "18", "name": "Over/Under", "desc": "Over/Under",
         "specifier": "total=1.5",
         "outcomes": [{"desc": "Over", "odds": 1.35},
                      {"desc": "Under", "odds": 3.1}]},
        {"id": "29", "name": "GG/NG", "desc": "GG/NG",
         "specifier": None,
         "outcomes": [{"desc": "Yes", "odds": 1.85},
                      {"desc": "No", "odds": 1.9}]},
        {"id": "10", "name": "Double Chance", "desc": "Double Chance",
         "specifier": None,
         "outcomes": [{"desc": "1X", "odds": 1.25},
                      {"desc": "12", "odds": 1.32},
                      {"desc": "X2", "odds": 1.95}]},
        {"id": "14", "name": "Handicap", "desc": "Handicap",
         "specifier": "hcp=-0.5",
         "outcomes": [{"desc": "Home", "odds": 1.95},
                      {"desc": "Away", "odds": 1.85}]},
    ]
    native = {
        "eventId": "sr:match:1", "home": "Home FC", "away": "Away FC",
        "league": "Test League",
        "kickoff_utc": "2026-12-20T14:00:00+00:00",
        "odds": {"allMarkets": markets}, "stats": stats,
        "statscoverage": {},
    }
    return {
        "event_id": "sr:match:1", "home": "Home FC",
        "away": "Away FC", "league": "Test League",
        "kickoff": "2026-12-20T15:00:00+01:00",
        "oracle_native_event": native, "raw_markets": [],
    }


class ImportedTreeGuard(unittest.TestCase):
    def test_imported_tree_matches_its_manifest(self):
        self.assertEqual(adapter.verify_manifest(), [])
        manifest_path = os.path.join(adapter.oracle_root(),
                                     "MANIFEST.json")
        with open(manifest_path, encoding="utf-8") as handle:
            manifest = json.load(handle)
        self.assertEqual(manifest["imported_revision"], "40ddf8a")
        self.assertGreater(len(manifest["files"]), 30)

    def test_a_changed_imported_file_stops_oracle(self):
        with tempfile.TemporaryDirectory() as folder:
            copied = os.path.join(folder, "oracle_imported")
            shutil.copytree(adapter.oracle_root(), copied,
                            ignore=shutil.ignore_patterns(
                                "__pycache__"))
            target = os.path.join(
                copied, "tools", "hfpts_stats_story.py")
            with open(target, "a", encoding="utf-8") as handle:
                handle.write("\n# a quiet improvement\n")
            faults = adapter.verify_manifest(copied)
            self.assertTrue(any("has been changed" in fault
                                for fault in faults))
            old = os.environ.get("ORACLE_IMPORTED_ROOT")
            os.environ["ORACLE_IMPORTED_ROOT"] = copied
            try:
                result = adapter.run_oracle(rich_fixture(), NOW)
            finally:
                if old is None:
                    os.environ.pop("ORACLE_IMPORTED_ROOT", None)
                else:
                    os.environ["ORACLE_IMPORTED_ROOT"] = old
            self.assertEqual(result["status"], "unavailable")
            self.assertIsNone(result["chosen"])
            self.assertIn("does not match its recorded hashes",
                          result["reason"])


class NativeInputs(unittest.TestCase):
    def test_translation_preserves_identity_and_exact_prices(self):
        fixture = {
            "event_id": "sr:match:9", "home": "Home FC",
            "away": "Away FC", "league": "Test League",
            "kickoff": "2026-12-20T15:00:00+01:00",
            "raw_markets": [{
                "id": "18", "market_name": "Over/Under",
                "specifier": "total=2.5",
                "outcomes": [{"outcome": "Over", "odds": 2.1},
                             {"outcome": "Under", "odds": 1.7}]}],
        }
        event, missing = adapter.native_event(fixture)
        market = event["odds"]["allMarkets"][0]
        self.assertEqual(market["id"], "18")
        self.assertEqual(market["name"], "Over/Under")
        self.assertEqual(market["specifier"], "total=2.5")
        self.assertEqual(market["outcomes"],
                         [{"desc": "Over", "odds": 2.1},
                          {"desc": "Under", "odds": 1.7}])
        self.assertTrue(any("missing" in row for row in missing))

    def test_missing_statistics_are_named_not_invented(self):
        fixture = rich_fixture()
        fixture["oracle_native_event"] = None
        fixture["raw_markets"] = [{
            "id": "1", "market_name": "1X2", "specifier": "",
            "outcomes": [{"outcome": "Home", "odds": 1.9},
                         {"outcome": "Draw", "odds": 3.4},
                         {"outcome": "Away", "odds": 4.2}]}]
        result = adapter.run_oracle(fixture, NOW)
        self.assertEqual(result["status"], "no_bet")
        self.assertIsNone(result["chosen"])
        self.assertIn("insufficient stats",
                      result["no_bet_reason"])
        self.assertTrue(result["missing_features"])


class ImportedOracleChooses(unittest.TestCase):
    def test_oracle_card_comes_from_the_imported_engine(self):
        result = adapter.run_oracle(rich_fixture(), NOW)
        self.assertEqual(result["status"], "pick",
                         result.get("no_bet_reason")
                         or result.get("reason"))
        chosen = result["chosen"]
        self.assertTrue(chosen.get("book_as"))
        self.assertTrue(chosen.get("story")
                        or chosen.get("chosen_by"))


class ArbiterDoesNotMeddle(unittest.TestCase):
    def test_score_does_not_reward_short_or_long_odds(self):
        card = {
            "honesty_prior": 0.8,
            "coverage": {"stats": "present", "markets": "present"},
            "story_alignment": 0.7, "coherence": 0.7,
            "interim_probability": 0.6, "fair_probability": 0.55,
            "odds_age_s": 600, "pick_stable": True, "odds": 1.09,
        }
        short = arbiter_core.score_card(copy.deepcopy(card))
        card["odds"] = 4.50
        long = arbiter_core.score_card(copy.deepcopy(card))
        self.assertEqual(short["total"], long["total"])
        self.assertEqual(short["components"], long["components"])


if __name__ == "__main__":
    unittest.main()
