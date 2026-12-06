#!/usr/bin/env python3
"""Regression tests for the referee half-split fix (Phase A parser).

Found by the Phase B live proof (5 Dec 2026): parse_referee_seasonstats
rejected 14/148 real referees because their 1H%+2H% sums were 90.7–97.2,
not ~100. The feed evidently excludes some cards from both halves. The
parser now accepts any in-range percentages; the audit's V8 check flags
a !=100 sum at verifier time.

Run from the staging dir:
  python3 -m unittest tests.test_referee_split_fix -v
No network.
"""

import json
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_STAGING = os.path.dirname(_HERE)
if _STAGING not in sys.path:
    sys.path.insert(0, _STAGING)

from livescore_referee import (  # noqa: E402
    RefereeParseError, parse_referee_seasonstats,
)

FIXTURES = os.path.join(_HERE, "fixtures")


def _referee_doc(ref_id, season_id, first_half, second_half):
    return {"doc": [{"event": "referee_seasonstats", "data": {
        "referee": {"_id": ref_id, "name": "Test, Ref"},
        "season": {"_id": season_id},
        "refereestats": {
            "matches": 20, "minutes": 1800, "yellow": 70, "red": 5,
            "penalties": 4, "totalcards": 75,
            "firsthalfcardspercentage": first_half,
            "secondhalfcardspercentage": second_half,
            "hometeamcardspercentage": 55.0,
            "awayteamcardspercentage": 45.0,
            "matchwithmostcards": {"matchid": 1, "cards": 9},
            "matchwithleastcards": {"matchid": 2, "cards": 1}}}}]}


class SplitSumTests(unittest.TestCase):
    def test_real_world_sums_below_100_parse(self):
        # Observed live 5 Dec 2026 (14 referees): sums 90.7–97.2.
        for total in (90.7, 93.75, 95.65, 97.22):
            row = parse_referee_seasonstats(
                _referee_doc(1, 2, 40.0, total - 40.0), 1, 2)
            self.assertEqual(row["totalcards"], 75)
            self.assertEqual(row["cards_per_game"], 3.75)

    def test_golden_hooper_still_parses(self):
        with open(os.path.join(FIXTURES, "a26_referee_seasonstats.json")) as f:
            doc = json.load(f)
        row = parse_referee_seasonstats(doc, 79902, 140756)
        self.assertEqual(row["cards_per_game"], 6.25)
        self.assertTrue(row["weak_prior"])

    def test_negative_counts_still_rejected(self):
        doc = _referee_doc(1, 2, 40.0, 60.0)
        doc["doc"][0]["data"]["refereestats"]["yellow"] = -1
        with self.assertRaises(RefereeParseError):
            parse_referee_seasonstats(doc, 1, 2)

    def test_percentage_outside_0_100_still_rejected(self):
        doc = _referee_doc(1, 2, 40.0, 120.0)
        with self.assertRaises(RefereeParseError):
            parse_referee_seasonstats(doc, 1, 2)


if __name__ == "__main__":
    unittest.main()
