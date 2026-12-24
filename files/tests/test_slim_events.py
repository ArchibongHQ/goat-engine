#!/usr/bin/env python3
"""P0-a (20 Dec 2026): slim_events.py writes the story selector's exact
projection of events.json. These tests pin the projection key set, the
dict/list input tolerance, and the compact atomic writer (never edits
events.json)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import slim_events  # noqa: E402


def _event(i=1):
    return {
        "eventId": str(i),
        "date": "2026-12-20",
        "kickoff": "2026-12-20 15:00",
        "kickoff_wat": "15:00",
        "home": "Brighton",
        "away": "Ipswich",
        "home_team": "Brighton",
        "away_team": "Ipswich",
        "league": "England - Premier League",
        "odds": {"1x2": [1.5, 4.0, 7.0]},
        "football_data": {"form": "WWLDW"},
        "external": {"fotmob": "x"},
        "pi_ratings": {"home": 0.6},
        "crowd_regime": {"home": "high"},
        "referee_history": {"cards": 4.2},
        "referee_league_baseline": {"cards": 4.0},
        "statscoverage": {"odds_present": True},
        "xg": {"home": {"xgf": 1.8, "xga": 1.0},
               "away": {"xgf": 1.4, "xga": 1.3}},
        "referee": {"name": "John Brooks", "cards_avg": 4.2},
        "injuries": {"status": "found", "home": {}, "away": {}},
        "backfill_fields": ["xg", "referee", "injuries"],
        "ko": "2026-12-20 15:00",
        "weather": {"value": {"temperature_c": 12}},
        "stats": {
            "form": {"home": ["W", "W"]},
            "h2h": {"meetings": 20},
            "stats_season_goals": [{"data": {"goals": 1}}],
            "stats_season_injuries": [{"data": {"players": []}}],
            "recentGoals": {"home": {"scored_avg": 2.0, "n": 10}},
            "recentMatchDetails": {"home": [{"gf": 2, "ga": 1}]},
            "recentMatchDetails_goals_long": {"home": []},
            "stats_season_tables": [{"data": {"tables": []}}],
            "stats_season_topgoals": [{"data": {"scorers": []}}],
            "match_info": [{"data": {"stadium": {}}}],
            "avg_squad_home": [{"data": {}}],
            "next5_home": [{"data": {}}],
            "team_info_home": [{"data": {}}],
            "stats_season_uniqueteamstats": [{"data": {}}],
            "stats_season_overunder": [{"data": {}}],
            "stats_season_fixtures": [{"data": {}}],
            "stats_season_referees": [{"data": {}}],
        },
    }


class TestSlimProjection(unittest.TestCase):
    def test_projection_keeps_only_story_keys(self):
        out = slim_events.slim_for_story({"date": "2026-12-20",
                                          "events": [_event(1)]})
        self.assertEqual(len(out), 1)
        row = out[0]
        self.assertEqual(set(row), set(slim_events.STORY_EVENT_KEYS) | {"stats"})
        self.assertEqual(set(row["stats"]),
                         set(slim_events.STORY_STATS_KEYS))
        for dropped in ("ko", "weather", "statscoverage", "odds"):
            if dropped == "statscoverage":
                self.assertIn("statscoverage", row)
            elif dropped == "odds":
                self.assertIn("odds", row)
            else:
                self.assertNotIn(dropped, row)
        self.assertNotIn("stats_season_tables", row["stats"])
        self.assertNotIn("match_info", row["stats"])
        self.assertEqual(row["stats"]["h2h"], {"meetings": 20})
        # Values are copied verbatim (no coercion).
        self.assertEqual(row["odds"], {"1x2": [1.5, 4.0, 7.0]})

    def test_accepts_list_or_dict_and_skips_non_dicts(self):
        rows = slim_events.slim_for_story([_event(1), "junk", None])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["eventId"], "1")
        self.assertEqual(len(slim_events.slim_for_story(
            {"events": [_event(2)]})), 1)

    def test_empty_stats_stays_empty_dict(self):
        ev = _event(3)
        ev.pop("stats")
        row = slim_events.slim_for_story([ev])[0]
        self.assertEqual(row["stats"], {})

    def test_non_dict_stats_stays_empty_dict(self):
        ev = _event(4)
        ev["stats"] = ["junk"]
        row = slim_events.slim_for_story([ev])[0]
        self.assertEqual(row["stats"], {})

    def test_main_writes_compact_wrapped_file_atomically(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "events.json")
            dst = os.path.join(d, "events_story.json")
            full = {"date": "2026-12-20", "events": [_event(1), _event(2)]}
            with open(src, "w", encoding="utf-8") as f:
                json.dump(full, f, indent=1)
            before = Path(src).read_bytes()
            slim_events.main([src, dst])
            after = Path(src).read_bytes()
            self.assertEqual(before, after, "events.json must never be edited")
            raw = Path(dst).read_text(encoding="utf-8")
            # compact writer: no indent whitespace between items
            self.assertNotIn("\n", raw)
            doc = json.loads(raw)
            self.assertEqual(doc["date"], "2026-12-20")
            self.assertEqual([e["eventId"] for e in doc["events"]],
                             ["1", "2"])
            self.assertEqual([n for n in os.listdir(d) if ".tmp" in n], [])
            self.assertLess(len(raw), len(before))

    def test_main_requires_two_args(self):
        with self.assertRaises(SystemExit) as cm:
            slim_events.main(["only-one"])
        self.assertIn("usage", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
