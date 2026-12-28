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

    def test_stage_labels_provider_neutral(self):
        """Stage labels name weather without claiming a provider."""
        acquire = read("acquire.py")
        early = read("early_acquire_stats.py")
        self.assertIn(
            "external enrichment (FotMob, beyondELO, weather, "
            "FootyMetrics)",
            acquire,
        )
        self.assertIn("beyondELO (reused raw/beyondelo_teams.json "
                      "copy), weather,", early)
        self.assertNotIn("Open-Meteo weather", early)
        self.assertNotIn("MET Norway weather", acquire)
        self.assertNotIn("MET Norway weather", early)

    def test_weather_shown_carries_attribution(self):
        """Shown weather carries canonical CC BY attribution text."""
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
        """Shown weather names source attribution and weight ruling."""
        row = self._weather_row({
            "source": "met-norway",
            "retrieved_at": "2026-12-28T00:00:00Z",
            "value": {"temperature_c": 8, "precipitation_mm": 0.1,
                      "wind_speed_kmh": 12, "elevation_m": 40},
        })
        self.assertIn("MET Norway", row[1])
        self.assertNotIn("GeoNames", row[1])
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


class WeatherAttributionSourceTest(unittest.TestCase):
    """Lane 5734: attribution follows the record source, never invented."""

    def _row(self, weather):
        """Return the weather raw row for one external weather record."""
        import build_report

        event = {"stats": {}, "odds": {},
                 "external": {"weather": weather}}
        rows = build_report.raw_rows(event, {}, None)
        return [row for row in rows
                if row[0] == "Weather at kickoff"][0]

    def _value(self, **extra):
        """Return a shown weather value with named extra fields."""
        base = {"temperature_c": 8, "precipitation_mm": 0.1,
                "wind_speed_kmh": 12, "elevation_m": 40}
        base.update(extra)
        return base

    def test_geonames_credited_only_for_geonames_city(self):
        """GeoNames credit follows coords_source, as the producer stamps."""
        row = self._row({"source": "met-norway", "value": self._value(
            coords_source="geonames_city",
            attribution="Weather data from MET Norway, CC BY 4.0; "
                        "Geographic data from GeoNames, CC BY 4.0")})
        self.assertIn("MET Norway", row[1])
        self.assertIn("GeoNames", row[1])
        row = self._row({"source": "met-norway", "value": self._value(
            coords_source="stadium_record",
            attribution="Weather data from MET Norway, CC BY 4.0")})
        self.assertNotIn("GeoNames", row[1])
        row = self._row({"source": "met-norway", "value": self._value(
            coords_source="stadium_record",
            attribution="Weather data from MET Norway, CC BY 4.0; "
                        "Geographic data from GeoNames, CC BY 4.0")})
        self.assertNotIn("GeoNames", row[1])

    def test_open_meteo_stays_open_meteo(self):
        """The lawful Open-Meteo route is never relabelled."""
        row = self._row({"source": "open-meteo", "value": self._value(
            coords_source="stadium_record",
            attribution="Weather data by Open-Meteo.com, CC BY 4.0")})
        self.assertIn("Open-Meteo", row[1])
        self.assertNotIn("MET Norway", row[1])
        self.assertNotIn("GeoNames", row[1])
        row = self._row({"source": "open-meteo",
                         "value": self._value()})
        self.assertIn("Open-Meteo", row[1])
        self.assertNotIn("MET Norway", row[1])

    def test_unknown_source_invents_nothing(self):
        """Unknown or missing source prints attribution not recorded."""
        for weather in ({"source": "unknown-source",
                         "value": self._value()},
                        {"value": self._value()},
                        {"source": "unknown-source",
                         "value": self._value(
                             attribution="Weather data from MET Norway, "
                                         "CC BY 4.0")}):
            row = self._row(weather)
            self.assertIn("attribution not recorded", row[1])
            self.assertNotIn("MET Norway", row[1])
            self.assertNotIn("GeoNames", row[1])

    def test_invalid_record_attribution_falls_back_canonical(self):
        """Text naming no provider or licence never suppresses credit."""
        row = self._row({"source": "met-norway", "value": self._value(
            coords_source="geonames_city", attribution="GeoNames")})
        self.assertIn("MET Norway", row[1])
        self.assertIn("GeoNames", row[1])
        self.assertIn("CC BY 4.0", row[1])
        row = self._row({"source": "met-norway", "value": self._value(
            attribution="Weather data from MET Norway")})
        self.assertIn("CC BY 4.0", row[1])

    def test_hostile_attribution_bounded(self):
        """Unbounded record text is never echoed whole."""
        row = self._row({"source": "met-norway", "value": self._value(
            attribution="x" * 100000)})
        self.assertLess(len(row[1]), 1000)
        self.assertIn("MET Norway", row[1])

    def test_whitespace_value_keeps_valid_outer_attribution(self):
        """First valid text wins between value and record."""
        row = self._row({
            "source": "met-norway",
            "attribution": "Weather data from MET Norway, CC BY 4.0",
            "value": self._value(attribution="   ")})
        self.assertIn("MET Norway", row[1])
        self.assertIn("CC BY 4.0", row[1])

    def test_stage_labels_provider_neutral_present(self):
        """Neutral weather label is present in both acquire paths."""
        self.assertIn("beyondELO, weather, FootyMetrics",
                      read("acquire.py"))
        self.assertIn("copy), weather,",
                      read("early_acquire_stats.py"))
        self.assertNotIn("MET Norway weather", read("acquire.py"))
        self.assertNotIn("MET Norway weather",
                         read("early_acquire_stats.py"))


