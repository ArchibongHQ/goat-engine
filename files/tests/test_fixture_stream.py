"""Regression: closing drivers must not whole-load events.json.

Synthetic large fixture file (nested markets payload) loads slim:
scalar identity fields kept, markets dropped, count exact. Wrapper
dict form and corrupt/missing degrade to []."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fixture_stream


def _fixture(i):
    return {
        "eventId": f"sr:match:{1000 + i}",
        "home": f"Home {i}", "away": f"Away {i}",
        "league": "Test League",
        "kickoff_wat": "2026-12-12 16:00:00+01:00",
        "odds": {"markets": [
            {"id": str(m), "name": f"Market {m}",
             "outcomes": {"Home": 2.0, "Away": 3.0}}
            for m in range(300)]},
    }


class FixtureStreamTest(unittest.TestCase):
    def _write(self, doc):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as f:
            json.dump(doc, f)
        self.addCleanup(os.unlink, path)
        return path

    def test_large_array_loads_slim(self):
        path = self._write([_fixture(i) for i in range(200)])
        rows = fixture_stream.load_slim_fixtures(path)
        self.assertEqual(len(rows), 200)
        self.assertEqual(rows[0]["eventId"], "sr:match:1000")
        self.assertEqual(rows[-1]["home"], "Home 199")
        for r in rows:
            self.assertNotIn("odds", r)

    def test_wrapper_dict(self):
        path = self._write({"events": [_fixture(1), _fixture(2)]})
        rows = fixture_stream.load_slim_fixtures(path)
        self.assertEqual([r["eventId"] for r in rows],
                         ["sr:match:1001", "sr:match:1002"])

    def test_missing_and_corrupt(self):
        self.assertEqual(
            fixture_stream.load_slim_fixtures("/nonexistent/x.json"), [])
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as f:
            f.write("[{\"eventId\": ")
        self.addCleanup(os.unlink, path)
        self.assertEqual(fixture_stream.load_slim_fixtures(path), [])


if __name__ == "__main__":
    unittest.main()
