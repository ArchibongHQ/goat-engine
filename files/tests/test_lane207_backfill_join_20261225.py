#!/usr/bin/env python3
"""Lane 207: regeneration must join Google backfill into events.

On 25 Dec 2026 the backfill stage wrote events_backfilled.json
while regeneration slim-read events.json, which acquire rewrites
without the backfill keys. Acquired data therefore sat beside
the analysis instead of inside it. The join fills only missing
keys, structured data already on the event wins, identity is
the Sportradar event identifier, and a missing backfill file is
a named zero, never a crash and never invented data.
"""
import json
import os
import sys
import tempfile
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)
import regenerate_board as rb


class BackfillJoinTest(unittest.TestCase):
    def _write(self, folder, name, rows):
        with open(os.path.join(folder, name), "w") as fh:
            json.dump(rows, fh)

    def test_join_fills_missing_and_structured_wins(self):
        with tempfile.TemporaryDirectory() as folder:
            self._write(folder, "events.json", [
                {"eventId": "sr:match:1", "home": "A", "away": "B"},
                {"eventId": "sr:match:2", "home": "C", "away": "D",
                 "xg": {"home": {"xgf": 1.0, "xga": 1.0, "n": 10,
                                  "src": "fotmob"}}},
            ])
            self._write(folder, "events_backfilled.json", [
                {"eventId": "sr:match:1",
                 "xg": {"home": {"xgf": 1.4, "xga": 0.9, "n": 8,
                                 "src": "backfill_xg"}},
                 "referee": {"name": "Ref One"},
                 "backfill_fields": ["xg", "referee"]},
                {"eventId": "sr:match:2",
                 "xg": {"home": {"xgf": 9.9, "xga": 9.9, "n": 1,
                                 "src": "backfill_xg"}}},
                {"eventId": "sr:match:999",
                 "xg": {"home": {"xgf": 2.0, "xga": 2.0, "n": 5,
                                 "src": "backfill_xg"}}},
            ])
            counts = rb.join_backfill_into_events(folder)
            with open(os.path.join(folder, "events.json")) as fh:
                rows = json.load(fh)
            self.assertEqual(rows[0]["xg"]["home"]["xgf"], 1.4)
            self.assertEqual(rows[0]["referee"]["name"], "Ref One")
            self.assertEqual(rows[1]["xg"]["home"]["xgf"], 1.0)
            self.assertEqual(len(rows), 2)
            self.assertEqual(counts["fixtures_joined"], 1)
            self.assertEqual(counts["keys_filled"], 3)
            self.assertEqual(counts["backfill_rows_unmatched"], 1)

    def test_missing_backfill_file_is_named_zero(self):
        with tempfile.TemporaryDirectory() as folder:
            self._write(folder, "events.json",
                        [{"eventId": "sr:match:1"}])
            counts = rb.join_backfill_into_events(folder)
            self.assertEqual(counts["fixtures_joined"], 0)
            self.assertEqual(counts["backfill_file"], "absent")


if __name__ == "__main__":
    unittest.main()


class FootymetricsQuarantineTest(unittest.TestCase):
    def test_wrong_country_page_quarantined(self):
        with tempfile.TemporaryDirectory() as tmp:
            events = [{"eventId": "sr:match:1", "country": "Algeria",
                       "external": {"footymetrics_league": {
                           "url": "https://example.invalid/france",
                           "snippet": "Ligue 2 France"}}}]
            with open(os.path.join(tmp, "events.json"), "w") as fh:
                json.dump(events, fh)
            counts = rb.join_backfill_into_events(tmp)
            self.assertEqual(counts["footymetrics_quarantined"], 1)
            rows = json.load(open(os.path.join(tmp, "events.json")))
            self.assertIsNone(
                rows[0]["external"]["footymetrics_league"])


class UniverseRefreshManifestTest(unittest.TestCase):
    def test_fixture_list_additions_join_universe(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixtures = [
                {"eventId": "sr:match:1", "home": "A", "away": "B",
                 "ko": "2026-12-25 15:00:00+01:00"},
                {"eventId": "sr:match:2", "home": "C", "away": "D",
                 "ko": "2026-12-25 16:00:00+01:00"}]
            events = [{"eventId": "sr:match:1", "home": "A",
                       "away": "B",
                       "kickoff_wat": "2026-12-25T15:00:00+01:00"}]
            with open(os.path.join(tmp, "fixtures.json"), "w") as fh:
                json.dump(fixtures, fh)
            with open(os.path.join(tmp, "events.json"), "w") as fh:
                json.dump(events, fh)
            rows = list(rb.iter_universe(tmp))
            self.assertEqual(
                [r["eventId"] for r in rows],
                ["sr:match:1", "sr:match:2"])
            self.assertEqual(
                rows[1]["kickoff_wat"],
                "2026-12-25T16:00:00+01:00")


class StoryVerdictMergeTest(unittest.TestCase):
    def test_missing_story_fixture_appended_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            verdicts = [{"eventId": "sr:match:1", "home": "A"}]
            story = [{"eventId": "sr:match:1", "home": "A"},
                     {"eventId": "sr:match:2", "home": "C",
                      "selection": "Home", "odds": 1.8}]
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                json.dump(verdicts, fh)
            with open(os.path.join(
                    tmp, "story_verdicts.json"), "w") as fh:
                json.dump(story, fh)
            self.assertEqual(
                rb.merge_missing_story_verdicts(tmp), 1)
            self.assertEqual(
                rb.merge_missing_story_verdicts(tmp), 0)
            rows = json.load(open(os.path.join(tmp, "verdicts.json")))
            self.assertEqual(len(rows), 2)
            self.assertTrue(rows[1]["universe_refresh_addition"])
            self.assertEqual(rows[1]["verdict"], "SELECTION")
            self.assertEqual(rows[1]["selection"], "Home")
            self.assertAlmostEqual(
                rows[1]["implied_prob"], round(1 / 1.8, 6))
