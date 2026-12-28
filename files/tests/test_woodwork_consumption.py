"""Tests for the woodwork consumption reader, lane 4438.

The reader turns distilled uniqueteamstats_extra shots_hit_woodwork
values into lane 4430 pricing inputs and proves consumption with a
census. League mean and shrinkage stay None here, never invented.
"""

import math
import unittest

from woodwork_consumption import extract_woodwork_inputs


def event(home, away):
    """Build one enrichment event carrying distilled woodwork values."""
    return {"enrichment": {"distill_additions": {
        "uniqueteamstats_extra": {
            "home": {"shots_hit_woodwork": home} if home is not None else None,
            "away": {"shots_hit_woodwork": away} if away is not None else None,
        }}}}


GOOD_HOME = {"avg": 0.14, "total": 2, "matches": 14}
GOOD_AWAY = {"avg": 0.20, "total": 3, "matches": 15}


class WoodworkConsumptionTests(unittest.TestCase):
    """Consumption census behaviour, one named outcome per fixture."""

    def test_both_sides_consumed_in_pricing_shape(self):
        result = extract_woodwork_inputs([event(GOOD_HOME, GOOD_AWAY)])
        self.assertEqual(result["census"]["fixtures"], 1)
        self.assertEqual(result["census"]["both_present"], 1)
        self.assertEqual(result["census"]["consumed"], 1)
        row = result["inputs"][0]
        self.assertEqual(row["home_avg"], 0.14)
        self.assertEqual(row["home_matches"], 14)
        self.assertEqual(row["away_avg"], 0.20)
        self.assertEqual(row["away_matches"], 15)
        self.assertIn("uniqueteamstats_extra", row["provenance"])
        self.assertIsNone(row["league_mean"])
        self.assertIsNone(row["shrinkage_matches"])
        self.assertFalse(row["thin_sample"])

    def test_missing_side_named_not_invented(self):
        result = extract_woodwork_inputs([event(GOOD_HOME, None)])
        self.assertEqual(result["census"]["home_present"], 1)
        self.assertEqual(result["census"]["away_present"], 0)
        self.assertEqual(result["census"]["consumed"], 0)
        self.assertEqual(result["inputs"], [])
        self.assertEqual(result["refusals"][0]["reason"],
                         "away_not_publicly_available")

    def test_invalid_values_refuse_by_name(self):
        bad = {"avg": math.inf, "total": 2, "matches": 14}
        result = extract_woodwork_inputs([event(bad, GOOD_AWAY)])
        self.assertEqual(result["census"]["consumed"], 0)
        self.assertEqual(result["refusals"][0]["reason"],
                         "home_avg_not_finite")
        bad_bool = {"avg": True, "total": 2, "matches": 14}
        result = extract_woodwork_inputs([event(GOOD_HOME, bad_bool)])
        self.assertEqual(result["refusals"][0]["reason"],
                         "away_avg_not_number")

    def test_missing_matches_refuses_by_name(self):
        no_matches = {"avg": 0.14, "total": 2, "matches": None}
        result = extract_woodwork_inputs([event(no_matches, GOOD_AWAY)])
        self.assertEqual(result["census"]["consumed"], 0)
        self.assertEqual(result["refusals"][0]["reason"],
                         "home_matches_missing")

    def test_thin_sample_consumed_with_flag(self):
        thin = {"avg": 0.50, "total": 1, "matches": 2}
        result = extract_woodwork_inputs([event(thin, GOOD_AWAY)])
        self.assertEqual(result["census"]["consumed"], 1)
        self.assertTrue(result["inputs"][0]["thin_sample"])

    def test_every_fixture_accounted_for(self):
        events = [event(GOOD_HOME, GOOD_AWAY), event(None, None),
                  {"enrichment": {}}]
        result = extract_woodwork_inputs(events)
        census = result["census"]
        self.assertEqual(census["fixtures"], 3)
        self.assertEqual(census["consumed"] + len(result["refusals"]), 3)
        self.assertEqual([r["fixture_index"] for r in result["refusals"]],
                         [1, 2])


if __name__ == "__main__":
    unittest.main()
