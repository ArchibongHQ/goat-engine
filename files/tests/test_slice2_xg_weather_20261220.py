#!/usr/bin/env python3
"""Slice 2, plan sections 2 and 9 step 3: loud zero xG, APWin shadow
fallback after FootyStats and FotMob, weather batch cache retry.

No live calls. Every fetch is a fake. APWin stays shadow only and
weather stays blocked by licence until a lawful route is cleared.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import xg_join

RUN_DATE = "2026-12-20"
FETCHED = "2026-12-19T23:10:00+00:00"


def verdict(event_id="sr:match:1", home="Arsenal", away="Chelsea"):
    return {"eventId": event_id, "home": home, "away": away,
            "league": "Premier League",
            "verdict": "SELECTION", "combined_score": 55.0,
            "lambda_home": 1.4, "lambda_away": 1.1}


def manifest(**over):
    doc = {"run_date": RUN_DATE, "status": "ok",
           "teams_requested": 2, "teams_with_rows": 2,
           "stopped_early": None}
    doc.update(over)
    return doc


def apwin_shadow():
    side = lambda slug: {  # noqa: E731
        "apwin_xg": 1.8, "apwin_xga": 1.0, "slug": slug,
        "url": "https://example.invalid/" + slug,
        "as_of": "2026-12-19", "source": "APWin",
        "method": "APWin season xG/xGA (method unknown, shadow)",
        "page_title": slug.title() + " Standings",
        "identity": "verified", "season": "2026/27", "matches_played": 14,
        "performance": "Premier League 2026/27"}
    return {"shadow": True, "affects_selections": False,
            "source": "APWin",
            "coverage": {"fixtures": 1, "fixtures_both_teams": 1,
                         "fixtures_any_team": 1},
            "fixtures": {"sr:match:1": {
                "home_team": "Arsenal", "away_team": "Chelsea",
                "league": "Premier League",
                "home": side("arsenal"), "away": side("chelsea"),
                "shadow_lambda_home": 1.643,
                "shadow_lambda_away": 1.095}}}


class XgLoudFallback(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = os.path.join(self.tmp.name, RUN_DATE)
        os.makedirs(self.run)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, data):
        with open(os.path.join(self.run, name), "w") as f:
            json.dump(data, f)

    def read(self, name):
        with open(os.path.join(self.run, name)) as f:
            return json.load(f)

    def test_zero_real_xg_is_loud_in_coverage_and_health(self):
        self.write(f"xg_prep_{RUN_DATE}.json", manifest())
        self.write(f"xg_rows_{RUN_DATE}.json", {"rows": [{
            "home": "Other", "away": "Elsewhere", "team": "Other",
            "home_xg": 1.0, "away_xg": 1.0, "source": "footystats",
            "fetched_at": FETCHED}]})
        self.write("verdicts.json", {"verdicts": [verdict()]})
        self.write("coverage.json", {"date": RUN_DATE, "xg_share": 0.0})
        self.write("apwin_xg_shadow.json", apwin_shadow())
        code, report = xg_join.run(self.run, RUN_DATE)
        self.assertEqual(code, 0)
        cov = report["coverage"]
        self.assertEqual(cov["verdicts_with_real_xg"], 0)
        loud = cov["xg_enrichment_failed"]
        self.assertEqual(loud["status"], "xg_enrichment_failed")
        self.assertEqual(loud["fixtures"], 1)
        self.assertEqual(loud["real_xg_found"], 0)
        self.assertEqual(loud["sources_tried"],
                         ["footystats", "fotmob", "apwin_shadow"])
        self.assertTrue(loud["picks_unchanged"])
        self.assertEqual(self.read("coverage.json")
                         ["xg_enrichment_failed"], loud)
        health = self.read("stage_results.json")
        event = health["health_events"]["xg_enrichment"]
        self.assertEqual(event["status"], "failed")
        self.assertEqual(event["record"]["status"],
                         "xg_enrichment_failed")
        fallback = cov["apwin_fallback"]
        self.assertEqual(fallback["order"],
                         ["footystats", "fotmob", "apwin_shadow"])
        self.assertEqual(fallback["fixtures_without_real_xg"], 1)
        self.assertEqual(fallback["fallback_found"], 1)
        self.assertEqual(fallback["label"], "shadow_only_unpromoted")
        self.assertFalse(fallback["affects_selections"])
        self.assertEqual(fallback["provenance"]["source"], "APWin")
        stamped = self.read("verdicts.json")["verdicts"][0]
        self.assertNotIn("xg", {k: v for k, v in stamped.items()
                                if k == "apwin_xg"})
        self.assertEqual(stamped["apwin_xg"]["label"],
                         "shadow_only_unpromoted")
        self.assertEqual(stamped["apwin_xg"]["provenance"]
                         ["home"]["slug"], "arsenal")
        self.assertEqual(stamped["combined_score"], 55.0)

    def test_failed_gate_zero_xg_loud_and_verdicts_untouched(self):
        before = {"verdicts": [verdict()]}
        self.write("verdicts.json", before)
        self.write("coverage.json", {"date": RUN_DATE})
        self.write("apwin_xg_shadow.json", apwin_shadow())
        code, report = xg_join.run(self.run, RUN_DATE)
        self.assertEqual(code, 1)
        self.assertEqual(self.read("verdicts.json"), before)
        cov = report["coverage"]
        self.assertEqual(cov["xg_enrichment_failed"]["fixtures"], 1)
        self.assertEqual(cov["apwin_fallback"]["fallback_found"], 1)
        self.assertEqual(self.read("coverage.json")
                         ["xg_enrichment_failed"]["real_xg_found"], 0)
        self.assertEqual(self.read("stage_results.json")
                         ["health_events"]["xg_enrichment"]["status"],
                         "failed")


def weather_event(i, coords="51.5,-0.12", city="London"):
    return {"eventId": f"sr:match:{i}", "home": "A", "away": "B",
            "ko": "2026-12-20 15:00:00+01:00",
            "kickoff_wat": "2026-12-20 15:00:00+01:00",
            "stats": {"stadium": {"name": f"Ground {i}", "city": city,
                                  "country": "England",
                                  "googlecoords": coords}}}


def forecast_row(lat=51.5, lon=-0.12):
    return {"latitude": lat, "longitude": lon, "elevation": 10,
            "hourly": {"time": ["2026-12-20T14:00"],
                       "temperature_2m": [8.0],
                       "precipitation": [0.1],
                       "wind_speed_10m": [12.0],
                       "relative_humidity_2m": [70]}}


class WeatherBatchCacheRetry(unittest.TestCase):
    def test_stadium_googlecoords_parsed_and_validated(self):
        import weather_openmeteo as wx
        self.assertEqual(wx.stadium_coords(weather_event(1)),
                         (51.5, -0.12, "stadium_googlecoords"))
        self.assertIsNone(wx.stadium_coords(
            weather_event(2, coords="999,999")))
        self.assertIsNone(wx.stadium_coords(
            weather_event(3, coords="not-coords")))

    def test_batch_50_cache_and_no_geocode_for_stadium_coords(self):
        import weather_openmeteo as wx
        events = [weather_event(i, coords=f"{50 + i / 100:.4f},-0.12")
                  for i in range(101)]
        calls = []

        def fetcher(url, timeout=25, headers=None):
            calls.append(url)
            self.assertNotIn("geocoding-api", url)
            lats = url.split("latitude=")[1].split("&")[0].split(",")
            self.assertLessEqual(len(lats), 50)
            rows = [forecast_row(float(x), -0.12) for x in lats]
            return 200, rows if len(rows) > 1 else rows[0], {}

        with tempfile.TemporaryDirectory() as td:
            cache = os.path.join(td, "stadium_coords.json")
            summary = wx.attach_weather(
                events, fetcher=fetcher, cache_path=cache,
                licence_cleared=True, sleep=lambda s: None)
            self.assertEqual(len(calls), 3)
            self.assertEqual(summary["batch_calls"], 3)
            self.assertEqual(summary["with_weather"], 101)
            self.assertEqual(summary["missing"], 0)
            self.assertTrue(os.path.exists(cache))
            again = [weather_event(1, coords=None)]
            again[0]["stats"]["stadium"]["name"] = "Ground 0"
            summary2 = wx.attach_weather(
                again, fetcher=fetcher, cache_path=cache,
                licence_cleared=True, sleep=lambda s: None)
            self.assertEqual(summary2["cache_hits"], 1)
            self.assertEqual(summary2["geocode_calls"], 0)
            self.assertEqual(again[0]["weather"]["value"]
                             ["coords_source"], "stadium_cache")

    def test_retry_after_max_three_then_missing_explicit(self):
        import weather_openmeteo as wx
        sleeps = []
        calls = []

        def fetcher(url, timeout=25, headers=None):
            calls.append(url)
            return 429, None, {"Retry-After": "7"}

        events = [weather_event(1)]
        summary = wx.attach_weather(
            events, fetcher=fetcher, licence_cleared=True,
            sleep=sleeps.append)
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleeps, [7.0, 7.0])
        self.assertEqual(summary["with_weather"], 0)
        self.assertEqual(summary["missing"], 1)
        weather = events[0]["weather"]
        self.assertIsNone(weather["value"])
        self.assertTrue(weather["missing"])
        self.assertIn("weather_unavailable", weather["error"])
        self.assertIn("429", weather["error"])

    def test_retry_after_then_success(self):
        import weather_openmeteo as wx
        replies = [(429, None, {"Retry-After": "2"}),
                   (200, forecast_row(), {})]
        sleeps = []
        events = [weather_event(1)]
        summary = wx.attach_weather(
            events, fetcher=lambda url, timeout=25, headers=None: replies.pop(0),
            licence_cleared=True, sleep=sleeps.append)
        self.assertEqual(sleeps, [2.0])
        self.assertEqual(summary["with_weather"], 1)
        self.assertEqual(events[0]["weather"]["value"]
                         ["temperature_c"], 8.0)

    def test_licence_blocked_never_fetches_and_missing_explicit(self):
        import weather_openmeteo as wx

        def fetcher(url, timeout=25, headers=None):
            raise AssertionError("fetch must not run: " + url)

        events = [weather_event(1), weather_event(2)]
        summary = wx.attach_weather(events, fetcher=fetcher)
        self.assertEqual(summary["status"], "blocked_by_licence")
        self.assertEqual(summary["missing"], 2)
        for event in events:
            self.assertIsNone(event["weather"]["value"])
            self.assertTrue(event["weather"]["missing"])
            self.assertIn("weather_unavailable",
                          event["weather"]["error"])
            self.assertIn("blocked_by_licence",
                          event["weather"]["error"])


def met_row():
    return {"properties": {"meta": {"updated_at": "2026-12-20T10:00:00Z"},
            "timeseries": [{
                "time": "2026-12-20T14:00:00Z",
                "data": {"instant": {"details": {
                    "air_temperature": 8.5,
                    "relative_humidity": 71.0,
                    "wind_speed": 3.0}},
                    "next_1_hours": {"details": {
                        "precipitation_amount": 0.4}}}}]}}


class WeatherLawfulMetNorway(unittest.TestCase):
    def test_terms_gate_never_fetches_without_human_acceptance(self):
        import weather_metnorway as wx
        events = [weather_event(1)]
        summary = wx.attach_weather(
            events,
            fetcher=lambda *a, **k: (_ for _ in ()).throw(
                AssertionError("fetch must not run")),
            contact="support@example.com", terms_accepted=False)
        self.assertEqual(summary["status"], "blocked_by_terms")
        self.assertEqual(summary["with_weather"], 0)
        self.assertIn("human in authority", events[0]["weather"]["error"])

    def test_contact_required_and_identifying_user_agent(self):
        import weather_metnorway as wx
        with self.assertRaises(ValueError):
            wx.user_agent("")
        self.assertIn("support@example.com",
                      wx.user_agent("support@example.com"))

    def test_met_forecast_attaches_attribution_and_truncates_coords(self):
        import weather_metnorway as wx
        calls = []
        def fetcher(url, timeout=25, headers=None):
            calls.append((url, headers))
            return 200, met_row(), {
                "Expires": "Wed, 01 Jan 2031 00:00:00 GMT",
                "Last-Modified": "Sun, 20 Dec 2026 10:00:00 GMT"}
        events = [weather_event(1, coords="51.50009,-0.12009")]
        with tempfile.TemporaryDirectory() as td:
            summary = wx.attach_weather(
                events, fetcher=fetcher, contact="support@example.com",
                terms_accepted=True,
                forecast_cache_path=os.path.join(td, "met.json"),
                retrieved_at="2026-12-20T11:00:00Z")
        self.assertEqual(summary["with_weather"], 1)
        self.assertEqual(summary["provider"], "met-norway")
        self.assertIn("lat=51.5000", calls[0][0])
        self.assertIn("lon=-0.1200", calls[0][0])
        self.assertIn("support@example.com",
                      calls[0][1]["User-Agent"])
        value = events[0]["weather"]["value"]
        self.assertEqual(value["temperature_c"], 8.5)
        self.assertEqual(value["precipitation_mm"], 0.4)
        self.assertEqual(value["wind_speed_kmh"], 10.8)
        self.assertIn("MET Norway", value["attribution"])
        self.assertIn("CC BY 4.0", value["attribution"])

    def test_forecast_cache_honours_expires_and_if_modified_since(self):
        import weather_metnorway as wx
        calls = []
        replies = [
            (200, met_row(), {
                "Expires": "Sun, 20 Dec 2026 10:30:00 GMT",
                "Last-Modified": "Sun, 20 Dec 2026 10:00:00 GMT"}),
            (304, None, {
                "Expires": "Wed, 01 Jan 2031 00:00:00 GMT",
                "Last-Modified": "Sun, 20 Dec 2026 10:00:00 GMT"}),
        ]
        def fetcher(url, timeout=25, headers=None):
            calls.append(headers or {})
            return replies.pop(0)
        with tempfile.TemporaryDirectory() as td:
            cache = os.path.join(td, "met.json")
            first = [weather_event(1)]
            wx.attach_weather(
                first, fetcher=fetcher, contact="support@example.com",
                terms_accepted=True, forecast_cache_path=cache,
                retrieved_at="2026-12-20T10:15:00Z")
            second = [weather_event(1)]
            summary = wx.attach_weather(
                second, fetcher=fetcher, contact="support@example.com",
                terms_accepted=True, forecast_cache_path=cache,
                retrieved_at="2026-12-20T10:15:00Z")
            self.assertEqual(len(calls), 1)
            self.assertEqual(summary["forecast_cache_hits"], 1)
            third = [weather_event(1)]
            summary = wx.attach_weather(
                third, fetcher=fetcher, contact="support@example.com",
                terms_accepted=True, forecast_cache_path=cache,
                retrieved_at="2026-12-20T11:00:00Z")
            self.assertEqual(len(calls), 2)
            self.assertEqual(
                calls[1]["If-Modified-Since"],
                "Sun, 20 Dec 2026 10:00:00 GMT")
            self.assertEqual(summary["with_weather"], 1)

    def test_weather_runtime_config_loads_secure_env(self):
        files = os.path.dirname(os.path.dirname(
            os.path.abspath(__file__)))
        for name in ("acquire.py", "early_acquire_stats.py"):
            with open(os.path.join(files, name)) as f:
                source = f.read()
            self.assertIn("import goat_env as _goat_env", source)
            self.assertIn("_goat_env.load()", source)
        import stage_run_chain
        self.assertIn("goat_env.py", stage_run_chain.STAGE_FILES)

    def test_missing_coords_explicit_no_openmeteo_geocode(self):
        import weather_metnorway as wx
        events = [weather_event(1, coords=None)]
        summary = wx.attach_weather(
            events,
            fetcher=lambda *a, **k: (_ for _ in ()).throw(
                AssertionError("fetch must not run")),
            contact="support@example.com", terms_accepted=True)
        self.assertEqual(summary["with_weather"], 0)
        self.assertIn("no stadium coordinates",
                      events[0]["weather"]["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
