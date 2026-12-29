"""Fixture bundle prompt, split and validator proof (lane6083)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aimode_fixture_bundle import (build_bundle_prompt, split_bundle,
                                   validate_split)

FIXTURE = {"event_id": "sr:match:1", "home": "Hull City",
           "away": "Leeds United", "league": "Championship",
           "kickoff_wat": "2026-12-29 20:30:00+01:00",
           "board_date": "2026-12-29"}
ITEMS = [
    {"dedupe_key": "xg|hull city|championship|", "field": "xg",
     "team": "Hull City", "league": "Championship",
     "kickoff_wat": FIXTURE["kickoff_wat"],
     "board_date": FIXTURE["board_date"]},
    {"dedupe_key": "corners_for_against|leeds united|championship|",
     "field": "corners_for_against", "team": "Leeds United",
     "league": "Championship", "kickoff_wat": FIXTURE["kickoff_wat"],
     "board_date": FIXTURE["board_date"]},
    {"dedupe_key": "referee_injuries|sr:match:1", "field": "injuries",
     "team": None, "league": "Championship",
     "kickoff_wat": FIXTURE["kickoff_wat"],
     "board_date": FIXTURE["board_date"]},
]
BUNDLE = {"event_id": "sr:match:1", "records": {
    "xg|hull city|championship|": {
        "team": "Hull City", "competition": "Championship",
        "season": "2026/27", "matches_sample": 23,
        "xg_for_per_match": 1.31, "xg_against_per_match": 1.42,
        "xg_for_total": 30.13, "xg_against_total": 32.66,
        "xg_basis": "expected_goals", "as_of": "2026-12-28",
        "source_urls": ["https://www.fotmob.com/teams/hull-city"]},
    "corners_for_against|leeds united|championship|": {
        "team": "Leeds United", "competition": "Championship",
        "season": "2026/27", "matches_sample": None,
        "for_per_match": None, "against_per_match": None,
        "basis": "unavailable", "as_of": "2026-12-28",
        "source_urls": []},
    "referee_injuries|sr:match:1": {
        "status": "measured", "season": "2026/27",
        "referee": "Example Referee",
        "referee_yellow_cards_per_match": 4.1,
        "home_unavailable": [], "away_unavailable": [],
        "as_of": "2026-12-28",
        "source_urls": ["https://www.soccerway.com/matches/example"]}}}


class BundleTest(unittest.TestCase):
    def test_prompt_one_request_all_fields_current_season(self):
        prompt = build_bundle_prompt(FIXTURE, ITEMS)
        for item in ITEMS:
            self.assertIn(item["dedupe_key"], prompt)
        self.assertIn("2026/27 only", prompt)
        self.assertIn("Never use a previous season", prompt)

    def test_split_and_existing_validators(self):
        records, problems = split_bundle(BUNDLE, ITEMS)
        self.assertEqual(problems, [])
        self.assertEqual(validate_split(records, ITEMS), {
            "xg|hull city|championship|": "accepted",
            "corners_for_against|leeds united|championship|": "unavailable",
            "referee_injuries|sr:match:1": "accepted"})

    def test_missing_and_extra_keys_named(self):
        bad = {"records": {"xg|hull city|championship|": {},
                           "surprise|key": {}}}
        _, problems = split_bundle(bad, ITEMS)
        self.assertEqual(len(problems), 3)


if __name__ == "__main__":
    unittest.main()
