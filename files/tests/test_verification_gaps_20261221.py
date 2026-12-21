#!/usr/bin/env python3
"""Targeted tests for the four verification gaps found on 21 Dec 2026.

Gap one is the route row parser lookup mismatch. Gap two is the
squad averages parser that enrichment never called. Gap three is
the regeneration manifest loading the whole full events file. Gap
four is the weather call carrying a spoofed browser identity from
the shared acquire session. Display limits with no held data stay
named instead of invented.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import gismo_missing_fields as gmf  # noqa: E402
import stats_extras as se  # noqa: E402
import weather_openmeteo as wx  # noqa: E402


class RouteParserPinTest(unittest.TestCase):
    def test_every_route_row_reaches_a_parser_or_named_reason(self):
        for row in gmf.ROUTE_ROWS:
            name = row["name"]
            parser = gmf.ROUTE_PARSERS.get(name)
            if parser is not None:
                self.assertTrue(callable(getattr(se, parser, None)),
                                (name, parser))
            else:
                self.assertTrue(
                    name in gmf.LOCAL_PARSER_ROWS
                    or gmf.SUMMARY_ONLY_REASONS.get(name), name)

    def test_five_repaired_families_return_usable_values(self):
        cases = {
            "form_table": {"tablerows": [
                {"position": 1, "team": {"name": "Alpha", "uid": 10},
                 "played": 15, "points": 33}]},
            "match_player_stats": {"teams": {"home": {"players": [
                {"player": {"name": "A Player"},
                 "stats": {"minutes": {"value": {"total": 90}}}}]},
                "away": {"players": []}}},
            "goal_minutes": {"goalsminute": [
                {"minute": 12, "team": "home"},
                {"minute": 78, "team": "away"}]},
            "transfers": {"transfers": [
                {"player": {"name": "A Player"},
                 "from": {"name": "Club A"},
                 "to": {"name": "Club B"}}]},
            "injuries": {"injuries": [
                {"player": {"name": "P One"},
                 "status": {"status": "Missing"}}]},
        }
        for row_name, payload in cases.items():
            record = gmf.parse_route_payload(row_name, payload)
            self.assertEqual(record["status"], "ok", (row_name, record))
            self.assertTrue(record["value"], (row_name, record))
            self.assertNotEqual(record["value"], {"summary_only": True})
            self.assertIn("stats_extras.", record["parser"])

    def test_unknown_shape_is_named_unparsed_not_summary_only(self):
        record = gmf.parse_route_payload("transfers", {"mystery": 1})
        self.assertEqual(record["status"], "unparsed_shape")
        self.assertIsNone(record["value"])


class SquadAveragesFallbackTest(unittest.TestCase):
    SQUAD = {"players": [
        {"name": "A Player", "position": {"shortname": "GK"},
         "birthdate": {"uts": 946684800}, "height": 190, "weight": 80},
        {"name": "B Player", "position": {"shortname": "DF"},
         "birthdate": {"uts": 946684800}, "height": 180, "weight": 70}]}

    def test_team_squad_record_carries_squad_averages(self):
        record = gmf.parse_route_payload("team_squad", self.SQUAD)
        self.assertEqual(record["status"], "ok", record)
        averages = record["value"].get("squad_averages") or {}
        self.assertEqual(averages.get("avg_height_cm"), 185.0)
        self.assertEqual(averages.get("avg_weight_kg"), 75.0)

    def test_fallback_only_when_average_squad_shell_is_empty(self):
        record = gmf.parse_route_payload("team_squad", self.SQUAD)
        fallback = gmf.squad_averages_fallback({}, record["value"])
        self.assertIsNotNone(fallback)
        self.assertEqual(fallback["avg_height_cm"], 185.0)
        self.assertTrue(fallback["shadow_only"])
        self.assertTrue(fallback["display_only"])
        self.assertIn("stats_team_squad", fallback["source"])
        self.assertIn("empty", fallback["fallback_reason"])
        usable = {"formation": "4-4-2", "players": [{"name": "A"}]}
        self.assertIsNone(
            gmf.squad_averages_fallback(usable, record["value"]))
        self.assertIsNone(gmf.squad_averages_fallback({}, None))

    def test_enrichment_wires_the_fallback(self):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "enrich_v2.py")
        with open(path, encoding="utf-8") as f:
            source = f.read()
        self.assertIn("squad_averages_fallback", source)
        self.assertIn('"squad_averages"', source)


class DisplayLimitsTest(unittest.TestCase):
    def test_unheld_display_fields_carry_named_limits(self):
        for field in ("top_scorer_per_team",
                      "usual_lineup_most_started", "kit_swatches"):
            self.assertIn("not publicly available",
                          gmf.DISPLAY_LIMITS[field], field)
        self.assertIn("no team identity per player",
                      gmf.DISPLAY_LIMITS["top_scorer_per_team"])


class RegenManifestStreamingTest(unittest.TestCase):
    def test_manifest_streams_and_never_loads_full_events_whole(self):
        import regenerate_board as rb
        with tempfile.TemporaryDirectory() as tmp:
            events = {"date": "2026-12-21", "events": [
                {"eventId": "sr:match:1",
                 "kickoff_wat": "2026-12-21T20:00:00+01:00",
                 "stats": {"blob": "x" * 10000}},
                {"eventId": "sr:match:2",
                 "kickoff_wat": "2026-12-21T10:00:00+01:00",
                 "stats": {"blob": "y" * 10000}}]}
            with open(os.path.join(tmp, "events.json"), "w") as f:
                json.dump(events, f)
            manifest, _path = rb.build_manifest(
                tmp, rb.parse_regen_time("2026-12-21T12:00:00+01:00"))
            self.assertEqual(manifest["included_event_ids"],
                             ["sr:match:1"])
            self.assertEqual(manifest["excluded_event_ids"],
                             ["sr:match:2"])
            self.assertEqual(manifest["total"], 2)
            self.assertIn("never loaded whole",
                          manifest["universe_source"])

    def test_manifest_fails_closed_by_name_without_a_source(self):
        import regenerate_board as rb
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(rb.RegenError) as caught:
                rb.build_manifest(
                    tmp, rb.parse_regen_time(
                        "2026-12-21T12:00:00+01:00"))
            self.assertIn("fails closed", str(caught.exception))

    def test_no_whole_file_load_remains_in_the_manifest_step(self):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "regenerate_board.py")
        with open(path, encoding="utf-8") as f:
            source = f.read()
        self.assertNotIn("def load_universe", source)
        self.assertIn("iter_universe", source)


class WeatherIdentityTest(unittest.TestCase):
    def test_weather_fetch_sends_honest_product_identity(self):
        seen = {}

        def fetcher(url, timeout=25, headers=None):
            seen["headers"] = headers
            return 200, {"hourly": {}}, {}

        status, _data, _attempts, error = wx.fetch_with_retry(
            "https://example.invalid/forecast", fetcher,
            sleep=lambda _s: None)
        self.assertEqual(status, 200)
        self.assertIsNone(error)
        self.assertEqual(seen["headers"],
                         {"User-Agent": "DefterWeather/1.0"})
        self.assertNotIn("Mozilla", seen["headers"]["User-Agent"])

    def test_acquire_weather_fetcher_overrides_browser_identity(self):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "acquire.py")
        with open(path, encoding="utf-8") as f:
            source = f.read()
        start = source.index("def _weather_fetcher")
        block = source[start:start + 1200]
        self.assertIn('setdefault("User-Agent", "DefterWeather/1.0")',
                      block)

    def test_free_open_meteo_route_stays_gated_without_paid_key(self):
        calls = []
        events = [{"home": "Alpha", "away": "Beta"}]
        summary = wx.attach_weather(
            events,
            fetcher=lambda *a, **k: calls.append(a) or (200, {}, {}),
            licence_cleared=False)
        self.assertEqual(calls, [])
        self.assertEqual(summary["status"], "blocked_by_licence")
        self.assertTrue(events[0]["weather"]["missing"])


if __name__ == "__main__":
    unittest.main()
