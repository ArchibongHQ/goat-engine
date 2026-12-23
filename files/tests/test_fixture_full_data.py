#!/usr/bin/env python3
"""Presentation patch tests (20 Dec 2026):
- build_fixtures_file.py never splits by default (single all-fixtures file)
- fixture_full_data.py renders every non-empty event leaf, no truncation
- fixture_block carries section (e) Full data
"""
import html
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fixture_full_data as ffd  # noqa: E402


class FullDataRendererTests(unittest.TestCase):
    def test_percent_keys_formatted(self):
        ev = {"eventId": "sr:1", "x": {"over15_pct": 61.2, "btts_pct": 50}}
        out = ffd.render_full_fixture_data(ev)
        self.assertIn("61.2%", out)
        self.assertIn("50.0%", out)
        self.assertIn("Over 1.5 goals %", out)

    def test_every_non_empty_leaf_once_and_empty_skipped(self):
        ev = {
            "eventId": "sr:2",
            "home": "A",
            "empty_dict": {},
            "empty_list": [],
            "nothing": None,
            "nested": {"team": {"name": "Zanzibar FC", "form": [1, 2, 0]}},
        }
        out = ffd.render_full_fixture_data(ev)
        self.assertIn("Event ID", out)
        self.assertIn("sr:2", out)
        self.assertIn("Zanzibar FC", out)
        self.assertIn("Event ID", out)
        self.assertNotIn("Empty Dict", out)
        self.assertNotIn("Nothing", out)
        self.assertEqual(out.count("Zanzibar FC"), 1)

    def test_odds_excluded_as_rendered_in_section_d(self):
        ev = {"eventId": "sr:3", "odds": {"markets": [{"name": "1X2"}]}}
        out = ffd.render_full_fixture_data(ev)
        self.assertNotIn("Bookmaker odds", out)
        self.assertIn("Event ID", out)

    def test_values_html_escaped(self):
        ev = {"eventId": "sr:4", "home": "<script>alert(1)</script>"}
        out = ffd.render_full_fixture_data(ev)
        self.assertNotIn("<script>", out)
        self.assertIn(html.escape("<script>alert(1)</script>"), out)

    def test_empty_field_labels_and_counts(self):
        ev = {"eventId": "sr:5",
              "stats": {"corners": {"home": 5, "away": 3}},
              "form_rating": 47.5}
        out = ffd.render_full_fixture_data(ev)
        self.assertIn('class="ff-block"', out)
        self.assertNotIn('class="ff-block" open', out)
        self.assertIn("values)", out)
        self.assertIn("Corners", out)
        self.assertIn("Form rating %", out)
        self.assertIn("47.5", out)

    def test_no_truncation_cap(self):
        ev = {"items": [{"n": i} for i in range(500)]}
        out = ffd.render_full_fixture_data(ev)
        self.assertEqual(out.count('#'), 500)
        self.assertIn("#1", out)
        self.assertIn("#500", out)

    def test_ancestor_labels_rendered_once_not_per_leaf(self):
        # 23 Dec 2026: 2,060,666 leaves each repeated the full ancestor
        # path, expanding 51 MB of inputs into a 354 MB file. Hierarchy
        # must be shown once per container, never once per leaf.
        ev = {"alpha_block": {"beta_block": {"home": {
            "field_%d" % i: i for i in range(200)}}}}
        out = ffd.render_full_fixture_data(ev)
        self.assertEqual(out.count("Beta Block"), 1)
        self.assertEqual(out.count("Alpha Block"), 1)
        self.assertEqual(out.count('Field '), 200)
        self.assertLess(len(out), 200 * 60)

    def test_non_dict_event_safe(self):
        self.assertEqual(ffd.render_full_fixture_data(None),
                         '<div class="full-fixture-data"></div>')


class BuilderWiringTests(unittest.TestCase):
    def test_default_split_disabled(self):
        import build_fixtures_file as bff
        self.assertEqual(bff.DEFAULT_SPLIT_MB, 0.0)
        self.assertIn(".ff-block", bff.FULL_DATA_CSS)

    def test_fixture_block_includes_full_data_section(self):
        from unittest import mock
        import build_fixtures_file as bff

        class StubBR:
            CSS = ""
            esc = staticmethod(html.escape)
            fmt_odds = staticmethod(lambda v: "-" if v is None else str(v))
            fmt_edge = staticmethod(lambda v: "-" if v is None else str(v))
            time_block = staticmethod(lambda h: ("", ""))

        fx = {"eventId": "sr:9", "home": "H", "away": "A",
              "league": "L", "ko": "2026-12-18 20:00:00+01:00"}
        event = {"eventId": "sr:9", "home": "H", "away": "A",
                 "league": "L", "kickoff_wat": "2026-12-18 20:00:00+01:00",
                 "form_rating": 47.5}
        with mock.patch.object(bff, "stats_rows", return_value=[("M", "V")]), \
                mock.patch.object(bff, "xg_rows", return_value=[("xG", "1.2")]), \
                mock.patch.object(bff, "markets_html", return_value=("<p/>", 1, 1)):
            out, _, _ = bff.fixture_block(
                StubBR, 1, fx, event, None, None, None, None, None, None, 0)
        self.assertIn("(e) Full data - every captured field", out)
        self.assertIn('class="full-fixture-data"', out)
        self.assertIn("Form rating %", out)

    def test_fixture_block_full_data_renders_enrichment(self):
        from unittest import mock
        import build_fixtures_file as bff

        class StubBR:
            CSS = ""
            esc = staticmethod(html.escape)
            fmt_odds = staticmethod(lambda v: "-" if v is None else str(v))
            fmt_edge = staticmethod(lambda v: "-" if v is None else str(v))
            time_block = staticmethod(lambda h: ("", ""))

        fx = {"eventId": "sr:11", "home": "H", "away": "A",
              "league": "L", "ko": "2026-12-18 20:00:00+01:00"}
        event = {"eventId": "sr:11", "home": "H", "away": "A",
                 "league": "L", "kickoff_wat": "2026-12-18 20:00:00+01:00"}
        enrich = {"eventId": "sr:11", "enrichment": {
            "match_performance": {"home": {
                "ht_win_pct": {"value": 55.5, "status": "Verified"}}}}}
        with mock.patch.object(bff, "stats_rows", return_value=[("M", "V")]), \
                mock.patch.object(bff, "xg_rows", return_value=[("xG", "1.2")]), \
                mock.patch.object(bff, "markets_html", return_value=("<p/>", 1, 1)):
            out, _, _ = bff.fixture_block(
                StubBR, 1, fx, event, None, enrich, None, None, None, None, 0)
        self.assertIn("Enrichment", out)
        self.assertIn("Half-time win %", out)
        self.assertIn("55.5", out)

    def test_fixture_block_without_event_still_has_section_e(self):
        import build_fixtures_file as bff

        class StubBR:
            CSS = ""
            esc = staticmethod(html.escape)
            fmt_odds = staticmethod(lambda v: "-" if v is None else str(v))
            fmt_edge = staticmethod(lambda v: "-" if v is None else str(v))
            time_block = staticmethod(lambda h: ("", ""))

        fx = {"eventId": "sr:10", "home": "H", "away": "A",
              "league": "L", "ko": "2026-12-18 20:00:00+01:00"}
        out, _, _ = bff.fixture_block(StubBR, 1, fx, None, None, None,
                                      None, None, None, None, 0)
        self.assertIn("(e) Full data - every captured field", out)
        self.assertIn("Acquisition record unavailable", out)


if __name__ == "__main__":
    unittest.main()
