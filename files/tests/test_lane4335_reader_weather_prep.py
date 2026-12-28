"""Position 19 reader and weather preparation checks.

Purpose: pin the shipped weather labels and attribution, and keep the
reader surface dashboard only. These are source checks for the slot
entry record. They do not prove consumption on a board.
"""

import re
import unittest
from pathlib import Path


FILES = Path(__file__).resolve().parents[1]


def read(name):
    """Return one source file as text for a named static check."""
    return (FILES / name).read_text(encoding="utf-8", errors="ignore")


class ReaderWeatherPrepTest(unittest.TestCase):
    """Fail first on stale weather labels and missing attribution."""

    def test_stage_labels_name_met_norway_not_open_meteo(self):
        """Shipped stage labels must not name the unshipped provider."""
        acquire = read("acquire.py")
        early = read("early_acquire_stats.py")
        self.assertNotIn(
            "external enrichment (FotMob, beyondELO, Open-Meteo, FootyMetrics)",
            acquire,
        )
        self.assertNotIn("Open-Meteo weather", early)

    def test_weather_shown_carries_attribution(self):
        """Weather shown to a reader carries both CC BY attributions."""
        report = read("build_report.py")
        self.assertIn("MET Norway", report)
        self.assertIn("GeoNames", report)
        self.assertIn("CC BY 4.0", report)

    def test_reader_surface_has_no_download_or_public_link(self):
        """Reader links stay in page anchors, never download routes."""
        for name in ("reader.py", "board_presentation.py", "build_report.py"):
            source = read(name)
            self.assertNotIn("download", source.lower(), name)
            for href in re.findall(r'href=["\']([^"\']+)', source):
                self.assertTrue(href.startswith("#"), (name, href))


if __name__ == "__main__":
    unittest.main()


class WeatherShownRowTest(unittest.TestCase):
    """Lane 5655: shown weather carries attribution and ruling label."""

    def _weather_row(self, weather):
        """Return the weather raw row for one external weather record."""
        import build_report

        event = {"stats": {}, "odds": {},
                 "external": {"weather": weather}}
        rows = build_report.raw_rows(event, {}, None)
        return [row for row in rows
                if row[0] == "Weather at kickoff"][0]

    def test_shown_weather_attribution_and_weight_ruling(self):
        """Shown weather names both attributions and weight ruling."""
        row = self._weather_row({
            "source": "met-norway",
            "retrieved_at": "2026-12-28T00:00:00Z",
            "value": {"temperature_c": 8, "precipitation_mm": 0.1,
                      "wind_speed_kmh": 12, "elevation_m": 40},
        })
        self.assertIn("MET Norway", row[1])
        self.assertIn("GeoNames", row[1])
        self.assertIn("CC BY 4.0", row[1])
        self.assertIn("weight 0 by ruling, not measurement", row[1])
        self.assertEqual(row[4], "Verified")

    def test_missing_weather_not_publicly_available(self):
        """Missing weather is named, never invented or zero filled."""
        row = self._weather_row({
            "source": "met-norway", "value": None,
            "error": "weather_unavailable: no value",
        })
        self.assertEqual(row[1], "Not publicly available")
        self.assertEqual(row[4], "Not publicly available")

    def test_census_weather_source_is_met_norway(self):
        """Census prints the real provider from the record."""
        import data_consumption_census as census

        line = census.census_line([{
            "weather": {"source": "met-norway",
                        "temperature_c": 8,
                        "precipitation_mm": 0.1,
                        "wind_speed_kmh": 12},
        }])
        self.assertIn("weather_values present 1 of 1 (met-norway 1)",
                      line)
