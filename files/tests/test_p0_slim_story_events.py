#!/usr/bin/env python3
"""P0 slim story events (20 Dec 2026): the story stage was killed by
the kernel (rc 137) loading the full events.json. These tests pin the
fix in three parts: the slim projection keeps exactly what the story
code reads, the standard chain runs slim plus preflight before the
story stage, and pipeline_health fails by name over 400 MB instead of
letting the kernel kill the stage with no message. No sharding here:
that waits until the 400 MB gate actually trips.
"""

import importlib.util
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
FILES_DIR = os.path.dirname(HERE)


def _load(name):
    path = os.path.join(FILES_DIR, name + ".py")
    prev = sys.modules.get(name)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    try:
        spec.loader.exec_module(mod)
    finally:
        if prev is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = prev
    return mod


def _event():
    return {
        "eventId": "sr:match:1", "date": "2026-12-20",
        "kickoff": "2026-12-20T15:00:00", "kickoff_wat": "2026-12-20 16:00",
        "home": "Home FC", "away": "Away FC",
        "home_team": "Home FC", "away_team": "Away FC",
        "league": "Test League", "odds": {"markets": []},
        "football_data": {"x": 1}, "external": {"weather": {}},
        "pi_ratings": {}, "crowd_regime": "crowd",
        "referee_history": [], "referee_league_baseline": {},
        "statscoverage": {"xg_present": False},
        "stats": {
            "form": [1], "h2h": [2], "stats_season_goals": [3],
            "stats_season_injuries": [4],
            "stats_season_tables": ["drop"], "stats_season_topcards": ["drop"],
            "next5_home": ["drop"], "team_info_home": ["drop"],
        },
        "raw_gismo_dump": ["drop"],
    }


class SlimProjection(unittest.TestCase):
    def test_keeps_story_keys_and_drops_raw_families(self):
        slim = _load("slim_events")
        out = slim.slim_for_story({"date": "2026-12-20",
                                   "events": [_event()]})
        self.assertEqual(len(out), 1)
        row = out[0]
        self.assertEqual(sorted(row["stats"]),
                         ["form", "h2h", "stats_season_goals",
                          "stats_season_injuries"])
        self.assertNotIn("raw_gismo_dump", row)
        # Dynamic read in story_selector: event.get(side + "_team").
        self.assertEqual(row["home_team"], "Home FC")
        self.assertEqual(row["away_team"], "Away FC")
        self.assertEqual(row["odds"], {"markets": []})

    def test_cli_writes_compact_file_and_keeps_date(self):
        slim = _load("slim_events")
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "events.json")
            dst = os.path.join(td, "events_story.json")
            with open(src, "w", encoding="utf-8") as f:
                json.dump({"date": "2026-12-20", "events": [_event()]}, f)
            buf = io.StringIO()
            with redirect_stdout(buf):
                slim.main([src, dst])
            raw = pathlib.Path(dst).read_text(encoding="utf-8")
            doc = json.loads(raw)
            self.assertEqual(doc["date"], "2026-12-20")
            self.assertEqual(len(doc["events"]), 1)
            self.assertNotIn("\n", raw)
            self.assertIn("slim_events: 1 fixtures", buf.getvalue())


class StreamingSlim(unittest.TestCase):
    """The slim step must not load the full file into memory: on
    20 Dec 2026 it was itself killed (rc 137) on the real 788 MB
    events.json, the same failure it exists to prevent."""

    def test_list_shape_and_date_after_events(self):
        slim = _load("slim_events")
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "events.json")
            dst = os.path.join(td, "events_story.json")
            with open(src, "w", encoding="utf-8") as f:
                json.dump([_event(), _event()], f)
            slim.main([src, dst])
            doc = json.loads(pathlib.Path(dst).read_text(encoding="utf-8"))
            self.assertIsNone(doc["date"])
            self.assertEqual(len(doc["events"]), 2)
            with open(src, "w", encoding="utf-8") as f:
                f.write('{"events": [')
                json.dump(_event(), f)
                f.write('], "date": "2026-12-20"}')
            slim.main([src, dst])
            doc = json.loads(pathlib.Path(dst).read_text(encoding="utf-8"))
            self.assertEqual(doc["date"], "2026-12-20")
            self.assertEqual(len(doc["events"]), 1)

    def test_peak_memory_stays_bounded(self):
        import tracemalloc
        slim = _load("slim_events")
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "events.json")
            dst = os.path.join(td, "events_story.json")
            big = "x" * 200_000
            with open(src, "w", encoding="utf-8") as f:
                f.write("[")
                for i in range(200):
                    ev = _event()
                    ev["raw_gismo_dump"] = big
                    if i:
                        f.write(",")
                    json.dump(ev, f)
                f.write("]")
            tracemalloc.start()
            try:
                slim.main([src, dst])
                _cur, peak = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            doc = json.loads(pathlib.Path(dst).read_text(encoding="utf-8"))
            self.assertEqual(len(doc["events"]), 200)
            # Whole-file load peaks well past the 40 MB input; a
            # streaming pass holds one fixture at a time.
            self.assertLess(peak, 20_000_000)


class HealthGate(unittest.TestCase):
    def test_over_limit_fails_by_name(self):
        health = _load("pipeline_health")
        self.assertEqual(health.EVENTS_STORY_MAX_BYTES, 400_000_000)
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "events_story.json")
            with open(path, "wb") as f:
                f.truncate(101)
            result = health.check_events_story_size(path, max_bytes=100)
            self.assertFalse(result["ok"])
            self.assertEqual(result["name"], "events_story_too_large")
            self.assertEqual(result["size"], 101)
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = health.main(["preflight-story", "--path", path,
                                    "--max-bytes", "100"])
            self.assertEqual(code, 2)
            self.assertIn("events_story_too_large", buf.getvalue())

    def test_at_limit_passes_and_missing_fails_by_name(self):
        health = _load("pipeline_health")
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "events_story.json")
            with open(path, "wb") as f:
                f.truncate(100)
            self.assertTrue(
                health.check_events_story_size(path, max_bytes=100)["ok"])
            missing = health.check_events_story_size(
                os.path.join(td, "nope.json"), max_bytes=100)
            self.assertFalse(missing["ok"])
            self.assertEqual(missing["name"], "events_story_missing")


class StandardChain(unittest.TestCase):
    def test_regen_story_step_slims_then_preflights_then_runs(self):
        src = pathlib.Path(FILES_DIR, "regenerate_board.py").read_text(
            encoding="utf-8")
        story = src[src.index('if name == "story":'):]
        story = story[:story.index('if name == "consensus":')]
        self.assertIn("slim_events.py", story)
        self.assertIn("preflight-story", story)
        self.assertIn('"events_story.json"', story)
        self.assertLess(story.index("slim_events.py"),
                        story.index("preflight-story"))
        self.assertLess(story.index("preflight-story"),
                        story.index("one_engine.py"))

    def test_acquire_atomic_write_is_compact(self):
        src = pathlib.Path(FILES_DIR, "acquire.py").read_text(
            encoding="utf-8")
        block = src[src.index("def atomic_write"):]
        block = block[:block.index("\n\n", block.index("os.replace"))]
        self.assertIn('separators=(",", ":")', block)
        self.assertNotIn("indent=1", block)


if __name__ == "__main__":
    unittest.main()