class WeatherCanonicalAttributionTest(unittest.TestCase):
    """Lane 5761: canonical attribution only, record text never echoed."""

    def _row(self, weather):
        """Return the weather raw row for one external weather record."""
        import build_report

        event = {"stats": {}, "odds": {},
                 "external": {"weather": weather}}
        rows = build_report.raw_rows(event, {}, None)
        return [row for row in rows
                if row[0] == "Weather at kickoff"][0]

    def _value(self, **extra):
        """Return a shown weather value with named extra fields."""
        base = {"temperature_c": 8, "precipitation_mm": 0.1,
                "wind_speed_kmh": 12, "elevation_m": 40}
        base.update(extra)
        return base

    def test_false_geonames_spellings_never_echo(self):
        """No GeoNames spelling prints without geonames_city coords."""
        for spelling in ("geonames", "GEONAMES", "Geo Names",
                         "GeoNames"):
            row = self._row({"source": "met-norway",
                             "value": self._value(
                                 coords_source="stadium_record",
                                 attribution=(
                                     "Weather data from MET Norway, "
                                     "CC BY 4.0; Geographic data "
                                     "from " + spelling
                                     + ", CC BY 4.0"))})
            self.assertNotIn(spelling, row[1])
            self.assertNotIn("geonames", row[1].lower())
            self.assertIn("Weather data from MET Norway, CC BY 4.0",
                          row[1])

    def test_cross_provider_credit_never_echo(self):
        """Record text cannot credit the other known provider."""
        row = self._row({"source": "met-norway",
                         "value": self._value(
                             coords_source="stadium_record",
                             attribution=(
                                 "Weather data from MET Norway, "
                                 "CC BY 4.0, via Open-Meteo"))})
        self.assertNotIn("Open-Meteo", row[1])
        row = self._row({"source": "open-meteo",
                         "value": self._value(
                             coords_source="stadium_record",
                             attribution=(
                                 "Weather data by Open-Meteo.com, "
                                 "CC BY 4.0, originally MET Norway"))})
        self.assertNotIn("MET Norway", row[1])
        self.assertIn("Weather data by Open-Meteo.com, CC BY 4.0",
                      row[1])

    def test_control_bidi_newline_never_echo(self):
        """Control and format characters in record text never print."""
        row = self._row({"source": "met-norway",
                         "value": self._value(
                             attribution=(
                                 "Weather data from MET Norway, "
                                 "CC BY 4.0\u202e spoofed\n"
                                 "second line\x00"))})
        self.assertNotIn("\u202e", row[1])
        self.assertNotIn("\n", row[1])
        self.assertNotIn("\x00", row[1])
        self.assertNotIn("spoofed", row[1])

    def test_hostile_and_whitespace_record_text_never_echo(self):
        """Hostile or whitespace text still prints canonical credit."""
        row = self._row({"source": "met-norway",
                         "value": self._value(
                             attribution="MET Norway CC BY 4.0 "
                                         + "x" * 100000)})
        self.assertLess(len(row[1]), 1000)
        self.assertIn("Weather data from MET Norway, CC BY 4.0",
                      row[1])
        row = self._row({"source": "met-norway",
                         "attribution": "   ",
                         "value": self._value(attribution="   ")})
        self.assertIn("Weather data from MET Norway, CC BY 4.0",
                      row[1])

    def test_geonames_canonical_only_for_geonames_city(self):
        """Canonical GeoNames credit follows coords_source only."""
        row = self._row({"source": "met-norway",
                         "value": self._value(
                             coords_source="geonames_city",
                             attribution="geonames lower case")})
        self.assertIn("Geographic data from GeoNames, CC BY 4.0",
                      row[1])
        row = self._row({"source": "open-meteo",
                         "value": self._value(
                             coords_source="geonames_city")})
        self.assertIn("Geographic data from GeoNames, CC BY 4.0",
                      row[1])


if __name__ == "__main__":
    unittest.main()
