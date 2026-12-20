#!/usr/bin/env python3
"""Weather licence substitute: no field or attribution is dropped.

Offline only. MET Norway is the free commercial forecast route after
human terms acceptance. GeoNames is the free commercial city lookup
for fixtures with no stadium coordinates held.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import weather_metnorway as wx


def event(coords="51.5074,-0.1278", city="London", country="England"):
    return {"eventId": "sr:match:1", "home": "A", "away": "B",
            "ko": "2026-12-20 15:00:00+01:00",
            "stats": {"stadium": {"name": "Ground", "city": city,
                                  "country": country,
                                  "googlecoords": coords}}}


def met_row(period="next_1_hours", amount=0.4):
    return {"geometry": {"type": "Point",
                         "coordinates": [-0.1278, 51.5074, 35]},
            "properties": {"timeseries": [{
                "time": "2026-12-20T14:00:00Z",
                "data": {"instant": {"details": {
                    "air_temperature": 8.5,
                    "relative_humidity": 71.0,
                    "wind_speed": 3.0}},
                    period: {"details": {
                        "precipitation_amount": amount}}}}]}}


class MetValueCompleteness(unittest.TestCase):
    def attach(self, ev, row, **kw):
        calls = []

        def fetcher(url, timeout=25, headers=None):
            calls.append((url, headers or {}))
            if "geonames" in url:
                return 200, {"geonames": [{
                    "name": "London", "countryName": "United Kingdom",
                    "lat": "51.5074", "lng": "-0.1278",
                    "fcl": "P", "population": 8900000}]}, {}
            return 200, row, {"Expires": "Sun, 20 Dec 2026 18:00:00 GMT"}

        with tempfile.TemporaryDirectory() as td:
            summary = wx.attach_weather(
                [ev], fetcher=fetcher,
                cache_path=os.path.join(td, "coords.json"),
                forecast_cache_path=os.path.join(td, "forecast.json"),
                contact="support@example.com", terms_accepted=True,
                retrieved_at="2026-12-20T11:00:00Z",
                sleep=lambda s: None, **kw)
        return summary, calls

    def test_elevation_and_hourly_precipitation_kept(self):
        ev = event()
        summary, _calls = self.attach(ev, met_row())
        self.assertEqual(summary["with_weather"], 1)
        value = ev["weather"]["value"]
        self.assertEqual(value["elevation_m"], 35)
        self.assertEqual(value["precipitation_mm"], 0.4)
        self.assertEqual(value["precipitation_period_hours"], 1)
        self.assertIn("MET Norway", value["attribution"])

    def test_six_hour_precipitation_not_mislabelled_hourly(self):
        ev = event()
        self.attach(ev, met_row("next_6_hours", 2.4))
        value = ev["weather"]["value"]
        self.assertIsNone(value["precipitation_mm"])
        self.assertEqual(value["precipitation_6h_mm"], 2.4)
        self.assertEqual(value["precipitation_period_hours"], 6)

    def test_geonames_fallback_for_missing_stadium_coords(self):
        ev = event(coords=None)
        summary, calls = self.attach(
            ev, met_row(), geonames_username="test-user")
        self.assertEqual(summary["with_weather"], 1)
        self.assertEqual(summary["geocode_calls"], 1)
        self.assertTrue(any("secure.geonames.org/searchJSON" in url
                            for url, _h in calls))
        value = ev["weather"]["value"]
        self.assertEqual(value["coords_source"], "geonames_city")
        self.assertIn("GeoNames", value["attribution"])
        self.assertIn("MET Norway", value["attribution"])

    def test_no_geonames_username_means_no_geocode_fetch(self):
        ev = event(coords=None)
        summary, calls = self.attach(ev, met_row())
        self.assertEqual(summary["with_weather"], 0)
        self.assertEqual(calls, [])
        self.assertIn("GeoNames username", ev["weather"]["error"])


class DownstreamAttribution(unittest.TestCase):
    def test_live_readers_do_not_hardcode_open_meteo(self):
        root = os.path.dirname(os.path.dirname(
            os.path.abspath(__file__)))
        for name in ("enrich_v2.py", "early_enrich_v2.py",
                     "story_selector.py", "build_batch5.py",
                     "build_report.py", "build_fixtures_file.py"):
            with open(os.path.join(root, name), encoding="utf-8") as f:
                text = f.read()
            self.assertNotIn('"open-meteo"', text, name)
            self.assertNotIn("Open-Meteo", text, name)


if __name__ == "__main__":
    unittest.main()
