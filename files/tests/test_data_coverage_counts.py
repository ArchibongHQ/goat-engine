"""PROD-006: lawful expected goals and weather coverage counts.

Only measured expected goals count as measured. Proxy and mirrored
values are named apart. Weather counts as lawful only from MET Norway
with attribution and accepted terms, or another source the caller
marks licence cleared with attribution. Missing data reads
"Not publicly available", never zero dressed as a value.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from data_coverage_counts import coverage_counts  # noqa: E402


class CoverageCountsTest(unittest.TestCase):
    def test_counts_split_by_kind_and_lawful_weather(self):
        fixtures = [
            {"xg_kind": "real", "xg_source": "fotmob",
             "weather_source": "met-norway", "weather_terms_accepted": True,
             "weather_attribution": "Weather data from MET Norway, CC BY 4.0",
             "weather": {"temp_c": 20}},
            {"xg_kind": "proxy", "xg_source": "proxy_shots",
             "weather_source": "open-meteo", "weather": {"temp_c": 21}},
            {"xg_kind": "mirrored", "weather_unavailable": "blocked_by_terms"},
            {},
            {"xg_kind": "real", "xg_source": "unknown-blog",
             "weather_source": "met-norway", "weather": {"temp_c": 19}},
        ]
        out = coverage_counts(fixtures)
        self.assertEqual(out["fixtures"], 5)
        # Real kind from an unknown source is not trusted as measured.
        self.assertEqual(out["xg"]["measured"], 1)
        self.assertEqual(out["xg"]["proxy"], 1)
        self.assertEqual(out["xg"]["mirrored"], 1)
        self.assertEqual(out["xg"]["unavailable"], 2)
        self.assertEqual(out["xg"]["unavailable_label"],
                         "Not publicly available")
        self.assertEqual(out["weather"]["lawful"], 1)
        self.assertEqual(out["weather"]["present_not_lawful"], 2)
        self.assertEqual(out["weather"]["unavailable"], 2)
        self.assertEqual(out["weather"]["measured_pct"], 20.0)

    def test_empty_input_is_unavailable_not_zero_percent_claim(self):
        out = coverage_counts([])
        self.assertEqual(out["fixtures"], 0)
        self.assertIsNone(out["xg"]["measured_pct"])
        self.assertIsNone(out["weather"]["measured_pct"])
        self.assertEqual(out["xg"]["unavailable_label"],
                         "Not publicly available")

    def test_licence_cleared_weather_with_attribution_counts(self):
        out = coverage_counts([{
            "weather_source": "paid-provider",
            "weather_licence_cleared": True,
            "weather_attribution": "Weather data by Paid Provider",
            "weather": {"temp_c": 18},
        }])
        self.assertEqual(out["weather"]["lawful"], 1)


if __name__ == "__main__":
    unittest.main()
